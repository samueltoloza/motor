//! Estudio de Animación (`anim_studio`) para `arco-editor` v3.5:
//! presets de movimiento en 1 clic (`Ascensor`, `Deslizar X/Z`, `Flotar`, `Pistón`, `Ola`)
//! y generador automático de **Órbita 360°** de keyframes de cámara en la Línea de Tiempo.

use crate::scene::{MoverSpec, SceneDocument};
use crate::timeline::{CameraKeyframe, TimelineState};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MotionPreset {
    Elevator,
    SlideX,
    SlideZ,
    GentleFloat,
    FastPiston,
    SyncWave,
    Stop,
}

impl MotionPreset {
    pub const ALL: &'static [MotionPreset] = &[
        MotionPreset::Elevator,
        MotionPreset::SlideX,
        MotionPreset::SlideZ,
        MotionPreset::GentleFloat,
        MotionPreset::FastPiston,
        MotionPreset::SyncWave,
        MotionPreset::Stop,
    ];

    pub fn label(self) -> &'static str {
        match self {
            MotionPreset::Elevator => "Ascensor",
            MotionPreset::SlideX => "Deslizar X",
            MotionPreset::SlideZ => "Deslizar Z",
            MotionPreset::GentleFloat => "Flotar",
            MotionPreset::FastPiston => "Pistón",
            MotionPreset::SyncWave => "Ola",
            MotionPreset::Stop => "Detener",
        }
    }
}

pub fn apply_motion_preset(doc: &mut SceneDocument, indices: &[usize], preset: MotionPreset) -> usize {
    let mut touched = 0usize;
    for (k, &idx) in indices.iter().enumerate() {
        let Some(o) = doc.objects.get_mut(idx) else { continue };
        if !o.collider && preset != MotionPreset::Stop {
            continue;
        }
        o.mover = match preset {
            MotionPreset::Elevator => Some(MoverSpec { offset: [0.0, 3.0, 0.0], speed: 1.4 }),
            MotionPreset::SlideX => Some(MoverSpec { offset: [4.0, 0.0, 0.0], speed: 1.5 }),
            MotionPreset::SlideZ => Some(MoverSpec { offset: [0.0, 0.0, 4.0], speed: 1.5 }),
            MotionPreset::GentleFloat => Some(MoverSpec { offset: [0.0, 0.85, 0.0], speed: 1.0 }),
            MotionPreset::FastPiston => Some(MoverSpec { offset: [0.0, 2.2, 0.0], speed: 3.4 }),
            MotionPreset::SyncWave => Some(MoverSpec {
                offset: [0.0, 1.4 + (k as f64) * 0.25, 0.0],
                speed: 1.2 + (k as f64) * 0.28,
            }),
            MotionPreset::Stop => None,
        };
        touched += 1;
    }
    touched
}

/// Genera 5 keyframes orbitales de 360° alrededor de `center` y activa el seguimiento.
pub fn generate_orbit_keyframes(
    timeline: &mut TimelineState,
    center: Vec3,
    distance: f32,
    pitch: f32,
) {
    timeline.keyframes.clear();
    let dur = timeline.duration.max(4.0);
    timeline.duration = dur;
    let steps = 4usize;
    for i in 0..=steps {
        let t = dur * (i as f32) / (steps as f32);
        let yaw = std::f32::consts::TAU * (i as f32) / (steps as f32);
        timeline.keyframes.push(CameraKeyframe {
            time: t,
            target: center,
            yaw,
            pitch: pitch.clamp(0.08, 1.15),
            distance: distance.clamp(6.0, 90.0),
        });
    }
    timeline.follow_camera_track = true;
    timeline.looping = true;
    timeline.time = 0.0;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn motion_presets_apply_and_stop() {
        let mut doc = SceneDocument::example();
        assert_eq!(apply_motion_preset(&mut doc, &[0], MotionPreset::Elevator), 1);
        assert!(doc.objects[0].mover.is_some());
        assert_eq!(apply_motion_preset(&mut doc, &[0], MotionPreset::Stop), 1);
        assert!(doc.objects[0].mover.is_none());
    }

    #[test]
    fn generate_orbit_keyframes_fills_timeline() {
        let mut tl = TimelineState::default();
        generate_orbit_keyframes(&mut tl, Vec3::ZERO, 20.0, 0.42);
        assert_eq!(tl.keyframes.len(), 5);
        assert!(tl.follow_camera_track);
    }
}
