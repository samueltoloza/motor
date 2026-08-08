"""engine.compute — L3: kernels de compute sobre la RHI.

Capa L3: consume L0 (`engine.rhi`). Aquí viven los kernels **del motor**, no la
maquinaria de compute: los tipos (`ComputePipelineDesc`, `ComputePass`,
`ShaderStage.COMPUTE`, `BindingType.STORAGE_BUFFER_RW`, `read_buffer`) son L0 y
están en `engine.rhi`, que es donde el diseño de la Fase 10 los pone.
"""

from engine.compute.kernels import WORKGROUP, PickReduction, SumReduction

__all__ = ["WORKGROUP", "PickReduction", "SumReduction"]
