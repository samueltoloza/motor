"""Secuencia de pases y destino de escena (L3) — subsistema 0 de la Fase 10.

Existe porque el panel lo demostró obligatorio: `Engine.step()` abría **un**
pase fijo contra el backbuffer y entregaba **un** formato a todas las features.
Con eso, sombras (que necesitan un pase propio ANTES de la escena), post-proceso
(que necesita uno DESPUÉS) y PBR (que necesita que la escena viva en un target
HDR) no tenían dónde ejecutarse; y el orden de dibujo salía del orden de
`add_feature`, que no estaba declarado en ningún sitio y cuyo incumplimiento
fallaba en silencio.

Las tres piezas de aquí son la declaración:

- `RenderStage` — dónde dibuja una feature. Es un dato de la feature, no del
  orden en que alguien la registró.
- `RenderDestination` — a qué está dibujando: **tupla** de formatos de color (el
  MRT de identificadores del picking necesita dos) y formato de profundidad.
  Un pipeline con el formato equivocado no es lento: WebGPU lo rechaza.
- `PassSequence` — el plan del frame, compuesto una vez fuera del bucle y
  comparable contra lo que de verdad se ejecutó (criterio C0).
"""

import enum
from dataclasses import dataclass

from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat


class StageMismatch(RuntimeError):
    """Una feature intentó dibujar en una etapa que no es la suya.

    Antes del subsistema 0 esto no era un error: era el comportamiento normal,
    porque no había etapas y todo caía en el único pase que abría el Engine.
    """


class RenderStage(enum.IntEnum):
    """Las tres etapas del frame, en orden de ejecución.

    `IntEnum` y no `Enum` porque el orden **es** la semántica: la secuencia se
    compone ordenando por este valor, y un `<` entre etapas tiene que significar
    «antes que».
    """

    PRE_SCENE = 0  # offscreen: shadow maps, prepases de profundidad, ids
    SCENE = 1  # el pase principal, sobre el target parametrizable
    POST = 2  # sobre el backbuffer: tone mapping, HUD, blits


@dataclass(slots=True, frozen=True, kw_only=True)
class RenderDestination:
    """A qué dibuja una etapa: formatos horneados en el pipeline, y tamaño.

    `color_formats` es **tupla** por el MRT: el pase de identificadores del
    picking escribe color y `R32_UINT` a la vez, y un solo formato no puede
    describirlo. `color_format` sigue disponible para el caso de uno.
    """

    color_formats: tuple[TextureFormat, ...]
    depth: TextureFormat | None = TextureFormat.DEPTH32_FLOAT
    width: int = 0
    height: int = 0

    def __post_init__(self) -> None:
        if not self.color_formats and self.depth is None:
            raise ValueError("RenderDestination sin targets: ni color ni profundidad")
        for fmt in self.color_formats:
            if fmt.is_depth:
                raise ValueError(f"{fmt.name} es de profundidad: no vale como color")
        if self.depth is not None and not self.depth.is_depth:
            raise ValueError(f"{self.depth.name} no es un formato de profundidad")

    @property
    def color_format(self) -> TextureFormat:
        """El único formato de color. Lanza si el destino es un MRT."""
        if len(self.color_formats) != 1:
            raise ValueError(
                f"el destino tiene {len(self.color_formats)} formatos de color: "
                f"usa color_formats, no color_format"
            )
        return self.color_formats[0]

    @property
    def is_hdr(self) -> bool:
        return TextureFormat.RGBA16_FLOAT in self.color_formats

    @classmethod
    def of_color(
        cls,
        fmt: TextureFormat,
        *,
        depth: TextureFormat | None = TextureFormat.DEPTH32_FLOAT,
        width: int = 0,
        height: int = 0,
    ) -> RenderDestination:
        """Atajo para el caso de un solo color, que es la mayoría."""
        return cls(color_formats=(fmt,), depth=depth, width=width, height=height)


@dataclass(slots=True, frozen=True, kw_only=True)
class DeclaredPass:
    """Los attachments concretos de un pase PRE-SCENE, por frame.

    Una feature de PRE-SCENE posee su destino (su shadow map, su buffer de ids),
    así que es ella quien lo declara; el Engine solo abre el pase. Los
    attachments se piden por frame porque la textura puede haberse recreado tras
    un redimensionado.
    """

    label: str
    colors: tuple[ColorAttachment, ...] = ()
    depth: DepthAttachment | None = None

    def __post_init__(self) -> None:
        if not self.label:
            raise ValueError("un DeclaredPass sin label no se puede medir ni verificar")
        if not self.colors and self.depth is None:
            raise ValueError(f"el pase {self.label!r} no tiene attachments")


@dataclass(slots=True, frozen=True, kw_only=True)
class SequenceStep:
    """Un pase del plan: su etiqueta, su etapa y quién dibuja dentro."""

    label: str
    stage: RenderStage
    features: tuple

    @property
    def signature(self) -> tuple[str, int]:
        """Lo que el criterio C0 compara. Etiqueta y etapa, no identidad."""
        return (self.label, int(self.stage))


@dataclass(slots=True, frozen=True)
class PassSequence:
    """El plan del frame: pasos en el orden en que se van a ejecutar.

    Se compone **una vez**, en `start()`, y el frame la recorre. Su valor no es
    la composición —eso ya lo hacía el bucle de `add_feature`— sino que existe
    un objeto que se puede comparar contra la ejecución real.
    """

    steps: tuple[SequenceStep, ...]

    @property
    def signatures(self) -> tuple[tuple[str, int], ...]:
        return tuple(step.signature for step in self.steps)

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(step.label for step in self.steps)

    def __len__(self) -> int:
        return len(self.steps)

    def __iter__(self):
        return iter(self.steps)


def compose_sequence(
    features,
    *,
    scene_label: str = "scene",
    post_label: str = "post",
) -> PassSequence:
    """Ordena las features por su etapa declarada y arma el plan.

    - PRE-SCENE: **un pase por feature**, con su propio destino. Son destinos
      distintos (un shadow map no comparte attachment con un buffer de ids), así
      que agruparlas sería mentir sobre lo que se ejecuta.
    - SCENE: **un** pase compartido sobre el target de escena.
    - POST: **un** pase compartido sobre el backbuffer.

    El orden **dentro** de una etapa es el de registro, y eso sí es un contrato
    declarado: el HUD se dibuja sobre el tone mapping porque va después en POST.
    Lo que deja de decidir el registro es la etapa.
    """
    unknown = [f for f in features if f.stage not in RenderStage]
    if unknown:
        raise StageMismatch(
            f"features con etapa no declarada: {[type(f).__name__ for f in unknown]}"
        )
    pre = [f for f in features if f.stage is RenderStage.PRE_SCENE]
    scene = [f for f in features if f.stage is RenderStage.SCENE]
    post = [f for f in features if f.stage is RenderStage.POST]

    steps: list[SequenceStep] = []
    # Sembrado con los dos labels fijos: una feature PRE-ESCENA que se llame
    # `scene` o `post` pasaba el compose y reventaba con `RhiValidationError` en
    # el primer frame, ya con el frame abierto. Ruidoso, pero el sitio para
    # negarse es aquí (hallazgo 15 de la revisión).
    seen: set[str] = {scene_label, post_label}
    for feature in pre:
        label = getattr(feature, "pass_label", None) or type(feature).__name__.lower()
        if label in seen:
            # La RHI ya rechaza labels duplicados dentro de un frame, pero ahí
            # el fallo llega con el frame abierto: mejor negarse al componer.
            raise StageMismatch(f"dos pases PRE-SCENE comparten label {label!r}")
        seen.add(label)
        steps.append(SequenceStep(label=label, stage=RenderStage.PRE_SCENE, features=(feature,)))
    # El pase de escena se abre SIEMPRE, aunque no haya features: sin él, el
    # target de escena se queda sin limpiar y el post presenta lo que hubiera
    # antes —o, en un target recién creado, ceros—. Condicionarlo a que haya
    # features de escena costó exactamente eso en la primera pasada de esta
    # implementación: pantalla en negro, tres pases declarados y dos ejecutados.
    steps.append(SequenceStep(label=scene_label, stage=RenderStage.SCENE, features=tuple(scene)))
    if post:
        steps.append(SequenceStep(label=post_label, stage=RenderStage.POST, features=tuple(post)))
    return PassSequence(tuple(steps))
