"""`U5` de la Fase 22 — hay **una** definición de apoyo, y es alcanzable.

El panel midió que el motor tenía **cuatro** nociones de apoyo y que el juego
usaba la peor:

- `find_floor` — punto, contención XZ, y devuelve FLOOR **hasta 89,43°**.
- `DynamicWorld.support` — correcta, pero publicaba el identificador de la
  fuente y **nunca el ángulo**.
- `_deepest_contact` — geométrica pura, sin clase ni ángulo.
- `abs(v[1]) < 0.6` en el slice — la que de verdad decidía si se podía saltar, y
  que dice «apoyado» **en el vértice del salto**.

Y midió que `SUPPORT_NY`, exportado en `__all__`, **no se podía cambiar**: el
nombre público es una copia del enlace, así que reasignarlo no hacía nada. Un
mando que promete y no está conectado.

## La referencia no sale del motor

El ángulo esperado se calcula de la **construcción de la rampa** —`atan` de la
subida entre el avance—, no de `mesh.normal` ni de nada que el motor derive. Si
saliera del motor, el criterio compararía el motor consigo mismo por otra ruta.

## La precondición de escena, y por qué está escrita como un test

Las tres primeras versiones de esta comprobación midieron otra cosa: el cuerpo
se deslizaba fuera de la rampa y caía al vacío, o arrancaba **por debajo** de la
superficie. Las tres daban «sin apoyo» y las tres parecían un fallo del motor.
Por eso `test_la_escena_deja_el_cuerpo_sobre_la_rampa` corre **antes** y falla
por su cuenta: un criterio cuya escena no visita el régimen no mide nada, y este
proyecto lleva ese defecto catalogado.
"""

import math

import numpy as np
import pytest

import engine.collision as ec
from engine.collision import (
    STATIC_SOURCE,
    CollisionMesh,
    DynamicWorld,
    TriangleGrid,
    suggest_cell_size,
)

#: Semilado de la rampa. La rampa sube de `(-L, 0)` a `(+L, 2·L·tan θ)`, así que
#: a x=0 su superficie está exactamente a `L·tan θ`.
LADO = 40.0

#: Las cinco pendientes del criterio, todas **por debajo** del umbral por defecto
#: de 60°, para que el brazo del ángulo no se mezcle con el del umbral.
PENDIENTES = (0.0, 15.0, 30.0, 45.0, 58.0)

#: Tolerancia del ángulo publicado. **No es una tolerancia elegida**: medida, el
#: peor error sobre las cinco pendientes es 2,3e-04 grados, que es el ruido de
#: guardar los vértices en float32 y recuperar el ángulo con `acos`. A 1e-2 hay
#: ×43 sobre ese ruido y el sabotaje más pequeño del banco separa 12 grados.
TOLERANCIA_GRADOS = 1e-2


def _rampa(grados: float) -> CollisionMesh:
    subida = 2.0 * LADO * math.tan(math.radians(grados))
    vertices = np.array(
        [(-LADO, 0.0, -LADO), (LADO, subida, -LADO), (LADO, subida, LADO), (-LADO, 0.0, LADO)],
        dtype=np.float32,
    )
    return CollisionMesh(vertices, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32))


def _superficie_en_origen(grados: float) -> float:
    """La altura de la rampa en x=0, **de la construcción y no del motor**."""
    return LADO * math.tan(math.radians(grados))


def _posar(mundo: DynamicWorld, grados: float, frames: int = 40):
    """Deja caer el cuerpo y **le sujeta la horizontal** cada frame.

    Sin sujetarla el cuerpo desliza —el motor no tiene fricción, y eso es una
    decisión documentada, no un defecto— y a 40 frames ya se ha salido de la
    rampa. Entonces «sin apoyo» sería cierto y no diría nada del apoyo.
    """
    p = np.array([[0.0, _superficie_en_origen(grados) + 2.0, 0.0]], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    for _ in range(frames):
        p, v = mundo.step(p, v, dt=1.0 / 60.0, gravity=-20.0)
        v[:, 0] = 0.0
        v[:, 2] = 0.0
    return p, v


def _mundo(grados: float, **kwargs) -> DynamicWorld:
    malla = _rampa(grados)
    return DynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)), **kwargs)


class TestU5Apoyo:
    @pytest.mark.parametrize("grados", PENDIENTES)
    def test_la_escena_deja_el_cuerpo_sobre_la_rampa(self, grados) -> None:
        """**Precondición, y corre antes que la medida.** Ver el encabezado."""
        mundo = _mundo(grados)
        p, _v = _posar(mundo, grados)
        superficie = _superficie_en_origen(grados)
        assert p[0, 1] > superficie, (
            f"a {grados}° el cuerpo acabó en y={p[0, 1]:.4f} y la superficie está "
            f"en {superficie:.4f}: la escena no visita el régimen del apoyo"
        )

    @pytest.mark.parametrize("grados", PENDIENTES)
    def test_el_angulo_publicado_es_el_de_la_superficie(self, grados, capsys) -> None:
        mundo = _mundo(grados)
        _posar(mundo, grados)
        contacto = mundo.support_contacts[0]
        assert contacto is not None, f"a {grados}° no hay contacto de apoyo"
        with capsys.disabled():
            print(
                f"\nU5/{grados:4.1f} grados - slope_deg {contacto.slope_deg:8.4f} "
                f"(error {abs(contacto.slope_deg - grados):.5f}, umbral {TOLERANCIA_GRADOS}) "
                f"· fuente {contacto.source} · distancia {contacto.distance:.4f}"
            )
        assert abs(contacto.slope_deg - grados) <= TOLERANCIA_GRADOS
        assert contacto.source == STATIC_SOURCE
        assert contacto.is_static

    def test_el_sabotaje_de_la_normal_del_triangulo_separaria(self, capsys) -> None:
        """**El sabotaje, ejecutado, y lo que separa.**

        La tentación al escribir esto es sacar el ángulo de `mesh.normal[tri]` en
        vez de la dirección de salida. Sobre una rampa las dos coinciden, así que
        ese sabotaje **no separaría ahí**. Donde sí separa es en una **arista**:
        el cuerpo apoyado en el filo sale en una dirección que no es la normal de
        ningún triángulo.

        Medido abajo. Si algún día el ángulo pasara a salir del triángulo, este
        test se pone rojo.
        """
        malla = _rampa(0.0)
        mundo = DynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))
        # **El centro tiene que salir de la huella XZ**, y ese es el número que
        # costó la primera versión: a 0,05 m DENTRO del borde el punto más
        # cercano sigue estando bajo el cuerpo, la salida es vertical y el
        # sabotaje separaba **0,0000°**. Barrido:
        #
        #   dx  -0,05 -> 0,0000     dx +0,10 -> 17,5068
        #   dx  +0,00 -> 0,0000     dx +0,20 -> 38,3292
        #   dx  +0,05 -> 8,6142     dx +0,30 -> se cae
        #
        # Se elige +0,10: separa ×3,5 sobre la puerta y el precipicio está en
        # +0,25, así que hay margen por los dos lados.
        p = np.array([[LADO + 0.10, 1.5, 0.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        for _ in range(60):
            p, v = mundo.step(p, v, dt=1.0 / 60.0, gravity=-20.0)
            v[:, 0] = 0.0
            v[:, 2] = 0.0
        contacto = mundo.support_contacts[0]
        assert contacto is not None, "el cuerpo del borde no está apoyado: la escena no vale"
        normal_del_triangulo = 0.0  # la rampa plana es horizontal: 0°
        separacion = abs(contacto.slope_deg - normal_del_triangulo)
        with capsys.disabled():
            print(
                f"\nU5/sabotaje - en la arista: salida {contacto.slope_deg:.4f} grados "
                f"contra la normal del triangulo {normal_del_triangulo:.4f} "
                f"-> separa {separacion:.4f} grados"
            )
        assert separacion > 5.0, (
            f"en la arista la dirección de salida solo separa {separacion:.4f}° de la "
            f"normal del triángulo: el sabotaje no separaría y el criterio no arbitraría"
        )

    def test_el_umbral_de_apoyo_se_puede_cambiar_desde_fuera(self, capsys) -> None:
        """**El mando, que hasta la Fase 22 no estaba conectado.**

        Y el brazo que lo hace arbitrar es el de abajo: reasignar el módulo
        **no** funciona, así que sin la comparación de los dos un criterio que
        solo probara el parámetro pasaría también con el defecto puesto.
        """
        empinada = 70.0
        por_defecto = _mundo(empinada)
        _posar(por_defecto, empinada)
        aflojado = _mundo(empinada, support_ny=0.20)
        _posar(aflojado, empinada)

        with capsys.disabled():
            print(
                f"\nU5/mando - rampa de {empinada} grados\n"
                f"  por defecto (0,5 = 60 grados): support "
                f"{int(por_defecto.support[0])} · contacto "
                f"{'si' if por_defecto.support_contacts[0] else 'no'}\n"
                f"  support_ny=0,20 (78 grados):   support "
                f"{int(aflojado.support[0])} · contacto "
                f"{'si' if aflojado.support_contacts[0] else 'no'}"
            )
        assert por_defecto.support_contacts[0] is None
        contacto = aflojado.support_contacts[0]
        assert contacto is not None, "el mando no cambia nada: sigue sin estar conectado"
        assert abs(contacto.slope_deg - empinada) <= TOLERANCIA_GRADOS

    def test_reasignar_la_constante_del_modulo_sigue_sin_funcionar(self) -> None:
        """**Lo que el panel destapó, fijado como comportamiento conocido.**

        No es que esté bien: es que **el arreglo es el parámetro**, y este test
        existe para que nadie vuelva a creer que la constante es un mando. Si
        algún día `SUPPORT_NY` pasara a ser reasignable de verdad, este test se
        pone rojo y hay que borrarlo a conciencia, no de rebote.
        """
        empinada = 70.0
        original = ec.SUPPORT_NY
        try:
            ec.SUPPORT_NY = 0.20
            mundo = _mundo(empinada)
            _posar(mundo, empinada)
            assert mundo.support_contacts[0] is None, (
                "reasignar `engine.collision.SUPPORT_NY` ahora SÍ funciona: el "
                "docstring de la constante y este test dicen lo contrario"
            )
        finally:
            ec.SUPPORT_NY = original
