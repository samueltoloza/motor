"""Contrato de una feature de render (L3).

Una feature es la unidad que el `Engine` orquesta dentro del frame abierto:
primero **extrae** (sube datos del ECS a la GPU), luego **dibuja**. Ambas
fases ocurren con un frame de la RHI ya abierto, de modo que su tráfico
queda contabilizado en ``RhiFrameStats`` — el diseño original las ejecutaba
antes de ``begin_frame()`` y todo el tráfico de instancias era invisible.

Desde el subsistema 0 de la Fase 10, una feature además **declara su etapa** y
recibe en ``build`` un `RenderDestination` completo en vez de un solo formato de
color. Las dos cosas son la misma corrección: antes, dónde y sobre qué dibujaba
una feature lo decidía el orden de ``add_feature`` y un único formato global, y
ninguna de las dos decisiones estaba escrita en ninguna parte.
"""

from abc import ABC, abstractmethod
from typing import ClassVar

from engine.ecs import World
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage, StageMismatch
from engine.rhi import Frame, RenderPass


class RenderFeature(ABC):
    """Extrae del mundo y dibuja. La instancia posee su `gfx` (L3→L0)."""

    #: Dónde dibuja. Es un dato de la clase, no del orden de registro.
    stage: ClassVar[RenderStage] = RenderStage.SCENE

    @abstractmethod
    def build(self, world: World, destination: RenderDestination) -> None:
        """Crea recursos GPU y liga queries. Se llama una vez, tras poblar.

        ``destination`` describe el target de **su etapa**: tupla de formatos de
        color y formato de profundidad. Los pipelines se hornean con ellos.
        """

    @abstractmethod
    def extract(self, frame: Frame) -> int:
        """Sube al GPU lo que este frame necesita. Devuelve bytes escritos."""

    @abstractmethod
    def render(self, render_pass: RenderPass) -> None:
        """Emite comandos de dibujo."""

    def own_destination(self, width: int, height: int) -> RenderDestination | None:
        """El destino de una feature PRE-SCENE, que es suyo y no del motor.

        Un shadow map no tiene el formato ni el tamaño del framebuffer, así que
        el Engine no puede inventárselo: se lo pregunta. Devolver `None` en
        etapa PRE-SCENE es un error de composición y `start()` lo dice.
        """
        return None

    def pass_target(self, frame: Frame) -> DeclaredPass | None:
        """Attachments del pase propio. Obligatorio en PRE-SCENE, nulo si no.

        Se pide por frame porque la textura de destino puede haberse recreado
        (redimensionado), y un attachment cacheado apuntaría a la anterior.
        """
        return None

    def prepare_post(self, frame: Frame) -> None:  # noqa: B027 — hook opcional
        """Ejecuta pases offscreen entre SCENE y POST (p. ej. bloom HDR)."""

    def resize(self, width: int, height: int) -> None:  # noqa: B027 — hook opcional
        """El framebuffer cambió de tamaño. Recrear targets propios."""

    def render_in(self, render_pass: RenderPass, stage: RenderStage) -> None:
        """Punto por el que el Engine llama a `render`, con la etapa verificada.

        La verificación cuesta una comparación por pase y por feature —no por
        draw— y es lo único que convierte el sabotaje del criterio C0 (dos
        features con las etapas intercambiadas) en un fallo audible: antes,
        dibujar en la etapa equivocada no era detectable porque no había etapas.
        """
        if stage is not self.stage:
            raise StageMismatch(
                f"{type(self).__name__} declara etapa {self.stage.name} y se le "
                f"pidió dibujar en {stage.name}"
            )
        self.render(render_pass)

    def close(self) -> None:  # noqa: B027 — hook opcional
        """Libera lo que haga falta. Los recursos GPU mueren por refcount."""
