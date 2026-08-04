"""Criterio 6 de la Fase 6: el motor se instala y el slice arranca sin el repo.

Cadena completa, ejecutable de una vez:

    uv build → python -m venv → pip install <wheel> → el slice, FUERA del repo

**Enmienda de la Fase 6b (E11).** La versión anterior de este script *copiaba*
los `.py` del juego a un directorio temporal y les reescribía el import, porque
el wheel publicaba únicamente `src/engine`. O sea: el script **rodeaba** el
defecto que debía detectar, y por eso el criterio 6 pasaba mientras
`python -m games.colonia` desde una instalación limpia daba `ModuleNotFoundError`.
Ahora `games` viaja en el wheel y esto ejecuta **el paquete instalado**, sin
copias ni parches.

Los cinco ataques, en orden:

1. El wheel se construye y lleva lo que dice llevar (`games`, `py.typed`, LICENSE).
2. `engine` se importa de la instalación, **no** del repositorio.
3. `games.colonia` existe en la instalación y corre headless fuera del repo.
4. Nada del entorno de desarrollo se cuela (`PYTHONPATH` limpio, venv desde el
   intérprete base, CWD fuera del árbol de fuentes).
5. **El camino de GPU:** el slice abre ventana y **dibuja**, desde el wheel. Sin
   este ataque, el criterio 6 solo ejercía la mitad headless: el wheel nunca
   había dibujado un frame.

Uso:  .venv\\Scripts\\python.exe scripts\\verificar_instalacion.py [--sin-gpu]
"""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

# Con la salida redirigida, Windows da cp1252 y el script moría al imprimir una
# flecha. Un verificador que peta según a dónde escriba no verifica nada.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parent.parent
AGENTES = "800"
AGENTES_GPU = "400"  # con ventana basta con que dibuje; no es una medición
SIN_GPU = "--sin-gpu" in sys.argv


def _correr(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """El hijo escribe UTF-8 (`PYTHONIOENCODING`), así que el padre lo decodifica
    en UTF-8 y no en la página de códigos del sistema. Sin esto, `text=True` usa
    cp1252 en Windows y el hilo lector muere con `UnicodeDecodeError` en la
    primera tilde, dejando `stdout` a `None` con código de salida 0: el
    verificador fallaba por la codificación de sus propios mensajes."""
    print(f"  $ {' '.join(str(c) for c in cmd)}")
    return subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        raiz_tmp = Path(tmp)

        print("1. construir el artefacto")
        dist = RAIZ / "dist"
        if dist.exists():
            shutil.rmtree(dist)
        _correr(["uv", "build"], cwd=RAIZ)
        wheels = sorted(dist.glob("*.whl"))
        if not wheels:
            print("FALLO: uv build no produjo ningún wheel")
            return 1
        wheel = wheels[-1]
        print(f"     → {wheel.name}")
        import zipfile

        dentro = zipfile.ZipFile(wheel).namelist()
        faltan = [
            que
            for que, hay in (
                ("games/colonia/__main__.py", "games/colonia/__main__.py" in dentro),
                ("engine/py.typed", "engine/py.typed" in dentro),
                ("LICENSE", any("LICENSE" in p for p in dentro)),
            )
            if not hay
        ]
        if faltan:
            print(f"FALLO: el wheel no lleva {', '.join(faltan)}")
            return 1
        print(f"     → {len(dentro)} entradas; games/, py.typed y LICENSE presentes")

        print("2. entorno limpio")
        venv = raiz_tmp / "venv"
        # El intérprete BASE, no el del proyecto: un venv creado desde otro venv
        # puede heredar rutas y entonces esto no probaría nada.
        base = Path(sysconfig.get_config_var("BINDIR") or sys.base_prefix) / "python.exe"
        if not base.is_file():
            base = Path(sys.base_prefix) / "python.exe"
        _correr([str(base), "-m", "venv", str(venv)])
        py = venv / "Scripts" / "python.exe"

        print("3. instalar el wheel")
        _correr([str(py), "-m", "pip", "install", "--quiet", str(wheel)])
        salida = _correr([str(py), "-c", "import engine; print(engine.__file__)"]).stdout.strip()
        if str(RAIZ) in salida:
            print(f"FALLO: `engine` se importó del repositorio, no de la instalación:\n  {salida}")
            return 1
        print(f"     → {salida}")

        print("4. el slice INSTALADO, fuera del repositorio")
        # Directorio neutro: ni el repo ni el venv. Si el juego dependiera de
        # algo que solo existe en el árbol de fuentes, aquí se vería.
        neutro = raiz_tmp / "cwd"
        neutro.mkdir()
        entorno = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        entorno["PYTHONIOENCODING"] = "utf-8"
        ruta = _correr(
            [str(py), "-c", "import games.colonia as c; print(c.__file__)"],
            cwd=neutro,
            env=entorno,
        ).stdout.strip()
        if str(RAIZ) in ruta:
            print(f"FALLO: `games.colonia` se importó del repositorio:\n  {ruta}")
            return 1
        print(f"     → {ruta}")
        proceso = _correr(
            [str(py), "-m", "games.colonia", AGENTES, "--headless"], cwd=neutro, env=entorno
        )
        datos = json.loads(proceso.stdout.strip().splitlines()[-1])

        gpu = None
        if not SIN_GPU:
            print("5. el camino de GPU: ventana y un frame dibujado, desde el wheel")
            try:
                proceso_gpu = _correr(
                    [str(py), "-m", "games.colonia", AGENTES_GPU], cwd=neutro, env=entorno
                )
                gpu = json.loads(proceso_gpu.stdout.strip().splitlines()[-1])
            except subprocess.CalledProcessError as e:
                print(f"FALLO: el slice no arrancó con ventana desde el wheel\n{e.stderr[-1500:]}")
                return 1
        else:
            print("5. camino de GPU OMITIDO por --sin-gpu (se declara, no se calla)")

    print()
    print(f"   agentes                : {datos['agentes']:,}")
    print(f"   recolecciones          : {datos['recolecciones']:,}")
    print(f"   nunca decidieron       : {datos['agentes_que_nunca_decidieron']}")
    print(f"   conservación rota      : {datos['frames_con_conservacion_rota']} frames")
    problemas = []
    if datos["recolecciones"] <= 0:
        problemas.append("el slice no hizo nada: colonia congelada")
    if datos["agentes_que_nunca_decidieron"]:
        problemas.append("hay agentes que no decidieron nunca")
    if datos["frames_con_conservacion_rota"]:
        problemas.append("la conservación de recursos se rompió")
    if gpu is not None:
        print(f"   con ventana, adaptador : {gpu['adaptador']}")
        print(
            f"   muestras de GPU        : {gpu['gpu_muestras']} (perdidas {gpu['gpu_descartadas']})"
        )
        print(f"   GPU total p50          : {gpu['gpu_total_p50_ms']} ms · manda la {gpu['manda']}")
        if gpu["modo"] != "gpu":
            problemas.append("la corrida con ventana cayó a headless")
        if gpu["gpu_muestras"] <= 0:
            problemas.append("el slice con ventana no produjo ni una muestra de GPU: no dibujó")
        if gpu["gpu_descartadas"]:
            problemas.append(f"{gpu['gpu_descartadas']} muestras de GPU resueltas se perdieron")
    if problemas:
        print("\nFALLO: " + "; ".join(problemas))
        return 1
    print("\nOK: el motor se instala y el slice corre desde la instalación, sin el repositorio.")
    if gpu is None:
        print("    (el camino de GPU NO se ejerció en esta corrida)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
