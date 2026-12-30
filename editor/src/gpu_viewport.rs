//! Viewport 3D real en `wgpu`: mapa de sombras direccional 2048×2048 con 3×3 PCF,
//! MSAA 4× con *fallback* automático a 1×, entorno atmosférico dinámico, modos de
//! sombreado (PBR / Albedo / Normales), micro-rejilla triplanar, contorno Fresnel y ACES.

use crate::mesh::{GpuVertex, LineVertex, SceneMeshData};
use crate::scene::EnvironmentConfig;
use bytemuck::{Pod, Zeroable};
use egui_wgpu::{wgpu, RenderState};
use glam::{Mat4, Vec3};
use serde::{Deserialize, Serialize};
use std::num::NonZeroU64;

const SHADOW_SIZE: u32 = 2048;
const SPOT_SHADOW_SIZE: u32 = 1024;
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
    TechCad = 8,
    HeatMap = 9,
    Blueprint = 10,
    MatcapGold = 11,
    Synthwave = 12,
    NightVision = 13,
    PixelArt = 14,
    Comic = 15,
    Thermal = 16,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum ColorGrade {
    Neutral = 0,
    Cinematic = 1,
    Noir = 2,
    WarmRetro = 3,
    CyberCold = 4,
    Emerald = 5,
}

impl ColorGrade {
    pub const ALL: &'static [ColorGrade] = &[
        ColorGrade::Neutral,
        ColorGrade::Cinematic,
        ColorGrade::Noir,
        ColorGrade::WarmRetro,
        ColorGrade::CyberCold,
        ColorGrade::Emerald,
    ];

    pub fn label(self) -> &'static str {
        match self {
            ColorGrade::Neutral => "Neutro",
            ColorGrade::Cinematic => "Cine",
            ColorGrade::Noir => "Noir",
            ColorGrade::WarmRetro => "Retro",
            ColorGrade::CyberCold => "Cyber",
            ColorGrade::Emerald => "Esmeralda",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PostFxConfig {
    pub exposure: f32,
    pub saturation: f32,
    pub vignette: f32,
    pub grade: ColorGrade,
    pub bloom_glow: f32,
    pub ao_strength: f32,
    pub height_fog: f32,
    pub rim_boost: f32,
    pub ink_outline: f32,
    pub crt_scanlines: f32,
    pub chroma_shift: f32,
    pub ssao_radius: f32,
    pub bloom_threshold: f32,
    pub ssr_strength: f32,
    pub spot_shadows: bool,
}

impl Default for PostFxConfig {
    fn default() -> Self {
        Self {
            exposure: 1.0,
            saturation: 1.05,
            vignette: 0.16,
            grade: ColorGrade::Neutral,
            bloom_glow: 0.45,
            ao_strength: 0.85,
            height_fog: 0.25,
            rim_boost: 0.18,
            ink_outline: 0.0,
            crt_scanlines: 0.0,
            chroma_shift: 0.0,
            ssao_radius: 0.45,
            bloom_threshold: 0.85,
            ssr_strength: 0.30,
            spot_shadows: true,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct RenderFx {
    pub post: PostFxConfig,
    pub procedural_tex: f32,
    pub compare_mode: Option<ShadingMode>,
    pub split_x_ndc: f32,
    pub hdri_enabled: bool,
    pub hdri_exposure: f32,
    pub normal_strength: f32,
    pub tex_blend: f32,
}

impl Default for RenderFx {
    fn default() -> Self {
        Self {
            post: PostFxConfig::default(),
            procedural_tex: 0.75,
            compare_mode: None,
            split_x_ndc: 0.0,
            hdri_enabled: false,
            hdri_exposure: 1.0,
            normal_strength: 1.0,
            tex_blend: 1.0,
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
    /// x = grade_id, y = bloom_glow, z = ao_strength, w = height_fog
    grade_params: [f32; 4],
    /// x = rim_boost, y = ink_outline, z = crt_scanlines, w = chroma_shift
    fx2_params: [f32; 4],
    /// x = hdri_enabled, y = hdri_exposure, z = normal_strength, w = tex_blend
    env_tex_params: [f32; 4],
    spot_light_view_proj: [[f32; 4]; 4],
    /// x = ssao_radius, y = bloom_threshold, z = ssr_strength, w = spot_shadow_enabled
    post2_params: [f32; 4],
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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;
@group(0) @binding(1) var hdri_tex: texture_2d<f32>;
@group(0) @binding(2) var hdri_samp: sampler;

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

    // Muestreo equirectangular incondicional de HDRI
    let hdri_u = atan2(dir.z, dir.x) / 6.2831853 + 0.5;
    let hdri_v = 0.5 - asin(clamp(dir.y, -1.0, 1.0)) / 3.14159265;
    let hdri_col = textureSample(hdri_tex, hdri_samp, vec2<f32>(hdri_u, hdri_v)).rgb * u.env_tex_params.y;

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

    // Nubes procedurales de doble capa + rayos crepusculares solares (God-Rays)
    if (u.mode_params.z > 0.5 && dir.y > 0.025) {
        let uv = dir.xz / (dir.y + 0.18) * 1.45 + vec2<f32>(u.mode_params.y * 0.018, u.mode_params.y * 0.009);
        let n = fbm_clouds(uv);
        let density = smoothstep(0.46, 0.78, n) * smoothstep(0.025, 0.24, dir.y);
        let uv2 = dir.xz / (dir.y + 0.34) * 2.6 - vec2<f32>(u.mode_params.y * 0.009, u.mode_params.y * 0.004);
        let n2 = fbm_clouds(uv2);
        let cirrus = smoothstep(0.56, 0.84, n2) * smoothstep(0.08, 0.38, dir.y) * 0.35;
        let cloud_base = mix(vec3<f32>(0.55, 0.58, 0.66), vec3<f32>(0.98, 0.95, 0.92), clamp(sun.y * 1.4 + 0.25, 0.2, 1.0));
        let cloud_lit = mix(cloud_base * 0.78, cloud_base + vec3<f32>(0.24, 0.16, 0.08) * pow(sdot, 6.0), 0.65);
        sky = mix(sky, cloud_lit * max(u.sky_params.w * 0.52, 0.35), clamp(density * 0.78 + cirrus, 0.0, 0.88));
        // God-rays radiales suaves alrededor del disco solar
        let ray_ang = atan2(dir.x - sun.x, dir.y - sun.y);
        let ray_pat = pow(0.5 + 0.5 * sin(ray_ang * 14.0 + u.mode_params.y * 0.22), 3.0);
        let god_rays = pow(sdot, 5.0) * ray_pat * 0.16 * max(sun.y, 0.15) * (u.sky_params.w / 2.4);
        sky += vec3<f32>(1.0, 0.86, 0.60) * god_rays;
    }

    if (u.env_tex_params.x > 0.5) {
        sky = mix(sky, hdri_col, 0.92);
    }

    let exposed = sky * u.post_params.x;
    let mapped = clamp((exposed * (2.51 * exposed + 0.03)) / (exposed * (2.43 * exposed + 0.59) + 0.14), vec3<f32>(0.0), vec3<f32>(1.0));
    let luma = dot(mapped, vec3<f32>(0.2126, 0.7152, 0.0722));
    var graded = clamp(mix(vec3<f32>(luma), mapped, u.post_params.y), vec3<f32>(0.0), vec3<f32>(1.0));
    let g_id = u.grade_params.x;
    if (g_id > 4.5) {
        graded = graded * vec3<f32>(0.88, 1.08, 0.94);
    } else if (g_id > 3.5) {
        graded = mix(graded * vec3<f32>(0.82, 0.96, 1.18), graded * vec3<f32>(0.76, 1.12, 1.24), luma);
    } else if (g_id > 2.5) {
        graded = graded * vec3<f32>(1.14, 1.02, 0.80);
    } else if (g_id > 1.5) {
        let bw = clamp((luma - 0.12) * 1.25, 0.0, 1.0);
        graded = vec3<f32>(bw * 1.02, bw * 1.0, bw * 0.94);
    } else if (g_id > 0.5) {
        let sh = vec3<f32>(0.90, 0.98, 1.12);
        let hi = vec3<f32>(1.12, 1.02, 0.88);
        graded = graded * mix(sh, hi, smoothstep(0.25, 0.75, luma));
    }
    let sun_bloom = pow(sdot, 14.0) * 0.16 * u.grade_params.y;
    let vig = 1.0 - clamp(dot(in.ndc, in.ndc) * 0.34 * u.post_params.z, 0.0, 0.72);
    return vec4<f32>(clamp((graded + vec3<f32>(1.0, 0.88, 0.68) * sun_bloom) * vig, vec3<f32>(0.0), vec3<f32>(1.0)), 1.0);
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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;
@group(0) @binding(1) var shadow_tex: texture_depth_2d;
@group(0) @binding(2) var shadow_samp: sampler_comparison;
@group(0) @binding(3) var albedo_array: texture_2d_array<f32>;
@group(0) @binding(4) var normal_array: texture_2d_array<f32>;
@group(0) @binding(5) var mat_tex_samp: sampler;
@group(0) @binding(6) var spot_shadow_tex: texture_depth_2d;

struct VsIn {
    @location(0) pos: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) color: vec4<f32>,
    @location(3) params: vec4<f32>,
    @location(4) uv_tex: vec4<f32>,
};

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) world_pos: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) color: vec4<f32>,
    @location(3) params: vec4<f32>,
    @location(4) light_pos: vec4<f32>,
    @location(5) clip_pos: vec4<f32>,
    @location(6) uv_tex: vec4<f32>,
    @location(7) spot_pos: vec4<f32>,
};

@vertex
fn vs_shadow(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.light_view_proj * vec4<f32>(in.pos, 1.0);
}

@vertex
fn vs_spot_shadow(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.spot_light_view_proj * vec4<f32>(in.pos, 1.0);
}

@vertex
fn vs_depth(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.view_proj * vec4<f32>(in.pos, 1.0);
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
    out.spot_pos = u.spot_light_view_proj * vec4<f32>(in.pos, 1.0);
    out.clip_pos = out.clip;
    out.uv_tex = in.uv_tex;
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
    for (var oy = -2; oy <= 2; oy = oy + 1) {
        for (var ox = -2; ox <= 2; ox = ox + 1) {
            let offset = vec2<f32>(f32(ox), f32(oy)) * texel;
            let sample_uv = clamp(uv + offset, vec2<f32>(0.0), vec2<f32>(1.0));
            sum += textureSampleCompareLevel(shadow_tex, shadow_samp, sample_uv, depth);
        }
    }
    return select(1.0, sum / 25.0, in_bounds);
}

fn aces_tonemap(x: vec3<f32>) -> vec3<f32> {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn apply_post_fx(color: vec3<f32>, ndc: vec2<f32>) -> vec3<f32> {
    let overbright = max(color - vec3<f32>(0.92), vec3<f32>(0.0));
    let bloomed = color + overbright * (0.42 * u.grade_params.y);
    let mapped = aces_tonemap(bloomed * u.post_params.x);
    let luma = dot(mapped, vec3<f32>(0.2126, 0.7152, 0.0722));
    var graded = clamp(mix(vec3<f32>(luma), mapped, u.post_params.y), vec3<f32>(0.0), vec3<f32>(1.0));
    let g_id = u.grade_params.x;
    if (g_id > 4.5) {
        // Esmeralda
        graded = graded * vec3<f32>(0.88, 1.08, 0.94);
    } else if (g_id > 3.5) {
        // Cyber frío
        graded = mix(graded * vec3<f32>(0.82, 0.96, 1.18), graded * vec3<f32>(0.76, 1.12, 1.24), luma);
    } else if (g_id > 2.5) {
        // Warm Retro / sepia
        graded = graded * vec3<f32>(1.14, 1.02, 0.80);
    } else if (g_id > 1.5) {
        // Noir
        let bw = clamp((luma - 0.12) * 1.25, 0.0, 1.0);
        graded = vec3<f32>(bw * 1.02, bw * 1.0, bw * 0.94);
    } else if (g_id > 0.5) {
        // Cinematográfico (teal & orange)
        let sh = vec3<f32>(0.90, 0.98, 1.12);
        let hi = vec3<f32>(1.12, 1.02, 0.88);
        graded = graded * mix(sh, hi, smoothstep(0.25, 0.75, luma));
    }
    let vig = 1.0 - clamp(dot(ndc, ndc) * 0.34 * u.post_params.z, 0.0, 0.72);
    var out_c = graded * vig;
    if (u.fx2_params.z > 0.01) {
        let scan = 1.0 - (0.5 + 0.5 * sin(ndc.y * 420.0)) * 0.28 * u.fx2_params.z;
        out_c *= scan;
    }
    if (u.fx2_params.w > 0.01) {
        let radial = clamp(length(ndc), 0.0, 1.0) * 0.24 * u.fx2_params.w;
        out_c = vec3<f32>(out_c.r * (1.0 + radial), out_c.g, out_c.b * (1.0 - radial * 0.65));
    }
    return clamp(out_c, vec3<f32>(0.0), vec3<f32>(1.0));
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
    // Derivadas, lectura de sombra y texturas PBR ejecutadas siempre en flujo uniforme.
    let fw_world = max(fwidth(in.world_pos), vec3<f32>(0.001));
    let dp1 = dpdx(in.world_pos);
    let dp2 = dpdy(in.world_pos);
    let duv1 = dpdx(in.uv_tex.xy);
    let duv2 = dpdy(in.uv_tex.xy);
    let a_layer = i32(clamp(round(in.uv_tex.z), 0.0, 15.0));
    let n_layer = i32(clamp(round(in.uv_tex.w), 0.0, 15.0));
    let tex_albedo_sample = textureSample(albedo_array, mat_tex_samp, in.uv_tex.xy, a_layer).rgb;
    let tex_normal_sample = textureSample(normal_array, mat_tex_samp, in.uv_tex.xy, n_layer).rgb * 2.0 - vec3<f32>(1.0);

    var n = normalize(in.normal);
    if (in.uv_tex.w >= 0.5 && u.env_tex_params.z > 0.01) {
        let det = duv1.x * duv2.y - duv1.y * duv2.x;
        if (abs(det) > 1e-6) {
            let inv_det = 1.0 / det;
            let t_vec = normalize((dp1 * duv2.y - dp2 * duv1.y) * inv_det);
            let b_vec = normalize((dp2 * duv1.x - dp1 * duv2.x) * inv_det);
            let ns = u.env_tex_params.z;
            let mapped_n = normalize(
                t_vec * (tex_normal_sample.x * ns)
                + b_vec * (tex_normal_sample.y * ns)
                + n * max(tex_normal_sample.z, 0.1)
            );
            if (length(mapped_n) > 0.5) {
                n = mapped_n;
            }
        }
    }
    let l = normalize(u.sun_dir.xyz);
    let v = normalize(u.eye_pos.xyz - in.world_pos);
    let h = normalize(l + v);
    let ndl = max(dot(n, l), 0.0);
    let shadow = sample_shadow_pcf(in.light_pos, ndl);
    let spot_proj = in.spot_pos.xyz / max(in.spot_pos.w, 0.0001);
    let spot_uv = vec2<f32>(spot_proj.x * 0.5 + 0.5, 0.5 - spot_proj.y * 0.5);
    let spot_in = (u.post2_params.w > 0.5)
        && (u.mode_params.w > 0.5)
        && (spot_uv.x >= 0.0) && (spot_uv.x <= 1.0)
        && (spot_uv.y >= 0.0) && (spot_uv.y <= 1.0)
        && (spot_proj.z >= 0.0) && (spot_proj.z <= 1.0);
    let spot_d = spot_proj.z - 0.0025;
    let spot_t = 1.0 / 1024.0;
    let s_uv_c = clamp(spot_uv, vec2<f32>(0.0), vec2<f32>(1.0));
    let spot_sum = textureSampleCompare(spot_shadow_tex, shadow_samp, s_uv_c + vec2<f32>(-spot_t, -spot_t), spot_d)
        + textureSampleCompare(spot_shadow_tex, shadow_samp, s_uv_c + vec2<f32>(spot_t, -spot_t), spot_d)
        + textureSampleCompare(spot_shadow_tex, shadow_samp, s_uv_c + vec2<f32>(-spot_t, spot_t), spot_d)
        + textureSampleCompare(spot_shadow_tex, shadow_samp, s_uv_c + vec2<f32>(spot_t, spot_t), spot_d);
    let spot_shadow = select(1.0, spot_sum * 0.25, spot_in);

    let ndc = in.clip_pos.xy / max(in.clip_pos.w, 0.0001);
    let split_active = u.water_params.w >= -0.5;
    if (split_active && abs(ndc.x - u.post_params.w) < 0.0035) {
        return vec4<f32>(0.90, 0.60, 0.14, 1.0);
    }
    let mode = select(u.mode_params.x, u.water_params.w, split_active && ndc.x > u.post_params.w);
    let detail_strength = u.water_params.z;

    if (mode > 15.5) {
        // Cámara Térmica FLIR infrarroja
        var heat = 0.18 + 0.38 * ndl + clamp((in.world_pos.y + 1.0) / 14.0, 0.0, 0.18);
        if (in.params.w > 4.5 && in.params.w < 5.5) { heat = 1.0; }
        else if (in.params.w > 5.5) { heat = 0.86; }
        else if (in.params.w > 2.5 && in.params.w < 3.5) { heat = 0.06; }
        for (var i = 0u; i < 8u; i = i + 1u) {
            if (f32(i) < u.mode_params.w) {
                let d_fl = length(u.point_lights_pos[i].xyz - in.world_pos);
                let r_fl = max(u.point_lights_pos[i].w, 0.1);
                heat += max(1.0 - d_fl / r_fl, 0.0) * 0.55;
            }
        }
        let h_t = clamp(heat, 0.0, 1.0);
        let t0 = vec3<f32>(0.06, 0.04, 0.28);
        let t1 = vec3<f32>(0.48, 0.06, 0.56);
        let t2 = vec3<f32>(0.96, 0.22, 0.10);
        let t3 = vec3<f32>(1.0, 0.86, 0.18);
        let t4 = vec3<f32>(1.0, 1.0, 0.96);
        var flir = mix(t0, t1, clamp(h_t * 4.0, 0.0, 1.0));
        flir = mix(flir, t2, clamp(h_t * 4.0 - 1.0, 0.0, 1.0));
        flir = mix(flir, t3, clamp(h_t * 4.0 - 2.0, 0.0, 1.0));
        flir = mix(flir, t4, clamp(h_t * 4.0 - 3.0, 0.0, 1.0));
        return vec4<f32>(flir, 1.0);
    }
    if (mode > 14.5) {
        // Modo Cómic / Spider-Verse (bandas pop + semitonos halftone + tinta gruesa)
        let ndv_cm = max(dot(n, v), 0.001);
        let lit_cm = ndl * shadow;
        let pop_col = clamp(in.color.rgb * 1.18, vec3<f32>(0.0), vec3<f32>(1.0));
        let band_cm = select(select(0.38, 0.72, lit_cm >= 0.22), 1.05, lit_cm >= 0.56);
        let ht_uv = fract(in.clip.xy * 0.16) - vec2<f32>(0.5, 0.5);
        let ht_dot = smoothstep(0.34, 0.26, length(ht_uv)) * select(0.36, 0.0, lit_cm >= 0.50);
        var col_cm = pop_col * band_cm * (1.0 - ht_dot);
        let ink_cm = smoothstep(0.28, 0.38, ndv_cm);
        col_cm = mix(vec3<f32>(0.04, 0.04, 0.06), col_cm, ink_cm);
        return vec4<f32>(apply_post_fx(col_cm, ndc), 1.0);
    }
    if (mode > 13.5) {
        // Modo PixelArt retro (cuantización 6 niveles + tramado ordenado Bayer 4×4)
        let bx = i32(floor(in.clip.x * 0.5)) % 4;
        let by = i32(floor(in.clip.y * 0.5)) % 4;
        let bayer_val = (f32(((bx ^ by) & 1) * 8 + ((by & 1) * 4) + (((bx ^ by) >> 1) * 2) + (by >> 1)) / 16.0 - 0.5) * 0.14;
        let raw_px = in.color.rgb * (0.36 + 0.78 * ndl * shadow) + vec3<f32>(bayer_val);
        let quant = floor(clamp(raw_px, vec3<f32>(0.0), vec3<f32>(1.0)) * 5.0 + vec3<f32>(0.5)) / 5.0;
        let rim_px = smoothstep(0.20, 0.28, max(dot(n, v), 0.001));
        return vec4<f32>(mix(vec3<f32>(0.05, 0.04, 0.08), quant, rim_px), 1.0);
    }
    if (mode > 12.5) {
        // Visión Nocturna (NVG fósforo verde + grano analógico + viñeta circular de gafas)
        let base_lum = dot(in.color.rgb, vec3<f32>(0.3, 0.55, 0.15)) * (0.28 + 0.88 * ndl * shadow);
        let grain = (hash21_s(ndc * 320.0 + vec2<f32>(u.mode_params.y * 17.0, u.mode_params.y * 9.0)) - 0.5) * 0.14;
        let goggle = 1.0 - smoothstep(0.68, 1.12, length(ndc));
        let nvg = vec3<f32>(0.08, 0.98, 0.28) * clamp(base_lum * 1.45 + grain + 0.08, 0.0, 1.8) * goggle;
        return vec4<f32>(aces_tonemap(nvg), 1.0);
    }
    if (mode > 11.5) {
        // Synthwave 80s (índigo profundo + rejilla neón magenta/cian + bandas pulsantes)
        let ndv_sw = max(dot(n, v), 0.001);
        let mg_sw = microgrid_factor(in.world_pos, n, fw_world);
        let pulse_y = pow(0.5 + 0.5 * sin(in.world_pos.y * 2.4 - u.mode_params.y * 3.0), 4.0);
        let base_sw = vec3<f32>(0.06, 0.03, 0.14) * (0.65 + 0.35 * ndl);
        let grid_col = mix(vec3<f32>(0.08, 0.94, 1.0), vec3<f32>(1.0, 0.16, 0.72), smoothstep(-0.2, 0.8, n.y));
        let rim_sw = pow(1.0 - ndv_sw, 2.2) * vec3<f32>(1.0, 0.24, 0.78);
        var col_sw = base_sw + grid_col * (mg_sw * 1.25 + pulse_y * 0.28) + rim_sw * 0.85;
        if (in.params.z > 0.5) {
            col_sw += vec3<f32>(1.0, 0.82, 0.20) * (0.20 + pow(1.0 - ndv_sw, 2.0));
        }
        return vec4<f32>(apply_post_fx(col_sw, ndc), 1.0);
    }
    if (mode > 10.5) {
        // Matcap Cromo / Oro de estudio para inspección de curvas y biseles
        let r_gold = reflect(-v, n);
        let band1 = smoothstep(-0.2, 0.4, r_gold.y);
        let band2 = smoothstep(0.65, 0.92, r_gold.y);
        let spec_sun = pow(max(dot(r_gold, l), 0.0), 40.0) * 1.6;
        let dark_fl = vec3<f32>(0.22, 0.14, 0.06);
        let mid_gold = vec3<f32>(0.96, 0.72, 0.24);
        let hi_gold = vec3<f32>(1.0, 0.95, 0.78);
        var col_g = mix(dark_fl, mid_gold, band1);
        col_g = mix(col_g, hi_gold, band2) + vec3<f32>(1.0, 0.92, 0.75) * spec_sun;
        col_g *= 0.65 + 0.35 * shadow;
        return vec4<f32>(apply_post_fx(col_g, ndc), 1.0);
    }
    if (mode > 9.5) {
        // Plano Azul 3D (azul de Prusia + líneas Fresnel y rejilla blanca de ingeniería)
        let ndv_bp = max(dot(n, v), 0.001);
        let mg_bp = microgrid_factor(in.world_pos, n, fw_world);
        let prussian = vec3<f32>(0.04, 0.13, 0.34) * (0.68 + 0.32 * ndl);
        let edge_w = smoothstep(0.32, 0.16, ndv_bp);
        var col_bp = prussian + vec3<f32>(0.78, 0.92, 1.0) * (mg_bp * 0.45 + edge_w * 0.85);
        if (in.params.z > 0.5) {
            col_bp = mix(col_bp, vec3<f32>(1.0, 0.76, 0.24), 0.42 + edge_w * 0.5);
        }
        return vec4<f32>(aces_tonemap(col_bp), 1.0);
    }
    if (mode > 8.5) {
        // Mapa de Calor / Elevación con curvas de nivel cada 1.0 m
        let h_norm = clamp((in.world_pos.y + 1.5) / 14.0, 0.0, 1.0);
        let c0 = vec3<f32>(0.14, 0.10, 0.56);
        let c1 = vec3<f32>(0.06, 0.68, 0.88);
        let c2 = vec3<f32>(0.20, 0.84, 0.34);
        let c3 = vec3<f32>(0.98, 0.74, 0.14);
        let c4 = vec3<f32>(0.94, 0.18, 0.18);
        var heat = mix(c0, c1, clamp(h_norm * 4.0, 0.0, 1.0));
        heat = mix(heat, c2, clamp(h_norm * 4.0 - 1.0, 0.0, 1.0));
        heat = mix(heat, c3, clamp(h_norm * 4.0 - 2.0, 0.0, 1.0));
        heat = mix(heat, c4, clamp(h_norm * 4.0 - 3.0, 0.0, 1.0));
        let contour = 1.0 - smoothstep(0.0, 0.06, abs(fract(in.world_pos.y) - 0.5));
        let lit_h = 0.62 + 0.38 * ndl;
        return vec4<f32>(aces_tonemap(mix(heat * lit_h, vec3<f32>(0.06), contour * 0.65)), 1.0);
    }
    if (mode > 7.5) {
        // Modo CAD Técnico (blanco-marfil frío + líneas de tinta + rejilla métrica)
        let ndv_cad = max(dot(n, v), 0.001);
        let mg_cad = microgrid_factor(in.world_pos, n, fw_world);
        let paper = vec3<f32>(0.86, 0.89, 0.92);
        var col_cad = paper * (0.58 + 0.42 * ndl * shadow);
        col_cad = mix(col_cad, vec3<f32>(0.18, 0.36, 0.62), mg_cad * 0.55);
        col_cad = mix(vec3<f32>(0.08, 0.10, 0.14), col_cad, smoothstep(0.22, 0.34, ndv_cad));
        if (in.params.z > 0.5) {
            col_cad = mix(col_cad, vec3<f32>(0.96, 0.62, 0.14), 0.28 + (1.0 - ndv_cad) * 0.5);
        }
        return vec4<f32>(aces_tonemap(col_cad), 1.0);
    }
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

    var base_albedo = in.color.rgb;
    if (in.uv_tex.z >= 0.5) {
        base_albedo = mix(base_albedo, tex_albedo_sample * mix(vec3<f32>(1.0), in.color.rgb, 0.25), u.env_tex_params.w);
    }
    var albedo = procedural_surface_detail(
        in.world_pos, n, base_albedo, in.params.x, in.params.w, u.mode_params.y, detail_strength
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
    let floor_ao = 1.0 - (1.0 - clamp(in.world_pos.y * 0.35 + 0.35, 0.0, 1.0)) * 0.18 * u.grade_params.z;
    let ao_approx = (1.0 - 0.22 * u.grade_params.z * (1.0 - clamp(n.y * 0.5 + 0.5, 0.0, 1.0))) * floor_ao;
    // Reflejo analítico IBL del cielo + disco solar sobre metales y superficies lisas
    let r_ibl = reflect(-v, n);
    let ibl_sky = mix(u.sky_params.rgb * 0.45, u.sky_params.rgb * 1.65, clamp(r_ibl.y * 0.5 + 0.5, 0.0, 1.0));
    let ibl_sun = pow(max(dot(r_ibl, l), 0.0), mix(12.0, 96.0, 1.0 - roughness)) * u.sky_params.w * 0.45;
    let ibl_spec = f0 * (ibl_sky + vec3<f32>(1.0, 0.94, 0.84) * ibl_sun) * (1.0 - roughness * 0.82);
    let ambient = (diffuse * hemi * 0.90 + ibl_spec * 0.78 + f0 * hemi * (1.0 - roughness * 0.7) * 0.25) * ao_approx;

    var col = direct + ambient;

    // Cáusticas submarinas y absorción turquesa bajo el nivel del agua
    if (u.water_params.x > 0.5 && in.world_pos.y < u.water_params.y) {
        let depth = clamp(u.water_params.y - in.world_pos.y, 0.0, 8.0);
        let t_w = u.mode_params.y;
        let wp = in.world_pos.xz;
        let c_wave = sin(wp.x * 1.7 + t_w * 2.0 + cos(wp.y * 1.4 - t_w * 1.5)) * cos(wp.y * 1.6 - t_w * 1.7);
        let caustic = pow(max(c_wave, 0.0), 3.0) * clamp(n.y, 0.0, 1.0) * (1.0 - depth / 8.0);
        let absorb = vec3<f32>(0.05, 0.28, 0.36);
        col = mix(col, absorb, clamp(depth * 0.14, 0.0, 0.65)) + vec3<f32>(0.28, 0.85, 0.92) * caustic * 0.35;
    }
    if (u.water_params.x > 0.5 && u.eye_pos.y < u.water_params.y) {
        col = mix(col, vec3<f32>(0.04, 0.24, 0.34), 0.26);
    }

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
                let pl_shad = select(1.0, spot_shadow, i == 0u);
                col += (diffuse * lndl + lspec * 0.35) * lcol * att * pl_shad;
            }
        }
    }

    if (u.fx2_params.x > 0.01) {
        let rim_light = pow(1.0 - ndv, 3.0) * u.fx2_params.x;
        col += sun_tint * rim_light * 0.72;
    }
    if (u.fx2_params.y > 0.01) {
        let ink_mask = mix(1.0, smoothstep(0.18, 0.32, ndv), u.fx2_params.y);
        col = mix(vec3<f32>(0.04, 0.045, 0.06), col, ink_mask);
    }
    if (selected > 0.5) {
        let rim = pow(1.0 - ndv, 2.6);
        col += vec3<f32>(1.0, 0.62, 0.14) * (0.08 + rim * 0.85);
    }

    let dist = length(u.eye_pos.xyz - in.world_pos);
    let fog_t = smoothstep(32.0, 160.0, dist) * u.flags.z;
    let h_fog = exp(-max(in.world_pos.y + 1.0, 0.0) * 0.22) * u.grade_params.w * smoothstep(8.0, 55.0, dist);
    col = mix(col, u.sky_params.rgb * 0.95, clamp(fog_t + h_fog, 0.0, 0.92));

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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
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
    let wx = cos(p.x * 0.42 + t * 1.45) * 0.08 + cos((p.x + p.y) * 0.27 - t * 1.1) * 0.05 + cos(p.x * 1.12 - t * 2.1) * 0.025;
    let wz = sin(p.y * 0.48 - t * 1.25) * 0.08 + sin((p.x - p.y) * 0.31 + t * 1.35) * 0.05 + sin(p.y * 1.24 + t * 1.9) * 0.025;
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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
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

const DEPTH_ONLY_WGSL: &str = r#"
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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;

struct VsIn {
    @location(0) pos: vec3<f32>,
};

@vertex
fn vs_shadow(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.light_view_proj * vec4<f32>(in.pos, 1.0);
}

@vertex
fn vs_spot_shadow(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.spot_light_view_proj * vec4<f32>(in.pos, 1.0);
}

@vertex
fn vs_depth(in: VsIn) -> @builtin(position) vec4<f32> {
    return u.view_proj * vec4<f32>(in.pos, 1.0);
}
"#;

const POST_WGSL: &str = r#"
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
    grade_params: vec4<f32>,
    fx2_params: vec4<f32>,
    env_tex_params: vec4<f32>,
    spot_light_view_proj: mat4x4<f32>,
    post2_params: vec4<f32>,
    point_lights_pos: array<vec4<f32>, 8>,
    point_lights_col: array<vec4<f32>, 8>,
};

@group(0) @binding(0) var<uniform> u: FrameUniform;
@group(0) @binding(1) var src_tex: texture_2d<f32>;
@group(0) @binding(2) var aux_tex: texture_2d<f32>;
@group(0) @binding(3) var depth_1x: texture_depth_2d;
@group(0) @binding(4) var post_samp: sampler;

struct VsOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

@vertex
fn vs_post(@builtin(vertex_index) vid: u32) -> VsOut {
    var pos = array<vec2<f32>, 3>(
        vec2<f32>(-1.0, -1.0),
        vec2<f32>(3.0, -1.0),
        vec2<f32>(-1.0, 3.0)
    );
    var out: VsOut;
    let p = pos[vid];
    out.clip = vec4<f32>(p, 0.0, 1.0);
    out.uv = vec2<f32>(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    return out;
}

@fragment
fn fs_bloom_extract(in: VsOut) -> @location(0) vec4<f32> {
    let c = textureSample(src_tex, post_samp, in.uv).rgb;
    let luma = dot(c, vec3<f32>(0.2126, 0.7152, 0.0722));
    let thr = clamp(u.post2_params.y, 0.25, 1.5);
    let soft = smoothstep(thr - 0.15, thr + 0.25, luma);
    return vec4<f32>(c * soft, 1.0);
}

@fragment
fn fs_bloom_blur_h(in: VsOut) -> @location(0) vec4<f32> {
    let dims = max(vec2<f32>(textureDimensions(src_tex)), vec2<f32>(1.0));
    let dx = 1.6 / dims.x;
    let c0 = textureSampleLevel(src_tex, post_samp, in.uv, 0.0).rgb * 0.227027;
    let c1 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(dx * 1.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(dx * 1.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.1945946;
    let c2 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(dx * 2.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(dx * 2.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.1216216;
    let c3 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(dx * 3.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(dx * 3.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.054054;
    let c4 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(dx * 4.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(dx * 4.0, 0.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.016216;
    return vec4<f32>(c0 + c1 + c2 + c3 + c4, 1.0);
}

@fragment
fn fs_bloom_blur_v(in: VsOut) -> @location(0) vec4<f32> {
    let dims = max(vec2<f32>(textureDimensions(src_tex)), vec2<f32>(1.0));
    let dy = 1.6 / dims.y;
    let c0 = textureSampleLevel(src_tex, post_samp, in.uv, 0.0).rgb * 0.227027;
    let c1 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(0.0, dy * 1.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(0.0, dy * 1.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.1945946;
    let c2 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(0.0, dy * 2.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(0.0, dy * 2.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.1216216;
    let c3 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(0.0, dy * 3.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(0.0, dy * 3.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.054054;
    let c4 = (textureSampleLevel(src_tex, post_samp, clamp(in.uv + vec2<f32>(0.0, dy * 4.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb
            + textureSampleLevel(src_tex, post_samp, clamp(in.uv - vec2<f32>(0.0, dy * 4.0), vec2<f32>(0.0), vec2<f32>(1.0)), 0.0).rgb) * 0.016216;
    return vec4<f32>(c0 + c1 + c2 + c3 + c4, 1.0);
}

fn load_depth(uv: vec2<f32>, dims: vec2<i32>) -> f32 {
    let p = clamp(vec2<i32>(uv * vec2<f32>(dims)), vec2<i32>(0), dims - vec2<i32>(1));
    return textureLoad(depth_1x, p, 0);
}

fn ssao_tap(uv: vec2<f32>, d0: f32, dims: vec2<i32>) -> f32 {
    let d1 = load_depth(uv, dims);
    let diff = d0 - d1;
    return select(0.0, smoothstep(0.0004, 0.006, diff), diff > 0.0002 && diff < 0.035);
}

@fragment
fn fs_composite(in: VsOut) -> @location(0) vec4<f32> {
    let base = textureSampleLevel(src_tex, post_samp, in.uv, 0.0).rgb;
    let bloom = textureSampleLevel(aux_tex, post_samp, in.uv, 0.0).rgb;
    let dims = max(vec2<i32>(textureDimensions(depth_1x)), vec2<i32>(1));
    let d0 = load_depth(in.uv, dims);

    // SSAO Screen-Space (12 taps desenrollados con textureLoad exacto, 100% seguro en Maxwell)
    var occ = 0.0;
    let r = clamp(u.post2_params.x * 0.018, 0.002, 0.032);
    let rh = r * 0.5;
    let rd = r * 0.707;
    if (d0 < 0.9995 && u.grade_params.z > 0.01) {
        occ += ssao_tap(in.uv + vec2<f32>( r,  0.0), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>(-r,  0.0), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>( 0.0,  r), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>( 0.0, -r), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>( rd,  rd), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>(-rd,  rd), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>( rd, -rd), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>(-rd, -rd), d0, dims);
        occ += ssao_tap(in.uv + vec2<f32>( rh,  0.0), d0, dims) * 0.65;
        occ += ssao_tap(in.uv + vec2<f32>(-rh,  0.0), d0, dims) * 0.65;
        occ += ssao_tap(in.uv + vec2<f32>( 0.0,  rh), d0, dims) * 0.65;
        occ += ssao_tap(in.uv + vec2<f32>( 0.0, -rh), d0, dims) * 0.65;
        occ = clamp(occ / 10.6 * u.grade_params.z * 0.65, 0.0, 0.55);
    }

    // Reflejo sutil Screen-Space (SSR) sobre zona inferior / agua / superficies rasantes
    let refl_uv = vec2<f32>(in.uv.x, clamp(1.0 - in.uv.y * 0.92, 0.02, 0.98));
    let ssr_sample = textureSampleLevel(src_tex, post_samp, refl_uv, 0.0).rgb;
    var ssr_col = vec3<f32>(0.0);
    var ssr_w = 0.0;
    if (d0 < 0.999 && u.post2_params.z > 0.01 && in.uv.y > 0.35) {
        let dr = load_depth(refl_uv, dims);
        let sky_fade = smoothstep(0.35, 0.95, in.uv.y);
        if (dr < d0 + 0.02) {
            ssr_col = ssr_sample;
            ssr_w = u.post2_params.z * 0.16 * sky_fade;
        }
    }

    let lit = base * (1.0 - occ) + bloom * u.grade_params.y * 0.52;
    let out_c = mix(lit, ssr_col, ssr_w);
    return vec4<f32>(clamp(out_c, vec3<f32>(0.0), vec3<f32>(1.0)), 1.0);
}
"#;

pub struct GpuViewport {
    render_state: RenderState,
    sample_count: u32,
    hdr_format: wgpu::TextureFormat,
    size: [u32; 2],
    texture_id: egui::TextureId,
    resolve_tex: wgpu::Texture,
    resolve_view: wgpu::TextureView,
    _scene_hdr_tex: wgpu::Texture,
    scene_hdr_view: wgpu::TextureView,
    msaa_tex: Option<wgpu::Texture>,
    msaa_view: Option<wgpu::TextureView>,
    depth_tex: wgpu::Texture,
    depth_view: wgpu::TextureView,
    _depth_1x_tex: wgpu::Texture,
    depth_1x_view: wgpu::TextureView,
    _bloom_tex_a: wgpu::Texture,
    bloom_view_a: wgpu::TextureView,
    _bloom_tex_b: wgpu::Texture,
    bloom_view_b: wgpu::TextureView,
    post_bgl: wgpu::BindGroupLayout,
    post_samp: wgpu::Sampler,
    bg_bloom_extract: wgpu::BindGroup,
    bg_bloom_blur_h: wgpu::BindGroup,
    bg_bloom_blur_v: wgpu::BindGroup,
    bg_composite: wgpu::BindGroup,
    pip_texture_id: egui::TextureId,
    _pip_resolve_tex: wgpu::Texture,
    pip_resolve_view: wgpu::TextureView,
    _pip_hdr_tex: wgpu::Texture,
    pip_hdr_view: wgpu::TextureView,
    _pip_msaa_tex: Option<wgpu::Texture>,
    pip_msaa_view: Option<wgpu::TextureView>,
    _pip_depth_tex: wgpu::Texture,
    pip_depth_view: wgpu::TextureView,
    pip_bg_composite: wgpu::BindGroup,
    _shadow_tex: wgpu::Texture,
    shadow_view: wgpu::TextureView,
    _spot_shadow_tex: wgpu::Texture,
    spot_shadow_view: wgpu::TextureView,
    albedo_array_tex: wgpu::Texture,
    normal_array_tex: wgpu::Texture,
    hdri_tex: wgpu::Texture,
    uniform_buf: wgpu::Buffer,
    depth_only_bg: wgpu::BindGroup,
    sky_bind_group: wgpu::BindGroup,
    solid_bind_group: wgpu::BindGroup,
    sky_pipeline: wgpu::RenderPipeline,
    shadow_pipeline: wgpu::RenderPipeline,
    spot_shadow_pipeline: wgpu::RenderPipeline,
    depth_prepass_pipeline: wgpu::RenderPipeline,
    solid_pipeline: wgpu::RenderPipeline,
    water_pipeline: wgpu::RenderPipeline,
    line_pipeline: wgpu::RenderPipeline,
    bloom_extract_pipeline: wgpu::RenderPipeline,
    bloom_blur_h_pipeline: wgpu::RenderPipeline,
    bloom_blur_v_pipeline: wgpu::RenderPipeline,
    composite_pipeline: wgpu::RenderPipeline,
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
        let feats = render_state
            .adapter
            .get_texture_format_features(wgpu::TextureFormat::Rgba16Float);
        let can_hdr = feats.flags.contains(wgpu::TextureFormatFeatureFlags::FILTERABLE)
            && feats.allowed_usages.contains(wgpu::TextureUsages::RENDER_ATTACHMENT);
        let hdr_format = if can_hdr {
            wgpu::TextureFormat::Rgba16Float
        } else {
            wgpu::TextureFormat::Rgba8Unorm
        };
        let hdr_msaa_ok = feats
            .flags
            .contains(wgpu::TextureFormatFeatureFlags::MULTISAMPLE_RESOLVE)
            && feats
                .flags
                .contains(wgpu::TextureFormatFeatureFlags::MULTISAMPLE_X4);
        let sample_count = if hdr_msaa_ok || hdr_format == wgpu::TextureFormat::Rgba8Unorm {
            choose_msaa_samples(&render_state.adapter)
        } else {
            1
        };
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

        let spot_shadow_tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-spot-shadow-map"),
            size: wgpu::Extent3d {
                width: SPOT_SHADOW_SIZE,
                height: SPOT_SHADOW_SIZE,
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
        let spot_shadow_view = spot_shadow_tex.create_view(&wgpu::TextureViewDescriptor::default());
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

        let albedo_array_tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-albedo-array"),
            size: wgpu::Extent3d {
                width: 512,
                height: 512,
                depth_or_array_layers: 16,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8UnormSrgb,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        let normal_array_tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-normal-array"),
            size: wgpu::Extent3d {
                width: 512,
                height: 512,
                depth_or_array_layers: 16,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        let hdri_tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-hdri-sky"),
            size: wgpu::Extent3d {
                width: 1024,
                height: 512,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8UnormSrgb,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        // Inicializar capa 0 blanca / normal plana y HDRI neutro
        let white_512 = vec![255u8; 512 * 512 * 4];
        let mut flat_n_512 = Vec::with_capacity(512 * 512 * 4);
        for _ in 0..(512 * 512) {
            flat_n_512.extend_from_slice(&[128, 128, 255, 255]);
        }
        let sky_init = vec![96u8; 1024 * 512 * 4];
        render_state.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &albedo_array_tex,
                mip_level: 0,
                origin: wgpu::Origin3d { x: 0, y: 0, z: 0 },
                aspect: wgpu::TextureAspect::All,
            },
            &white_512,
            wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(512 * 4), rows_per_image: Some(512) },
            wgpu::Extent3d { width: 512, height: 512, depth_or_array_layers: 1 },
        );
        render_state.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &normal_array_tex,
                mip_level: 0,
                origin: wgpu::Origin3d { x: 0, y: 0, z: 0 },
                aspect: wgpu::TextureAspect::All,
            },
            &flat_n_512,
            wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(512 * 4), rows_per_image: Some(512) },
            wgpu::Extent3d { width: 512, height: 512, depth_or_array_layers: 1 },
        );
        render_state.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &hdri_tex,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            &sky_init,
            wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(1024 * 4), rows_per_image: Some(512) },
            wgpu::Extent3d { width: 1024, height: 512, depth_or_array_layers: 1 },
        );
        let albedo_array_view = albedo_array_tex.create_view(&wgpu::TextureViewDescriptor {
            dimension: Some(wgpu::TextureViewDimension::D2Array),
            ..Default::default()
        });
        let normal_array_view = normal_array_tex.create_view(&wgpu::TextureViewDescriptor {
            dimension: Some(wgpu::TextureViewDimension::D2Array),
            ..Default::default()
        });
        let hdri_view = hdri_tex.create_view(&wgpu::TextureViewDescriptor::default());
        let mat_tex_samp = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("arco-mat-tex-sampler"),
            address_mode_u: wgpu::AddressMode::Repeat,
            address_mode_v: wgpu::AddressMode::Repeat,
            address_mode_w: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });
        let hdri_samp = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("arco-hdri-sampler"),
            address_mode_u: wgpu::AddressMode::Repeat,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });

        let sky_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("arco-sky-bgl"),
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
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
            ],
        });
        let sky_bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("arco-sky-bg"),
            layout: &sky_bgl,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: uniform_buf.as_entire_binding(),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::TextureView(&hdri_view),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: wgpu::BindingResource::Sampler(&hdri_samp),
                },
            ],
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
                wgpu::BindGroupLayoutEntry {
                    binding: 3,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2Array,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 4,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2Array,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 5,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 6,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Depth,
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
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
                wgpu::BindGroupEntry {
                    binding: 3,
                    resource: wgpu::BindingResource::TextureView(&albedo_array_view),
                },
                wgpu::BindGroupEntry {
                    binding: 4,
                    resource: wgpu::BindingResource::TextureView(&normal_array_view),
                },
                wgpu::BindGroupEntry {
                    binding: 5,
                    resource: wgpu::BindingResource::Sampler(&mat_tex_samp),
                },
                wgpu::BindGroupEntry {
                    binding: 6,
                    resource: wgpu::BindingResource::TextureView(&spot_shadow_view),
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
            3 => Float32x4,
            4 => Float32x4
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

        let depth_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-depth-only-shader"),
            source: wgpu::ShaderSource::Wgsl(DEPTH_ONLY_WGSL.into()),
        });
        let depth_only_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("arco-depth-only-bgl"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: NonZeroU64::new(std::mem::size_of::<FrameUniform>() as u64),
                },
                count: None,
            }],
        });
        let depth_only_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("arco-depth-only-layout"),
            bind_group_layouts: &[&depth_only_bgl],
            push_constant_ranges: &[],
        });
        let depth_only_bg = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("arco-depth-only-bg"),
            layout: &depth_only_bgl,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform_buf.as_entire_binding(),
            }],
        });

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
                    format: hdr_format,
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
            layout: Some(&depth_only_layout),
            vertex: wgpu::VertexState {
                module: &depth_shader,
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

        let spot_shadow_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-spot-shadow-pipeline"),
            layout: Some(&depth_only_layout),
            vertex: wgpu::VertexState {
                module: &depth_shader,
                entry_point: Some("vs_spot_shadow"),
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

        let depth_prepass_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("arco-depth-prepass-pipeline"),
            layout: Some(&depth_only_layout),
            vertex: wgpu::VertexState {
                module: &depth_shader,
                entry_point: Some("vs_depth"),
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
                depth_compare: wgpu::CompareFunction::Less,
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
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
                    format: hdr_format,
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
                    format: hdr_format,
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
                    format: hdr_format,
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

        let post_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("arco-post-shader"),
            source: wgpu::ShaderSource::Wgsl(POST_WGSL.into()),
        });
        let post_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("arco-post-bgl"),
            entries: &[
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::FRAGMENT,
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
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 3,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Depth,
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 4,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
            ],
        });
        let post_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("arco-post-layout"),
            bind_group_layouts: &[&post_bgl],
            push_constant_ranges: &[],
        });
        let make_post_pipeline = |label: &str, entry: &str, fmt: wgpu::TextureFormat| {
            device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some(label),
                layout: Some(&post_layout),
                vertex: wgpu::VertexState {
                    module: &post_shader,
                    entry_point: Some("vs_post"),
                    buffers: &[],
                    compilation_options: Default::default(),
                },
                fragment: Some(wgpu::FragmentState {
                    module: &post_shader,
                    entry_point: Some(entry),
                    targets: &[Some(wgpu::ColorTargetState {
                        format: fmt,
                        blend: None,
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                    compilation_options: Default::default(),
                }),
                primitive: wgpu::PrimitiveState::default(),
                depth_stencil: None,
                multisample: wgpu::MultisampleState::default(),
                multiview: None,
                cache: None,
            })
        };
        let bloom_extract_pipeline = make_post_pipeline("arco-bloom-extract", "fs_bloom_extract", hdr_format);
        let bloom_blur_h_pipeline = make_post_pipeline("arco-bloom-blur-h", "fs_bloom_blur_h", hdr_format);
        let bloom_blur_v_pipeline = make_post_pipeline("arco-bloom-blur-v", "fs_bloom_blur_v", hdr_format);
        let composite_pipeline = make_post_pipeline("arco-post-composite", "fs_composite", COLOR_FORMAT);
        let post_samp = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("arco-post-sampler"),
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });

        let (resolve_tex, resolve_view, scene_hdr_tex, scene_hdr_view, msaa_tex, msaa_view, depth_tex, depth_view, depth_1x_tex, depth_1x_view, bloom_tex_a, bloom_view_a, bloom_tex_b, bloom_view_b) =
            create_hdr_targets(device, size, sample_count, hdr_format);
        let (bg_bloom_extract, bg_bloom_blur_h, bg_bloom_blur_v, bg_composite) = make_post_bgs(
            device,
            &post_bgl,
            &uniform_buf,
            &scene_hdr_view,
            &bloom_view_a,
            &bloom_view_b,
            &depth_1x_view,
            &post_samp,
        );
        let texture_id = render_state.renderer.write().register_native_texture(
            device,
            &resolve_view,
            wgpu::FilterMode::Linear,
        );
        let (pip_resolve_tex, pip_resolve_view, pip_hdr_tex, pip_hdr_view, pip_msaa_tex, pip_msaa_view, pip_depth_tex, pip_depth_view, _p_d1, p_d1v, _p_ba, p_bav, _p_bb, _p_bbv) =
            create_hdr_targets(device, [320, 180], sample_count, hdr_format);
        let pip_bg_composite = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("arco-pip-post-bg"),
            layout: &post_bgl,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: uniform_buf.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::TextureView(&pip_hdr_view) },
                wgpu::BindGroupEntry { binding: 2, resource: wgpu::BindingResource::TextureView(&p_bav) },
                wgpu::BindGroupEntry { binding: 3, resource: wgpu::BindingResource::TextureView(&p_d1v) },
                wgpu::BindGroupEntry { binding: 4, resource: wgpu::BindingResource::Sampler(&post_samp) },
            ],
        });
        let pip_texture_id = render_state.renderer.write().register_native_texture(
            device,
            &pip_resolve_view,
            wgpu::FilterMode::Linear,
        );

        Self {
            render_state,
            sample_count,
            hdr_format,
            size,
            texture_id,
            resolve_tex,
            resolve_view,
            _scene_hdr_tex: scene_hdr_tex,
            scene_hdr_view,
            msaa_tex,
            msaa_view,
            depth_tex,
            depth_view,
            _depth_1x_tex: depth_1x_tex,
            depth_1x_view,
            _bloom_tex_a: bloom_tex_a,
            bloom_view_a,
            _bloom_tex_b: bloom_tex_b,
            bloom_view_b,
            post_bgl,
            post_samp,
            bg_bloom_extract,
            bg_bloom_blur_h,
            bg_bloom_blur_v,
            bg_composite,
            pip_texture_id,
            _pip_resolve_tex: pip_resolve_tex,
            pip_resolve_view,
            _pip_hdr_tex: pip_hdr_tex,
            pip_hdr_view,
            _pip_msaa_tex: pip_msaa_tex,
            pip_msaa_view,
            _pip_depth_tex: pip_depth_tex,
            pip_depth_view,
            pip_bg_composite,
            _shadow_tex: shadow_tex,
            shadow_view,
            _spot_shadow_tex: spot_shadow_tex,
            spot_shadow_view,
            albedo_array_tex,
            normal_array_tex,
            hdri_tex,
            uniform_buf,
            depth_only_bg,
            sky_bind_group,
            solid_bind_group,
            sky_pipeline,
            shadow_pipeline,
            spot_shadow_pipeline,
            depth_prepass_pipeline,
            solid_pipeline,
            water_pipeline,
            line_pipeline,
            bloom_extract_pipeline,
            bloom_blur_h_pipeline,
            bloom_blur_v_pipeline,
            composite_pipeline,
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

    /// Sube una textura RGBA de `512×512` a la capa `layer` (1..=15) del array PBR.
    pub fn upload_pbr_layer(&self, layer: u32, is_normal: bool, rgba_512: &[u8]) {
        if layer == 0 || layer >= 16 || rgba_512.len() < 512 * 512 * 4 {
            return;
        }
        let tex = if is_normal {
            &self.normal_array_tex
        } else {
            &self.albedo_array_tex
        };
        self.render_state.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: tex,
                mip_level: 0,
                origin: wgpu::Origin3d { x: 0, y: 0, z: layer },
                aspect: wgpu::TextureAspect::All,
            },
            &rgba_512[..512 * 512 * 4],
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(512 * 4),
                rows_per_image: Some(512),
            },
            wgpu::Extent3d {
                width: 512,
                height: 512,
                depth_or_array_layers: 1,
            },
        );
    }

    /// Sube una imagen equirectangular RGBA `1024×512` como cielo HDRI.
    pub fn upload_hdri_sky(&self, rgba_1024x512: &[u8]) {
        if rgba_1024x512.len() < 1024 * 512 * 4 {
            return;
        }
        self.render_state.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &self.hdri_tex,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            &rgba_1024x512[..1024 * 512 * 4],
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(1024 * 4),
                rows_per_image: Some(512),
            },
            wgpu::Extent3d {
                width: 1024,
                height: 512,
                depth_or_array_layers: 1,
            },
        );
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
        let device = &self.render_state.device;
        let (resolve_tex, resolve_view, scene_hdr_tex, scene_hdr_view, msaa_tex, msaa_view, depth_tex, depth_view, depth_1x_tex, depth_1x_view, bloom_tex_a, bloom_view_a, bloom_tex_b, bloom_view_b) =
            create_hdr_targets(device, self.size, self.sample_count, self.hdr_format);
        let (bg_ext, bg_bh, bg_bv, bg_comp) = make_post_bgs(
            device,
            &self.post_bgl,
            &self.uniform_buf,
            &scene_hdr_view,
            &bloom_view_a,
            &bloom_view_b,
            &depth_1x_view,
            &self.post_samp,
        );
        self.resolve_tex = resolve_tex;
        self.resolve_view = resolve_view;
        self._scene_hdr_tex = scene_hdr_tex;
        self.scene_hdr_view = scene_hdr_view;
        self.msaa_tex = msaa_tex;
        self.msaa_view = msaa_view;
        self.depth_tex = depth_tex;
        self.depth_view = depth_view;
        self._depth_1x_tex = depth_1x_tex;
        self.depth_1x_view = depth_1x_view;
        self._bloom_tex_a = bloom_tex_a;
        self.bloom_view_a = bloom_view_a;
        self._bloom_tex_b = bloom_tex_b;
        self.bloom_view_b = bloom_view_b;
        self.bg_bloom_extract = bg_ext;
        self.bg_bloom_blur_h = bg_bh;
        self.bg_bloom_blur_v = bg_bv;
        self.bg_composite = bg_comp;
        self.render_state.renderer.write().update_egui_texture_from_wgpu_texture(
            device,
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
            grade_params: [
                fx.post.grade as u32 as f32,
                fx.post.bloom_glow.clamp(0.0, 1.5),
                fx.post.ao_strength.clamp(0.0, 1.5),
                fx.post.height_fog.clamp(0.0, 1.0),
            ],
            fx2_params: [
                fx.post.rim_boost.clamp(0.0, 1.5),
                fx.post.ink_outline.clamp(0.0, 1.0),
                fx.post.crt_scanlines.clamp(0.0, 1.0),
                fx.post.chroma_shift.clamp(0.0, 1.0),
            ],
            env_tex_params: [
                if fx.hdri_enabled { 1.0 } else { 0.0 },
                fx.hdri_exposure.clamp(0.2, 4.0),
                fx.normal_strength.clamp(0.0, 2.5),
                fx.tex_blend.clamp(0.0, 1.0),
            ],
            spot_light_view_proj: compute_spot_vp(point_lights, scene_center, scene_radius).to_cols_array_2d(),
            post2_params: [
                fx.post.ssao_radius.clamp(0.05, 2.0),
                fx.post.bloom_threshold.clamp(0.25, 1.5),
                fx.post.ssr_strength.clamp(0.0, 1.0),
                if fx.post.spot_shadows && pl_count > 0 { 1.0 } else { 0.0 },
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

        let needs_shadows = matches!(shading_mode, ShadingMode::Pbr | ShadingMode::Toon | ShadingMode::Clay | ShadingMode::TechCad | ShadingMode::PixelArt | ShadingMode::Comic)
            || matches!(fx.compare_mode, Some(ShadingMode::Pbr | ShadingMode::Toon | ShadingMode::Clay | ShadingMode::TechCad | ShadingMode::PixelArt | ShadingMode::Comic));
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
            rpass.set_bind_group(0, &self.depth_only_bg, &[]);
            if let (Some(vb), Some(ib)) = (&self.solid_vb, &self.solid_ib) {
                rpass.set_vertex_buffer(0, vb.slice(..));
                rpass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                rpass.draw_indexed(0..self.solid_index_count, 0, 0..1);
            }
        }

        // 2. Segundo mapa de sombras para foco / luz puntual principal
        if fx.post.spot_shadows && pl_count > 0 && self.solid_index_count > 0 {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-spot-shadow-pass"),
                color_attachments: &[],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &self.spot_shadow_view,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.0),
                        store: wgpu::StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.spot_shadow_pipeline);
            rpass.set_bind_group(0, &self.depth_only_bg, &[]);
            if let (Some(vb), Some(ib)) = (&self.solid_vb, &self.solid_ib) {
                rpass.set_vertex_buffer(0, vb.slice(..));
                rpass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                rpass.draw_indexed(0..self.solid_index_count, 0, 0..1);
            }
        }

        // 3. Pre-pass de profundidad 1× para SSAO y SSR en screen-space
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-depth-prepass"),
                color_attachments: &[],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &self.depth_1x_view,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.0),
                        store: wgpu::StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            if let (Some(vb), Some(ib)) = (&self.solid_vb, &self.solid_ib) {
                rpass.set_pipeline(&self.depth_prepass_pipeline);
                rpass.set_bind_group(0, &self.depth_only_bg, &[]);
                rpass.set_vertex_buffer(0, vb.slice(..));
                rpass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                rpass.draw_indexed(0..self.solid_index_count, 0, 0..1);
            }
        }

        // 4. Escena principal HDR (con MSAA -> scene_hdr_view)
        let (color_view, resolve_target) = match &self.msaa_view {
            Some(msaa) => (msaa, Some(&self.scene_hdr_view)),
            None => (&self.scene_hdr_view, None),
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

        // 5. Bloom HDR multipaso (extract -> blur H -> blur V)
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-bloom-extract-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.bloom_view_a,
                    resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.bloom_extract_pipeline);
            rpass.set_bind_group(0, &self.bg_bloom_extract, &[]);
            rpass.draw(0..3, 0..1);
        }
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-bloom-blur-h-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.bloom_view_b,
                    resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.bloom_blur_h_pipeline);
            rpass.set_bind_group(0, &self.bg_bloom_blur_h, &[]);
            rpass.draw(0..3, 0..1);
        }
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-bloom-blur-v-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.bloom_view_a,
                    resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.bloom_blur_v_pipeline);
            rpass.set_bind_group(0, &self.bg_bloom_blur_v, &[]);
            rpass.draw(0..3, 0..1);
        }
        // 6. Composite final (HDR + Bloom + SSAO + SSR -> resolve_view para egui)
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-composite-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.resolve_view,
                    resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.composite_pipeline);
            rpass.set_bind_group(0, &self.bg_composite, &[]);
            rpass.draw(0..3, 0..1);
        }

        self.render_state.queue.submit(std::iter::once(encoder.finish()));
        self.texture_id
    }

    #[allow(clippy::too_many_arguments)]
    pub fn render_pip(
        &mut self,
        view_proj: Mat4,
        eye_pos: Vec3,
        scene_center: Vec3,
        scene_radius: f32,
        env: &EnvironmentConfig,
        shading_mode: ShadingMode,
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
            sky_params: [env.sky_color[0], env.sky_color[1], env.sky_color[2], env.sun_intensity],
            flags: [1.0, 0.0, env.fog_density, 1.0 / (SHADOW_SIZE as f32)],
            mode_params: [shading_mode as u32 as f32, time_sec, if clouds_enabled { 1.0 } else { 0.0 }, pl_count as f32],
            water_params: [if water_enabled { 1.0 } else { 0.0 }, water_level, fx.procedural_tex.clamp(0.0, 1.0), -1.0],
            post_params: [fx.post.exposure.clamp(0.4, 2.5), fx.post.saturation.clamp(0.0, 2.0), fx.post.vignette.clamp(0.0, 0.8), 0.0],
            grade_params: [fx.post.grade as u32 as f32, fx.post.bloom_glow.clamp(0.0, 1.5), fx.post.ao_strength.clamp(0.0, 1.5), fx.post.height_fog.clamp(0.0, 1.0)],
            fx2_params: [fx.post.rim_boost.clamp(0.0, 1.5), fx.post.ink_outline.clamp(0.0, 1.0), fx.post.crt_scanlines.clamp(0.0, 1.0), fx.post.chroma_shift.clamp(0.0, 1.0)],
            env_tex_params: [if fx.hdri_enabled { 1.0 } else { 0.0 }, fx.hdri_exposure.clamp(0.2, 4.0), fx.normal_strength.clamp(0.0, 2.5), fx.tex_blend.clamp(0.0, 1.0)],
            spot_light_view_proj: compute_spot_vp(point_lights, scene_center, scene_radius).to_cols_array_2d(),
            post2_params: [0.0, fx.post.bloom_threshold.clamp(0.25, 1.5), 0.0, 0.0],
            point_lights_pos: pl_pos,
            point_lights_col: pl_col,
        };
        self.render_state.queue.write_buffer(&self.uniform_buf, 0, bytemuck::bytes_of(&uniform));
        let mut encoder = self.render_state.device.create_command_encoder(&wgpu::CommandEncoderDescriptor {
            label: Some("arco-pip-encoder"),
        });
        let (color_view, resolve_target) = match &self.pip_msaa_view {
            Some(msaa) => (msaa, Some(&self.pip_hdr_view)),
            None => (&self.pip_hdr_view, None),
        };
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-pip-pass"),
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
                    view: &self.pip_depth_view,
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
        {
            let mut rpass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("arco-pip-composite-pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.pip_resolve_view,
                    resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            rpass.set_pipeline(&self.composite_pipeline);
            rpass.set_bind_group(0, &self.pip_bg_composite, &[]);
            rpass.draw(0..3, 0..1);
        }
        self.render_state.queue.submit(std::iter::once(encoder.finish()));
        self.pip_texture_id
    }

    pub fn shutdown(&mut self) {
        self.solid_vb = None;
        self.solid_ib = None;
        self.line_vb = None;
        if !self.freed {
            let mut wr = self.render_state.renderer.write();
            wr.free_texture(&self.texture_id);
            wr.free_texture(&self.pip_texture_id);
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

fn compute_spot_vp(point_lights: &[PointLightData], scene_center: Vec3, scene_radius: f32) -> Mat4 {
    if let Some(pl) = point_lights.first() {
        let lp = Vec3::new(pl.pos_radius[0], pl.pos_radius[1], pl.pos_radius[2]);
        let tgt = if (scene_center - lp).length_squared() > 0.25 {
            Vec3::new(scene_center.x, lp.y - 4.0, scene_center.z)
        } else {
            lp - Vec3::Y * 4.0
        };
        let up = if (tgt - lp).normalize_or(Vec3::NEG_Y).y.abs() > 0.92 {
            Vec3::Z
        } else {
            Vec3::Y
        };
        let view = Mat4::look_at_rh(lp, tgt, up);
        let proj = Mat4::perspective_rh(1.35, 1.0, 0.5, (scene_radius * 2.5).max(20.0));
        proj * view
    } else {
        Mat4::IDENTITY
    }
}

#[allow(clippy::too_many_arguments)]
fn make_post_bgs(
    device: &wgpu::Device,
    layout: &wgpu::BindGroupLayout,
    uniform_buf: &wgpu::Buffer,
    scene_hdr_view: &wgpu::TextureView,
    bloom_view_a: &wgpu::TextureView,
    bloom_view_b: &wgpu::TextureView,
    depth_1x_view: &wgpu::TextureView,
    samp: &wgpu::Sampler,
) -> (wgpu::BindGroup, wgpu::BindGroup, wgpu::BindGroup, wgpu::BindGroup) {
    let mk = |label: &str, src: &wgpu::TextureView, aux: &wgpu::TextureView| {
        device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some(label),
            layout,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: uniform_buf.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::TextureView(src) },
                wgpu::BindGroupEntry { binding: 2, resource: wgpu::BindingResource::TextureView(aux) },
                wgpu::BindGroupEntry { binding: 3, resource: wgpu::BindingResource::TextureView(depth_1x_view) },
                wgpu::BindGroupEntry { binding: 4, resource: wgpu::BindingResource::Sampler(samp) },
            ],
        })
    };
    (
        mk("arco-bg-bloom-ext", scene_hdr_view, scene_hdr_view),
        mk("arco-bg-bloom-bh", bloom_view_a, bloom_view_a),
        mk("arco-bg-bloom-bv", bloom_view_b, bloom_view_b),
        mk("arco-bg-composite", scene_hdr_view, bloom_view_a),
    )
}

#[allow(clippy::type_complexity)]
fn create_hdr_targets(
    device: &wgpu::Device,
    size: [u32; 2],
    sample_count: u32,
    hdr_format: wgpu::TextureFormat,
) -> (
    wgpu::Texture,
    wgpu::TextureView,
    wgpu::Texture,
    wgpu::TextureView,
    Option<wgpu::Texture>,
    Option<wgpu::TextureView>,
    wgpu::Texture,
    wgpu::TextureView,
    wgpu::Texture,
    wgpu::TextureView,
    wgpu::Texture,
    wgpu::TextureView,
    wgpu::Texture,
    wgpu::TextureView,
) {
    let extent = wgpu::Extent3d {
        width: size[0],
        height: size[1],
        depth_or_array_layers: 1,
    };
    let half_extent = wgpu::Extent3d {
        width: (size[0] / 2).max(16),
        height: (size[1] / 2).max(16),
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

    let scene_hdr_tex = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-viewport-hdr"),
        size: extent,
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: hdr_format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
        view_formats: &[],
    });
    let scene_hdr_view = scene_hdr_tex.create_view(&wgpu::TextureViewDescriptor::default());

    let (msaa_tex, msaa_view) = if sample_count > 1 {
        let tex = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("arco-viewport-msaa"),
            size: extent,
            mip_level_count: 1,
            sample_count,
            dimension: wgpu::TextureDimension::D2,
            format: hdr_format,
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

    let depth_1x_tex = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-viewport-depth-1x"),
        size: extent,
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: DEPTH_FORMAT,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
        view_formats: &[],
    });
    let depth_1x_view = depth_1x_tex.create_view(&wgpu::TextureViewDescriptor::default());

    let bloom_tex_a = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-bloom-a"),
        size: half_extent,
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: hdr_format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
        view_formats: &[],
    });
    let bloom_view_a = bloom_tex_a.create_view(&wgpu::TextureViewDescriptor::default());

    let bloom_tex_b = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("arco-bloom-b"),
        size: half_extent,
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: hdr_format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
        view_formats: &[],
    });
    let bloom_view_b = bloom_tex_b.create_view(&wgpu::TextureViewDescriptor::default());

    (
        resolve_tex,
        resolve_view,
        scene_hdr_tex,
        scene_hdr_view,
        msaa_tex,
        msaa_view,
        depth_tex,
        depth_view,
        depth_1x_tex,
        depth_1x_view,
        bloom_tex_a,
        bloom_view_a,
        bloom_tex_b,
        bloom_view_b,
    )
}
