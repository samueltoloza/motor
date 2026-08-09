"""Genera `docs/manual/Motor-Manual.pdf` desde `docs/manual/manual.html`.

El PDF **no vive en git**, igual que la biblioteca nativa: es un artefacto
derivado y binario, y meterlo versionado significaría 700 KB nuevos por cada
corrección de una coma. Lo que sí vive en git es su fuente HTML, que es texto y
se puede revisar en un diff.

Se imprime con Chrome en modo headless porque es lo que hay en la máquina de
referencia y porque respeta `@page`, los saltos de página y el SVG inline sin
pedir una dependencia más. No hace falta instalar nada.

Antes de generar, **ejecuta los ejemplos**: `examples/manual_verificado.py` es la
prueba de que el código del manual compila y hace lo que dice. Un manual con
ejemplos que ya no funcionan es peor que no tener manual, porque cuesta tiempo
antes de que el lector desconfíe.

Uso:  .venv\\Scripts\\python.exe scripts/build_manual.py [--sin-verificar]
"""

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RAIZ / "docs" / "manual" / "manual.html"
SALIDA = RAIZ / "docs" / "manual" / "Motor-Manual.pdf"
EJEMPLOS = RAIZ / "examples" / "manual_verificado.py"

#: Dónde buscar un navegador que sepa imprimir. Se prueban en orden y se usa el
#: primero que exista; Edge vale igual que Chrome, los dos son Chromium.
NAVEGADORES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path("/usr/bin/google-chrome"),
    Path("/usr/bin/chromium"),
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
)


def navegador() -> Path:
    for ruta in NAVEGADORES:
        if ruta.exists():
            return ruta
    raise SystemExit(
        "no se encontró Chrome ni Edge para imprimir el PDF.\n"
        "Instala uno, o abre docs/manual/manual.html en tu navegador e imprime a PDF "
        "con márgenes por omisión y sin cabeceras."
    )


def main() -> int:
    if "--sin-verificar" not in sys.argv:
        print("[1/2] ejecutando los ejemplos del manual...")
        proc = subprocess.run([sys.executable, str(EJEMPLOS)], cwd=RAIZ)
        if proc.returncode != 0:
            print(
                "\nLos ejemplos del manual NO pasan, así que el manual está mintiendo "
                "en alguna parte. Arréglalo antes de generar el PDF, o pasa "
                "--sin-verificar si sabes lo que haces.",
                file=sys.stderr,
            )
            return 1

    exe = navegador()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.unlink(missing_ok=True)
    print(f"[2/2] imprimiendo con {exe.name}...")
    subprocess.run(
        [
            str(exe),
            "--headless",
            "--disable-gpu",
            # Sin esto Chrome estampa la URL del fichero y la fecha en cada
            # página, encima del contenido y con su propia tipografía.
            "--no-pdf-header-footer",
            f"--print-to-pdf={SALIDA}",
            FUENTE.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    if not SALIDA.is_file():
        print("Chrome terminó sin error y no escribió el PDF.", file=sys.stderr)
        return 1
    print(f"OK  {SALIDA.relative_to(RAIZ)} · {SALIDA.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
