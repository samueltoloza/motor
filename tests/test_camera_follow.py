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
import pytest

from collision_meshes import closed_box
from engine.camera.follow import (
    CLOSE_FRACTION,
    CONTACT_SKIN,
    MIN_DISTANCE,
    FollowCamera,
)
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh
from engine.collision.resolve import DT

SIZE = 20.0
FRAMES = 600


def _nivel() -> TriangleGrid:
    return TriangleGrid(CollisionMesh(*closed_box(SIZE)), cell_size=2.0)


def _nivel_del_slice() -> TriangleGrid:
    """El nivel del producto, y **no es un extra**: es donde el defecto existe.

    La caja cerrada tiene todas sus caras orientadas hacia dentro, así que un
    `raycast` con descarte de caras traseras da **exactamente los mismos
    impactos**: medido, 2.161 contra 2.161 sobre 4.000 rayos, cero diferencias.
    Ese mutante —el que el docstring de `raycast` dice que dejaría «a la cámara
    atravesándola sin enterarse»— era **semánticamente equivalente** ahí, y por
    eso sobrevivía a todo lo que se le echara.

    Sobre el nivel del slice, con sus paredes y su voladizo de una sola cara, el
    mismo mutante cambia **652 de 4.000** rayos (2.023 impactos → 1.477). El
    diagnóstico no era «el banco tiene poco margen»: era que el banco medía
    sobre la única geometría del repositorio donde el defecto no se manifiesta.
    """
    from games.plataformas.nivel import build_level

    return TriangleGrid(CollisionMesh(*build_level()), cell_size=1.5)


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
    """¿El segmento ojo-objetivo corta algún triángulo? **Juez independiente.**

    Möller–Trumbore en float64 contra **todos** los triángulos de la malla,
    escrito aquí y no importado.

    La primera versión llamaba a `raycast` —el mismo que usa la cámara, con el
    mismo origen, la misma dirección y una distancia menor—, así que todo
    triángulo que la cámara perdía, el juez lo perdía también: el brazo era
    **estructuralmente infalsable**. La revisión lo demostró sembrando dos
    mutantes en `raycast` —recortar el test baricéntrico a 0,80 y añadir descarte
    de caras traseras— y viéndolos pasar en verde, con la cámara cayendo de 391 a
    174 frames acortados. El segundo es exactamente lo que el docstring de
    `raycast` dice que dejaría «a la cámara atravesándola sin enterarse».
    """
    mesh = grid.mesh
    origen = camara.target.astype(np.float64)
    delta = camara.eye.astype(np.float64) - origen
    largo = float(np.linalg.norm(delta))
    if largo <= 1e-6:
        return False
    d = delta / largo

    a = mesh.v0.astype(np.float64)
    e1 = mesh.v1.astype(np.float64) - a
    e2 = mesh.v2.astype(np.float64) - a
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    vivo = np.abs(det) > 1e-12
    inv = np.where(vivo, 1.0 / np.where(vivo, det, 1.0), 0.0)
    tv = origen - a
    u = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    v = (qv @ d) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    corta = vivo & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t > 1e-3) & (t < largo - 1e-3)
    return bool(np.any(corta))


def _primer_impacto_bruto(grid: TriangleGrid, origen, direccion, max_d: float) -> float:
    """Primer impacto por fuerza bruta, float64, contra todos los triángulos.

    Es el oráculo del **acortado**, no solo del segmento. Comparar la longitud
    efectiva del brazo contra este número caza cualquier `raycast` que pierda
    impactos, sin depender de que la geometría del banco tenga caras que el
    defecto concreto descarte — que es lo que dejaba pasar el mutante del
    descarte de caras traseras aunque el juez ya fuera independiente.
    """
    mesh = grid.mesh
    a = mesh.v0.astype(np.float64)
    e1 = mesh.v1.astype(np.float64) - a
    e2 = mesh.v2.astype(np.float64) - a
    o = np.asarray(origen, dtype=np.float64)
    d = np.asarray(direccion, dtype=np.float64)
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    vivo = np.abs(det) > 1e-12
    inv = np.where(vivo, 1.0 / np.where(vivo, det, 1.0), 0.0)
    tv = o - a
    u = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    v = (qv @ d) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    ok = vivo & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t >= 0.0) & (t <= max_d)
    return float(np.min(np.where(ok, t, np.inf)))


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

    @pytest.mark.parametrize("cual", ["caja", "slice"])
    def test_el_brazo_acortado_coincide_con_su_oraculo(self, cual) -> None:
        """El acortado, contra fuerza bruta en float64. **Frame a frame.**

        El brazo del segmento no bastaba. Aunque el juez dejó de compartir
        `raycast` con la cámara, seguía sin cazar un `raycast` que pierde
        impactos: la revisión sembró el descarte de caras traseras —el defecto
        que el propio docstring de `raycast` dice que dejaría «a la cámara
        atravesándola sin enterarse»— y los números no se movieron, porque en
        esta geometría el rayo golpea todas las caras por el lado que el mutante
        conserva. El margen estructural medido era ×5,07.

        Comparar la **longitud efectiva del brazo** contra el primer impacto
        calculado aparte no depende de eso: si el `raycast` pierde un impacto, la
        cámara no acorta y el número diverge del oráculo.
        """
        grid = _nivel() if cual == "caja" else _nivel_del_slice()
        camara = FollowCamera()
        objetivo, yaw, pitch = _recorrido(0)
        camara.reset(objetivo)

        peor = 0.0
        acortados = 0
        for frame in range(1, FRAMES + 1):
            objetivo, yaw, pitch = _recorrido(frame)
            camara.update(objetivo, yaw, pitch, dt=DT, grid=grid)

            direccion = camara.eye - camara.target
            largo = float(np.linalg.norm(direccion))
            if largo <= 1e-9:
                continue
            t = _primer_impacto_bruto(
                grid, camara.target, direccion / largo, camara.nominal_distance
            )
            esperado = (
                camara.nominal_distance
                if not np.isfinite(t)
                else max(MIN_DISTANCE, t - CONTACT_SKIN)
            )
            if esperado < camara.nominal_distance - 1e-6:
                acortados += 1
            peor = max(peor, abs(camara.distance - esperado))

        print(
            f"S8 acortado contra su oráculo [{cual}]: peor desviación {peor:.3e} m "
            f"en {FRAMES} frames, {acortados} acortados"
        )
        assert acortados > 0, "el oráculo no vio ni un frame que hubiera que acortar"
        assert peor < 1e-3, (
            f"la longitud del brazo se separó {peor:.3e} m de la que da la fuerza "
            "bruta: el raycast de la cámara está perdiendo impactos"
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
            a.update(lejos, 0.0, 0.0, dt=1.0 / 60.0, grid=None)

        b = FollowCamera()
        b.reset(objetivo)
        for _ in range(30):
            b.update(lejos, 0.0, 0.0, dt=1.0 / 30.0, grid=None)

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
        camara.update(np.array([1.0, 0.0, 1.0], dtype=np.float32), 0.0, 0.0, dt=DT, grid=None)
        cerca = camara.target.copy()

        camara.reset(np.array([50.0, 0.0, 50.0], dtype=np.float32))
        camara.update(np.array([50.0, 0.0, 50.0], dtype=np.float32), 0.0, 0.0, dt=DT, grid=None)
        assert np.linalg.norm(camara.target - cerca) > 60.0, (
            "el reset amortiguó en vez de colocar: la cámara viajaría por el nivel"
        )

    def test_el_sabotaje_no_puede_colarse_por_omision(self) -> None:
        """`grid` no tiene valor por defecto, y esa es la mitad del criterio.

        Lo tuvo: `grid=None` desactiva el acortado y era lo que salía por
        omisión, así que quien olvidara pasar la rejilla obtenía **la cámara
        saboteada en silencio**. Desactivarlo tiene que ser un acto deliberado
        que se vea en el diff.
        """
        import pytest

        camara = FollowCamera()
        camara.reset(np.zeros(3, dtype=np.float32))
        with pytest.raises(TypeError, match="grid"):
            camara.update(np.zeros(3, dtype=np.float32), 0.0, 0.0, dt=DT)

    def test_un_angulo_no_finito_lanza(self) -> None:
        """Un NaN en yaw hacía que la cámara mirase al +Z sin decir nada.

        La normalización caía al fallback `[0,0,1]` porque `norm > 0.0` es
        `False` con NaN. El módulo de audio valida NaN en la puerta desde la
        Fase 10; éste no lo hacía.
        """
        import pytest

        camara = FollowCamera()
        camara.reset(np.zeros(3, dtype=np.float32))
        with pytest.raises(ValueError, match="finito"):
            camara.update(np.zeros(3, dtype=np.float32), float("nan"), 0.0, dt=DT, grid=None)

    def test_una_configuracion_imposible_lanza(self) -> None:
        """El brazo tiene que poder acortarse y su cota ser positiva."""
        import pytest

        with pytest.raises(ValueError, match="min_distance"):
            FollowCamera(distance=1.0, min_distance=2.0)
