"""Criterio `S8` de la Fase 20: la cámara no cruza geometría, ni vive en la nuca.

El `S8` del diseño v1 pedía «ningún frame con el punto de vista dentro de un
sólido», y el panel demostró que **no podía fallar**: una cámara que acorta el
brazo hasta el punto de impacto no puede estar dentro de un sólido por
construcción. Además exigía un test de interioridad —paridad de cruces— que solo
es válido sobre malla estanca, y un nivel con rampas y voladizos no lo es.

Se sustituye por dos brazos comprobables:

- **Brazo 1**: el *segmento* entre el ojo y el objetivo no corta ningún
  triángulo. Bien definido sin estanqueidad, y falla de verdad si el acortado se
  desactiva.
- **Brazo 2, con puerta**: la fracción de frames con el brazo por debajo de la
  mitad de su longitud nominal no pasa del 30 %. Sin él, el criterio no
  distingue una cámara buena de una pegada a la nuca — la lección del *foot
  locking*, que pasaba con 2,068 % de deslizamiento mientras tapaba un 33,178 %.
"""

import math

import numpy as np

from collision_meshes import closed_box
from engine.camera.follow import CLOSE_FRACTION, FollowCamera
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh
from engine.collision.queries import raycast
from engine.collision.resolve import DT

SIZE = 20.0
FRAMES = 600


def _nivel() -> TriangleGrid:
    return TriangleGrid(CollisionMesh(*closed_box(SIZE)), cell_size=2.0)


def _recorrido(frame: int):
    """Guion: el cuerpo bordea las paredes mientras la cámara orbita.

    Bordear es lo que ejerce el criterio. Un cuerpo en el centro de una sala de
    20 m con un brazo de 6 nunca hace que la cámara toque nada, y `S8` pasaría en
    verde sin haber acortado un solo frame.
    """
    t = frame * DT
    radio = 8.6  # a 1,4 m de la pared: el brazo de 6 m la alcanza de sobra
    ang = t * 0.8
    objetivo = np.array(
        [SIZE / 2 + radio * math.cos(ang), 1.0, SIZE / 2 + radio * math.sin(ang)],
        dtype=np.float32,
    )
    # La cámara mira desde fuera del círculo: el brazo apunta a la pared.
    yaw = ang
    pitch = 0.25 + 0.15 * math.sin(t * 1.7)
    return objetivo, yaw, pitch


def _segmento_bloqueado(grid: TriangleGrid, camara: FollowCamera) -> bool:
    """¿El segmento ojo-objetivo corta algún triángulo?

    Se lanza desde el objetivo hacia el ojo, y se admite impacto **más allá** del
    ojo: eso es geometría detrás de la cámara, que no bloquea nada.
    """
    delta = camara.eye - camara.target
    largo = float(np.linalg.norm(delta))
    if largo <= 1e-6:
        return False
    direccion = (delta / largo)[None, :].astype(np.float32)
    t, _ = raycast(grid, camara.target[None, :], direccion, largo)
    return bool(np.isfinite(t[0]) and t[0] < largo - 1e-3)


def _correr(*, con_colision: bool):
    grid = _nivel()
    camara = FollowCamera()
    objetivo, yaw, pitch = _recorrido(0)
    camara.reset(objetivo)

    bloqueados = 0
    for frame in range(1, FRAMES + 1):
        objetivo, yaw, pitch = _recorrido(frame)
        camara.update(objetivo, yaw, pitch, dt=DT, grid=grid if con_colision else None)
        if _segmento_bloqueado(grid, camara):
            bloqueados += 1
    return camara, bloqueados, grid


class TestS8Camara:
    def test_brazo1_el_segmento_no_corta_geometria(self) -> None:
        camara, bloqueados, _ = _correr(con_colision=True)
        print(
            f"\nS8 brazo 1: {bloqueados} frames bloqueados de {camara.frames} · "
            f"acortados {camara.shortened_frames}"
        )
        assert bloqueados == 0, f"{bloqueados} frames con el segmento cortando geometría"
        # Rango dinámico: si el brazo no se acortó nunca, el criterio no ejerció
        # nada y un cero se lee como éxito cuando es ausencia de prueba.
        assert camara.shortened_frames > 0, (
            "la cámara no tuvo que acortar ni un frame: el recorrido no ejerce el criterio"
        )

    def test_el_sabotaje_de_desactivar_el_acortado_separa(self) -> None:
        """Sin acortar, el segmento tiene que quedar bloqueado, y se publica cuánto."""
        _, con, _ = _correr(con_colision=True)
        camara_sin, sin, _ = _correr(con_colision=False)
        print(f"S8 sabotaje: {sin} frames bloqueados de {camara_sin.frames} (con acortado: {con})")
        assert sin > camara_sin.frames // 20, (
            f"desactivar el acortado solo bloqueó {sin} frames de {camara_sin.frames}: "
            "el sabotaje no separa y el brazo 1 no mide lo que dice"
        )

    def test_brazo2_la_camara_no_vive_pegada_a_la_nuca(self) -> None:
        """La puerta del número que el primer brazo tapa."""
        camara, _, _ = _correr(con_colision=True)
        fraccion = camara.close_frames / camara.frames
        print(
            f"S8 brazo 2: brazo por debajo del {CLOSE_FRACTION:.0%} del nominal en "
            f"{fraccion:.1%} de los frames"
        )
        assert fraccion <= 0.30, (
            f"la cámara pasó el {fraccion:.1%} de los frames pegada al objetivo: "
            "cumple «no atraviesa» y es mala"
        )

    def test_la_amortiguacion_no_depende_de_la_tasa_de_refresco(self) -> None:
        """El mismo segundo simulado deja el foco en el mismo sitio a 30 y a 60 Hz.

        Con un factor de suavizado fijo por frame —el error habitual— el tacto de
        la cámara cambiaría con la tasa de refresco y el mismo juego se sentiría
        distinto en dos máquinas. La amortiguación exponencial lo evita, y esto
        lo ata.
        """
        objetivo = np.array([10.0, 0.0, 10.0], dtype=np.float32)
        lejos = np.array([14.0, 0.0, 10.0], dtype=np.float32)

        a = FollowCamera()
        a.reset(objetivo)
        for _ in range(60):
            a.update(lejos, 0.0, 0.0, dt=1.0 / 60.0)

        b = FollowCamera()
        b.reset(objetivo)
        for _ in range(30):
            b.update(lejos, 0.0, 0.0, dt=1.0 / 30.0)

        assert np.allclose(a.target, b.target, atol=2e-3), (
            f"a 60 Hz el foco quedó en {a.target} y a 30 Hz en {b.target}"
        )

    def test_reset_no_arrastra_la_camara_por_el_nivel(self) -> None:
        """Un teletransporte coloca el foco, no lo persigue.

        Sin `reset`, entrar en una sala nueva hace que la cámara recorra el nivel
        entero desde donde estaba, atravesando todo lo que haya en medio — y el
        brazo 1 no lo vería, porque el segmento ojo-objetivo sí sería corto.
        """
        camara = FollowCamera()
        camara.reset(np.array([1.0, 0.0, 1.0], dtype=np.float32))
        camara.update(np.array([1.0, 0.0, 1.0], dtype=np.float32), 0.0, 0.0, dt=DT)
        cerca = camara.target.copy()

        camara.reset(np.array([50.0, 0.0, 50.0], dtype=np.float32))
        camara.update(np.array([50.0, 0.0, 50.0], dtype=np.float32), 0.0, 0.0, dt=DT)
        assert np.linalg.norm(camara.target - cerca) > 60.0, (
            "el reset amortiguó en vez de colocar: la cámara viajaría por el nivel"
        )

    def test_una_configuracion_imposible_lanza(self) -> None:
        """El brazo tiene que poder acortarse y su cota ser positiva."""
        import pytest

        with pytest.raises(ValueError, match="min_distance"):
            FollowCamera(distance=1.0, min_distance=2.0)
