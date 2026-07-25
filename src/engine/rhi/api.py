"""Tipos públicos de la RHI (L0) — sin dependencia de wgpu.

El diseño de tres niveles del ADR-0003 empieza aquí: ``FeatureBit`` es el
nivel intermedio (capacidades consultables con fallback); el escape hatch por
backend llegará con el render graph, nunca antes.
"""

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass

type ClearColor = tuple[float, float, float, float]


class FeatureBit(enum.Flag):
    """Capacidades opcionales relevantes para el renderer GPU-driven.

    Los nombres son del dominio del motor, no de wgpu: el mapeo desde el
    backend es responsabilidad exclusiva de este (``_wgpu.map_features``).
    Medido en Fase 1 (spike S2): la máquina de desarrollo expone TIMESTAMP_QUERY,
    PUSH_CONSTANTS, INDIRECT_FIRST_INSTANCE, MULTI_DRAW_INDIRECT_COUNT y
    BINDING_ARRAY_PARTIAL; mesh shading y binding arrays completos, no.
    """

    NONE = 0
    TIMESTAMP_QUERY = enum.auto()
    PUSH_CONSTANTS = enum.auto()
    MULTI_DRAW_INDIRECT = enum.auto()
    MULTI_DRAW_INDIRECT_COUNT = enum.auto()
    INDIRECT_FIRST_INSTANCE = enum.auto()
    TEXTURE_BINDING_ARRAY = enum.auto()
    BUFFER_BINDING_ARRAY = enum.auto()
    BINDING_ARRAY_PARTIAL = enum.auto()
    MESH_SHADER = enum.auto()


@dataclass(slots=True, frozen=True)
class AdapterDescription:
    """Identidad y capacidades del adaptador gráfico activo."""

    name: str
    backend: str
    adapter_type: str
    features: FeatureBit

    def supports(self, required: FeatureBit) -> bool:
        return (self.features & required) == required


class GraphicsContext(ABC):
    """Contexto gráfico ligado a una ventana: device + superficie.

    Contrato v0. ``render_clear`` es la operación completa de un frame
    (adquirir backbuffer, clear, submit, present) — suficiente para validar
    la cadena entera de presentación y medir su coste.

    Contratos de vida:
    - ``close()`` debe llamarse **antes** de destruir la ventana asociada
      (los ``with`` anidados ventana→contexto lo garantizan solos).
    - Tras ``close()``, ``render_clear``/``resize`` lanzan ``RuntimeError``.
    - Con la ventana minimizada (framebuffer 0x0) ``render_clear`` es un
      no-op silencioso: el frame se salta hasta que la superficie vuelva.
    """

    @property
    @abstractmethod
    def adapter(self) -> AdapterDescription: ...

    @abstractmethod
    def resize(self, width: int, height: int) -> None:
        """Notifica un cambio de tamaño del framebuffer."""

    @abstractmethod
    def render_clear(self, color: ClearColor) -> None:
        """Presenta un frame consistente en un clear del backbuffer."""

    @abstractmethod
    def close(self) -> None:
        """Libera device y superficie. Idempotente."""

    def __enter__(self) -> GraphicsContext:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
