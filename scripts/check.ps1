# CI local del motor: lint + formato + tests (+ smokes).
# Uso:  .\scripts\check.ps1            (rápido, sin GPU)
#       .\scripts\check.ps1 -Hardware  (incluye tests de GPU y ventana real)
#
# Los smokes viven en `scripts/smoke_*.py` y NO en un `python -c` con
# here-string: Windows PowerShell 5.1 se come las comillas al pasarlo a un
# ejecutable nativo, y el CI llevaba fallando con un `SyntaxError` del propio
# andamiaje, después de los tests y sin decir nada del motor.
param([switch]$Hardware)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

# `games` entra en el lint: el slice es parte del contrato de la Constitución §8
# y se quedaba fuera del CI mientras se comprobaba a mano en cada fase.
$Objetivos = @("src", "games", "tests", "benchmarks", "examples")

& .venv\Scripts\ruff.exe check @Objetivos
if ($LASTEXITCODE -ne 0) { exit 1 }
& .venv\Scripts\ruff.exe format --check @Objetivos
if ($LASTEXITCODE -ne 0) { exit 1 }

if ($Hardware) {
    & .venv\Scripts\python.exe -m pytest tests --hardware
} else {
    & .venv\Scripts\python.exe -m pytest tests
}
if ($LASTEXITCODE -ne 0) { exit 1 }

# Smoke del ECS: el módulo L2 debe arrancar y simular sin GPU ni ventana.
& .venv\Scripts\python.exe scripts\smoke_ecs.py
if ($LASTEXITCODE -ne 0) { exit 1 }

# Smoke free-threaded: informativo, no bloquea (ADR-0001 y Constitución §3).
if (Test-Path .venv-t) {
    $env:PYTHONPATH = "src"
    & .venv-t\Scripts\python.exe scripts\smoke_freethreaded.py
    $codigo = $LASTEXITCODE
    Remove-Item Env:\PYTHONPATH
    if ($codigo -ne 0) {
        Write-Warning "smoke free-threaded falló (informativo, no bloquea el CI)"
    }
}

Write-Host "CI local: todo verde" -ForegroundColor Green
# El código del smoke informativo no debe propagarse al invocador.
exit 0
