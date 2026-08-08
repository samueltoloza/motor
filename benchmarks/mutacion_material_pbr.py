"""Campaña de mutación sobre el PBR **por material** (deuda #2 de la Fase 10).

Código nuevo, campaña nueva: entregar un subsistema con su criterio y sin
comprobar que el criterio sabe fallar es exactamente lo que las tres campañas
anteriores enseñaron a no hacer.

El objetivo es `engine.render.materials`, donde vive la tabla paralela, y el
banco son los dos criterios que la tocan: el del PBR y el de los dieciséis
materiales.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.mutacion_material_pbr docs/salida.json`
"""

from pathlib import Path

from benchmarks.mutacion import Mutacion, campana

RAIZ = Path(__file__).resolve().parent.parent
MATERIALES = RAIZ / "src" / "engine" / "render" / "materials.py"
BANCO = ("tests/test_pbr.py", "tests/test_materiales.py")

# (id, qué defecto modela, texto viejo, texto nuevo)
_CRUDAS = [
    (
        "P01-pbr-no-se-sube",
        "la tabla de PBR que se rellena en CPU y nunca viaja a la GPU",
        "        if self._pbr_sucia:\n"
        "            gfx.write_buffer(self._pbr_buf, self._pbr_cpu)\n"
        "            escritos += self._pbr_cpu.nbytes\n"
        "            self._pbr_sucia = False",
        "        pass",
    ),
    (
        "P02-campos-cruzados",
        "metalicidad y rugosidad escritas en la posición contraria",
        "            self._pbr_cpu[slot, 0] = params.metallic\n"
        "            self._pbr_cpu[slot, 1] = params.roughness",
        "            self._pbr_cpu[slot, 0] = params.roughness\n"
        "            self._pbr_cpu[slot, 1] = params.metallic",
    ),
    (
        "P03-declarado-siempre",
        "el indicador de «declarado» puesto para todos los materiales",
        "        self._pbr_cpu = np.zeros((16, 4), dtype=np.float32)",
        "        self._pbr_cpu = np.ones((16, 4), dtype=np.float32)",
    ),
    (
        "P04-quitar-no-quita",
        "`set_pbr(slot, None)` que no borra lo declarado",
        "        if params is None:\n            self._pbr_cpu[slot] = 0.0",
        "        if params is None:\n            pass",
    ),
    (
        "P05-sin-marcar-sucia",
        "un cambio de material que no marca la tabla como sucia",
        "            self._pbr_cpu[slot, 3] = 0.0\n        self._pbr_sucia = True",
        "            self._pbr_cpu[slot, 3] = 0.0",
    ),
    (
        "P06-la-tabla-pbr-no-crece",
        "la tabla de PBR que no acompaña a la de índices al crecer",
        "            pbr_crecida = np.zeros((len(crecida), 4), dtype=np.float32)",
        "            pbr_crecida = np.zeros((len(self._pbr_cpu), 4), dtype=np.float32)",
    ),
    (
        "P07-rango-sin-comprobar",
        "`set_pbr` sobre un material que no existe, sin avisar",
        "        if not 0 <= slot < len(self._slots):\n"
        '            raise MaterialError(f"material {slot} no registrado: '
        'hay {len(self._slots)}")',
        "        pass",
    ),
]

MUTACIONES = [Mutacion(*t) for t in _CRUDAS]


if __name__ == "__main__":
    raise SystemExit(campana(MATERIALES, BANCO, MUTACIONES))
