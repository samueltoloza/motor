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


# --- `R4` de la Fase 21: la cámara apunta a donde dice ----------------------

#: Resolución del encuadre del criterio. Los píxeles son la unidad honesta: una
#: desviación en NDC no dice nada a quien mira la pantalla, y el mismo error
#: angular se ve distinto según el campo de visión.
ANCHO_R4, ALTO_R4 = 1280, 720


def _proyectar(camara, punto) -> tuple[float, float] | None:
    """El punto en píxeles, o `None` si cae **detrás** de la cámara.

    Devolver `None` en vez de un número es la mitad del criterio. Con la vista
    invertida, `w` sale negativa y la división da coordenadas perfectamente
    finitas **al otro lado de la pantalla**; peor aún, si además saliera NaN, la
    comparación `NaN > umbral` es `False` y el sabotaje **pasaría en verde**. Así
    que el estado se distingue antes de comparar, no después.
    """
    from engine.render import follow_view_proj

    m = follow_view_proj(camara, ANCHO_R4 / ALTO_R4)
    p = np.array([*np.asarray(punto, dtype=np.float32), 1.0], dtype=np.float32) @ m
    if not np.all(np.isfinite(p)) or float(p[3]) <= 0.0:
        return None
    ndc = p[:3] / p[3]
    return (
        float((ndc[0] * 0.5 + 0.5) * ANCHO_R4),
        float((0.5 - ndc[1] * 0.5) * ALTO_R4),
    )


def _correr_r4(*, con_colision: bool = True, yaw_congelado: bool = False):
    """Un recorrido del slice, proyectando **el cuerpo** frame a frame.

    El cuerpo, y no `camara.target`: proyectar el objetivo de la cámara es una
    identidad —sale (0,0) exacto, comprobado— así que un criterio montado sobre
    él pasa con la cámara desconectada.
    """
    grid = _nivel_del_slice()
    camara = FollowCamera()
    objetivo, yaw, pitch = _recorrido(0)
    camara.reset(objetivo)

    desviaciones: list[float] = []
    fuera_de_pantalla = 0
    detras = 0
    bloqueados = 0
    for frame in range(1, FRAMES + 1):
        objetivo, yaw, pitch = _recorrido(frame)
        camara.update(
            objetivo,
            0.0 if yaw_congelado else yaw,
            pitch,
            dt=DT,
            grid=grid if con_colision else None,
        )
        px = _proyectar(camara, objetivo)
        if px is None:
            detras += 1
            continue
        d = math.hypot(px[0] - ANCHO_R4 / 2, px[1] - ALTO_R4 / 2)
        desviaciones.append(d)
        if not (0.0 <= px[0] <= ANCHO_R4 and 0.0 <= px[1] <= ALTO_R4):
            fuera_de_pantalla += 1
        if _segmento_bloqueado(grid, camara):
            bloqueados += 1
    return {
        "camara": camara,
        "desviaciones": desviaciones,
        "peor": max(desviaciones) if desviaciones else float("inf"),
        "mediana": float(np.median(desviaciones)) if desviaciones else float("inf"),
        "fuera_de_pantalla": fuera_de_pantalla,
        "detras": detras,
        "bloqueados": bloqueados,
    }


#: Radio admitido del cuerpo alrededor del centro del encuadre, en píxeles.
#:
#: Sano mide **224,39 px de peor caso** y 168,34 de mediana sobre 1280×720 — el
#: cuerpo NO está centrado, y no debe estarlo: la cámara amortigua el foco y
#: orbita con un `yaw` que no depende de por dónde va el cuerpo. 320 deja ×1,43
#: sobre el peor caso sano.
#:
#: **Este brazo no es el que arbitra, y conviene saberlo.** Medido: con
#: `grid=None` el peor caso *baja* a 190,79 px y con el `yaw` congelado a 191,16
#: — o sea que una caja alrededor del centro **no caza ninguno de los dos**. Lo
#: que sí caza es el frame que cae **detrás de la cámara**, que es lo que produce
#: la vista invertida: 600 de 600.
RADIO_R4_PX = 320.0

#: Error admitido entre el azimut del ojo alrededor del objetivo y el `yaw`
#: pedido. Sano mide **0,0000°**; con el `yaw` congelado, **179,71°**. Este brazo
#: existe porque sin él ese sabotaje no lo cazaba ninguno de los otros tres.
AZIMUT_R4_GRADOS = 1.0


def _azimut_maximo(*, yaw_congelado: bool) -> float:
    """Peor desfase entre el azimut del ojo y el `yaw` pedido, en grados.

    Se calcula desde `eye` y `target` —lo que la cámara **publica**— y no desde
    su estado interno: un juez que leyera el `yaw` que la cámara guardó mediría
    que la cámara recuerda lo que le dijeron, no que lo aplicó.
    """
    grid = _nivel_del_slice()
    camara = FollowCamera()
    objetivo, yaw, pitch = _recorrido(0)
    camara.reset(objetivo)
    peor = 0.0
    for frame in range(1, FRAMES + 1):
        objetivo, yaw, pitch = _recorrido(frame)
        camara.update(objetivo, 0.0 if yaw_congelado else yaw, pitch, dt=DT, grid=grid)
        d = camara.eye - camara.target
        medido = math.atan2(float(d[0]), float(d[2]))
        err = abs((medido - yaw + math.pi) % (2 * math.pi) - math.pi)
        peor = max(peor, err)
    return math.degrees(peor)


class TestR4Camara:
    """`R4` — la cámara apunta a donde dice.

    Cuatro brazos, y **cada sabotaje lo caza uno distinto**. Está medido cuál, y
    eso importa más que el veredicto: el brazo del encuadre —el que el diseño
    escribió primero— no caza dos de los cuatro, y sin haberlo medido el criterio
    habría pasado en verde con la cámara desconectada del `yaw`.
    """

    def test_el_cuerpo_se_ve_y_cae_dentro_del_encuadre(self) -> None:
        r = _correr_r4()
        print(
            f"{chr(10)}R4 (a) · cuerpo proyectado: peor {r['peor']:.2f} px "
            f"(puerta {RADIO_R4_PX:.0f}) · mediana {r['mediana']:.2f} · "
            f"fuera de pantalla {r['fuera_de_pantalla']} · detrás {r['detras']}"
        )
        assert r["detras"] == 0, f"{r['detras']} frames con el cuerpo detrás de la cámara"
        assert r["fuera_de_pantalla"] == 0
        assert r["peor"] <= RADIO_R4_PX, f"peor desviación {r['peor']:.2f} px"
        # Rango dinámico: si el cuerpo saliera clavado en el centro, este brazo
        # estaría midiendo una identidad — que es lo que pasa proyectando
        # `camara.target` en vez del cuerpo, y por eso no se proyecta el target.
        assert r["mediana"] > 10.0, "el cuerpo sale centrado: el brazo mide una identidad"

    def test_el_brazo_se_acorta_y_el_juez_independiente_no_encuentra_corte(self) -> None:
        r = _correr_r4()
        c = r["camara"]
        print(
            f"{chr(10)}R4 (b,c) · acortados {c.shortened_frames} de {c.frames} · "
            f"bloqueados según el juez independiente {r['bloqueados']}"
        )
        assert c.shortened_frames > 0, "el recorrido no acorta ni un frame: no ejerce nada"
        assert r["bloqueados"] == 0, f"{r['bloqueados']} frames con el segmento cortando"

    def test_el_yaw_pedido_llega_al_ojo(self) -> None:
        peor = _azimut_maximo(yaw_congelado=False)
        print(
            f"{chr(10)}R4 (d) · azimut del ojo vs yaw pedido: {peor:.4f}° "
            f"(puerta {AZIMUT_R4_GRADOS}°)"
        )
        assert peor <= AZIMUT_R4_GRADOS

    def test_sabotaje_sin_rejilla(self) -> None:
        """`grid=None`. Lo cazan (b) y (c); **el encuadre NO**."""
        sano = _correr_r4()
        roto = _correr_r4(con_colision=False)
        print(
            f"{chr(10)}R4 sabotaje «grid=None»: acortados "
            f"{sano['camara'].shortened_frames} -> {roto['camara'].shortened_frames} · "
            f"bloqueados {sano['bloqueados']} -> {roto['bloqueados']} · "
            f"peor px {sano['peor']:.2f} -> {roto['peor']:.2f} (el encuadre BAJA: no separa)"
        )
        assert roto["camara"].shortened_frames == 0
        assert roto["bloqueados"] > 0
        assert roto["peor"] <= RADIO_R4_PX, (
            "el encuadre empezó a cazar este sabotaje: el comentario de RADIO_R4_PX ya no vale"
        )

    def test_sabotaje_yaw_congelado(self) -> None:
        """Lo caza **solo** (d). Sin ese brazo, este sabotaje pasaba en verde."""
        sano = _azimut_maximo(yaw_congelado=False)
        roto = _azimut_maximo(yaw_congelado=True)
        encuadre = _correr_r4(yaw_congelado=True)
        print(
            f"{chr(10)}R4 sabotaje «yaw congelado»: azimut {sano:.4f}° -> {roto:.2f}° · "
            f"peor px {encuadre['peor']:.2f} (puerta {RADIO_R4_PX:.0f}: NO separa) · "
            f"acortados {encuadre['camara'].shortened_frames}"
        )
        assert roto > AZIMUT_R4_GRADOS
        assert encuadre["peor"] <= RADIO_R4_PX, "el encuadre lo caza ahora: revisa el comentario"

    def test_sabotaje_vista_invertida(self) -> None:
        """Lo caza (a), y **por `w <= 0`, no por NaN**.

        El diseño avisaba de comprobar el NaN antes de comparar, porque
        `NaN > umbral` es `False` y el sabotaje pasaría. Medido: aquí **no sale
        NaN ninguno** — sale `w` negativa, que da coordenadas finitas al otro
        lado de la pantalla. La guarda que arbitra es la de `w`, y las dos están.
        """
        grid = _nivel_del_slice()
        camara = FollowCamera()
        objetivo, yaw, pitch = _recorrido(0)
        camara.reset(objetivo)
        detras = proyectados = 0
        for frame in range(1, FRAMES + 1):
            objetivo, yaw, pitch = _recorrido(frame)
            camara.update(objetivo, yaw, pitch, dt=DT, grid=grid)
            camara.forward = -camara.forward
            px = _proyectar(camara, objetivo)
            camara.forward = -camara.forward
            if px is None:
                detras += 1
            else:
                proyectados += 1
        print(
            f"{chr(10)}R4 sabotaje «vista invertida»: detrás {detras} de {FRAMES} · "
            f"proyectables {proyectados}"
        )
        assert detras == FRAMES, f"solo {detras} frames detrás: el sabotaje no separa"


#: Desviación admitida entre `camara.forward` y la dirección que se deduce de
#: `eye` y `target`. **Este brazo faltaba, y su ausencia dejaba pasar 15°.**
#:
#: El subsistema 73 publica `forward` con este argumento escrito en el commit:
#: «dos formas de armar la misma matriz en el mismo módulo acaban divergiendo».
#: Y luego ningún brazo comprobaba que no divergieran. La revisión adversarial
#: giró `forward` 15° en el motor y `R4` salió **16 de 16 en verde**, incluidos
#: sus tres sabotajes: (d) calcula el azimut desde `eye − target` a propósito, así
#: que es estructuralmente ciego a un defecto en `forward`, y la caja de (a) son
#: 320 px sobre un sano de 224. El umbral real medido era ~17° de yaw y ~7° de
#: pitch.
#:
#: 1e-3 rad son 0,057°: por encima del ruido de float32 —la reconstrucción cuesta
#: 0,02° a escala de nivel— y **×260 por debajo** de los 15° que se colaban.
DESVIACION_FORWARD_RAD = 1e-3


def _desviacion_forward(*, girar_grados: float = 0.0) -> float:
    """Peor ángulo entre `forward` y `normalizar(target − eye)`, en radianes.

    `girar_grados` es el sabotaje: gira `forward` alrededor de Y después de cada
    `update`, que es lo que la revisión sembró en el motor. Aquí se hace desde
    fuera para que el banco pueda demostrar que separa sin tocar `src/`.
    """
    grid = _nivel_del_slice()
    camara = FollowCamera()
    objetivo, yaw, pitch = _recorrido(0)
    camara.reset(objetivo)
    giro = math.radians(girar_grados)
    peor = 0.0
    for frame in range(1, FRAMES + 1):
        objetivo, yaw, pitch = _recorrido(frame)
        camara.update(objetivo, yaw, pitch, dt=DT, grid=grid)
        f = camara.forward.astype(np.float64)
        if giro:
            c, s = math.cos(giro), math.sin(giro)
            f = np.array([c * f[0] + s * f[2], f[1], -s * f[0] + c * f[2]])
        # La dirección que se deduce de lo OTRO que la cámara publica.
        d = camara.target.astype(np.float64) - camara.eye.astype(np.float64)
        n = float(np.linalg.norm(d))
        if n == 0.0:
            return math.pi
        coseno = float(np.dot(f / np.linalg.norm(f), d / n))
        peor = max(peor, math.acos(max(-1.0, min(1.0, coseno))))
    return peor


class TestR4Forward:
    """`R4` (e): lo que la cámara publica por dos vías tiene que coincidir."""

    def test_forward_coincide_con_eye_y_target(self) -> None:
        peor = _desviacion_forward()
        print(
            f"{chr(10)}R4 (e) · desviación de `forward` contra `target − eye`: "
            f"{peor:.3e} rad ({math.degrees(peor):.5f}°), puerta "
            f"{DESVIACION_FORWARD_RAD:.0e}"
        )
        assert peor <= DESVIACION_FORWARD_RAD

    @pytest.mark.parametrize("grados", [1.0, 5.0, 15.0])
    def test_sabotaje_forward_girado(self, grados) -> None:
        """El sabotaje que ningún brazo cazaba, ejecutado a tres amplitudes.

        1° está muy por debajo de los 15° que la revisión midió como tolerados,
        y por debajo incluso de los ~7° de pitch: si el brazo solo cazara el
        caso grande seguiría siendo un colador.
        """
        peor = _desviacion_forward(girar_grados=grados)
        print(
            f"{chr(10)}R4 sabotaje «forward girado {grados:g}°»: "
            f"{math.degrees(peor):.4f}° contra una puerta de "
            f"{math.degrees(DESVIACION_FORWARD_RAD):.4f}°"
        )
        assert peor > DESVIACION_FORWARD_RAD, f"girar {grados}° no separó"
