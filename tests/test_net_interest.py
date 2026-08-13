"""Banco del subsistema 47 de la Fase 13 — el interés por cliente.

Aquí viven **C5** y **C10**, y el barrido que alimentará a **C7**.

El panel dejó dicho lo que hay que declarar en cada número: la terna
`(entidades, densidad, radio)`. Sin ella, dos techos de clientes no son
comparables — el coste por cliente se multiplica por **13** entre radio 3 y 96
sobre el mismo mundo.
"""

import itertools
import time

import numpy as np
import pytest

from engine.net.interest import (
    NORMATIVE_DENSITY,
    NORMATIVE_RADIUS,
    expected_views,
    visible,
    visible_all,
    visible_nearest_only,
)
from engine.spatial import SpatialGrid

#: El mundo normativo: 20.000 entidades en 240×240 m dan 0,347 ent/m².
LADO = 240.0
#: La celda es la mitad del radio normativo: con celda mucho menor, el anillo
#: mira demasiadas celdas vacías; con celda mucho mayor, el desperdicio sube.
CELDA = 12.0

#: Umbrales que la fase declara.
C5_TOLERANCIA = 0.05
C10_MB_POR_SEGUNDO = 10.0
#: Bytes por entidad del formato de cable (48b), medidos allí.
BYTES_POR_ENTIDAD = 25


def _mundo(n: int, seed: int = 5):
    rng = np.random.default_rng(seed)
    xz = rng.uniform(0.0, LADO, (n, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    return grid, xz


def _clientes(k: int, *, borde: bool = False, seed: int = 9):
    rng = np.random.default_rng(seed)
    if borde:
        return np.full((k, 2), 1.0, dtype=np.float32)
    # Lejos del borde: un cliente a menos de `radio` del filo ve medio círculo,
    # y mezclarlos con los de dentro convierte el oráculo de C5 en una media de
    # dos poblaciones distintas.
    return rng.uniform(NORMATIVE_RADIUS + 1.0, LADO - NORMATIVE_RADIUS - 1.0, (k, 2)).astype(
        np.float32
    )


class TestConsultaPorRadio:
    """La pieza que faltaba en `SpatialGrid`. El panel midió que cabe aquí."""

    def test_coincide_con_la_fuerza_bruta(self) -> None:
        """La rejilla es una optimización, no otra respuesta. Contra el cálculo
        directo, entidad a entidad, tienen que dar el **mismo conjunto**."""
        grid, xz = _mundo(3_000)
        clientes = _clientes(20)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        for i, c in enumerate(clientes):
            d = np.linalg.norm(xz - c, axis=1)
            esperado = set(np.flatnonzero(d <= NORMATIVE_RADIUS).tolist())
            assert set(conjunto.for_client(i).tolist()) == esperado, f"cliente {i}"

    def test_un_radio_no_positivo_se_rechaza(self) -> None:
        grid, xz = _mundo(100)
        with pytest.raises(ValueError, match="no ve nada"):
            visible(grid, _clientes(2), xz, radius=0.0)

    def test_la_rejilla_desincronizada_se_rechaza(self) -> None:
        """Al menguar lanza un IndexError incomprensible y al crecer devuelve el
        objetivo equivocado en silencio, que es peor."""
        from engine.spatial.grid import RhiGridDesincronizada

        grid, xz = _mundo(100)
        with pytest.raises(RhiGridDesincronizada, match="rebuild"):
            visible(grid, _clientes(2), xz[:50], radius=10.0)

    def test_sin_clientes_o_sin_entidades_no_lanza(self) -> None:
        grid, xz = _mundo(100)
        assert visible(grid, np.zeros((0, 2), np.float32), xz).pairs == 0
        vacia = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
        vacia.rebuild(np.zeros((0, 2), np.float32))
        assert visible(vacia, _clientes(3), np.zeros((0, 2), np.float32)).pairs == 0

    def test_el_orden_dentro_de_un_cliente_lo_define_este_codigo(self) -> None:
        """**El orden es el del anillo de celdas, y eso es contrato.**

        Con `argsort` inestable el resultado sigue siendo correcto como conjunto,
        pero el orden pasa a decidirlo la implementación de numpy: dos máquinas
        con versiones distintas mandarían los mismos datos ordenados de otra
        forma, y sobre un cable eso no se ve hasta que alguien compara paquetes
        byte a byte.

        La campaña de mutación destapó que esta propiedad **no tenía test**: el
        mutante que quitaba `kind="stable"` solo tumbaba un test de tiempo, o
        sea por ruido. El oráculo correcto no es «dos corridas dan lo mismo»
        —`quicksort` es determinista— sino que el orden coincide con el que este
        módulo define.
        """
        grid, xz = _mundo(2_000)
        clientes = _clientes(6)
        radio = 24.0
        conjunto = visible(grid, clientes, xz, radius=radio)
        rings = int(np.ceil(radio / CELDA))
        for i, c in enumerate(clientes):
            cx = int(np.clip((c[0] - grid.origin[0]) / grid.cell_size, 0, grid.cells_x - 1))
            cz = int(np.clip((c[1] - grid.origin[1]) / grid.cell_size, 0, grid.cells_z - 1))
            esperado = []
            for dz in range(-rings, rings + 1):
                for dx in range(-rings, rings + 1):
                    vx, vz = cx + dx, cz + dz
                    if not (0 <= vx < grid.cells_x and 0 <= vz < grid.cells_z):
                        continue
                    celda = vz * grid.cells_x + vx
                    tramo = grid.order[grid.start[celda] : grid.start[celda + 1]]
                    esperado.extend(
                        int(objetivo)
                        for objetivo in tramo
                        if float(np.linalg.norm(xz[objetivo] - c)) <= radio
                    )
            assert conjunto.for_client(i).tolist() == esperado, (
                f"cliente {i}: el orden no es el del anillo de celdas"
            )

    def test_el_desperdicio_de_la_rejilla_se_publica(self, capsys) -> None:
        """El panel midió **2,2× a radio 24** y **11,3× a radio 6**: la rejilla
        responde por celdas y el radio es un círculo. El cociente dice cuándo el
        tamaño de celda está mal elegido, y por eso sale de la función."""
        grid, xz = _mundo(20_000)
        clientes = _clientes(50)
        medidas = [(r, visible(grid, clientes, xz, radius=r)) for r in (6.0, 12.0, 24.0, 48.0)]
        with capsys.disabled():
            print(
                f"\n47/desperdicio - celda {CELDA} m, 20.000 entidades en {LADO}x{LADO}\n"
                + "\n".join(
                    f"  radio {r:>4.0f} m: {c.pairs / len(c):>7.1f} vistas/cliente · "
                    f"{c.waste:.2f}x de candidatos mirados"
                    for r, c in medidas
                )
            )
        # Con celda de 12 y radio 6 el anillo mira 9 celdas para un círculo que
        # cabe en una: el desperdicio tiene que ser mucho mayor que a radio 24.
        assert medidas[0][1].waste > medidas[2][1].waste * 2


class TestParametrosNormativos:
    """**La terna está clavada, y ese es el punto.**

    La campaña de mutación destapó que cambiar `NORMATIVE_RADIUS` no disparaba
    ningún test: los bancos pasan el radio explícitamente. Un parámetro que se
    llama normativo y que nadie comprueba no es normativo, es un valor por
    defecto — y el panel midió que **el radio decide el techo**, con el coste por
    cliente multiplicándose por 13 entre radio 3 y 96.
    """

    def test_la_terna_es_la_que_el_diseno_declara(self) -> None:
        from engine.net.interest import NORMATIVE_ENTITIES

        assert NORMATIVE_RADIUS == 24.0, (
            "cambiar el radio cambia el techo de clientes de la fase: si de verdad "
            "hay que cambiarlo, se cambia aquí y en el §3 del diseño a la vez"
        )
        assert NORMATIVE_DENSITY == 0.347
        assert NORMATIVE_ENTITIES == 20_000

    def test_la_densidad_declarada_es_la_del_mundo_del_banco(self) -> None:
        """Si la densidad del banco no fuera la declarada, el oráculo de C5
        —las vistas que la terna predice— compararía contra otra escena."""
        from engine.net.interest import NORMATIVE_ENTITIES

        densidad_real = NORMATIVE_ENTITIES / (LADO * LADO)
        assert abs(densidad_real - NORMATIVE_DENSITY) / NORMATIVE_DENSITY < 0.01


class TestC5:
    """**Criterio C5 de la Fase 13.** El interés no manda lo que no se ve, ni
    deja de mandar lo que sí."""

    def test_cero_fuera_y_todas_dentro(self, capsys) -> None:
        grid, xz = _mundo(NORMATIVE_ENTITIES := 20_000)
        clientes = _clientes(50)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        fuera = 0
        faltan = 0
        for i, c in enumerate(clientes):
            d = np.linalg.norm(xz - c, axis=1)
            vistos = set(conjunto.for_client(i).tolist())
            debidos = set(np.flatnonzero(d <= NORMATIVE_RADIUS).tolist())
            fuera += len(vistos - debidos)
            faltan += len(debidos - vistos)
        medias = conjunto.pairs / len(clientes)
        prediccion = expected_views(NORMATIVE_RADIUS, NORMATIVE_DENSITY)
        desvio = abs(medias - prediccion) / prediccion
        with capsys.disabled():
            print(
                f"\nC5 - terna ({NORMATIVE_ENTITIES:,} entidades, "
                f"{NORMATIVE_DENSITY} ent/m2, radio {NORMATIVE_RADIUS} m)\n"
                f"  entidades fuera del radio enviadas: {fuera}\n"
                f"  entidades dentro del radio omitidas: {faltan}\n"
                f"  vistas/cliente: {medias:.1f} medidas contra {prediccion:.1f} "
                f"predichas por la terna -> {desvio:.2%}"
            )
        assert fuera == 0, f"{fuera} entidades fuera del radio"
        assert faltan == 0, f"{faltan} entidades dentro del radio sin mandar"
        assert desvio < C5_TOLERANCIA, (
            f"las vistas se desvían {desvio:.2%} de lo que la terna predice: o la "
            f"densidad no es la declarada o el radio no es el que se está usando"
        )

    def test_el_sabotaje_de_mandar_el_mundo_entero_se_caza(self, capsys) -> None:
        grid, xz = _mundo(20_000)
        clientes = _clientes(50)
        sano = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        roto = visible_all(len(clientes), len(xz))
        fuera = 0
        for i, c in enumerate(clientes):
            d = np.linalg.norm(xz - c, axis=1)
            debidos = set(np.flatnonzero(d <= NORMATIVE_RADIUS).tolist())
            fuera += len(set(roto.for_client(i).tolist()) - debidos)
        with capsys.disabled():
            print(
                f"\nC5/sabotaje - radio infinito (mandar el mundo entero)\n"
                f"  pares cliente-entidad: {roto.pairs:,} contra {sano.pairs:,} del "
                f"camino sano -> {roto.pairs / sano.pairs:.0f}x\n"
                f"  entidades fuera del radio enviadas: {fuera:,}"
            )
        assert fuera > 0, "si mandar el mundo entero no metiera nada de fuera, C5 no arbitraría"

    def test_el_sabotaje_del_vecino_mas_proximo_se_caza(self, capsys) -> None:
        """**La segunda mitad de C5, y la que el panel tuvo que añadir.** A radio
        pequeño un cliente del extremo ve una sola entidad, así que «0 fuera» lo
        cumple también quien manda solo la más cercana: pasaba 60 de 60."""
        grid, xz = _mundo(20_000)
        clientes = _clientes(50)
        roto = visible_nearest_only(grid, clientes, xz)
        faltan = 0
        for i, c in enumerate(clientes):
            d = np.linalg.norm(xz - c, axis=1)
            debidos = set(np.flatnonzero(d <= NORMATIVE_RADIUS).tolist())
            faltan += len(debidos - set(roto.for_client(i).tolist()))
        with capsys.disabled():
            print(
                f"\nC5/sabotaje - mandar solo el vecino mas proximo\n"
                f"  entidades fuera del radio: 0 (pasaria la primera mitad)\n"
                f"  entidades DENTRO del radio omitidas: {faltan:,}"
            )
        assert faltan > 0, (
            "si mandar solo el vecino no omitiera nada de dentro, la segunda mitad de C5 sobraría"
        )


class TestC10:
    """**Criterio C10 de la Fase 13.** El ancho de banda está acotado.

    Criterio nuevo del panel: **ningún criterio del diseño v1 miraba los bytes
    que salen**, y sin acotar el envío llega a 507 MB/s antes de que la CPU se
    rinda.
    """

    @pytest.mark.xfail(
        reason="C10 NO se supera replicando ESTADO COMPLETO. A los parametros "
        "normativos (20.000 entidades, 0,347 ent/m2, radio 24 m) con 50 clientes a "
        "20 Hz salen 15,44 MB/s contra un umbral de 10 — o sea 123 Mbit/s de subida, "
        "que exige centro de datos. El interes ya hace su trabajo: sin el son 500,00 "
        "MB/s, asi que reduce 32x. Medido ya con el 48 puesto: el delta baja a 11,61 "
        "MB/s y TAMPOCO cabe — reduce 1,36x y hacen falta 1,16x mas. Lo que cierra el "
        "criterio es delta MAS posicion cuantizada a int16: 8,84 MB/s, al precio de 1 "
        "cm de resolucion. Este banco mide el camino sin cuantizar a proposito, para "
        "que el coste de la decision siga a la vista; el numero que cierra C10 esta en "
        "tests/test_net_delta.py::TestC10ConDelta.",
        strict=False,
    )
    def test_el_caudal_de_salida_cabe_en_el_umbral(self, capsys) -> None:
        grid, xz = _mundo(20_000)
        clientes = _clientes(50)
        sano = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        roto = visible_all(len(clientes), len(xz))
        tick_rate = 20.0
        mbs_sano = sano.pairs * BYTES_POR_ENTIDAD * tick_rate / 1e6
        mbs_roto = roto.pairs * BYTES_POR_ENTIDAD * tick_rate / 1e6
        with capsys.disabled():
            print(
                f"\nC10 - caudal de salida, 50 clientes a 20 Hz, "
                f"{BYTES_POR_ENTIDAD} B/entidad\n"
                f"  con interes (radio {NORMATIVE_RADIUS} m): {mbs_sano:.2f} MB/s "
                f"(umbral {C10_MB_POR_SEGUNDO})\n"
                f"  SABOTAJE (sin interes):                  {mbs_roto:.2f} MB/s "
                f"-> {mbs_roto / mbs_sano:.0f}x"
            )
        assert mbs_sano <= C10_MB_POR_SEGUNDO, f"{mbs_sano:.2f} MB/s con 50 clientes"
        assert mbs_roto > C10_MB_POR_SEGUNDO, (
            "si mandar el mundo entero cupiera en el umbral, C10 no arbitraría"
        )


class TestBarrido:
    """El insumo de **C7**: cuánto cuesta el interés según los clientes.

    No es una puerta, es una medición — como M1 en la Fase 11. Lo que sí tiene
    es la obligación de publicar la terna y el estado térmico.
    """

    CLIENTES = (10, 50, 200, 500)

    def test_el_coste_es_lineal_en_clientes_y_se_publica(self, capsys) -> None:
        grid, xz = _mundo(20_000)
        medidas = []
        for k in self.CLIENTES:
            clientes = _clientes(k)
            for _ in range(2):  # rodaje
                visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
            muestras = []
            # Nueve y no cinco: con cinco, una rafaga de la maquina que dure lo
            # que tres medidas ya mueve la mediana. No la arregla —la rafaga
            # medida duraba mas que la ventana entera— pero baja la frecuencia.
            for _ in range(9):
                t0 = time.perf_counter()
                conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
                muestras.append((time.perf_counter() - t0) * 1000.0)
            p50 = float(np.median(muestras))
            medidas.append((k, p50, conjunto.pairs))
        # Ajuste `coste = suelo + marginal*clientes`, que es lo que el panel usó.
        ks = np.array([m[0] for m in medidas], dtype=np.float64)
        ms = np.array([m[1] for m in medidas], dtype=np.float64)
        marginal, suelo = np.polyfit(ks, ms, 1)
        predicho = marginal * ks + suelo
        peor_residuo = float(np.abs(predicho - ms).max() / ms.max())
        with capsys.disabled():
            print(
                f"\n47/barrido - terna (20.000 entidades, {NORMATIVE_DENSITY} ent/m2, "
                f"radio {NORMATIVE_RADIUS} m)\n"
                f"  estado termico: no controlado, portatil pasivo\n"
                + "\n".join(
                    f"  {k:>4} clientes: {p50:>8.3f} ms · {pares:>9,} pares · "
                    f"{p50 * 1000 / k:>7.1f} us/cliente"
                    for k, p50, pares in medidas
                )
                + f"\n  ajuste: {suelo:.3f} ms de suelo + {marginal * 1000:.1f} us/cliente\n"
                + f"  peor residuo del ajuste: {peor_residuo:.1%} "
                f"(informativo, NO es puerta: ver el comentario)\n"
                + "  el panel heredaba 45,6 us/cliente, que solo salen a radio 6"
            )
        # **Este barrido es una MEDICIÓN, no una puerta**, y llegar aquí costó
        # dos intentos fallidos que conviene dejar escritos.
        #
        # 1. La primera versión comparaba el coste POR CLIENTE entre los
        #    extremos y exigía < 3×. Estaba mal por construcción: el modelo es
        #    `suelo + marginal·k`, así que µs/cliente baja con k por pura
        #    aritmética —el suelo de 1,4 ms se reparte entre 10 o entre 500— y el
        #    cociente mide el suelo, no la linealidad. **Fallaba 3 de 7 corridas
        #    sobre el árbol limpio**; la revisión adversarial lo midió en 6 de 7.
        #
        # 2. La segunda ponía la puerta en el residuo del ajuste. El estadístico
        #    es el correcto, pero sobre esta máquina el residuo **lo domina el
        #    ruido de medida y no la no-linealidad**: medido en siete corridas
        #    seguidas, 4,6 % · 18,0 % · 18,6 % · 28,6 % · 36,6 % · 45,8 % ·
        #    51,0 %. Poner ahí un umbral es poner una puerta al ruido, que es
        #    exactamente lo que el panel de esta fase derribó en PRE-1.
        #
        # Lo que sí es estable con 25× de recorrido en clientes es la
        # **monotonía**: cuestan más 500 que 200, 200 que 50 y 50 que 10. Eso es
        # lo que se exige; el residuo se publica al lado para que quien lea el
        # techo de C7 sepa con cuánta confianza extrapolar.
        # ...y ni siquiera la monotonía **punto a punto** aguanta, que fue el
        # tercer intento: una ráfaga sostenida durante las muestras de un solo
        # punto la rompe. Medido: 200 clientes en 81,662 ms contra 500 en 51,486
        # —408 µs/cliente contra los 110 habituales— y la mediana de 9 muestras
        # no la absorbe porque la ráfaga dura más que la medida.
        #
        # Lo que sí aguanta es el recorrido entre los **extremos**, que son 50×
        # de diferencia en clientes: un punto malo en medio no lo voltea. Con
        # eso el test sigue cazando lo único que de verdad invalidaría el techo
        # de C7 —que el coste no crezca con los clientes— y deja de cazar el
        # ruido de la máquina, que no es un defecto del motor.
        totales = [p50 for _k, p50, _pares in medidas]
        recorrido = totales[-1] / totales[0]
        assert recorrido > 3.0, (
            f"de {self.CLIENTES[0]} a {self.CLIENTES[-1]} clientes el coste solo "
            f"crece {recorrido:.1f}×: o no depende de los clientes, o el barrido "
            f"está midiendo el suelo. Sin crecimiento, el techo de C7 no se puede "
            f"extrapolar de ninguna forma"
        )
        assert marginal > 0.0, "el coste tiene que crecer con los clientes"
        if not all(a < b for a, b in itertools.pairwise(totales)):
            with capsys.disabled():
                print(
                    "  AVISO: la serie no es monótona punto a punto — hubo una "
                    "ráfaga en alguna medida. El techo de C7 se extrapola con "
                    "menos confianza en esta corrida."
                )
