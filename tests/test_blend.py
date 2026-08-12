"""Banco del subsistema 40 de la Fase 12 — mezcla de clips por peso.

El criterio C7 de este banco **está reescrito por el panel de diseño**, y la
historia importa porque explica su forma. El enunciado original pedía que
`blend(A, A, w)` diera A bit a bit; medido, el **sabotaje** lo cumplía 200 de
200 veces —con `a = b` el lerp es exacto— y el **slerp correcto** fallaba 3 de
200, porque renormalizar en float32 mueve el último bit. El criterio premiaba al
roto y suspendía al bueno.

Lo que de verdad separa lerp de slerp es la **norma del resultado**, y de ahí
las dos partes: identidad dentro de 4 ULP —alcanzable— y norma ≥ 1 − 1e−6, que
es donde el sabotaje se cae.
"""

import math

import numpy as np
import pytest

from anim_fixtures import MUSLO_IZQ, dos_clips
from engine.anim import (
    blend_poses,
    lerp_many,
    quat_angle_between,
    sample_blended,
    slerp_many,
)


def ulp_diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distancia en ULP entre dos `float32`, **por patrón de bits**.

    No vale dividir por `np.spacing`: con el cálculo en float64 el ULP sale
    ~2e−16 y cualquier diferencia de float32 se lee como millones de ULP. La
    primera versión de este banco daba **536.870.912 ULP** para una diferencia
    de un bit, que es el aspecto que tiene una métrica mal montada.

    El formato IEEE es signo-magnitud, así que los negativos hay que reflejarlos
    antes de restar: sin eso, `−0.0` y `+0.0` salen a 2³¹ ULP de distancia.
    """
    ia = a.astype(np.float32).view(np.int32).astype(np.int64)
    ib = b.astype(np.float32).view(np.int32).astype(np.int64)
    ia = np.where(ia < 0, np.int64(-(2**31)) - ia, ia)
    ib = np.where(ib < 0, np.int64(-(2**31)) - ib, ib)
    return np.abs(ia - ib)


#: Suelo de resolución del ángulo entre cuaterniones `float32`, en radianes.
#: **No es una tolerancia elegida**: `arccos` tiene derivada infinita en 1, así
#: que el epsilon de float32 (1,19e−7) en el coseno ya son **9,77e−4 rad =
#: 0,056°** de ángulo entre dos cuaterniones idénticos. Pedir menos que esto es
#: pedir algo imposible, y la primera versión de este banco lo pedía: exigía
#: 1e−6 rad y fallaba con 4,7e−4 — que es ruido de la métrica, no de la mezcla.
ANGULO_MINIMO = 1.5e-3


def _cuaterniones_aleatorios(n: int, semilla: int = 11) -> np.ndarray:
    """`n` rotaciones uniformes. **No la pose de reposo**, que es lo que tapaba
    el problema: con identidades, cualquier mezcla rota da la respuesta buena."""
    rng = np.random.default_rng(semilla)
    q = rng.normal(size=(n, 4))
    return (q / np.linalg.norm(q, axis=1, keepdims=True)).astype(np.float32)


def _separados(n: int, grados_min: float, semilla: int = 5):
    """Pares de cuaterniones separados al menos `grados_min`."""
    rng = np.random.default_rng(semilla)
    a = np.tile(np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32), (n, 1))
    ang = np.radians(rng.uniform(grados_min, 180.0, n))
    eje = rng.normal(size=(n, 3))
    eje /= np.linalg.norm(eje, axis=1, keepdims=True)
    b = np.concatenate([eje * np.sin(ang / 2)[:, None], np.cos(ang / 2)[:, None]], axis=1)
    return a, b.astype(np.float32)


class TestC7:
    """**Criterio C7.** Mezclar un clip consigo mismo no lo altera."""

    PESOS = (0.0, 0.25, 1.0 / 3.0, 0.5, 0.75, 1.0)
    ULP = 4

    def test_a_mezclar_algo_consigo_mismo_lo_deja_igual(self, capsys) -> None:
        """Parte (a), sobre **cuaterniones aleatorios** y no sobre el reposo."""
        q = _cuaterniones_aleatorios(200)
        peor = 0
        for w in self.PESOS:
            d = ulp_diff(slerp_many(q, q, w), q)
            peor = max(peor, int(d.max()))
            assert int(d.max()) <= self.ULP, f"w={w}: {d.max()} ULP"
        with capsys.disabled():
            print(
                f"\nC7(a) - blend(A, A, w) sobre 200 cuaterniones aleatorios y "
                f"{len(self.PESOS)} pesos\n"
                f"  peor diferencia: {peor} ULP (umbral {self.ULP})"
            )

    def test_b_la_norma_se_conserva_a_noventa_grados(self, capsys) -> None:
        """Parte (b), **la que de verdad separa**. Un cuaternión de norma 0,7071
        no es una rotación: es una rotación con un encogimiento del 30 % dentro,
        y ese encogimiento se propaga a todos los huesos hijos."""
        a, b = _separados(50, 90.0)
        sep = np.degrees(quat_angle_between(a, b))
        assert sep.min() >= 90.0, f"el banco no separa 90°: mínimo {sep.min():.2f}°"
        peor_ok, peor_mal = 1.0, 1.0
        for w in (0.1, 0.3, 0.5, 0.7, 0.9):
            bueno = np.linalg.norm(slerp_many(a, b, w).astype(np.float64), axis=1)
            malo = np.linalg.norm(lerp_many(a, b, w).astype(np.float64), axis=1)
            peor_ok = min(peor_ok, float(bueno.min()))
            peor_mal = min(peor_mal, float(malo.min()))
            assert bueno.min() >= 1.0 - 1e-6, f"w={w}: norma {bueno.min():.9f}"
        with capsys.disabled():
            print(
                f"\nC7(b) - norma del cuaternion mezclado, poses separadas "
                f"{sep.min():.1f}-{sep.max():.1f} grados\n"
                f"  slerp: peor norma {peor_ok:.9f} (umbral 1 - 1e-6)\n"
                f"  SABOTAJE (por componente, sin renormalizar): {peor_mal:.6f}"
            )
        # Sin esto, el umbral de la parte (b) no arbitraría nada.
        assert peor_mal < 1.0 - 1e-6, "el sabotaje conserva la norma: C7(b) no separa"

    def test_c_la_mezcla_recorre_de_verdad_el_camino(self, capsys) -> None:
        """**Parte (c), y existe porque el criterio no la tenía.**

        C7 medía identidad (a) y norma (b), y la revisión adversarial demostró
        que las dos las pasa entera una mezcla que **ignora el segundo clip y el
        peso**: devolver `a` siempre da 0 ULP en (a) y norma 1 en (b).

        Lo que falta es exigir que la mezcla llegue a algún sitio: con `w = ½`,
        el resultado tiene que estar a la **mitad del ángulo** entre A y B, y los
        extremos tienen que dar A y B exactos.
        """
        a = _cuaterniones_aleatorios(200, semilla=21)
        b = _cuaterniones_aleatorios(200, semilla=22)
        total = quat_angle_between(a, b)
        # Solo pares con separación de verdad: con dos rotaciones casi iguales
        # «la mitad del camino» no distingue nada.
        util = total > math.radians(20.0)
        assert int(util.sum()) > 100, "el banco no genera pares bien separados"
        peor = 0.0
        for w in (0.25, 0.5, 0.75):
            medio = slerp_many(a, b, w)
            recorrido = quat_angle_between(a, medio)[util]
            esperado = total[util] * w
            peor = max(peor, float(np.abs(recorrido - esperado).max()))
        with capsys.disabled():
            print(
                f"\nC7(c) - la mezcla recorre el camino, {int(util.sum())} pares "
                f"separados >20 grados\n"
                f"  peor desviacion de la fraccion recorrida: "
                f"{math.degrees(peor):.4f} grados"
            )
        assert math.degrees(peor) < 0.5, f"{math.degrees(peor):.4f} grados"

    def test_una_mezcla_que_ignora_el_peso_falla_la_parte_c(self) -> None:
        """El sabotaje de la parte (c): devolver A siempre.

        Pasa (a) con 0 ULP y (b) con norma exacta, y aquí se cae — que es lo que
        convierte a C7 en un criterio y no en dos comprobaciones amables.
        """
        a = _cuaterniones_aleatorios(64, semilla=21)
        b = _cuaterniones_aleatorios(64, semilla=22)
        total = quat_angle_between(a, b)
        util = total > math.radians(20.0)
        # El «mezclador» roto: ignora `b` y `w`.
        recorrido = quat_angle_between(a, a)[util]
        esperado = total[util] * 0.5
        assert float(np.abs(recorrido - esperado).max()) > math.radians(0.5), (
            "el sabotaje pasaría la parte (c): no arbitraría"
        )

    def test_el_sabotaje_pasaria_la_parte_a(self) -> None:
        """**La razón de que C7 tenga dos partes**, y está medida aquí.

        Con `a = b` el lerp por componente es exacto, así que el sabotaje pasa
        la parte (a) con 0 ULP — mejor que el slerp correcto, que renormaliza.
        Un criterio con solo la parte (a) premiaría al roto.
        """
        q = _cuaterniones_aleatorios(200)
        for w in self.PESOS:
            assert int(ulp_diff(lerp_many(q, q, w), q).max()) <= self.ULP


class TestMezcla:
    """Lo que la mezcla tiene que cumplir además del criterio."""

    def test_los_extremos_son_exactos(self) -> None:
        """`w = 0` da A y `w = 1` da B, exactamente. Una transición que no cierre
        en sus extremos da un salto justo al terminar, cuando ya nadie mira."""
        a = _cuaterniones_aleatorios(64, semilla=3)
        b = _cuaterniones_aleatorios(64, semilla=4)
        assert int(ulp_diff(slerp_many(a, b, 0.0), a).max()) <= 4
        # En el otro extremo se compara por ángulo y no por ULP: `q` y `−q` son
        # la misma rotación, y el slerp devuelve la volteada cuando el producto
        # escalar era negativo — con ULP eso saldría como una diferencia enorme
        # siendo la misma pose.
        salida = slerp_many(a, b, 1.0)
        assert float(np.abs(quat_angle_between(salida, b)).max()) < ANGULO_MINIMO

    def test_toma_el_camino_corto(self) -> None:
        """Sin voltear el signo cuando el producto escalar es negativo, la
        interpolación se va por el camino largo: el hueso da la vuelta entera
        para llegar a un sitio que tenía al lado."""
        a = np.array([[0.0, 0.0, 0.0, 1.0]], dtype=np.float32)
        # 350°, o sea 10° por el camino corto en sentido contrario.
        ang = math.radians(350.0)
        b = np.array([[math.sin(ang / 2), 0.0, 0.0, math.cos(ang / 2)]], dtype=np.float32)
        medio = slerp_many(a, b, 0.5)
        recorrido = float(np.degrees(quat_angle_between(a, medio))[0])
        assert recorrido < 10.0, f"la mezcla recorrió {recorrido:.2f}°: fue por el camino largo"

    def test_el_peso_se_valida(self) -> None:
        skel, andar, correr = dos_clips()
        from engine.assets.skeleton import sample_clip

        pa, pb = sample_clip(andar, skel, 0.0), sample_clip(correr, skel, 0.0)
        for malo in (-0.1, 1.5):
            with pytest.raises(ValueError, match=r"\[0, 1\]"):
                blend_poses(pa, pb, malo)

    def test_las_formas_tienen_que_cuadrar(self) -> None:
        with pytest.raises(ValueError, match="formas distintas"):
            slerp_many(np.zeros((4, 4)), np.zeros((3, 4)), 0.5)

    def test_un_cuaternion_nulo_no_produce_nan(self) -> None:
        """Dividir por su norma daría NaN, y el NaN viaja hasta la matriz de
        hueso sin que nada lo pare: el personaje desaparece y el error se
        diagnostica tres subsistemas más allá."""
        cero = np.zeros((2, 4), dtype=np.float32)
        salida = slerp_many(cero, cero, 0.5)
        assert np.all(np.isfinite(salida))
        assert np.allclose(salida, [[0, 0, 0, 1], [0, 0, 0, 1]])


class TestMezclaPorFase:
    """`sample_blended`, que es por fase y no por tiempo."""

    def test_los_dos_clips_van_por_el_mismo_punto_de_su_ciclo(self) -> None:
        """A fase 0,25 los dos van por un cuarto de zancada aunque uno dure 1,0 s
        y el otro 0,6 s. Mezclar por tiempo absoluto los desincroniza, y eso es
        exactamente el patinaje que mide C8."""
        skel, andar, correr = dos_clips()
        from engine.assets.skeleton import sample_clip

        for fase in (0.0, 0.25, 0.5, 0.75):
            _, r_mezcla, _ = sample_blended(andar, correr, skel, phase=fase, w=0.0)
            _, r_andar, _ = sample_clip(andar, skel, fase * andar.duration)
            assert float(quat_angle_between(r_mezcla, r_andar).max()) < ANGULO_MINIMO

    def test_el_peso_recorre_de_un_clip_al_otro(self) -> None:
        skel, andar, correr = dos_clips()
        from engine.assets.skeleton import sample_clip

        fase = 0.3
        _, r_a, _ = sample_clip(andar, skel, fase * andar.duration)
        _, r_b, _ = sample_clip(correr, skel, fase * correr.duration)
        separacion = float(np.degrees(quat_angle_between(r_a, r_b))[MUSLO_IZQ])
        assert separacion > 5.0, f"los clips solo se separan {separacion:.2f}°: nada que mezclar"
        anterior = 0.0
        for w in (0.0, 0.25, 0.5, 0.75, 1.0):
            _, r, _ = sample_blended(andar, correr, skel, phase=fase, w=w)
            recorrido = float(np.degrees(quat_angle_between(r_a, r))[MUSLO_IZQ])
            assert recorrido >= anterior - 1e-6, "la mezcla no avanza de forma monótona"
            anterior = recorrido
        assert anterior == pytest.approx(separacion, abs=1e-3)

    def test_el_desfase_desplaza_solo_al_segundo(self) -> None:
        """`phase_offset` es lo que 41 usará para alinear contactos. Un desfase
        de medio ciclo tiene que dar la misma pose que pedir la fase opuesta."""
        skel, andar, correr = dos_clips()
        a = sample_blended(andar, correr, skel, phase=0.2, w=1.0, phase_offset=0.5)
        b = sample_blended(andar, correr, skel, phase=0.7, w=1.0)
        assert float(quat_angle_between(a[1], b[1]).max()) < ANGULO_MINIMO

    def test_la_fase_cicla(self) -> None:
        skel, andar, correr = dos_clips()
        a = sample_blended(andar, correr, skel, phase=0.3, w=0.5)
        b = sample_blended(andar, correr, skel, phase=2.3, w=0.5)
        assert float(quat_angle_between(a[1], b[1]).max()) < ANGULO_MINIMO
