"""Sobreprecio de registrar las órdenes y el estado de una ruta completa."""

import argparse

from benchmarks.paired import measure
from games.plataformas import replay, valle
from games.plataformas.jugar_valle import SesionValle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    data = valle.DESTINO.read_bytes()
    level = valle.cargar(data)

    def route(capture=False):
        session = SesionValle(level, manual=False, driven=True)
        if capture:
            session.recorder = replay.ValleyRecorder(data, False)
        player = replay.run_route(session)
        assert player.victoria and player.pasos == 585
        if capture:
            assert len(session.recorder.tape) == 585

    measure("ruta", route, lambda: route(True), pairs=4, profile=args.profile)


if __name__ == "__main__":
    main()
