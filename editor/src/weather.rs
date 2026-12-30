//! Sistema de clima y partículas 3D en tiempo real para `arco-editor` v1.5.
//! Emite segmentos de línea deterministas (`LineVertex`) alrededor del objetivo
//! de cámara para lluvia, nieve, brasas ascendentes y luciérnagas parpadeantes.

use crate::mesh::LineVertex;
use glam::Vec3;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum WeatherKind {
    Clear,
    Rain,
    Snow,
    Embers,
    Fireflies,
}

impl WeatherKind {
    pub const ALL: &'static [WeatherKind] = &[
        WeatherKind::Clear,
        WeatherKind::Rain,
        WeatherKind::Snow,
        WeatherKind::Embers,
        WeatherKind::Fireflies,
    ];

    pub fn label(self) -> &'static str {
        match self {
            WeatherKind::Clear => "Despejado",
            WeatherKind::Rain => "Lluvia",
            WeatherKind::Snow => "Nieve",
            WeatherKind::Embers => "Brasas",
            WeatherKind::Fireflies => "Luciérnagas",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct WeatherState {
    pub kind: WeatherKind,
    pub intensity: f32,
    pub wind_x: f32,
    pub wind_z: f32,
}

impl Default for WeatherState {
    fn default() -> Self {
        Self {
            kind: WeatherKind::Clear,
            intensity: 0.65,
            wind_x: 0.8,
            wind_z: 0.3,
        }
    }
}

#[inline]
fn hash_f32(seed: u32) -> f32 {
    let mut x = seed.wrapping_mul(747_796_405).wrapping_add(2_891_336_453);
    x = ((x >> ((x >> 28).wrapping_add(4))) ^ x).wrapping_mul(277_803_737);
    x = (x >> 22) ^ x;
    (x as f32) / (u32::MAX as f32)
}

#[inline]
fn wrap_unit(v: f32) -> f32 {
    let r = v.rem_euclid(1.0);
    if r.is_finite() { r } else { 0.0 }
}

/// Añade líneas de partículas climáticas alrededor de `anchor` y devuelve el
/// número de partículas emitidas.
pub fn append_weather_lines(
    lines: &mut Vec<LineVertex>,
    weather: &WeatherState,
    anchor: Vec3,
    time_sec: f32,
) -> usize {
    if weather.kind == WeatherKind::Clear || weather.intensity <= 0.01 {
        return 0;
    }

    let intensity = weather.intensity.clamp(0.05, 1.0);
    let count = (120.0 + intensity * 300.0).round() as usize;
    let span_xz = 44.0_f32;
    let half_xz = span_xz * 0.5;
    let span_y = 18.0_f32;
    let base_y = anchor.y - 3.0;
    let t = time_sec;

    match weather.kind {
        WeatherKind::Clear => 0,
        WeatherKind::Rain => {
            lines.reserve(count * 2);
            let streak_len = 0.65_f32 + intensity * 0.35;
            let fall_speed = 18.0_f32;
            let vx = weather.wind_x * 1.4;
            let vz = weather.wind_z * 1.4;
            let dir = Vec3::new(vx, -fall_speed, vz).normalize_or_zero();
            for i in 0..count {
                let id = i as u32;
                let rx = hash_f32(id.wrapping_mul(3).wrapping_add(11));
                let ry = hash_f32(id.wrapping_mul(3).wrapping_add(23));
                let rz = hash_f32(id.wrapping_mul(3).wrapping_add(37));

                let x = anchor.x - half_xz + wrap_unit(rx + t * vx / span_xz) * span_xz;
                let y = base_y + wrap_unit(ry - t * fall_speed / span_y) * span_y;
                let z = anchor.z - half_xz + wrap_unit(rz + t * vz / span_xz) * span_xz;

                let p0 = Vec3::new(x, y, z);
                let p1 = p0 + dir * streak_len;
                let alpha = 0.34 + 0.32 * hash_f32(id.wrapping_add(991));
                let col = [0.68, 0.84, 0.98, alpha];
                lines.push(LineVertex { pos: p0.to_array(), color: col });
                lines.push(LineVertex { pos: p1.to_array(), color: [0.46, 0.66, 0.90, alpha * 0.35] });
            }
            count
        }
        WeatherKind::Snow => {
            lines.reserve(count * 6);
            let fall_speed = 2.2_f32;
            let r_flake = 0.11_f32;
            for i in 0..count {
                let id = i as u32;
                let rx = hash_f32(id.wrapping_mul(5).wrapping_add(17));
                let ry = hash_f32(id.wrapping_mul(5).wrapping_add(41));
                let rz = hash_f32(id.wrapping_mul(5).wrapping_add(67));
                let phase = hash_f32(id.wrapping_add(313)) * std::f32::consts::TAU;

                let sway_x = (t * 1.15 + phase).sin() * 0.9;
                let sway_z = (t * 0.85 + phase * 1.3).cos() * 0.7;
                let x = anchor.x - half_xz + wrap_unit(rx + (t * weather.wind_x * 0.55 + sway_x) / span_xz) * span_xz;
                let y = base_y + wrap_unit(ry - t * (fall_speed * (0.75 + 0.5 * rx)) / span_y) * span_y;
                let z = anchor.z - half_xz + wrap_unit(rz + (t * weather.wind_z * 0.55 + sway_z) / span_xz) * span_xz;

                let c = Vec3::new(x, y, z);
                let col = [0.90, 0.95, 1.0, 0.82];
                lines.push(LineVertex { pos: [c.x - r_flake, c.y, c.z], color: col });
                lines.push(LineVertex { pos: [c.x + r_flake, c.y, c.z], color: col });
                lines.push(LineVertex { pos: [c.x, c.y - r_flake, c.z], color: col });
                lines.push(LineVertex { pos: [c.x, c.y + r_flake, c.z], color: col });
                lines.push(LineVertex { pos: [c.x, c.y, c.z - r_flake], color: col });
                lines.push(LineVertex { pos: [c.x, c.y, c.z + r_flake], color: col });
            }
            count
        }
        WeatherKind::Embers => {
            lines.reserve(count * 2);
            let rise_speed = 3.2_f32;
            for i in 0..count {
                let id = i as u32;
                let rx = hash_f32(id.wrapping_mul(7).wrapping_add(13));
                let ry = hash_f32(id.wrapping_mul(7).wrapping_add(29));
                let rz = hash_f32(id.wrapping_mul(7).wrapping_add(53));
                let phase = hash_f32(id.wrapping_add(571)) * std::f32::consts::TAU;

                let u_y = wrap_unit(ry + t * (rise_speed * (0.7 + 0.6 * rx)) / span_y);
                let swirl_x = (t * 2.1 + phase + u_y * 7.0).sin() * 1.1;
                let swirl_z = (t * 1.7 + phase * 0.9 + u_y * 6.0).cos() * 1.1;

                let x = anchor.x - half_xz + wrap_unit(rx + (t * weather.wind_x * 0.9 + swirl_x) / span_xz) * span_xz;
                let y = base_y + u_y * span_y;
                let z = anchor.z - half_xz + wrap_unit(rz + (t * weather.wind_z * 0.9 + swirl_z) / span_xz) * span_xz;

                let p0 = Vec3::new(x, y, z);
                let p1 = p0 + Vec3::new(weather.wind_x * 0.08, 0.28, weather.wind_z * 0.08);
                let flicker = 0.55 + 0.45 * (t * 8.0 + phase).sin();
                let g = 0.28 + 0.45 * hash_f32(id.wrapping_add(733));
                lines.push(LineVertex { pos: p0.to_array(), color: [1.0, g, 0.08, flicker] });
                lines.push(LineVertex { pos: p1.to_array(), color: [1.0, 0.85, 0.25, flicker * 0.4] });
            }
            count
        }
        WeatherKind::Fireflies => {
            let ff_count = (count / 2).max(40);
            lines.reserve(ff_count * 4);
            for i in 0..ff_count {
                let id = i as u32;
                let rx = hash_f32(id.wrapping_mul(11).wrapping_add(19));
                let ry = hash_f32(id.wrapping_mul(11).wrapping_add(43));
                let rz = hash_f32(id.wrapping_mul(11).wrapping_add(89));
                let phase = hash_f32(id.wrapping_add(1013)) * std::f32::consts::TAU;

                let x = anchor.x - half_xz * 0.85 + rx * span_xz * 0.85 + (t * 0.55 + phase).sin() * 1.6;
                let y = anchor.y - 1.5 + ry * 9.5 + (t * 0.85 + phase * 1.4).sin() * 0.9;
                let z = anchor.z - half_xz * 0.85 + rz * span_xz * 0.85 + (t * 0.48 + phase * 0.8).cos() * 1.6;

                let pulse = (0.5 + 0.5 * (t * (1.8 + rx * 2.2) + phase).sin()).powi(2);
                let sz = 0.12 + 0.14 * pulse;
                let c = Vec3::new(x, y, z);
                let col = [0.76 + 0.24 * ry, 0.98, 0.30, 0.22 + 0.78 * pulse];
                lines.push(LineVertex { pos: [c.x - sz, c.y, c.z], color: col });
                lines.push(LineVertex { pos: [c.x + sz, c.y, c.z], color: col });
                lines.push(LineVertex { pos: [c.x, c.y - sz, c.z], color: col });
                lines.push(LineVertex { pos: [c.x, c.y + sz, c.z], color: col });
            }
            ff_count
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clear_weather_emits_no_particles() {
        let mut lines = Vec::new();
        let w = WeatherState::default();
        let n = append_weather_lines(&mut lines, &w, Vec3::ZERO, 2.5);
        assert_eq!(n, 0);
        assert!(lines.is_empty());
    }

    #[test]
    fn all_active_weathers_emit_even_finite_lines() {
        for &kind in &[
            WeatherKind::Rain,
            WeatherKind::Snow,
            WeatherKind::Embers,
            WeatherKind::Fireflies,
        ] {
            let mut lines = Vec::new();
            let w = WeatherState {
                kind,
                intensity: 0.75,
                wind_x: 1.2,
                wind_z: -0.6,
            };
            let n = append_weather_lines(&mut lines, &w, Vec3::new(3.0, 2.0, -4.0), 5.25);
            assert!(n >= 40, "expected >= 40 particles for {kind:?}, got {n}");
            assert_eq!(lines.len() % 2, 0);
            for v in &lines {
                assert!(v.pos.iter().all(|c| c.is_finite()));
                assert!(v.color.iter().all(|c| c.is_finite()));
            }
        }
    }
}
