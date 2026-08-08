"""S19b — ¿llega C multihilo al presupuesto, o hace falta la GPU?

S19 dejó el fork abierto con una incógnita concreta: el kernel en C era de **un
solo hilo y escalar**, así que su 3,63–5,22 ms no era el techo de la vía nativa
sino su suelo. Esta máquina tiene 8 hilos lógicos (4 núcleos).

La pregunta es una y tiene umbral: **si C multihilo baja de ~1,6 ms**, la física
deja de ser el problema sin romper el ECS, y la Fase 11 se puede hacer en C. Si
no, el fork se decide a favor de la GPU con su coste ya conocido.

Y una trampa que hay que cerrar antes de creerse cualquier aceleración: el
reparto por hilos **no puede cambiar el resultado**. Se comprueba contra el
kernel de un hilo, que a su vez ya está verificado contra numpy.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s19b_c_multihilo`
"""

import ctypes
import json
import statistics
import time

import numpy as np
from benchmarks.s19_techo_nativo import (
    AGENTES,
    DLL,
    PASADAS,
    RADIO,
    ColisionNativa,
    Stats,
    _mundo,
    _posiciones,
    compilar,
)

HILOS = (1, 2, 4, 8)
RONDAS = 40


class ColisionNativaMt(ColisionNativa):
    """El mismo envoltorio, con el pool de acumuladores por hilo."""

    def __init__(self, lib, *, n, cells_x, cells_z, hilos_max: int) -> None:
        super().__init__(lib, n=n, cells_x=cells_x, cells_z=cells_z)
        self._mt = lib.colision_resolver_mt
        self._mt.restype = None
        self._mt.argtypes = [
            ctypes.POINTER(ctypes.c_float),  # px
            ctypes.POINTER(ctypes.c_float),  # pz
            ctypes.c_int32,  # stride
            ctypes.c_int32,  # n
            ctypes.c_float,  # origin_x
            ctypes.c_float,  # origin_z
            ctypes.c_float,  # celda
            ctypes.c_int32,  # cells_x
            ctypes.c_int32,  # cells_z
            ctypes.c_float,  # diametro
            ctypes.c_int32,  # pasadas
            ctypes.c_int32,  # hilos
            ctypes.POINTER(ctypes.c_int32),  # cursor
            ctypes.POINTER(ctypes.c_int32),  # inicio
            ctypes.POINTER(ctypes.c_int32),  # orden
            ctypes.POINTER(ctypes.c_int32),  # celda_de
            ctypes.POINTER(ctypes.c_float),  # acc_pool
            ctypes.POINTER(Stats),
        ]
        # n × hilos × 2 floats. Con 20.000 agentes y 8 hilos son 1,22 MiB: el
        # precio de no usar candados ni atómicos.
        self._pool = np.zeros(n * hilos_max * 2, dtype=np.float32)

    def step_mt(self, pos, *, origin, celda, diametro, pasadas, hilos) -> Stats:
        st = Stats()
        base = pos.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        columna_z = ctypes.cast(
            ctypes.addressof(base.contents) + 2 * ctypes.sizeof(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        )
        self._mt(
            base,
            columna_z,
            ctypes.c_int32(3),
            ctypes.c_int32(len(pos)),
            ctypes.c_float(origin[0]),
            ctypes.c_float(origin[1]),
            ctypes.c_float(celda),
            ctypes.c_int32(self.cells_x),
            ctypes.c_int32(self.cells_z),
            ctypes.c_float(diametro),
            ctypes.c_int32(pasadas),
            ctypes.c_int32(hilos),
            self._p(self._cursor, ctypes.c_int32),
            self._p(self._inicio, ctypes.c_int32),
            self._p(self._orden, ctypes.c_int32),
            self._p(self._celda, ctypes.c_int32),
            self._p(self._pool),
            ctypes.byref(st),
        )
        return st


def main() -> int:
    ok, motivo = compilar()
    if not ok:
        print(json.dumps({"compilacion": "FALLA", "motivo": motivo}, indent=2, ensure_ascii=False))
        return 1

    lib = ctypes.CDLL(str(DLL))
    mundo = _mundo()
    rng = np.random.default_rng(7)
    base = _posiciones(rng)
    nat = ColisionNativaMt(
        lib,
        n=AGENTES,
        cells_x=mundo._grid.cells_x,
        cells_z=mundo._grid.cells_z,
        hilos_max=max(HILOS),
    )
    origen = (float(mundo._grid.origin[0]), float(mundo._grid.origin[1]))
    celda = float(mundo._grid.cell_size)
    kw = dict(origin=origen, celda=celda, diametro=2.0 * RADIO, pasadas=PASADAS)

    # --- equivalencia: el reparto por hilos no puede cambiar el resultado ----
    referencia = base.copy()
    nat.step(referencia, **kw)  # un hilo, ya verificado contra numpy en S19
    equivalencia = {}
    for h in HILOS:
        p = base.copy()
        st = nat.step_mt(p, **kw, hilos=h)
        d = float(np.abs(p - referencia).max())
        equivalencia[f"{h}_hilos"] = {
            "desviacion_max_vs_1_hilo": float(f"{d:.3e}"),
            "resueltos": int(st.resueltos),
            "candidatos": int(st.candidatos),
        }

    # --- tiempos: pareado, alternando, con número PAR de rondas -------------
    escenas = {h: base.copy() for h in HILOS}
    for h in HILOS:  # mismo calentamiento para todos
        for _ in range(10):
            nat.step_mt(escenas[h], **kw, hilos=h)

    tiempos: dict[int, list[float]] = {h: [] for h in HILOS}
    for k in range(RONDAS):
        orden = list(HILOS) if k % 2 == 0 else list(reversed(HILOS))
        for h in orden:
            t0 = time.perf_counter()
            nat.step_mt(escenas[h], **kw, hilos=h)
            tiempos[h].append((time.perf_counter() - t0) * 1e3)

    p50 = {h: statistics.median(v) for h, v in tiempos.items()}
    salida = {
        "escala": {"agentes": AGENTES, "pasadas": PASADAS, "hilos_logicos_de_la_maquina": 8},
        "p50_ms": {f"{h}_hilos": round(p50[h], 4) for h in HILOS},
        "p99_ms": {
            f"{h}_hilos": round(float(np.percentile(tiempos[h], 99)), 4) for h in HILOS
        },
        "aceleracion_vs_1_hilo": {f"{h}_hilos": round(p50[1] / p50[h], 2) for h in HILOS},
        "equivalencia_vs_1_hilo": equivalencia,
        "referencias": {
            "numpy_p50_ms": "12,19-18,14 (S19)",
            "gpu_tres_pasadas_ms": 0.6474,
            "presupuesto_de_la_fase_ms": 6.0,
            "resto_de_simulacion_que_no_es_fisica_ms": 5.16,
        },
        "rondas": RONDAS,
        "estado_termico": "no controlado; portatil pasivo",
    }
    mejor = min(p50, key=lambda h: p50[h])
    salida["veredicto"] = {
        "mejor_configuracion": f"{mejor} hilos",
        "mejor_p50_ms": round(p50[mejor], 4),
        "frame_estimado_con_esta_fisica_ms": round(p50[mejor] + 5.16, 4),
        "cierra_el_presupuesto_de_6ms": bool(p50[mejor] + 5.16 <= 6.0),
    }
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
