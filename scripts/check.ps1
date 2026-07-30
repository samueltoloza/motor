# CI local del motor: lint + formato + tests (+ smoke free-threaded).
# Uso:  .\scripts\check.ps1            (rápido, sin GPU)
#       .\scripts\check.ps1 -Hardware  (incluye tests de GPU y ventana real)
param([switch]$Hardware)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

& .venv\Scripts\ruff.exe check src tests benchmarks examples
if ($LASTEXITCODE -ne 0) { exit 1 }
& .venv\Scripts\ruff.exe format --check src tests benchmarks examples
if ($LASTEXITCODE -ne 0) { exit 1 }

if ($Hardware) {
    & .venv\Scripts\python.exe -m pytest tests --hardware
} else {
    & .venv\Scripts\python.exe -m pytest tests
}
if ($LASTEXITCODE -ne 0) { exit 1 }

# Smoke del ECS: el módulo L2 debe arrancar y simular sin GPU ni ventana.
& .venv\Scripts\python.exe -c @'
from engine.ecs import World, component, f32
@component
class P:
    x: f32
w = World()
w.spawn_batch(1000, P(x=1.0))
q = w.query(P, write=(P,))
for (p,) in q:
    p.x += 1.0
assert w.stats()["entities"] == 1000
print("smoke ECS OK")
'@
if ($LASTEXITCODE -ne 0) { exit 1 }

# Smoke del build free-threaded (ADR-0001: se valida desde el día 1, no bloquea).
#
# ALCANCE LIMITADO Y DECLARADO: el build free-threaded más nuevo que uv ofrece
# hoy es 3.14.3t, una versión que Constitución §3 PROHÍBE como base (su GC
# incremental fue revertido en 3.14.5). Por eso este smoke valida únicamente
# **compatibilidad de ecosistema** —que los wheels cargan y que el GIL sigue
# desactivado— y NO dice nada sobre el comportamiento del GC ni sobre los
# presupuestos. Cuando exista un 3.14.5t o superior, elevar a aserción dura.
if (Test-Path .venv-t) {
    $env:PYTHONPATH = "src"
    & .venv-t\Scripts\python.exe -c @'
import sys
assert not sys._is_gil_enabled(), "el build free-threaded arranco con GIL activo"
if sys.version_info[:3] < (3, 14, 5):
    print(f"AVISO: {sys.version.split()[0]}t esta prohibida por Constitucion 3 "
          f"(GC incremental revertido en 3.14.5). Este smoke solo valida "
          f"compatibilidad de ecosistema, no comportamiento de GC.")
import numpy, glfw, wgpu  # el stack completo debe importar sin reactivar el GIL
assert not sys._is_gil_enabled(), "una dependencia reactivo el GIL al importarse"
import engine.core as core
app = core.Application()
app.request_stop()
app.run(lambda dt: None)
print("smoke free-threaded OK (GIL off tras importar numpy/glfw/wgpu, core funcional)")
'@
    Remove-Item Env:\PYTHONPATH
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "smoke free-threaded falló (informativo, no bloquea el CI)"
    }
}

Write-Host "CI local: todo verde" -ForegroundColor Green
