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
if (Test-Path .venv-t) {
    $env:PYTHONPATH = "src"
    & .venv-t\Scripts\python.exe -c @'
import sys
assert not sys._is_gil_enabled(), "el build 3.14t arrancó con GIL activo"
import engine.core as core
app = core.Application()
app.request_stop()
app.run(lambda dt: None)
print("smoke 3.14t OK (GIL off, core funcional)")
'@
    Remove-Item Env:\PYTHONPATH
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "smoke free-threaded falló (informativo, no bloquea el CI)"
    }
}

Write-Host "CI local: todo verde" -ForegroundColor Green
