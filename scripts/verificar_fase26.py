"""Verificación local del Valle del Arco desde el repositorio o el ZIP de la fase 26."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from benchmarks.fase25_valle import gpu_fisica

RAIZ = Path(__file__).resolve().parents[1]
CASOS = (
    "tests/test_bloque105.py",
    "tests/test_bloque104.py",
    "tests/test_terrain.py",
    "tests/test_assets.py",
    "tests/test_puertas_absolutas.py",
    "tests/test_layering.py",
    "tests/test_bloque103.py",
    "tests/test_bloque102.py",
    "tests/test_bloque101.py",
    "tests/test_bloque100.py",
    "tests/test_bloque99.py",
    "tests/test_jugabilidad.py",
    "tests/test_input.py",
    "tests/test_fase26.py",
    "tests/test_slice.py::TestSeparacionMotorJuego",
)


def ejecutar(carpeta, modulo, *args):
    entorno = os.environ.copy()
    entorno["PYTHONPATH"] = os.pathsep.join((str(RAIZ / "src"), str(RAIZ)))
    entorno["PYTHONIOENCODING"] = "utf-8"
    subprocess.run([sys.executable, "-m", modulo, *args], cwd=carpeta, env=entorno, check=True)


def comprobar_ventana(datos):
    if (
        datos["prueba"] != "fase26_cadencia"
        or datos["modo"] != "automatico"
        or datos["salida"] != "victoria"
        or datos["paso_final"] != 585
        or datos["pasos_totales"] != 585
        or datos["resultado"] not in ("medido", "sin_datos")
    ):
        raise RuntimeError("la ventana no completó la ruta esperada")
    print("Adaptador", datos["adaptador"], datos["tipo"], datos["backend"])
    print("Pasos descartados por demora", datos["pasos_descartados"])
    if datos["resultado"] != "medido" or not datos["normal"]["intervalos"]:
        print("Faltan dibujos consecutivos para medir la cadencia.")
        return 2
    adaptador = SimpleNamespace(name=datos["adaptador"], adapter_type=datos["tipo"])
    if not gpu_fisica(adaptador):
        print("Recorrido funcional. Este adaptador no acredita una GPU física.")
        return 2
    print("Cadencia recogida con GPU física. El presupuesto en frío se verifica por separado.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--headless", action="store_true", help="sólo pruebas sin dibujo")
    modos.add_argument("--ventana", action="store_true", help="incluir ventanas y medir la ruta")
    args = parser.parse_args()
    carpeta = RAIZ / "build"
    carpeta.mkdir(exist_ok=True)
    salida = Path(tempfile.mkdtemp(prefix="fase26-cierre-", dir=carpeta))
    print("Resultados locales en", salida, flush=True)
    xml = salida / "pruebas.xml"
    seleccion = ("--hardware",) if args.ventana else ("-m", "not gpu and not window")
    ejecutar(RAIZ, "games.plataformas.jugar_valle")
    ejecutar(RAIZ, "pytest", *CASOS, *seleccion, "--tb=short", f"--junitxml={xml}")
    casos = ET.parse(xml).findall(".//testcase")
    if not casos or any(c.find("skipped") is not None for c in casos):
        raise RuntimeError("selección vacía o con pruebas omitidas")
    print(len(casos), "pruebas aprobadas", flush=True)
    if not args.ventana:
        print("Verificación sin ventana. GPU y mando físico pendientes.")
        return 0
    # El juego escribe en build bajo el directorio de trabajo. Sólo se admite
    # un informe nuevo de esta ejecución, aunque existan muchos anteriores.
    ejecutar(salida, "games.plataformas.jugar_valle", "--ventana", "--cadencia")
    (archivo,) = (salida / "build").glob("fase26-cadencia-*.json")
    return comprobar_ventana(json.loads(archivo.read_text(encoding="utf-8")))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        OSError,
        subprocess.CalledProcessError,
        ET.ParseError,
        KeyError,
        ValueError,
        RuntimeError,
    ) as exc:
        print("No se pudo completar la verificación.", exc, file=sys.stderr)
        raise SystemExit(1) from exc
