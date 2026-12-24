# Banco local del Valle del Arco. No necesita Git ni publica resultados.
param([switch]$EnFrio)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Python = ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Prepara el entorno con uv sync --locked --python 3.14 y vuelve a ejecutar la prueba."
}

$Carpeta = Join-Path "build" ("fase25-pc-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $Carpeta | Out-Null
Write-Host "Resultados locales en $Carpeta"
$Termico = @()
if ($EnFrio) { $Termico += "--frio" }

# El motor y los juegos se importan de esta copia, incluso en un ZIP sin Git.
$env:PYTHONPATH = "$PWD\src;$PWD"
$env:PYTHONIOENCODING = "utf-8"
$Cpu = Join-Path $Carpeta "simulacion.json"
$Gpu = Join-Path $Carpeta "ventana.json"
& $Python -m benchmarks.fase25_valle --headless --json $Cpu @Termico
if ($LASTEXITCODE -ne 0) { throw "Fallo del recorrido sin ventana." }
& $Python -m benchmarks.fase25_valle --ventana --exigir-gpu --json $Gpu @Termico
if ($LASTEXITCODE -eq 2 -and (Test-Path -LiteralPath $Gpu)) {
    throw "Sin GPU fisica reconocida. Revisa ventana.json y usa una sesion local con aceleracion."
}
if ($LASTEXITCODE -ne 0) { throw "Fallo al medir la ventana. No la cierres ni la minimices." }

$Casos = @(
    "tests/test_fase25.py"
    "tests/test_cascades.py::TestC5"
    "tests/test_clusters.py::TestC3"
    "tests/test_slice.py::TestSeparacionMotorJuego::test_el_juego_no_rompe_la_frontera"
    "tests/test_slice_completo.py::TestProductorAudio"
    "tests/test_slice_completo.py::TestSliceCompleto::test_seleccionar_un_cuerpo_mueve_el_azimut_del_audio"
    "tests/test_slice_completo.py::TestSliceCompleto::test_el_audio_no_pierde_bloques_con_el_motor_dibujando"
)
$Xml = Join-Path $Carpeta "pruebas.xml"
& $Python -m pytest --hardware -s --tb=short "--junitxml=$Xml" @Casos |
    Tee-Object -FilePath (Join-Path $Carpeta "pruebas.txt")
if ($LASTEXITCODE -ne 0) { throw "Hay fallos en las pruebas. Revisa pruebas.txt." }
[xml]$Pruebas = Get-Content -LiteralPath $Xml -Raw -Encoding UTF8
if ($Pruebas.SelectNodes("//skipped").Count -gt 0) { throw "Hay pruebas omitidas." }

$Paso = (Get-Content -LiteralPath $Cpu -Raw -Encoding UTF8 | ConvertFrom-Json).simulacion
$Dibujo = (Get-Content -LiteralPath $Gpu -Raw -Encoding UTF8 | ConvertFrom-Json).ventana
Write-Host "Mediana del p99 de simulacion en ms" $Paso.mediana_p99_ms
Write-Host "Dispersion del suelo" $Paso.dispersion_suelo
Write-Host "Dispersion del p99 relativo" $Paso.dispersion_p99_en_suelos
Write-Host "Adaptador" $Dibujo.nombre $Dibujo.backend
$Dibujo.medianas | Format-List
$Dibujo.dispersion_max_min | Format-List
if (-not $Paso.cumple_1_5_ms -or -not $Dibujo.cumple_cpu_estimada_6_ms -or
    -not $Dibujo.cumple_render_estimado_1_5_ms -or -not $Dibujo.cumple_60_fps) {
    throw "Hay presupuestos superados. Conserva la carpeta $Carpeta para el diagnostico."
}
$Inestable = $Dibujo.dispersion_max_min.PSObject.Properties.Value | Where-Object { $_ -gt 1.30 }
if (-not $EnFrio -or $Paso.dispersion_suelo -gt 1.30 -or
    $Paso.dispersion_p99_en_suelos -gt 1.30 -or $Inestable) {
    Write-Warning "Resultado orientativo. Repite en reposo con -EnFrio para validar los tiempos."
    exit 2
}
Write-Host "Pruebas y presupuestos del banco del PC superados. Informes en $Carpeta"
exit 0
