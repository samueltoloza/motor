"""Banco del subsistema 40b de la Fase 12 — contacto y fase.

Lo que 40b tiene que garantizar es que C8 sea **ejecutable**: que en cualquier
fase de cualquiera de los dos clips haya un pie de apoyo identificable, y que
las fases de los dos clips se puedan alinear pese a durar distinto. Todo esto es
L2 puro, así que corre sin GPU y el CI por defecto lo ejecuta entero.
"""

import numpy as np
import pytest

from anim_fixtures import PIE_DER, PIE_IZQ, contactos_declarados, dos_clips
from engine.anim import (
    ClipContacts,
    ContactInterval,
    detect_contacts,
    node_heights,
    phase_of,
)


class TestIntervalo:
    """La aritmética de un intervalo de fase, incluida la vuelta al ciclo."""

    def test_un_intervalo_normal(self) -> None:
        iv = ContactInterval(node=8, start=0.2, end=0.6)
        assert not iv.wraps
        assert iv.length == pytest.approx(0.4)
        assert iv.center == pytest.approx(0.4)
        assert iv.contains(0.2) and iv.contains(0.59)
        assert not iv.contains(0.6) and not iv.contains(0.1)

    def test_un_intervalo_que_da_la_vuelta(self) -> None:
        """El caso normal del pie que pisa antes de acabar el ciclo y sigue
        apoyado después de empezar el siguiente. Partirlo en dos perdería que es
        un solo apoyo, y `support_at` tendría que volver a unirlos."""
        iv = ContactInterval(node=9, start=0.8, end=0.3)
        assert iv.wraps
        assert iv.length == pytest.approx(0.5)
        assert iv.center == pytest.approx(0.05)
        assert iv.contains(0.9) and iv.contains(0.0) and iv.contains(0.29)
        assert not iv.contains(0.5)

    def test_contains_cicla(self) -> None:
        iv = ContactInterval(node=8, start=0.2, end=0.6)
        assert iv.contains(1.3) and iv.contains(-0.6)

    @pytest.mark.parametrize("mala", [1.0, -0.1, 2.5])
    def test_la_fase_se_valida(self, mala: float) -> None:
        with pytest.raises(ValueError, match=r"\[0, 1\)"):
            ContactInterval(node=0, start=mala, end=0.5)


class TestAnotacion:
    """`ClipContacts`, sobre la declaración del banco de 40c."""

    def test_siempre_hay_un_pie_de_apoyo(self) -> None:
        """**Es la condición que hace ejecutable a C8.** Con `duty < 1` hay
        fases en que `support_at` devuelve `None`, y ahí el criterio no tiene
        pie que seguir: mediría el deslizamiento de nada."""
        c = contactos_declarados()
        assert c.duty == pytest.approx(1.0)
        for f in np.linspace(0.0, 1.0, 97, endpoint=False):
            assert c.support_at(float(f)) is not None, f"fase {f} sin apoyo"

    def test_los_pies_se_alternan(self) -> None:
        c = contactos_declarados()
        assert c.support_at(0.0) == PIE_IZQ
        assert c.support_at(0.25) == PIE_IZQ
        assert c.support_at(0.5) == PIE_DER
        assert c.support_at(0.75) == PIE_DER
        assert c.nodes() == (PIE_IZQ, PIE_DER)

    def test_con_dos_apoyos_gana_el_que_lleva_mas_tiempo(self) -> None:
        """El doble apoyo de la marcha. Sin una regla, `support_at` devolvería
        el primero de la lista y el pie seguido saltaría a mitad de la medición
        de C8 — un salto que se leería como deslizamiento."""
        c = ClipContacts(
            (
                ContactInterval(node=8, start=0.0, end=0.6),
                ContactInterval(node=9, start=0.5, end=0.9),
            )
        )
        # En 0,55 el 8 lleva 0,55 apoyado y el 9 solo 0,05.
        assert c.support_at(0.55) == 8
        # En 0,7 el 8 ya despegó.
        assert c.support_at(0.7) == 9

    def test_sin_intervalos_no_hay_apoyo_ni_duty(self) -> None:
        vacio = ClipContacts()
        assert vacio.duty == 0.0
        assert vacio.support_at(0.5) is None

    def test_interval_at_encuentra_el_del_nodo(self) -> None:
        c = contactos_declarados()
        assert c.interval_at(0.25, PIE_IZQ) is not None
        assert c.interval_at(0.25, PIE_DER) is None


class TestFase:
    def test_la_fase_normaliza_y_cicla(self) -> None:
        _, andar, correr = dos_clips()
        assert phase_of(andar, 0.0) == pytest.approx(0.0)
        assert phase_of(andar, 0.25) == pytest.approx(0.25)
        assert phase_of(andar, 1.0) == pytest.approx(0.0)
        assert phase_of(andar, 2.5) == pytest.approx(0.5)
        # El mismo tiempo da fases distintas en clips de periodos distintos:
        # **por eso 41 sincroniza fases y no tiempos.**
        assert phase_of(correr, 0.3) == pytest.approx(0.5)
        assert phase_of(andar, 0.3) == pytest.approx(0.3)

    def test_un_clip_sin_duracion_se_rechaza(self) -> None:
        from engine.assets.skeleton import AnimationClip

        with pytest.raises(ValueError, match="no tiene ciclo"):
            phase_of(AnimationClip(name="vacio"), 0.0)


class TestAlineacionDeFases:
    """`phase_offset_to`, que es lo que 41 usará para el *stride warping*."""

    def test_dos_clips_ya_alineados_no_necesitan_desfase(self) -> None:
        """Los dos clips del banco comparten parametrización de fase, así que su
        desfase es cero. Es la comprobación de que el par sirve: si no lo
        estuvieran, 41 arrancaría corrigiendo un error del banco."""
        c = contactos_declarados()
        assert c.phase_offset_to(c, PIE_IZQ) == pytest.approx(0.0)

    def test_un_clip_desfasado_se_detecta(self) -> None:
        a = ClipContacts((ContactInterval(node=8, start=0.0, end=0.5),))
        b = ClipContacts((ContactInterval(node=8, start=0.25, end=0.75),))
        assert a.phase_offset_to(b, 8) == pytest.approx(0.75)
        assert b.phase_offset_to(a, 8) == pytest.approx(0.25)

    def test_un_nodo_sin_anotar_en_los_dos_lanza(self) -> None:
        """Devolver 0 sería peor que fallar: 41 creería que ya están alineados."""
        a = contactos_declarados()
        b = ClipContacts((ContactInterval(node=PIE_IZQ, start=0.0, end=0.5),))
        with pytest.raises(ValueError, match="no está anotado"):
            a.phase_offset_to(b, PIE_DER)


class TestDeteccion:
    """La inferencia para clips sin anotar, validada contra la declaración."""

    def test_el_apoyo_es_el_tramo_de_altura_constante(self) -> None:
        """La compensación de cadera del banco clava el pie de apoyo, así que su
        altura durante el apoyo es **exactamente** la de reposo."""
        skel, andar, _ = dos_clips()
        h = node_heights(andar, skel, PIE_IZQ, samples=120)
        apoyo = h[:60]  # la primera media vuelta, por construcción de 40c
        assert float(apoyo.max() - apoyo.min()) < 1e-3, (
            f"el pie de apoyo se mueve {apoyo.max() - apoyo.min():.5f} m"
        )
        assert float(apoyo.mean()) == pytest.approx(0.05, abs=1e-3)

    @pytest.mark.parametrize("cual", [0, 1])
    def test_la_deteccion_coincide_con_la_declaracion(self, cual: int) -> None:
        """El pie detectado tiene que ser el declarado en el centro de cada apoyo.

        **Sin la condición de velocidad esto fallaba**: el mínimo global de
        altura cae en el vuelo (0,0175) y no en el apoyo (0,0500), porque al
        despegar el talón la punta baja un instante por debajo. Un detector que
        mirase solo la altura daba centros en 0,929 y 0,429 en vez de 0,25 y
        0,75 — el pie contrario.
        """
        skel, *clips = dos_clips()
        detectado = detect_contacts(clips[cual], skel, (PIE_IZQ, PIE_DER))
        declarado = contactos_declarados()
        assert detectado.duty == pytest.approx(1.0), detectado.duty
        for fase in (0.2, 0.25, 0.3, 0.7, 0.75, 0.8):
            assert detectado.support_at(fase) == declarado.support_at(fase), (
                f"fase {fase}: detectado {detectado.support_at(fase)}, "
                f"declarado {declarado.support_at(fase)}"
            )

    def test_un_nodo_que_no_se_mueve_no_se_anota(self) -> None:
        """Anotarlo como «siempre en contacto» sería inventarse el dato: la
        cabeza pasaría por pie de apoyo y C8 seguiría un hueso que no pisa."""
        skel, _andar, _ = dos_clips()
        # Un clip que deja el pie donde está: sin amplitud vertical no hay forma
        # de distinguir apoyo de vuelo, y lo honesto es no anotar nada.
        from engine.assets.skeleton import AnimationClip, Channel

        quieto = AnimationClip(
            name="quieto",
            channels=(
                Channel(
                    node=PIE_IZQ,
                    path="translation",
                    times=np.array([0.0, 1.0], dtype=np.float32),
                    values=np.zeros((2, 3), dtype=np.float32),
                ),
            ),
        )
        assert detect_contacts(quieto, skel, (PIE_IZQ,)).intervals == ()

    def test_el_margen_se_valida(self) -> None:
        skel, andar, _ = dos_clips()
        with pytest.raises(ValueError, match="margin"):
            detect_contacts(andar, skel, (PIE_IZQ,), margin=1.5)
