"""`U3` de la Fase 22 — el escalar dinámico reproduce el contrato del vectorizado.

El subsistema 75 existe por un número: el panel midió el frame real del producto
—`DynamicWorld.step` con plataforma móvil más las tres consultas— en el **153,1 %
del presupuesto de gameplay**, con `step` llevándose el 76,9 %. Con el camino
escalar el frame baja al **33,0 %**. No es una optimización: es lo único medido
que devuelve el frame al presupuesto.

## Por qué este criterio compara `support` y no solo la trayectoria

Porque un escalar **mudo en apoyo** pasaría un criterio de trayectoria bit a bit
y dejaría a la máquina de estados sin `grounded` por el único camino que el
producto recorre. Es el modo de fallo de la Fase 20 —transporte muerto
publicando su observable idéntico— con otro disfraz.

**Y comparar los dos caminos ya encontró un defecto en el viejo.** Sobre una
plataforma en marcha, `_pick_support` elegía el contacto de **arista** de un
triángulo en vez del de **cara** del vecino, porque su desempate no miraba la
distancia: publicaba **2,6991°** de pendiente sobre suelo perfectamente plano.
Ningún criterio de posición podía verlo —la posición sale idéntica—. Está
arreglado, y el brazo `test_el_apoyo_en_plano_es_plano` lo fija.

## El control es plataforma QUIETA, no sí mismo

Lo exige el historial: en la Fase 20 el transporte estaba completamente muerto y
publicaba su observable **idéntico bit a bit**. Comparar una corrida consigo
misma no habría cazado nada.

## La tolerancia lleva horizonte, y por qué

El panel midió que el suelo de divergencia entre dos implementaciones correctas
**crece ×200 entre el frame 1 y el 600**. Una tolerancia sin horizonte declarado
no es un número: medida a 60 frames y aplicada a 600 suspende al motor sano;
medida a 600 y aplicada a 60 se traga el defecto.
"""

import math

import numpy as np
import pytest

from engine.collision import (
    CollisionMesh,
    DynamicMesh,
    DynamicWorld,
    TriangleGrid,
    rigid,
    suggest_cell_size,
)
from engine.collision.dynamic import ScalarDynamicWorld

#: El horizonte del criterio, en frames. La tolerancia de abajo vale **para
#: estos frames** y no se extrapola.
HORIZONTE = 120

#: Velocidad de la plataforma. A 2 m/s un frame vale 0,0333 m, así que la
#: divergencia estructural que el panel midió —**un frame de delta exacto**— sale
#: por encima de la tolerancia por ×1.400 y no puede confundirse con ruido.
VELOCIDAD = 2.0

#: Tolerancia de trayectoria a `HORIZONTE` frames. **Medida, no elegida:** las
#: dos implementaciones divergen 2,35e-06 m —el escalar trabaja en float de
#: Python y el vectorizado en float32—. A 2,5e-05 hay ×10 sobre ese ruido y
#: ×1.400 por debajo del defecto de contrato.
TOLERANCIA_M = 2.5e-05

MEDIO = 3.0


def _quad() -> CollisionMesh:
    v = np.array(
        [(-MEDIO, 0, -MEDIO), (MEDIO, 0, -MEDIO), (MEDIO, 0, MEDIO), (-MEDIO, 0, MEDIO)],
        dtype=np.float32,
    )
    return CollisionMesh(v, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32))


def _rejilla() -> TriangleGrid:
    malla = _quad()
    return TriangleGrid(malla, cell_size=suggest_cell_size(malla))


def _correr(velocidad: float, frames: int = HORIZONTE, **kwargs):
    """Los dos caminos sobre la MISMA escena y las mismas entradas."""
    rejilla = _rejilla()
    mundo = DynamicWorld(None)
    plataforma = DynamicMesh(rejilla, source_id=1)
    mundo.add(plataforma)
    escalar = ScalarDynamicWorld(None)
    escalar.add(rejilla, source_id=1)

    p = np.array([[0.0, 0.5, 0.0]], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    sp = [(0.0, 0.5, 0.0)]
    sv = [(0.0, 0.0, 0.0)]
    for f in range(frames):
        matriz = rigid(None, (velocidad * (f + 1) / 60.0, 0.0, 0.0))
        plataforma.set_transform(matriz)
        escalar.set_transform(1, matriz)
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81, **kwargs)
        sp, sv = escalar.step(sp, sv, dt=1 / 60.0, gravity=-9.81, **kwargs)
    return mundo, escalar, p, sp


class TestU3EscalarDinamico:
    def test_la_trayectoria_coincide_con_la_del_vectorizado(self, capsys) -> None:
        _m, _e, p, sp = _correr(VELOCIDAD)
        divergencia = math.dist(tuple(float(x) for x in p[0]), sp[0])
        recorrido = VELOCIDAD * HORIZONTE / 60.0
        with capsys.disabled():
            print(
                f"\nU3/trayectoria - plataforma a {VELOCIDAD} m/s, {HORIZONTE} frames\n"
                f"  vectorizado x={p[0, 0]:.6f}  escalar x={sp[0][0]:.6f}\n"
                f"  divergencia {divergencia:.3e} m (umbral {TOLERANCIA_M:.1e}, "
                f"horizonte {HORIZONTE} frames)\n"
                f"  la plataforma recorrio {recorrido:.4f} m; un frame vale "
                f"{VELOCIDAD / 60.0:.4f} m"
            )
        assert divergencia <= TOLERANCIA_M, (
            f"divergen {divergencia:.3e} m a {HORIZONTE} frames. Si vale ~un frame "
            f"de plataforma ({VELOCIDAD / 60.0:.4f} m) NO es tolerancia: es que el "
            f"transporte usa el soporte del frame actual en vez del anterior"
        )

    def test_el_control_es_plataforma_quieta(self, capsys) -> None:
        """**El control, y no es la corrida consigo misma.** Ver el encabezado."""
        _m, _e, p, sp = _correr(0.0)
        with capsys.disabled():
            print(
                f"\nU3/control - plataforma QUIETA: vectorizado x={p[0, 0]:.6f} "
                f"escalar x={sp[0][0]:.6f}"
            )
        assert abs(float(p[0, 0])) < 1e-6
        assert abs(sp[0][0]) < 1e-6

    def test_el_transporte_existe_y_separa(self, capsys) -> None:
        """Sin transporte el cuerpo se queda donde estaba y **se cae**."""
        _m, _e, _p, sp = _correr(VELOCIDAD)
        _m2, _e2, _p2, sin_transporte = _correr(VELOCIDAD, transport=False)
        separacion = abs(sp[0][0] - sin_transporte[0][0])
        with capsys.disabled():
            print(
                f"\nU3/sabotaje - transporte desactivado: x={sin_transporte[0][0]:.6f} "
                f"y={sin_transporte[0][1]:.6f} contra x={sp[0][0]:.6f} "
                f"-> separa {separacion:.4f} m"
            )
        assert separacion > 1.0, (
            f"desactivar el transporte solo separa {separacion:.4f} m: el sabotaje "
            f"no arbitra y el transporte podria estar muerto sin que nadie lo viera"
        )

    def test_el_apoyo_coincide_por_los_dos_caminos(self, capsys) -> None:
        """**`support` también**, no solo la posición. Ver el encabezado."""
        mundo, escalar, _p, _sp = _correr(VELOCIDAD)
        vectorizado = mundo.support_contacts[0]
        del_escalar = escalar.support_contacts[0]
        assert vectorizado is not None and del_escalar is not None
        with capsys.disabled():
            print(
                f"\nU3/apoyo - fuente {vectorizado.source} / {del_escalar.source} · "
                f"pendiente {vectorizado.slope_deg:.6f} / {del_escalar.slope_deg:.6f} "
                f"grados · distancia {vectorizado.distance:.6f} / "
                f"{del_escalar.distance:.6f}"
            )
        assert int(mundo.support[0]) == escalar.support[0] == 1
        assert abs(vectorizado.slope_deg - del_escalar.slope_deg) < 1e-3
        assert abs(vectorizado.distance - del_escalar.distance) < TOLERANCIA_M

    @pytest.mark.parametrize("velocidad", [0.0, VELOCIDAD])
    def test_el_apoyo_en_plano_es_plano(self, velocidad, capsys) -> None:
        """**El defecto que este criterio encontró en el camino viejo.**

        Sobre un quad horizontal el ángulo de apoyo es 0 por geometría, se mueva
        la plataforma o no. El vectorizado publicaba **2,6991°** con la
        plataforma en marcha porque su desempate no miraba la distancia y elegía
        el contacto de arista del triángulo vecino.

        La referencia aquí **no sale de ningún motor**: un plano horizontal tiene
        pendiente cero, y el cuerpo está dentro de la huella del quad.
        """
        mundo, escalar, _p, _sp = _correr(velocidad)
        for etiqueta, contacto in (
            ("vectorizado", mundo.support_contacts[0]),
            ("escalar", escalar.support_contacts[0]),
        ):
            assert contacto is not None, f"{etiqueta} no encuentra apoyo en el plano"
            with capsys.disabled():
                print(
                    f"\nU3/plano v={velocidad} - {etiqueta}: {contacto.slope_deg:.6f} "
                    f"grados · distancia {contacto.distance:.6f}"
                )
            assert contacto.slope_deg < 1e-3, (
                f"{etiqueta} publica {contacto.slope_deg:.4f}° de pendiente sobre un "
                f"quad HORIZONTAL: el desempate del apoyo volvió a elegir un contacto "
                f"de arista sobre uno de cara"
            )

    def test_no_hay_numpy_en_el_camino_caliente(self) -> None:
        """**Brazo de mecanismo, no de reloj.**

        El panel midió que el cronómetro no llega: la fuga de numpy más barata da
        un cociente de **[0,890 · 2,011]**, que cruza 1,0. A M=1 no se distingue
        del ruido. Esto sí: se sustituye `np` en los globales del módulo por una
        trampa que lanza en cualquier acceso, y se corre un paso.
        """
        import engine.collision.dynamic as modulo

        class _Trampa:
            def __getattr__(self, nombre):
                raise AssertionError(
                    f"el camino escalar tocó `np.{nombre}`: si numpy entra aquí, "
                    f"este objeto pierde su única razón de existir"
                )

        rejilla = _rejilla()
        escalar = ScalarDynamicWorld(None)
        escalar.add(rejilla, source_id=1)
        # La transformada se fija ANTES de la trampa: `set_transform` convierte
        # desde numpy a propósito, y está declarado fuera del camino caliente.
        escalar.set_transform(1, rigid(None, (0.1, 0.0, 0.0)))

        original = modulo.np
        modulo.np = _Trampa()
        try:
            escalar.step([(0.0, 0.5, 0.0)], [(0.0, 0.0, 0.0)], dt=1 / 60.0, gravity=-9.81)
        finally:
            modulo.np = original
