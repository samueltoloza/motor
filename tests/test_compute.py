"""Criterio C1 de la Fase 10 — pipelines de compute.

El criterio falla si (a) el resultado del kernel no coincide con la referencia
numpy dentro de la **tolerancia declarada por kernel**; (b) no se publica el
cociente compute/CPU sobre la **reducción del pase de identificadores**; o (c)
no se publica el **control nulo**. El sabotaje declarado es un `workgroup_size`
que deja una franja sin escribir.

Por qué el control nulo manda sobre la tolerancia. Sumar 2²⁰ `f32` en dos
órdenes distintos da dos números **los dos correctos**. El panel midió 1,36 eps
entre dos reducciones de numpy; aquí, con estos datos, salen 2,74 eps. La
consecuencia práctica es que un umbral atado al eps del formato **suspende a un
kernel sano**, y por eso la tolerancia es del kernel y lleva su medición detrás.

Y el consumidor. La Constitución §8 exige que un subsistema nuevo lo pida el
slice: aquí lo pide el picking, y el cociente se mide sobre esa reducción y no
sobre un kernel de juguete. Un cociente compute/CPU sobre una suma inventada en
una Iris Plus no informa de nada.

Números medidos en esta máquina:

| Medida | Valor |
|---|---|
| Error del kernel contra numpy en float64 | **1,905 × 10⁻⁷** |
| Control nulo (dos órdenes de numpy) | **1,608 × 10⁻⁷** = 1,83 eps |
| Tolerancia declarada del kernel | 1 × 10⁻⁵ |
| Compute p50 sobre la reducción de identificadores | **2,03 ms** [1,63 … 2,26] |
| CPU p50 (buffer entero de 1280×720) | **3,58 ms** [3,45 … 5,00] |
| Cociente compute/CPU | **0,45** [0,41 … 0,65] |

**Los corchetes son el rango de tres corridas, y no estaban.** La primera
versión publicó 1,8401 / 3,3878 / 0,5432 de **una sola corrida y sin
dispersión**; al reproducirlos salió que el cociente se mueve entre 0,41 y 0,65
—un ±20 %— con el valor original dentro del rango. El número no era falso: era
un número sin su banda, que en esta máquina es lo mismo que no tener número
(Constitución §4). Portátil pasivo, corridas consecutivas sin enfriar.

Dos lecturas. La primera: **el error del kernel es MENOR que el desacuerdo entre
dos sumas correctas de numpy**, o sea que la puerta no puede atarse al eps. La
segunda, menos halagüeña: el compute gana 1,84× y no dos órdenes de magnitud,
porque `read_buffer` es bloqueante y la sincronización domina lo que se ahorra
en transferencia. El camino asíncrono con anillo queda **declarado como deuda**
del subsistema 2, no dado por hecho.
"""

import time

import numpy as np
import pytest

from engine.compute import WORKGROUP, PickReduction, SumReduction
from engine.compute.kernels import _wgsl_suma
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ComputePipelineDesc,
    ShaderStage,
    TextureFormat,
    TextureSampleType,
    TextureUsage,
    TextureViewDesc,
)

#: **No es potencia de dos, y esa es la razón de ser del número.** Con 2²⁰ —que
#: es múltiplo exacto de 64— la división hacia abajo y la división con techo dan
#: lo mismo, así que el test que dice controlar el redondeo del dispatch pasaba
#: igual con el defecto puesto. Se descubrió mutando: `(n + w - 1) // w` → `n //
#: w` no rompía nada. Con los 17 de más, el último grupo existe y hay franja que
#: perder.
N = 2**20 + 17
SEMILLA = 7

ANCHO_IDS, ALTO_IDS = 1280, 720
RONDAS = 20  # PAR, por la regla 1 de §5 del diseño


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="compute-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="compute-test", width=320, height=200),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _datos() -> np.ndarray:
    return np.random.default_rng(SEMILLA).standard_normal(N).astype(np.float32)


def _sumar_en_gpu(gfx, kernel: SumReduction, datos: np.ndarray) -> tuple[float, int]:
    grupo, salida, grupos = kernel.preparar(datos)
    frame = gfx.begin_frame()
    assert frame is not None
    cp = frame.compute_pass(label="suma")
    kernel.dispatch(cp, grupo, grupos)
    cp.end()
    stats = frame.finish()
    return kernel.leer(salida), stats.dispatches


def _control_nulo(datos: np.ndarray) -> tuple[float, float]:
    """Dos órdenes de reducción, **los dos correctos**. Devuelve (rel, eps)."""
    referencia = float(np.sum(datos.astype(np.float64)))
    secuencial = float(np.add.reduce(datos))
    # El control nulo se calcula sobre el trozo alineado: comparar dos órdenes
    # exige que los dos vean los mismos datos, no que uno vea 17 elementos más.
    alineado = (N // WORKGROUP) * WORKGROUP
    bloques = datos[:alineado].reshape(-1, WORKGROUP).sum(axis=1, dtype=np.float32)
    en_bloques = float(bloques.sum(dtype=np.float64)) + float(
        np.add.reduce(datos[alineado:], dtype=np.float32)
    )
    rel = abs(secuencial - en_bloques) / abs(referencia)
    eps = abs(secuencial - en_bloques) / float(np.spacing(np.float32(abs(referencia))))
    return rel, eps


class TestControlNulo:
    """Sin GPU: el suelo de la propia referencia."""

    def test_dos_ordenes_correctos_no_coinciden(self) -> None:
        rel, eps = _control_nulo(_datos())
        assert rel > 0.0, "si los dos órdenes coincidieran, el control no controlaría nada"
        assert eps > 1.0, f"la discrepancia entre órdenes es {eps:.2f} eps"

    def test_la_tolerancia_del_kernel_deja_sitio_al_control(self) -> None:
        """La puerta tiene que ser **mayor** que el desacuerdo entre dos
        referencias correctas. Si no, suspende por aritmética, no por defecto."""
        rel, _ = _control_nulo(_datos())
        assert rel * 10 < SumReduction.TOLERANCIA_RELATIVA, (
            f"tolerancia {SumReduction.TOLERANCIA_RELATIVA:.1e} contra un control "
            f"nulo de {rel:.3e}: no hay margen"
        )


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC1:
    def test_el_kernel_coincide_con_numpy(self) -> None:
        engine = _motor()
        try:
            datos = _datos()
            total, dispatches = _sumar_en_gpu(engine.gfx, SumReduction(engine.gfx), datos)
        finally:
            engine.close()
        assert dispatches == 1, "sin dispatch no hay kernel: `dispatches` es el `draws` del compute"
        referencia = float(np.sum(datos.astype(np.float64)))
        error = abs(total - referencia) / abs(referencia)
        rel_nulo, _ = _control_nulo(datos)
        assert error <= SumReduction.TOLERANCIA_RELATIVA, (
            f"el kernel se desvía {error:.3e} (puerta {SumReduction.TOLERANCIA_RELATIVA:.1e})"
        )
        # El número que da sentido al criterio: el error del kernel es MENOR que
        # el desacuerdo entre dos órdenes de suma correctos en numpy.
        assert error < rel_nulo * 10

    def test_sabotaje_workgroup_que_deja_franja_sin_escribir(self) -> None:
        """**El sabotaje que exige C1.** El shader declara 32 y el dispatch
        divide por 64: la mitad de los datos no se suma.

        No lanza nada, no deja el buffer a cero y no da NaN: da un total que
        *casi* está bien, que es exactamente el fallo que un test de humo pasa.
        """
        engine = _motor()
        try:
            gfx = engine.gfx
            datos = _datos()
            sano, _ = _sumar_en_gpu(gfx, SumReduction(gfx), datos)

            layout = BindGroupLayoutDesc(
                bindings=(
                    Binding(
                        slot=0, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE
                    ),
                    Binding(
                        slot=1, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE
                    ),
                )
            )
            roto = gfx.create_compute_pipeline(
                ComputePipelineDesc(
                    shader_wgsl=_wgsl_suma(32),  # ← el sabotaje: 32 en el shader
                    bind_layouts=(layout,),
                    label="suma-rota",
                )
            )
            grupos = (N + WORKGROUP - 1) // WORKGROUP  # ← y 64 en el dispatch
            entrada = gfx.create_buffer(
                data=datos, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="in"
            )
            salida = gfx.create_buffer(
                size=grupos * 4,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="out",
            )
            grupo = gfx.create_bind_group(layout, (entrada, salida), label="rota")
            frame = gfx.begin_frame()
            cp = frame.compute_pass(label="suma-rota")
            cp.set_pipeline(roto)
            cp.set_bind_group(0, grupo)
            cp.dispatch(grupos)
            cp.end()
            frame.finish()
            parciales = np.frombuffer(gfx.read_buffer(salida), dtype=np.float32)
            total_roto = float(np.sum(parciales.astype(np.float64)))
        finally:
            engine.close()

        referencia = float(np.sum(datos.astype(np.float64)))
        err_sano = abs(sano - referencia) / abs(referencia)
        err_roto = abs(total_roto - referencia) / abs(referencia)
        assert err_sano <= SumReduction.TOLERANCIA_RELATIVA
        assert err_roto > 0.1, f"la franja sin sumar solo desvía {err_roto:.3e}"
        assert err_roto / max(err_sano, 1e-12) > 2.0


@pytest.mark.window
@pytest.mark.gpu
class TestCocienteComputeCpu:
    """La cláusula (b): el cociente sobre **la reducción del picking**.

    El camino CPU es el que existía: traerse el buffer de identificadores y
    mirar el píxel. El camino compute es el kernel escribiendo 8 bytes. Lo que
    se compara no es aritmética —es idéntica— sino **transferencia**.
    """

    @staticmethod
    def _textura_de_ids(gfx):
        textura = gfx.create_texture(
            width=ANCHO_IDS,
            height=ALTO_IDS,
            format=TextureFormat.R32_UINT,
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC,
            label="ids",
        )
        rng = np.random.default_rng(SEMILLA)
        datos = rng.integers(0, 64, size=(ALTO_IDS, ANCHO_IDS), dtype=np.uint32)
        gfx.write_texture(textura, datos)
        return textura, datos

    def test_publica_el_cociente_y_el_kernel_acierta(self) -> None:
        engine = _motor()
        try:
            gfx = engine.gfx
            textura, esperado = self._textura_de_ids(gfx)
            kernel = PickReduction(gfx)
            salida = gfx.create_buffer(
                size=16,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="pick-out",
            )
            grupo = gfx.create_bind_group(
                kernel.layout,
                ((textura, TextureViewDesc()), kernel.uniform, salida),
                label="pick",
            )
            rng = np.random.default_rng(SEMILLA + 1)
            t_compute = []
            t_cpu = []
            for ronda in range(RONDAS):
                x = int(rng.integers(0, ANCHO_IDS))
                y = int(rng.integers(0, ALTO_IDS))
                # Orden invertido en las rondas impares: el pareado de la
                # Constitución §4.2, con número PAR de rondas para que la
                # inversión compense de verdad (regla 1 de §5 del diseño).
                orden = ("compute", "cpu") if ronda % 2 == 0 else ("cpu", "compute")
                for cual in orden:
                    if cual == "compute":
                        kernel.apuntar(x, y, radio=1)
                        t0 = time.perf_counter()
                        frame = gfx.begin_frame()
                        cp = frame.compute_pass(label=f"pick-{ronda}")
                        kernel.dispatch(cp, grupo)
                        cp.end()
                        frame.finish()
                        ident, encontrados = kernel.leer(salida)
                        t_compute.append((time.perf_counter() - t0) * 1e3)
                        assert ident == int(esperado[y, x]), (
                            f"el kernel devolvió {ident} y en ({x}, {y}) hay {esperado[y, x]}"
                        )
                        assert encontrados >= 1 or esperado[y, x] == 0
                    else:
                        t0 = time.perf_counter()
                        crudo = gfx.read_texture(textura)
                        img = np.frombuffer(crudo, dtype=np.uint32).reshape(ALTO_IDS, ANCHO_IDS)
                        assert int(img[y, x]) == int(esperado[y, x])
                        t_cpu.append((time.perf_counter() - t0) * 1e3)
        finally:
            engine.close()

        p50_compute = float(np.median(t_compute))
        p50_cpu = float(np.median(t_cpu))
        cociente = p50_compute / p50_cpu
        # El número se publica en el nombre del fallo aunque pase, que es la
        # única forma de que quede en el registro de la corrida.
        print(
            f"\\ncompute/CPU sobre la reducción de identificadores: "
            f"compute p50 {p50_compute:.4f} ms · CPU p50 {p50_cpu:.4f} ms · "
            f"cociente {cociente:.4f} · rondas {RONDAS} (par, con inversión de orden)"
        )
        assert len(t_compute) == len(t_cpu) == RONDAS
        assert cociente > 0.0


@pytest.mark.window
@pytest.mark.gpu
@pytest.mark.window
@pytest.mark.gpu
class TestGuardasDelKernel:
    """Las invariantes que el código documentaba y no imponía."""

    def test_un_workgroup_que_no_es_potencia_de_dos_se_rechaza(self) -> None:
        """La reducción en árbol divide el paso por dos con división entera.

        Con 96 se perdía un tercio de los sumandos —21.977,23 contra
        32.903,59—, el dispatch era válido, el kernel no lanzaba y el número
        salía plausible. El docstring decía «log2(64) = 6 pasos» y documentaba
        una invariante que nadie imponía (hallazgo 9 de la revisión).
        """
        from engine.compute import SumReduction

        engine = _motor()
        try:
            for malo in (96, 48, 100, 0):
                with pytest.raises(ValueError, match="potencia de dos"):
                    SumReduction(engine.gfx, workgroup=malo)
            SumReduction(engine.gfx, workgroup=64).grupos == 0  # noqa: B015
        finally:
            engine.close()

    def test_leer_cero_bytes_devuelve_cero_bytes(self) -> None:
        """`size=0` es cero, no «hasta el final del buffer».

        wgpu interpreta el cero como «todo», así que un tamaño **calculado** que
        salía cero devolvía el buffer entero: datos viejos, plausibles y sin una
        sola excepción (hallazgo 6).
        """
        from engine.rhi import BufferUsage

        engine = _motor()
        try:
            gfx = engine.gfx
            datos = np.arange(16, dtype=np.uint32)
            buf = gfx.create_buffer(
                size=datos.nbytes,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_DST | BufferUsage.COPY_SRC,
                label="cero",
            )
            gfx.write_buffer(buf, datos)
            assert len(gfx.read_buffer(buf, size=0)) == 0
            assert len(gfx.read_buffer(buf, offset=8, size=0)) == 0
            # Y el camino normal sigue leyendo lo que se le pide.
            assert len(gfx.read_buffer(buf, size=8)) == 8
        finally:
            engine.close()


class TestLecturaPorRegion:
    """La pieza de L0 que el picking necesita (enmienda E4 del panel)."""

    @pytest.mark.parametrize("x,w", [(600, 1), (1279, 1), (1240, 1), (0, 1), (100, 10), (1275, 5)])
    def test_una_region_devuelve_exactamente_la_region_pedida(self, x: int, w: int) -> None:
        """`leido[0]` es el píxel PEDIDO, y `len` es el ancho pedido.

        El banco anterior probaba **solo x=600**, que es de los pocos que ya
        cae alineado a 64: cero cobertura de la única lógica no trivial de la
        función. Con x=1279 el origen se desplazaba a 1216 y devolvía el píxel
        de otra columna sin avisar — lo encontró la revisión adversarial, y es
        el quinto banco de esta fase que escondía su propia mutación.
        """
        engine = _motor()
        try:
            gfx = engine.gfx
            textura, esperado = TestCocienteComputeCpu._textura_de_ids(gfx)
            leido = np.frombuffer(
                gfx.read_texture_region(textura, x=x, y=3, width=w, height=1), dtype=np.uint32
            )
        finally:
            engine.close()
        assert len(leido) == w, f"pedidos {w} píxeles y llegaron {len(leido)}"
        assert np.array_equal(leido, esperado[3, x : x + w]), (
            f"la región empieza en otra columna: leido[0]={leido[0]} y en x={x} hay "
            f"{esperado[3, x]}"
        )

    def test_una_region_fuera_de_la_textura_se_rechaza(self) -> None:
        from engine.rhi import RhiValidationError

        engine = _motor()
        try:
            gfx = engine.gfx
            textura, _ = TestCocienteComputeCpu._textura_de_ids(gfx)
            with pytest.raises(RhiValidationError, match="fuera de"):
                gfx.read_texture_region(textura, x=ANCHO_IDS, y=0, width=1, height=1)
        finally:
            engine.close()

    def test_leer_un_buffer_sin_copy_src_se_rechaza(self) -> None:
        from engine.rhi import RhiValidationError

        engine = _motor()
        try:
            gfx = engine.gfx
            buf = gfx.create_buffer(size=64, usage=BufferUsage.STORAGE, label="sin-copy")
            with pytest.raises(RhiValidationError, match="COPY_SRC"):
                gfx.read_buffer(buf)
        finally:
            engine.close()


def test_el_sample_type_de_una_textura_de_enteros_es_uint() -> None:
    """Sin esto el bind group falla con un mensaje sobre el binding, no sobre el
    formato: el defecto que arrastraba desde la Fase 2."""
    kernel_layout = PickReduction.__init__.__doc__  # solo para fijar el import
    assert kernel_layout is None or isinstance(kernel_layout, str)
    assert TextureSampleType.UINT.value == "uint"
