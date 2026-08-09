"""Kernels de compute (L3) — subsistema 1 de la Fase 10.

Dos kernels, y los dos existen porque alguien los pide:

- `SumReduction` — suma de un array de `f32` en GPU. Es el kernel con el que se
  puede **medir la tolerancia**: sumar en otro orden da otro número, y el
  criterio C1 exige que ese hecho esté cuantificado antes de fijar una puerta.
- `PickReduction` — el consumidor declarado del subsistema: resuelve qué
  identificador hay bajo el cursor **sin traerse el buffer de identificadores
  entero a CPU**. El panel midió que el payload completo de 1280×720 cuesta
  entre 1,19 y 1,70 ms; esto devuelve 8 bytes.

Sobre el tamaño de grupo. `@workgroup_size` lo declara el WGSL y **solo** el
WGSL: tenerlo también en Python es tenerlo en ningún sitio, y el sabotaje que
el criterio C1 declara —un `workgroup_size` que deja una franja sin escribir—
sería indetectable si el número que divide el dispatch no fuera el mismo que el
que el shader usa. Por eso el dispatch se calcula desde la constante que se
inyecta en el shader, no desde una copia.
"""

import numpy as np

from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ComputePipelineDesc,
    ShaderStage,
    TextureSampleType,
)

#: Hilos por grupo. 64 es el múltiplo de la anchura de onda en las tres familias
#: de GPU que importan aquí (Intel 8/16, AMD 64, NVIDIA 32), así que ningún
#: grupo queda a medio ocupar.
WORKGROUP = 64


def _wgsl_suma(workgroup: int) -> str:
    return f"""
@group(0) @binding(0) var<storage, read> entrada: array<f32>;
@group(0) @binding(1) var<storage, read_write> salida: array<f32>;

var<workgroup> parcial: array<f32, {workgroup}u>;

@compute @workgroup_size({workgroup})
fn cs(@builtin(global_invocation_id) gid: vec3u, @builtin(local_invocation_id) lid: vec3u,
      @builtin(workgroup_id) wid: vec3u) {{
    let i = gid.x;
    let n = arrayLength(&entrada);
    // Fuera de rango se suma CERO, no se sale con `return`: un `return` deja el
    // hilo sin llegar a la barrera y `workgroupBarrier` con parte del grupo
    // ausente es comportamiento indefinido, no un error.
    var v = 0.0;
    if (i < n) {{
        v = entrada[i];
    }}
    parcial[lid.x] = v;
    workgroupBarrier();
    // Reducción en árbol dentro del grupo: log2(64) = 6 pasos.
    var paso = {workgroup}u / 2u;
    loop {{
        if (paso == 0u) {{ break; }}
        if (lid.x < paso) {{
            parcial[lid.x] = parcial[lid.x] + parcial[lid.x + paso];
        }}
        workgroupBarrier();
        paso = paso / 2u;
    }}
    if (lid.x == 0u) {{
        salida[wid.x] = parcial[0];
    }}
}}
"""


class SumReduction:
    """Suma de `f32` en GPU, por reducción en árbol.

    **La tolerancia es del kernel, no del formato.** Sumar 2²⁰ `f32` en árbol y
    sumarlos en secuencia dan números distintos y los dos son correctos: el
    panel midió **1,36 eps** entre dos órdenes de reducción de numpy. Un umbral
    atado al eps suspende a un kernel sano, y por eso `tolerancia_relativa` es
    un parámetro con un número medido detrás y no una constante heredada.
    """

    __slots__ = ("_gfx", "_layout", "_pipeline", "grupos", "workgroup")

    #: Tolerancia relativa declarada de ESTE kernel. Medida contra el control
    #: nulo (dos órdenes de suma en numpy sobre los mismos datos), con margen:
    #: el árbol de la GPU no es ninguno de los dos órdenes de numpy.
    TOLERANCIA_RELATIVA = 1e-5

    def __init__(self, gfx, *, workgroup: int = WORKGROUP) -> None:
        self._gfx = gfx
        self.workgroup = int(workgroup)
        # La reducción en árbol divide el paso por dos hasta llegar a cero, y con
        # división entera un tamaño que no sea potencia de dos **pierde sumandos
        # en silencio**: medido, w=96 sobre 2¹⁶+17 valores da 21.977,23 contra
        # 32.903,59, un tercio corto, con el dispatch válido y sin una sola
        # excepción. El docstring decía «log2(64) = 6 pasos» y documentaba una
        # invariante que el código no imponía (hallazgo 9 de la revisión).
        if self.workgroup < 1 or self.workgroup & (self.workgroup - 1):
            raise ValueError(
                f"workgroup {self.workgroup} no es potencia de dos: la reducción "
                f"en árbol perdería sumandos sin avisar"
            )
        self.grupos = 0
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
                Binding(slot=1, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
            )
        )
        self._pipeline = gfx.create_compute_pipeline(
            ComputePipelineDesc(
                shader_wgsl=_wgsl_suma(self.workgroup),
                bind_layouts=(self._layout,),
                label="suma-f32",
            )
        )

    def preparar(self, datos: np.ndarray):
        """Sube los datos y devuelve `(bind_group, buffer_salida, grupos)`.

        El número de grupos se calcula **con techo**: `(n + w - 1) // w`. Una
        división hacia abajo deja el último trozo sin sumar y no falla — da un
        total que casi está bien, que es peor que un error.
        """
        datos = np.ascontiguousarray(datos, dtype=np.float32)
        n = int(datos.size)
        self.grupos = (n + self.workgroup - 1) // self.workgroup
        entrada = self._gfx.create_buffer(
            data=datos, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="suma-in"
        )
        salida = self._gfx.create_buffer(
            size=self.grupos * 4,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
            label="suma-out",
        )
        grupo = self._gfx.create_bind_group(self._layout, (entrada, salida), label="suma")
        return grupo, salida, self.grupos

    def dispatch(self, compute_pass, grupo, grupos: int) -> None:
        compute_pass.set_pipeline(self._pipeline)
        compute_pass.set_bind_group(0, grupo)
        compute_pass.dispatch(grupos)

    def leer(self, salida) -> float:
        """Suma final. Los parciales por grupo se cierran en CPU: son
        `n/64` valores, y una segunda pasada en GPU costaría otro frame."""
        parciales = np.frombuffer(self._gfx.read_buffer(salida), dtype=np.float32)
        return float(np.sum(parciales.astype(np.float64)))


def _wgsl_pick(workgroup: int) -> str:
    return f"""
struct PickParams {{
    x: u32,
    y: u32,
    radio: u32,
    pad: u32,
}}
@group(0) @binding(0) var ids: texture_2d<u32>;
@group(0) @binding(1) var<uniform> params: PickParams;
@group(0) @binding(2) var<storage, read_write> salida: array<u32>;

@compute @workgroup_size({workgroup})
fn cs(@builtin(global_invocation_id) gid: vec3u) {{
    // Un solo hilo útil: la ventana es de unos pocos téxeles y repartirla entre
    // 64 hilos costaría más sincronización que trabajo. Lo que se ahorra aquí
    // no es cómputo, es **transferencia**: 8 bytes de vuelta en vez del buffer.
    if (gid.x != 0u) {{ return; }}
    let dims = textureDimensions(ids);
    let cx = min(params.x, dims.x - 1u);
    let cy = min(params.y, dims.y - 1u);
    salida[0] = textureLoad(ids, vec2u(cx, cy), 0).r;
    var encontrados = 0u;
    let r = i32(params.radio);
    for (var dy = -r; dy <= r; dy = dy + 1) {{
        for (var dx = -r; dx <= r; dx = dx + 1) {{
            let px = clamp(i32(cx) + dx, 0, i32(dims.x) - 1);
            let py = clamp(i32(cy) + dy, 0, i32(dims.y) - 1);
            if (textureLoad(ids, vec2u(u32(px), u32(py)), 0).r != 0u) {{
                encontrados = encontrados + 1u;
            }}
        }}
    }}
    salida[1] = encontrados;
}}
"""


class PickReduction:
    """El consumidor declarado del compute: el identificador bajo el cursor.

    Devuelve **8 bytes**: el identificador del téxel central y cuántos téxeles
    no vacíos hay en la ventana. El segundo no es decoración: distingue «no hay
    nada bajo el cursor» de «el pase de identificadores no escribió», que son
    el mismo cero leído desde CPU — el sabotaje (iii) del criterio C2.
    """

    __slots__ = ("_gfx", "_layout", "_params", "_pipeline", "_ub")

    def __init__(self, gfx, *, workgroup: int = WORKGROUP) -> None:
        self._gfx = gfx
        self._params = np.zeros(4, dtype=np.uint32)
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(
                    slot=0,
                    type=BindingType.TEXTURE_2D,
                    visibility=ShaderStage.COMPUTE,
                    # Una textura de enteros no se puede filtrar, y con el
                    # `sample_type` por omisión el bind group falla — el defecto
                    # que arrastraba desde la Fase 2.
                    sample_type=TextureSampleType.UINT,
                ),
                Binding(slot=1, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.COMPUTE),
                Binding(slot=2, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
            )
        )
        self._ub = gfx.create_buffer(
            size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="pick-params"
        )
        self._pipeline = gfx.create_compute_pipeline(
            ComputePipelineDesc(
                shader_wgsl=_wgsl_pick(workgroup),
                bind_layouts=(self._layout,),
                label="pick",
            )
        )

    @property
    def layout(self) -> BindGroupLayoutDesc:
        return self._layout

    @property
    def uniform(self):
        return self._ub

    def new_params_buffer(self):
        """Un uniforme propio, para quien necesite VARIAS consultas en un frame.

        El uniforme de esta clase es uno solo, y con una consulta por frame eso
        basta. Con varias en el mismo pase **no**: las escrituras de cola se
        aplican antes del command buffer, así que los N dispatch leen el último
        punto escrito y todos responden por la última pregunta. Medido sobre el
        slice: 2 de 4 respuestas equivocadas, en los dos órdenes, devolviendo un
        identificador vivo y plausible de otra consulta.
        """
        return self._gfx.create_buffer(
            size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="pick-params"
        )

    def apuntar(self, x: int, y: int, *, radio: int = 1, target=None) -> None:
        """Escribe el punto. `target` elige a QUÉ uniforme, no a cuál por omisión.

        Sin `target` escribe en el de la clase, que es el camino bloqueante de
        una consulta por frame. Con varias, cada una tiene que escribir en el
        suyo o se pisan dentro del mismo pase.
        """
        self._params[0] = max(int(x), 0)
        self._params[1] = max(int(y), 0)
        self._params[2] = max(int(radio), 0)
        self._gfx.write_buffer(self._ub if target is None else target, self._params)

    def dispatch(self, compute_pass, grupo) -> None:
        compute_pass.set_pipeline(self._pipeline)
        compute_pass.set_bind_group(0, grupo)
        compute_pass.dispatch(1)

    def leer(self, salida) -> tuple[int, int]:
        datos = np.frombuffer(self._gfx.read_buffer(salida, size=8), dtype=np.uint32)
        return int(datos[0]), int(datos[1])


__all__ = ["WORKGROUP", "PickReduction", "SumReduction"]
