"""`U2` de la Fase 22 — el camino escalar no toca numpy. **Y no lo dice el reloj.**

## Por qué este criterio es de mecanismo y no de tiempo

El panel lo midió: la fuga de numpy **más barata** que se puede escribir en el
camino escalar —una matriz y seis transformadas por frame— da un cociente
fuga/sano de **[0,890 · 2,011]**. La banda **cruza 1,0**. A M=1 un cronómetro no
distingue una fuga real del ruido de la máquina, así que un criterio de tiempo
aquí no arbitra por mucho que se le añadan rondas.

Lo que sí arbitra es sustituir `numpy` en los globales del módulo por una trampa
que **lanza en cualquier acceso a atributo**. Discriminación binaria, cero
dependencia del reloj y cero dependencia del estado térmico — que en esta
máquina llegó a 2,045 de dispersión durante esta misma fase.

## Por qué cubre TODA la superficie y no solo `step`

Porque `U1` mide el frame entero: `step` más las tres consultas. Si una sola de
ellas se colara a numpy, el 16,1 % del presupuesto que `U1` publica sería una
casualidad del régimen y no una propiedad del camino. El coste de este criterio
es un `for` sobre cinco entradas.

## Lo que NO cubre, y medido en vez de supuesto

La primera versión de este encabezado decía que «la construcción usa numpy».
**Es falso**, y lo dijo la trampa: `ScalarCollider.__init__` y
`ScalarDynamicWorld.add` **pasan** por ella. Copian la malla con `.tolist()`
sobre arrays que ya existen, y eso no toca el módulo `np` en ningún momento.

Lo único de toda la superficie escalar que sí lo toca es
**`ScalarDynamicWorld.set_transform`**, que convierte una 4×4 de numpy a doce
floats y pasa por `np.eye`. Está fuera del camino caliente por diseño —corre
cuando la plataforma se mueve, no por cuerpo y frame— y el criterio lo ata abajo
en vez de dejarlo dicho de palabra.
"""

import re

import pytest
from games.plataformas.nivel import PLATAFORMA_CENTRO, build_level, build_platform

import engine.collision.dynamic as dinamico
import engine.collision.resolve as resolucion
from engine.collision import (
    BODY_RADIUS,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    rigid,
    suggest_cell_size,
)
from engine.collision.dynamic import ScalarDynamicWorld
from engine.collision.resolve import BODY_HEIGHT

POSICION = (6.0, 1.0, 10.0)


class _Trampa:
    """Lanza en cualquier acceso. Es el mecanismo entero del criterio."""

    def __init__(self, nombre: str) -> None:
        self._nombre = nombre

    def __getattr__(self, atributo):
        raise AssertionError(
            f"el camino escalar tocó `np.{atributo}` en {self._nombre}: si numpy "
            f"entra aquí, este camino pierde su única razón de existir"
        )


@pytest.fixture(scope="module")
def piezas():
    malla = CollisionMesh(*build_level())
    rejilla = TriangleGrid(malla, cell_size=suggest_cell_size(malla))
    movil = TriangleGrid(CollisionMesh(*build_platform()), cell_size=1.25)
    consultas = ScalarCollider(rejilla)
    mundo = ScalarDynamicWorld(rejilla)
    mundo.add(movil, source_id=1, transform=rigid(None, PLATAFORMA_CENTRO))
    # La transformada se fija **antes** de la trampa: `set_transform` convierte
    # desde numpy a propósito y está declarada fuera del camino caliente.
    mundo.set_transform(1, rigid(None, PLATAFORMA_CENTRO))
    return consultas, mundo


def _entradas(consultas, mundo):
    """Las cinco entradas del camino escalar que `U1` cronometra."""
    x, y, z = POSICION
    return {
        "ScalarDynamicWorld.step": lambda: mundo.step(
            [POSICION], [(0.0, 0.0, 0.0)], dt=1 / 60.0, gravity=-18.0
        ),
        "ScalarCollider.move_and_slide": lambda: consultas.move_and_slide(
            [POSICION], [(0.0, 0.0, 0.0)], gravity=-18.0
        ),
        "ScalarCollider.find_floor": lambda: consultas.find_floor(
            x, y, z, BODY_RADIUS, max_drop=4.0
        ),
        "ScalarCollider.find_ceiling": lambda: consultas.find_ceiling(
            x, y, z, BODY_RADIUS, max_rise=4.0
        ),
        "ScalarCollider.find_walls": lambda: consultas.find_walls(x, y, z, BODY_RADIUS),
        "ScalarCollider.closest_contact_capsule": lambda: consultas.closest_contact_capsule(
            x, y, z, BODY_RADIUS, BODY_HEIGHT
        ),
    }


class TestU2SinNumpy:
    @pytest.mark.parametrize("nombre", sorted(_entradas(None, None)))
    def test_ninguna_entrada_toca_numpy(self, nombre, piezas) -> None:
        """Una por entrada, para que el fallo diga **cuál** se coló."""
        consultas, mundo = piezas
        llamar = _entradas(consultas, mundo)[nombre]
        antes_r, antes_d = resolucion.np, dinamico.np
        resolucion.np = _Trampa(nombre)
        dinamico.np = _Trampa(nombre)
        try:
            llamar()
        finally:
            resolucion.np, dinamico.np = antes_r, antes_d

    def test_la_trampa_caza_una_fuga_sembrada(self, piezas, capsys) -> None:
        """**El sabotaje, y sin él este criterio no habría demostrado nada.**

        Una trampa que nunca salta y un camino que nunca toca numpy son
        indistinguibles. Aquí se siembra la fuga más barata que el panel midió
        —una matriz y unas transformadas por llamada— y se comprueba que salta.
        """
        consultas, _mundo = piezas
        original = ScalarCollider.find_walls

        def con_fuga(self, x, y, z, radius):
            # **La fuga va por `resolucion.np`, el nombre que el módulo usa.**
            # La primera versión la sembró con el `np` de este fichero, así que
            # la trampa no la veía: una fuga real vive DENTRO de `resolve.py` y
            # se resuelve por su global, no por el del banco.
            m = resolucion.np.eye(4, dtype=float)
            _ = m @ resolucion.np.array([x, y, z, 1.0], dtype=float)
            return original(self, x, y, z, radius)

        ScalarCollider.find_walls = con_fuga
        antes_r = resolucion.np
        resolucion.np = _Trampa("fuga sembrada")
        try:
            with pytest.raises(AssertionError, match=re.escape("tocó `np.")):
                consultas.find_walls(*POSICION, BODY_RADIUS)
            cazada = True
        finally:
            resolucion.np = antes_r
            ScalarCollider.find_walls = original
        with capsys.disabled():
            print(
                f"\nU2/sabotaje - fuga de numpy sembrada en `find_walls`: "
                f"{'CAZADA' if cazada else 'no cazada'}\n"
                f"  (el cronómetro no la distinguiría: el panel midió la banda "
                f"fuga/sano en [0,890 · 2,011], que cruza 1,0)"
            )
        assert cazada

    def test_la_construccion_NO_toca_numpy_pero_set_transform_SI(self, piezas) -> None:
        """**La frontera exacta, medida y atada.** Ver el encabezado.

        Escribí que la construcción usaba numpy y la trampa me desmintió: pasa.
        Lo único que lo toca es `set_transform`, que está fuera del camino
        caliente a propósito. Si alguna de las dos mitades cambiara de lado,
        este test se pone rojo y hay que revisar el encabezado, no borrarlo.
        """
        malla = CollisionMesh(*build_level())
        rejilla = TriangleGrid(malla, cell_size=suggest_cell_size(malla))
        movil = TriangleGrid(CollisionMesh(*build_platform()), cell_size=1.25)
        mundo = ScalarDynamicWorld(rejilla)
        mundo.add(movil, source_id=1)

        antes_r, antes_d = resolucion.np, dinamico.np
        resolucion.np = _Trampa("construcción")
        dinamico.np = _Trampa("construcción")
        try:
            # Estas dos NO tocan el módulo: `.tolist()` sobre arrays existentes.
            ScalarCollider(rejilla)
            ScalarDynamicWorld(rejilla).add(movil, source_id=2)
            # Ésta sí, y por eso está declarada fuera del camino caliente.
            with pytest.raises(AssertionError, match=re.escape("np.eye")):
                mundo.set_transform(1, rigid(None, PLATAFORMA_CENTRO))
        finally:
            resolucion.np, dinamico.np = antes_r, antes_d
