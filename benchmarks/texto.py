"""Banco de la Fase 9: criterios B, C, D, E y F, y los saboteadores del G.

Se ejecuta con `.venv\\Scripts\\python.exe -m benchmarks.texto`. Necesita GPU y
escritorio: todo lo que hay aquí mide el camino real, no un modelo de él.

El criterio A no está aquí porque vive en `tests/test_texto.py`, donde 21 de sus
25 comprobaciones corren **sin GPU** contra verdad conocida.
"""

import gc
import json
import statistics
import time
import tracemalloc

import numpy as np
from benchmarks._verificar_texto import (
    _luminancia,
    criterio_a,
    decodificar,
    nivel_de_fondo,
)

from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.platform import WindowConfig
from engine.render import OffscreenTarget, TextOverlayFeature
from engine.rhi import DepthAttachment, TextureFormat, TextureUsage
from engine.runtime import Engine
from engine.text import Fuente
from engine.text import fuente as fmod

ANCHO, ALTO = 1280, 720
PX_EM = 24
ORIGEN = (16.0, 12.0)
RONDAS = 9
FRAMES_POR_RONDA = 40


class Arnes:
    """Motor con ventana y un destino fuera de pantalla que se puede releer."""

    def __init__(self) -> None:
        self.engine = Engine(
            EngineConfig(app_name="texto-banco", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="texto-banco", width=ANCHO, height=ALTO),
            headless=False,
        )
        self.hud = TextOverlayFeature(self.engine.gfx, ancho=ANCHO, alto=ALTO, px_em=PX_EM)
        self.engine.add_feature(self.hud)
        self.engine.start(scene=lambda w: None)
        self.destino = OffscreenTarget(
            self.engine.gfx,
            ancho=ANCHO,
            alto=ALTO,
            formato=self.engine.gfx.surface_format,
            label="banco",
        )
        self.prof = self.engine.gfx.create_texture(
            width=ANCHO,
            height=ALTO,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="banco-prof",
        )
        self.fuente = Fuente()

    def frame(self, componer, *, leer: bool = True):
        """Un frame completo. Devuelve (imagen o None, draws, ms de CPU)."""
        t0 = time.perf_counter()
        componer(self.hud)
        frame = self.engine.gfx.begin_frame()
        if frame is None:
            return None, 0, 0.0
        self.hud.extract(frame)
        paso = frame.render_pass(
            colors=(self.destino.attachment(),),
            depth=DepthAttachment(texture=self.prof),
            label="banco",
        )
        self.hud.render(paso)
        paso.end()
        frame.finish()
        ms = (time.perf_counter() - t0) * 1e3
        return (self.destino.leer().copy() if leer else None), frame.draws, ms

    def cerrar(self) -> None:
        self.engine.close()


def _tinta(img: np.ndarray) -> float:
    """Fracción de píxeles que se separan del panel. **El criterio B la exige.**

    Sin ella pasaban dos sistemas rotos: el que emite 0 quads pero llama a `draw`
    (draws constante, tinta 0) y el que no llama (draws 0, que también es
    constante).
    """
    lum = _luminancia(img)
    return float((lum > nivel_de_fondo(img) + 8.0).mean())


# Glifos por linea. A 24 px/em cada celda mide 20,6 px, asi que 58 llenan 1.195
# de los 1.280 de ancho. Sin repartir en lineas, la tinta de 100 y de 1.000
# glifos salia IDENTICA (0,009758): el resto se dibujaba fuera de pantalla y el
# observable estaba saturado, o sea que no observaba.
POR_LINEA = 58


def _lineas_de(n: int) -> list[str]:
    utiles = "SIM107MSFPS60AGENTES1000REC000123"
    seq = (utiles * (n // len(utiles) + 1))[:n]
    return [seq[i : i + POR_LINEA] for i in range(0, n, POR_LINEA)]


# -- criterio B ---------------------------------------------------------------


def criterio_b(arnes: Arnes) -> dict:
    filas = []
    for n in (10, 100, 1000):
        lineas = _lineas_de(n)

        def componer(h, ls=lineas):
            h.limpiar()
            h.panel_rect(0, 0, ANCHO, ALTO)
            for k, linea in enumerate(ls):
                h.label(ORIGEN[0], ORIGEN[1] + k * PX_EM * 1.15, linea)

        img, draws, _ = arnes.frame(componer)
        filas.append(
            {
                "glifos": n,
                "lineas": len(lineas),
                "glifos_no_vacios": sum(1 for linea in lineas for c in linea if c != " "),
                "draws": draws,
                "instancias": arnes.hud.instancias,
                "tinta": round(_tinta(img), 6),
            }
        )
    # Control (iii) del criterio F: draws > 0 y CERO tinta.
    img, draws, _ = arnes.frame(lambda h: (h.limpiar(), h.panel_rect(0, 0, ANCHO, ALTO)))
    vacio = {"draws": draws, "instancias": arnes.hud.instancias, "tinta": round(_tinta(img), 6)}
    ok = (
        len({f["draws"] for f in filas}) == 1
        and all(f["draws"] == 1 for f in filas)
        and all(f["instancias"] == f["glifos_no_vacios"] + 1 for f in filas)
        and all(f["tinta"] > 0 for f in filas)
    )
    return {"filas": filas, "pase_vacio": vacio, "cumple": ok}


# -- criterio C ---------------------------------------------------------------


def _geo(xs: list[float]) -> float:
    return float(np.exp(np.mean(np.log(xs))))


def _ic_bootstrap(xs: list[float], n: int = 4000, semilla: int = 5) -> tuple[float, float]:
    rng = np.random.default_rng(semilla)
    a = np.asarray(xs, dtype=np.float64)
    muestras = np.exp(np.log(a[rng.integers(0, len(a), (n, len(a)))]).mean(axis=1))
    return float(np.percentile(muestras, 2.5)), float(np.percentile(muestras, 97.5))


def _ronda(arnes: Arnes, componer, frames: int) -> float:
    ms = [arnes.frame(componer, leer=False)[2] for _ in range(frames)]
    return statistics.median(ms)


_ABSOLUTOS: dict[str, list[float]] = {}


def criterio_c(arnes: Arnes) -> dict:
    """Pareado con inversión de orden dentro de cada par (Constitución §4)."""
    texto = "REC 000123"

    def on(h):
        h.limpiar()
        h.panel_rect(*ORIGEN, PX_EM * 11.0, PX_EM * 3.5)
        h.label(*ORIGEN, texto)
        h.label(ORIGEN[0], ORIGEN[1] + PX_EM * 1.15, "SIM  1.07 MS")
        h.label(ORIGEN[0], ORIGEN[1] + PX_EM * 2.30, "AGENTES 1000")

    def off(h):
        h.limpiar()
        h.panel_rect(*ORIGEN, PX_EM * 11.0, PX_EM * 3.5)

    for _ in range(3):  # calentamiento, fuera de la muestra
        _ronda(arnes, on, 10)

    def pareado(brazo_a, brazo_b) -> list[float]:
        coc = []
        for r in range(RONDAS):
            if r % 2 == 0:
                a = _ronda(arnes, brazo_a, FRAMES_POR_RONDA)
                b = _ronda(arnes, brazo_b, FRAMES_POR_RONDA)
            else:
                b = _ronda(arnes, brazo_b, FRAMES_POR_RONDA)
                a = _ronda(arnes, brazo_a, FRAMES_POR_RONDA)
            coc.append(a / b)
        return coc

    def medir_absoluto(nombre, brazo):
        _ABSOLUTOS[nombre] = [_ronda(arnes, brazo, FRAMES_POR_RONDA) for _ in range(RONDAS)]

    medir_absoluto("on", on)
    medir_absoluto("off", off)
    reales = pareado(on, off)
    nulos = pareado(off, off)
    # Control positivo: un sobrecoste CONOCIDO, para publicar el suelo de
    # deteccion ANTES del resultado. Sin el, un cociente de 1,00 no distingue
    # «no cuesta nada» de «el banco no ve nada».
    def caro(h):
        off(h)
        for k in range(24):
            h.label(ORIGEN[0], ORIGEN[1] + k * 1.0, "AGENTES 1000")

    controles = pareado(caro, off)
    ic_real, ic_nulo = _ic_bootstrap(reales), _ic_bootstrap(nulos)
    return {
        "rondas": RONDAS,
        "frames_por_ronda": FRAMES_POR_RONDA,
        # El cociente solo no basta: 1,62x sobre un frame casi vacio puede ser
        # una decima de milisegundo. El criterio pide MILISEGUNDOS.
        "on_p50_ms": round(statistics.median(_ABSOLUTOS["on"]), 4),
        "off_p50_ms": round(statistics.median(_ABSOLUTOS["off"]), 4),
        "sobrecoste_p50_ms": round(
            statistics.median(_ABSOLUTOS["on"]) - statistics.median(_ABSOLUTOS["off"]), 4
        ),
        "media_geometrica_on_off": round(_geo(reales), 4),
        "ic95_on_off": [round(ic_real[0], 4), round(ic_real[1], 4)],
        "media_geometrica_nulo": round(_geo(nulos), 4),
        "ic95_nulo": [round(ic_nulo[0], 4), round(ic_nulo[1], 4)],
        "control_positivo": round(_geo(controles), 4),
        "p10_p50_p90_on_off": [round(np.percentile(reales, q), 4) for q in (10, 50, 90)],
        "nulo_en_1_00_mas_menos_0_10": abs(_geo(nulos) - 1.0) <= 0.10,
        "solapa_con_el_nulo": not (ic_real[0] > ic_nulo[1] or ic_real[1] < ic_nulo[0]),
    }


# -- criterio D ---------------------------------------------------------------


def criterio_d(arnes: Arnes) -> dict:
    texto = "REC 000123"

    def componer(h):
        h.limpiar()
        h.panel_rect(*ORIGEN, PX_EM * 11.0, PX_EM * 3.5)
        h.label(*ORIGEN, texto)
        h.label(ORIGEN[0], ORIGEN[1] + PX_EM * 1.15, "SIM  1.07 MS")
        h.label(ORIGEN[0], ORIGEN[1] + PX_EM * 2.30, "AGENTES 1000")

    for _ in range(20):
        arnes.frame(componer, leer=False)
    gc.collect()
    picos, netos = [], []
    tracemalloc.start()
    for _ in range(60):
        tracemalloc.reset_peak()
        antes = tracemalloc.get_traced_memory()[0]
        arnes.frame(componer, leer=False)
        actual, pico = tracemalloc.get_traced_memory()
        picos.append(pico - antes)
        netos.append(actual - antes)
    tracemalloc.stop()
    return {
        "pico_por_frame_bytes_p50": int(statistics.median(picos)),
        "pico_por_frame_bytes_max": int(max(picos)),
        "neto_por_frame_bytes_p50": int(statistics.median(netos)),
        "frames": len(picos),
    }


# -- criterio E ---------------------------------------------------------------


def criterio_e(arnes: Arnes) -> dict:
    atlas = arnes.fuente.construir_atlas(32)["atlas"]
    return {
        "generaciones_de_atlas": arnes.hud.generaciones_atlas,
        "fraccion_de_tinta_del_atlas": round(float((atlas > 127).mean()), 6),
        "cumple": arnes.hud.generaciones_atlas == 1 and float((atlas > 127).mean()) > 0.0,
    }


# -- criterio F ---------------------------------------------------------------


def criterio_f(arnes: Arnes) -> dict:
    """Las tres corrupciones, **diciendo cuál caza cuál**.

    Regla de la Fase 7: la que no separa por 2× en el estadístico que el criterio
    usa no cuenta como cazada.
    """
    f = arnes.fuente
    texto = "SIM 1.07 MS"

    def sano(h):
        h.limpiar()
        h.panel_rect(0, 0, ANCHO, ALTO)
        h.label(*ORIGEN, texto)

    def indice_desplazado(h):
        # Cada glifo se sustituye por el SIGUIENTE del orden de la fuente.
        corrido = "".join(
            " " if c == " " else fmod._ORDEN[(fmod._ORDEN.index(c) + 1) % len(fmod._ORDEN)]
            for c in texto
        )
        h.limpiar()
        h.panel_rect(0, 0, ANCHO, ALTO)
        h.label(*ORIGEN, corrido)

    def avance_cero(h):
        h.limpiar()
        h.panel_rect(0, 0, ANCHO, ALTO)
        for c in texto:
            if c != " ":
                h.label(*ORIGEN, c)

    def quad_vacio(h):
        h.limpiar()
        h.panel_rect(0, 0, ANCHO, ALTO)

    img0, draws0, _ = arnes.frame(sano)
    r0 = criterio_a(img0, texto, f, origen_px=ORIGEN, px_em=PX_EM)
    salida = {
        "nulo": {
            "a1_px": round(r0["a1_px"], 4),
            "a2_manchas": r0["a2_manchas"],
            "a3_masa": round(r0["a3_masa"], 4),
            "draws": draws0,
            "tinta": round(_tinta(img0), 6),
        }
    }
    for nombre, fn, caza in (
        ("i_indice_desplazado", indice_desplazado, "A1"),
        ("ii_avance_cero", avance_cero, "A2"),
        ("iii_quad_vacio", quad_vacio, "B"),
    ):
        img, draws, _ = arnes.frame(fn)
        r = criterio_a(img, texto, f, origen_px=ORIGEN, px_em=PX_EM)
        salida[nombre] = {
            "caza": caza,
            "a1_px": round(r["a1_px"], 4),
            "a1_cociente": round(r["a1_px"] / r0["a1_px"], 3),
            "a2_manchas": r["a2_manchas"],
            "a2_esperadas": r["a2_esperadas"],
            "a2_cociente": round(max(r["a2_manchas"], 1) / max(r0["a2_manchas"], 1), 3),
            "a3_masa": round(r["a3_masa"], 4),
            "a3_cociente": round(r["a3_masa"] / r0["a3_masa"], 3),
            "draws": draws,
            "tinta": round(_tinta(img), 6),
        }
    salida["i_cazada"] = salida["i_indice_desplazado"]["a1_cociente"] >= 2.0
    salida["ii_cazada"] = (
        salida["ii_avance_cero"]["a2_manchas"] != salida["ii_avance_cero"]["a2_esperadas"]
    )
    salida["iii_cazada"] = salida["iii_quad_vacio"]["draws"] > 0 and (
        salida["iii_quad_vacio"]["tinta"] == 0.0
    )
    return salida


# -- saboteadores del criterio G ----------------------------------------------


def saboteadores_g(arnes: Arnes) -> dict:
    """Los cuatro sistemas que el observable de G tiene que separar."""
    f = arnes.fuente
    xd = ORIGEN[0] + 4 * f.avance * PX_EM
    contador = [100 + (i * 7) // 3 for i in range(120)]  # sube, con repeticiones

    def corre(pinta) -> dict:
        leidos, desajustes, valores = 0, 0, set()
        for i, v in enumerate(contador):
            texto = f"REC {pinta(i, v):06d}"
            img, _, _ = arnes.frame(
                lambda h, t=texto: (
                    h.limpiar(),
                    h.panel_rect(ORIGEN[0] - 8, ORIGEN[1] - 8, PX_EM * 11.0, PX_EM * 2.0),
                    h.label(*ORIGEN, t),
                )
            )
            leido = decodificar(img, 6, f, origen_px=(xd, ORIGEN[1]), px_em=PX_EM)
            leidos += 1
            valores.add(leido)
            if leido != f"{v:06d}":
                desajustes += 1
        return {
            "frames": leidos,
            "valores_distintos": len(valores),
            "desajustes": desajustes,
            "tasa": round(desajustes / max(leidos, 1), 4),
        }

    return {
        "sano": corre(lambda i, v: v),
        "congelado": corre(lambda i, v: contador[0]),
        "desfasado": corre(lambda i, v: contador[max(i - 1, 0)]),
        "equivocado": corre(lambda i, v: v * 2),
    }


def main() -> dict:
    configure_logging()
    arnes = Arnes()
    try:
        salida = {
            "adaptador": arnes.engine.gfx.adapter.name,
            "px_em": PX_EM,
            "estado_termico": "no controlado; portatil pasivo",
            "B": criterio_b(arnes),
            "E": criterio_e(arnes),
            "F": criterio_f(arnes),
            "G_saboteadores": saboteadores_g(arnes),
            "D": criterio_d(arnes),
            "C": criterio_c(arnes),
        }
    finally:
        arnes.cerrar()
    texto = json.dumps(salida, indent=1)
    with open("docs/fase9-banco.json", "w", encoding="utf-8") as fh:
        fh.write(texto)
    print(texto)
    return salida


if __name__ == "__main__":
    main()
