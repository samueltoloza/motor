"""Gargantua en modo cine: HDR, acumulación temporal y resoluciones grandes.

El agujero negro tiene dos detalles que **ningún filtro arregla** y que a 1440p
o 4K son lo primero que delata a un render: el anillo de fotones, que es una
línea de menos de un píxel, y el borde del disco, que es un salto de varios
órdenes de magnitud en radiancia. Con una muestra por píxel eso es escalera, no
ruido.

La cadena entera, en orden, y por qué cada pieza:

1. **Raymarch a resolución nativa** en `RGBA32_FLOAT`. Sin escalado: un upscale
   difumina exactamente el anillo que se quiere resolver.
2. **Jitter subpíxel de Halton (2, 3)** — la muestra se mueve dentro del píxel
   con una secuencia de baja discrepancia, no con ruido blanco.
3. **Acumulación temporal** con media incremental exacta. A cámara quieta
   converge a un supermuestreo de N muestras sin costar más por frame.
4. **ACES + dither** en el post. ACES por el hombro: un disco a radiancia 40
   con Reinhard se clava en el blanco y pierde el color; con ACES sigue
   quemando hacia el blanco pero conservando el tinte. El dither rompe las
   bandas del degradado del cielo, que es el defecto más visible que queda
   cuando el tone mapping ya es correcto.

Lo que la máquina da, medido (Iris Plus, GPU p50 del pase de raymarch, **con la
cámara de este módulo**: D = 34 r_s e inclinación 0,16):

| Objetivo | N pasos | Coste por muestra |
|---|---|---|
| 1440p nativo | 128 | **14,69 ms** |
| 1440p nativo | 256 | 25,80 ms |
| 4K nativo | 128 | 32,68 ms |
| 4K nativo | 256 | **58,50 ms** |

La coletilla de la cámara no es pedantería. La primera versión de esta tabla
publicaba 15,98 / 28,58 / 36,26 / 65,56 ms, y esos números son correctos **para
la cámara del demo de la Fase 8** (D = 30, inclinación 0,055), que reproduce a
15,79 ms. Con la cámara de aquí, más lejos, menos rayos entran en la zona de
curvatura fuerte y el pase cuesta un **7,3 % menos**. Un tiempo publicado sin la
configuración que lo produce no es reproducible, y la revisión adversarial lo
cazó al no poder reproducirlo.

De ahí los dos modos, y la frontera está donde la pone el hardware, no el gusto:
**1440p es tiempo real** y acumula mientras la cámara está quieta; **4K no lo
es**, así que se rinde como fotografía: N muestras acumuladas y a fichero.
"""

import math
import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import Key, WindowConfig
from engine.render import CURVA_ACES, BloomPipeline, TonemapFeature
from engine.render.raymarch import (
    CINEMA_DISTANCE,
    CINEMA_EXPOSURE,
    CINEMA_INCLINATION,
    CINEMA_PHI_MAX,
    WGSL_FS_CINEMA,
    AccumulateFeature,
    RaymarchBlit,
    RaymarchFeature,
    SchwarzschildUniform,
    apply_cinema_bloom,
    jitter_halton,
)
from engine.rhi import TextureFormat
from engine.runtime import Engine

#: Presets. El par (pasos, φ_max) va junto **siempre**: el panel de la Fase 8
#: midió que con φ_max fijo los pasos no mueven la geometría entre 64 y 4096,
#: y que con dφ congelado φ_max la mueve cuatro órdenes de magnitud.
PRESETS = {
    "1440p": {
        "ancho": 2560,
        "alto": 1440,
        "pasos": 160,
        "phi_max": CINEMA_PHI_MAX,
        "muestras": 64,
    },
    "4k": {
        "ancho": 3840,
        "alto": 2160,
        "pasos": 256,
        "phi_max": 6.2 * math.pi,
        "muestras": 128,
    },
    "prueba": {
        "ancho": 1280,
        "alto": 720,
        "pasos": 160,
        "phi_max": CINEMA_PHI_MAX,
        "muestras": 16,
    },
}


class Cine:
    """La escena de cine: raymarch → acumulador → blit → ACES.

    Cuatro features y ninguna línea de WGSL aquí: las cuatro son del motor.
    """

    __slots__ = (
        "acumulador",
        "blit",
        "bloom",
        "distancia",
        "inclinacion",
        "raymarch",
        "tonemap",
        "uniforme",
    )

    def __init__(
        self,
        engine,
        *,
        ancho: int,
        alto: int,
        pasos: int,
        phi_max: float,
        distancia: float = CINEMA_DISTANCE,
        inclinacion: float = CINEMA_INCLINATION,
        exposicion: float = CINEMA_EXPOSURE,
        acumular: bool = True,
    ) -> None:
        gfx = engine.gfx
        self.distancia = distancia
        # Inclinación mayor que la del demo original (0,055): de más canto se ve
        # la imagen secundaria del disco por debajo del agujero, que es la parte
        # de la lente que hace que la imagen se lea como gravitatoria y no como
        # un anillo pintado.
        self.inclinacion = inclinacion
        self.uniforme = SchwarzschildUniform(pasos=pasos, phi_max=phi_max, exposicion=exposicion)
        self.raymarch = RaymarchFeature(
            gfx,
            fragment_wgsl=WGSL_FS_CINEMA,
            uniform=self.uniforme.datos,
            width=ancho,
            height=alto,
            fraction=1.0,  # nativo: un upscale difumina el anillo de fotones
            format=TextureFormat.RGBA32_FLOAT,
            label="gargantua",
        )
        # Con una muestra por posición el acumulador sería un pase que **copia**
        # —y uno caro: 11,11 ms medidos a 1440p, casi tanto como el raymarch—.
        # Se omite, y el blit lee del raymarch directamente.
        self.acumulador = AccumulateFeature(gfx, self.raymarch) if acumular else None
        fuente = self.acumulador if acumular else self.raymarch
        self.blit = RaymarchBlit(gfx, fuente, with_depth=True)
        self.bloom = BloomPipeline(
            gfx,
            engine.scene_target,
            threshold=0.72,
            knee=0.5,
            intensity=0.36,
            levels=4,
        )
        self.tonemap = TonemapFeature(
            gfx,
            engine.scene_target,
            exposure=1.0,
            curva=CURVA_ACES,
            dither=True,
            bloom=self.bloom,
        )
        for feature in (self.raymarch, self.acumulador, self.blit, self.tonemap):
            if feature is not None:
                engine.add_feature(feature)

    @property
    def muestras(self) -> int:
        return self.acumulador.muestras if self.acumulador is not None else 1

    @property
    def salida(self):
        """El target del que se lee la imagen: acumulado si lo hay, o la muestra."""
        return self.acumulador.target if self.acumulador is not None else self.raymarch.target

    def avanzar(self, dt: float, *, congelar: bool = True) -> None:
        """Prepara el frame siguiente.

        `congelar=True` deja la cámara quieta y solo mueve el jitter: es el modo
        fotografía, donde cada frame es **otra muestra del mismo encuadre**. Con
        `False`, la cámara orbita y el acumulador se reinicia cada frame, que es
        el modo tiempo real y cuesta la nitidez que la acumulación daba.
        """
        if not congelar:
            self.uniforme.avanzar(dt)
            if self.acumulador is not None:
                self.acumulador.reiniciar()
        objetivo = self.raymarch.target
        indice = self.acumulador.muestras if self.acumulador is not None else 0
        self.uniforme.actualizar(
            objetivo.width / max(objetivo.height, 1),
            distancia=self.distancia,
            inclinacion=self.inclinacion,
            jitter=jitter_halton(indice),
            resolucion=(objetivo.width, objetivo.height),
        )


def _motor(ancho: int, alto: int, *, ventana: tuple[int, int], fullscreen: bool = False) -> Engine:
    return Engine(
        EngineConfig(app_name="gargantua-cine", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(
            title="Gargantua — cine",
            width=ventana[0],
            height=ventana[1],
            fullscreen=fullscreen,
        ),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )


def fotografia(preset: str = "1440p", *, muestras: int | None = None, salida: str | None = None):
    """Acumula `muestras` frames del mismo encuadre y escribe un PNG.

    Devuelve el diccionario de la corrida con sus tiempos. La imagen se saca del
    **acumulador**, antes del tone mapping: guardar el HDR crudo y mapearlo
    aparte permite volver a revelarlo sin re-renderizar.
    """
    cfg = dict(PRESETS[preset])
    n = int(muestras if muestras is not None else cfg["muestras"])
    ancho, alto = cfg["ancho"], cfg["alto"]
    # La ventana va pequeña a propósito: lo que se está midiendo y guardando es
    # el target offscreen a resolución nativa, no lo que quepa en el escritorio.
    engine = _motor(ancho, alto, ventana=(960, 540))
    t0 = time.perf_counter()
    try:
        escena = Cine(engine, ancho=ancho, alto=alto, pasos=cfg["pasos"], phi_max=cfg["phi_max"])
        engine.start(scene=lambda w: None)
        engine.gfx.drain_gpu_timings()
        for _ in range(n):
            escena.avanzar(1 / 60, congelar=True)
            engine.step(1 / 60, tick=True)
        total_s = time.perf_counter() - t0
        gpu: dict[str, list[float]] = {}
        for muestra in engine.gfx.drain_gpu_timings():
            for etiqueta, ms in muestra.ms.items():
                gpu.setdefault(etiqueta, []).append(ms)
        hdr = escena.salida.read().astype(np.float64)
        ruta = salida or f"gargantua-{preset}-{n}sp.png"
        _escribir_png(ruta, hdr)
        return {
            "preset": preset,
            "resolucion": f"{ancho}x{alto}",
            "pasos": cfg["pasos"],
            "phi_max_pi": round(cfg["phi_max"] / math.pi, 4),
            "muestras": n,
            "segundos_totales": round(total_s, 3),
            "ms_por_muestra": round(total_s * 1e3 / max(n, 1), 3),
            "gpu_p50_por_pase_ms": {
                k: round(float(np.median(v)), 4) for k, v in sorted(gpu.items())
            },
            "gpu_timestamp_overflow": engine.gfx.gpu_timestamp_overflow,
            "hdr_max": round(float(hdr[:, :, :3].max()), 4),
            "hdr_p999": round(float(np.percentile(hdr[:, :, :3], 99.9)), 4),
            "salida": ruta,
        }
    finally:
        engine.close()


def _escribir_png(ruta: str, hdr: np.ndarray) -> None:
    """Revela el HDR con ACES y lo escribe. Sin dependencias de imagen.

    Se usa la **misma** fórmula que el shader —la referencia analítica de
    `engine.render.post`— para que el PNG y la pantalla no sean dos revelados
    distintos de la misma toma.
    """
    import struct
    import zlib

    from engine.render import aces_reference, srgb_encode

    con_bloom = apply_cinema_bloom(hdr, threshold=0.72, strength=0.36)
    ldr = srgb_encode(aces_reference(con_bloom))
    # Dither triangular ligero para romper bandas en el cielo oscuro.
    rng = np.random.default_rng(42)
    dither = rng.random(ldr.shape, dtype=np.float32) - rng.random(ldr.shape, dtype=np.float32)
    datos = np.clip(ldr * 255.0 + dither + 0.5, 0, 255).astype(np.uint8)
    alto, ancho = datos.shape[:2]
    filas = b"".join(b"\x00" + datos[y].tobytes() for y in range(alto))

    def trozo(tipo: bytes, cuerpo: bytes) -> bytes:
        return (
            struct.pack(">I", len(cuerpo))
            + tipo
            + cuerpo
            + struct.pack(">I", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF)
        )

    with open(ruta, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)))
        f.write(trozo(b"IDAT", zlib.compress(filas, 6)))
        f.write(trozo(b"IEND", b""))


def tiempo_real(
    *,
    ancho: int = 2560,
    alto: int = 1440,
    frames: int = 2000,
    pasos: int = 160,
    phi_max: float = CINEMA_PHI_MAX,
    muestras_por_posicion: int = 1,
    fullscreen: bool = False,
) -> dict:
    """Órbita continua a resolución nativa, con la cadena de cine.

    `muestras_por_posicion` es el compromiso, y va explícito porque no hay
    respuesta única: con **1** la cámara se mueve cada frame y cada frame es una
    muestra —fluido y con la escalera del anillo de fotones—; con **K** la
    cámara se queda quieta K frames acumulando y luego salta, así que la imagen
    sale K veces más limpia y el movimiento va a tirones de K frames.

    No hay reproyección temporal: acumular sobre una cámara que se mueve dejaría
    un rastro, y un rastro es peor que una escalera porque se lee como un error
    del render y no como un límite de muestreo.
    """
    engine = _motor(ancho, alto, ventana=(min(ancho, 1920), min(alto, 1080)), fullscreen=fullscreen)
    cpu: list[float] = []
    try:
        escena = Cine(
            engine,
            ancho=ancho,
            alto=alto,
            pasos=pasos,
            phi_max=phi_max,
            acumular=muestras_por_posicion > 1,
        )
        engine.start(scene=lambda w: None)
        engine.gfx.drain_gpu_timings()
        t0 = time.perf_counter()
        for i in range(frames):
            mueve = (i % max(muestras_por_posicion, 1)) == 0
            escena.avanzar(1 / 60, congelar=not mueve)
            stats = engine.step(1 / 60, tick=True)
            cpu.append(stats.python_total_ms)
            if engine.window is not None and engine.window.should_close:
                break
            if engine.input is not None and engine.input.state.pressed(Key.ESCAPE):
                break
        total = time.perf_counter() - t0
        gpu: dict[str, list[float]] = {}
        for muestra in engine.gfx.drain_gpu_timings():
            for etiqueta, ms in muestra.ms.items():
                gpu.setdefault(etiqueta, []).append(ms)
        hechos = len(cpu)
        return {
            "modo": "tiempo-real",
            "resolucion": f"{ancho}x{alto}",
            "pasos": pasos,
            "muestras_por_posicion": muestras_por_posicion,
            "frames": hechos,
            "segundos": round(total, 3),
            "fps": round(hechos / max(total, 1e-9), 2),
            "ms_por_frame": round(total * 1e3 / max(hechos, 1), 3),
            "python_total_p50_ms": round(float(np.median(cpu)), 4),
            "python_total_p99_ms": round(float(np.percentile(cpu, 99)), 4),
            "gpu_p50_por_pase_ms": {
                k: round(float(np.median(v)), 4) for k, v in sorted(gpu.items())
            },
            "gpu_timestamp_overflow": engine.gfx.gpu_timestamp_overflow,
        }
    finally:
        engine.close()


__all__ = ["PRESETS", "Cine", "fotografia", "tiempo_real"]
