"""Construye la library nativa del motor (Nivel C, ADR-0002 enmienda 1).

Subsistema 18 de la Fase 11. Tres cosas y ninguna es opcional:

1. **Falla diciendo qué falta.** Sin toolchain, el mensaje dice qué instalar y
   con qué comando; no un `FileNotFoundError` de `cl.exe`.
2. **El artefacto no entra en el control de versiones.** Se construye, no se
   distribuye — es lo que hace que el Nivel C no ate el repositorio a una
   plataforma.
3. **Los flags van con su porqué.** `/O2` sí; `/fp:fast` **no**, porque reasocia
   sumas en coma flotante y el criterio C3 compara el resultado nativo contra el
   de numpy: cambiar la aritmética cambiaría lo que se compara.

Uso:
    .venv\\Scripts\\python.exe scripts\\build_native.py
    .venv\\Scripts\\python.exe scripts\\build_native.py --limpiar
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUENTES = (
    RAIZ / "src" / "engine" / "native" / "colision.c",
    RAIZ / "src" / "engine" / "native" / "nearest.c",
    RAIZ / "src" / "engine" / "native" / "ray.c",
)
DESTINO = RAIZ / "src" / "engine" / "native" / "motor_native.dll"

#: Flags, con su justificación. Cambiarlos exige cambiar este comentario.
FLAGS = (
    "/nologo",
    "/O2",  # optimiza
    "/openmp",  # el kernel multihilo (S19b: 1,7× con 4 núcleos)
    "/arch:AVX2",  # deja vectorizar al compilador
    "/LD",  # library dinámica
)

#: Flags del enlazador. `/Brepro` es lo que hace **reproducible** el artefacto:
#: sin él MSVC estampa la hora en la cabecera PE y dos construcciones del mismo
#: fuente dan hashes distintos —medido: `e78b29d3dab9eabb` contra
#: `451cc72057525095`—. El criterio C7 lo exige, y sin este flag no se cumple.
FLAGS_ENLAZADO = ("/Brepro",)

#: **Deliberadamente ausente**: `/fp:fast`. Reasociar sumas en coma flotante
#: cambiaría el resultado del kernel, y el criterio C3 lo compara contra numpy
#: con una puerta del 1 % en pares resueltos. Un flag que mueve el resultado no
#: es una optimización: es otra física.
FLAGS_PROHIBIDOS = ("/fp:fast", "/fp:except-")

MENSAJE_SIN_TOOLCHAIN = """\
No hay toolchain de C++ en esta máquina.

El motor **funciona sin ella**: `engine.native` degrada al camino de numpy y la
suite pasa entera (criterio C6). Esto solo hace falta para construir el camino
nativo.

Para instalarla en Windows:

    winget install --id Microsoft.VisualStudio.2022.BuildTools -e ^
      --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools"

Comprobado lo que hay:
{detalle}
"""


def _vswhere() -> Path | None:
    ruta = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    return ruta if ruta.exists() else None


def entorno_msvc() -> tuple[dict[str, str] | None, str]:
    """El entorno de MSVC, o `None` con el detalle de qué faltó.

    `vswhere` localiza la instalación y `vcvarsall.bat` publica las variables.
    Es feo y es lo que hay: MSVC no es utilizable sin su entorno.
    """
    vsw = _vswhere()
    if vsw is None:
        return None, "  · vswhere.exe: NO ENCONTRADO (no hay Visual Studio instalado)"

    proc = subprocess.run(
        [
            str(vsw),
            "-products",
            "*",
            "-latest",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        capture_output=True,
        text=True,
    )
    lineas = proc.stdout.strip().splitlines()
    if not lineas:
        return None, (
            "  · vswhere.exe: OK\n"
            "  · workload de C++ (VC.Tools.x86.x64): NO INSTALADO\n"
            "    (hay Visual Studio, pero sin el compilador de C++)"
        )

    bat = Path(lineas[0]) / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
    if not bat.exists():
        return None, f"  · vcvarsall.bat: NO ENCONTRADO en {bat}"

    # `shell=True` desde un cwd neutro: la forma de lista con `>nul` falla porque
    # `cmd /c` se come las comillas de una ruta con espacios.
    salida = subprocess.run(
        f'"{bat}" x64 && set',
        capture_output=True,
        text=True,
        shell=True,
        cwd=r"C:\Windows",
    )
    if salida.returncode != 0:
        return None, f"  · vcvarsall.bat falló:\n{salida.stderr[:400]}"

    entorno = {}
    for linea in salida.stdout.splitlines():
        if "=" in linea:
            clave, valor = linea.split("=", 1)
            entorno[clave] = valor
    if not entorno:
        return None, "  · vcvarsall.bat no publicó variables"
    return entorno, f"  · toolchain OK en {lineas[0]}"


def construir(*, verboso: bool = True, destino: Path | None = None) -> int:
    """Construye la library. `destino` permite construir fuera del sitio
    vivo — lo necesita el test de reproducibilidad, porque Windows bloquea una
    DLL cargada y el proceso que la usa no puede sobrescribirla."""
    salida = Path(destino) if destino is not None else DESTINO
    for flag in FLAGS:
        if flag in FLAGS_PROHIBIDOS:  # pragma: no cover - guarda de edición
            raise SystemExit(f"{flag} está prohibido: mueve el resultado que C3 compara")

    entorno, detalle = entorno_msvc()
    if entorno is None:
        print(MENSAJE_SIN_TOOLCHAIN.format(detalle=detalle), file=sys.stderr)
        return 2

    # Ruta ABSOLUTA de `cl.exe`: Windows resuelve el ejecutable con el PATH del
    # proceso padre, no con el del `env` que se le pasa.
    # vcvarsall puede publicar Path o PATH. El dict leído de «set» distingue
    # mayúsculas aunque el entorno de Windows no las distinga.
    rutas = next((v for k, v in entorno.items() if k.upper() == "PATH"), "")
    cl = shutil.which("cl.exe", path=rutas)
    if cl is None:
        print("el entorno de MSVC no publica cl.exe en su PATH", file=sys.stderr)
        return 2

    salida.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        cl,
        *FLAGS,
        "/Fe:" + str(salida),
        "/Fo:" + str(salida.parent) + "\\",
        *[str(f) for f in FUENTES],
        "/link",
        *FLAGS_ENLAZADO,
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=entorno, cwd=str(salida.parent))
    ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        print((proc.stdout + proc.stderr)[-4000:], file=sys.stderr)
        return 1

    # Basura del compilador: los `.obj`, `.exp` y `.lib` no sirven a nadie.
    for patron in ("*.obj", "*.exp", "*.lib"):
        for basura in salida.parent.glob(patron):
            basura.unlink(missing_ok=True)

    digest = hashlib.blake2b(salida.read_bytes(), digest_size=8).hexdigest()
    if verboso:
        print(f"{salida.name}: {salida.stat().st_size} B · blake2b {digest}")
        print(f"flags: {' '.join(FLAGS)} /link {' '.join(FLAGS_ENLAZADO)}")
        print(f"construido en {ms:.0f} ms")
    if destino is None:
        for module in ("camera_ext", "kernels", "rigid_ext"):
            result = build_extension(module, environment=entorno, compiler=cl, verbose=verboso)
            if result:
                return result
    return 0


def build_extension(
    module: str, *, environment: dict[str, str], compiler: str, verbose: bool = True
) -> int:
    """Construye la extensión CPython seleccionada (METH_FASTCALL) junto al Nivel C."""
    source = RAIZ / "src" / "engine" / "native" / f"{module}.c"
    if not source.exists():
        print(f"No existe el código de la extensión {module}", file=sys.stderr)
        return 1
    ext = sysconfig.get_config_var("EXT_SUFFIX") or ".pyd"
    output = source.with_name(f"{module}{ext}")
    include = Path(sysconfig.get_path("include"))
    libs = Path(sys.base_prefix) / "libs"
    if not include.exists() or not libs.exists():
        if verbose:
            print(f"{module} omitido: faltan cabeceras/libs en {sys.base_prefix}")
        return 1

    cmd = [
        compiler,
        "/nologo",
        "/O2",
        "/MD",  # comparte ucrtbase.dll con CPython (evita divergencias de 1 ULP en libm)
        *(["/arch:AVX2"] if module == "camera_ext" else []),
        "/LD",
        f"/I{include}",
        str(source),
        f"/Fe:{output}",
        f"/Fo:{output.parent}\\",
        "/link",
        f"/LIBPATH:{libs}",
        *FLAGS_ENLAZADO,
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd, capture_output=True, text=True, env=environment, cwd=str(output.parent)
    )
    ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        print((proc.stdout + proc.stderr)[-4000:], file=sys.stderr)
        return 1
    for pattern in ("*.obj", "*.exp", "*.lib"):
        for artifact in output.parent.glob(pattern):
            artifact.unlink(missing_ok=True)
    if verbose:
        digest = hashlib.blake2b(output.read_bytes(), digest_size=8).hexdigest()
        print(f"{output.name}: {output.stat().st_size} B · blake2b {digest}")
        print(f"construido en {ms:.0f} ms")
    return 0


def limpiar() -> int:
    for patron in (
        "motor_native.dll",
        "camera_ext*.pyd",
        "kernels*.pyd",
        "rigid_ext*.pyd",
        "*.obj",
        "*.exp",
        "*.lib",
        "*.pdb",
    ):
        for fichero in DESTINO.parent.glob(patron):
            fichero.unlink(missing_ok=True)
            print(f"borrado {fichero.name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limpiar", action="store_true", help="borra el artefacto")
    ap.add_argument("--silencioso", action="store_true")
    args = ap.parse_args()
    if args.limpiar:
        return limpiar()
    return construir(verboso=not args.silencioso)


if __name__ == "__main__":
    raise SystemExit(main())
