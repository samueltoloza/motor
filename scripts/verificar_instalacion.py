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
        # El manifiesto se compara contra el ÁRBOL FUENTE, no contra tres
        # nombres a mano. La revisión adversarial construyó un wheel al que le
        # faltaba `engine/render` ENTERO —51 entradas— y esta comprobación lo
        # aprobó: miraba 3 de 56 entradas, el 5,4 %, y su línea de salida se
        # leía como inventario cuando era un muestreo.
        esperados = {
            f"{paquete}/{ruta.relative_to(RAIZ / origen).as_posix()}"
            for origen, paquete in (("src/engine", "engine"), ("games", "games"))
            for ruta in (RAIZ / origen).rglob("*.py")
            if "__pycache__" not in ruta.parts
        }
        esperados |= {"engine/py.typed"}
        ausentes = sorted(e for e in esperados if e not in dentro)
        if ausentes or not any("LICENSE" in p for p in dentro):
            falta_lic = "" if any("LICENSE" in p for p in dentro) else " · falta LICENSE"
            print(f"FALLO: al wheel le faltan {len(ausentes)} módulos{falta_lic}")
            for e in ausentes[:12]:
                print(f"     - {e}")
            if len(ausentes) > 12:
                print(f"     … y {len(ausentes) - 12} más")
            return 1
        print(
            f"     → {len(dentro)} entradas · {len(esperados)} módulos del árbol "
            f"fuente presentes, uno a uno · LICENSE presente"
        )

        print("2. entorno limpio")
        venv = raiz_tmp / "venv"
        # El intérprete BASE, no el del proyecto: un venv creado desde otro venv
        # puede heredar rutas y entonces esto no probaría nada.
        #
        # Y eso es exactamente lo que pasaba: `sysconfig.get_config_var("BINDIR")`
        # DENTRO de un venv devuelve el `Scripts` del PROPIO venv, existe, y el
        # fallback a `sys.base_prefix` no se tomaba nunca. La traza real del
        # paso 2 decía `...\.venv\Scripts\python.exe -m venv ...`: el comentario
        # describía una precaución que el código no tomaba. `sys._base_executable`
        # es el intérprete real detrás del venv, que es lo que se buscaba.
        base = Path(getattr(sys, "_base_executable", "") or "")
        if not base.is_file():
            base = Path(sys.base_prefix) / "python.exe"
        if not base.is_file():
            base = Path(sysconfig.get_config_var("BINDIR") or sys.base_prefix) / "python.exe"
        if base.resolve() == Path(sys.executable).resolve():
            print(
                "FALLO: el venv limpio se crearía desde el propio intérprete de "
                f"esta corrida ({base}); el ataque 4 no probaría nada"
            )
            return 1
        print(f"   intérprete base: {base}")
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
                    # `--sin-hud` NO es comodidad: el HUD emite un draw por
                    # frame el solo, asi que con el encendido `draws_total`
                    # nunca baja de `frames` y el testigo de dibujo se satura.
                    # Medido: con `InstancedMeshFeature.render` convertido en
                    # no-op y 400 agentes, este ataque pasaba con
                    # draws_total=600 e instancias_total=257.401, o sea
                    # APROBANDO UNA COLONIA INVISIBLE.
                    [str(py), "-m", "games.colonia", AGENTES_GPU, "--sin-hud"],
                    cwd=neutro,
                    env=entorno,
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
            problemas.append("el slice con ventana no produjo ni una muestra de GPU")
        if gpu["gpu_descartadas"]:
            problemas.append(f"{gpu['gpu_descartadas']} muestras de GPU resueltas se perdieron")
        # ESTO es lo que comprueba que DIBUJA. Todo lo de arriba lo pasa un
        # slice que no emite un solo draw: la revisión adversarial convirtió
        # `InstancedMeshFeature.render` en un no-op y el ataque pasó 3 de 3,
        # con `modo='gpu'`, 600 muestras de GPU, 0 descartadas y la pantalla
        # en el color de limpieza. El motor abre el pass «escena»
        # incondicionalmente, así que hay timestamps aunque no se dibuje nada.
        print(f"   draws / instancias     : {gpu['draws_total']} / {gpu['instancias_total']:,}")
        # UN DRAW POR FRAME COMO MINIMO, no «más de cero». Con `--sin-hud` el
        # unico que dibuja es la malla, asi que `draws_total >= frames` es un
        # testigo real. `> 0` lo satisface un solo draw en 600 frames.
        if gpu["draws_total"] < gpu["frames"]:
            problemas.append(
                f"{gpu['draws_total']} draws en {gpu['frames']} frames: el slice abrió el "
                "pass y no dibujó la escena"
            )
        # `instancias_total` NO es testigo de dibujo y nunca lo fue: suma
        # `feature.instances`, que se rellena en EXTRACT. Con `render` muerto da
        # 600 frames x 400 agentes exactos. Se publica como cobertura de
        # extract, no como prueba de que algo llegó a la pantalla.
        if gpu["instancias_total"] < gpu["frames"]:
            problemas.append("extract no emitió geometría en algún frame")
    if problemas:
        print("\nFALLO: " + "; ".join(problemas))
        return 1
    if gpu is None:
        # Código de salida 2, NO 0. Con `--sin-gpu` la revisión adversarial
        # aprobó un wheel al que le faltaba `engine/render` entero, con las
        # 2.454 recolecciones bit-idénticas a las del wheel intacto: el camino
        # headless no importa `engine.render` en ningún momento. Un CI lee el
        # código de salida, no la advertencia impresa, así que la advertencia
        # tiene que estar EN el código de salida.
        print("\nPARCIAL: el motor se instala y el slice corre, pero SIN ejercer la GPU.")
        print("    El criterio 6 NO se da por cumplido con esta corrida.")
        return 2
    print("\nOK: el motor se instala y el slice corre desde la instalación, sin el repositorio.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
