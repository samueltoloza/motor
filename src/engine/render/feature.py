"""Contrato de una feature de render (L3).

Una feature es la unidad que el `Engine` orquesta dentro del frame abierto:
primero **extrae** (sube datos del ECS a la GPU), luego **dibuja**. Ambas
fases ocurren con un frame de la RHI ya abierto, de modo que su tráfico
queda contabilizado en ``RhiFrameStats`` — el diseño original las ejecutaba
antes de ``begin_frame()`` y todo el tráfico de instancias era invisible.
"""

from abc import ABC, abstractmethod

from engine.ecs import World
from engine.rhi import Frame, RenderPass, TextureFormat


class RenderFeature(ABC):
    """Extrae del mundo y dibuja. La instancia posee su `gfx` (L3→L0)."""

    @abstractmethod
    def build(self, world: World, color_format: TextureFormat) -> None:
        """Crea recursos GPU y liga queries. Se llama una vez, tras poblar."""

    @abstractmethod
    def extract(self, frame: Frame) -> int:
        """Sube al GPU lo que este frame necesita. Devuelve bytes escritos."""

    @abstractmethod
    def render(self, render_pass: RenderPass) -> None:
        """Emite comandos de dibujo."""

    def close(self) -> None:  # noqa: B027 — hook opcional
        """Libera lo que haga falta. Los recursos GPU mueren por refcount."""
