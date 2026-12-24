"""Valle del Arco. Sin opciones ejecuta la ruta verificable sin GPU.

--ventana reproduce el recorrido. --manual permite jugar con WASD, espacio
para saltar, R para volver al inicio y Escape para salir.
"""

import argparse
import math
import time

from engine.camera import FollowCamera
from engine.collision import (
    BODY_HEIGHT,
    STATIC_SOURCE,
    ScalarCollider,
    ScalarDynamicWorld,
    SurfacePhysics,
    TriangleGrid,
    rigid,
)
from engine.geometry import Solid
from games.plataformas import valle

DT = 1 / 60
CELDA = 0.75
REGLAS = {
    valle.HIERBA: SurfacePhysics(0.38),
    valle.RESBALADIZO: SurfacePhysics(0.015, math.cos(math.radians(10))),
    valle.LODO: SurfacePhysics(0.85),
}
# z del hito, tipo de suelo, fuente. No hay avance por caducidad.
HITOS = (
    (18, valle.HIERBA, STATIC_SOURCE),
    (8, valle.NORMAL, -1),
    (1, valle.RESBALADIZO, -1),
    (-4, valle.LODO, -1),
    (-10, valle.NORMAL, -1),
    (-15, valle.NORMAL, 1),
    (-24, valle.NORMAL, -1),
)


class Partida:
    """Toda la simulación, incluido el seguimiento de cámara, en un paso fijo."""

    def __init__(self, nivel):
        self.nivel = nivel
        self.rejilla = TriangleGrid(nivel.collision, cell_size=CELDA)
        self.consultas = ScalarCollider(self.rejilla)
        (balsa,) = nivel.movers
        self.origen = balsa.origin
        self.movil = TriangleGrid(balsa.collision, cell_size=CELDA)
        self.mundo = ScalarDynamicWorld(self.rejilla)
        self.mundo.add(self.movil, balsa.source, rigid(None, self.origen))
        self.pos = (0.0, BODY_HEIGHT / 2, 21.0)
        self.vel = (0.0, 0.0, 0.0)
        self.camara = FollowCamera(distance=5.0)
        self.camara.reset(self.pos)
        self.pasos = self.hitos = 0
        self.metros = self.transporte = 0.0
        self.vida = 100
        self.apoyo = None
        self.estadisticas = {}

    @property
    def victoria(self):
        return self.hitos == len(HITOS) and self.transporte > 0.05 and self.vida > 0

    @property
    def meta_manual(self):
        # Los hitos son sondas de la prueba automática. Un salto puede
        # sobrevolarlos. En modo manual cuenta llegar al patio sobre la balsa.
        return (
            self.apoyo is not None
            and self.apoyo.source == STATIC_SOURCE
            and self.apoyo.walkable
            and abs(self.pos[0]) < 2.4
            and self.pos[2] <= -23.8
            and self.transporte > 0.05
            and self.vida > 0
        )

    @property
    def perdido(self):
        return self.pos[1] < -2 or self.vida <= 0

    def paso(self, lateral=0.0, avance=1.0, salto=False):
        self.pasos += 1
        x, y, z = self.origen
        self.mundo.set_translation(1, x + 0.95 * math.sin(self.pasos * DT * 1.8), y, z)
        vx, vy, vz = self.vel
        if self.apoyo is None or self.apoyo.walkable:
            magnitud = max(1.0, math.hypot(lateral, avance))
            rapidez = 5.0
            if self.apoyo and self.apoyo.surface_id == valle.LODO:
                rapidez = 3.0
            # Sin entrada la velocidad tangencial se pierde por rozamiento.
            aceleracion = 28.0 if self.apoyo else 8.0
            if lateral or avance:
                limite = aceleracion * DT
                vx += max(-limite, min(limite, lateral * rapidez / magnitud - vx))
                vz += max(-limite, min(limite, -avance * rapidez / magnitud - vz))
            if salto and self.apoyo:
                vy = 7.0
        posiciones, velocidades = self.mundo.step(
            [self.pos],
            [(vx, vy, vz)],
            dt=DT,
            gravity=-18.0,
            height=BODY_HEIGHT,
            friction=0.3,
            surfaces=REGLAS,
            stats=self.estadisticas,
        )
        self.metros += math.dist(self.pos, posiciones[0])
        self.pos, self.vel = posiciones[0], velocidades[0]
        self.transporte += self.estadisticas["transported"]
        anterior = self.apoyo
        (self.apoyo,) = self.mundo.support_contacts
        if self.apoyo:
            tipo = self.apoyo.surface_id
            if not anterior or (anterior.source, anterior.surface_id) != (self.apoyo.source, tipo):
                if tipo == valle.DANIO:
                    self.vida -= self.apoyo.surface_param
                if tipo == valle.IMPULSO:
                    self.vel = (self.vel[0], float(self.apoyo.surface_param), self.vel[2])
            if self.hitos < len(HITOS):
                meta, suelo, fuente = HITOS[self.hitos]
                if (
                    abs(self.pos[2] - meta) < 0.2
                    and abs(self.pos[0]) < 2.4
                    and self.apoyo.source == fuente
                    and suelo == tipo
                    and self.apoyo.walkable
                ):
                    self.hitos += 1
        self.camara.update(self.pos, yaw=0.0, pitch=0.32, dt=DT, grid=self.consultas)


def recorrido(nivel, *, observar=None, limite=1200):
    partida = Partida(nivel)
    for _ in range(limite):
        partida.paso()
        if observar is not None:
            observar(partida)
        if partida.perdido or partida.victoria:
            break
    return partida


def pintor_valle(nivel, *, vsync=True):
    from games.plataformas.__main__ import _Pintor

    personaje = Solid.merge(
        Solid.cylinder(0.35, 1.1, 12, material=valle.TEJA),
        Solid.sphere(0.34, center=(0, 0.56, 0), material=valle.CAL),
        Solid.box((0.45, 0.52, 0.18), (0, 0.12, 0.33), material=valle.TRONCO),
    )
    return _Pintor(
        nivel.visual,
        {},
        b"",
        nivel.materials,
        extras=(nivel.movers[0].visual, personaje.to_mesh_asset()),
        vsync=vsync,
    )


def jugar(nivel, manual):
    from engine.platform import Input, Key

    pintor = pintor_valle(nivel)
    partida = Partida(nivel)
    entrada = Input(pintor.ventana)
    try:
        futuro = time.perf_counter()
        while manual or partida.pasos < 1200:
            estado = entrada.update()
            if estado.pressed(Key.ESCAPE):
                break
            if manual:
                if estado.just_pressed(Key.R) or partida.perdido:
                    partida = Partida(nivel)
                partida.paso(
                    estado.axis(Key.A, Key.D),
                    estado.axis(Key.S, Key.W),
                    estado.just_pressed(Key.SPACE),
                )
            else:
                partida.paso()
            if not pintor.frame(partida.camara, (partida.mundo.source_origin(1), partida.pos)):
                break
            if manual and partida.meta_manual:
                print("¡Llegaste al patio del Valle del Arco!")
                break
            if not manual and (partida.victoria or partida.perdido):
                break
            futuro += DT
            time.sleep(max(0.0, futuro - time.perf_counter()))
    finally:
        entrada.close()
        pintor.cerrar()
    return partida


def main():
    parser = argparse.ArgumentParser(description="Valle del Arco")
    parser.add_argument("--ventana", action="store_true")
    parser.add_argument("--manual", action="store_true")
    args = parser.parse_args()
    nivel = valle.cargar()
    partida = jugar(nivel, args.manual) if args.ventana or args.manual else recorrido(nivel)
    print(
        f"Hitos {partida.hitos}/{len(HITOS)} en {partida.pasos} pasos, "
        f"distancia {partida.metros:.3f} m, transporte {partida.transporte:.3f} m, "
        f"vida {partida.vida}, posición final {partida.pos}"
    )
    return 0 if partida.victoria or args.manual else 1


if __name__ == "__main__":
    raise SystemExit(main())
