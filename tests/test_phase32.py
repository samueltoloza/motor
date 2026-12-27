"""Paridad de la sesión integrada y el conductor externo."""

from types import SimpleNamespace

import pytest
from games.plataformas.jugar_valle import DT, SesionValle, recorrido, valle

from engine.runtime import Engine


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def test_route(level):
    expected = recorrido(level)
    session = SesionValle(level, manual=False, driven=True, interpolate=True)
    runtime = Engine(headless=True, game_clock=session.reloj)
    runtime.run(frames=100, fixed_dt=8 * DT, update=session.update)
    assert session.reloj.wall_frame == 74
    assert session.reloj.dropped_steps == 0
    assert session.reloj.sim_frame == expected.pasos == 585
    assert session.partida.hitos == expected.hitos == 7
    assert session.partida.victoria and expected.victoria
    assert tuple(session.partida.pos) == tuple(expected.pos)


def test_manual(level):
    session = SesionValle(level, manual=True, driven=True, interpolate=True)
    external = SesionValle(level, manual=True, interpolate=True)
    runtime = Engine(headless=True, game_clock=session.reloj)
    runtime.start()

    def prepare(context, dt):
        session.avanzar(dt, **flags)

    try:
        for flags in (
            dict(cambiar_velocidad=True),
            {},
            dict(marcar=True),
            dict(paso_unico=True, salto=True),
            dict(volver=True),
            dict(pausa=True),
            {},
            dict(reinicio=True),
        ):
            steps = external.avanzar(4 * DT, **flags)
            stats = runtime.step(4 * DT, before_frame=prepare, update=session.update)
            session.finish_interval()
            assert stats.simulation_steps == steps
            assert session.reloj.sim_frame == external.reloj.sim_frame
            assert session.reloj.scale == external.reloj.scale
            assert tuple(session.partida.pos) == tuple(external.partida.pos)
            assert session.view.ready == external.view.ready
    finally:
        runtime.close()


def test_host_owns_resources():
    calls = []
    window = SimpleNamespace(
        poll_events=lambda: calls.append(1), should_close=False, destroy=lambda: calls.append(3)
    )
    device = SimpleNamespace(update=lambda: calls.append(2), close=lambda: calls.append(4))
    runtime = Engine(borrowed_display=(window, device, None, None))

    def cancel(context, dt):
        context.cancel_frame = True

    runtime.run(frames=3, before_frame=cancel)
    assert calls == [1, 2]
    assert runtime.last_frame.status == "closed"


def test_borrowed_hdr_requires_post():
    from unittest.mock import MagicMock

    from engine.render import RenderSurface
    from engine.rhi import TextureFormat

    graphics = MagicMock(surface_format=TextureFormat.RGBA8_UNORM)
    surface = RenderSurface(graphics, scene_hdr=True)
    window = SimpleNamespace(framebuffer_size=(16, 16), should_close=False)
    runtime = Engine(borrowed_display=(window, MagicMock(), graphics, surface))
    try:
        with pytest.raises(RuntimeError, match="POST"):
            runtime.start()
    finally:
        runtime.close()
        surface.close()


def test_pc_report():
    from scripts.verificar_fase32 import validate_route

    data = dict(
        adaptador="GPU",
        tipo="DiscreteGPU",
        resultado="medido",
        salida="victoria",
        paso_final=585,
        pasos_totales=585,
        interpolado=True,
        escala_render_pct=50,
        costes={"muestras": 500},
        dibujos=500,
    )
    validate_route(data, 50)
    with pytest.raises(ValueError):
        validate_route(data, 75)
    with pytest.raises(ValueError):
        validate_route(dict(data, tipo="CPU"), 50)
