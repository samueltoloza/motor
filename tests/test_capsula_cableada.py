"""Subsistema 84 de la Fase 23 — la cápsula está **cableada al producto**.

## Por qué existe este criterio

El subsistema 80 de la Fase 22 entregó `closest_contact_capsule`, con `U6` y `U7`
arbitrando sobre ella. El panel de la Fase 23 midió lo que ninguno de los dos
podía ver:

    closest_contact_capsule, llamantes:
      src/engine : resolve.py (su propio modulo)
      games      : NINGUNO
      tests      : test_capsula.py, test_capsula_coste.py, test_u2_sin_numpy.py

**El producto simulaba una esfera de 1,0 m de diámetro.** Es el patrón del
subsistema 48 —código con criterio y sin producto— cometido en una fase que
cerró señalando ese mismo patrón en `engine.anim`.

`U6` y `U7` no eran el problema: los dos arbitran y los dos miden lo que dicen.
Lo que faltaba era **un criterio sobre el llamante**, y eso no lo da ningún
criterio sobre la consulta.

## Lo que este criterio comprueba, y en qué orden

1. Que la cápsula **cambia la simulación** — si no, cablearla no arregla nada.
2. Que el **apoyo** sale del casquete inferior y no del centro. Sin eso el cuerpo
   flotaría 0,4 m.
3. Que **el producto la usa**, leyendo tokens de código y no texto.
4. Que una fuente que incline la Y **lanza**, porque la consulta supone el eje
   vertical y en local dejaría de serlo.
"""

import inspect
import io
import math
import tokenize

import numpy as np
import pytest

from engine.collision import (
    BODY_RADIUS,
    DT,
    CollisionMesh,
    ScalarDynamicWorld,
    TriangleGrid,
    rigid,
    rotation_y,
    suggest_cell_size,
)
from engine.collision.dynamic import NotRigid
from engine.collision.resolve import BODY_HEIGHT


def _suelo_con_voladizo(altura_libre: float) -> CollisionMesh:
    """Suelo llano y una losa a `altura_libre` sobre él.

    **El régimen que separa las dos formas.** Con hueco libre entre 1,0 y 1,8 m,
    una esfera de diámetro 1,0 pasa por debajo y una cápsula de 1,8 no cabe. Un
    hueco más alto no separa nada y uno más bajo bloquea a las dos.
    """
    v = [
        (-30.0, 0.0, -30.0),
        (30.0, 0.0, -30.0),
        (30.0, 0.0, 30.0),
        (-30.0, 0.0, 30.0),
        (-30.0, altura_libre, 2.0),
        (30.0, altura_libre, 2.0),
        (30.0, altura_libre, 30.0),
        (-30.0, altura_libre, 30.0),
    ]
    idx = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6)]
    return CollisionMesh(np.array(v, dtype=np.float32), np.array(idx, dtype=np.int32))


def _mundo(malla: CollisionMesh) -> ScalarDynamicWorld:
    return ScalarDynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))


def _caminar(mundo, *, height, frames=120, z0=-6.0):
    """Empuja el cuerpo en +Z hacia el voladizo y devuelve hasta dónde llegó."""
    y = (BODY_RADIUS if height is None else height * 0.5) + 0.05
    p, v = [(0.0, y, z0)], [(0.0, 0.0, 0.0)]
    for _ in range(frames):
        v = [(0.0, v[0][1], 5.0)]
        p, v = mundo.step(p, v, dt=DT, gravity=-18.0, height=height)
    return p[0]


class TestLaCapsulaCambiaLaSimulacion:
    """**Si no cambia nada, cablearla no arregla nada.**"""

    def test_el_voladizo_bajo_para_a_la_capsula_y_no_a_la_esfera(self, capsys) -> None:
        malla = _suelo_con_voladizo(1.3)
        esfera = _caminar(_mundo(malla), height=None)
        capsula = _caminar(_mundo(malla), height=BODY_HEIGHT)
        with capsys.disabled():
            print(
                f"\n84/voladizo - hueco libre 1,30 m (esfera 1,0 de diametro, capsula 1,8)\n"
                f"  esfera  llega a z={esfera[2]:7.3f}  (y={esfera[1]:.3f})\n"
                f"  capsula llega a z={capsula[2]:7.3f}  (y={capsula[1]:.3f})\n"
                f"  separan {esfera[2] - capsula[2]:.3f} m"
            )
        assert esfera[2] > 2.0, (
            f"la esfera se queda en z={esfera[2]:.3f} y no llega a pasar bajo el "
            f"voladizo (z=2,0): la escena no visita el régimen y el brazo no separa"
        )
        assert capsula[2] < 2.0, (
            f"la cápsula llega a z={capsula[2]:.3f} y el voladizo empieza en z=2,0 "
            f"con 1,30 m de hueco: está pasando por donde no cabe, así que la "
            f"resolución sigue tratándola como una esfera"
        )

    def test_el_hueco_alto_NO_separa(self, capsys) -> None:
        """**El control.** Sin él, «la cápsula no pasa nunca» pasaría el brazo
        de arriba y no sabríamos si es la forma o si está rota."""
        malla = _suelo_con_voladizo(2.6)
        esfera = _caminar(_mundo(malla), height=None)
        capsula = _caminar(_mundo(malla), height=BODY_HEIGHT)
        with capsys.disabled():
            print(
                f"84/control - hueco libre 2,60 m: esfera z={esfera[2]:.3f} · "
                f"capsula z={capsula[2]:.3f}"
            )
        assert capsula[2] > 2.0, (
            f"con 2,60 m de hueco la cápsula de 1,8 se queda en z={capsula[2]:.3f}: "
            f"no cabe donde sí cabe, así que la resolución la está inflando"
        )


class TestElApoyoSaleDelCasqueteInferior:
    """Sin esto el cuerpo **flota 0,4 m** sobre el suelo que dice pisar."""

    @pytest.mark.parametrize(
        ("nombre", "height", "medio"),
        [("esfera", None, BODY_RADIUS), ("capsula", BODY_HEIGHT, BODY_HEIGHT * 0.5)],
    )
    def test_el_fondo_del_cuerpo_toca_el_suelo(self, nombre, height, medio, capsys) -> None:
        malla = _suelo_con_voladizo(9.0)
        mundo = _mundo(malla)
        p, v = [(0.0, 4.0, -10.0)], [(0.0, 0.0, 0.0)]
        for _ in range(90):
            p, v = mundo.step(p, v, dt=DT, gravity=-18.0, height=height)
        fondo = p[0][1] - medio
        contacto = mundo.support_contacts[0]
        with capsys.disabled():
            print(
                f"84/apoyo [{nombre}] - centro y={p[0][1]:.4f} · fondo y={fondo:.4f} · "
                f"apoyo {'si' if contacto else 'NO'} a distancia "
                f"{contacto.distance if contacto else float('nan'):.4f}"
            )
        assert abs(fondo) < 1e-3, (
            f"el fondo del cuerpo queda en y={fondo:.4f} y el suelo está en 0: "
            f"el apoyo no sale del casquete inferior"
        )
        assert contacto is not None, "el cuerpo posado no publica contacto de apoyo"
        assert abs(contacto.distance - BODY_RADIUS) < 1e-3, (
            f"la distancia del apoyo es {contacto.distance:.4f} y tenía que ser el "
            f"radio ({BODY_RADIUS}): se está midiendo desde el punto equivocado"
        )


class TestElProductoLaUsa:
    """**El brazo que faltaba en la Fase 22**, y el que la habría salvado."""

    def test_el_slice_pasa_height_al_step(self) -> None:
        import games.plataformas.__main__ as slice_

        crudo = inspect.getsource(slice_.correr)
        # **Tokens de código, no texto.** Un comentario que cite `height=` haría
        # pasar el brazo sin que el producto llame a nada — el mismo error que
        # ya cometí en `U5` de la Fase 22 y que se cazó a sí mismo.
        fuente = " ".join(
            t.string
            for t in tokenize.generate_tokens(io.StringIO(crudo).readline)
            if t.type not in (tokenize.COMMENT, tokenize.STRING)
        )
        assert "height" in fuente, (
            "el slice ya no pasa `height` a `step`: el cuerpo del producto vuelve a "
            "ser una esfera y `closest_contact_capsule` se queda otra vez sin "
            "llamante, que es lo que el panel encontró"
        )

    def test_el_producto_publica_un_cuerpo_de_capsula(self) -> None:
        """El llamante existe **y produce**. Un `height` pasado a un `step` que lo
        ignorase pasaría el brazo de arriba."""
        import games.plataformas.__main__ as slice_

        obs = slice_.correr(300, verbose=False)
        y = obs["_posicion_final"][1]
        assert y > BODY_RADIUS + 1e-3, (
            f"el cuerpo acaba con el centro a y={y:.4f}, compatible con una esfera "
            f"de radio {BODY_RADIUS}. Una cápsula de {BODY_HEIGHT} apoyada tiene el "
            f"centro al menos a {BODY_HEIGHT * 0.5}"
        )


class TestLaGuardaDelEjeVertical:
    """`closest_contact_capsule` supone el eje vertical. Una fuente que lo
    incline convertiría la cápsula en otra cosa **sin decir nada**."""

    @staticmethod
    def _con_plataforma(matriz):
        malla = _suelo_con_voladizo(9.0)
        mundo = _mundo(malla)
        plana = CollisionMesh(
            np.array(
                [(-2.0, 0.0, -2.0), (2.0, 0.0, -2.0), (2.0, 0.0, 2.0), (-2.0, 0.0, 2.0)],
                dtype=np.float32,
            ),
            np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32),
        )
        mundo.add(TriangleGrid(plana, cell_size=1.0), source_id=1, transform=matriz)
        return mundo

    def test_una_fuente_inclinada_LANZA_con_capsula(self) -> None:
        inclinada = rigid(None, (0.0, 3.0, 0.0))
        inclinada[:3, :3] = np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, math.cos(0.4), -math.sin(0.4)],
                [0.0, math.sin(0.4), math.cos(0.4)],
            ]
        )
        mundo = self._con_plataforma(inclinada)
        with pytest.raises(NotRigid, match="inclina el eje Y"):
            mundo.step([(0.0, 4.0, 0.0)], [(0.0, 0.0, 0.0)], dt=DT, height=BODY_HEIGHT)

    def test_la_misma_fuente_NO_lanza_con_esfera(self) -> None:
        """**El control, y es la mitad del criterio.** La guarda tiene que morder
        sólo donde el supuesto existe: una esfera es invariante a la rotación."""
        inclinada = rigid(None, (0.0, 3.0, 0.0))
        inclinada[:3, :3] = np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, math.cos(0.4), -math.sin(0.4)],
                [0.0, math.sin(0.4), math.cos(0.4)],
            ]
        )
        mundo = self._con_plataforma(inclinada)
        mundo.step([(0.0, 4.0, 0.0)], [(0.0, 0.0, 0.0)], dt=DT)

    def test_la_rotacion_en_Y_pasa(self) -> None:
        """Girar la plataforma sobre su propio eje no mueve un cuerpo de
        revolución, y prohibirlo sería una guarda que muerde al usuario honesto."""
        mundo = self._con_plataforma(rigid(rotation_y(0.7), (0.0, 3.0, 0.0)))
        mundo.step([(0.0, 4.0, 0.0)], [(0.0, 0.0, 0.0)], dt=DT, height=BODY_HEIGHT)
