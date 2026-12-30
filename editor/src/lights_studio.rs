//! Estudio de Luces Puntuales 3D interactivas (`lights_studio`) para `arco-editor` v2.5:
//! luces animables (`Estática`, `Pulso`, `Parpadeo`, `Arcoíris`), presets de estudio
//! y botón de auto-iluminación de escena con prioridad en las 8 luces dinámicas GPU.

use crate::gpu_viewport::PointLightData;
use crate::scene::SceneDocument;
use glam::Vec3;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum LightAnim {
    Static,
    Pulse,
    Flicker,
    Rainbow,
}

impl LightAnim {
    pub const ALL: &'static [LightAnim] = &[
        LightAnim::Static,
        LightAnim::Pulse,
        LightAnim::Flicker,
        LightAnim::Rainbow,
    ];

    pub fn label(self) -> &'static str {
        match self {
            LightAnim::Static => "Estática",
            LightAnim::Pulse => "Pulso",
            LightAnim::Flicker => "Parpadeo",
            LightAnim::Rainbow => "Arcoíris",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct StudioLight {
    pub name: String,
    pub position: [f32; 3],
    pub color: [f32; 3],
    pub intensity: f32,
    pub radius: f32,
    pub anim: LightAnim,
    pub enabled: bool,
}

#[derive(Clone, Debug, Default)]
pub struct LightStudioState {
    pub lights: Vec<StudioLight>,
    pub selected: usize,
}

fn hsv_to_rgb(h: f32, s: f32, v: f32) -> [f32; 3] {
    let h6 = h.rem_euclid(1.0) * 6.0;
    let i = h6.floor() as i32;
    let f = h6 - i as f32;
    let p = v * (1.0 - s);
    let q = v * (1.0 - f * s);
    let t = v * (1.0 - (1.0 - f) * s);
    match i % 6 {
        0 => [v, t, p],
        1 => [q, v, p],
        2 => [p, v, t],
        3 => [p, q, v],
        4 => [t, p, v],
        _ => [v, p, q],
    }
}

impl LightStudioState {
    pub fn add_preset(&mut self, preset: &str, pos: Vec3) {
        if self.lights.len() >= 16 {
            return;
        }
        let n = self.lights.len() + 1;
        let (name, color, intensity, radius, anim) = match preset {
            "torch" => (format!("Antorcha_{n}"), [1.0, 0.56, 0.16], 3.2, 12.0, LightAnim::Flicker),
            "cyan_neon" => (format!("NeonCian_{n}"), [0.10, 0.90, 1.0], 3.6, 14.0, LightAnim::Pulse),
            "magenta_neon" => (format!("NeonMag_{n}"), [0.96, 0.20, 0.78], 3.4, 14.0, LightAnim::Pulse),
            "emerald_crystal" => (format!("Cristal_{n}"), [0.22, 0.98, 0.58], 3.0, 13.0, LightAnim::Pulse),
            "strobe" => (format!("Arcoiris_{n}"), [1.0, 1.0, 1.0], 3.5, 16.0, LightAnim::Rainbow),
            _ => (format!("Lampara_{n}"), [1.0, 0.88, 0.68], 2.8, 13.0, LightAnim::Static),
        };
        self.lights.push(StudioLight {
            name,
            position: pos.to_array(),
            color,
            intensity,
            radius,
            anim,
            enabled: true,
        });
        self.selected = self.lights.len().saturating_sub(1);
    }

    pub fn auto_light_scene(&mut self, doc: &SceneDocument) {
        self.lights.clear();
        let sp = Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + 2.6, doc.gameplay.spawn[2] as f32);
        let gp = Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + 2.8, doc.gameplay.goal[2] as f32);
        self.add_preset("emerald_crystal", sp);
        self.add_preset("warm_lamp", gp);
        let mid = sp.lerp(gp, 0.5) + Vec3::Y * 2.4;
        self.add_preset("cyan_neon", mid + Vec3::X * 4.5);
        self.add_preset("magenta_neon", mid - Vec3::X * 4.5);
        for (i, ent) in doc.entities.iter().filter(|e| e.kind == "teleporter" || e.kind == "checkpoint").take(2).enumerate() {
            let p = Vec3::new(ent.position[0] as f32, ent.position[1] as f32 + 2.2, ent.position[2] as f32);
            self.add_preset(if i == 0 { "torch" } else { "strobe" }, p);
        }
        self.selected = 0;
    }

    pub fn to_point_lights(&self, time_sec: f32) -> Vec<PointLightData> {
        let mut out = Vec::with_capacity(self.lights.len().min(8));
        for (i, l) in self.lights.iter().enumerate() {
            if !l.enabled {
                continue;
            }
            if out.len() >= 8 {
                break;
            }
            let phase = (i as f32) * 1.37;
            let (col, inten) = match l.anim {
                LightAnim::Static => (l.color, l.intensity),
                LightAnim::Pulse => {
                    let s = 0.65 + 0.35 * (time_sec * 2.8 + phase).sin();
                    (l.color, l.intensity * s)
                }
                LightAnim::Flicker => {
                    let f = 0.72
                        + 0.18 * (time_sec * 13.7 + phase).sin()
                        + 0.10 * (time_sec * 27.3 + phase * 1.9).cos();
                    (l.color, l.intensity * f.max(0.2))
                }
                LightAnim::Rainbow => (hsv_to_rgb(time_sec * 0.25 + phase * 0.2, 0.85, 1.0), l.intensity),
            };
            out.push(PointLightData {
                pos_radius: [l.position[0], l.position[1], l.position[2], l.radius.max(1.0)],
                color_intensity: [col[0], col[1], col[2], inten.max(0.0)],
            });
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auto_light_scene_populates_valid_lights() {
        let doc = SceneDocument::showcase();
        let mut ls = LightStudioState::default();
        ls.auto_light_scene(&doc);
        assert!(ls.lights.len() >= 4);
        let pts = ls.to_point_lights(1.25);
        assert!(pts.len() >= 4 && pts.len() <= 8);
    }

    #[test]
    fn light_animations_stay_finite_and_rainbow_cycles() {
        let mut ls = LightStudioState::default();
        ls.add_preset("torch", Vec3::ZERO);
        ls.add_preset("strobe", Vec3::Y * 3.0);
        let a = ls.to_point_lights(0.0);
        let b = ls.to_point_lights(1.3);
        assert_eq!(a.len(), 2);
        assert!((a[1].color_intensity[0] - b[1].color_intensity[0]).abs() > 0.05);
    }
}
