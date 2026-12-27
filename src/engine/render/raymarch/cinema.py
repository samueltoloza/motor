"""Shader cinematográfico de Schwarzschild para Gargantua (L3).

Mantiene la misma ODE RK4 y el mismo factor de tétrada que ``schwarzschild.py``
(sin tocar el shader de referencia ni sus criterios de prueba), pero añade:

- **Acumulación volumétrica multicruce:** el rayo no se corta en el primer
  cruce del disco; acumula emisión y transmitancia a través del disco primario,
  la imagen secundaria curvada sobre/bajo la sombra y el anillo de fotones.
- **Turbulencia fBM espiral kepleriana** de 5 octavas con cizalla diferencial.
- **Color de cuerpo negro tipo Planck** en RGB lineal (ámbar oscuro → oro
  fundido → blanco incandescente → blanco-azulado en el lado que se acerca).
- **Anillo de fotones y corona interior** cerca de la esfera de fotones.
- **Campo estelar circular con halo gaussiano** (sin celdas cuadradas) y banda
  galáctica con polvo cósmico.
"""

from __future__ import annotations

import math

import numpy as np

CINEMA_PHI_MAX = 5.8 * math.pi
CINEMA_DISTANCE = 26.0
CINEMA_INCLINATION = 0.14
CINEMA_EXPOSURE = 1.15

WGSL_FS_CINEMA = """
struct P {
  cam:   vec4f,   // xyz = posición de cámara, w = r_s
  right: vec4f,   // xyz = eje derecho de imagen, w = aspecto
  up:    vec4f,   // xyz = eje arriba de imagen
  fwd:   vec4f,   // xyz = dirección de vista
  cfg:   vec4f,   // x = N, y = phi_max, z = r_in, w = r_out
  disco: vec4f,   // x = sentido, y = curvatura, z = exposición, w = r_far
  extra: vec4f,   // x = pintada, y = radio pintado, z = tiempo, w = libre
};
@group(0) @binding(0) var<uniform> p: P;

const PI: f32 = 3.141592653589793;
const DISK_OMEGA_SCALE: f32 = 8.0;

fn hash31(q: vec3f) -> f32 {
  var v = fract(q * 0.1031);
  v += dot(v, v.yzx + 33.33);
  return fract((v.x + v.y) * v.z);
}

fn hash33(q: vec3f) -> vec3f {
  var v = fract(q * vec3f(0.1031, 0.1030, 0.0973));
  v += dot(v, v.yxz + 33.33);
  return fract((v.xxy + v.yxx) * v.zyx);
}

fn noise3(x: vec3f) -> f32 {
  let i = floor(x);
  let f = fract(x);
  let u = f * f * (3.0 - 2.0 * f);
  let n000 = hash31(i + vec3f(0.0, 0.0, 0.0));
  let n100 = hash31(i + vec3f(1.0, 0.0, 0.0));
  let n010 = hash31(i + vec3f(0.0, 1.0, 0.0));
  let n110 = hash31(i + vec3f(1.0, 1.0, 0.0));
  let n001 = hash31(i + vec3f(0.0, 0.0, 1.0));
  let n101 = hash31(i + vec3f(1.0, 0.0, 1.0));
  let n011 = hash31(i + vec3f(0.0, 1.0, 1.0));
  let n111 = hash31(i + vec3f(1.0, 1.0, 1.0));
  let nx00 = mix(n000, n100, u.x);
  let nx10 = mix(n010, n110, u.x);
  let nx01 = mix(n001, n101, u.x);
  let nx11 = mix(n011, n111, u.x);
  let nxy0 = mix(nx00, nx10, u.y);
  let nxy1 = mix(nx01, nx11, u.y);
  return mix(nxy0, nxy1, u.z);
}

fn fbm5(pos: vec3f) -> f32 {
  var sum = 0.0;
  var amp = 0.52;
  var freq = 1.0;
  var q = pos;
  for (var i = 0; i < 5; i = i + 1) {
    sum += amp * noise3(q * freq);
    freq *= 2.03;
    amp *= 0.50;
    // Pequeña rotación para evitar ejes alineados entre octavas.
    q = vec3f(
      0.80 * q.x - 0.60 * q.z + 1.7,
      q.y + 0.9,
      0.60 * q.x + 0.80 * q.z - 1.3
    );
  }
  return sum;
}

// Estrellas circulares con desplazamiento aleatorio dentro de cada celda.
fn star_layer(d: vec3f, scale: f32, threshold: f32, brightness: f32, sharpness: f32) -> vec3f {
  let g = d * scale;
  let cell = floor(g);
  let f = fract(g);
  let h = hash31(cell);
  if (h < threshold) {
    return vec3f(0.0);
  }
  let jitter = 0.22 + 0.56 * hash33(cell + vec3f(7.1, 13.7, 3.3));
  let dist = length(f - jitter);
  let spot = exp(-dist * dist * sharpness);
  let core = exp(-dist * dist * sharpness * 5.0);
  let t = (h - threshold) / max(1.0 - threshold, 1e-6);
  let mag = pow(t, 6.0) * brightness;
  let temp = hash31(cell + vec3f(19.3, 5.7, 11.1));
  let warm = vec3f(1.0, 0.76, 0.50);
  let white = vec3f(1.0, 0.96, 0.92);
  let cool = vec3f(0.68, 0.82, 1.0);
  let tint = select(mix(warm, white, temp * 2.0), mix(white, cool, (temp - 0.5) * 2.0), temp > 0.5);
  return tint * (spot * 0.55 + core * 1.15) * mag;
}

fn starfield(d: vec3f) -> vec3f {
  var c = star_layer(d, 58.0, 0.962, 3.2, 160.0);
  c += star_layer(d, 125.0, 0.950, 1.8, 220.0);
  c += star_layer(d, 260.0, 0.935, 0.95, 290.0);

  // Vía Láctea sutil con polvo oscuro filamentoso.
  let axis = normalize(vec3f(0.32, 0.85, -0.41));
  let lat = dot(d, axis);
  let band = exp(-lat * lat * 16.0);
  let wide_band = exp(-lat * lat * 4.5);
  let dust_n = fbm5(d * 4.8);
  let fine_n = fbm5(d * 11.5 + vec3f(3.2, -1.7, 5.4));
  let clouds = smoothstep(0.26, 0.78, dust_n * 0.72 + fine_n * 0.28);
  let lanes = smoothstep(0.40, 0.72, fine_n);
  c += vec3f(0.038, 0.032, 0.056) * band * clouds * (1.0 - 0.75 * lanes);
  c += vec3f(0.016, 0.020, 0.036) * wide_band * clouds * 0.55;
  c += vec3f(0.0018, 0.0020, 0.0034);
  return c;
}

// Aproximación suave de cuerpo negro de Planck en RGB lineal (Kelvin / 1000).
fn blackbody(kelvin: f32) -> vec3f {
  let k = clamp(kelvin / 100.0, 12.0, 260.0);
  var r = 1.0;
  var g = 1.0;
  var b = 1.0;
  if (k <= 66.0) {
    g = clamp((99.4708025861 * log(k) - 161.1195681661) / 255.0, 0.0, 1.0);
    if (k <= 19.0) {
      b = 0.0;
    } else {
      b = clamp((138.5177312231 * log(k - 10.0) - 305.0447927307) / 255.0, 0.0, 1.0);
    }
  } else {
    r = clamp((329.698727446 * pow(k - 60.0, -0.1332047592)) / 255.0, 0.0, 1.0);
    g = clamp((288.1221695283 * pow(k - 60.0, -0.0755148492)) / 255.0, 0.0, 1.0);
  }
  // Pasar sRGB aproximado a lineal.
  return vec3f(pow(r, 2.2), pow(g, 2.2), pow(b, 2.2));
}

// Emisión y opacidad del plasma en cada cruce del plano ecuatorial del disco.
fn disk_sample(
  r: f32,
  rs: f32,
  b_axis: f32,
  sense: f32,
  expo: f32,
  r_in: f32,
  r_out: f32,
  psi: f32,
  time: f32,
  crossing: i32
) -> vec4f {
  let M = 0.5 * rs;
  let rn = clamp((r - r_in) / max(r_out - r_in, 1e-4), 0.0, 1.0);
  // Perfil de Shakura-Sunyaev con suavizado en el borde exterior.
  let em_raw = max(1.0 - sqrt(r_in / r), 0.0) / (r * r * r);
  let r_peak = (49.0 / 36.0) * r_in;
  let em_peak = (1.0 / 7.0) / (r_peak * r_peak * r_peak);
  let i_em = em_raw / em_peak;
  let inner_fade = smoothstep(0.0, 0.045, rn);
  let outer_fade = pow(max(1.0 - smoothstep(0.32, 1.0, rn), 0.0), 1.55);

  let omega = sense * sqrt(M / (r * r * r));
  let psi_flow = psi - omega * time * DISK_OMEGA_SCALE;
  let swirl = psi_flow + 11.5 / sqrt(max(r, r_in));
  // Coordenadas continuas en el ángulo para evitar costura en ±π.
  let s_a = vec3f(cos(swirl) * r * 0.42, sin(swirl) * r * 0.42, r * 0.72);
  let warp = fbm5(s_a * 0.55 + vec3f(0.0, time * 0.04, 0.0));
  let fine = fbm5(vec3f(cos(swirl + warp * 1.45) * 2.1, sin(swirl + warp * 1.45) * 2.1, r * 1.65));
  let rings = 0.60 + 0.40 * sin(r * 4.4 + warp * 6.2 - time * 0.28);
  let streaks = mix(0.28, 1.55, clamp(fine * 0.72 + rings * 0.28, 0.0, 1.0));
  let hot_arcs = pow(clamp(fine, 0.0, 1.0), 2.8) * 1.65;

  // Corrimiento gravitatorio + Doppler beaming relativista (controlado para
  // conservar color cálido dorado/ámbar sin quemar todo el disco a blanco).
  let g_num = sqrt(max(1.0 - 3.0 * M / r, 1e-5));
  let g = clamp(g_num / max(1.0 - omega * b_axis, 0.16), 0.28, 2.35);
  let boost = pow(g, 2.65);

  // Temperatura efectiva en Kelvin: borde ámbar-rojizo -> oro fundido -> crema incandescente.
  let temp_profile = pow(max(i_em, 1e-5), 0.30);
  let kelvin = (1500.0 + 4800.0 * temp_profile * (0.68 + 0.38 * fine)) * clamp(g, 0.65, 1.38);
  let tint = blackbody(kelvin);

  // Los cruces secundarios (anillo de fotones) conservan nitidez incandescente.
  let order_boost = select(1.0, 1.35, crossing >= 1);
  let density = inner_fade * outer_fade
    * (0.48 + 0.52 * clamp(warp * 0.75 + rings * 0.25, 0.0, 1.0));
  let emission = tint
    * (i_em * (streaks + hot_arcs * 0.75) * boost * outer_fade * inner_fade
      * expo * 0.92 * order_boost);
  // Mayor opacidad en el plano primario para que el frente tape limpiamente el arco trasero.
  let alpha = clamp(density * (0.94 - 0.28 * rn) * select(1.0, 0.78, crossing >= 1), 0.0, 0.985);
  return vec4f(emission, alpha);
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let rs = p.cam.w;
  let aspect = p.right.w;
  let uv = vec2f(in.uv.x * aspect, in.uv.y);

  let dir = normalize(p.fwd.xyz + p.right.xyz * uv.x + p.up.xyz * uv.y);
  let cam_pos = p.cam.xyz;
  let r0 = length(cam_pos);

  let nv = cross(cam_pos, dir);
  let nl = length(nv);
  if (nl < 1e-7) {
    if (dot(dir, cam_pos) < 0.0) {
      return vec4f(0.0, 0.0, 0.0, 1.0);
    }
    return vec4f(starfield(dir), 1.0);
  }
  let nhat = nv / nl;
  let b1 = cam_pos / r0;
  let b2 = normalize(cross(nhat, b1));

  let cr = dot(dir, b1);
  let ct = dot(dir, b2);
  var u = 1.0 / r0;
  var du = -cr * sqrt(max(1.0 - rs / r0, 1e-9)) / (r0 * ct);

  let inv = du * du + u * u - rs * u * u * u;
  let b = inverseSqrt(max(inv, 1e-12));
  let b_axis = b * nhat.y;

  let steps = i32(p.cfg.x);
  let h = p.cfg.y / f32(steps);
  let r_in = p.cfg.z;
  let r_out = p.cfg.w;
  let u_far = 1.0 / p.disco.w;
  let curv = p.disco.y;
  let sense = p.disco.x;
  let expo = p.disco.z;

  let denom = abs(b1.y) + abs(b2.y);
  let phi_c0 = atan2(-b1.y, b2.y);

  var phi = 0.0;
  var accum = vec3f(0.0);
  var trans = 1.0;
  var crossings = 0;
  var max_u = u;
  var resolved = false;

  for (var i = 0; i < steps; i = i + 1) {
    let k1u = du;
    let k1d = curv * 1.5 * rs * u * u - u;
    let u2 = u + 0.5 * h * k1u;
    let k2u = du + 0.5 * h * k1d;
    let k2d = curv * 1.5 * rs * u2 * u2 - u2;
    let u3 = u + 0.5 * h * k2u;
    let k3u = du + 0.5 * h * k2d;
    let k3d = curv * 1.5 * rs * u3 * u3 - u3;
    let u4 = u + h * k3u;
    let k4u = du + h * k3d;
    let k4d = curv * 1.5 * rs * u4 * u4 - u4;

    let un = u + (h / 6.0) * (k1u + 2.0 * k2u + 2.0 * k3u + k4u);
    let dun = du + (h / 6.0) * (k1d + 2.0 * k2d + 2.0 * k3d + k4d);
    let phin = phi + h;
    max_u = max(max_u, un);

    if (denom > 1e-7 && trans > 0.015) {
      let k = floor((phi - phi_c0) / PI) + 1.0;
      let phic = phi_c0 + k * PI;
      if (phic > phi && phic <= phin) {
        let t = (phic - phi) / h;
        let t2 = t * t;
        let t3 = t2 * t;
        let uc = (2.0 * t3 - 3.0 * t2 + 1.0) * u
               + (t3 - 2.0 * t2 + t) * h * du
               + (-2.0 * t3 + 3.0 * t2) * un
               + (t3 - t2) * h * dun;
        if (uc > 0.0) {
          let rc = 1.0 / uc;
          if (rc > r_in && rc < r_out) {
            let pc = (cos(phic) * b1 + sin(phic) * b2) / uc;
            let psi = atan2(pc.z, pc.x);
            let sample = disk_sample(
              rc, rs, b_axis, sense, expo, r_in, r_out, psi, p.extra.z, crossings
            );
            accum += trans * sample.rgb;
            trans *= (1.0 - sample.a);
            crossings += 1;
          }
        }
      }
    }

    if (un >= 1.0 / rs) {
      resolved = true;
      break;
    }
    if (un <= u_far || un <= 0.0) {
      // Interpolar linealmente el ángulo exacto de salida evita anillos concéntricos.
      let denom_u = max(u - un, 1e-9);
      let t_esc = clamp((u - max(u_far, 0.0)) / denom_u, 0.0, 1.0);
      let phi_esc = phi + h * t_esc;
      let u_esc = max(mix(u, un, t_esc), 0.0);
      let du_esc = mix(du, dun, t_esc);
      let r_hat = cos(phi_esc) * b1 + sin(phi_esc) * b2;
      let t_hat = -sin(phi_esc) * b1 + cos(phi_esc) * b2;
      let escape_dir = normalize(-du_esc * r_hat + u_esc * t_hat);
      accum += trans * starfield(escape_dir);
      resolved = true;
      break;
    }
    u = un;
    du = dun;
    phi = phin;
  }

  if (!resolved && du <= 0.0) {
    let r_hat = cos(phi) * b1 + sin(phi) * b2;
    let t_hat = -sin(phi) * b1 + cos(phi) * b2;
    let escape_dir = normalize(-du * r_hat + max(u, 0.0) * t_hat);
    accum += trans * starfield(escape_dir);
  }

  // Realce sutil del anillo de fotones cerca de b_crit = (3*sqrt(3)/2) * r_s.
  let b_crit = 2.59807621 * rs;
  let ring_dist = abs(b - b_crit) / rs;
  let ring_glow = exp(-ring_dist * ring_dist * 560.0)
    * (0.30 + 0.52 * clamp(nhat.y + 0.5, 0.0, 1.0));
  let doppler_tint = blackbody(3400.0 + 2800.0 * clamp(nhat.y, -0.5, 1.0));
  accum += doppler_tint * ring_glow * trans * expo * 0.95;

  // Corona tenue por aproximación rasante a la esfera de fotones.
  let min_r = 1.0 / max(max_u, 1e-6);
  if (min_r > rs && min_r < 2.2 * rs) {
    let graze = exp(-(min_r - 1.5 * rs) * (min_r - 1.5 * rs) * 9.0);
    accum += vec3f(0.95, 0.55, 0.24) * graze * trans * 0.06 * expo;
  }

  return vec4f(max(accum, vec3f(0.0)), 1.0);
}
"""


def _gaussian_kernel_1d(sigma: float) -> np.ndarray:
    radius = max(1, math.ceil(3.0 * sigma))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-(x * x) / (2.0 * sigma * sigma))
    kernel /= kernel.sum()
    return kernel


def _blur_separable(img: np.ndarray, sigma: float) -> np.ndarray:
    kernel = _gaussian_kernel_1d(sigma)
    r = len(kernel) // 2
    out_x = np.zeros_like(img, dtype=np.float32)
    padded_x = np.pad(img, ((0, 0), (r, r), (0, 0)), mode="edge")
    for k, w in enumerate(kernel):
        out_x += w * padded_x[:, k : k + img.shape[1], :]
    out = np.zeros_like(img, dtype=np.float32)
    padded_y = np.pad(out_x, ((r, r), (0, 0), (0, 0)), mode="edge")
    for k, w in enumerate(kernel):
        out += w * padded_y[k : k + img.shape[0], :, :]
    return out


def _upsample_bilinear(img: np.ndarray, height: int, width: int) -> np.ndarray:
    """Reescalado bilineal suave para evitar rejillas al ampliar el bloom."""
    sh, sw, _ch = img.shape
    if sh == height and sw == width:
        return img
    ys = np.linspace(0.0, sh - 1.0, height, dtype=np.float32)
    xs = np.linspace(0.0, sw - 1.0, width, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, sh - 1)
    x1 = np.minimum(x0 + 1, sw - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    tmp_y = img[y0] * (1.0 - wy) + img[y1] * wy
    return tmp_y[:, x0] * (1.0 - wx) + tmp_y[:, x1] * wx


def apply_cinema_bloom(
    hdr: np.ndarray,
    *,
    threshold: float = 0.72,
    strength: float = 0.36,
) -> np.ndarray:
    """Aplica *bloom* HDR multiescala en espacio lineal antes del *tone mapping*."""
    rgb = np.maximum(hdr[:, :, :3].astype(np.float32, copy=False), 0.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    excess = np.maximum(lum - threshold, 0.0) / np.maximum(lum, 1e-5)
    bright = rgb * excess[:, :, None]

    # Dos escalas con upsampling bilineal suave: halo apretado + resplandor amplio.
    h, w = rgb.shape[:2]
    tight = _blur_separable(bright[::2, ::2], sigma=2.5)
    wide = _blur_separable(bright[::4, ::4], sigma=5.5)
    glow_tight = _upsample_bilinear(tight, h, w)
    glow_wide = _upsample_bilinear(wide, h, w)
    bloom = glow_tight * 0.55 + glow_wide * 0.45
    return rgb + bloom * strength


__all__ = [
    "CINEMA_DISTANCE",
    "CINEMA_EXPOSURE",
    "CINEMA_INCLINATION",
    "CINEMA_PHI_MAX",
    "WGSL_FS_CINEMA",
    "apply_cinema_bloom",
]
