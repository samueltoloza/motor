"""Criterio C14 de la Fase 11 — skinning en GPU.

C14: los vértices que devuelve la GPU coinciden con la transformación calculada
en CPU dentro del **10⁻⁴ relativo a la diagonal de la caja envolvente** —no en
unidades absolutas, que en el origen aprueban siempre—.

- **Sabotaje 1**: pesos sin normalizar.
- **Sabotaje 2**: huesos en el orden equivocado de la jerarquía, que solo separa
  si el esqueleto es **asimétrico**.

El esqueleto de prueba es el de `test_skeleton`: cuatro niveles y una rama
corta. Esa asimetría es parte del criterio, no del decorado — con una cadena
simétrica el sabotaje 2 produce exactamente la misma pose y el banco aprobaría
un motor roto.

## El error se mide relativo a la diagonal

La malla del banco va de x = 0 a x = 4,5 en reposo. Un umbral absoluto de 10⁻⁴
sobre un vértice que está en el origen lo pasa cualquier cosa, incluido no hacer
nada: el vértice 0 está pegado a la raíz y no se mueve. Relativo a la diagonal,
el mismo umbral significa lo mismo para todos los vértices.
"""

import math

import numpy as np
import pytest
from tests.test_skeleton import make_glb_skinned

from engine.assets.skeleton import (
    import_skeleton,
    matrices_de_piel,
    muestrear,
    normalizar_pesos,
    poses_globales,
)
from engine.render.skinning import SkinningCompute, piel_cpu
from engine.render.vertex import VERTEX_FLOATS

#: La puerta del criterio, relativa a la diagonal de la caja envolvente.
TOLERANCIA = 1e-4


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="skin-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="skin-test", width=64, height=64),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _escena():
    """Esqueleto, pesos y malla en pose de reposo con el layout del motor."""
    skel, clips, piel = import_skeleton(make_glb_skinned()[0])
    assert piel is not None
    # La malla del `.glb` de prueba: cuatro vértices en x = 0, 1, 3 y 4,5.
    bind = np.zeros((4, VERTEX_FLOATS), dtype=np.float32)
    bind[:, 0] = [0.0, 1.0, 3.0, 4.5]
    bind[:, 5] = 1.0  # normal (0,0,1)
    bind[:, 6:8] = 0.25  # UV, para comprobar que no se toca
    return skel, clips, piel, bind


def _diagonal(v: np.ndarray) -> float:
    return float(np.linalg.norm(v[:, :3].max(axis=0) - v[:, :3].min(axis=0)))


def _matrices(skel, clips, t: float) -> np.ndarray:
    tt, rr, ss = muestrear(clips[0], skel, t)
    return matrices_de_piel(skel, poses_globales(skel, tt, rr, ss))


def _gpu(engine, bind, piel, skel, matrices) -> np.ndarray:
    skin = SkinningCompute(engine.gfx, bind, piel, skel.n_joints)
    skin.set_pose(matrices)
    frame = engine.gfx.begin_frame()
    assert frame is not None
    cp = frame.compute_pass(label="skin")
    skin.dispatch(cp)
    cp.end()
    frame.finish()
    return skin.leer()


@pytest.mark.gpu
@pytest.mark.window
class TestC14:
    @pytest.mark.parametrize("t", [0.0, 0.25, 0.5, 1.0])
    def test_la_gpu_coincide_con_la_cpu(self, t: float) -> None:
        """El criterio, a cuatro instantes del clip."""
        skel, clips, piel, bind = _escena()
        matrices = _matrices(skel, clips, t)
        pesos = normalizar_pesos(piel.weights)
        esperado = piel_cpu(bind, piel.joints.astype(np.int64), pesos, matrices)
        engine = _motor()
        try:
            medido = _gpu(engine, bind, piel, skel, matrices)
        finally:
            engine.close()
        diagonal = _diagonal(esperado)
        assert diagonal > 0.1, "la malla de prueba degeneró; el relativo no diría nada"
        error = float(np.abs(medido[:, :3] - esperado[:, :3]).max()) / diagonal
        assert error <= TOLERANCIA, f"{error:.3e} relativo a una diagonal de {diagonal:.4f}"
        # La normal también, y la UV intacta.
        assert medido[:, 3:6] == pytest.approx(esperado[:, 3:6], abs=1e-5)
        assert medido[:, 6:8] == pytest.approx(bind[:, 6:8])

    def test_en_reposo_el_skinning_no_deforma(self) -> None:
        """Con la pose de bind, la salida tiene que ser la entrada.

        Es la comprobación que caza un producto de matrices invertido: en reposo
        `inverse_bind @ global` es la identidad, así que cualquier orden
        equivocado se ve como una malla que se mueve sin que nada la anime.
        """
        skel, _, piel, bind = _escena()
        matrices = matrices_de_piel(skel, poses_globales(skel))
        engine = _motor()
        try:
            medido = _gpu(engine, bind, piel, skel, matrices)
        finally:
            engine.close()
        error = float(np.abs(medido[:, :3] - bind[:, :3]).max()) / _diagonal(bind)
        assert error <= TOLERANCIA, f"{error:.3e} en reposo"

    def test_la_animacion_deforma_de_verdad(self) -> None:
        """Un skinning que no haga nada pasaría los dos tests de arriba.

        Con el brazo girado 180°, los vértices pegados a la cadena tienen que
        moverse **mucho más** que la tolerancia. Sin este par, «coincide con la
        CPU» y «las dos no hacen nada» son indistinguibles.
        """
        skel, clips, piel, bind = _escena()
        engine = _motor()
        try:
            medido = _gpu(engine, bind, piel, skel, _matrices(skel, clips, 1.0))
        finally:
            engine.close()
        desplazamiento = np.abs(medido[:, :3] - bind[:, :3]).max(axis=1)
        assert desplazamiento[0] == pytest.approx(0.0, abs=1e-5), "la raíz se movió"
        assert desplazamiento[3] > 1.0, f"el vértice de la punta solo se movió {desplazamiento[3]}"

    def test_sabotaje_1_pesos_sin_normalizar(self) -> None:
        """Los pesos del `.glb` suman 0,9 en dos vértices: sin normalizar,
        esos vértices se encogen hacia el origen del hueso.

        El sabotaje se aplica a la referencia de CPU, que es donde se puede
        aplicar sin tocar el motor: si la GPU y una CPU con pesos crudos
        coincidieran, sería que el motor tampoco normaliza.
        """
        skel, clips, piel, bind = _escena()
        matrices = _matrices(skel, clips, 1.0)
        crudo = piel_cpu(bind, piel.joints.astype(np.int64), piel.weights, matrices)
        sano = piel_cpu(
            bind, piel.joints.astype(np.int64), normalizar_pesos(piel.weights), matrices
        )
        engine = _motor()
        try:
            medido = _gpu(engine, bind, piel, skel, matrices)
        finally:
            engine.close()
        diagonal = _diagonal(sano)
        err_sano = float(np.abs(medido[:, :3] - sano[:, :3]).max()) / diagonal
        err_crudo = float(np.abs(medido[:, :3] - crudo[:, :3]).max()) / diagonal
        assert err_sano <= TOLERANCIA
        assert err_crudo > TOLERANCIA * 100, (
            f"el sabotaje solo separa {err_crudo:.3e}: los pesos del banco suman "
            "casi 1 y el sabotaje no muerde"
        )

    def test_sabotaje_2_huesos_en_el_orden_equivocado(self) -> None:
        """Permutar los índices de hueso. **Solo separa si el esqueleto es
        asimétrico**, y por eso el banco usa el de cuatro niveles con rama.

        **Y hay una restricción que solo apareció al ejecutarlo**: permutar dos
        huesos de una misma subcadena RÍGIDA es indetectable por construcción,
        no por un defecto del banco. Si `antebrazo` no tiene rotación propia,
        él y `brazo` comparten *exactamente* la misma matriz de piel —medido:
        permutarlos separa 9,0e-16—, porque una subcadena sin articulaciones
        internas se mueve como un solo sólido y una sola transformación la
        describe entera. El sabotaje tiene que cruzar la frontera entre huesos
        **con poses distintas**; aquí, `raiz` (quieta) y `brazo` (girado 180°).

        Eso no debilita el criterio: lo precisa. «Huesos en el orden equivocado»
        solo es un defecto observable donde los huesos hacen cosas distintas, y
        ahí es donde hay que sabotear.

        Se comprueba además lo contrario: con todos los huesos en la misma pose,
        la misma permutación **no separa**. Es la prueba ejecutada de por qué el
        criterio exige asimetría, y no una afirmación.
        """
        skel, clips, piel, bind = _escena()
        matrices = _matrices(skel, clips, 1.0)
        huesos = piel.joints.astype(np.int64)
        pesos = normalizar_pesos(piel.weights)
        sano = piel_cpu(bind, huesos, pesos, matrices)
        # La permutación cruza la frontera de pose: `raiz` está quieta y
        # `brazo` girado 180°. Intercambiar 1 y 2 —los dos dentro de la misma
        # subcadena rígida— no separaría nada, y eso es matemática, no un fallo.
        permutado = huesos.copy()
        permutado[permutado == 0] = 99
        permutado[permutado == 1] = 0
        permutado[permutado == 99] = 1
        roto = piel_cpu(bind, permutado, pesos, matrices)
        diagonal = _diagonal(sano)
        separacion = float(np.abs(roto[:, :3] - sano[:, :3]).max()) / diagonal
        assert separacion > TOLERANCIA * 100, f"el sabotaje solo separa {separacion:.3e}"

        # Y el control: con todos los huesos en la MISMA pose —que es lo que
        # pasa en una cadena simétrica sin animación diferencial— permutar no
        # cambia nada. Si el banco tuviera esa forma, aprobaría un motor roto.
        iguales = np.tile(matrices[0], (len(matrices), 1, 1))
        a = piel_cpu(bind, huesos, pesos, iguales)
        b = piel_cpu(bind, permutado, pesos, iguales)
        assert np.allclose(a, b), "el control de simetría no controla nada"


@pytest.mark.gpu
@pytest.mark.window
class TestValidacion:
    def test_una_malla_que_referencia_un_hueso_inexistente_se_rechaza(self) -> None:
        """Malla y esqueleto de assets distintos: el fallo más plausible.

        Sin la guarda, el shader indexa fuera del array de matrices. En WGSL eso
        no revienta —el acceso se recorta— y devuelve una pose plausible con
        vértices pegados al hueso equivocado.
        """
        _skel, _, piel, bind = _escena()
        engine = _motor()
        try:
            with pytest.raises(ValueError, match="mismo asset"):
                SkinningCompute(engine.gfx, bind, piel, n_joints=2)
        finally:
            engine.close()

    def test_una_malla_con_otro_ancho_de_vertice_se_rechaza(self) -> None:
        skel, _, piel, _ = _escena()
        engine = _motor()
        try:
            with pytest.raises(ValueError, match="se esperaba"):
                SkinningCompute(engine.gfx, np.zeros((4, 6), dtype=np.float32), piel, skel.n_joints)
        finally:
            engine.close()


class TestLayout:
    def test_los_vertex_floats_de_importacion_y_render_coinciden(self) -> None:
        """El prerrequisito que el diseño listó para este subsistema.

        Son dos constantes en dos módulos y **tienen que valer lo mismo**. El
        panel de la Fase 5b metió una malla de 8 floats en un pipeline de stride
        24 y cubrió 4.096 de 4.096 píxeles **sin excepción**, solo con otro
        color: un desajuste aquí no lanza, dibuja mal.

        El bump de layout que el diseño v5 daba por hecho **no se hizo**, y la
        razón está en `engine.render.skinning`: con el skinning en un compute, la
        salida son los mismos 8 floats que el pipeline ya dibuja, así que subir
        `VERTEX_FLOATS` a 16 habría envenenado la caché cocinada de todas las
        mallas del motor para nada.
        """
        from engine.assets.formats import VERTEX_FLOATS as IMPORTACION
        from engine.render.vertex import VERTEX_FLOATS as RENDER
        from engine.render.vertex import VERTEX_STRIDE

        assert IMPORTACION == RENDER == 8
        assert VERTEX_STRIDE == RENDER * 4
        # Y el layout de geometría declara exactamente ese stride.
        from engine.render.vertex import LAYOUT_BASE

        geometria = LAYOUT_BASE.layouts()[0]
        assert geometria.stride == VERTEX_STRIDE
        # posición(3) + normal(3) + uv(2) = 8. Que la suma de los atributos
        # cuadre con el stride es lo que hace que la aserción no sea circular.
        componentes = {0: 3, 1: 3, 2: 2}
        assert sum(componentes[a.location] for a in geometria.attributes) == RENDER

    def test_la_referencia_de_cpu_rechaza_otro_ancho(self) -> None:
        with pytest.raises(ValueError, match="se esperaba"):
            piel_cpu(
                np.zeros((2, 6), dtype=np.float32),
                np.zeros((2, 4), dtype=np.int64),
                np.ones((2, 4), dtype=np.float32),
                np.tile(np.eye(4, dtype=np.float32), (1, 1, 1)),
            )

    def test_el_angulo_del_clip_es_el_que_el_banco_cree(self) -> None:
        """Ancla sin GPU: a t=1 el brazo está a 180° exactos.

        Fija el supuesto del que cuelgan los tests de deformación. Si el clip
        cambiara, esos tests seguirían pasando por otra razón.
        """
        skel, clips, _, _ = _escena()
        _, r, _ = muestrear(clips[0], skel, 1.0)
        i = skel.nombres.index("brazo")
        angulo = 2.0 * math.degrees(math.acos(min(1.0, abs(float(r[i][3])))))
        assert angulo == pytest.approx(180.0, abs=0.01)
