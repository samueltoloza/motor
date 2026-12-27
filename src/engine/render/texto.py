"""Overlay de texto (L3): un draw para todo el frame.

Tres decisiones que vienen medidas del panel y **no son negociables**:

1. **`label()` solo ENCOLA; hay un único `flush()` al final del frame.** El eje
   que mueve el coste no es inmediato-contra-retenido: es **por-widget contra una
   pasada por frame**. Componer etiqueta a etiqueta cuesta **4,16×** y +0,144 ms,
   el 9,6 % de la partida «resto». El retenido, medido contra un inmediato
   vectorizado y a la tasa de cambio real del HUD (90,6 % de widgets a 20, 99,1 %
   a 200), es **7–29 % MÁS caro**: no empata, pierde.
2. **La RHI no expone mezcla alfa y esta fase no la añade.** El texto se compone
   **en el fragment shader contra el panel opaco**: `mix(panel, tinta, cobertura)`
   y sobrescribe. Error de centroide 0,013–0,020 px, contra 0,12–0,22 px del
   umbral duro con `discard`. Por eso los paneles se emiten **antes** que los
   glifos en el mismo draw: dentro de una llamada, el orden de primitivas se
   respeta por píxel.
3. **El overlay dibuja DENTRO del pase «escena», no en pase propio.** El pase de
   escena abre su `ColorAttachment` sin `load=`, y el defecto es `LoadOp.CLEAR`:
   un pase propio abierto en `extract()` —el truco de la Fase 8— lo borraría el
   pase de escena inmediatamente después. **Y el overlay va el ÚLTIMO en el orden
   de registro de features**, que hoy no está declarado en ningún sitio y cuyo
   incumplimiento falla en silencio.
"""

import numpy as np

from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.passes import RenderDestination
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    CullMode,
    DepthState,
    FilterMode,
    Frame,
    PipelineDesc,
    RenderPass,
    SamplerDesc,
    ShaderStage,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
)
from engine.text import Fuente

# Un quad por glifo, seis vértices, sin vertex buffer: las posiciones salen de
# `vertex_index` y los datos por instancia de un storage buffer.
VERTICES_POR_QUAD = 6

# Índice reservado: la instancia es un rectángulo sólido (el panel), no un glifo.
PANEL = -1.0

WGSL = """
struct Cfg {
  pantalla: vec4f,   // xy = tamano en px, zw = libres
  atlas:    vec4f,   // x = celda_px, y = columnas, z = filas, w = rango_em
  color:    vec4f,   // rgb tinta, a = px_por_em
  panel:    vec4f,   // rgb panel
};
@group(0) @binding(0) var<uniform> cfg: Cfg;
// Dos vec4 por instancia: (x, y, ancho, alto) y (glifo, 0, 0, 0). El glifo no
// cabia en el primero, y meter el alto del panel en un hueco del uniform era
// exactamente el tipo de atajo que la revision adversarial devuelve.
@group(0) @binding(1) var<storage, read> inst: array<vec4f>;
@group(0) @binding(2) var atlas: texture_2d<f32>;
@group(0) @binding(3) var muestreador: sampler;

struct VSOut {
  @builtin(position) clip: vec4f,
  @location(0) uv: vec2f,
  @location(1) @interpolate(flat) glifo: f32,
  @location(2) @interpolate(flat) tam: vec2f,
};

@vertex
fn vs(@builtin(vertex_index) v: u32, @builtin(instance_index) i: u32) -> VSOut {
  // inst[i] = (x_px, y_px, ancho_px o px_em, glifo). Para un panel, z e w
  // llevan ancho y alto en px y el glifo vale PANEL.
  let d = inst[i * 2u];
  let g = inst[i * 2u + 1u].x;
  var esq = array<vec2f, 6>(
    vec2f(0.0, 0.0), vec2f(1.0, 0.0), vec2f(0.0, 1.0),
    vec2f(0.0, 1.0), vec2f(1.0, 0.0), vec2f(1.0, 1.0)
  );
  let e = esq[v];
  let tam = vec2f(d.z, d.w);
  let px = d.xy + e * tam;
  // Pixeles -> clip. Origen arriba a la izquierda.
  let ndc = vec2f(px.x / cfg.pantalla.x * 2.0 - 1.0, 1.0 - px.y / cfg.pantalla.y * 2.0);
  var out: VSOut;
  out.clip = vec4f(ndc, 0.0, 1.0);
  out.uv = e;
  out.glifo = g;
  out.tam = tam;
  return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  if (in.glifo < -0.5) {
    return vec4f(cfg.panel.rgb, 1.0);
  }
  let cols = cfg.atlas.y;
  let filas = cfg.atlas.z;
  let idx = in.glifo;
  let col = floor(idx % cols);
  let fil = floor(idx / cols);
  let st = (vec2f(col, fil) + in.uv) / vec2f(cols, filas);
  let v = textureSample(atlas, muestreador, st).r;
  // El byte codifica el SDF en em: v = 0,5 + sdf/(2*rango).
  let sdf_em = (v - 0.5) * 2.0 * cfg.atlas.w;
  // Cobertura a partir del SDF y del cuerpo actual: por eso UN atlas sirve para
  // todos los tamanos.
  let cobertura = clamp(0.5 + sdf_em * cfg.color.a, 0.0, 1.0);
  // SIN mezcla alfa: se compone contra el panel opaco y se sobrescribe.
  return vec4f(mix(cfg.panel.rgb, cfg.color.rgb, cobertura), 1.0);
}
"""


class TextOverlayFeature(RenderFeature):
    """Encola etiquetas y paneles, y los compone en un solo draw."""

    __slots__ = (
        "_atlas_info",
        "_bind",
        "_cached_margin",
        "_cached_revision",
        "_cached_size",
        "_cached_ui",
        "_cached_vertices",
        "_cap",
        "_celda",
        "_cfg",
        "_fuente",
        "_gfx",
        "_inst",
        "_layout",
        "_n",
        "_pipeline",
        "_sb",
        "_tex",
        "_ub",
        "alto",
        "ancho",
        "color",
        "descartes",
        "generaciones_atlas",
        "instances",
        "instancias",
        "panel",
        "px_em",
    )

    def __init__(
        self,
        gfx,
        *,
        ancho: int,
        alto: int,
        px_em: int = 18,
        capacidad: int = 4096,
        celda_atlas: int = 32,
        color: tuple[float, float, float] = (0.86, 0.92, 1.0),
        panel: tuple[float, float, float] = (0.03, 0.04, 0.06),
    ) -> None:
        self._gfx = gfx
        self.ancho = ancho
        self.alto = alto
        self.px_em = px_em
        self.color = color
        self.panel = panel
        self._fuente = Fuente()
        self._cap = capacidad
        # (x, y, tam, glifo) por instancia. Preasignado: el criterio D se mide
        # sobre el pico por frame, y un buffer que crece con la cadena asigna.
        self._inst = np.zeros((capacidad, 8), dtype=np.float32)
        self._cfg = np.zeros(16, dtype=np.float32)
        self._cached_ui = None
        self._cached_revision = -1
        self._cached_margin = self._cached_size = 0
        self._cached_vertices = None
        self._n = 0
        self.instancias = 0
        # El motor lee `instances` (ingles), no `instancias`. Publicar solo el
        # segundo hacia que `instancias_total` del slice contase CERO del HUD
        # --18.000 instancias perdidas en 600 frames-- y con ello el sabotaje
        # (iii) de esta fase, «abrio el pase y no emitio nada», quedaba
        # indistinguible de un HUD sano en el JSON.
        self.instances = 0
        # Etiquetas y rectangulos que NO se emitieron por falta de capacidad.
        # `label()` hacia `return` en silencio: 150 etiquetas de 40 glifos daban
        # 102 aceptadas y 48 PERDIDAS sin excepcion, sin log y sin contador. La
        # condicion es hoy inalcanzable --el HUD entregado ocupa 30 de 4.096--
        # pero un HUD que se desborda tiene que decirlo, no encogerse.
        self.descartes = 0
        # Contador del criterio E. `regeneraciones == 0` lo satisface un atlas
        # que no se construye NUNCA, y ese sistema entrega texto invisible; el
        # observable correcto es «se construyo exactamente una vez».
        self.generaciones_atlas = 0
        self._atlas_info = None
        self._celda = celda_atlas

    # -- construccion --------------------------------------------------------

    def build(self, world: World, destino: RenderDestination) -> None:
        gfx = self._gfx
        info = self._fuente.construir_atlas(self._celda)
        self.generaciones_atlas += 1
        self._atlas_info = info
        a = info["atlas"]
        # R8 sin comprimir y SIN cadena de mips: con BC1 las manchas conexas del
        # atlas pasan de 68 a 537 y el borde del glifo se mueve hasta 4,60 px, o
        # sea que el criterio A se cae solo; y los mips mezclan celdas vecinas.
        self._tex = gfx.create_texture(
            width=a.shape[1],
            height=a.shape[0],
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            label="atlas-texto",
        )
        rgba = np.zeros((a.shape[0], a.shape[1], 4), dtype=np.uint8)
        rgba[:, :, 0] = a
        rgba[:, :, 3] = 255
        gfx.write_texture(self._tex, rgba)
        self._ub = gfx.create_buffer(
            size=self._cfg.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="texto-cfg",
        )
        self._sb = gfx.create_buffer(
            size=self._inst.nbytes,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
            label="texto-inst",
        )
        muestreador = gfx.create_sampler(SamplerDesc(filter=FilterMode.LINEAR))
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER),
                Binding(slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.VERTEX),
                Binding(slot=2, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
                Binding(slot=3, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
            )
        )
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=WGSL,
                vertex_layouts=(),
                bind_layouts=(self._layout,),
                color_formats=destino.color_formats,
                # La profundidad **la decide el destino**, no esta feature. En
                # el pase de escena hay `DepthAttachment` y el HUD lo comparte
                # (pasa siempre, no escribe); en la etapa POST no hay ninguno, y
                # declarar profundidad allí hace que wgpu rechace el pipeline
                # contra el pase. Antes estaba clavado, así que el HUD **no
                # podía dibujarse después del tone mapping** — que es justo
                # donde tiene que ir para no pasar por la curva.
                depth=(
                    DepthState(compare=CompareFunction.ALWAYS, write=False)
                    if destino.depth is not None
                    else None
                ),
                # SIN descarte por cara. El quad se emite en coordenadas de
                # pantalla con la Y invertida, asi que su devanado queda de
                # espaldas y el defecto (CullMode.BACK) lo tiraba entero: el
                # fotograma salia NEGRO sin una sola advertencia.
                cull=CullMode.NONE,
                label="texto",
            )
        )
        self._bind = gfx.create_bind_group(
            self._layout,
            (self._ub, self._sb, (self._tex, TextureViewDesc()), muestreador),
            label="texto",
        )

    # -- API de encolado -----------------------------------------------------

    @classmethod
    def for_surface(cls, gfx, *, width: int, height: int, px_em: int = 18):
        """Crea un overlay con el tamaño lógico de la superficie."""
        return cls(gfx, ancho=width, alto=height, px_em=px_em)

    def clear(self) -> None:
        self._n = 0

    limpiar = clear

    @property
    def glyph_width(self):
        return self._fuente.avance * self.px_em

    def enqueue_widgets(self, ui, margin, paint):
        """Conservar un único lote de UI. Las etiquetas dinámicas se encolan aparte."""
        if (
            self._cached_ui is ui
            and self._cached_revision == ui.revision
            and self._cached_size == self.px_em
            and self._cached_margin == margin
        ):
            stop = self._n + len(self._cached_vertices)
            if stop <= self._cap:
                self._inst[self._n : stop] = self._cached_vertices
                self._n = stop
                return len(ui)
        start = self._n
        dropped = self.descartes
        count = paint(ui, self, margin)
        if self.descartes == dropped:
            self._cached_vertices = self._inst[start : self._n].copy()
            self._cached_size = self.px_em
            self._cached_margin = margin
            self._cached_revision = ui.revision
            self._cached_ui = ui
        return count

    def panel_rect(self, x: float, y: float, ancho: float, alto: float) -> None:
        """Encola un rectangulo sólido. Va ANTES que el texto que lo pisa."""
        if self._n >= self._cap:
            self.descartes += 1
            return
        self._inst[self._n] = (x, y, ancho, alto, PANEL, 0.0, 0.0, 0.0)
        self._n += 1

    def label(self, x: float, y: float, texto: str) -> None:
        """**Solo ENCOLA.** Componer aquí cuesta 4,16× (§4.4 del diseño)."""
        idx = self._fuente.indices(texto)
        # Los glifos sin tinta no se emiten, pero la pluma SI avanza por ellos:
        # las posiciones salen del indice original, no del compactado. Emitirlos
        # gastaba un quad por espacio --medido: 12 instancias para "SIM 1.07 MS",
        # que son panel mas los ONCE caracteres-- y dejaba el observable del
        # criterio B contando cosas que no se ven.
        pluma = np.arange(len(idx), dtype=np.float32)
        tinta = ~np.isin(idx, self._fuente.sin_tinta)
        idx, pluma = idx[tinta], pluma[tinta]
        n = len(idx)
        if n == 0:
            return
        if self._n + n > self._cap:
            self.descartes += 1
            return
        avance = self._fuente.avance * self.px_em
        destino = self._inst[self._n : self._n + n]
        destino[:, 0] = x + pluma * avance
        destino[:, 1] = y
        # El quad cubre UNA CELDA del atlas, que mide AVANCE em de lado, no
        # 1 em. Con px_em de lado el glifo salia escalado 1/0,714 y desplazado,
        # y el criterio A1 lo veia como un error que CRECIA con el cuerpo:
        # 2,43 px a 16, 3,95 a 24 y 5,11 a 32 -- la firma de un sesgo en em.
        lado = self._fuente.avance * self.px_em
        destino[:, 2] = lado
        destino[:, 3] = lado
        destino[:, 4] = idx
        destino[:, 5:] = 0.0
        self._n += n

    # -- frame ---------------------------------------------------------------

    def extract(self, frame: Frame) -> int:
        """El `flush()`: una escritura del buffer entero, una vez por frame."""
        gfx = self._gfx
        info = self._atlas_info
        # La ventana puede haber cambiado de tamano desde el frame anterior.
        # `ancho`/`alto` solo se escribian en __init__, y con `resizable` activo
        # por defecto el HUD se estiraba con otra relacion de aspecto sin aviso.
        tam = getattr(gfx, "surface_size", None)
        if tam is not None and tuple(tam) != (self.ancho, self.alto) and 0 not in tuple(tam):
            self.ancho, self.alto = int(tam[0]), int(tam[1])
        self._cfg[0] = self.ancho
        self._cfg[1] = self.alto
        self._cfg[4] = info["celda_px"]
        self._cfg[5] = info["columnas"]
        self._cfg[6] = info["filas"]
        self._cfg[7] = info["rango_em"]
        self._cfg[8:11] = self.color
        self._cfg[11] = self.px_em
        self._cfg[12:15] = self.panel
        gfx.write_buffer(self._ub, self._cfg)
        # Los glifos sin tinta (espacio) y los que no están en la fuente no se
        # emiten: el criterio B compara instancias contra glifos NO VACÍOS.
        vivos = self._inst[: self._n]
        gfx.write_buffer(self._sb, np.ascontiguousarray(vivos))
        self.instancias = self._n
        self.instances = self._n
        return int(vivos.nbytes + self._cfg.nbytes)

    def render(self, render_pass: RenderPass) -> None:
        if self._n == 0:
            return
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(0, self._bind)
        render_pass.draw(VERTICES_POR_QUAD, instances=self._n)
