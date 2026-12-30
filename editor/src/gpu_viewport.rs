//! Viewport 3D real en `wgpu`: mapa de sombras direccional 2048×2048 con 3×3 PCF,
//! MSAA 4× con *fallback* automático a 1×, entorno atmosférico dinámico, modos de
//! sombreado (PBR / Albedo / Normales), micro-rejilla triplanar, contorno Fresnel y ACES.

use crate::mesh::{GpuVertex, LineVertex, SceneMeshData};
use crate::scene::EnvironmentConfig;
use bytemuck::{Pod, Zeroable};
use egui_wgpu::{wgpu, RenderState};
use glam::{Mat4, Vec3};
use std::num::NonZeroU64;

const SHADOW_SIZE: u32 = 2048;
const COLOR_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Rgba8UnormSrgb;
const DEPTH_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Depth32Float;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ShadingMode {
    Pbr = 0,
    Albedo = 1,
    Normals = 2,
    Slope = 3,
    Surface = 4,
    Toon = 5,
    Clay = 6,
    XRay = 7,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PostFxConfig {
    pub exposure: f32,
    pub saturation: f32,
    pub vignette: f32,
}

impl Default for PostFxConfig {
    fn default() -> Self {
        Self {
            exposure: 1.0,
            saturation: 1.05,
            vignette: 0.16,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct RenderFx {
    pub post: PostFxConfig,
    pub procedural_tex: f32,
    pub compare_mode: Option<ShadingMode>,
    pub split_x_ndc: f32,
}

impl Default for RenderFx {
    fn default() -> Self {
        Self {
            post: PostFxConfig::default(),
            procedural_tex: 0.75,
            compare_mode: None,
            split_x_ndc: 0.0,
        }
    }
}

#[repr(C)]
#[derive(Clone, Copy, Debug, Pod, Zeroable)]
pub struct PointLightData {
    pub pos_radius: [f32; 4],
    pub color_intensity: [f32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable)]
struct FrameUniform {
    view_proj: [[f32; 4]; 4],
    inv_view_proj: [[f32; 4]; 4],
    light_view_proj: [[f32; 4]; 4],
    eye_pos: [f32; 4],
    sun_dir: [f32; 4],
    /// xyz = sky_color, w = sun_intensity
    sky_params: [f32; 4],
    /// x = shadows_enabled, y = microgrid_enabled, z = fog_density, w = shadow_texel
    flags: [f32; 4],
    /// x = shading_mode, y = time_sec, z = clouds_enabled, w = point_light_count
    mode_params: [f32; 4],
    /// x = water_enabled, y = water_level, z = procedural_tex_strength, w = compare_mode (-1 off)
    water_params: [f32; 4],
    /// x = exposure, y = saturation, z = vignette, w = split_x_ndc
    post_params: [f32; 4],
    point_lights_pos: [[f32; 4]; 8],
    point_lights_col: [[f32; 4]; 8],
}

const SKY_WGSL: &str = r#"
struct FrameUniform {
    view_proj: mat4x4<f32>,
    inv_view_proj: mat4x4<f32>,
    light_view_proj: mat4x4<f32>,
    eye_pos: vec4<f32>,
    sun_dir: vec4<f32>,
    sky_params: vec4<f32>,
    flags: vec4<f32>,
    mode_params: vec4<f32>,
    water_params: vec4<f32>,
    post_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) ndc: vec2<f32>,
};

@vertex
fn vs_sky(@builtin(vertex_index) vid: u32) -> VsOut {
    var pos = array<vec2<f32>, 3>(
        vec2<f32>(-1.0, -1.0),
        vec2<f32>(3.0, -1.0),
        vec2<f32>(-1.0, 3.0)
    );
    var out: VsOut;
    let p = pos[vid];
    out.clip = vec4<f32>(p, 1.0, 1.0);
    out.ndc = p;
    return out;
}

fn hash21(p: vec2<f32>) -> f32 {
    let q = fract(p * vec2<f32>(123.34, 456.21));
    let r = q + dot(q, q + 45.32);
    return fract(r.x * r.y);
}

fn vnoise(p: vec2<f32>) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let s = f * f * (3.0 - 2.0 * f);
    let a = hash21(i);
    let b = hash21(i + vec2<f32>(1.0, 0.0));
    let c = hash21(i + vec2<f32>(0.0, 1.0));
    let d = hash21(i + vec2<f32>(1.0, 1.0));
    return mix(mix(a, b, s.x), mix(c, d, s.x), s.y);
}

fn fbm_clouds(p: vec2<f32>) -> f32 {
    var v = 0.0;
    var amp = 0.5;
    var q = p;
    for (var i = 0; i < 4; i = i + 1) {
        v += amp * vnoise(q);
        q = q * 2.07 + vec2<f32>(11.3, 7.1);
        amp *= 0.5;
    }
    return v;
}

@fragment
fn fs_sky(in: VsOut) -> @location(0) vec4<f32> {
    let near_h = u.inv_view_proj * vec4<f32>(in.ndc, 0.0, 1.0);
    let far_h = u.inv_view_proj * vec4<f32>(in.ndc, 1.0, 1.0);
    let dir = normalize(far_h.xyz / far_h.w - near_h.xyz / near_h.w);
    let sun = normalize(u.sun_dir.xyz);

    let mid_col = u.sky_params.rgb;
    let zenith_col = mid_col * 0.36;
    let ground_col = mid_col * 0.24 + vec3<f32>(0.03, 0.035, 0.045);

    let up = clamp(dir.y, -1.0, 1.0);
    let horizon = pow(1.0 - abs(up), 5.0);

    var sky = select(
        mix(mid_col * 0.65, ground_col, smoothstep(0.0, -0.55, up)),
        mix(mid_col, zenith_col, pow(max(up, 0.0), 0.65)),
        up >= 0.0
    );
    let warm_glow = mix(mid_col * 1.4, vec3<f32>(0.92, 0.58, 0.32), clamp(1.0 - sun.y, 0.15, 0.9));
    sky += warm_glow * horizon * (0.28 + 0.32 * max(dot(dir, sun), 0.0));

    let sdot = max(dot(dir, sun), 0.0);
    let sun_halo = pow(sdot, 42.0) * 0.32 * (u.sky_params.w / 2.4);
    let sun_disk = smoothstep(0.9992, 0.99975, sdot) * 4.5 * (u.sky_params.w / 2.4);
    sky += vec3<f32>(1.0, 0.92, 0.78) * (sun_halo + sun_disk);

    // Estrellas procedurales, disco lunar y Aurora Boreal cuando el sol baja
    let night_t = clamp((0.36 - sun.y) / 0.28, 0.0, 1.0);
    if (night_t > 0.01 && dir.y > 0.02) {
        let s_uv = dir.xz / (dir.y + 0.35);
        let cell = floor(s_uv * 95.0);
        let f = fract(s_uv * 95.0) - vec2<f32>(0.5, 0.5);
        let rnd = hash21(cell);
        if (rnd > 0.986) {
            let twinkle = 0.65 + 0.35 * sin(u.mode_params.y * 2.5 + rnd * 120.0);
            let star = smoothstep(0.28, 0.04, length(f)) * twinkle;
            sky += vec3<f32>(0.85, 0.92, 1.0) * star * night_t * 2.2 * smoothstep(0.02, 0.18, dir.y);
        }
        let moon = normalize(vec3<f32>(-sun.x, max(abs(sun.y) + 0.24, 0.28), -sun.z));
        let mdot = max(dot(dir, moon), 0.0);
        let moon_disk = smoothstep(0.9985, 0.9993, mdot) * 2.4;
        let moon_halo = pow(mdot, 28.0) * 0.22;
        sky += vec3<f32>(0.76, 0.86, 1.0) * (moon_disk + moon_halo) * night_t;

        // Cintas de Aurora Boreal animadas en el hemisferio norte
        let t_aur = u.mode_params.y;
        let aur_uv = dir.xz / (dir.y + 0.28);
        let wave1 = sin(aur_uv.x * 1.8 + t_aur * 0.35) * 0.28 + sin(aur_uv.x * 3.7 - t_aur * 0.22) * 0.12;
        let band1 = exp(-pow((aur_uv.y - 0.55 - wave1) * 4.5, 2.0));
        let wave2 = cos(aur_uv.x * 2.1 - t_aur * 0.28) * 0.24;
        let band2 = exp(-pow((aur_uv.y - 0.15 - wave2) * 5.0, 2.0));
        let aur_fade = smoothstep(0.06, 0.30, dir.y) * smoothstep(0.95, 0.45, dir.y) * night_t;
        let aur_col = mix(vec3<f32>(0.10, 0.95, 0.62), vec3<f32>(0.36, 0.52, 1.0), clamp(aur_uv.y * 0.8, 0.0, 1.0));
        let aur_col2 = vec3<f32>(0.72, 0.26, 0.96);
        sky += (aur_col * band1 * 0.42 + aur_col2 * band2 * 0.26) * aur_fade;
    }

    // Nubes procedurales animadas sobre el hemisferio superior
    if (u.mode_params.z > 0.5 && dir.y > 0.025) {
        let uv = dir.xz / (dir.y + 0.18) * 1.45 + vec2<f32>(u.mode_params.y * 0.018, u.mode_params.y * 0.009);
        let n = fbm_clouds(uv);
        let density = smoothstep(0.46, 0.78, n) * smoothstep(0.025, 0.24, dir.y);
        let cloud_base = mix(vec3<f32>(0.55, 0.58, 0.66), vec3<f32>(0.98, 0.95, 0.92), clamp(sun.y * 1.4 + 0.25, 0.2, 1.0));
        let cloud_lit = mix(cloud_base * 0.78, cloud_base + vec3<f32>(0.24, 0.16, 0.08) * pow(sdot, 6.0), 0.65);
        sky = mix(sky, cloud_lit * max(u.sky_params.w * 0.52, 0.35), density * 0.78);
    }

    let exposed = sky * u.post_params.x;
    let mapped = clamp((exposed * (2.51 * exposed + 0.03)) / (exposed * (2.43 * exposed + 0.59) + 0.14), vec3<f32>(0.0), vec3<f32>(1.0));
    let luma = dot(mapped, vec3<f32>(0.2126, 0.7152, 0.0722));
    let sat = clamp(mix(vec3<f32>(luma), mapped, u.post_params.y), vec3<f32>(0.0), vec3<f32>(1.0));
    let vig = 1.0 - clamp(dot(in.ndc, in.ndc) * 0.34 * u.post_params.z, 0.0, 0.72);
    return vec4<f32>(sat * vig, 1.0);
}
"#;

const SOLID_WGSL: &str = r#"
struct FrameUniform {
    view_proj: mat4x4<f32>,
    inv_view_proj: mat4x4<f32>,
    light_view_proj: mat4x4<f32>,
    eye_pos: vec4<f32>,
    sun_dir: vec4<f32>,
    sky_params: vec4<f32>,
    flags: vec4<f32>,
    mode_params: vec4<f32>,
    water_params: vec4<f32>,
    post_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;
@group(0) @binding(1) var shadow_tex: texture_depth_2d;
@group(0) @binding(2) var shadow_samp: sampler_comparison;

struct VsIn {
    @location(0) pos: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) color: vec4<f32>,
    @location(3) params: vec4<f32>,
};

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) world_pos: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) color: vec4<f32>,
    @location(3) params: vec4<f32>,
    @location(4) light_pos: vec4<f32>,
    @location(5) clip_pos: vec4<f32>,
};

@vertex
fn vs_shadow(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.light_view_proj * vec4<f32>(in.pos, 1.0);
}

@vertex
fn vs_solid(in: VsIn) -> VsOut {
    var out: VsOut;
    out.clip = u.view_proj * vec4<f32>(in.pos, 1.0);
    out.world_pos = in.pos;
    out.normal = in.normal;
    out.color = in.color;
    out.params = in.params;
    out.light_pos = u.light_view_proj * vec4<f32>(in.pos, 1.0);
    out.clip_pos = out.clip;
    return out;
}

fn sample_shadow_pcf(light_pos: vec4<f32>, ndl: f32) -> f32 {
    let proj = light_pos.xyz / light_pos.w;
    let uv = vec2<f32>(proj.x * 0.5 + 0.5, 0.5 - proj.y * 0.5);
    let in_bounds = (u.flags.x >= 0.5)
        && (uv.x >= 0.0)
        && (uv.x <= 1.0)
        && (uv.y >= 0.0)
        && (uv.y <= 1.0)
        && (proj.z >= 0.0)
        && (proj.z <= 1.0);
    let bias = max(0.0018 * (1.0 - ndl), 0.00055);
    let depth = proj.z - bias;
    let texel = u.flags.w;
    var sum = 0.0;
    for (var oy = -1; oy <= 1; oy = oy + 1) {
        for (var ox = -1; ox <= 1; ox = ox + 1) {
            let offset = vec2<f32>(f32(ox), f32(oy)) * texel;
            let sample_uv = clamp(uv + offset, vec2<f32>(0.0), vec2<f32>(1.0));
            sum += textureSampleCompareLevel(shadow_tex, shadow_samp, sample_uv, depth);
        }
    }
    return select(1.0, sum / 9.0, in_bounds);
}

fn aces_tonemap(x: vec3<f32>) -> vec3<f32> {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn apply_post_fx(color: vec3<f32>, ndc: vec2<f32>) -> vec3<f32> {
    let mapped = aces_tonemap(color * u.post_params.x);
    let luma = dot(mapped, vec3<f32>(0.2126, 0.7152, 0.0722));
    let sat = clamp(mix(vec3<f32>(luma), mapped, u.post_params.y), vec3<f32>(0.0), vec3<f32>(1.0));
    let vig = 1.0 - clamp(dot(ndc, ndc) * 0.34 * u.post_params.z, 0.0, 0.72);
    return sat * vig;
}

fn microgrid_factor(p: vec3<f32>, n: vec3<f32>, fw_world: vec3<f32>) -> f32 {
    let an = abs(n);
    var coord = p.xz;
    var fw = fw_world.xz;
    if (an.x >= an.y && an.x >= an.z) {
        coord = p.zy;
        fw = fw_world.zy;
    } else if (an.z >= an.y) {
        coord = p.xy;
        fw = fw_world.xy;
    }
    let cell = abs(fract(coord - 0.5) - 0.5) / fw;
    let line = 1.0 - clamp(min(cell.x, cell.y), 0.0, 1.0);
    let dist = length(u.eye_pos.xyz - p);
    return line * clamp(1.0 - dist / 65.0, 0.0, 1.0);
}

fn hash21_s(p: vec2<f32>) -> f32 {
    let q = fract(p * vec2<f32>(127.1, 311.7));
    let r = q + dot(q, q + 34.23);
    return fract(r.x * r.y);
}

fn vnoise_s(p: vec2<f32>) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let s = f * f * (3.0 - 2.0 * f);
    let a = hash21_s(i);
    let b = hash21_s(i + vec2<f32>(1.0, 0.0));
    let c = hash21_s(i + vec2<f32>(0.0, 1.0));
    let d = hash21_s(i + vec2<f32>(1.0, 1.0));
    return mix(mix(a, b, s.x), mix(c, d, s.x), s.y);
}

fn procedural_surface_detail(
    p: vec3<f32>,
    n: vec3<f32>,
    base_col: vec3<f32>,
    metallic: f32,
    surf_id: f32,
    t: f32,
    strength: f32,
) -> vec3<f32> {
    if (strength <= 0.01) {
        return base_col;
    }
    let an = abs(n);
    var uv = p.xz;
    if (an.x >= an.y && an.x >= an.z) {
        uv = p.zy;
    } else if (an.z >= an.y) {
        uv = p.xy;
    }
    var col = base_col;
    let grain = vnoise_s(uv * 5.2) * 0.6 + vnoise_s(uv * 13.7) * 0.4;

    if (surf_id > 5.5) {
        // Trampolín / Impulso: anillos de energía ámbar pulsando
        let ring = 0.5 + 0.5 * sin(length(fract(p.xz * 0.28) - vec2<f32>(0.5, 0.5)) * 28.0 - t * 6.5);
        col = mix(col, vec3<f32>(1.0, 0.88, 0.30) * 1.45, ring * 0.48 * strength);
    } else if (surf_id > 4.5) {
        // Brasas / Lava: grietas de magma incandescentes animadas
        let cracks = smoothstep(0.60, 0.86, abs(sin(uv.x * 3.1 + vnoise_s(uv * 2.4 + vec2<f32>(t * 0.3, 0.0)) * 3.5)));
        let pulse = 0.72 + 0.28 * sin(t * 4.2 + p.x * 1.7 + p.z * 1.3);
        let dark_crust = col * 0.36;
        let magma = vec3<f32>(1.45, 0.48, 0.08) * pulse;
        col = mix(col, mix(dark_crust, magma, cracks), 0.75 * strength);
    } else if (surf_id > 2.5 && surf_id < 3.5) {
        // Hielo: facetas cristalinas brillantes
        let facet = smoothstep(0.55, 0.82, vnoise_s(uv * 3.8 + vec2<f32>(2.1, 4.7)));
        col = mix(col, col * 0.88 + vec3<f32>(0.22, 0.30, 0.36) * facet, 0.65 * strength);
    } else if (metallic > 0.50) {
        // Metal: paneles cepillados con juntas finas
        let panel_uv = fract(uv * 0.75);
        let seam = select(0.0, 1.0, panel_uv.x < 0.03 || panel_uv.y < 0.03);
        let brush = (vnoise_s(vec2<f32>(uv.x * 28.0, uv.y * 3.2)) - 0.5) * 0.14;
        col = mix(col, col * (1.0 + brush) * (1.0 - seam * 0.26), 0.75 * strength);
    } else if (base_col.g > base_col.r * 1.12) {
        // Naturaleza / Hierba: textura orgánica en caras superiores y roca en taludes
        let cliff_col = vec3<f32>(0.34, 0.32, 0.30) * (0.78 + 0.42 * grain);
        let grass_col = col * (0.80 + 0.42 * grain);
        let slope_t = smoothstep(0.45, 0.75, n.y);
        col = mix(col, mix(cliff_col, grass_col, slope_t), 0.62 * strength);
    } else {
        // Arquitectura / Piedra: sillares suaves con micro-grano mineral
        let row = floor(uv.y * 1.35);
        let bx = fract(uv.x * 0.85 + (row % 2.0) * 0.5);
        let by = fract(uv.y * 1.35);
        let mortar = select(0.0, 1.0, bx < 0.04 || by < 0.05);
        let block_var = (hash21_s(vec2<f32>(floor(uv.x * 0.85 + (row % 2.0) * 0.5), row)) - 0.5) * 0.12;
        col = mix(col, col * (0.90 + 0.20 * grain + block_var) * (1.0 - mortar * 0.18), 0.60 * strength);
    }
    return col;
}

@fragment
fn fs_solid(in: VsOut) -> @location(0) vec4<f32> {
    // Derivadas y lectura de sombra ejecutadas siempre en flujo de control uniforme.
    let fw_world = max(fwidth(in.world_pos), vec3<f32>(0.001));
    let n = normalize(in.normal);
    let l = normalize(u.sun_dir.xyz);
    let v = normalize(u.eye_pos.xyz - in.world_pos);
    let h = normalize(l + v);
    let ndl = max(dot(n, l), 0.0);
    let shadow = sample_shadow_pcf(in.light_pos, ndl);

    let ndc = in.clip_pos.xy / max(in.clip_pos.w, 0.0001);
    let split_active = u.water_params.w >= -0.5;
    if (split_active && abs(ndc.x - u.post_params.w) < 0.0035) {
        return vec4<f32>(0.90, 0.60, 0.14, 1.0);
    }
    let mode = select(u.mode_params.x, u.water_params.w, split_active && ndc.x > u.post_params.w);
    let detail_strength = u.water_params.z;

    if (mode > 6.5) {
        // Modo Holograma / Rayos-X (wireframe holográfico Fresnel cian/ámbar)
        let ndv_x = max(dot(n, v), 0.001);
        let rim_x = pow(1.0 - ndv_x, 1.9);
        let scan = 0.5 + 0.5 * sin(in.world_pos.y * 12.0 - u.mode_params.y * 4.0);
        let mg_x = microgrid_factor(in.world_pos, n, fw_world);
        let base_x = vec3<f32>(0.02, 0.08, 0.18);
        let holo = base_x + vec3<f32>(0.10, 0.85, 1.0) * (rim_x * 1.15 + mg_x * 0.48 + scan * 0.08);
        let sel_boost = select(vec3<f32>(0.0), vec3<f32>(1.0, 0.68, 0.16) * (0.28 + rim_x * 0.9), in.params.z > 0.5);
        return vec4<f32>(apply_post_fx(holo + sel_boost, ndc), 1.0);
    }
    if (mode > 5.5) {
        // Modo Arcilla / Matcap de escultura de estudio
        let clay = vec3<f32>(0.74, 0.67, 0.61);
        let ndv_c = max(dot(n, v), 0.001);
        let back_l = normalize(vec3<f32>(-l.x, 0.35, -l.z));
        let rim_c = pow(1.0 - ndv_c, 3.0) * 0.25;
        let cavity = 0.72 + 0.28 * clamp(n.y * 0.5 + 0.5, 0.0, 1.0);
        let spec_c = pow(max(dot(n, h), 0.0), 22.0) * 0.12 * shadow;
        var col_c = clay * (0.24 + 0.82 * ndl * shadow + 0.22 * max(dot(n, back_l), 0.0)) * cavity + vec3<f32>(rim_c + spec_c);
        if (in.params.z > 0.5) {
            col_c += vec3<f32>(1.0, 0.62, 0.14) * (0.10 + pow(1.0 - ndv_c, 2.4) * 0.75);
        }
        return vec4<f32>(apply_post_fx(col_c, ndc), 1.0);
    }
    if (mode > 4.5) {
        // Sombreado Toon / Cel-Shading (3 bandas + brillo cel + contorno de tinta Fresnel)
        let albedo_t = procedural_surface_detail(
            in.world_pos, n, in.color.rgb, in.params.x, in.params.w, u.mode_params.y, detail_strength * 0.45
        );
        let lit_raw = ndl * shadow;
        let band = select(select(0.28, 0.68, lit_raw >= 0.18), 1.05, lit_raw >= 0.58);
        let ndv_t = max(dot(n, v), 0.001);
        let sun_tint_t = mix(vec3<f32>(1.0, 0.72, 0.48), vec3<f32>(1.0, 0.97, 0.90), clamp(l.y * 1.6, 0.0, 1.0));
        let cel_spec = step(0.92, max(dot(n, h), 0.0)) * (1.0 - clamp(in.params.y, 0.0, 1.0) * 0.6) * 0.55 * shadow;
        var col_t = albedo_t * (band * sun_tint_t * (u.sky_params.w * 0.48) + u.sky_params.rgb * 0.65) + vec3<f32>(1.0, 0.96, 0.88) * cel_spec;

        let pl_n = u.mode_params.w;
        for (var i = 0u; i < 8u; i = i + 1u) {
            if (f32(i) < pl_n) {
                let lpos = u.point_lights_pos[i].xyz;
                let lrad = max(u.point_lights_pos[i].w, 0.1);
                let lcol = u.point_lights_col[i].rgb * u.point_lights_col[i].w;
                let to_l = lpos - in.world_pos;
                let d = length(to_l);
                if (d < lrad) {
                    let att = pow(1.0 - d / lrad, 2.0);
                    let lband = step(0.2, max(dot(n, to_l / max(d, 0.001)), 0.0));
                    col_t += albedo_t * lcol * att * (0.3 + 0.7 * lband);
                }
            }
        }
        let ink = vec3<f32>(0.058, 0.066, 0.094);
        col_t = mix(ink, col_t, smoothstep(0.24, 0.34, ndv_t));
        if (in.params.z > 0.5) {
            col_t += vec3<f32>(1.0, 0.64, 0.16) * (0.10 + pow(1.0 - ndv_t, 2.2) * 0.85);
        }
        let dist_t = length(u.eye_pos.xyz - in.world_pos);
        let fog_t2 = smoothstep(32.0, 160.0, dist_t) * u.flags.z;
        col_t = mix(col_t, u.sky_params.rgb * 0.95, clamp(fog_t2, 0.0, 0.9));
        return vec4<f32>(apply_post_fx(col_t, ndc), 1.0);
    }
    if (mode > 3.5) {
        // Mapa de superficies físicas (`in.params.w`: 0=adorno, 1=Normal, 2=Hierba, 3=Hielo, 4=Lodo, 5=Daño, 6=Impulso).
        let s = in.params.w;
        var surf_col = vec3<f32>(0.22, 0.24, 0.28); // adorno sin colisión
        if (s > 5.5) {
            surf_col = vec3<f32>(0.96, 0.66, 0.14); // Impulso
        } else if (s > 4.5) {
            surf_col = vec3<f32>(0.90, 0.20, 0.22); // Daño
        } else if (s > 3.5) {
            surf_col = vec3<f32>(0.48, 0.34, 0.22); // Lodo
        } else if (s > 2.5) {
            surf_col = vec3<f32>(0.36, 0.80, 0.96); // Hielo
        } else if (s > 1.5) {
            surf_col = vec3<f32>(0.28, 0.72, 0.38); // Hierba
        } else if (s > 0.5) {
            surf_col = vec3<f32>(0.68, 0.70, 0.74); // Normal
        }
        let lit = 0.55 + 0.45 * ndl;
        return vec4<f32>(aces_tonemap(surf_col * lit), 1.0);
    }
    if (mode > 2.5) {
        // Mapa de caminabilidad / pendiente (alineado con física de arcomotor-engine).
        let walk_col = select(
            select(vec3<f32>(0.90, 0.18, 0.16), vec3<f32>(0.98, 0.78, 0.16), n.y >= 0.55),
            vec3<f32>(0.18, 0.84, 0.34),
            n.y >= 0.707
        );
        let lit = 0.55 + 0.45 * ndl;
        return vec4<f32>(aces_tonemap(walk_col * lit), 1.0);
    }
    if (mode > 1.5) {
        return vec4<f32>(n * 0.5 + vec3<f32>(0.5), 1.0);
    }

    var albedo = procedural_surface_detail(
        in.world_pos, n, in.color.rgb, in.params.x, in.params.w, u.mode_params.y, detail_strength
    );
    let mg = microgrid_factor(in.world_pos, n, fw_world);
    albedo = mix(albedo, albedo * 0.78 + vec3<f32>(0.03), mg * 0.32 * u.flags.y);
    if (mode > 0.5) {
        return vec4<f32>(aces_tonemap(albedo), 1.0);
    }

    let metallic = clamp(in.params.x, 0.0, 1.0);
    let roughness = clamp(in.params.y, 0.06, 1.0);
    let selected = in.params.z;

    let ndv = max(dot(n, v), 0.001);
    let ndh = max(dot(n, h), 0.0);
    let vdh = max(dot(v, h), 0.0);

    // Especular GGX simplificado.
    let a = roughness * roughness;
    let a2 = a * a;
    let denom = ndh * ndh * (a2 - 1.0) + 1.0;
    let d_ggx = a2 / max(3.14159265 * denom * denom, 0.0001);
    let f0 = mix(vec3<f32>(0.04), albedo, metallic);
    let fresnel = f0 + (vec3<f32>(1.0) - f0) * pow(1.0 - vdh, 5.0);
    let spec_vis = 1.0 / max(4.0 * ndl * ndv + 0.08, 0.08);
    let spec = d_ggx * fresnel * spec_vis * 0.65;

    let diffuse = albedo * (1.0 - metallic);
    let sun_tint = mix(vec3<f32>(1.0, 0.68, 0.42), vec3<f32>(1.0, 0.96, 0.88), clamp(l.y * 1.6, 0.0, 1.0));
    let sun_col = sun_tint * u.sky_params.w;
    let direct = (diffuse + spec) * sun_col * ndl * shadow;

    let sky_fill = u.sky_params.rgb * 1.75;
    let ground_fill = sky_fill * 0.25 + vec3<f32>(0.06, 0.065, 0.075);
    let hemi = mix(ground_fill, sky_fill, n.y * 0.5 + 0.5);
    let ao_approx = 0.84 + 0.16 * clamp(n.y * 0.5 + 0.5, 0.0, 1.0);
    let ambient = (diffuse * hemi * 0.90 + f0 * hemi * (1.0 - roughness * 0.7) * 0.45) * ao_approx;

    var col = direct + ambient;

    // Hasta 8 luces puntuales dinámicas (meta, monedas, checkpoints, portales, lava)
    let pl_count = u.mode_params.w;
    for (var i = 0u; i < 8u; i = i + 1u) {
        if (f32(i) < pl_count) {
            let lpos = u.point_lights_pos[i].xyz;
            let lrad = max(u.point_lights_pos[i].w, 0.1);
            let lcol = u.point_lights_col[i].rgb * u.point_lights_col[i].w;
            let to_l = lpos - in.world_pos;
            let d = length(to_l);
            if (d < lrad) {
                let att = pow(1.0 - d / lrad, 2.0);
                let ldir = to_l / max(d, 0.001);
                let lndl = max(dot(n, ldir), 0.0);
                let lh = normalize(ldir + v);
                let lspec = pow(max(dot(n, lh), 0.0), mix(18.0, 64.0, 1.0 - roughness)) * (0.2 + metallic * 0.6);
                col += (diffuse * lndl + lspec * 0.35) * lcol * att;
            }
        }
    }

    if (selected > 0.5) {
        let rim = pow(1.0 - ndv, 2.6);
        col += vec3<f32>(1.0, 0.62, 0.14) * (0.08 + rim * 0.85);
    }

    let dist = length(u.eye_pos.xyz - in.world_pos);
    let fog_t = smoothstep(32.0, 160.0, dist) * u.flags.z;
    col = mix(col, u.sky_params.rgb * 0.95, clamp(fog_t, 0.0, 0.9));

    return vec4<f32>(apply_post_fx(col, ndc), 1.0);
}
"#;

const WATER_WGSL: &str = r#"
struct FrameUniform {
    view_proj: mat4x4<f32>,
    inv_view_proj: mat4x4<f32>,
    light_view_proj: mat4x4<f32>,
    eye_pos: vec4<f32>,
    sun_dir: vec4<f32>,
    sky_params: vec4<f32>,
    flags: vec4<f32>,
    mode_params: vec4<f32>,
    water_params: vec4<f32>,
    post_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) world_pos: vec3<f32>,
};

@vertex
fn vs_water(@builtin(vertex_index) vid: u32) -> VsOut {
    let ext = 140.0;
    var quad = array<vec2<f32>, 6>(
        vec2<f32>(-ext, -ext),
        vec2<f32>(ext, -ext),
        vec2<f32>(ext, ext),
        vec2<f32>(-ext, -ext),
        vec2<f32>(ext, ext),
        vec2<f32>(-ext, ext)
    );
    let xz = quad[vid];
    let wp = vec3<f32>(xz.x, u.water_params.y, xz.y);
    var out: VsOut;
    out.clip = u.view_proj * vec4<f32>(wp, 1.0);
    out.world_pos = wp;
    return out;
}

@fragment
fn fs_water(in: VsOut) -> @location(0) vec4<f32> {
    let t = u.mode_params.y;
    let p = in.world_pos.xz;
    let wx = cos(p.x * 0.42 + t * 1.45) * 0.08 + cos((p.x + p.y) * 0.27 - t * 1.1) * 0.05;
    let wz = sin(p.y * 0.48 - t * 1.25) * 0.08 + sin((p.x - p.y) * 0.31 + t * 1.35) * 0.05;
    let n = normalize(vec3<f32>(-wx, 1.0, -wz));
    let v = normalize(u.eye_pos.xyz - in.world_pos);
    let l = normalize(u.sun_dir.xyz);
    let ndv = max(dot(n, v), 0.02);
    let fresnel = pow(1.0 - ndv, 3.2);

    let deep = vec3<f32>(0.04, 0.16, 0.28);
    let shallow = vec3<f32>(0.09, 0.38, 0.48);
    let refl = u.sky_params.rgb * 1.25;
    let base = mix(shallow, deep, clamp(1.0 - ndv * 0.8, 0.0, 1.0));
    let h = normalize(l + v);
    let spec = pow(max(dot(n, h), 0.0), 96.0) * u.sky_params.w * 1.15;
    let c1 = sin(p.x * 1.15 + t * 1.85 + cos(p.y * 0.9 - t * 1.1) * 1.2);
    let c2 = cos(p.y * 1.35 - t * 1.55 + sin(p.x * 0.8 + t * 1.3) * 1.1);
    let caustics = pow(max(c1 * c2, 0.0), 2.5) * 0.24;
    let foam = smoothstep(0.085, 0.125, abs(wx) + abs(wz)) * 0.28;
    let shimmer = (sin(p.x * 1.7 + t * 2.2) * cos(p.y * 1.5 - t * 1.9)) * 0.025;
    var col = mix(base + shimmer + vec3<f32>(0.18, 0.65, 0.72) * caustics, refl, clamp(fresnel * 0.82, 0.08, 0.85))
        + vec3<f32>(1.0, 0.95, 0.86) * spec
        + vec3<f32>(0.78, 0.92, 0.98) * foam;

    let dist = length(u.eye_pos.xyz - in.world_pos);
    let fog_t = smoothstep(32.0, 150.0, dist) * u.flags.z;
    col = mix(col, u.sky_params.rgb * 0.92, clamp(fog_t, 0.0, 0.9));
    let mapped = clamp((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), vec3<f32>(0.0), vec3<f32>(1.0));
    return vec4<f32>(mapped, clamp(0.60 + fresnel * 0.30, 0.55, 0.92));
}
"#;

const LINE_WGSL: &str = r#"
struct FrameUniform {
    view_proj: mat4x4<f32>,
    inv_view_proj: mat4x4<f32>,
    light_view_proj: mat4x4<f32>,
    eye_pos: vec4<f32>,
    sun_dir: vec4<f32>,
    sky_params: vec4<f32>,
    flags: vec4<f32>,
    mode_params: vec4<f32>,
    water_params: vec4<f32>,
    post_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;

struct VsIn {
    @location(0) pos: vec3<f32>,
    @location(1) color: vec4<f32>,
};

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec4<f32>,
    @location(1) world_pos: vec3<f32>,
};

@vertex
fn vs_line(in: VsIn) -> VsOut {
    var out: VsOut;
    out.clip = u.view_proj * vec4<f32>(in.pos, 1.0);
    out.color = in.color;
    out.world_pos = in.pos;
    return out;
}

@fragment
fn fs_line(in: VsOut) -> @location(0) vec4<f32> {
    // Desvanecer suavemente la rejilla lejana manteniendo nítidos ejes, selección y regla.
    let dist = length(u.eye_pos.xyz - in.world_pos);
    let fade = clamp(1.0 - smoothstep(26.0, 68.0, dist), 0.08, 1.0);
    let alpha = select(in.color.a, in.color.a * fade, in.color.a < 0.75);
    return vec4<f32>(in.color.rgb, alpha);
}
"#;

fn choose_msaa_samples(adapter: &wgpu::Adapter) -> u32 {
    let flags = adapter.get_texture_format_features(COLOR_FORMAT).flags;
    if flags.sample_count_supported(4) {
        4
    } else {
        1
    }
}

pub struct GpuViewport {
    render_state: RenderState,
    sample_count: u32,
    size: [u32; 2],
    texture_id: egui::TextureId,
    resolve_tex: wgpu::Texture,
    resolve_view: wgpu::TextureView,
    msaa_tex: Option<wgpu::Texture>,
    msaa_view: Option<wgpu::TextureView>,
    depth_tex: wgpu::Texture,
    depth_view: wgpu::TextureView,
    _shadow_tex: wgpu::Texture,
    shadow_view: wgpu::TextureView,
    uniform_buf: wgpu::Buffer,
    sky_bind_group: wgpu::BindGroup,
    solid_bind_group: wgpu::BindGroup,
    sky_pipeline: wgpu::RenderPipeline,
    shadow_pipeline: wgpu::RenderPipeline,
    solid_pipeline: wgpu::RenderPipeline,
    water_pipeline: wgpu::RenderPipeline,
    line_pipeline: wgpu::RenderPipeline,
    solid_vb: Option<wgpu::Buffer>,
    solid_ib: Option<wgpu::Buffer>,
    solid_index_count: u32,
    line_vb: Option<wgpu::Buffer>,
    line_vertex_count: u32,
    freed: bool,
}

impl GpuViewport {
    pub fn new(render_state: RenderState) -> Self {
        let device = &render_state.device;
        let sample_count = choose_msaa_samples(&render_state.adapter);
        let size = [640, 480];

        let uniform_buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("arco-viewport-uniform"),
            size: std::mem::size_of::<FrameUniform>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });

        let shadow_tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-shadow-map"),
            size: wgpu::Extent3d {
                width: SHADOW_SIZE,
                height: SHADOW_SIZE,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: DEPTH_FORMAT,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT
                | wgpu::TextureUsages::TEXTURE_BINDING,
            view_formats: &[],
        });
        let shadow_view = shadow_tex.create_view(&wgpu::TextureViewDescriptor::default());
        let shadow_samp = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("arco-shadow-sampler"),
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            address_mode_w: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            compare: Some(wgpu::CompareFunction::LessEqual),
            ..Default::default()
        });

        let sky_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("arco-sky-bgl"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: NonZeroU64::new(std::mem::size_of::<FrameUniform>() as u64),
                },
                count: None,
            }],
        });
        let sky_bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("arco-sky-bg"),
            layout: &sky_bgl,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform_buf.as_entire_binding(),
            }],
        });

        let solid_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("arco-solid-bgl"),
            entries: &[
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: NonZeroU64::new(std::mem::size_of::<FrameUniform>() as u64),
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 1,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Depth,
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Comparison),
                    count: None,
                },
            ],
        });
        let solid_bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("arco-solid-bg"),
            layout: &solid_bgl,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: uniform_buf.as_entire_binding(),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::TextureView(&shadow_view),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: wgpu::BindingResource::Sampler(&shadow_samp),
                },
            ],
        });

        let sky_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-sky-shader"),
            source: wgpu::ShaderSource::Wgsl(SKY_WGSL.into()),
        });
        let solid_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-solid-shader"),
            source: wgpu::ShaderSource::Wgsl(SOLID_WGSL.into()),
        });
        let water_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-water-shader"),
            source: wgpu::ShaderSource::Wgsl(WATER_WGSL.into()),
        });
        let line_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-line-shader"),
            source: wgpu::ShaderSource::Wgsl(LINE_WGSL.into()),
        });

        let sky_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("arco-sky-layout"),
            bind_group_layouts: &[&sky_bgl],
            push_constant_ranges: &[],
        });
        let solid_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("arco-solid-layout"),
            bind_group_layouts: &[&solid_bgl],
            push_constant_ranges: &[],
        });

        let vertex_attrs = wgpu::vertex_attr_array![
            0 => Float32x3,
            1 => Float32x3,
            2 => Float32x4,
            3 => Float32x4
        ];
        let solid_vb_layout = wgpu::VertexBufferLayout {
            array_stride: std::mem::size_of::<GpuVertex>() as u64,
            step_mode: wgpu::VertexStepMode::Vertex,
            attributes: &vertex_attrs,
        };
        let line_attrs = wgpu::vertex_attr_array![
            0 => Float32x3,
            1 => Float32x4
        ];
        let line_vb_layout = wgpu::VertexBufferLayout {
            array_stride: std::mem::size_of::<LineVertex>() as u64,
            step_mode: wgpu::VertexStepMode::Vertex,
            attributes: &line_attrs,
        };

        let sky_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-sky-pipeline"),
            layout: Some(&sky_layout),
            vertex: wgpu::VertexState {
                module: &sky_shader,
                entry_point: Some("vs_sky"),
                buffers: &[],
                compilation_options: Default::default(),
            },
            fragment: Some(wgpu::FragmentState {
                module: &sky_shader,
                entry_point: Some("fs_sky"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: COLOR_FORMAT,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: Default::default(),
            }),
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: false,
                depth_compare: wgpu::CompareFunction::Always,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
            }),
            multisample: wgpu::MultisampleState {
                count: sample_count,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview: None,
            cache: None,
        });

        let shadow_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-shadow-pipeline"),
            layout: Some(&sky_layout),
            vertex: wgpu::VertexState {
                module: &solid_shader,
                entry_point: Some("vs_shadow"),
                buffers: &[solid_vb_layout.clone()],
                compilation_options: Default::default(),
            },
            fragment: None,
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                cull_mode: Some(wgpu::Face::Back),
                ..Default::default()
            },
            depth_stencil: Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: true,
                depth_compare: wgpu::CompareFunction::LessEqual,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState {
                    constant: 2,
                    slope_scale: 2.0,
                    clamp: 0.0,
                },
            }),
            multisample: wgpu::MultisampleState::default(),
            multiview: None,
            cache: None,
        });

        let solid_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-solid-pipeline"),
            layout: Some(&solid_layout),
            vertex: wgpu::VertexState {
                module: &solid_shader,
                entry_point: Some("vs_solid"),
                buffers: &[solid_vb_layout],
                compilation_options: Default::default(),
            },
            fragment: Some(wgpu::FragmentState {
                module: &solid_shader,
                entry_point: Some("fs_solid"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: COLOR_FORMAT,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: Default::default(),
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                cull_mode: Some(wgpu::Face::Back),
                ..Default::default()
            },
            depth_stencil: Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: true,
                depth_compare: wgpu::CompareFunction::Less,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
            }),
            multisample: wgpu::MultisampleState {
                count: sample_count,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview: None,
            cache: None,
        });

        let water_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-water-pipeline"),
            layout: Some(&sky_layout),
            vertex: wgpu::VertexState {
                module: &water_shader,
                entry_point: Some("vs_water"),
                buffers: &[],
                compilation_options: Default::default(),
            },
            fragment: Some(wgpu::FragmentState {
                module: &water_shader,
                entry_point: Some("fs_water"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: COLOR_FORMAT,
                    blend: Some(wgpu::BlendState::ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: Default::default(),
            }),
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: false,
                depth_compare: wgpu::CompareFunction::Less,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
            }),
            multisample: wgpu::MultisampleState {
                count: sample_count,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview: None,
            cache: None,
        });

        let line_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-line-pipeline"),
            layout: Some(&sky_layout),
            vertex: wgpu::VertexState {
                module: &line_shader,
                entry_point: Some("vs_line"),
                buffers: &[line_vb_layout],
                compilation_options: Default::default(),
            },
            fragment: Some(wgpu::FragmentState {
                module: &line_shader,
                entry_point: Some("fs_line"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: COLOR_FORMAT,
                    blend: Some(wgpu::BlendState::ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: Default::default(),
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::LineList,
                ..Default::default()
            },
            depth_stencil: Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: false,
                depth_compare: wgpu::CompareFunction::LessEqual,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
            }),
            multisample: wgpu::MultisampleState {
                count: sample_count,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview: None,
            cache: None,
        });

        let (resolve_tex, resolve_view, msaa_tex, msaa_view, depth_tex, depth_view) =
            create_targets(device, size, sample_count);
        let texture_id = render_state.renderer.write().register_native_texture(
            device,
            &resolve_view,
            wgpu::FilterMode::Linear,
        );

        Self {
            render_state,
            sample_count,
            size,
            texture_id,
            resolve_tex,
            resolve_view,
            msaa_tex,
            msaa_view,
            depth_tex,
            depth_view,
            _shadow_tex: shadow_tex,
            shadow_view,
            uniform_buf,
            sky_bind_group,
            solid_bind_group,
            sky_pipeline,
            shadow_pipeline,
            solid_pipeline,
            water_pipeline,
            line_pipeline,
            solid_vb: None,
            solid_ib: None,
            solid_index_count: 0,
            line_vb: None,
            line_vertex_count: 0,
            freed: false,
        }
    }

    pub fn sample_count(&self) -> u32 {
        self.sample_count
    }

    /// Lee los píxeles RGBA actuales de `resolve_tex` desde la GPU.
    pub fn capture_rgba(&self) -> Result<(u32, u32, Vec<u8>), String> {
        let [w, h] = self.size;
        let device = &self.render_state.device;
        let unpadded_bpr = w * 4;
        let align = wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let padded_bpr = unpadded_bpr.div_ceil(align) * align;
        let buf_size = (padded_bpr as u64) * (h as u64);

        let staging = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("arco-capture-staging"),
            size: buf_size,
            usage: wgpu::BufferUsages::MAP_READ | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });

        let mut encoder = device.create_command_encoder(&wgpu::CommandEncoderDescriptor {
            label: Some("arco-capture-encoder"),
        });
        encoder.copy_texture_to_buffer(
            wgpu::TexelCopyTextureInfo {
                texture: &self.resolve_tex,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            wgpu::TexelCopyBufferInfo {
                buffer: &staging,
                layout: wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(padded_bpr),
                    rows_per_image: Some(h),
                },
            },
            wgpu::Extent3d {
                width: w,
                height: h,
                depth_or_array_layers: 1,
            },
        );
        self.render_state
            .queue
            .submit(std::iter::once(encoder.finish()));

        let slice = staging.slice(..);
        let (tx, rx) = std::sync::mpsc::channel();
        slice.map_async(wgpu::MapMode::Read, move |res| {
            let _ = tx.send(res);
        });
        device.poll(wgpu::Maintain::Wait);
        rx.recv()
            .map_err(|e| format!("error recibiendo mapa GPU: {e}"))?
            .map_err(|e| format!("error mapeando buffer GPU: {e}"))?;

        let data = slice.get_mapped_range();
        let mut rgba = Vec::with_capacity((unpadded_bpr as usize) * (h as usize));
        for row in 0..(h as usize) {
            let start = row * (padded_bpr as usize);
            rgba.extend_from_slice(&data[start..start + (unpadded_bpr as usize)]);
        }
        drop(data);
        staging.unmap();
        Ok((w, h, rgba))
    }

    pub fn ensure_size(&mut self, width: u32, height: u32) {
        let w = width.clamp(64, 4096);
        let h = height.clamp(64, 4096);
        if self.size == [w, h] {
            return;
        }
        self.size = [w, h];
        let (resolve_tex, resolve_view, msaa_tex, msaa_view, depth_tex, depth_view) =
            create_targets(&self.render_state.device, self.size, self.sample_count);
        self.resolve_tex = resolve_tex;
        self.resolve_view = resolve_view;
        self.msaa_tex = msaa_tex;
        self.msaa_view = msaa_view;
        self.depth_tex = depth_tex;
        self.depth_view = depth_view;
        self.render_state.renderer.write().update_egui_texture_from_wgpu_texture(
            &self.render_state.device,
            &self.resolve_view,
            wgpu::FilterMode::Linear,
            self.texture_id,
        );
    }

    pub fn upload_mesh(&mut self, mesh: &SceneMeshData) {
        let device = &self.render_state.device;
        if !mesh.solid_vertices.is_empty() && !mesh.solid_indices.is_empty() {
            let vb_bytes = bytemuck::cast_slice(&mesh.solid_vertices);
            let ib_bytes = bytemuck::cast_slice(&mesh.solid_indices);
            let vb = device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("arco-solid-vb"),
                size: vb_bytes.len() as u64,
                usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            });
            let ib = device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("arco-solid-ib"),
                size: ib_bytes.len() as u64,
                usage: wgpu::BufferUsages::INDEX | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            });
            self.render_state.queue.write_buffer(&vb, 0, vb_bytes);
            self.render_state.queue.write_buffer(&ib, 0, ib_bytes);
            self.solid_vb = Some(vb);
            self.solid_ib = Some(ib);
            self.solid_index_count = mesh.solid_indices.len() as u32;
        } else {
            self.solid_vb = None;
            self.solid_ib = None;
            self.solid_index_count = 0;
        }

        if !mesh.line_vertices.is_empty() {
            let lb_bytes = bytemuck::cast_slice(&mesh.line_vertices);
            let lb = device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("arco-line-vb"),
                size: lb_bytes.len() as u64,
                usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            });
            self.render_state.queue.write_buffer(&lb, 0, lb_bytes);
            self.line_vb = Some(lb);
            self.line_vertex_count = mesh.line_vertices.len() as u32;
        } else {
            self.line_vb = None;
            self.line_vertex_count = 0;
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn render(
        &mut self,
        view_proj: Mat4,
        eye_pos: Vec3,
        scene_center: Vec3,
        scene_radius: f32,
        env: &EnvironmentConfig,
        shading_mode: ShadingMode,
        shadows_enabled: bool,
        microgrid_enabled: bool,
        time_sec: f32,
        clouds_enabled: bool,
        water_enabled: bool,
        water_level: f32,
        point_lights: &[PointLightData],
        fx: RenderFx,
    ) -> egui::TextureId {
        let sun_dir = env.sun_direction();
        let light_dist = (scene_radius * 2.2).max(24.0);
        let light_eye = scene_center + sun_dir * light_dist;
        let light_view = Mat4::look_at_rh(light_eye, scene_center, Vec3::Y);
        let extent = (scene_radius * 1.25).clamp(12.0, 90.0);
        let light_proj = Mat4::orthographic_rh(-extent, extent, -extent, extent, 1.0, light_dist * 2.8);
        let light_view_proj = light_proj * light_view;

        let mut pl_pos = [[0.0_f32; 4]; 8];
        let mut pl_col = [[0.0_f32; 4]; 8];
        let pl_count = point_lights.len().min(8);
        for i in 0..pl_count {
            pl_pos[i] = point_lights[i].pos_radius;
            pl_col[i] = point_lights[i].color_intensity;
        }

        let uniform = FrameUniform {
            view_proj: view_proj.to_cols_array_2d(),
            inv_view_proj: view_proj.inverse().to_cols_array_2d(),
            light_view_proj: light_view_proj.to_cols_array_2d(),
            eye_pos: [eye_pos.x, eye_pos.y, eye_pos.z, 1.0],
            sun_dir: [sun_dir.x, sun_dir.y, sun_dir.z, 0.0],
            sky_params: [
                env.sky_color[0],
                env.sky_color[1],
                env.sky_color[2],
                env.sun_intensity,
            ],
            flags: [
                if shadows_enabled { 1.0 } else { 0.0 },
                if microgrid_enabled { 1.0 } else { 0.0 },
                env.fog_density,
                1.0 / (SHADOW_SIZE as f32),
            ],
            mode_params: [
                shading_mode as u32 as f32,
                time_sec,
                if clouds_enabled { 1.0 } else { 0.0 },
                pl_count as f32,
            ],
            water_params: [
                if water_enabled { 1.0 } else { 0.0 },
                water_level,
                fx.procedural_tex.clamp(0.0, 1.0),
                fx.compare_mode.map(|m| m as u32 as f32).unwrap_or(-1.0),
            ],
            post_params: [
                fx.post.exposure.clamp(0.4, 2.5),
                fx.post.saturation.clamp(0.0, 2.0),
                fx.post.vignette.clamp(0.0, 0.8),
                fx.split_x_ndc.clamp(-0.98, 0.98),
            ],
            point_lights_pos: pl_pos,
            point_lights_col: pl_col,
        };
        self.render_state
            .queue
            .write_buffer(&self.uniform_buf, 0, bytemuck::bytes_of(&uniform));

        let mut encoder =
            self.render_state
                .device
                .create_command_encoder(&wgpu::CommandEncoderDescriptor {
                    label: Some("arco-viewport-encoder"),
                });

        let needs_shadows = matches!(shading_mode, ShadingMode::Pbr | ShadingMode::Toon | ShadingMode::Clay)
            || matches!(fx.compare_mode, Some(ShadingMode::Pbr | ShadingMode::Toon | ShadingMode::Clay));
        if shadows_enabled && needs_shadows && self.solid_index_count > 0 {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-shadow-pass"),
                color_attachments: &[],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &self.shadow_view,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.0),
                        store: wgpu::StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.shadow_pipeline);
            rpass.set_bind_group(0, &self.sky_bind_group, &[]);
            if let (Some(vb), Some(ib)) = (&self.solid_vb, &self.solid_ib) {
                rpass.set_vertex_buffer(0, vb.slice(..));
                rpass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                rpass.draw_indexed(0..self.solid_index_count, 0, 0..1);
            }
        }

        let (color_view, resolve_target) = match &self.msaa_view {
            Some(msaa) => (msaa, Some(&self.resolve_view)),
            None => (&self.resolve_view, None),
        };
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-main-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: color_view,
                    resolve_target,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(wgpu::Color {
                            r: env.sky_color[0] as f64 * 0.4,
                            g: env.sky_color[1] as f64 * 0.4,
                            b: env.sky_color[2] as f64 * 0.4,
                            a: 1.0,
                        }),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &self.depth_view,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.0),
                        store: wgpu::StoreOp::Discard,
                    }),
                    stencil_ops: None,
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
            });

            rpass.set_pipeline(&self.sky_pipeline);
            rpass.set_bind_group(0, &self.sky_bind_group, &[]);
            rpass.draw(0..3, 0..1);

            if let (Some(vb), Some(ib)) = (&self.solid_vb, &self.solid_ib) {
                rpass.set_pipeline(&self.solid_pipeline);
                rpass.set_bind_group(0, &self.solid_bind_group, &[]);
                rpass.set_vertex_buffer(0, vb.slice(..));
                rpass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                rpass.draw_indexed(0..self.solid_index_count, 0, 0..1);
            }

            if water_enabled && shading_mode == ShadingMode::Pbr {
                rpass.set_pipeline(&self.water_pipeline);
                rpass.set_bind_group(0, &self.sky_bind_group, &[]);
                rpass.draw(0..6, 0..1);
            }

            if let Some(lb) = &self.line_vb {
                if self.line_vertex_count > 0 {
                    rpass.set_pipeline(&self.line_pipeline);
                    rpass.set_bind_group(0, &self.sky_bind_group, &[]);
                    rpass.set_vertex_buffer(0, lb.slice(..));
                    rpass.draw(0..self.line_vertex_count, 0..1);
                }
            }
        }

        self.render_state.queue.submit(std::iter::once(encoder.finish()));
        self.texture_id
    }
    pub fn shutdown(&mut self) {
        self.solid_vb = None;
        self.solid_ib = None;
        self.line_vb = None;
        if !self.freed {
            self.render_state.renderer.write().free_texture(&self.texture_id);
            self.freed = true;
        }
        let _ = self.render_state.device.poll(wgpu::Maintain::Wait);
    }
}

impl Drop for GpuViewport {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn create_targets(
    device: &wgpu::Device,
    size: [u32; 2],
    sample_count: u32,
) -> (
    wgpu::Texture,
    wgpu::TextureView,
    Option<wgpu::Texture>,
    Option<wgpu::TextureView>,
    wgpu::Texture,
    wgpu::TextureView,
) {
    let extent = wgpu::Extent3d {
        width: size[0],
        height: size[1],
        depth_or_array_layers: 1,
    };
    let resolve_tex = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-viewport-resolve"),
        size: extent,
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: COLOR_FORMAT,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT
            | wgpu::TextureUsages::TEXTURE_BINDING
            | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let resolve_view = resolve_tex.create_view(&wgpu::TextureViewDescriptor::default());

    let (msaa_tex, msaa_view) = if sample_count > 1 {
        let tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-viewport-msaa"),
            size: extent,
            mip_level_count: 1,
            sample_count,
            dimension: wgpu::TextureDimension::D2,
            format: COLOR_FORMAT,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            view_formats: &[],
        });
        let view = tex.create_view(&wgpu::TextureViewDescriptor::default());
        (Some(tex), Some(view))
    } else {
        (None, None)
    };

    let depth_tex = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-viewport-depth"),
        size: extent,
        mip_level_count: 1,
        sample_count,
        dimension: wgpu::TextureDimension::D2,
        format: DEPTH_FORMAT,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
        view_formats: &[],
    });
    let depth_view = depth_tex.create_view(&wgpu::TextureViewDescriptor::default());

    (resolve_tex, resolve_view, msaa_tex, msaa_view, depth_tex, depth_view)
}
