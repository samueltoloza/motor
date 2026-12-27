"""Coste por paso de la misma partida a 60 Hz."""

import argparse

from benchmarks.paired import measure
from games.plataformas.jugar_valle import DT, SesionValle, valle

from engine.runtime import Engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--perfil", action="store_true", dest="profile")
    args = parser.parse_args()
    level = valle.cargar()
    reference = SesionValle(level, manual=False, interpolate=True)
    session = SesionValle(level, manual=False, interpolate=True, driven=True)
    runtime = Engine(headless=True, game_clock=session.reloj)
    runtime.start()

    def baseline():
        if reference.partida.pasos == 500:
            reference.reiniciar()
        reference.avanzar(DT)

    def before(context, dt):
        session.avanzar(dt)

    def candidate():
        if session.partida.pasos == 500:
            session.reiniciar()
        runtime.step(DT, before_frame=before, update=session.update)

    try:
        measure("valle", baseline, candidate, pairs=500, profile=args.profile, warm=False)
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
