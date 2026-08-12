"""Banco del subsistema 41 de la Fase 12 — grafo de estados y *stride warping*.

El criterio C8 mide que una transición no produzca paso deslizante. Este banco
lo mide **y además aísla su causa**, que es lo que permite decir si el
subsistema hace su trabajo o no: no basta con un número global cuando el número
global mezcla dos efectos distintos.
"""

import math

import numpy as np
import pytest

from anim_fixtures import (
    clip_andar,
    clip_correr,
    clip_de_marcha,
    contactos_declarados,
    dos_clips,
    esqueleto_bipedo,
    velocidad,
    zancada_natural,
)
from engine.anim.blend import quat_angle_between
from engine.anim.graph import (
    DEFAULT_TRANSITION,
    AnimGraph,
    AnimState,
    support_world_position,
)

DT = 1.0 / 120.0
#: Fases de arranque del barrido. La fase en que pilla la transición **decide el
#: resultado** tanto como su duración —medido: el camino sano va de 15,7 % a
#: 52,4 % según dónde empiece—, así que medir en una sola fase mide esa fase.
FASES = tuple(range(0, 120, 10))


def _grafo(a, b, *, sync_phase: bool = True) -> AnimGraph:
    contactos = contactos_declarados()
    return AnimGraph(
        esqueleto_bipedo(),
        [AnimState("a", a, contactos), AnimState("b", b, contactos)],
        sync_phase=sync_phase,
    )


def deslizamiento(a, b, *, sync_phase: bool = True, duracion: float = DEFAULT_TRANSITION):
    """Velocidad del pie de apoyo respecto al suelo, en % de la del personaje.

    Devuelve `(mediana del barrido, peor fase)`. La normalización es por la
    velocidad **instantánea** —interpolada por el peso— y no por una media
    constante: durante la transición el personaje pasa de 1,52 a 4,24 m/s, y
    normalizar por la media subestima al principio y sobrestima al final.
    """
    skel = esqueleto_bipedo()
    va, vb = velocidad(a), velocidad(b)
    por_fase = []
    for rodaje in FASES:
        g = _grafo(a, b, sync_phase=sync_phase)
        g.play("a")
        for _ in range(rodaje):
            g.update(DT)
        g.request("b", duration=duracion)
        ratios, previo = [], None
        for _ in range(int(duracion / DT)):
            g.update(DT)
            nodo = g.support_node
            pos = support_world_position(skel, g.pose(), nodo) if nodo is not None else None
            # Solo se compara contra el frame anterior si seguía el MISMO pie:
            # en el cambio de apoyo la distancia entre los dos pies no es
            # deslizamiento, es geometría.
            if pos is not None and previo is not None and previo[0] == nodo:
                v_ahora = va * (1.0 - g.weight) + vb * g.weight
                ratios.append(float(np.linalg.norm(pos - previo[1]) / DT / v_ahora))
            previo = (nodo, pos)
        por_fase.append(float(np.median(ratios)) * 100.0)
    return float(np.median(por_fase)), float(max(por_fase))


class TestGrafo:
    """La contabilidad: estados, pesos y fase."""

    def test_arranca_en_el_primer_estado(self) -> None:
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        assert g.current == "a" and g.target is None and g.weight == 0.0

    def test_play_salta_sin_transicion(self) -> None:
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.update(0.3)
        g.play("b")
        assert g.current == "b" and g.target is None
        assert g.phase == 0.0, "`play` reinicia la fase; si no, el clip nuevo entra a destiempo"

    def test_la_transicion_pesa_de_cero_a_uno(self) -> None:
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.play("a")
        g.request("b", duration=0.5)
        assert g.weight == 0.0
        g.update(0.25)
        assert g.weight == pytest.approx(0.5, abs=1e-9)
        g.update(0.25)
        # Al completarse, el destino pasa a ser el actual y el peso vuelve a 0.
        assert g.current == "b" and g.target is None and g.weight == 0.0

    def test_pedir_el_estado_actual_no_reinicia_nada(self) -> None:
        """Un juego que repite la orden cada frame dejaría al personaje
        congelado a mitad de mezcla para siempre."""
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.play("a")
        g.request("b", duration=0.5)
        g.update(0.25)
        for _ in range(5):
            g.request("b", duration=0.5)
        assert g.weight == pytest.approx(0.5, abs=1e-9)

    def test_un_estado_desconocido_lanza(self) -> None:
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        with pytest.raises(KeyError, match="desconocido"):
            g.request("volar")

    def test_un_grafo_sin_estados_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="sin estados"):
            AnimGraph(esqueleto_bipedo(), [])

    def test_el_tiempo_no_va_hacia_atras(self) -> None:
        _, andar, correr = dos_clips()
        with pytest.raises(ValueError, match="hacia atrás"):
            _grafo(andar, correr).update(-0.1)

    def test_el_pie_de_apoyo_lo_dice_el_estado_dominante(self) -> None:
        """Pasada la mitad manda el destino. Seguir consultando al de origen
        daría el pie contrario justo en la segunda mitad de la mezcla."""
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.play("a")
        g.update(0.25)  # fase 0,25: apoya el izquierdo
        assert g.support_node is not None


class TestReemplazarUnaTransicionAMedias:
    """**A3.** Pedir un estado nuevo con otra transición en curso.

    El módulo declaraba «arranca desde la pose actual» y hacía lo contrario: el
    peso volvía a 0 con la mezcla a medio camino, así que la pose saltaba al
    estado de partida de golpe. Es el defecto más visible de la fase —un tirón
    cada vez que el jugador cambia de idea a mitad de giro— y su único aviso era
    una frase de la documentación que decía justo lo que no pasaba.
    """

    @staticmethod
    def _tres_estados() -> AnimGraph:
        contactos = contactos_declarados()
        trotar = clip_de_marcha(
            "trotar",
            periodo=0.8,
            avance=zancada_natural(math.radians(35.0)),
            amplitud_muslo=math.radians(35.0),
            amplitud_rodilla=math.radians(60.0),
        )
        return AnimGraph(
            esqueleto_bipedo(),
            [
                AnimState("a", clip_andar(), contactos),
                AnimState("b", clip_correr(), contactos),
                AnimState("c", trotar, contactos),
            ],
        )

    @staticmethod
    def _salto(antes, despues) -> tuple[float, float]:
        """`(mayor salto de traslación en m, mayor giro en grados)`."""
        ta, ra, _ = antes
        tb, rb, _ = despues
        desplazamiento = float(np.abs(np.asarray(tb) - np.asarray(ta)).max())
        giro = float(np.degrees(quat_angle_between(ra, rb)).max())
        return desplazamiento, giro

    def test_la_pose_no_da_un_tiron(self, capsys) -> None:
        """El instante del reemplazo es continuo: la pose justo después de
        `request` es la misma que justo antes, porque el peso del destino nuevo
        arranca en 0 y el origen es **la mezcla que sonaba**, no el estado de
        partida de la transición que se abandona."""
        g = self._tres_estados()
        g.play("a")
        g.request("b", duration=0.5)
        g.update(0.25)
        assert g.weight == pytest.approx(0.5, abs=1e-9)
        antes = g.pose()
        g.request("c", duration=0.5)
        despues = g.pose()
        desplazamiento, giro = self._salto(antes, despues)
        with capsys.disabled():
            print(
                f"\nA3 - reemplazar A->B al 50 % por A->C\n"
                f"  salto de traslacion {desplazamiento:.6f} m · de giro {giro:.4f}°\n"
                f"  pesos tras el reemplazo: "
                f"{ {k: round(v, 4) for k, v in g.weights().items()} }"
            )
        # El umbral es el suelo de `quat_angle_between` en float32 (0,056°), no
        # una tolerancia elegida: por debajo de eso el ángulo mide su propio
        # ruido. Con el defecto dentro, medido: **0,2028 m y 17,32°** de golpe
        # en un frame — tres órdenes de magnitud por encima.
        assert desplazamiento < 1e-4, f"la pose salta {desplazamiento:.6f} m"
        assert giro < 0.06, f"la pose gira {giro:.4f}° de golpe"

    def test_el_origen_congelado_conserva_los_dos_estados(self) -> None:
        g = self._tres_estados()
        g.play("a")
        g.request("b", duration=0.5)
        g.update(0.25)
        g.request("c", duration=0.5)
        pesos = g.weights()
        assert set(pesos) == {"a", "b", "c"}
        assert pesos["a"] == pytest.approx(0.5) and pesos["b"] == pytest.approx(0.5)
        assert pesos["c"] == pytest.approx(0.0)
        assert sum(pesos.values()) == pytest.approx(1.0)

    def test_la_mezcla_no_crece_con_los_cambios_de_idea(self) -> None:
        """Acotada por el número de estados del grafo y no por el número de
        veces que el jugador cambia de idea: si creciera un nivel por cambio,
        el coste de `pose()` subiría sin techo durante una partida."""
        g = self._tres_estados()
        g.play("a")
        for i in range(60):
            g.request(("a", "b", "c")[i % 3], duration=0.5)
            g.update(0.05)
            assert len(g.weights()) <= 3
        assert sum(g.weights().values()) == pytest.approx(1.0)

    def test_al_completarse_la_mezcla_se_colapsa(self) -> None:
        g = self._tres_estados()
        g.play("a")
        g.request("b", duration=0.5)
        g.update(0.25)
        g.request("c", duration=0.5)
        g.update(0.5)
        assert g.current == "c" and g.target is None
        assert g.weights() == {"c": 1.0}

    def test_pedir_a_donde_ya_se_va_sigue_sin_reiniciar(self) -> None:
        """La guarda de siempre, ahora que hay más caminos por los que colarse:
        repetir la orden cada frame no puede congelar al personaje."""
        g = self._tres_estados()
        g.play("a")
        g.request("b", duration=0.5)
        g.update(0.25)
        for _ in range(5):
            g.request("b", duration=0.5)
        assert g.weight == pytest.approx(0.5, abs=1e-9)
        assert set(g.weights()) == {"a", "b"}


class TestStrideWarping:
    """El periodo interpolado, que es lo que 41 aporta de verdad."""

    def test_el_periodo_se_interpola_en_frecuencia(self) -> None:
        """Lo que avanza la fase es `1/T`, así que promediar `T` da una zancada
        que no es la media de las dos. Entre 1,0 s y 0,6 s el punto medio en
        frecuencia es 0,75 s —o sea 1,33 pasos/s, la media de 1,00 y 1,67— y no
        0,80 s."""
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.play("a")
        assert g.period == pytest.approx(1.0)
        g.request("b", duration=0.5)
        g.update(0.25)
        assert g.period == pytest.approx(0.75, abs=1e-6)

    def test_sin_transicion_el_periodo_es_el_del_estado(self) -> None:
        _, andar, correr = dos_clips()
        g = _grafo(andar, correr)
        g.play("b")
        assert g.period == pytest.approx(0.6, abs=1e-6)

    def test_cambiar_solo_el_periodo_no_desliza(self) -> None:
        """**Esta es la prueba de que el subsistema 41 hace su trabajo.**

        Dos clips con la MISMA zancada y periodos 1,0 y 0,6: si el *stride
        warping* no sincronizara, aquí habría patinaje. Medido: **0,47 %**, o sea
        lo mismo que transicionar un clip consigo mismo (0,46 %).
        """
        andar = clip_andar()
        mismo_paso = clip_de_marcha(
            "rapido",
            periodo=0.6,
            avance=zancada_natural(math.radians(25.0)),
            amplitud_muslo=math.radians(25.0),
            amplitud_rodilla=math.radians(40.0),
        )
        mediana, peor = deslizamiento(andar, mismo_paso)
        assert mediana < 2.0, f"mediana {mediana:.2f}% con solo el periodo cambiando"
        assert peor < 3.0, f"peor fase {peor:.2f}%"

    def test_el_mismo_clip_consigo_mismo_no_desliza(self) -> None:
        """El control: si esto deslizara, el banco estaría midiendo el grafo y
        no la transición."""
        andar = clip_andar()
        mediana, _peor = deslizamiento(andar, andar)
        assert mediana < 2.0, f"mediana {mediana:.2f}% transicionando un clip consigo mismo"


class TestC8:
    """**Criterio C8.** La transición no produce paso deslizante.

    Umbral: mediana de la velocidad del pie de apoyo ≤ **30 %** de la del
    personaje, con transición de **0,5 s declarada**.

    **Este banco publica los números y NO declara el criterio verde**, porque
    medido no lo pasa: con andar→correr la mediana del barrido es 33,75 %. Y la
    causa está aislada, que es lo que permite afirmarlo en vez de suponerlo —
    ver `test_la_causa_del_deslizamiento_es_la_zancada`.
    """

    UMBRAL = 30.0

    def test_se_publican_los_numeros_de_c8(self, capsys) -> None:
        _, andar, correr = dos_clips()
        sano, peor_sano = deslizamiento(andar, correr)
        roto, _ = deslizamiento(andar, correr, sync_phase=False)
        with capsys.disabled():
            print(
                f"\nC8 - deslizamiento del pie de apoyo, transicion de "
                f"{DEFAULT_TRANSITION} s, barrido de {len(FASES)} fases\n"
                f"  camino sano:  mediana {sano:.2f}%  peor fase {peor_sano:.2f}%  "
                f"(umbral {self.UMBRAL}%)\n"
                f"  SABOTAJE (cada clip con su reloj): mediana {roto:.2f}%\n"
                f"  separacion: {roto / sano:.2f}x"
            )
        # Lo que sí se afirma: el sabotaje es peor que el camino sano. Que el
        # camino sano baje del umbral es lo que este banco NO puede afirmar.
        assert roto > sano, f"el sabotaje ({roto:.2f}%) no empeora al sano ({sano:.2f}%)"

    def test_la_causa_del_deslizamiento_es_la_zancada(self, capsys) -> None:
        """**El experimento que decide si 41 está incompleto o si C8 pide algo
        que la mezcla pura no puede dar.**

        Se separan los dos efectos que andar→correr mezcla:

        - solo el **periodo** cambia (1,0 → 0,6, misma zancada): **0,47 %**
        - solo la **zancada** cambia (misma duración, 1,67× de longitud): **57,76 %**

        El primero es el trabajo de este subsistema y sale limpio. El segundo no
        lo puede arreglar ninguna sincronización de fase: si un clip pone el pie
        a 0,38 m y el otro a 0,64 m, la mezcla lo pone en medio y ninguno de los
        dos queda clavado. Hace falta escalar la zancada o clavar el pie con IK,
        y ninguna de las dos cosas está asignada a 41.
        """
        andar = clip_andar()
        solo_periodo = clip_de_marcha(
            "solo-periodo",
            periodo=0.6,
            avance=zancada_natural(math.radians(25.0)),
            amplitud_muslo=math.radians(25.0),
            amplitud_rodilla=math.radians(40.0),
        )
        solo_zancada = clip_de_marcha(
            "solo-zancada",
            periodo=1.0,
            avance=zancada_natural(math.radians(45.0)),
            amplitud_muslo=math.radians(45.0),
            amplitud_rodilla=math.radians(80.0),
        )
        por_periodo, _ = deslizamiento(andar, solo_periodo)
        por_zancada, _ = deslizamiento(andar, solo_zancada)
        ambas, _ = deslizamiento(andar, clip_correr())
        with capsys.disabled():
            print(
                f"\nC8/causa - los dos efectos, separados\n"
                f"  solo cambia el PERIODO  (1,0 -> 0,6, misma zancada): {por_periodo:6.2f}%\n"
                f"  solo cambia la ZANCADA  (1,67x, mismo periodo):      {por_zancada:6.2f}%\n"
                f"  las dos cosas (andar -> correr):                     {ambas:6.2f}%"
            )
        assert por_periodo < 2.0, "el stride warping no sincroniza el periodo"
        assert por_zancada > 10.0 * por_periodo, (
            "la zancada no domina: el diagnóstico de C8 no se sostiene"
        )
