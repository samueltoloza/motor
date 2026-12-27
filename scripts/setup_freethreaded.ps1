# Preparación explícita del entorno opcional. El CI local nunca descarga paquetes.
param([string]$Uv = "uv")

$ErrorActionPreference = "Stop"
$previousEnvironment = $env:UV_PROJECT_ENVIRONMENT
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $PWD ".venv-t"
    & $Uv sync --locked --only-group free-threaded --python 3.14t --no-build
    if ($LASTEXITCODE -ne 0) { throw "No se pudo preparar .venv-t con uv" }

    & .\.venv-t\Scripts\python.exe -I -X utf8 scripts\smoke_freethreaded.py
    if ($LASTEXITCODE -ne 0) { throw "Falló la comprobación sin GIL" }
} finally {
    $env:UV_PROJECT_ENVIRONMENT = $previousEnvironment
    Pop-Location
}
