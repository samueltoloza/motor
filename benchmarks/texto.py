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

# Contador REAL de atlas construidos, de cualquier `Fuente`. El criterio E leia
# `generaciones_atlas` de un overlay, que vale 1 por construccion porque el motor
# llama a `build()` una vez por feature: no podia fallar.
ATLAS_CONSTRUIDOS: list[int] = []
_construir_original = Fuente.construir_atlas


def _construir_contando(self, celda_px, **kw):
    ATLAS_CONSTRUIDOS.append(celda_px)
    return _construir_original(self, celda_px, **kw)


Fuente.construir_atlas = _construir_contando

ANCHO, ALTO = 1280, 720
PX_EM = 24
ORIGEN = (16.0, 12.0)
# PAR, obligatoriamente. Con 9 rondas alternando el orden dentro del par, cinco
# pares van ON->OFF y cuatro OFF->ON: la inversion NO compensa, y el sesgo se ve
# en el nulo, que salia 1,0659 en vez de ~1,00 con la diferencia pareada en
# 0,0157 ms. Un numero impar de rondas convierte la inversion de orden en un
# gesto.
RONDAS = 10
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
            width=ANCHO,
            height=ALTO,
            format=self.engine.gfx.surface_format,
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
        return (self.destino.read().copy() if leer else None), frame.draws, ms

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
    """Pareado de verdad, con inversion de orden DENTRO de cada par.

    La version anterior publicaba su cifra titular --0,2422 ms-- como resta de
    **dos lotes consecutivos** (todas las rondas ON, luego todas las OFF), que es
    exactamente lo que la Constitucion §4 prohibe por su nombre y lo que el
    diseno exige que sea pareado. La cantidad pareada da 0,2861 ms: un 46 % mas
    alta, con una deriva implicita entre lotes del +6,27 %, y el numero que se
    publicaba era el MINIMO de un abanico p10-p90 de 2,338x.

    Aqui la diferencia absoluta se toma DENTRO del par, que es donde la deriva se
    cancela, y los 9 valores crudos de cada brazo se publican. Sin publicarlos,
    nadie puede recalcular la dispersion ni comprobar el pareado: cuestan 30
    lineas de JSON.
    """
    texto = "REC 000123"
    paso = PX_EM * 1.15

    def on(h):
        h.limpiar()
        h.panel_rect(*ORIGEN, PX_EM * 11.0, PX_EM * 3.5)
        h.label(*ORIGEN, texto)
        h.label(ORIGEN[0], ORIGEN[1] + paso, "SIM  1.07 MS")
        h.label(ORIGEN[0], ORIGEN[1] + 2.0 * paso, "AGENTES 1000")

    def off(h):
        h.limpiar()
        h.panel_rect(*ORIGEN, PX_EM * 11.0, PX_EM * 3.5)

    def con_lineas(n):
        """ON mas `n` lineas EXTRA, apiladas sin solaparse.

        El control positivo anterior apilaba 24 etiquetas a un pixel de
        separacion: quads solapados, que el diseno prohibe, y un cociente de
        4,54x que esta un orden de magnitud por encima del efecto que se quiere
        detectar. Un control que solo demuestra que se ve un elefante no publica
        el suelo de deteccion; por eso aqui hay un BARRIDO.
        """

        def brazo(h):
            on(h)
            for k in range(n):
                h.label(ORIGEN[0], ORIGEN[1] + (3.0 + k) * paso, "AGENTES 1000")

        return brazo

    # Calentamiento largo y fuera de la muestra. Los crudos de la corrida
    # anterior bajaban de 1,107 a 0,748 ms a lo largo de las 9 rondas: la
    # plataforma seguia asentandose DENTRO de la ventana de medida, y eso es
    # justo lo que el pareado tiene que cancelar en vez de heredar.
    for _ in range(5):
        _ronda(arnes, on, FRAMES_POR_RONDA)

    def pareado(brazo_a, brazo_b):
        """Devuelve (cocientes, diferencias en ms, crudos_a, crudos_b)."""
        coc, dif, ca, cb = [], [], [], []
        for r in range(RONDAS):
            if r % 2 == 0:
                a = _ronda(arnes, brazo_a, FRAMES_POR_RONDA)
                b = _ronda(arnes, brazo_b, FRAMES_POR_RONDA)
            else:
                b = _ronda(arnes, brazo_b, FRAMES_POR_RONDA)
                a = _ronda(arnes, brazo_a, FRAMES_POR_RONDA)
            coc.append(a / b)
            dif.append(a - b)
            ca.append(a)
            cb.append(b)
        return coc, dif, ca, cb

    coc_r, dif_r, on_r, off_r = pareado(on, off)
    coc_n, dif_n, n_a, n_b = pareado(off, off)
    ic_real, ic_nulo = _ic_bootstrap(coc_r), _ic_bootstrap(coc_n)

    # Suelo de deteccion: barrido, no un unico control gigante.
    barrido = []
    for n in (1, 2, 4):
        c, d, _, _ = pareado(con_lineas(n), on)
        barrido.append(
            {
                "lineas_extra": n,
                "cociente_geometrico": round(_geo(c), 4),
                "diferencia_p50_ms": round(float(np.median(d)), 4),
                "separado_del_nulo": bool(_ic_bootstrap(c)[0] > ic_nulo[1]),
            }
        )

    # Tasa de falsos positivos: fraccion de RONDAS DEL NULO cuyo cociente cae por
    # encima del extremo inferior del IC del efecto real. Es decir, cuantas veces
    # una ronda sin efecto se confundiria con una con efecto.
    falsos = float(np.mean([1.0 if c >= ic_real[0] else 0.0 for c in coc_n]))

    return {
        "rondas": RONDAS,
        "frames_por_ronda": FRAMES_POR_RONDA,
        # --- LA CIFRA QUE MANDA: diferencia PAREADA, no resta de lotes ---
        "sobrecoste_pareado_p50_ms": round(float(np.median(dif_r)), 4),
        "sobrecoste_pareado_p10_p90_ms": [
            round(float(np.percentile(dif_r, q)), 4) for q in (10, 90)
        ],
        "sobrecoste_pareado_media_ms": round(float(np.mean(dif_r)), 4),
        # Se conserva la cifra por lotes SOLO para que la diferencia sea visible.
        "sobrecoste_por_lotes_p50_ms": round(float(np.median(on_r)) - float(np.median(off_r)), 4),
        "on_p50_ms": round(float(np.median(on_r)), 4),
        "off_p50_ms": round(float(np.median(off_r)), 4),
        "media_geometrica_on_off": round(_geo(coc_r), 4),
        "ic95_on_off": [round(ic_real[0], 4), round(ic_real[1], 4)],
        "media_geometrica_nulo": round(_geo(coc_n), 4),
        # El nulo en MILISEGUNDOS, que el cociente no da: tiene que salir ~0 ms.
        # Un nulo de cociente 1,00 con diferencia pareada de 0,2 ms significaria
        # que el pareado no cancela lo que dice cancelar.
        "nulo_pareado_p50_ms": round(float(np.median(dif_n)), 4),
        "nulo_pareado_p10_p90_ms": [round(float(np.percentile(dif_n, q)), 4) for q in (10, 90)],
        "ic95_nulo": [round(ic_nulo[0], 4), round(ic_nulo[1], 4)],
        "p10_p50_p90_cociente": [round(float(np.percentile(coc_r, q)), 4) for q in (10, 50, 90)],
        "tasa_de_falsos_positivos": round(falsos, 4),
        "suelo_de_deteccion": barrido,
        "nulo_en_1_00_mas_menos_0_10": abs(_geo(coc_n) - 1.0) <= 0.10,
        "solapa_con_el_nulo": not (ic_real[0] > ic_nulo[1] or ic_real[1] < ic_nulo[0]),
        # Los crudos. Sin ellos nadie puede recalcular nada.
        "crudos_on_ms": [round(x, 5) for x in on_r],
        "crudos_off_ms": [round(x, 5) for x in off_r],
        "crudos_cocientes": [round(x, 5) for x in coc_r],
        "crudos_nulo_a_ms": [round(x, 5) for x in n_a],
        "crudos_nulo_b_ms": [round(x, 5) for x in n_b],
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


def criterio_e(arnes: Arnes, construidos_al_montar: int) -> dict:
    """Cuenta los atlas que se construyen DE VERDAD, y dibuja los tres cuerpos.

    `generaciones_atlas` de un overlay vale 1 por construccion. El observable
    honrado es: cuantas veces se llamo a `construir_atlas` mientras se dibujaban
    los tres cuerpos, y si el mismo atlas sirve para los tres.
    """
    antes = len(ATLAS_CONSTRUIDOS)
    for px in (16, 24, 32):
        arnes.hud.px_em = px
        arnes.frame(
            lambda h: (
                h.limpiar(),
                h.panel_rect(0, 0, ANCHO, ALTO),
                h.label(*ORIGEN, "REC 000123"),
            ),
            leer=False,
        )
    arnes.hud.px_em = PX_EM
    durante = len(ATLAS_CONSTRUIDOS) - antes
    atlas = _construir_original(arnes.fuente, 32)["atlas"]
    tinta = float((atlas > 127).mean())
    return {
        "atlas_construidos_al_montar": construidos_al_montar,
        "atlas_construidos_al_dibujar_tres_cuerpos": durante,
        "generaciones_de_atlas_del_overlay": arnes.hud.generaciones_atlas,
        "fraccion_de_tinta_del_atlas": round(tinta, 6),
        "cumple": construidos_al_montar == 1 and durante == 0 and tinta > 0.0,
    }


# -- criterio A (barrido) -----------------------------------------------------


def criterio_a_barrido(arnes: Arnes) -> dict:
    """El barrido que el informe afirmaba y el repositorio no podia producir.

    Las siete llamadas a `criterio_a()` del repositorio usaban la MISMA cadena,
    `'SIM 1.07 MS'`, que tiene 9 componentes. El informe publicaba «3 cadenas x 3
    cuerpos» y «9/9 y 12/12»: ninguna de las dos cosas era ejecutable. Aqui se
    barren tres cadenas de conteo distinto por tres cuerpos.
    """
    f = arnes.fuente
    filas = []
    for texto in ("SIM 1.07 MS", "FPS 60 | 100%", "AGENTES 20000"):
        for px in (16, 24, 32):
            arnes.hud.px_em = px
            img, _, _ = arnes.frame(
                lambda h, t=texto: (
                    h.limpiar(),
                    h.panel_rect(0, 0, ANCHO, ALTO),
                    h.label(*ORIGEN, t),
                )
            )
            r = criterio_a(img, texto, f, origen_px=ORIGEN, px_em=px)
            filas.append(
                {
                    "texto": texto,
                    "px_em": px,
                    "a1_px": round(r["a1_px"], 4),
                    "a1_p50_px": round(r["a1_p50_px"], 4),
                    "a2_manchas": r["a2_manchas"],
                    "a2_esperadas": r["a2_esperadas"],
                    "a2_ok": r["a2_ok"],
                    "a3_masa": round(r["a3_masa"], 4),
                    "a3_cociente_mediano": round(r["a3_cociente_mediano"], 4),
                }
            )
    arnes.hud.px_em = PX_EM
    a1 = [x["a1_px"] for x in filas]
    a3 = [x["a3_masa"] for x in filas]
    return {
        "filas": filas,
        "cadenas": 3,
        "cuerpos": 3,
        "conteos_de_componentes": sorted({x["a2_esperadas"] for x in filas}),
        "a1_max_px": round(max(a1), 4),
        "a1_p50_px": round(float(np.median(a1)), 4),
        "a3_max": round(max(a3), 4),
        "a2_todas_ok": all(x["a2_ok"] for x in filas),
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
        construidos_al_montar = len(ATLAS_CONSTRUIDOS)
        salida = {
            "adaptador": arnes.engine.gfx.adapter.name,
            "px_em": PX_EM,
            "estado_termico": "no controlado; portatil pasivo",
            "A": criterio_a_barrido(arnes),
            "B": criterio_b(arnes),
            "E": criterio_e(arnes, construidos_al_montar),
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
