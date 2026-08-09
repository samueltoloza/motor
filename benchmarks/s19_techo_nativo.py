"""S19 — el mismo kernel de colisión, fusionado, en C. Contra numpy y contra la GPU.

La enmienda 1 del ADR-0002 permite el Nivel C **cuando el banco demuestre que
Python es el cuello**. S18 lo demostró y dijo además de qué clase es el techo:
el 34 % del frame de colisión se va en materializar una lista de pares de
**0,27 MiB** — no es ancho de banda, es coste por operación de numpy.

Este spike mide si desaparece cuando nadie materializa nada. Compara **tres
implementaciones de la misma física**:

| Vía | Cómo evita la lista |
|---|---|
| numpy (hoy) | no la evita: la construye entera cada pasada |
| C fusionado | recorre celdas y resuelve en el mismo bucle, sin asignar |
| GPU compute (S17a) | igual, dentro del kernel — **1,4374 ms** medidos |

Y **no basta con que sea rápido**: el ADR-0002 exige que el fallback de numpy
siga vivo como referencia, así que este banco compara también el RESULTADO. Un
kernel nativo que va diez veces más rápido resolviendo otra física no es una
mejora, es un cambio de juego sin declarar.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s19_techo_nativo`
"""

import ctypes
import json
import shutil
import statistics
import subprocess
import time
from pathlib import Path

import numpy as np

from engine.physics.collision import CollisionWorld

RAIZ = Path(__file__).resolve().parent.parent
#: El kernel **del motor**, no una copia. Cuando este banco nació, el `.c` vivía
#: aquí al lado como spike; el commit de U1 lo ascendió a `src/engine/native/` y
#: dejó esta ruta apuntando a un fichero borrado — el banco moría con
#: `C1083: No such file or directory` y el número que publicó dejó de ser
#: reproducible sin que nada avisara. Apuntar al fuente vigente es además lo
#: correcto: medir una copia mediría otro kernel el día que el motor cambie.
FUENTE = RAIZ / "src" / "engine" / "native" / "colision.c"
#: El artefacto del banco sí es propio: compilarlo sobre el del motor lo
#: bloquearía en Windows si el proceso ya lo tiene cargado.
DLL = RAIZ / "benchmarks" / "s19_colision_nativa" / "colision.dll"

#: La escala y la configuración EXACTAS del slice.
AGENTES = 20_000
LADO = 110.0
RADIO = 0.5
COTA_PARES = 65_536
PASADAS = 3
FRAMES = 60
CALENTAMIENTO = 10


class Stats(ctypes.Structure):
    _fields_ = [
        ("penetracion_max", ctypes.c_double),
        ("desplazamiento_max", ctypes.c_double),
        ("resueltos", ctypes.c_int64),
        ("coincidentes", ctypes.c_int64),
        ("candidatos", ctypes.c_int64),
        ("pasadas", ctypes.c_int32),
    ]


def _vcvars() -> dict[str, str] | None:
    """El entorno de MSVC, sin exigir que el usuario abra una consola especial.

    `vswhere` localiza la instalación y `vcvarsall.bat` publica las variables;
    se leen del `set` de un subproceso. Es feo y es lo que hay: MSVC no es
    utilizable sin su entorno.
    """
    vswhere = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    if not vswhere.exists():
        return None
    proc = subprocess.run(
        [
            str(vswhere),
            "-products",
            "*",
            "-latest",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        capture_output=True,
        text=True,
    )
    raiz = proc.stdout.strip().splitlines()
    if not raiz:
        return None
    bat = Path(raiz[0]) / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
    if not bat.exists():
        return None
    # `shell=True` y desde un cwd neutro. La forma de lista con `>nul` falla con
    # «El sistema no puede encontrar la ruta especificada»: `cmd /c` se come las
    # comillas de una ruta con espacios y el `>nul` acaba pegado a otra cosa.
    salida = subprocess.run(
        f'"{bat}" x64 && set',
        capture_output=True,
        text=True,
        shell=True,
        cwd=r"C:\Windows",
    )
    if salida.returncode != 0:
        return None
    entorno = {}
    for linea in salida.stdout.splitlines():
        if "=" in linea:
            k, v = linea.split("=", 1)
            entorno[k] = v
    return entorno or None


def compilar() -> tuple[bool, str]:
    entorno = _vcvars()
    if entorno is None:
        return False, "sin toolchain MSVC (falta el workload de C++)"
    # /O2 optimiza; /fp:fast NO se usa: el criterio compara resultados contra
    # numpy y reasociar sumas en coma flotante cambiaría lo que se compara.
    # Ruta ABSOLUTA de `cl.exe`. Windows resuelve el ejecutable con el PATH del
    # proceso PADRE, no con el del `env` que se le pasa, así que un `cl.exe`
    # suelto da FileNotFoundError aunque el entorno de MSVC esté completo.
    cl = shutil.which("cl.exe", path=entorno.get("PATH", ""))
    if cl is None:
        return False, "el entorno de MSVC no publica cl.exe en su PATH"
    cmd = [
        cl,
        "/nologo",
        "/O2",
        # OpenMP para el kernel multihilo de S19b. /arch:AVX2 deja que el
        # compilador vectorice: es la otra mitad de «multihilo y SIMD», y sale
        # gratis probarla porque es un flag.
        "/openmp",
        "/arch:AVX2",
        "/LD",
        "/Fe:" + str(DLL),
        "/Fo:" + str(DLL.parent) + "\\",
        str(FUENTE),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=entorno, cwd=str(DLL.parent))
    if proc.returncode != 0:
        return False, (proc.stdout + proc.stderr)[-2000:]
    return True, "ok"


class NativeCollision:
    """Envoltorio de `ctypes`. Sin extensión de CPython y sin ABI que seguir."""

    def __init__(self, lib: ctypes.CDLL, *, n: int, cells_x: int, cells_z: int) -> None:
        self._fn = lib.colision_resolver
        self._fn.restype = None
        self._fn.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_float,
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(Stats),
        ]
        n_celdas = cells_x * cells_z
        # Scratch preasignado: el kernel no asigna NADA por frame, que es la
        # mitad del argumento de esta vía.
        self._cursor = np.zeros(n_celdas, dtype=np.int32)
        self._inicio = np.zeros(n_celdas + 1, dtype=np.int32)
        self._orden = np.zeros(n, dtype=np.int32)
        self._celda = np.zeros(n, dtype=np.int32)
        self._acc_x = np.zeros(n, dtype=np.float32)
        self._acc_z = np.zeros(n, dtype=np.float32)
        self.cells_x = cells_x
        self.cells_z = cells_z

    @staticmethod
    def _p(a, tipo=ctypes.c_float):
        return a.ctypes.data_as(ctypes.POINTER(tipo))

    def step(self, pos, *, origin, celda, diametro, pasadas) -> Stats:
        """`pos` es el array `(n, 3)` del ECS **tal cual**, sin copiar columnas."""
        st = Stats()
        n = len(pos)
        base = pos.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        columna_z = ctypes.cast(
            ctypes.addressof(base.contents) + 2 * ctypes.sizeof(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        )
        self._fn(
            base,
            columna_z,
            ctypes.c_int32(3),
            ctypes.c_int32(n),
            ctypes.c_float(origin[0]),
            ctypes.c_float(origin[1]),
            ctypes.c_float(celda),
            ctypes.c_int32(self.cells_x),
            ctypes.c_int32(self.cells_z),
            ctypes.c_float(diametro),
            ctypes.c_int32(pasadas),
            self._p(self._cursor, ctypes.c_int32),
            self._p(self._inicio, ctypes.c_int32),
            self._p(self._orden, ctypes.c_int32),
            self._p(self._celda, ctypes.c_int32),
            self._p(self._acc_x),
            self._p(self._acc_z),
            ctypes.byref(st),
        )
        return st


def _mundo():
    return CollisionWorld(
        origin=(-LADO - 10.0, -LADO - 10.0),
        extent=(2.0 * (LADO + 10.0), 2.0 * (LADO + 10.0)),
        radio=RADIO,
        capacidad=AGENTES,
        cota_pares=COTA_PARES,
        pasadas=PASADAS,
    )


def _posiciones(rng):
    pos = np.zeros((AGENTES, 3), dtype=np.float32)
    pos[:, 0] = rng.uniform(-LADO, LADO, AGENTES)
    pos[:, 2] = rng.uniform(-LADO, LADO, AGENTES)
    return pos


def _p50(xs):
    return round(statistics.median(xs), 4)


def main() -> int:
    ok, reason = compilar()
    if not ok:
        print(json.dumps({"compilacion": "FALLA", "reason": reason}, indent=2, ensure_ascii=False))
        return 1

    lib = ctypes.CDLL(str(DLL))
    rng = np.random.default_rng(7)
    mundo = _mundo()

    # Las dos vías arrancan del MISMO estado. Sin esto no se comparan
    # implementaciones: se comparan escenas.
    pos_np = _posiciones(rng)
    pos_c = pos_np.copy()

    nativa = NativeCollision(
        lib, n=AGENTES, cells_x=mundo._grid.cells_x, cells_z=mundo._grid.cells_z
    )
    celda = float(mundo._grid.cell_size)
    origen = (float(mundo._grid.origin[0]), float(mundo._grid.origin[1]))

    def paso_c(p):
        # Sin copiar columnas: el kernel lee el `(n, 3)` con stride. Copiarlas
        # costaba 4,4 ms de los 7,81 medidos en el primer intento — más que el
        # kernel entero, y era andamiaje del spike, no del algoritmo.
        return nativa.step(p, origin=origen, celda=celda, diametro=2.0 * RADIO, pasadas=PASADAS)

    for _ in range(CALENTAMIENTO):
        mundo.step(pos_np)
        paso_c(pos_c)

    # Alternando muestra a muestra e invirtiendo el orden intra-par, con un
    # número PAR de rondas (Constitución §4.2, y la lección de la Fase 8: con
    # rondas impares la inversión no compensa y queda sesgo posicional).
    t_np, t_c = [], []

    def cronometrar(fn, destino):
        t0 = time.perf_counter()
        fn()
        destino.append((time.perf_counter() - t0) * 1e3)

    ultimo_np = {}
    ultimo_c = {}

    def brazo_np():
        st = mundo.step(pos_np)
        ultimo_np["candidatos"] = int(st.pares_candidatos)
        ultimo_np["resueltos"] = int(st.pares_resueltos)
        ultimo_np["cota_alcanzada"] = bool(st.cota_alcanzada)
        ultimo_np["pasadas"] = int(st.pasadas)

    def brazo_c():
        st = paso_c(pos_c)
        ultimo_c["candidatos"] = int(st.candidatos)
        ultimo_c["resueltos"] = int(st.resueltos)
        ultimo_c["pasadas"] = int(st.pasadas)

    for k in range(FRAMES):
        brazos = [(brazo_np, t_np), (brazo_c, t_c)]
        if k % 2:
            brazos.reverse()
        for fn, destino in brazos:
            cronometrar(fn, destino)

    # Equivalencia: la física residual, no los bytes. Las dos vías resuelven en
    # otro orden y la suma en coma flotante no es asociativa.
    #
    # Se usa el verificador **honesto**, que no comparte código con el solver:
    # comparar dos implementaciones con el verificador barato —que reutiliza la
    # lista de pares del camino de numpy— sería medir una con el instrumento de
    # la otra.
    pen_np, sol_np = mundo.penetracion_honesta(pos_np, muestra=AGENTES)
    pen_c, sol_c = mundo.penetracion_honesta(pos_c, muestra=AGENTES)

    p50_np, p50_c = statistics.median(t_np), statistics.median(t_c)
    salida = {
        "escala": {"agentes": AGENTES, "semilado": LADO, "radio": RADIO, "pasadas": PASADAS},
        "numpy_p50_ms": _p50(t_np),
        "numpy_p99_ms": round(float(np.percentile(t_np, 99)), 4),
        "c_nativo_p50_ms": _p50(t_c),
        "c_nativo_p99_ms": round(float(np.percentile(t_c, 99)), 4),
        "cociente_numpy_sobre_c": round(p50_np / max(p50_c, 1e-9), 2),
        # La referencia de GPU, con lo que incluye y lo que NO. Sin esto el
        # cociente es propaganda: el kernel de S17a hace UNA pasada y su rejilla
        # la arma la CPU (no está en el número), mientras que el de C hace las
        # tres pasadas y construye su propia rejilla.
        "gpu": {
            "una_pasada_p50_ms": 0.2412,
            "marginal_por_dispatch_ms": 0.2158,
            "tres_pasadas_estimadas_ms": round(3 * 0.2158, 4),
            "incluye_rejilla": False,
            "nota": "s17a con celda = diametro; la rejilla la arma la CPU",
        },
        "cociente_c_sobre_gpu_tres_pasadas": round(p50_c / (3 * 0.2158), 2),
        "equivalencia": {
            "penetracion_residual_numpy": round(float(pen_np), 6),
            "penetracion_residual_c": round(float(pen_c), 6),
            "solapados_numpy": int(sol_np),
            "solapados_c": int(sol_c),
        },
        # Sin esto la comparación puede estar midiendo dos problemas distintos:
        # el camino de numpy aplica una COTA de 65.536 pares que difiere
        # agentes, y el kernel en C los procesa todos. Si la cota salta, numpy
        # está haciendo menos trabajo y el cociente miente a su favor.
        "mismo_problema": {
            "candidatos_numpy": ultimo_np.get("candidatos"),
            "candidatos_c": ultimo_c.get("candidatos"),
            "cota_alcanzada_numpy": ultimo_np.get("cota_alcanzada"),
            "cota_pares": COTA_PARES,
            "pasadas_numpy": ultimo_np.get("pasadas"),
            "pasadas_c": ultimo_c.get("pasadas"),
            "resueltos_numpy": ultimo_np.get("resueltos"),
            "resueltos_c": ultimo_c.get("resueltos"),
        },
        "rondas": FRAMES,
        "estado_termico": "no controlado; portatil pasivo",
    }
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
