"""Arnés de campañas de mutación.

Una campaña responde a una pregunta que un criterio verde **no** responde: si el
banco sabría fallar. Se aplica un defecto plausible al fuente, se ejecuta el
banco del criterio y se anota qué test lo caza. Un banco vale lo que caza.

Las mutaciones son defectos que alguien cometería tocando ese código —un signo,
una convención, un factor—, no ruido sintáctico: mutar `+` por `-` en un sitio
que nadie ejecuta no dice nada de nadie.

El fuente se restaura siempre, incluso si el banco revienta.

Uso desde una campaña concreta:

    from benchmarks.mutacion import Mutacion, campana
    campana(RUTA_DEL_MODULO, "tests/test_x.py", MUTACIONES)
"""

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


@dataclass(frozen=True, slots=True)
class Mutacion:
    """Un defecto plausible: qué modela, qué texto sustituye y por qué."""

    id: str
    descripcion: str
    viejo: str
    nuevo: str


def _python() -> str:
    return str(RAIZ / ".venv" / "Scripts" / "python.exe")


def _correr_banco(banco) -> tuple[bool, list[str]]:
    rutas = [banco] if isinstance(banco, str) else list(banco)
    proc = subprocess.run(
        [
            _python(),
            "-m",
            "pytest",
            *rutas,
            "-q",
            "--hardware",
            "--no-header",
            "-p",
            "no:cacheprovider",
        ],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=1800,
    )
    fallos = [
        linea.split(" ", 1)[1].split(" - ")[0].split("::", 1)[-1]
        for linea in proc.stdout.splitlines()
        if linea.startswith(("FAILED ", "ERROR "))
    ]
    return proc.returncode == 0, fallos


def campana(objetivo: Path, banco, mutaciones, salida: Path | None = None) -> int:
    """Ejecuta la campaña. Devuelve el código de salida del proceso."""
    original = objetivo.read_text(encoding="utf-8")
    resultados: list[dict] = []
    try:
        ok, fallos = _correr_banco(banco)
        print(f"[base] verde={ok} {fallos}", flush=True)
        if not ok:
            print("el banco no está verde antes de mutar: campaña abortada")
            return 1
        for m in mutaciones:
            n = original.count(m.viejo)
            if n != 1:
                print(f"[{m.id}] NO APLICA: el patrón aparece {n} veces", flush=True)
                resultados.append(
                    {"id": m.id, "descripcion": m.descripcion, "estado": "no-aplicable"}
                )
                continue
            objetivo.write_text(original.replace(m.viejo, m.nuevo), encoding="utf-8")
            try:
                ok, fallos = _correr_banco(banco)
            finally:
                objetivo.write_text(original, encoding="utf-8")
            estado = "sobrevive" if ok else "cazada"
            print(f"[{m.id}] {estado:10} {fallos}", flush=True)
            resultados.append(
                {
                    "id": m.id,
                    "descripcion": m.descripcion,
                    "estado": estado,
                    "tests_que_la_cazan": fallos,
                }
            )
    finally:
        objetivo.write_text(original, encoding="utf-8")

    destino = salida or Path(sys.argv[1] if len(sys.argv) > 1 else "mutacion.json")
    destino.write_text(json.dumps(resultados, indent=2, ensure_ascii=False), encoding="utf-8")
    cazadas = sum(1 for r in resultados if r["estado"] == "cazada")
    vivas = [r["id"] for r in resultados if r["estado"] == "sobrevive"]
    print(f"\ncazadas {cazadas}/{len(resultados)}; sobreviven: {vivas}")
    return 0
