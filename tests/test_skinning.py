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
    global_poses,
    import_skeleton,
    normalize_weights,
    sample_clip,
    skin_matrices,
)
from engine.render.skinning import SkinningCompute, normal_matrices, skin_cpu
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
    skel, clips, skin = import_skeleton(make_glb_skinned()[0])
    assert skin is not None
    # La malla del `.glb` de prueba: cuatro vértices en x = 0, 1, 3 y 4,5.
    bind = np.zeros((4, VERTEX_FLOATS), dtype=np.float32)
    bind[:, 0] = [0.0, 1.0, 3.0, 4.5]
    bind[:, 5] = 1.0  # normal (0,0,1)
    bind[:, 6:8] = 0.25  # UV, para comprobar que no se toca
    return skel, clips, skin, bind


def _diagonal(v: np.ndarray) -> float:
    return float(np.linalg.norm(v[:, :3].max(axis=0) - v[:, :3].min(axis=0)))


def _matrices(skel, clips, t: float) -> np.ndarray:
    tt, rr, ss = sample_clip(clips[0], skel, t)
    return skin_matrices(skel, global_poses(skel, tt, rr, ss))


def _gpu(engine, bind, skin, skel, matrices) -> np.ndarray:
    skin = SkinningCompute(engine.gfx, bind, skin, skel.n_joints)
    skin.set_pose(matrices)
    frame = engine.gfx.begin_frame()
    assert frame is not None
    cp = frame.compute_pass(label="skin")
    skin.dispatch(cp)
    cp.end()
    frame.finish()
    return skin.read()


@pytest.mark.gpu
@pytest.mark.window
class TestC14:
    @pytest.mark.parametrize("t", [0.0, 0.25, 0.5, 1.0])
    def test_la_gpu_coincide_con_la_cpu(self, t: float) -> None:
        """El criterio, a cuatro instantes del clip."""
        skel, clips, skin, bind = _escena()
        matrices = _matrices(skel, clips, t)
        pesos = normalize_weights(skin.weights)
        esperado = skin_cpu(bind, skin.joints.astype(np.int64), pesos, matrices)
        engine = _motor()
        try:
            medido = _gpu(engine, bind, skin, skel, matrices)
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
        skel, _, skin, bind = _escena()
        matrices = skin_matrices(skel, global_poses(skel))
        engine = _motor()
        try:
            medido = _gpu(engine, bind, skin, skel, matrices)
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
        skel, clips, skin, bind = _escena()
        engine = _motor()
        try:
            medido = _gpu(engine, bind, skin, skel, _matrices(skel, clips, 1.0))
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
        skel, clips, skin, bind = _escena()
        matrices = _matrices(skel, clips, 1.0)
        crudo = skin_cpu(bind, skin.joints.astype(np.int64), skin.weights, matrices)
        sano = skin_cpu(
            bind, skin.joints.astype(np.int64), normalize_weights(skin.weights), matrices
        )
        engine = _motor()
        try:
            medido = _gpu(engine, bind, skin, skel, matrices)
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
        skel, clips, skin, bind = _escena()
        matrices = _matrices(skel, clips, 1.0)
        huesos = skin.joints.astype(np.int64)
        pesos = normalize_weights(skin.weights)
        sano = skin_cpu(bind, huesos, pesos, matrices)
        # La permutación cruza la frontera de pose: `raiz` está quieta y
        # `brazo` girado 180°. Intercambiar 1 y 2 —los dos dentro de la misma
        # subcadena rígida— no separaría nada, y eso es matemática, no un fallo.
        permutado = huesos.copy()
        permutado[permutado == 0] = 99
        permutado[permutado == 1] = 0
        permutado[permutado == 99] = 1
        roto = skin_cpu(bind, permutado, pesos, matrices)
        diagonal = _diagonal(sano)
        separacion = float(np.abs(roto[:, :3] - sano[:, :3]).max()) / diagonal
        assert separacion > TOLERANCIA * 100, f"el sabotaje solo separa {separacion:.3e}"

        # Y el control: con todos los huesos en la MISMA pose —que es lo que
        # pasa en una cadena simétrica sin animación diferencial— permutar no
        # cambia nada. Si el banco tuviera esa forma, aprobaría un motor roto.
        iguales = np.tile(matrices[0], (len(matrices), 1, 1))
        a = skin_cpu(bind, huesos, pesos, iguales)
        b = skin_cpu(bind, permutado, pesos, iguales)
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
        _skel, _, skin, bind = _escena()
        engine = _motor()
        try:
            with pytest.raises(ValueError, match="mismo asset"):
                SkinningCompute(engine.gfx, bind, skin, n_joints=2)
        finally:
            engine.close()

    def test_una_malla_con_otro_ancho_de_vertice_se_rechaza(self) -> None:
        skel, _, skin, _ = _escena()
        engine = _motor()
        try:
            with pytest.raises(ValueError, match="se esperaba"):
                SkinningCompute(engine.gfx, np.zeros((4, 6), dtype=np.float32), skin, skel.n_joints)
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
        from engine.render.vertex import BASE_LAYOUT

        geometria = BASE_LAYOUT.layouts()[0]
        assert geometria.stride == VERTEX_STRIDE
        # posición(3) + normal(3) + uv(2) = 8. Que la suma de los atributos
        # cuadre con el stride es lo que hace que la aserción no sea circular.
        componentes = {0: 3, 1: 3, 2: 2}
        assert sum(componentes[a.location] for a in geometria.attributes) == RENDER

    def test_la_referencia_de_cpu_rechaza_otro_ancho(self) -> None:
        with pytest.raises(ValueError, match="se esperaba"):
            skin_cpu(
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
        _, r, _ = sample_clip(clips[0], skel, 1.0)
        i = skel.names.index("brazo")
        angulo = 2.0 * math.degrees(math.acos(min(1.0, abs(float(r[i][3])))))
        assert angulo == pytest.approx(180.0, abs=0.01)


def _hueso_escalado(sx: float, sy: float, sz: float, grados: float) -> np.ndarray:
    """Un solo hueso `diag(s) @ Rz(θ)`, en fila-mayor y como `(1,4,4)`.

    Sin pasar por el importador: el punto de este banco es que C14 **nunca ha
    ejercido escala** —`tests/test_skinning.py` mencionaba «escala» cero veces—
    y montarlo con el glb del banco enterraría el caso bajo el importador.
    """
    c, s = math.cos(math.radians(grados)), math.sin(math.radians(grados))
    rz = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = np.diag([sx, sy, sz]) @ rz
    return m[None, :, :].astype(np.float32)


@pytest.mark.gpu
@pytest.mark.window
class TestG1:
    """**G1.** La normal se transformaba con la matriz del vértice.

    Con huesos rígidos es correcto, y todo lo que C14 animaba lo era. Con escala
    no lo es, y lo grave no era el error sino que **el oráculo repetía el mismo**:
    `skin_cpu` y el WGSL coincidían a `2,98e-8` contra una puerta de 1e-4, y los
    dos estaban a **60,945°** de la respuesta correcta. Dos implementaciones del
    mismo error se confirman entre sí.
    """

    def _malla(self, normal) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        bind = np.zeros((1, VERTEX_FLOATS), dtype=np.float32)
        bind[0, 0:3] = (1.0, 0.0, 0.0)
        bind[0, 3:6] = normal
        huesos = np.zeros((1, 4), dtype=np.int64)
        pesos = np.zeros((1, 4), dtype=np.float32)
        pesos[0, 0] = 1.0
        return bind, huesos, pesos

    def _correcta(self, normal, m) -> np.ndarray:
        """El oráculo, con `np.linalg.inv` y sin tocar el motor."""
        lineal = m[0, :3, :3].astype(np.float64)
        n = np.asarray(normal, dtype=np.float64) @ np.linalg.inv(lineal).T
        return n / np.linalg.norm(n)

    def test_la_cpu_da_la_normal_correcta_con_un_hueso_escalado(self) -> None:
        """El caso exacto del informe: `diag(1,4,1) @ Rz(30°)`, n=(0, 0.6, 0.8).

        Antes: `[-0.4743, 0.8216, 0.3162]`. Correcta: `[-0.0921, 0.1596,
        0.9829]`. 60,945° entre las dos, con la puerta de C14 en verde.
        """
        normal = (0.0, 0.6, 0.8)
        m = _hueso_escalado(1.0, 4.0, 1.0, 30.0)
        bind, huesos, pesos = self._malla(normal)
        salida = skin_cpu(bind, huesos, pesos, m)
        esperada = self._correcta(normal, m)
        cos = float(np.clip(np.dot(salida[0, 3:6].astype(np.float64), esperada), -1.0, 1.0))
        grados = math.degrees(math.acos(cos))
        assert grados < 0.5, f"{grados:.3f}° de error: {salida[0, 3:6]} contra {esperada}"

    def test_el_banco_separa_la_matriz_buena_de_la_del_vertice(self) -> None:
        """El control. Sin él, el test de arriba lo aprobaría un hueso rígido.

        Se comprueba que en ESTE caso las dos matrices dan respuestas muy
        distintas, y de paso queda escrito el número que hace útil al caso.
        """
        normal = np.array([0.0, 0.6, 0.8])
        m = _hueso_escalado(1.0, 4.0, 1.0, 30.0)
        buena = self._correcta(normal, m)
        mala = normal @ m[0, :3, :3].astype(np.float64)
        mala /= np.linalg.norm(mala)
        sep = math.degrees(math.acos(float(np.clip(np.dot(buena, mala), -1.0, 1.0))))
        assert sep > 50.0, f"el caso solo separa {sep:.2f}°: no discrimina"

    def test_la_gpu_y_la_cpu_coinciden_con_escala(self) -> None:
        """Y las dos ramas siguen de acuerdo, ahora en la respuesta correcta.

        Este assert por sí solo no vale nada —lo pasaban las dos equivocadas— y
        por eso va acompañado del de arriba, que compara contra `np.linalg.inv`.
        """
        normal = (0.0, 0.6, 0.8)
        m = _hueso_escalado(1.0, 4.0, 1.0, 30.0)
        bind, huesos, pesos = self._malla(normal)
        esperado = skin_cpu(bind, huesos, pesos, m)

        class _Piel:
            joints = np.zeros((1, 4), dtype=np.uint16)
            weights = pesos

        engine = _motor()
        try:
            medido = _gpu(engine, bind, _Piel(), _Skel(1), m)
        finally:
            engine.close()
        assert medido[0, 3:6] == pytest.approx(esperado[0, 3:6], abs=1e-5)
        esperada = self._correcta(normal, m)
        cos = float(np.clip(np.dot(medido[0, 3:6].astype(np.float64), esperada), -1.0, 1.0))
        assert math.degrees(math.acos(cos)) < 0.5

    def test_un_hueso_rigido_no_cambia_de_matriz(self) -> None:
        """La no-regresión: con rotación pura la inversa traspuesta ES la misma
        matriz, así que todo lo que C14 ya medía tiene que salir idéntico."""
        m = _hueso_escalado(1.0, 1.0, 1.0, 37.0)
        assert normal_matrices(m)[0, :3, :3] == pytest.approx(m[0, :3, :3], abs=1e-6)

    def test_un_hueso_singular_avisa_en_vez_de_reventar(self, caplog) -> None:
        """Escala 0 en un eje —un miembro colapsado— es un dato que llega.

        El docstring del módulo prometía este aviso desde la Fase 11 y `_log` no
        se usaba en las 347 líneas del fichero. Ahora se emite donde de verdad
        hay que decidir algo, y la alternativa —un `LinAlgError` a mitad de
        frame— habría sido peor que la normal sin corregir.
        """
        import logging

        m = _hueso_escalado(1.0, 0.0, 1.0, 30.0)
        with caplog.at_level(logging.WARNING):
            out = normal_matrices(m)
        assert "singular" in caplog.text, f"ningún aviso: {caplog.text!r}"
        assert np.isfinite(out).all()
        assert out[0, :3, :3] == pytest.approx(m[0, :3, :3], abs=1e-6)


class _Skel:
    """Lo mínimo que `SkinningCompute` mira de un esqueleto: `n_joints`."""

    def __init__(self, n: int) -> None:
        self.n_joints = n
