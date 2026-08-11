"""El banco de dos clips (subsistema 40c), verificado.

Un banco sin verificar puede mentir, y este en concreto tiene cuatro propiedades
de las que dependen los criterios C7, C8 y C9 enteros. Si los dos clips
resultaran tener el mismo periodo, o la raíz no desplazara, los criterios de U2
seguirían en verde midiendo otra cosa — que es exactamente el modo de fallo que
este proyecto ya ha pagado varias veces.
"""

import math

import numpy as np
import pytest

from anim_fixtures import (
    LLAVES,
    MUSLO_DER,
    MUSLO_IZQ,
    PIE_DER,
    PIE_IZQ,
    RODILLA_DER,
    RODILLA_IZQ,
    ROOT,
    clip_andar,
    clip_correr,
    dos_clips,
    esqueleto_bipedo,
    velocidad,
    zancada_natural,
)
from engine.assets.skeleton import global_poses, sample_clip


class TestEsqueleto:
    def test_esta_en_orden_topologico(self) -> None:
        """`parents[i] < i` para todo nodo. Perderlo no lanza: produce huesos
        compuestos con la matriz del frame anterior, o sea un hueso que se
        arrastra por detrás del resto."""
        skel = esqueleto_bipedo()
        for i, p in enumerate(skel.parents):
            assert p < i, f"nodo {i} ({skel.names[i]}) tiene padre {p}"

    def test_los_niveles_se_derivan_solos(self) -> None:
        skel = esqueleto_bipedo()
        assert skel.levels, "sin niveles, `global_poses` compone todo como un solo tramo"
        assert sum(fin - ini for ini, fin in skel.levels) == len(skel.names)

    def test_en_reposo_los_pies_llegan_al_suelo(self) -> None:
        """La cadera está a 0,95 y cada segmento mide 0,45: el pie cae en y≈0,05.

        No es decorativo. C8 mide el deslizamiento del pie **de apoyo**, y para
        saber cuál apoya hay que poder comparar alturas de pie.
        """
        skel = esqueleto_bipedo()
        g = global_poses(skel)
        for pie in (PIE_IZQ, PIE_DER):
            assert abs(float(g[pie][3, 1]) - 0.05) < 1e-5, g[pie][3, 1]

    def test_las_dos_piernas_son_simetricas(self) -> None:
        """En reposo, izquierda y derecha solo se distinguen en x."""
        g = global_poses(esqueleto_bipedo())
        izq, der = g[PIE_IZQ][3, :3], g[PIE_DER][3, :3]
        assert abs(izq[0] + der[0]) < 1e-6, (izq, der)
        assert abs(izq[1] - der[1]) < 1e-6 and abs(izq[2] - der[2]) < 1e-6


class TestLosDosClips:
    """Las cuatro propiedades por las que 40c existe."""

    def test_las_zancadas_duran_distinto(self) -> None:
        """**Propiedad 1.** Sin periodos distintos, el *stride warping* del
        subsistema 41 no tiene nada que sincronizar: dos clips del mismo periodo
        se mezclan bien aunque el código que ajusta la fase no exista."""
        a, c = clip_andar(), clip_correr()
        assert a.duration == pytest.approx(1.0)
        assert c.duration == pytest.approx(0.6)
        assert a.duration / c.duration > 1.5, "los periodos casi coinciden"

    def test_la_raiz_desplaza_y_a_velocidades_distintas(self) -> None:
        """**Propiedad 2.** C8 mide deslizamiento del pie, y un pie solo desliza
        si el personaje avanza.

        Las velocidades **se derivan de la pierna**, no se declaran: el avance
        que clava el pie es `4·L·sin(θ)`. Con los 1,4 y 3,0 m puestos a ojo que
        tenía antes este banco, los clips patinaban **48,3 %** y **36,6 %** de
        su propia velocidad *sin ninguna transición*, y C8 —que pide ≤ 30 %— lo
        suspendían ellos solos antes de empezar a medir.
        """
        a, c = clip_andar(), clip_correr()
        va, vc = velocidad(a), velocidad(c)
        assert va == pytest.approx(zancada_natural(math.radians(25.0)) / 1.0, abs=1e-3), va
        assert vc == pytest.approx(zancada_natural(math.radians(45.0)) / 0.6, abs=1e-3), vc
        assert vc > 2.5 * va, f"andar {va:.2f} m/s contra correr {vc:.2f} m/s"

    def test_los_dos_animan_exactamente_los_mismos_canales(self) -> None:
        """**Propiedad 3.** Si uno animara la rodilla y el otro no, mezclarlos
        compararía un hueso animado con uno en reposo, y lo que se midiera sería
        esa diferencia y no la de la mezcla."""
        a, c = clip_andar(), clip_correr()
        firma = lambda clip: sorted((ch.node, ch.path) for ch in clip.channels)  # noqa: E731
        assert firma(a) == firma(c)

    def test_hay_mas_de_un_canal_y_mas_de_un_nivel(self) -> None:
        """**Propiedad 4.** El clip que había antes tenía UN canal; con uno solo
        un error de composición padre-hijo no tiene dónde verse."""
        skel = esqueleto_bipedo()
        clip = clip_andar()
        assert len(clip.channels) >= 5
        profundidades = set()
        for ch in clip.channels:
            d, nodo = 0, ch.node
            while skel.parents[nodo] >= 0:
                nodo = int(skel.parents[nodo])
                d += 1
            profundidades.add(d)
        assert len(profundidades) >= 3, f"todos los canales al mismo nivel: {profundidades}"

    def test_las_piernas_van_en_oposicion_de_fase(self) -> None:
        """Sin oposición no hay «pie adelantado» en ningún instante, y por tanto
        no hay pie de apoyo que C8 pueda seguir."""
        skel, andar, _ = dos_clips()
        adelantado = []
        for t in np.linspace(0.0, 1.0, 9)[:-1]:
            _, r, _ = sample_clip(andar, skel, float(t))
            g = global_poses(skel, r=r)
            adelantado.append(float(g[PIE_IZQ][3, 2]) < float(g[PIE_DER][3, 2]))
        assert True in adelantado and False in adelantado, (
            "el mismo pie va delante todo el ciclo: las piernas no se alternan"
        )

    def test_las_rodillas_solo_flexionan_hacia_atras(self) -> None:
        """Una rodilla que se dobla hacia delante es un error de signo, y sobre
        una silueta pequeña no se ve — pero rompe el contacto del pie."""
        skel, andar, _ = dos_clips()
        peor = 0.0
        for t in np.linspace(0.0, 1.0, 17):
            _, r, _ = sample_clip(andar, skel, float(t))
            for rodilla in (RODILLA_IZQ, RODILLA_DER):
                # El signo de la componente x del cuaternión da el sentido del
                # giro en torno a X; positivo sería flexionar hacia delante.
                peor = max(peor, float(r[rodilla][0]))
        assert peor < 1e-6, f"alguna rodilla flexiona hacia delante ({peor})"

    @pytest.mark.parametrize("nombre", ["andar", "correr"])
    def test_el_ciclo_cierra(self, nombre: str) -> None:
        """La pose del final del ciclo tiene que ser la del principio, **salvo
        el avance de la raíz**. Si no cierra, repetir el clip da un tirón cada
        vuelta que se diagnostica como un fallo de la mezcla."""
        skel = esqueleto_bipedo()
        clip = clip_andar() if nombre == "andar" else clip_correr()
        _, r0, _ = sample_clip(clip, skel, 0.0)
        _, r1, _ = sample_clip(clip, skel, clip.duration)
        # `q` y `−q` son la misma rotación: se compara el valor absoluto del
        # producto escalar, no las componentes.
        for nodo in (MUSLO_IZQ, MUSLO_DER, RODILLA_IZQ, RODILLA_DER):
            cos = abs(float(np.dot(r0[nodo], r1[nodo])))
            assert cos > 1.0 - 1e-6, f"{skel.names[nodo]} no cierra el ciclo (cos {cos})"

    @pytest.mark.parametrize("nombre", ["andar", "correr"])
    def test_la_raiz_avanza_de_forma_monotona(self, nombre: str) -> None:
        """Hacia −Z, que es «delante» en el convenio del motor. Un avance que
        retrocede a ratos daría un deslizamiento de pie que no es del blending
        sino del propio clip."""
        clip = clip_andar() if nombre == "andar" else clip_correr()
        canal = next(c for c in clip.channels if c.node == ROOT and c.path == "translation")
        z = canal.values[:, 2]
        assert np.all(np.diff(z) < 0), "la raíz no avanza siempre hacia delante"
        assert float(z[-1]) < 0.0

    def test_el_muestreo_no_linealiza_de_mas(self) -> None:
        """El banco usa interpolación LINEAR sobre sinusoides, así que el propio
        muestreo mete error. Se acota aquí para que nadie lo confunda luego con
        el de la mezcla: el error vale `amplitud·(2π/N)²/8`, y con 25 llaves eso
        eran **0,2118° medidos**. Con las 49 de ahora, **0,0533°** — dos órdenes
        por debajo de lo que miden C7 y C8.
        """
        # La cota teórica, para que el número de llaves no se pueda bajar sin
        # que este test lo diga: el error es `amplitud·(2π/N)²/8`.
        cota = math.degrees(math.radians(25.0) * (2 * math.pi / LLAVES) ** 2 / 8)
        assert cota < 0.1, f"con {LLAVES} llaves la cota teórica ya es {cota:.4f}°"
        skel, andar, _ = dos_clips()
        amplitud = math.radians(25.0)
        periodo = 1.0
        peor = 0.0
        for t in np.linspace(0.0, periodo, 101):
            _, r, _ = sample_clip(andar, skel, float(t))
            angulo = 2.0 * math.asin(min(1.0, abs(float(r[MUSLO_IZQ][0]))))
            exacto = abs(amplitud * math.cos(2.0 * math.pi * t / periodo))
            peor = max(peor, abs(angulo - exacto))
        assert math.degrees(peor) < 0.1, f"error de linealización {math.degrees(peor):.4f}°"
