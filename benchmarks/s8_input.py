"""Spike S8 — coste de la entrada por frame (Fase 5b).

El criterio 5 de la fase pide medir ``input_ms`` **como delta** sobre el
``events_ms`` de hoy, no en absoluto: el bombeo de la cola del SO ya existía y
lo que la fase añade es la consolidación.

Mide tres cosas y las compara de forma pareada (Constitución §4.2):

1. ``update()`` en vacío: el coste fijo por frame, que es el que se paga
   siempre aunque nadie toque el teclado.
2. ``update()`` con N eventos anotados: verifica que el coste es **lineal en
   eventos**, que es lo que obliga a tener tope y plan de descarte.
3. El sondeo de 100 teclas con ``glfw.get_key``, para dejar por escrito que la
   alternativa **cabía** en presupuesto: lo que la descarta es la corrección,
   no el coste.

JSON en la última línea.
"""

import gc
import json
import statistics
import time

import glfw

from engine.platform import Key
from engine.platform.input import Input

REPS = 400
RONDAS = 3


class _VentanaFalsa:
    _handle = None


def _sin_registro(*_args) -> None:
    return None


def pareado(fn_a, fn_b, reps: int = REPS) -> tuple[float, float, float]:
    """Alternando muestra a muestra e invirtiendo el orden intra-par."""
    for _ in range(30):
        fn_a()
        fn_b()
    a_s, b_s, ratios = [], [], []
    gc.disable()
    try:
        for rep in range(reps):
            if rep % 2:
                t0 = time.perf_counter()
                fn_b()
                t_b = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_a()
                t_a = time.perf_counter() - t0
            else:
                t0 = time.perf_counter()
                fn_a()
                t_a = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_b()
                t_b = time.perf_counter() - t0
            a_s.append(t_a)
            b_s.append(t_b)
            if t_b > 0:
                ratios.append(t_a / t_b)
    finally:
        gc.enable()
    return statistics.median(a_s) * 1e6, statistics.median(b_s) * 1e6, statistics.median(ratios)


def perfil(fn, reps: int = REPS) -> tuple[float, float, float]:
    for _ in range(30):
        fn()
    m = []
    gc.disable()
    try:
        for _ in range(reps):
            t0 = time.perf_counter()
            fn()
            m.append((time.perf_counter() - t0) * 1e6)
    finally:
        gc.enable()
    s = sorted(m)
    return statistics.median(s), s[int(0.99 * len(s)) - 1], s[-1]


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    originales = {
        n: getattr(glfw, n)
        for n in (
            "set_key_callback",
            "set_mouse_button_callback",
            "set_cursor_pos_callback",
            "set_cursor_enter_callback",
            "set_scroll_callback",
            "set_window_focus_callback",
            "set_window_iconify_callback",
            "get_window_attrib",
        )
    }
    for n in originales:
        setattr(glfw, n, _sin_registro)
    try:
        glfw.get_window_attrib = lambda _, atributo: atributo == glfw.FOCUSED
        inp = Input(_VentanaFalsa())

        def vacio() -> None:
            inp.update()

        def nada() -> None:
            pass

        p50_vacio, p99_vacio, max_vacio = perfil(vacio)
        coste_fijo, _, _ = pareado(vacio, nada)

        # Coste con eventos: un humano teclea 5–10 por frame como mucho.
        por_carga: dict[str, float] = {}
        for eventos in (0, 8, 64, 512):

            def con_eventos(n=eventos) -> None:
                for i in range(n):
                    inp._on_key(None, int(Key.A) + (i % 20), 0, glfw.PRESS, 0)
                inp.update()

            por_carga[str(eventos)] = round(perfil(con_eventos, reps=200)[0], 2)

    finally:
        for n, fn in originales.items():
            setattr(glfw, n, fn)

    # El sondeo que NO se usa, medido para dejar el número por escrito. Exige
    # una ventana REAL: con glfw sin inicializar, get_key devuelve por la ruta
    # de error y se mediría el manejo del error, no el sondeo. Se abre oculta.
    sondeo_p50 = -1.0
    if glfw.init():
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        glfw.window_hint(glfw.CLIENT_API, glfw.NO_API)
        ventana = glfw.create_window(64, 64, "s8", None, None)
        if ventana:
            claves = list(range(int(Key.A), int(Key.A) + 100))

            def sondeo_100() -> None:
                for k in claves:
                    glfw.get_key(ventana, k)

            sondeo_p50 = round(perfil(sondeo_100, reps=200)[0], 2)
            glfw.destroy_window(ventana)
        glfw.terminate()

    marginal = (por_carga["512"] - por_carga["0"]) / 512
    return {
        "spike": "S8",
        "update_vacio_p50_us": round(p50_vacio, 3),
        "update_vacio_p99_us": round(p99_vacio, 3),
        "update_vacio_max_us": round(max_vacio, 3),
        "coste_fijo_pareado_us": round(coste_fijo, 3),
        "us_por_carga_de_eventos": por_carga,
        "us_por_evento_marginal": round(marginal, 4),
        "sondeo_100_teclas_us": sondeo_p50,
        "presupuesto_resto_ms": 1.5,
        "porcentaje_del_resto": round(p50_vacio / 1500.0 * 100, 3),
        "nota_marginal": (
            "us_por_evento_marginal mide el CUERPO Python del callback, no el "
            "evento completo: el arnés invoca _on_key directamente y salta el "
            "trampolín de ctypes, que el panel midió 18,6x más caro. El coste "
            "real por evento del SO es ese factor por encima."
        ),
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S8 · update() en vacío: p50 {r['update_vacio_p50_us']} µs · "
        f"p99 {r['update_vacio_p99_us']} · max {r['update_vacio_max_us']} "
        f"({r['porcentaje_del_resto']} % de la partida «resto»)"
    )
    print(
        f"  coste por carga de eventos (µs): {r['us_por_carga_de_eventos']} · "
        f"marginal {r['us_por_evento_marginal']} µs/evento"
    )
    print(json.dumps(r))
