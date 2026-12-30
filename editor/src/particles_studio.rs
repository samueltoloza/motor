//! Estudio de Sistemas de Partículas 3D guardables en escena (`studio.particle_emitters`):
//! presets (`Fuego`, `Humo`, `Chispas`, `Lluvia`, `Mágico`, `Confeti`), simulación en vivo
//! y emisión de *billboards* HDR hacia la GPU para activar el Bloom HDR multipaso real.

use crate::mesh::GpuVertex;
use glam::Vec3;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum ParticlePreset {
    Fire,
    Smoke,
    Sparks,
    LocalRain,
    Magic,
    Confetti,
}

impl ParticlePreset {
    pub const ALL: &'static [ParticlePreset] = &[
        ParticlePreset::Fire,
        ParticlePreset::Smoke,
        ParticlePreset::Sparks,
        ParticlePreset::LocalRain,
        ParticlePreset::Magic,
        ParticlePreset::Confetti,
    ];

    pub fn label(self) -> &'static str {
        match self {
            ParticlePreset::Fire => "Fuego",
            ParticlePreset::Smoke => "Humo",
            ParticlePreset::Sparks => "Chispas",
            ParticlePreset::LocalRain => "Lluvia local",
            ParticlePreset::Magic => "Mágico",
            ParticlePreset::Confetti => "Confeti",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct ParticleEmitter {
    pub name: String,
    pub preset: ParticlePreset,
    pub position: [f64; 3],
    pub rate: f32,
    pub lifetime: f32,
    pub speed: f32,
    pub spread: f32,
    pub gravity: f32,
    pub size: f32,
    pub color_start: [f32; 3],
    pub color_end: [f32; 3],
    pub hdr_boost: f32,
    pub enabled: bool,
}

impl Default for ParticleEmitter {
    fn default() -> Self {
        Self::from_preset("Fuego_1", ParticlePreset::Fire, [0.0, 1.0, 0.0])
    }
}

impl ParticleEmitter {
    pub fn from_preset(name: impl Into<String>, preset: ParticlePreset, pos: [f64; 3]) -> Self {
        let (rate, life, speed, spread, grav, size, c0, c1, boost) = match preset {
            ParticlePreset::Fire => (28.0, 0.9, 2.8, 0.45, 1.4, 0.36, [1.0, 0.72, 0.16], [0.92, 0.16, 0.04], 2.2),
            ParticlePreset::Smoke => (14.0, 2.2, 1.6, 0.65, 0.8, 0.58, [0.46, 0.46, 0.50], [0.16, 0.16, 0.20], 0.9),
            ParticlePreset::Sparks => (26.0, 0.75, 5.2, 1.35, -9.0, 0.14, [1.0, 0.92, 0.42], [1.0, 0.28, 0.06], 3.0),
            ParticlePreset::LocalRain => (42.0, 1.1, 0.5, 4.5, -14.0, 0.10, [0.58, 0.78, 1.0], [0.35, 0.55, 0.9], 1.1),
            ParticlePreset::Magic => (22.0, 1.4, 2.1, 1.2, 0.4, 0.24, [0.22, 0.96, 1.0], [0.84, 0.28, 1.0], 2.5),
            ParticlePreset::Confetti => (24.0, 1.8, 4.0, 1.8, -4.2, 0.20, [1.0, 0.36, 0.62], [0.28, 0.96, 0.48], 1.6),
        };
        Self {
            name: name.into(),
            preset,
            position: pos,
            rate,
            lifetime: life,
            speed,
            spread,
            gravity: grav,
            size,
            color_start: c0,
            color_end: c1,
            hdr_boost: boost,
            enabled: true,
        }
    }
}

#[derive(Clone, Debug)]
struct LiveParticle {
    pos: Vec3,
    vel: Vec3,
    age: f32,
    max_age: f32,
    size: f32,
    color_start: [f32; 3],
    color_end: [f32; 3],
    hdr_boost: f32,
}

#[derive(Clone, Debug, Default)]
pub struct ParticleRuntime {
    particles: Vec<LiveParticle>,
    accum: Vec<f32>,
    rng: u64,
}

impl ParticleRuntime {
    fn next_f32(&mut self) -> f32 {
        if self.rng == 0 {
            self.rng = 0x5A17_BEEF_1234_5678;
        }
        self.rng = self
            .rng
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((self.rng >> 40) as f32) / ((1u64 << 24) as f32)
    }

    pub fn active_count(&self) -> usize {
        self.particles.len()
    }

    pub fn clear(&mut self) {
        self.particles.clear();
        self.accum.clear();
    }

    pub fn step(&mut self, emitters: &[ParticleEmitter], dt: f32) {
        let dt = dt.clamp(0.001, 0.05);
        if self.accum.len() != emitters.len() {
            self.accum.resize(emitters.len(), 0.0);
        }

        for (ei, em) in emitters.iter().enumerate() {
            if !em.enabled || em.rate <= 0.01 {
                continue;
            }
            self.accum[ei] += em.rate.min(120.0) * dt;
            let origin = Vec3::new(em.position[0] as f32, em.position[1] as f32, em.position[2] as f32);
            while self.accum[ei] >= 1.0 && self.particles.len() < 1200 {
                self.accum[ei] -= 1.0;
                let rx = self.next_f32() * 2.0 - 1.0;
                let rz = self.next_f32() * 2.0 - 1.0;
                let ry = self.next_f32();
                let (pos, vel) = if em.preset == ParticlePreset::LocalRain {
                    (
                        origin + Vec3::new(rx * em.spread, 4.5 + ry * 2.0, rz * em.spread),
                        Vec3::new(0.0, -em.speed * 2.0, 0.0),
                    )
                } else {
                    let v = Vec3::new(
                        rx * em.spread,
                        (0.65 + 0.55 * ry) * em.speed,
                        rz * em.spread,
                    );
                    (origin + Vec3::new(rx * 0.16, 0.0, rz * 0.16), v)
                };
                self.particles.push(LiveParticle {
                    pos,
                    vel,
                    age: 0.0,
                    max_age: (em.lifetime * (0.75 + 0.5 * ry)).max(0.15),
                    size: em.size.max(0.04),
                    color_start: em.color_start,
                    color_end: em.color_end,
                    hdr_boost: em.hdr_boost.max(0.1),
                });
            }
        }

        let grav = emitters.first().map(|e| e.gravity).unwrap_or(-2.0);
        for p in &mut self.particles {
            p.age += dt;
            let g_use = if p.max_age > 1.5 && p.hdr_boost < 1.2 {
                0.8
            } else if p.hdr_boost >= 2.8 {
                -9.0
            } else if p.hdr_boost >= 2.0 && p.max_age < 1.2 {
                1.4
            } else {
                grav
            };
            p.vel.y += g_use * dt;
            p.pos += p.vel * dt;
        }
        self.particles.retain(|p| p.age < p.max_age);
    }

    pub fn append_particle_geometry(
        &self,
        eye_pos: Vec3,
        verts: &mut Vec<GpuVertex>,
        indices: &mut Vec<u32>,
    ) {
        for p in &self.particles {
            let t = (p.age / p.max_age).clamp(0.0, 1.0);
            let fwd = (eye_pos - p.pos).normalize_or(Vec3::Z);
            let right = Vec3::Y.cross(fwd).normalize_or(Vec3::X);
            let up = fwd.cross(right).normalize_or(Vec3::Y);
            let hs = p.size * (1.0 - t * 0.55) * 0.5;
            let c = [
                (p.color_start[0] + (p.color_end[0] - p.color_start[0]) * t) * p.hdr_boost,
                (p.color_start[1] + (p.color_end[1] - p.color_start[1]) * t) * p.hdr_boost,
                (p.color_start[2] + (p.color_end[2] - p.color_start[2]) * t) * p.hdr_boost,
                1.0,
            ];
            let p0 = p.pos - right * hs - up * hs;
            let p1 = p.pos + right * hs - up * hs;
            let p2 = p.pos + right * hs + up * hs;
            let p3 = p.pos - right * hs + up * hs;
            let base = verts.len() as u32;
            for corner in [p0, p1, p2, p3] {
                verts.push(GpuVertex {
                    pos: corner.to_array(),
                    normal: fwd.to_array(),
                    color: c,
                    params: [0.0, 0.25, 0.0, 0.0],
                    uv_tex: [0.0, 0.0, 0.0, 0.0],
                });
            }
            indices.extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn particles_simulate_and_emit_hdr_billboards() {
        let emitters: Vec<ParticleEmitter> = ParticlePreset::ALL
            .iter()
            .enumerate()
            .map(|(i, &p)| ParticleEmitter::from_preset(format!("E_{i}"), p, [i as f64, 1.0, 0.0]))
            .collect();
        let mut rt = ParticleRuntime::default();
        for _ in 0..20 {
            rt.step(&emitters, 0.03);
        }
        assert!(rt.active_count() > 10);
        let mut v = Vec::new();
        let mut i = Vec::new();
        rt.append_particle_geometry(Vec3::new(0.0, 3.0, 8.0), &mut v, &mut i);
        assert_eq!(v.len(), rt.active_count() * 4);
        assert_eq!(i.len(), rt.active_count() * 6);
        assert!(v.iter().all(|vx| vx.pos.iter().all(|c| c.is_finite())));
    }
}
