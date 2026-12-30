//! Planos de Cámara Cinemáticos (`cinema_pro`) para `arco-editor` v4.0:
//! 5 generadores de planos en 1 clic sobre la Línea de Tiempo.

use crate::scene::SceneDocument;
use crate::timeline::{CameraKeyframe, TimelineState};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CinemaPreset {
    Orbit360,
    DroneFlyover,
    CraneReveal,
    DollyIn,
    LowTracking,
}

impl CinemaPreset {
    pub const ALL: &'static [CinemaPreset] = &[
        CinemaPreset::Orbit360,
        CinemaPreset::DroneFlyover,
        CinemaPreset::CraneReveal,
        CinemaPreset::DollyIn,
        CinemaPreset::LowTracking,
    ];

    pub fn label(self) -> &'static str {
        match self {
            CinemaPreset::Orbit360 => "Órbita 360°",
            CinemaPreset::DroneFlyover => "Barrido Drone",
            CinemaPreset::CraneReveal => "Grúa Ascendente",
            CinemaPreset::DollyIn => "Zoom Dramático",
            CinemaPreset::LowTracking => "Persecución Baja",
        }
    }
}

pub fn apply_cinema_preset(
    timeline: &mut TimelineState,
    preset: CinemaPreset,
    doc: &SceneDocument,
    focus: Vec3,
    radius: f32,
) {
    let dur = timeline.duration.max(5.0);
    timeline.duration = dur;
    timeline.keyframes.clear();
    let sp = Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + 1.0, doc.gameplay.spawn[2] as f32);
    let gp = Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + 1.0, doc.gameplay.goal[2] as f32);
    let r = radius.clamp(8.0, 70.0);

    for i in 0..=4 {
        let u = (i as f32) / 4.0;
        let t = u * dur;
        let kf = match preset {
            CinemaPreset::Orbit360 => CameraKeyframe {
                time: t,
                target: focus,
                yaw: u * std::f32::consts::TAU,
                pitch: 0.42,
                distance: r,
            },
            CinemaPreset::DroneFlyover => CameraKeyframe {
                time: t,
                target: sp.lerp(gp, u),
                yaw: -0.35 + u * 0.70,
                pitch: 0.58 - u * 0.22,
                distance: r * (0.95 - 0.15 * u),
            },
            CinemaPreset::CraneReveal => CameraKeyframe {
                time: t,
                target: focus + Vec3::Y * (u * 3.5),
                yaw: 0.45 + u * 0.35,
                pitch: 0.12 + u * 0.72,
                distance: r * (0.65 + u * 0.65),
            },
            CinemaPreset::DollyIn => CameraKeyframe {
                time: t,
                target: focus,
                yaw: 0.52,
                pitch: 0.32 - u * 0.10,
                distance: r * (1.45 - u * 0.92),
            },
            CinemaPreset::LowTracking => CameraKeyframe {
                time: t,
                target: sp.lerp(gp, u) + Vec3::Y * 0.8,
                yaw: 0.25 * (u * std::f32::consts::PI).sin(),
                pitch: 0.10,
                distance: (r * 0.45).max(5.5),
            },
        };
        timeline.keyframes.push(kf);
    }
    timeline.follow_camera_track = true;
    timeline.looping = true;
    timeline.time = 0.0;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_five_cinema_presets_populate_keyframes() {
        let doc = SceneDocument::showcase();
        let mut tl = TimelineState::default();
        for &p in CinemaPreset::ALL {
            apply_cinema_preset(&mut tl, p, &doc, Vec3::ZERO, 20.0);
            assert_eq!(tl.keyframes.len(), 5);
            assert!(tl.follow_camera_track);
        }
    }
}
