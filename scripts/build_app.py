"""Construye el ejecutable de escritorio de un juego del motor.

**Lo que este script existe para resolver**, y no es obvio: el motor lleva
binarios nativos de tres sitios distintos y PyInstaller no encuentra ninguno de
los tres por sí solo.

1. `wgpu` trae `wgpu_native-release.dll` (8,7 MB) en un directorio `resources/`
   que no es un paquete de Python.
2. `glfw` trae `glfw3.dll` y `msvcr120.dll` junto al módulo.
3. **El motor trae la suya**: `engine/native/motor_native.dll`, que `library()`
   busca *junto al módulo que la usa* (`expected_path`). Si no viaja, el motor no
   revienta — **degrada al camino de numpy y sigue**, que es la peor forma de
   fallar: silenciosa. Y no se ve en el cronómetro: a 2.000 agentes la
   degradación es ×1,36 en física y ×1,66 en el frame, dentro del ruido de esta
   máquina. Por eso la colonia **publica** `nativo` en su JSON.

Por eso el criterio `P1` de la Fase 19 no se comprueba mirando el bundle sino
**ejecutándolo**: un `.exe` que existe y arranca sin GPU o sin kernel nativo
parece entregado y no lo está.

PyInstaller es dependencia **de construcción**, no de ejecución: va en el grupo
`dev` y no toca la lista blanca del §2, que es de lo que el motor carga en marcha.

    uv run python scripts/build_app.py [juego]        # por omisión, colonia
    uv run python scripts/build_app.py colonia --limpiar
"""

import argparse
import pathlib
import shutil
import subprocess
import sys
import time

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "dist"
TRABAJO = RAIZ / "build"
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


#: Los tres orígenes de binario nativo, resueltos en tiempo de construcción y no
#: escritos a mano: una ruta a mano se queda obsoleta al actualizar la rueda y el
#: fallo aparece en la máquina del jugador, no aquí.
def _datos_nativos() -> list[tuple[pathlib.Path, str]]:
    import glfw
    import wgpu

    datos: list[tuple[pathlib.Path, str]] = []

    recursos = pathlib.Path(wgpu.__file__).parent / "resources"
    datos += [(dll, "wgpu/resources") for dll in recursos.glob("*.dll")]

    glfw_dir = pathlib.Path(glfw.__file__).parent
    datos += [(dll, "glfw") for dll in glfw_dir.glob("*.dll")]

    nativa = RAIZ / "src" / "engine" / "native" / "motor_native.dll"
    if nativa.exists():
        datos.append((nativa, "engine/native"))
    else:
        print(
            "  AVISO: no hay motor_native.dll. El ejecutable arrancará y **degradará\n"
            "  al camino de numpy sin decirlo**. Constrúyela antes:\n"
            "      uv run python scripts/build_native.py",
            file=sys.stderr,
        )
    return datos


def construir(juego: str, *, limpiar: bool = False, consola: bool = True) -> int:
    entrada = RAIZ / "games" / juego / "__main__.py"
    if not entrada.exists():
        print(f"no hay juego «{juego}»: falta {entrada}", file=sys.stderr)
        return 2

    if limpiar:
        for d in (SALIDA, TRABAJO):
            shutil.rmtree(d, ignore_errors=True)

    orden = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",  # `onefile` se descomprime en un temporal en cada arranque:
        # con 8,7 MB de wgpu_native eso son segundos por lanzamiento.
        "--name",
        juego,
        "--distpath",
        str(SALIDA),
        "--workpath",
        str(TRABAJO),
        "--specpath",
        str(TRABAJO),
        "--paths",
        str(RAIZ / "src"),
        # El juego se importa como paquete, así que sus módulos hermanos no los
        # ve el analizador estático: `__main__.py` solo importa lo que usa en la
        # rama que toma.
        "--collect-submodules",
        f"games.{juego}",
        "--collect-submodules",
        "engine",
    ]
    for origen, destino in _datos_nativos():
        orden += ["--add-data", f"{origen}{__import__('os').pathsep}{destino}"]
    if not consola:
        orden.append("--windowed")
    orden.append(str(entrada))

    t0 = time.perf_counter()
    res = subprocess.run(orden, cwd=RAIZ, check=False)
    if res.returncode != 0:
        return res.returncode

    exe = SALIDA / juego / f"{juego}.exe"
    total = sum(f.stat().st_size for f in (SALIDA / juego).rglob("*") if f.is_file())
    print(
        f"\n  {exe.relative_to(RAIZ)}\n"
        f"  {total / 1e6:.1f} MB en {len(list((SALIDA / juego).rglob('*')))} ficheros"
        f" · construido en {(time.perf_counter() - t0):.1f} s\n"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("juego", nargs="?", default="colonia")
    ap.add_argument("--limpiar", action="store_true")
    ap.add_argument(
        "--sin-consola",
        action="store_true",
        help="sin ventana de consola. Se deja FUERA por omisión: sin consola, un "
        "fallo de arranque no deja rastro y el jugador ve una ventana que no abre",
    )
    args = ap.parse_args()
    return construir(args.juego, limpiar=args.limpiar, consola=not args.sin_consola)


if __name__ == "__main__":
    raise SystemExit(main())
