"""Criterio 6 de la Fase 6: el motor se instala y el slice arranca sin el repo.

Cadena completa, ejecutable de una vez:

    uv build → python -m venv → pip install <wheel> → el slice, FUERA del repo

Lo que verifica que no es trivial: el wheel publica **únicamente** `src/engine`,
así que «el slice arranca desde esa instalación» significa copiar sus `.py` a un
directorio cualquiera y ejecutarlos contra el `engine` instalado, con el
repositorio fuera del `sys.path`. Si el juego dependiera de algo que solo existe
en el árbol de fuentes, aquí se vería.

Uso:  .venv\\Scripts\\python.exe scripts\\verificar_instalacion.py
"""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AGENTES = "800"


def _correr(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print(f"  $ {' '.join(str(c) for c in cmd)}")
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kwargs)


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

        print("4. el slice, fuera del repositorio")
        juego = raiz_tmp / "juego"
        (juego / "colonia").mkdir(parents=True)
        for fuente in (RAIZ / "games" / "colonia").glob("*.py"):
            texto = fuente.read_text(encoding="utf-8")
            # El juego vive dentro de `games/` en el repo y suelto aquí.
            texto = texto.replace(
                "from games.colonia import gameplay as g", "import colonia.gameplay as g"
            )
            (juego / "colonia" / fuente.name).write_text(texto, encoding="utf-8")

        entorno = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        entorno["PYTHONIOENCODING"] = "utf-8"
        proceso = _correr([str(py), "-m", "colonia", AGENTES, "--headless"], cwd=juego, env=entorno)
        datos = json.loads(proceso.stdout.strip().splitlines()[-1])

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
    if problemas:
        print("\nFALLO: " + "; ".join(problemas))
        return 1
    print("\nOK: el motor se instala y el slice corre desde la instalación, sin el repositorio.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
