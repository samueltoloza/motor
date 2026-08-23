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
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import time

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "dist"
TRABAJO = RAIZ / "build"

#: El fichero que estampa de qué árbol salió un bundle. Sin él, un test que
#: ejecute `dist/` puede aprobar un ejecutable construido hace tres commits: la
#: revisión adversarial lo demostró mutando la fuente sin reconstruir y viendo
#: pasar el test en verde.
SELLO = ".motor-build"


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


def huella(juego: str) -> str:
    """Hash del árbol que entra en el bundle: motor, juego, script y `.dll`.

    Es lo que permite decir si un `dist/` está al día. No se calcula sobre el
    `.exe` —eso solo diría que existe— sino sobre **las fuentes de las que
    debería derivarse**.
    """
    h = hashlib.blake2b(digest_size=16)
    fuentes = sorted((RAIZ / "src" / "engine").rglob("*.py"))
    fuentes += sorted((RAIZ / "games" / juego).rglob("*.py"))
    fuentes += [RAIZ / "scripts" / "build_app.py"]
    nativa = RAIZ / "src" / "engine" / "native" / "motor_native.dll"
    if nativa.exists():
        fuentes.append(nativa)
    for f in fuentes:
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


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
    datos = _datos_nativos()
    if not any("motor_native" in pathlib.Path(o).name for o, _ in datos):
        # **Falla, no avisa.** La primera versión imprimía el aviso por stderr y
        # devolvía 0 igualmente, así que un script de release construía un
        # ejecutable degradado y se reportaba correcto — el fallo silencioso que
        # este mismo script existe para impedir.
        print(
            "no se construye sin `motor_native.dll`: el ejecutable arrancaría "
            "degradado al camino de numpy sin decirlo.\n"
            "    uv run python scripts/build_native.py",
            file=sys.stderr,
        )
        return 3
    for origen, destino in datos:
        orden += ["--add-data", f"{origen}{os.pathsep}{destino}"]
    if not consola:
        orden.append("--windowed")
    orden.append(str(entrada))

    t0 = time.perf_counter()
    res = subprocess.run(orden, cwd=RAIZ, check=False)
    if res.returncode != 0:
        return res.returncode

    exe = SALIDA / juego / f"{juego}.exe"
    ficheros = [f for f in (SALIDA / juego).rglob("*") if f.is_file()]
    total = sum(f.stat().st_size for f in ficheros)
    # El sello, para que un test pueda distinguir un bundle al día de uno viejo.
    (SALIDA / juego / SELLO).write_text(huella(juego), encoding="utf-8")
    print(
        f"\n  {exe.relative_to(RAIZ)}\n"
        f"  {total / 1e6:.1f} MB en {len(ficheros)} ficheros"
        f" · construido en {(time.perf_counter() - t0):.1f} s\n"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("juego", nargs="?", default="colonia")
    ap.add_argument("--limpiar", action="store_true")
    ap.add_argument(
        "--huella",
        action="store_true",
        help="imprime la huella del árbol y sale, sin construir nada",
    )
    ap.add_argument(
        "--sin-consola",
        action="store_true",
        help="sin ventana de consola. Se deja FUERA por omisión: sin consola, un "
        "fallo de arranque no deja rastro y el jugador ve una ventana que no abre",
    )
    args = ap.parse_args()
    if args.huella:
        print(huella(args.juego))
        return 0
    return construir(args.juego, limpiar=args.limpiar, consola=not args.sin_consola)


if __name__ == "__main__":
    raise SystemExit(main())
