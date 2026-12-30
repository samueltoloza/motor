"""Corredor jugable genérico para cualquier escena JSON exportada por `arco-editor`.

Ejemplos:
    python -m games.plataformas.jugar_escena --archivo nivel.json
    python -m games.plataformas.jugar_escena --archivo nivel.json --headless --pasos 240
    python -m games.plataformas.jugar_escena --archivo nivel.json --resolucion 1280x720

Controles en ventana:
    WASD              mover respecto a la cámara
    Espacio / A       saltar
    Click derecho     rotar cámara (o Flechas Izq/Der)
    P                 pausar / reanudar
    B                 alternar cámara lenta (0,25×)
    C / Z             guardar / volver a marca de práctica
    R                 reiniciar nivel completo al inicio
    Escape            salir
"""

import argparse
import math
from copy import copy, deepcopy
from pathlib import Path

import numpy as np

from engine.assets import GltfMaterial
from engine.camera import FollowCamera
from engine.collision import (
    BODY_HEIGHT,
    ScalarCollider,
    ScalarDynamicWorld,
    SurfacePhysics,
    TriangleGrid,
    rigid,
)
from engine.core import FIXED_DT, GameClock
from engine.geometry import SceneDocument, Solid, load_level
from engine.render import (
    LevelFeature,
    MaterialTable,
    RenderFeature,
    TextOverlayFeature,
    look_to,
    perspective,
    register_gltf_materials,
)
from engine.runtime import Engine

DT = FIXED_DT
CAMARA_LENTA = 0.25
INCLINACION = 0.32
CELDA = 0.75
PROBE_MARGIN = 0.25
RESPAWN_DELAY = 0.45
TELEPORT_COOLDOWN = 0.75

# IDs de superficie compartidos con `games.plataformas.valle` y `arco-editor`.
NORMAL, HIERBA, RESBALADIZO, LODO, DANIO, IMPULSO = range(6)
REGLAS = {
    HIERBA: SurfacePhysics(0.38),
    RESBALADIZO: SurfacePhysics(0.015, math.cos(math.radians(10))),
    LODO: SurfacePhysics(0.85),
}


def parse_resolution(value):
    width, _, height = value.lower().partition("x")
    if not (value.isascii() and width.isdecimal() and height.isdecimal()):
        raise argparse.ArgumentTypeError("se espera ANCHOxALTO, por ejemplo 1280x720")
    w, h = int(width), int(height)
    if not (1 <= w <= 8192 and 1 <= h <= 8192):
        raise argparse.ArgumentTypeError("cada dimensión debe estar entre 1 y 8192")
    return w, h


def _translate_mat(pos):
    m = np.eye(4, dtype=np.float32)
    m[3, 0] = float(pos[0])
    m[3, 1] = float(pos[1])
    m[3, 2] = float(pos[2])
    return m


def _rot_y_mat(yaw):
    cos_y, sin_y = math.cos(yaw), math.sin(yaw)
    return np.array(
        [
            [cos_y, 0.0, -sin_y, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [sin_y, 0.0, cos_y, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )


class EscenaActiva:
    """Simulación física completa de un `SceneDocument` compilado."""

    def __init__(self, doc: SceneDocument, nivel=None):
        self.doc = doc
        self.gameplay = doc.gameplay
        self.nivel = load_level(doc.compile()) if nivel is None else nivel
        self.bindings = doc.mover_bindings()
        self.rejilla = TriangleGrid(self.nivel.collision, cell_size=CELDA)
        self.consultas = ScalarCollider(self.rejilla)
        self.mundo = ScalarDynamicWorld(self.rejilla)
        self.moviles = {}
        for mover in self.nivel.movers:
            spec = self.bindings[mover.source][1]
            grid = TriangleGrid(mover.collision, cell_size=CELDA)
            self.mundo.add(grid, mover.source, rigid(None, mover.origin))
            self.moviles[mover.source] = (grid, mover.origin, spec)

        self.coins = [e for e in doc.entities if e.kind == "coin"]
        self.checkpoints = [e for e in doc.entities if e.kind == "checkpoint"]
        self.teleporters = [e for e in doc.entities if e.kind == "teleporter"]

        verts = self.nivel.visual.vertices
        min_y = float(verts[:, 1].min()) if len(verts) else self.gameplay.spawn[1]
        self.fall_y = min_y - 12.0
        self.estadisticas = {}
        self.camara = FollowCamera(distance=6.0, min_distance=None, probe_margin=PROBE_MARGIN)
        self.reiniciar(completo=True)

    def reiniciar(self, *, completo: bool = True):
        if completo:
            self.checkpoint_pos = tuple(float(c) for c in self.gameplay.spawn)
            self.checkpoint_name = "Inicio"
            self.collected_coins: set[str] = set()
            self.deaths = 0
            self.elapsed = 0.0
            self.pasos = 0
            self.metros = 0.0
            self.transporte = 0.0
            self.victoria = False
        self.pos = tuple(float(c) for c in self.checkpoint_pos)
        self.vel = (0.0, 0.0, 0.0)
        self.yaw = 0.0
        self.pitch = INCLINACION
        self.vida = 100
        self.apoyo = None
        self.perdido = False
        self.teleport_cooldown = 0.0
        self.estadisticas = {}
        for source, (_, origin, _) in self.moviles.items():
            self.mundo.set_translation(source, origin[0], origin[1], origin[2])
        self.camara.reset(self.pos)
        self.camara.update(self.pos, yaw=self.yaw, pitch=self.pitch, dt=0.0, grid=self.consultas)

    def copia_practica(self):
        otra = copy(self)
        otra.mundo = self.mundo.fork()
        otra.camara = deepcopy(self.camara)
        otra.estadisticas = self.estadisticas.copy()
        otra.collected_coins = set(self.collected_coins)
        return otra

    def mover_origin(self, source):
        return self.mundo.source_origin(source)

    @property
    def coins_remaining(self) -> int:
        return max(0, len(self.coins) - len(self.collected_coins))

    def paso(self, lateral=0.0, avance=0.0, salto=False):
        if self.victoria:
            return
        self.pasos += 1
        self.elapsed += DT
        self.teleport_cooldown = max(0.0, self.teleport_cooldown - DT)
        t = self.pasos * DT
        for source, (_, origin, spec) in self.moviles.items():
            s = math.sin(t * spec.speed)
            self.mundo.set_translation(
                source,
                origin[0] + spec.offset[0] * s,
                origin[1] + spec.offset[1] * s,
                origin[2] + spec.offset[2] * s,
            )

        vx, vy, vz = self.vel
        if self.apoyo is None or self.apoyo.walkable:
            magnitud = max(1.0, math.hypot(lateral, avance))
            rapidez = self.gameplay.move_speed
            if self.apoyo and self.apoyo.surface_id == LODO:
                rapidez *= 0.6
            aceleracion = 28.0 if self.apoyo else 8.0
            if lateral or avance:
                sin_y = math.sin(self.yaw)
                cos_y = math.cos(self.yaw)
                fwd_x, fwd_z = -sin_y, -cos_y
                right_x, right_z = cos_y, -sin_y
                dir_x = (right_x * lateral + fwd_x * avance) / magnitud
                dir_z = (right_z * lateral + fwd_z * avance) / magnitud
                limite = aceleracion * DT
                vx += max(-limite, min(limite, dir_x * rapidez - vx))
                vz += max(-limite, min(limite, dir_z * rapidez - vz))
            if salto and self.apoyo:
                vy = self.gameplay.jump_speed

        posiciones, velocidades = self.mundo.step(
            [self.pos],
            [(vx, vy, vz)],
            dt=DT,
            gravity=self.gameplay.gravity,
            height=BODY_HEIGHT,
            friction=0.3,
            surfaces=REGLAS,
            stats=self.estadisticas,
        )
        self.metros += math.dist(self.pos, posiciones[0])
        self.pos, self.vel = posiciones[0], velocidades[0]
        self.transporte += self.estadisticas.get("transported", 0.0)
        anterior = self.apoyo
        (self.apoyo,) = self.mundo.support_contacts
        if self.apoyo:
            tipo = self.apoyo.surface_id
            if not anterior or (anterior.source, anterior.surface_id) != (self.apoyo.source, tipo):
                if tipo == DANIO:
                    self.vida -= self.apoyo.surface_param
                if tipo == IMPULSO:
                    self.vel = (self.vel[0], float(self.apoyo.surface_param), self.vel[2])

        # Interacción con entidades de juego: monedas, checkpoints y portales.
        for coin in self.coins:
            if (
                coin.name not in self.collected_coins
                and math.dist(self.pos, coin.position) <= coin.radius + 0.45
            ):
                self.collected_coins.add(coin.name)

        for cp in self.checkpoints:
            if math.dist(self.pos, cp.position) <= cp.radius + 0.55:
                self.checkpoint_pos = tuple(float(c) for c in cp.position)
                self.checkpoint_name = cp.name

        if self.teleport_cooldown <= 0.0:
            for tp in self.teleporters:
                if math.dist(self.pos, tp.position) <= tp.radius + 0.45:
                    self.pos = tuple(float(c) for c in tp.target)
                    self.vel = (0.0, 0.0, 0.0)
                    self.teleport_cooldown = TELEPORT_COOLDOWN
                    self.camara.reset(self.pos)
                    break

        coins_ok = (not self.gameplay.require_all_coins) or (
            len(self.collected_coins) >= len(self.coins)
        )
        if (
            coins_ok
            and math.dist(self.pos, self.gameplay.goal) <= self.gameplay.goal_radius
            and self.vida > 0
        ):
            self.victoria = True
        elif self.pos[1] < self.fall_y or self.vida <= 0:
            self.perdido = True

        self.camara.update(self.pos, yaw=self.yaw, pitch=self.pitch, dt=DT, grid=self.consultas)


class _EscenaFeature(RenderFeature):
    """Dibuja el nivel compilado, sus móviles, avatar, meta y entidades."""

    def __init__(self, gfx, escena: EscenaActiva):
        self.gfx = gfx
        self.escena = escena
        nivel = escena.nivel
        self.table = MaterialTable(gfx)

        base_len = len(nivel.materials)
        extra_mats = (
            GltfMaterial("entity_coin", (1.0, 0.78, 0.10, 1.0), 0.9, 0.2),
            GltfMaterial("entity_cp_off", (0.14, 0.76, 0.95, 1.0), 0.1, 0.35),
            GltfMaterial("entity_cp_on", (0.14, 0.95, 0.42, 1.0), 0.1, 0.3),
            GltfMaterial("entity_portal", (0.68, 0.22, 0.98, 1.0), 0.3, 0.2),
        )
        all_materials = (*nivel.materials, *extra_mats)
        mat_coin = base_len
        mat_cp_off = base_len + 1
        mat_cp_on = base_len + 2
        mat_portal = base_len + 3

        mat_player = 1 if base_len > 1 else 0
        mat_goal = 9 if base_len > 9 else mat_coin

        player_mesh = Solid.merge(
            Solid.cylinder(0.35, 1.1, 16, material=mat_player),
            Solid.sphere(0.28, center=(0.0, 0.72, 0.0), material=0),
            Solid.box((0.42, 0.48, 0.16), (0.0, 0.1, -0.32), material=mat_goal),
        ).to_mesh_asset()
        goal_radius = min(max(0.35, escena.gameplay.goal_radius * 0.45), 1.4)
        goal_mesh = Solid.merge(
            Solid.cylinder(goal_radius, 0.22, 24, (0.0, -0.5, 0.0), material=mat_goal),
            Solid.cylinder(0.14, 3.2, 16, (0.0, 1.1, 0.0), material=mat_goal),
            Solid.sphere(0.38, 10, 18, (0.0, 2.75, 0.0), material=mat_goal),
        ).to_mesh_asset()

        prof = [
            (
                0.34 + 0.12 * math.cos(2.0 * math.pi * k / 10),
                0.14 * math.sin(2.0 * math.pi * k / 10),
            )
            for k in range(10)
        ]
        prof.append(prof[0])
        coin_mesh = (
            Solid.revolve(np.asarray(prof, dtype=np.float64), segments=16, material=mat_coin)
            .rotate_x(math.pi / 2)
            .to_mesh_asset()
        )
        cp_off_mesh = Solid.merge(
            Solid.cylinder(0.12, 1.8, 12, (0.0, 0.2, 0.0), material=mat_cp_off),
            Solid.cone(0.34, 0.65, 8, (0.0, 1.4, 0.0), material=mat_cp_off),
        ).to_mesh_asset()
        cp_on_mesh = Solid.merge(
            Solid.cylinder(0.12, 1.8, 12, (0.0, 0.2, 0.0), material=mat_cp_on),
            Solid.cone(0.34, 0.65, 8, (0.0, 1.4, 0.0), material=mat_cp_on),
        ).to_mesh_asset()
        portal_mesh = (
            Solid.revolve(np.asarray(prof, dtype=np.float64), segments=18, material=mat_portal)
            .scale(2.2, 2.2, 2.2)
            .rotate_x(math.pi / 2)
            .to_mesh_asset()
        )
        portal_target_mesh = (
            Solid.revolve(np.asarray(prof, dtype=np.float64), segments=16, material=mat_portal)
            .scale(1.4, 1.0, 1.4)
            .to_mesh_asset()
        )

        all_meshes = [
            nivel.visual,
            *(m.visual for m in nivel.movers),
            player_mesh,
            goal_mesh,
            coin_mesh,
            cp_off_mesh,
            cp_on_mesh,
            portal_mesh,
            portal_target_mesh,
        ]
        used = tuple(dict.fromkeys(i for mesh in all_meshes for i in mesh.materials_used))
        slots = register_gltf_materials(self.table, all_materials, used=used)

        self.static = LevelFeature(gfx, nivel.visual, self.table, slots)
        self.movers = [
            (m.source, LevelFeature(gfx, m.visual, self.table, slots)) for m in nivel.movers
        ]
        self.player = LevelFeature(gfx, player_mesh, self.table, slots)
        self.goal = LevelFeature(gfx, goal_mesh, self.table, slots)
        self.coin_features = [
            (c, LevelFeature(gfx, coin_mesh, self.table, slots)) for c in escena.coins
        ]
        self.cp_features = [
            (
                cp,
                LevelFeature(gfx, cp_off_mesh, self.table, slots),
                LevelFeature(gfx, cp_on_mesh, self.table, slots),
            )
            for cp in escena.checkpoints
        ]
        self.tp_features = [
            (
                tp,
                LevelFeature(gfx, portal_mesh, self.table, slots),
                LevelFeature(gfx, portal_target_mesh, self.table, slots),
            )
            for tp in escena.teleporters
        ]

    def build(self, world, destination):
        self.static.build(world, destination)
        for _, feat in self.movers:
            feat.build(world, destination)
        self.player.build(world, destination)
        self.goal.build(world, destination)
        for _, feat in self.coin_features:
            feat.build(world, destination)
        for _, f_off, f_on in self.cp_features:
            f_off.build(world, destination)
            f_on.build(world, destination)
        for _, f_src, f_dst in self.tp_features:
            f_src.build(world, destination)
            f_dst.build(world, destination)

    def _update_cameras(self):
        w, h = self.gfx.surface_size
        aspect = max(1, w) / max(1, h)
        eye = np.asarray(self.escena.camara.eye, dtype=np.float32)
        target = np.asarray(self.escena.camara.target, dtype=np.float32)
        up = np.asarray(self.escena.camara.up, dtype=np.float32)
        fwd = target - eye
        if float(np.linalg.norm(fwd)) < 1e-4:
            fwd = np.array([0.0, 0.0, -1.0], dtype=np.float32)
        view = look_to(eye, fwd, up)
        proj = perspective(math.radians(60.0), aspect, 0.1, 300.0)
        vp = view @ proj
        self.static.set_camera(vp)
        for source, feat in self.movers:
            feat.set_camera(_translate_mat(self.escena.mover_origin(source)) @ vp)
        self.player.set_camera(_rot_y_mat(self.escena.yaw) @ _translate_mat(self.escena.pos) @ vp)
        self.goal.set_camera(_translate_mat(self.escena.gameplay.goal) @ vp)

        spin = self.escena.elapsed * 2.6
        for coin, feat in self.coin_features:
            cx, cy, cz = coin.position
            bob = 0.16 * math.sin(self.escena.elapsed * 3.0 + cx)
            feat.set_camera(_rot_y_mat(spin) @ _translate_mat((cx, cy + bob, cz)) @ vp)
        for cp, f_off, f_on in self.cp_features:
            m = _translate_mat(cp.position) @ vp
            f_off.set_camera(m)
            f_on.set_camera(m)
        for tp, f_src, f_dst in self.tp_features:
            f_src.set_camera(_rot_y_mat(spin * 0.6) @ _translate_mat(tp.position) @ vp)
            f_dst.set_camera(_translate_mat(tp.target) @ vp)

    def extract(self, frame):
        self._update_cameras()
        written = self.static.extract(frame)
        for _, feat in self.movers:
            written += feat.extract(frame, sync_materials=False)
        written += self.player.extract(frame, sync_materials=False)
        written += self.goal.extract(frame, sync_materials=False)
        for coin, feat in self.coin_features:
            if coin.name not in self.escena.collected_coins:
                written += feat.extract(frame, sync_materials=False)
        for cp, f_off, f_on in self.cp_features:
            active = cp.name == self.escena.checkpoint_name
            written += (f_on if active else f_off).extract(frame, sync_materials=False)
        for _, f_src, f_dst in self.tp_features:
            written += f_src.extract(frame, sync_materials=False)
            written += f_dst.extract(frame, sync_materials=False)
        return written

    def render(self, render_pass):
        self.static.render(render_pass)
        for _, feat in self.movers:
            feat.render(render_pass)
        self.player.render(render_pass)
        self.goal.render(render_pass)
        for coin, feat in self.coin_features:
            if coin.name not in self.escena.collected_coins:
                feat.render(render_pass)
        for cp, f_off, f_on in self.cp_features:
            active = cp.name == self.escena.checkpoint_name
            (f_on if active else f_off).render(render_pass)
        for _, f_src, f_dst in self.tp_features:
            f_src.render(render_pass)
            f_dst.render(render_pass)

    def close(self):
        self.static.close()
        for _, feat in self.movers:
            feat.close()
        self.player.close()
        self.goal.close()
        for _, feat in self.coin_features:
            feat.close()
        for _, f_off, f_on in self.cp_features:
            f_off.close()
            f_on.close()
        for _, f_src, f_dst in self.tp_features:
            f_src.close()
            f_dst.close()
        self.table.close()


def ejecutar_headless(escena: EscenaActiva, pasos: int) -> EscenaActiva:
    """Ejecuta `pasos` ticks fijos sin GPU (útil para verificación automatizada)."""
    for _ in range(max(0, pasos)):
        escena.paso(lateral=0.0, avance=0.0, salto=False)
        if escena.victoria or escena.perdido:
            break
    return escena


def ejecutar_ventana(escena: EscenaActiva, titulo: str, size=(1280, 720)) -> EscenaActiva:
    from engine.platform import Gamepad, GamepadAxis, GamepadButton, Key, MouseButton, WindowConfig

    width, height = size
    reloj = GameClock()
    sky = escena.doc.environment.sky_color
    engine = Engine(
        game_clock=reloj,
        window_config=WindowConfig(title=titulo, width=width, height=height, resizable=True),
        scene_clear=(sky[0], sky[1], sky[2], 1.0),
    )
    try:
        feature = _EscenaFeature(engine.gfx, escena)
        overlay = TextOverlayFeature.for_surface(engine.gfx, width=width, height=height, px_em=14)
        engine.add_feature(feature)
        engine.add_feature(overlay)
        pad = Gamepad()
        marca = None
        last_mouse = None
        respawn_timer = None

        def update(context, dt):
            nonlocal marca, last_mouse, respawn_timer
            state = context.input_state
            if state.just_pressed(Key.ESCAPE):
                context.app.request_stop()
                return
            if state.just_pressed(Key.P):
                if reloj.paused:
                    reloj.resume()
                else:
                    reloj.pause()
            if state.just_pressed(Key.B):
                reloj.scale = CAMARA_LENTA if reloj.scale == 1.0 else 1.0
            if state.just_pressed(Key.R):
                escena.reiniciar(completo=True)
                respawn_timer = None
                reloj.resume()
            if state.just_pressed(Key.C) and not escena.perdido:
                marca = (escena.copia_practica(), reloj.scale)
            if state.just_pressed(Key.Z) and marca is not None:
                snap, scale = marca
                restored = snap.copia_practica()
                escena.__dict__.update(restored.__dict__)
                respawn_timer = None
                reloj.scale = scale

            # Orientación de cámara con click derecho o flechas izquierda/derecha.
            if state.button(MouseButton.RIGHT):
                mx, my = state.mouse
                if last_mouse is not None:
                    escena.yaw -= (mx - last_mouse[0]) * 0.006
                    escena.pitch = max(
                        -0.25, min(1.25, escena.pitch + (my - last_mouse[1]) * 0.005)
                    )
                last_mouse = (mx, my)
            else:
                last_mouse = None
            if state.pressed(Key.LEFT):
                escena.yaw += 2.2 * DT
            if state.pressed(Key.RIGHT):
                escena.yaw -= 2.2 * DT

            pad.update()
            lateral = (1.0 if state.pressed(Key.D) else 0.0) - (
                1.0 if state.pressed(Key.A) else 0.0
            )
            avance = (1.0 if state.pressed(Key.W) else 0.0) - (1.0 if state.pressed(Key.S) else 0.0)
            salto = state.just_pressed(Key.SPACE) or state.pressed(Key.SPACE)
            if pad.connected:
                lx, ly = pad.stick(GamepadAxis.LEFT_X, GamepadAxis.LEFT_Y)
                if abs(lx) > 0.15:
                    lateral = lx
                if abs(ly) > 0.15:
                    avance = -ly
                if bool(pad.buttons[GamepadButton.A]):
                    salto = True

            if not reloj.paused:
                if escena.perdido:
                    if respawn_timer is None:
                        respawn_timer = RESPAWN_DELAY
                    else:
                        respawn_timer -= DT
                        if respawn_timer <= 0.0:
                            escena.deaths += 1
                            escena.reiniciar(completo=False)
                            respawn_timer = None
                else:
                    escena.paso(lateral=lateral, avance=avance, salto=salto)

            dist_meta = math.dist(escena.pos, escena.gameplay.goal)
            if escena.victoria:
                estado = "META ALCANZADA"
            elif escena.perdido:
                estado = "CAIDA - REAPARECIENDO EN CHECKPOINT"
            elif reloj.paused:
                estado = "PAUSA"
            elif (
                escena.gameplay.require_all_coins
                and escena.coins_remaining > 0
                and dist_meta <= escena.gameplay.goal_radius + 1.0
            ):
                estado = f"FALTAN {escena.coins_remaining} MONEDAS"
            else:
                estado = "EN CURSO"

            hud_mid = (
                f"VIDA {escena.vida}  META {dist_meta:.1f}m  "
                f"TIEMPO {escena.elapsed:.1f}s  CP {escena.checkpoint_name}"
            )
            if escena.coins:
                hud_mid += f"  MONEDAS {len(escena.collected_coins)}/{len(escena.coins)}"
            if reloj.scale != 1.0:
                hud_mid += f"  VEL {reloj.scale:.2f}x"

            overlay.clear()
            overlay.label(16, 16, f"{titulo} | {estado}")
            overlay.label(16, 38, hud_mid)
            overlay.label(
                16,
                height - 30,
                "WASD MOVER  ESPACIO SALTAR  R REINICIAR  P PAUSA  B LENTO  C/Z MARCA  ESC SALIR",
            )

        engine.run(fixed_dt=DT, update=update)
    finally:
        engine.close()
    return escena


def main():
    parser = argparse.ArgumentParser(description="Corredor jugable para escenas de arco-editor")
    parser.add_argument("--archivo", dest="path", type=Path, required=True)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--pasos", type=int, default=180)
    parser.add_argument("--resolucion", dest="size", type=parse_resolution, default=(1280, 720))
    args = parser.parse_args()

    doc = SceneDocument.load(args.path)
    escena = EscenaActiva(doc)
    if args.headless:
        ejecutar_headless(escena, args.pasos)
    else:
        titulo = f"Arco - {args.path.stem}"
        ejecutar_ventana(escena, titulo, size=args.size)
    print(
        f"Escena {args.path.name}: pasos={escena.pasos} vida={escena.vida} "
        f"monedas={len(escena.collected_coins)}/{len(escena.coins)} "
        f"victoria={escena.victoria} perdido={escena.perdido} "
        f"pos=({escena.pos[0]:.2f}, {escena.pos[1]:.2f}, {escena.pos[2]:.2f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
