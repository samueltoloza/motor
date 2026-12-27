"""Fase 29. Coste de sincronizar, dibujar y ampliar la escena a ventana fija."""

import argparse
import cProfile
import pstats
import statistics
import time
from functools import partial
from types import SimpleNamespace

import numpy as np
from benchmarks.phase27_framing import PITCH, record_paths
from benchmarks.phase27_view import Projection
from benchmarks.phase29_pixels import errors, verify_capture
from games.plataformas import valle
from games.plataformas.jugar_valle import (
    DT,
    SesionValle,
    parse_render_scale,
    parse_resolution,
    pintor_valle,
)
from games.plataformas.valley_view import CloseView
from games.plataformas.viewport import LevelSurface, vertical_fov

from engine.render import fill_follow_view_proj_batch
from engine.rhi import BufferUsage, TextureFormat


class Reference:
    """Camino estable de la fase 28. No admite cambios en la pareja."""

    __slots__ = ("aspect", "fov_y", "size")

    def __init__(self, size):
        self.size = size
        self.aspect = size[0] / size[1]
        self.fov_y = vertical_fov(self.aspect)

    def sync(self, size):
        if size == self.size:
            return 0 not in size
        raise ValueError("cambió el tamaño durante el ensayo")


def cpu_pairs(paths, size, scale, index, sample):
    # Un dispositivo sin ventana basta para dejar la superficie en estado estable.
    device = SimpleNamespace(
        surface_size=size,
        surface_format=TextureFormat.BGRA8_UNORM_SRGB,
        create_texture=lambda **_: SimpleNamespace(destroy=lambda: None),
        create_bind_group=lambda *args, **kwargs: None,
        create_sampler=lambda desc: None,
        create_pipeline=lambda desc: None,
    )
    surfaces = Reference(size), LevelSurface(device, adaptive=True, render_scale=scale)
    surfaces[1].sync(size)
    projections = Projection(), Projection()
    view = CloseView(PITCH)
    times = np.empty((2, sum(map(len, paths))))
    floor = []
    pair = 0
    for path in paths:
        view.reset()
        for camera, origins in path:
            if pair % 64 == 0:
                floor.extend(sample(1))
            view.advance(camera, origins[1])
            pose = view.prepare(camera)
            for i in (0, 1) if (index + pair) % 2 else (1, 0):
                surface = surfaces[i]
                projection = projections[i]
                start = time.perf_counter_ns()
                surface.sync(size)
                fill_follow_view_proj_batch(
                    pose,
                    surface.aspect,
                    projection.base,
                    origins,
                    projection.moving,
                    fov_y=surface.fov_y,
                )
                times[i, pair] = (time.perf_counter_ns() - start) * 1e-6
            if not np.array_equal(projections[0].matrices, projections[1].matrices):
                raise RuntimeError(f"la escala alteró la proyección en la pareja {pair}")
            pair += 1
    surfaces[1].close()
    return times, floor


def summary(times):
    if not np.isfinite(times).all() or np.any(times <= 0):
        raise ValueError("los tiempos deben ser positivos y finitos")
    a, b = times
    p50, p99 = np.percentile(times, (50, 99), axis=1)
    return (
        f"{len(a)} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
        f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
        f"mediana B-A {np.median(b - a):.5f} ms"
    )


def headless_check(level, args):
    from tests.suelo_fijo import dispersion as spread
    from tests.suelo_fijo import muestrear as sample

    paths = record_paths(level)
    run = partial(cpu_pairs, paths, args.size, args.scale)
    print("CPU sin ventana · A estable fase 28, B fase 29 con tamaño estable")
    run(0, sample)
    for index in range(1, args.rounds + 1):
        times, floor = run(index, sample)
        print(
            f"Ronda {index} · suelo {statistics.median(floor):.4f} ms, p90/p10 {spread(floor):.3f}"
        )
        print("CPU ·", summary(times))
    if args.profile:
        with cProfile.Profile() as profile:
            run(0, lambda _: [])
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats("sync|fill_follow")


def collect_samples(gfx, frames, samples):
    for timing in gfx.drain_gpu_timings():
        key = timing.frame_index
        if key in frames:
            value = timing.ms.get("valley-upscale")
            if key in samples or value is None or not np.isfinite(value) or value < 0:
                raise RuntimeError(f"marca de ampliación inválida o duplicada en {key}")
            samples[key] = value


def window_check(level, args):
    session = SesionValle(level, manual=True, interpolate=True)
    # La balsa y el personaje están en movimiento, la postura es la misma
    # durante todas las parejas. No avanzar el reloj al repetir el dibujo.
    for _ in range(55):
        session.avanzar(8 * DT)
    session.avanzar(4.5 * DT)
    renderer = pintor_valle(level, size=args.size, vsync=False)
    gfx = renderer.gfx
    scaled = LevelSurface(gfx, adaptive=True, render_scale=args.scale)
    surfaces = renderer.surface, scaled
    try:
        size = renderer.ventana.framebuffer_size
        print(gfx.adapter.name, gfx.adapter.adapter_type, gfx.adapter.backend, gfx.surface_format)
        if not scaled.sync(size):
            raise RuntimeError("la ventana no tiene área visible")
        print("A directa", size, "B escena", scaled.render_size, "salida", size)
        probe = gfx.create_buffer(data=b"done", usage=BufferUsage.COPY_SRC)
        draw = renderer.frame
        capture = partial(draw, capturar=True)
        images = []
        for surface in surfaces:
            renderer.surface = surface
            if not session.render(capture) or renderer.captura is None:
                raise RuntimeError("no se pudo capturar la referencia")
            if surface.size != size or surface.render_scale != (
                100 if surface is surfaces[0] else args.scale
            ):
                raise RuntimeError("cambió la ventana o la escala durante la captura")
            images.append(renderer.captura)
        print(
            "Ampliación frente a referencia lineal · RMSE, p99 y máximo", verify_capture(renderer)
        )
        print("Imagen B frente a A · RMSE, p99 y máximo", errors(images[1], images[0]))
        before = gfx.readback_bytes
        durations = np.empty((2, args.pairs))
        scaled_frames = set()
        samples = {}
        previous = renderer.ultimo_frame.frame_index
        for index in range(args.rounds + 1):
            count = args.pairs if index else 2
            for pair in range(count):
                for i in (0, 1) if (pair + index) % 2 else (1, 0):
                    renderer.surface = surfaces[i]
                    start = time.perf_counter_ns()
                    opened = session.render(draw)
                    # Esperar la cola con la misma lectura mínima tras cada variante.
                    marker = gfx.read_buffer(probe)
                    elapsed = (time.perf_counter_ns() - start) * 1e-6
                    stats = renderer.ultimo_frame
                    if not opened or stats is None or bytes(marker) != b"done":
                        raise RuntimeError("dibujo o lectura de control incompletos")
                    if (
                        renderer.surface.size != size
                        or stats.draws != 16 + i
                        or stats.passes != 1 + i
                    ):
                        raise RuntimeError("cambió la escena durante el ensayo")
                    if stats.creations_in_frame:
                        raise RuntimeError("se crearon recursos durante el dibujo")
                    if stats.frame_index != previous + 1:
                        raise RuntimeError("índice de dibujo duplicado o discontinuo")
                    previous = stats.frame_index
                    if index:
                        durations[i, pair] = elapsed
                        if i:
                            scaled_frames.add(stats.frame_index)
                    collect_samples(gfx, scaled_frames, samples)
            if index:
                print(f"Ronda {index} · ventana ·", summary(durations))
        if gfx.readback_bytes - before != 8 * (args.rounds * args.pairs + 2):
            raise RuntimeError("se produjo una lectura adicional durante el dibujo")
        # Vaciar las mediciones pendientes con dibujos que no forman parte de las parejas.
        renderer.surface = surfaces[0]
        for _ in range(4):
            if len(samples) == len(scaled_frames):
                break
            session.render(draw)
            collect_samples(gfx, scaled_frames, samples)
        if len(scaled_frames) != args.rounds * args.pairs:
            raise RuntimeError("faltan dibujos a escala")
        print(
            f"Pase de ampliación · {len(samples)}/{len(scaled_frames)} marcas, "
            f"perdidas {gfx.gpu_timings_dropped}, desbordadas {gfx.gpu_timestamp_overflow}"
        )
        if samples:
            print("Ampliación p50 y p99 en ms", np.percentile(list(samples.values()), (50, 99)))
    finally:
        renderer.surface = surfaces[0]
        try:
            scaled.close()
        finally:
            renderer.cerrar()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--headless", action="store_true")
    mode.add_argument("--ventana", dest="window", action="store_true")
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    parser.add_argument(
        "--pares", dest="pairs", type=int, default=10, help="parejas por ronda en ventana"
    )
    parser.add_argument("--perfil", dest="profile", action="store_true")
    parser.add_argument("--resolucion", dest="size", type=parse_resolution, default=(801, 603))
    parser.add_argument("--escala-render", dest="scale", type=parse_render_scale, default=50)
    args = parser.parse_args()
    if args.rounds < 1 or args.pairs < 1:
        parser.error("se requiere al menos una ronda y una pareja")
    if args.window and (args.profile or args.scale == 100):
        parser.error("en ventana se necesita una escala menor que 100 y se mide sin perfilador")
    print("Temperatura sin controlar · AB/BA", args.size, f"{args.scale}%")
    level = valle.cargar()
    if args.window:
        window_check(level, args)
    else:
        headless_check(level, args)


if __name__ == "__main__":
    main()
