"""Bloom HDR real en GPU (L3): pirámide de *downsample*/*upsample* en ``RGBA16_FLOAT``.

Construye una cadena de niveles reducidos (``1/2``, ``1/4``, ``1/8``, ...) a
partir de un target HDR de escena:

1. **Prefiltro (*soft-knee*):** extrae solo los píxeles por encima del umbral
   de luminancia con transición suave y peso de Karis para evitar destellos.
2. **Downsample:** filtro de tienda de 5 muestras entre niveles consecutivos.
3. **Upsample:** filtro de tienda de 9 muestras que suma cada nivel fino con el
   resplandor acumulado del nivel inferior.

Se integra con :class:`~engine.render.post.TonemapFeature` a través del hook
``prepare_post`` de :class:`~engine.render.feature.RenderFeature`, de modo que
se ejecuta siempre **después** de ``SCENE`` y **antes** de ``POST`` sin añadir
copias a resolución completa.
"""

from __future__ import annotations

import numpy as np

from engine.render.fullscreen import FullscreenPass
from engine.rhi import (
    AddressMode,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    FilterMode,
    Frame,
    LoadOp,
    SamplerDesc,
    ShaderStage,
    StoreOp,
    Texture,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
)

DEFAULT_BLOOM_THRESHOLD = 0.85
DEFAULT_BLOOM_KNEE = 0.5
DEFAULT_BLOOM_INTENSITY = 0.35
DEFAULT_BLOOM_LEVELS = 4

_WGSL_PREFILTER = """
struct Params {
  threshold: f32,
  knee: f32,
  texel_x: f32,
  texel_y: f32,
}
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var src: texture_2d<f32>;
@group(0) @binding(2) var samp: sampler;

fn luma(c: vec3f) -> f32 {
  return dot(c, vec3f(0.2126, 0.7152, 0.0722));
}

fn karis(c: vec3f) -> f32 {
  return 1.0 / (1.0 + luma(c));
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  let d = vec2f(params.texel_x, params.texel_y) * 0.5;
  let c0 = max(textureSample(src, samp, st + vec2f(-d.x, -d.y)).rgb, vec3f(0.0));
  let c1 = max(textureSample(src, samp, st + vec2f( d.x, -d.y)).rgb, vec3f(0.0));
  let c2 = max(textureSample(src, samp, st + vec2f(-d.x,  d.y)).rgb, vec3f(0.0));
  let c3 = max(textureSample(src, samp, st + vec2f( d.x,  d.y)).rgb, vec3f(0.0));
  let w0 = karis(c0);
  let w1 = karis(c1);
  let w2 = karis(c2);
  let w3 = karis(c3);
  let avg = (c0 * w0 + c1 * w1 + c2 * w2 + c3 * w3) / max(w0 + w1 + w2 + w3, 1e-5);

  let br = max(max(avg.r, avg.g), avg.b);
  let knee = max(params.threshold * params.knee, 1e-5);
  let soft = clamp(br - params.threshold + knee, 0.0, 2.0 * knee);
  let soft_term = (soft * soft) / (4.0 * knee);
  let contrib = max(soft_term, br - params.threshold) / max(br, 1e-5);
  return vec4f(avg * contrib, 1.0);
}
"""

_WGSL_DOWNSAMPLE = """
struct Params {
  texel_x: f32,
  texel_y: f32,
  pad0: f32,
  pad1: f32,
}
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var src: texture_2d<f32>;
@group(0) @binding(2) var samp: sampler;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  let d = vec2f(params.texel_x, params.texel_y);
  var sum = textureSample(src, samp, st).rgb * 0.4;
  sum += textureSample(src, samp, st + vec2f(-d.x, -d.y)).rgb * 0.15;
  sum += textureSample(src, samp, st + vec2f( d.x, -d.y)).rgb * 0.15;
  sum += textureSample(src, samp, st + vec2f(-d.x,  d.y)).rgb * 0.15;
  sum += textureSample(src, samp, st + vec2f( d.x,  d.y)).rgb * 0.15;
  return vec4f(max(sum, vec3f(0.0)), 1.0);
}
"""

_WGSL_UPSAMPLE = """
struct Params {
  texel_x: f32,
  texel_y: f32,
  weight: f32,
  pad0: f32,
}
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var low_src: texture_2d<f32>;
@group(0) @binding(2) var base_src: texture_2d<f32>;
@group(0) @binding(3) var samp: sampler;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  let d = vec2f(params.texel_x, params.texel_y);
  var glow = textureSample(low_src, samp, st + vec2f(-d.x, -d.y)).rgb * (1.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f( 0.0, -d.y)).rgb * (2.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f( d.x, -d.y)).rgb * (1.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f(-d.x,  0.0)).rgb * (2.0 / 16.0);
  glow += textureSample(low_src, samp, st).rgb * (4.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f( d.x,  0.0)).rgb * (2.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f(-d.x,  d.y)).rgb * (1.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f( 0.0,  d.y)).rgb * (2.0 / 16.0);
  glow += textureSample(low_src, samp, st + vec2f( d.x,  d.y)).rgb * (1.0 / 16.0);
  let base = textureSample(base_src, samp, st).rgb;
  return vec4f(max(base + glow * params.weight, vec3f(0.0)), 1.0);
}
"""


class BloomPipeline:
    """Pirámide HDR de *bloom* reutilizable para cualquier escena con ``RGBA16_FLOAT``."""

    __slots__ = (
        "_down_passes",
        "_down_ubs",
        "_gfx",
        "_mips",
        "_prefilter_pass",
        "_prefilter_ub",
        "_sampler",
        "_sizes",
        "_source",
        "_up_passes",
        "_up_targets",
        "_up_ubs",
        "intensity",
        "knee",
        "levels",
        "threshold",
    )

    def __init__(
        self,
        gfx,
        source,
        *,
        threshold: float = DEFAULT_BLOOM_THRESHOLD,
        knee: float = DEFAULT_BLOOM_KNEE,
        intensity: float = DEFAULT_BLOOM_INTENSITY,
        levels: int = DEFAULT_BLOOM_LEVELS,
    ) -> None:
        if source.format is not TextureFormat.RGBA16_FLOAT:
            raise ValueError(
                f"BloomPipeline requiere origen RGBA16_FLOAT, recibió {source.format.name}"
            )
        if threshold < 0.0:
            raise ValueError(f"threshold={threshold}: debe ser >= 0")
        if not 0.0 <= knee <= 1.0:
            raise ValueError(f"knee={knee}: debe estar en [0, 1]")
        if intensity < 0.0:
            raise ValueError(f"intensity={intensity}: debe ser >= 0")
        if not 1 <= levels <= 6:
            raise ValueError(f"levels={levels}: debe estar en [1, 6]")

        self._gfx = gfx
        self._source = source
        self.threshold = float(threshold)
        self.knee = float(knee)
        self.intensity = float(intensity)
        self.levels = int(levels)
        self._sampler = gfx.create_sampler(
            SamplerDesc(
                filter=FilterMode.LINEAR,
                mip_filter=FilterMode.LINEAR,
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
            )
        )
        self._mips: list[Texture] = []
        self._up_targets: list[Texture] = []
        self._sizes: list[tuple[int, int]] = []
        self._prefilter_ub = gfx.create_buffer(
            size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="bloom-pre"
        )
        self._down_ubs = [
            gfx.create_buffer(
                size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label=f"bloom-d{i}"
            )
            for i in range(self.levels - 1)
        ]
        self._up_ubs = [
            gfx.create_buffer(
                size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label=f"bloom-u{i}"
            )
            for i in range(self.levels - 1)
        ]
        self._prefilter_pass: FullscreenPass | None = None
        self._down_passes: list[FullscreenPass] = []
        self._up_passes: list[FullscreenPass] = []
        self._allocate(source.width, source.height)
        self._build_passes()

    @property
    def texture(self) -> Texture:
        """Textura final de resplandor HDR (resolución ``1/2`` del origen)."""
        return self._up_targets[0] if self._up_targets else self._mips[0]

    def _allocate(self, width: int, height: int) -> None:
        self._mips = []
        self._up_targets = []
        self._sizes = []
        w, h = max(1, width), max(1, height)
        for i in range(self.levels):
            w = max(1, w // 2)
            h = max(1, h // 2)
            self._sizes.append((w, h))
            self._mips.append(
                self._gfx.create_texture(
                    width=w,
                    height=h,
                    format=TextureFormat.RGBA16_FLOAT,
                    usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED,
                    label=f"bloom-mip-{i}",
                )
            )
        # Objetivos de subida desde nivel levels-2 hasta 0.
        for i in range(self.levels - 1):
            w, h = self._sizes[i]
            self._up_targets.append(
                self._gfx.create_texture(
                    width=w,
                    height=h,
                    format=TextureFormat.RGBA16_FLOAT,
                    usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED,
                    label=f"bloom-up-{i}",
                )
            )

    def _build_passes(self) -> None:
        pre_bindings = (
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            Binding(slot=1, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
            Binding(slot=2, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
        )
        self._prefilter_pass = FullscreenPass(
            self._gfx,
            fragment_wgsl=_WGSL_PREFILTER,
            bindings=pre_bindings,
            entries=(self._prefilter_ub, (self._source.texture, TextureViewDesc()), self._sampler),
            color_format=TextureFormat.RGBA16_FLOAT,
            label="bloom-prefilter",
        )
        self._down_passes = [
            FullscreenPass(
                self._gfx,
                fragment_wgsl=_WGSL_DOWNSAMPLE,
                bindings=pre_bindings,
                entries=(self._down_ubs[i], (self._mips[i], TextureViewDesc()), self._sampler),
                color_format=TextureFormat.RGBA16_FLOAT,
                label=f"bloom-down-{i}",
            )
            for i in range(self.levels - 1)
        ]
        up_bindings = (
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            Binding(slot=1, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
            Binding(slot=2, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
            Binding(slot=3, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
        )
        self._up_passes = []
        for i in range(self.levels - 1):
            low = self._mips[-1] if i == self.levels - 2 else self._up_targets[i + 1]
            self._up_passes.append(
                FullscreenPass(
                    self._gfx,
                    fragment_wgsl=_WGSL_UPSAMPLE,
                    bindings=up_bindings,
                    entries=(
                        self._up_ubs[i],
                        (low, TextureViewDesc()),
                        (self._mips[i], TextureViewDesc()),
                        self._sampler,
                    ),
                    color_format=TextureFormat.RGBA16_FLOAT,
                    label=f"bloom-up-{i}",
                )
            )

    def resize(self, width: int, height: int) -> None:
        """Recrea los mipmaps cuando cambia el tamaño del target HDR de origen."""
        if not width or not height:
            return
        self._allocate(width, height)
        self._rebind()

    def _rebind(self) -> None:
        assert self._prefilter_pass is not None
        self._prefilter_pass.rebind(
            (self._prefilter_ub, (self._source.texture, TextureViewDesc()), self._sampler)
        )
        for i, p in enumerate(self._down_passes):
            p.rebind((self._down_ubs[i], (self._mips[i], TextureViewDesc()), self._sampler))
        for i, p in enumerate(self._up_passes):
            low = self._mips[-1] if i == self.levels - 2 else self._up_targets[i + 1]
            p.rebind(
                (
                    self._up_ubs[i],
                    (low, TextureViewDesc()),
                    (self._mips[i], TextureViewDesc()),
                    self._sampler,
                )
            )

    def _upload_params(self) -> None:
        src_w = max(1, self._source.width)
        src_h = max(1, self._source.height)
        buf = np.array(
            [self.threshold, self.knee, 1.0 / src_w, 1.0 / src_h],
            dtype=np.float32,
        )
        self._gfx.write_buffer(self._prefilter_ub, buf)
        for i, ub in enumerate(self._down_ubs):
            w, h = self._sizes[i]
            buf[0], buf[1], buf[2], buf[3] = 1.0 / w, 1.0 / h, 0.0, 0.0
            self._gfx.write_buffer(ub, buf)
        for i, ub in enumerate(self._up_ubs):
            lw, lh = self._sizes[i + 1]
            buf[0], buf[1], buf[2], buf[3] = 1.0 / lw, 1.0 / lh, 0.85, 0.0
            self._gfx.write_buffer(ub, buf)

    def render_pyramid(self, frame: Frame) -> None:
        """Ejecuta prefiltro, *downsample* y *upsample* sobre ``frame``."""
        assert self._prefilter_pass is not None
        self._upload_params()

        # Sin etiqueta en los pases intermedios para no saturar MAX_TIMESTAMP_PASSES.
        rp = frame.render_pass(
            colors=(ColorAttachment(target=self._mips[0], load=LoadOp.CLEAR, store=StoreOp.STORE),),
            depth=None,
            label="",
        )
        self._prefilter_pass.draw(rp)
        rp.end()

        for i, p in enumerate(self._down_passes):
            rp = frame.render_pass(
                colors=(
                    ColorAttachment(
                        target=self._mips[i + 1], load=LoadOp.CLEAR, store=StoreOp.STORE
                    ),
                ),
                depth=None,
                label="",
            )
            p.draw(rp)
            rp.end()

        for i in range(self.levels - 2, -1, -1):
            rp = frame.render_pass(
                colors=(
                    ColorAttachment(
                        target=self._up_targets[i], load=LoadOp.CLEAR, store=StoreOp.STORE
                    ),
                ),
                depth=None,
                label="",
            )
            self._up_passes[i].draw(rp)
            rp.end()

    def close(self) -> None:
        self._mips.clear()
        self._up_targets.clear()


__all__ = [
    "DEFAULT_BLOOM_INTENSITY",
    "DEFAULT_BLOOM_KNEE",
    "DEFAULT_BLOOM_LEVELS",
    "DEFAULT_BLOOM_THRESHOLD",
    "BloomPipeline",
]
