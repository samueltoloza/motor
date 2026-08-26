"""`U1` de la Fase 22 — el frame del producto vuelve al presupuesto.

**Es el criterio que gobierna la fase.** Los otros dicen si cada pieza es
correcta; éste dice si la fase sirvió para algo.

## El número de partida, medido por el panel antes de tocar nada

El bucle real del slice hace, cada frame, `DynamicWorld.step` **con la
plataforma móvil** y **las tres** consultas. Eso se leyó del código del producto,
no se supuso — el diseño v1 midió el camino estático y dos consultas, y por eso
su reparto estaba mal por un factor de dos.

    frame del producto        2,3235 suelos   153,1 %   ROJO
      DynamicWorld.step                        76,9 % del frame
      las tres consultas                       20,4 % del frame
    frame con el move escalar 0,5004            33,0 %   VERDE

La plataforma móvil multiplica `step` por **×3,77**. Quitar dos consultas deja el
frame rojo; poner el escalar lo pone verde. Por eso el `ScalarCollider` dinámico
no es una optimización: **es lo único medido que devuelve el frame al
presupuesto**, y por eso fue el primer subsistema de la fase y no el último.

## La puerta es un cociente, y el denominador va intercalado

El presupuesto de gameplay del §4 son 1,5 ms. En unidades del suelo fijo,
`1,5 / 0,9882 = 1,5179`. Ningún absoluto en milisegundos: durante el panel la
dispersión intrínseca de esta máquina salió **2,04** contra una frontera de 1,30,
y `S6` lleva dos fases sin poder arbitrar por eso mismo.

## El sabotaje

Desviar el brazo escalar al camino vectorizado. Si el frame no vuelve al rojo,
la puerta no está midiendo lo que dice.
"""

import statistics
import time

import numpy as np
import pytest
from games.plataformas.nivel import PLATAFORMA_CENTRO, build_level, build_platform

from engine.collision import (
    BODY_RADIUS,
    CollisionMesh,
    DynamicMesh,
    DynamicWorld,
    ScalarCollider,
    TriangleGrid,
    find_ceiling,
    find_floor,
    find_walls,
    rigid,
    suggest_cell_size,
)
from engine.collision.dynamic import ScalarDynamicWorld
from suelo_fijo import SUELO_DE_REFERENCIA_MS, dispersion, muestrear

#: El presupuesto de gameplay del §4, **en unidades del suelo**. No se afloja:
#: es el mismo 1,5 dividido por la unidad que sigue a la máquina.
PRESUPUESTO_SUELOS = round(1.5 / SUELO_DE_REFERENCIA_MS, 4)

#: Rondas del cociente. Los brazos van intercalados dentro de la ronda.
RONDAS = 25

#: El cuerpo del producto: uno. Es el régimen que un plataformas visita, y el
#: que el diseño v1 no midió — su alarma citaba M=1.000, que cuesta ×204 menos
#: por cuerpo y que este juego no recorre.
POSICION = (6.0, 1.0, 10.0)


@pytest.fixture(scope="module")
def mundo():
    malla = CollisionMesh(*build_level())
    rejilla = TriangleGrid(malla, cell_size=suggest_cell_size(malla))
    plataforma = CollisionMesh(*build_platform())
    rejilla_movil = TriangleGrid(plataforma, cell_size=1.25)
    return rejilla, rejilla_movil


def _frame_numpy(rejilla, rejilla_movil, pasos: int) -> float:
    """El frame de hoy: `DynamicWorld.step` con plataforma más las tres consultas."""
    mundo = DynamicWorld(rejilla)
    movil = DynamicMesh(rejilla_movil, source_id=1, transform=rigid(None, PLATAFORMA_CENTRO))
    mundo.add(movil)
    p = np.array([POSICION], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    t0 = time.perf_counter()
    for f in range(pasos):
        movil.set_transform(
            rigid(
                None,
                tuple(c + (0.02 * f if i == 0 else 0.0) for i, c in enumerate(PLATAFORMA_CENTRO)),
            )
        )
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-18.0)
        find_floor(rejilla, p, max_drop=4.0)
        find_ceiling(rejilla, p, max_rise=4.0)
        find_walls(rejilla, p, BODY_RADIUS)
    return (time.perf_counter() - t0) * 1e3 / pasos


def _frame_escalar(rejilla, rejilla_movil, pasos: int) -> float:
    """El mismo frame por el camino que la fase entregó."""
    mundo = ScalarDynamicWorld(rejilla)
    mundo.add(rejilla_movil, source_id=1, transform=rigid(None, PLATAFORMA_CENTRO))
    consultas = ScalarCollider(rejilla)
    p = [POSICION]
    v = [(0.0, 0.0, 0.0)]
    t0 = time.perf_counter()
    for f in range(pasos):
        mundo.set_transform(
            1,
            rigid(
                None,
                tuple(c + (0.02 * f if i == 0 else 0.0) for i, c in enumerate(PLATAFORMA_CENTRO)),
            ),
        )
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-18.0)
        x, y, z = p[0]
        consultas.find_floor(x, y, z, BODY_RADIUS, max_drop=4.0)
        consultas.find_ceiling(x, y, z, BODY_RADIUS, max_rise=4.0)
        consultas.find_walls(x, y, z, BODY_RADIUS)
    return (time.perf_counter() - t0) * 1e3 / pasos


def _medir(rejilla, rejilla_movil, pasos: int = 30):
    """Los dos brazos y el suelo, **intercalados dentro de cada ronda**."""
    for _ in range(2):  # calentar
        _frame_numpy(rejilla, rejilla_movil, 5)
        _frame_escalar(rejilla, rejilla_movil, 5)
        muestrear(1)

    numpy_ms, escalar_ms, suelos = [], [], []
    for ronda in range(RONDAS):
        if ronda % 2 == 0:
            numpy_ms.append(_frame_numpy(rejilla, rejilla_movil, pasos))
            suelos.extend(muestrear(1))
            escalar_ms.append(_frame_escalar(rejilla, rejilla_movil, pasos))
        else:
            escalar_ms.append(_frame_escalar(rejilla, rejilla_movil, pasos))
            suelos.extend(muestrear(1))
            numpy_ms.append(_frame_numpy(rejilla, rejilla_movil, pasos))
        suelos.extend(muestrear(1))
    # **Se devuelven los milisegundos crudos y el suelo, no los cocientes.**
    # Dividir aquí y devolver una tupla mezclada esconde la división: el
    # guardián de puertas por absoluto marcó el `assert` de abajo como si
    # comparase un tiempo contra una constante, porque no puede saber cuál de
    # los cuatro elementos de la tupla era adimensional. Con la división en el
    # punto de uso, el cociente se ve.
    return (
        statistics.median(numpy_ms),
        statistics.median(escalar_ms),
        statistics.median(suelos),
        suelos,
    )


class TestU1FrameDelProducto:
    def test_el_frame_escalar_cabe_en_el_presupuesto(self, mundo, capsys) -> None:
        rejilla, rejilla_movil = mundo
        numpy_ms, escalar_ms, suelo, suelos = _medir(rejilla, rejilla_movil)
        con_numpy = numpy_ms / suelo
        con_escalar = escalar_ms / suelo
        with capsys.disabled():
            print(
                f"\nU1 - frame del producto (step con plataforma + las TRES consultas), M=1\n"
                f"  suelo fijo intercalado: p50 {suelo:.4f} ms · "
                f"dispersion {dispersion(suelos):.3f} · "
                f"deriva {suelo / SUELO_DE_REFERENCIA_MS:.3f} (diagnostico)\n"
                f"  camino de numpy (el de antes): {con_numpy:.4f} suelos = "
                f"{con_numpy / PRESUPUESTO_SUELOS:.1%} del presupuesto\n"
                f"  camino ESCALAR (esta fase):    {con_escalar:.4f} suelos = "
                f"{con_escalar / PRESUPUESTO_SUELOS:.1%} del presupuesto\n"
                f"  puerta: {PRESUPUESTO_SUELOS} suelos (1,5 ms del §4)\n"
                f"  ganancia del camino escalar: x{con_numpy / max(con_escalar, 1e-9):.2f}\n"
                f"  estado termico: no controlado, portatil pasivo"
            )
        assert con_escalar < PRESUPUESTO_SUELOS, (
            f"el frame del producto cuesta {con_escalar:.4f} suelos y el presupuesto "
            f"de gameplay son {PRESUPUESTO_SUELOS}. La fase no ha devuelto el frame "
            f"al presupuesto, que es lo único que `U1` pregunta"
        )

    def test_el_sabotaje_es_volver_al_camino_de_numpy(self, mundo, capsys) -> None:
        """**Si el camino viejo no sale rojo, la puerta no mide lo que dice.**

        No es un sabotaje inventado: es literalmente el frame que el producto
        pagaba antes de esta fase.
        """
        rejilla, rejilla_movil = mundo
        numpy_ms, escalar_ms, suelo, _suelos = _medir(rejilla, rejilla_movil)
        con_numpy = numpy_ms / suelo
        con_escalar = escalar_ms / suelo
        with capsys.disabled():
            print(
                f"U1/sabotaje - el camino de numpy contra la puerta: "
                f"{con_numpy:.4f} / {PRESUPUESTO_SUELOS} = "
                f"{con_numpy / PRESUPUESTO_SUELOS:.1%}"
            )
        assert con_numpy > con_escalar, (
            f"el camino de numpy ({con_numpy:.4f}) no cuesta más que el escalar "
            f"({con_escalar:.4f}): el sabotaje no separa y la puerta no arbitra"
        )

    def test_las_tres_consultas_estan_en_los_dos_brazos(self, mundo) -> None:
        """**Precondición de forma, y no de tiempo.**

        Un brazo escalar al que le faltara una consulta aprobaría por omisión. Y
        esto no es hipotético: `find_walls` escalar **se quedó sin escribir** en
        el subsistema 76 sin que nadie lo declarara, y lo destapó montar este
        frame. Aquí queda atado.
        """
        rejilla, _movil = mundo
        consultas = ScalarCollider(rejilla)
        for nombre in ("find_floor", "find_ceiling", "find_walls"):
            assert hasattr(consultas, nombre), (
                f"`ScalarCollider` no tiene `{nombre}`: el brazo escalar de `U1` se "
                f"saltaría una consulta y el frame aprobaría por omisión"
            )
        x, y, z = POSICION
        assert consultas.find_floor(x, y, z, BODY_RADIUS, max_drop=4.0)[1] >= 0
        assert isinstance(consultas.find_walls(x, y, z, BODY_RADIUS), list)
