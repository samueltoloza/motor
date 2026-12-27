"""Coste de construir, consultar y encolar controles de UI."""

import argparse

import numpy as np
from benchmarks.paired import measure

from engine.render import TextOverlayFeature
from engine.ui import Ui, Widget, draw
from engine.ui.feature import _paint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    overlay = TextOverlayFeature(None, ancho=1920, alto=1080, capacidad=16384)
    for size in (200, 1000):
        widgets = [
            Widget(x=i % 40 * 42, y=i // 40 * 24, ancho=40, alto=23, etiqueta="Texto", z=i % 9)
            for i in range(size)
        ]
        ui = Ui(widgets)

        def compile_ui(widgets=widgets):
            return Ui(widgets).hit(2, 2)

        def direct(ui=ui):
            overlay.limpiar()
            _paint(ui, overlay, 6.0)

        def cached(ui=ui):
            overlay.limpiar()
            draw(ui, overlay)

        direct()
        reference = overlay._inst[: overlay._n].copy()
        cached()
        cached()
        np.testing.assert_array_equal(overlay._inst[: overlay._n], reference)
        measure(f"compilar-{size}", compile_ui, compile_ui, pairs=32, profile=args.profile)
        measure(f"encolar-{size}", direct, cached, pairs=4, profile=args.profile)


if __name__ == "__main__":
    main()
