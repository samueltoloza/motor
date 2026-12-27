"""Prueba física de Windows. Archiva cada ejecución sin sobrescribir la anterior."""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate_route(data, scale):
    from types import SimpleNamespace

    from benchmarks.fase25_valle import gpu_fisica as physical_gpu

    adapter = SimpleNamespace(name=data["adaptador"], adapter_type=data["tipo"])
    if not (
        physical_gpu(adapter)
        and data["resultado"] == "medido"
        and data["salida"] == "victoria"
        and data["paso_final"] == data["pasos_totales"] == 585
        and data["interpolado"]
        and data["escala_render_pct"] == int(scale)
        and data["costes"]
        and data["costes"]["muestras"] == data["dibujos"] > 1
    ):
        raise ValueError(f"Medición física incompleta para escala {scale}")


def main():
    from xml.etree import ElementTree

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output = ROOT / "build" / f"fase32-pc-{stamp}"
    output.mkdir(parents=True)
    print(f"Acta local en {output}", flush=True)
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join((str(ROOT), str(ROOT / "src"))),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
    )

    def run(label, *args, root=False):
        command = [sys.executable, "-m", *args]
        with (output / f"{label}.txt").open("x", encoding="utf-8") as log:
            print(command, file=log)
            with subprocess.Popen(
                command,
                cwd=ROOT if root else output,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
            ) as child:
                for line in child.stdout:
                    print(line, end="", flush=True)
                    print(line, end="", file=log)
                if child.wait():
                    raise SystemExit(f"Falló {label}. Revisa {output}")

    # Ejecutar en frío antes de cualquier prueba con render.
    prior = set((ROOT / "build").glob("fase25-pc-*"))
    try:
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-File",
                str(ROOT / "scripts/verificar_fase25.ps1"),
                "-EnFrio",
            ],
            check=True,
            cwd=ROOT,
            env=env,
        )
    finally:
        for folder in set((ROOT / "build").glob("fase25-pc-*")) - prior:
            shutil.copytree(folder, output / folder.name)

    for scale in ("100", "75", "50"):
        reports = output / "build"
        previous = set(reports.glob("fase26-cadencia-*.json"))
        run(
            f"valle-{scale}",
            "games.plataformas.jugar_valle",
            "--ventana",
            "--interpolar",
            "--resolucion",
            "801x603",
            "--cadencia",
            "--escala-render",
            scale,
        )
        (report,) = set(reports.glob("fase26-cadencia-*.json")) - previous
        data = json.loads(report.read_text(encoding="utf-8"))
        validate_route(data, scale)
        run(
            f"superficie-{scale}",
            "examples.runtime_diagnostics",
            "--ventana",
            "--frames",
            "600",
            "--escala-render",
            scale,
        )

    for rate in ("30", "144"):
        run(
            f"reloj-{rate}",
            "examples.simulation_clock",
            "--ventana",
            "--hz",
            rate,
            "--frames",
            rate,
        )
    run(
        "interpolacion",
        "examples.simulation_clock",
        "--ventana",
        "--tiempo-real",
        "--simulacion-hz",
        "10",
        "--frames",
        "1800",
    )
    run(
        "pruebas",
        "pytest",
        "tests/test_phase29_pixels.py",
        "tests/test_phase30_render.py",
        "tests/test_phase31_pixels.py",
        "tests/test_phase32.py",
        "--hardware",
        "-ra",
        f"--junitxml={output / 'pruebas.xml'}",
        root=True,
    )

    suite = ElementTree.parse(output / "pruebas.xml")
    if suite.find(".//skipped") is not None or suite.find(".//testcase") is None:
        raise SystemExit("Pruebas de hardware omitidas")
    input("Conecta el mando y lee la secuencia de docs/fase32-pc.md. Pulsa Intro para jugar.")
    run(
        "mando",
        "games.plataformas.jugar_valle",
        "--manual",
        "--mando",
        "--grabar",
        "manual.rpl",
        "--informe",
        "--cadencia",
        "--interpolar",
        "--escala-render",
        "75",
    )
    run("repeticion", "games.plataformas.jugar_valle", "--reproducir", "manual.rpl")
    report = max((output / "build").glob("fase26-manual-*.json"))
    data = json.loads(report.read_text(encoding="utf-8"))
    if data["resultado"] != "comprobado" or not data["vueltas_con_start"]:
        raise SystemExit("Falta comprobar la reanudación con Start")
    print(f"Pruebas automáticas y mando completados. Añade tu evaluación visual en {output}.")


if __name__ == "__main__":
    main()
