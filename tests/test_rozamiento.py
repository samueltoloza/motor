"""`V8` de la Fase 23 — el cuerpo se para, y la pendiente empinada resbala.

## El defecto, medido por el panel

El motor no tenía **ni rozamiento ni umbral de pendiente andable**:

    deriva SIN entrada, 3 s:
      0,2 grados ->  0,282 m      2,0 grados ->  2,816 m     9,5 grados -> 13,142 m

`NORMAL_Y_FLOOR = 0.01` hace suelo a todo lo que no sea vertical, y `SUPPORT_NY`
decide si te sostiene a 60° — pero **no había ningún umbral que decidiera si te
deja quieto**. En la referencia, `mario_floor_is_steep` compara contra cos(30°) y
**267 de 462 suelos de la explanada del castillo (57,8 %) lo superan**.

Consecuencias sobre un nivel de 184 m, y son las que abren este subsistema:

- **La escalinata sería decorado**: se sube la colina por la ladera de 61,5° que
  tiene al lado.
- **No se podría estar quieto**: el césped real de la referencia tiene 0,2°.

## Lo que el motor NO puede hacer, y corrige mi propio diseño

El diseño v2 escribió como `V8`: «el cuerpo **no sube** andando una pendiente por
encima del umbral». **Medido, es imposible**, y da igual el rozamiento:

    empujando cuesta arriba a 6 m/s, 2 s
      pendiente   sin rozamiento    con mu=0,30
          31 grados     +7,003 m        +7,003 m
          80 grados    +33,126 m       +33,126 m

El llamante **escribe la velocidad** cada frame, así que ninguna física la
contradice. El motor no puede prohibirlo; puede **publicarlo**. Es exactamente lo
que hace la referencia: `mario_floor_is_steep` vive en el motor y las **acciones**
lo leen.

Así que el criterio cambia de forma: el motor publica `SupportContact.walkable` y
**el producto lo usa**. La misma estructura que `U5` de la Fase 22, y por la misma
razón — un umbral publicado y sin llamante es el subsistema 48 otra vez.

## Lo que este subsistema NO entrega todavía, dicho

El umbral y el coeficiente son **del mundo**, no del triángulo. La referencia los
saca del tipo de superficie —`VERY_SLIPPERY` a 10°, `NOT_SLIPPERY` sin umbral— y
eso llega con el subsistema 82, que necesita el canal por triángulo.

**Hasta entonces el motor tiene topografía y no tiene hielo**, y por eso el tercer
brazo que el diseño pedía —que dos tipos den umbrales distintos sobre la misma
geometría— no está escrito. Fingirlo con una constante sería un criterio que no
puede fallar.
"""

import math

import numpy as np
import pytest

from engine.collision import (
    DT,
    CollisionMesh,
    ScalarDynamicWorld,
    TriangleGrid,
    suggest_cell_size,
)
from engine.collision.dynamic import DEFAULT_FRICTION, WALKABLE_NY, SupportContact

#: La pendiente del césped de la explanada de la referencia, medida sobre su
#: geometría de colisión. Es el régimen donde «estar quieto» se decide.
CESPED_GRADOS = 0.2

#: Cuánto puede derivar el cuerpo en 3 s sobre el césped. **No es una tolerancia
#: elegida:** con rozamiento cero deriva 0,282 m, así que a 0,01 hay ×28 de
#: separación contra el motor de antes.
DERIVA_MAXIMA_M = 0.01


def _rampa(grados: float, lado: float = 60.0) -> CollisionMesh:
    subida = 2.0 * lado * math.tan(math.radians(grados))
    v = np.array(
        [(-lado, 0.0, -lado), (lado, subida, -lado), (lado, subida, lado), (-lado, 0.0, lado)],
        dtype=np.float32,
    )
    return CollisionMesh(v, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32))


def _deriva(grados: float, friction: float, segundos: float = 3.0) -> float:
    """Cuánto se mueve el cuerpo **sin ninguna entrada**."""
    malla = _rampa(grados)
    mundo = ScalarDynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))
    y0 = 60.0 * math.tan(math.radians(grados))
    p, v = [(0.0, y0 + 1.0, 0.0)], [(0.0, 0.0, 0.0)]
    x0 = p[0][0]
    for _ in range(int(segundos * 60)):
        p, v = mundo.step(p, v, dt=DT, gravity=-18.0, friction=friction)
    return abs(p[0][0] - x0)


class TestElCuerpoSePara:
    def test_sobre_el_cesped_de_la_referencia_no_se_mueve(self, capsys) -> None:
        con = _deriva(CESPED_GRADOS, DEFAULT_FRICTION)
        with capsys.disabled():
            print(
                f"\nV8/quieto - pendiente de {CESPED_GRADOS} grados (el cesped real), 3 s\n"
                f"  con rozamiento mu={DEFAULT_FRICTION}: {con:.4f} m (umbral {DERIVA_MAXIMA_M})"
            )
        assert con < DERIVA_MAXIMA_M, (
            f"el cuerpo deriva {con:.4f} m en 3 s sobre una pendiente de "
            f"{CESPED_GRADOS} grados: no se puede estar quieto en el nivel"
        )

    def test_el_sabotaje_es_el_motor_de_antes(self, capsys) -> None:
        """**Rozamiento cero, que es lo que había.** Si no separa, el brazo de
        arriba pasa por la razón equivocada."""
        sin = _deriva(CESPED_GRADOS, 0.0)
        con = _deriva(CESPED_GRADOS, DEFAULT_FRICTION)
        with capsys.disabled():
            print(
                f"V8/sabotaje - sin rozamiento: {sin:.4f} m contra {con:.4f} m "
                f"-> separa x{sin / max(con, 1e-9):.0f}"
            )
        assert sin > DERIVA_MAXIMA_M * 10, (
            f"sin rozamiento el cuerpo sólo deriva {sin:.4f} m: el brazo de arriba "
            f"no distingue un motor con rozamiento de uno sin él"
        )

    @pytest.mark.parametrize("grados", (0.2, 2.0, 9.5))
    def test_el_rozamiento_aguanta_hasta_su_angulo(self, grados, capsys) -> None:
        """Coulomb tiene un ángulo límite: `atan(mu)`. Por debajo agarra, por
        encima no, y eso es una propiedad del modelo que hay que fijar."""
        limite = math.degrees(math.atan(DEFAULT_FRICTION))
        con = _deriva(grados, DEFAULT_FRICTION)
        with capsys.disabled():
            print(
                f"V8/coulomb - {grados:4.1f} grados (limite atan(mu) = {limite:.1f}): "
                f"deriva {con:.4f} m"
            )
        assert con < 0.5, f"a {grados} grados, por debajo del límite, deriva {con:.4f} m"


class TestLaPendienteEmpinadaResbala:
    """El otro lado: si el rozamiento agarrara en todas partes, no habría ladera."""

    def test_por_encima_del_umbral_resbala_como_si_no_hubiera_rozamiento(self, capsys) -> None:
        grados = 35.0
        sin = _deriva(grados, 0.0)
        con = _deriva(grados, DEFAULT_FRICTION)
        umbral = math.degrees(math.acos(WALKABLE_NY))
        with capsys.disabled():
            print(
                f"\nV8/ladera - {grados} grados, por encima del umbral andable "
                f"({umbral:.1f}): sin rozamiento {sin:.3f} m · con rozamiento {con:.3f} m"
            )
        assert abs(sin - con) < 1e-6, (
            f"a {grados} grados —por encima del umbral andable— el rozamiento "
            f"todavía frena ({sin:.3f} contra {con:.3f}): la ladera no resbala y "
            f"el nivel no tiene topografía"
        )

    def test_los_dos_umbrales_son_DISTINTOS(self) -> None:
        """**`SUPPORT_NY` y `WALKABLE_NY` responden a preguntas distintas.**

        Uno decide si el suelo te sostiene (60°), el otro si te deja quieto (30°).
        Igualarlos es lo que dejaba al motor sin topografía, y este brazo existe
        para que nadie los unifique «por simplificar».
        """
        from engine.collision.dynamic import SUPPORT_NY

        assert WALKABLE_NY > SUPPORT_NY, (
            f"WALKABLE_NY ({WALKABLE_NY}) tiene que ser MAS restrictivo que "
            f"SUPPORT_NY ({SUPPORT_NY}): una pendiente que no sostiene tampoco "
            f"puede ser andable"
        )
        andable = math.degrees(math.acos(WALKABLE_NY))
        sostiene = math.degrees(math.acos(SUPPORT_NY))
        assert abs(andable - 30.0) < 0.1, (
            f"el umbral andable es {andable:.1f} grados y la referencia usa 30 "
            f"(`mario_floor_is_steep`, cos(30) = 0,8660254)"
        )
        assert abs(sostiene - 60.0) < 0.1


class TestElMotorLoPUBLICA:
    """El motor no puede impedir que subas: publica si la pendiente agarra."""

    @pytest.mark.parametrize(
        ("ny", "esperado"), ((1.0, True), (0.9, True), (0.86, False), (0.5, False))
    )
    def test_walkable_sale_del_umbral_del_motor(self, ny, esperado) -> None:
        c = SupportContact(source=-1, normal=(0.0, ny, 0.0), point=(0.0, 0.0, 0.0), distance=0.5)
        assert c.walkable is esperado, (
            f"una normal con ny={ny} ({c.slope_deg:.1f} grados) se publica como "
            f"walkable={c.walkable} y tenía que ser {esperado}"
        )

    def test_el_producto_lo_USA_para_decidir_el_salto(self) -> None:
        """**El brazo que convierte un umbral publicado en un umbral vivo.**

        Sin él, `walkable` sería exactamente el subsistema 48: un dato correcto
        que nadie lee. Tokens de código, no texto — un comentario que lo cite no
        cuenta.
        """
        import inspect
        import io
        import tokenize

        import games.plataformas.__main__ as slice_

        crudo = inspect.getsource(slice_.correr)
        fuente = " ".join(
            t.string
            for t in tokenize.generate_tokens(io.StringIO(crudo).readline)
            if t.type not in (tokenize.COMMENT, tokenize.STRING)
        )
        assert "walkable" in fuente, (
            "el slice no lee `walkable`: el umbral de pendiente del motor no tiene "
            "llamante y la ladera vuelve a ser tan andable como el suelo llano"
        )
        assert "friction" in fuente, (
            "el slice no pasa `friction` a `step`: el cuerpo del producto vuelve a "
            "derivar 0,282 m en 3 s sobre el césped"
        )

    def test_el_producto_sigue_produciendo(self) -> None:
        """Un `friction` tan alto que congele al cuerpo pasaría los brazos de
        arriba y rompería el juego. Aquí se comprueba que sigue andando."""
        import games.plataformas.__main__ as slice_

        obs = slice_.correr(600, verbose=False)
        assert obs["_metros_recorridos"] > 30.0, (
            f"el cuerpo recorre {obs['_metros_recorridos']:.1f} m en 600 frames: el "
            f"rozamiento lo está frenando hasta dejarlo inútil"
        )
        assert obs["63_64_frames_con_suelo"] > 400
