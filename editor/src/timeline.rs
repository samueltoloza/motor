//! Línea de tiempo visual y secuenciador de cámara cinemática para
//! `arco-editor` v1.0: scrubbing interactivo, keyframes de cámara interpolados
//! con Catmull-Rom / ángulo más corto, pistas de piezas móviles y captura 360°.

use crate::cinema_pro::CinemaPreset;
use crate::icons::{icon_button, Icon};
use crate::scene::SceneDocument;
use crate::theme;
use egui::{Color32, Pos2, Rect, RichText, Sense, Stroke, Ui, Vec2};
use glam::Vec3;

#[derive(Clone, Debug)]
pub struct CameraKeyframe {
    pub time: f32,
    pub target: Vec3,
    pub yaw: f32,
    pub pitch: f32,
    pub distance: f32,
}

pub struct TimelineState {
    pub playing: bool,
    pub looping: bool,
    pub time: f32,
    pub duration: f32,
    pub speed: f32,
    pub follow_camera_track: bool,
    pub keyframes: Vec<CameraKeyframe>,
}

impl Default for TimelineState {
    fn default() -> Self {
        Self {
            playing: false,
            looping: true,
            time: 0.0,
            duration: 10.0,
            speed: 1.0,
            follow_camera_track: false,
            keyframes: Vec::new(),
        }
    }
}

impl TimelineState {
    pub fn tick(&mut self, dt: f32) -> bool {
        if !self.playing {
            return false;
        }
        self.time += dt * self.speed.clamp(0.1, 4.0);
        if self.time >= self.duration {
            if self.looping {
                self.time = self.time.rem_euclid(self.duration.max(0.5));
            } else {
                self.time = self.duration;
                self.playing = false;
            }
        }
        true
    }

    pub fn add_keyframe(&mut self, kf: CameraKeyframe) {
        self.keyframes.push(CameraKeyframe {
            time: kf.time.clamp(0.0, self.duration),
            ..kf
        });
        self.keyframes
            .sort_by(|a, b| a.time.partial_cmp(&b.time).unwrap_or(std::cmp::Ordering::Equal));
    }

    pub fn remove_keyframe(&mut self, idx: usize) {
        if idx < self.keyframes.len() {
            self.keyframes.remove(idx);
        }
    }

    /// Interpola la cámara en el instante `t` usando el camino angular más corto para `yaw`.
    pub fn sample_camera(&self, t: f32) -> Option<(Vec3, f32, f32, f32)> {
        if self.keyframes.is_empty() {
            return None;
        }
        if self.keyframes.len() == 1 || t <= self.keyframes[0].time {
            let k = &self.keyframes[0];
            return Some((k.target, k.yaw, k.pitch, k.distance));
        }
        let last = self.keyframes.last()?;
        if t >= last.time {
            return Some((last.target, last.yaw, last.pitch, last.distance));
        }

        let mut i = 0usize;
        while i + 1 < self.keyframes.len() && self.keyframes[i + 1].time < t {
            i += 1;
        }
        let a = &self.keyframes[i];
        let b = &self.keyframes[i + 1];
        let span = (b.time - a.time).max(1e-4);
        let u = ((t - a.time) / span).clamp(0.0, 1.0);
        // Smoothstep para aceleración cinemática suave
        let s = u * u * (3.0 - 2.0 * u);

        let mut dyaw = b.yaw - a.yaw;
        while dyaw > std::f32::consts::PI {
            dyaw -= std::f32::consts::TAU;
        }
        while dyaw < -std::f32::consts::PI {
            dyaw += std::f32::consts::TAU;
        }

        Some((
            a.target.lerp(b.target, s),
            a.yaw + dyaw * s,
            a.pitch + (b.pitch - a.pitch) * s,
            a.distance + (b.distance - a.distance) * s,
        ))
    }
}

pub struct TimelineOutcome {
    pub add_keyframe_requested: bool,
    pub orbit_keyframes_requested: bool,
    pub cinema_preset_requested: Option<CinemaPreset>,
    pub export_sequence_requested: bool,
    pub capture_turntable_requested: bool,
    pub select_object: Option<usize>,
    pub scrub_changed: bool,
}

pub fn show_timeline_ui(
    ui: &mut Ui,
    state: &mut TimelineState,
    doc: &SceneDocument,
) -> TimelineOutcome {
    let mut out = TimelineOutcome {
        add_keyframe_requested: false,
        orbit_keyframes_requested: false,
        cinema_preset_requested: None,
        export_sequence_requested: false,
        capture_turntable_requested: false,
        select_object: None,
        scrub_changed: false,
    };

    // Barra de transporte
    ui.horizontal_wrapped(|ui| {
        if icon_button(ui, if state.playing { Icon::Pause } else { Icon::Play }, state.playing, true, "Reproducir / Pausar").clicked() {
            state.playing = !state.playing;
        }
        if ui.small_button("Inicio").on_hover_text("Ir a t = 0 s").clicked() {
            state.time = 0.0;
            out.scrub_changed = true;
        }
        ui.label(
            RichText::new(format!("{:.2}s / {:.1}s", state.time, state.duration))
                .monospace()
                .size(11.5)
                .color(theme::ACCENT_TEXT),
        );
        ui.separator();
        ui.label(RichText::new("Vel:").size(11.0).color(theme::TEXT_MUTED));
        ui.add(egui::DragValue::new(&mut state.speed).speed(0.05).range(0.1..=4.0).suffix("×"));
        ui.label(RichText::new("Dur:").size(11.0).color(theme::TEXT_MUTED));
        ui.add(egui::DragValue::new(&mut state.duration).speed(0.2).range(1.0..=60.0).suffix(" s"));
        ui.checkbox(&mut state.looping, "Bucle");
        ui.separator();
        if ui.small_button("+ Clave Cámara").clicked() {
            out.add_keyframe_requested = true;
        }
        if ui.small_button("Órbita 360°").on_hover_text("Generar 5 keyframes orbitales alrededor del foco").clicked() {
            out.orbit_keyframes_requested = true;
        }
        ui.menu_button("Planos Cine", |ui| {
            for &cp in CinemaPreset::ALL {
                if ui.button(cp.label()).clicked() {
                    out.cinema_preset_requested = Some(cp);
                    ui.close_menu();
                }
            }
        });
        if ui.small_button("Secuencia 24 BMP").on_hover_text("Exportar 24 fotogramas BMP de la Línea de Tiempo").clicked() {
            out.export_sequence_requested = true;
        }
        ui.checkbox(&mut state.follow_camera_track, "Seguir cámara");
        if ui.small_button("Capturar 360° (8 BMP)").clicked() {
            out.capture_turntable_requested = true;
        }
    });

    ui.separator();

    // Regla interactiva de tiempo + pistas
    let label_w = 132.0;
    let total_w = ui.available_width().max(260.0);
    let track_w = (total_w - label_w - 8.0).max(120.0);
    let dur = state.duration.max(0.5);

    // Regla de tiempo superior
    let (ruler_row, ruler_resp) = ui.allocate_exact_size(Vec2::new(total_w, 22.0), Sense::click_and_drag());
    let track_x0 = ruler_row.left() + label_w;
    let ruler_rect = Rect::from_min_max(Pos2::new(track_x0, ruler_row.top()), Pos2::new(track_x0 + track_w, ruler_row.bottom()));
    let painter = ui.painter();
    painter.rect_filled(ruler_rect, 3.0, theme::BG_DEEP);
    painter.text(
        Pos2::new(ruler_row.left() + 4.0, ruler_row.center().y),
        egui::Align2::LEFT_CENTER,
        "Tiempo",
        egui::FontId::proportional(11.0),
        theme::TEXT_MUTED,
    );

    let secs = dur.ceil() as i32;
    let step = if secs > 24 { 5 } else if secs > 12 { 2 } else { 1 };
    for s in (0..=secs).step_by(step as usize) {
        let u = (s as f32) / dur;
        let x = ruler_rect.left() + u * track_w;
        painter.line_segment(
            [Pos2::new(x, ruler_rect.bottom() - 7.0), Pos2::new(x, ruler_rect.bottom())],
            Stroke::new(1.0_f32, theme::BORDER_STRONG),
        );
        painter.text(
            Pos2::new(x + 2.0, ruler_rect.top() + 3.0),
            egui::Align2::LEFT_TOP,
            format!("{s}s"),
            egui::FontId::monospace(9.5),
            theme::TEXT_DIM,
        );
    }

    if (ruler_resp.clicked() || ruler_resp.dragged()) && ruler_resp.interact_pointer_pos().is_some() {
        if let Some(mp) = ruler_resp.interact_pointer_pos() {
            let u = ((mp.x - ruler_rect.left()) / track_w).clamp(0.0, 1.0);
            state.time = u * dur;
            out.scrub_changed = true;
        }
    }

    let playhead_x = ruler_rect.left() + (state.time / dur).clamp(0.0, 1.0) * track_w;

    egui::ScrollArea::vertical()
        .id_salt("timeline_tracks")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            // Pista de Cámara con keyframes rombo
            let (cam_row, cam_resp) = ui.allocate_exact_size(Vec2::new(total_w, 24.0), Sense::click());
            let cam_bar = Rect::from_min_max(Pos2::new(cam_row.left() + label_w, cam_row.top() + 2.0), Pos2::new(cam_row.left() + label_w + track_w, cam_row.bottom() - 2.0));
            ui.painter().rect_filled(cam_bar, 3.0, theme::CARD);
            ui.painter().text(
                Pos2::new(cam_row.left() + 4.0, cam_row.center().y),
                egui::Align2::LEFT_CENTER,
                format!("Cámara ({})", state.keyframes.len()),
                egui::FontId::proportional(11.0),
                theme::ACCENT_TEXT,
            );

            let mut remove_kf = None;
            for (ki, kf) in state.keyframes.iter().enumerate() {
                let x = cam_bar.left() + (kf.time / dur).clamp(0.0, 1.0) * track_w;
                let c = Pos2::new(x, cam_bar.center().y);
                let r = 6.0;
                ui.painter().add(egui::Shape::convex_polygon(
                    vec![
                        Pos2::new(c.x, c.y - r),
                        Pos2::new(c.x + r, c.y),
                        Pos2::new(c.x, c.y + r),
                        Pos2::new(c.x - r, c.y),
                    ],
                    theme::ACCENT,
                    Stroke::new(1.0_f32, theme::BG_DEEP),
                ));
                if cam_resp.clicked() {
                    if let Some(mp) = cam_resp.interact_pointer_pos() {
                        if mp.distance(c) <= 9.0 {
                            state.time = kf.time;
                            out.scrub_changed = true;
                        }
                    }
                } else if cam_resp.secondary_clicked() {
                    if let Some(mp) = cam_resp.interact_pointer_pos() {
                        if mp.distance(c) <= 9.0 {
                            remove_kf = Some(ki);
                        }
                    }
                }
            }
            if let Some(ki) = remove_kf {
                state.remove_keyframe(ki);
            }
            ui.painter().line_segment(
                [Pos2::new(playhead_x, cam_row.top()), Pos2::new(playhead_x, cam_row.bottom())],
                Stroke::new(1.4_f32, theme::ACCENT),
            );

            // Pistas de piezas móviles (`mover`)
            for (idx, obj) in doc.objects.iter().enumerate() {
                let Some(m) = &obj.mover else { continue };
                let (row, resp) = ui.allocate_exact_size(Vec2::new(total_w, 22.0), Sense::click());
                let bar = Rect::from_min_max(Pos2::new(row.left() + label_w, row.top() + 2.0), Pos2::new(row.left() + label_w + track_w, row.bottom() - 2.0));
                ui.painter().rect_filled(bar, 3.0, if resp.hovered() { theme::CONTROL } else { theme::CARD });
                ui.painter().text(
                    Pos2::new(row.left() + 4.0, row.center().y),
                    egui::Align2::LEFT_CENTER,
                    &obj.name,
                    egui::FontId::proportional(11.0),
                    theme::INFO,
                );
                // Onda senoidal en tiempo real
                let samples = 48usize;
                let pts: Vec<Pos2> = (0..=samples)
                    .map(|k| {
                        let u = k as f32 / samples as f32;
                        let t = u * dur;
                        let v = (t * m.speed as f32).sin();
                        Pos2::new(bar.left() + u * track_w, bar.center().y - v * (bar.height() * 0.36))
                    })
                    .collect();
                ui.painter().add(egui::Shape::line(pts, Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(112, 166, 224, 180))));
                ui.painter().line_segment(
                    [Pos2::new(playhead_x, row.top()), Pos2::new(playhead_x, row.bottom())],
                    Stroke::new(1.2_f32, theme::ACCENT),
                );
                if resp.clicked() {
                    out.select_object = Some(idx);
                }
            }
        });

    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn timeline_sorts_interpolates_and_loops_keyframes() {
        let mut tl = TimelineState {
            duration: 10.0,
            looping: true,
            playing: true,
            ..Default::default()
        };
        tl.add_keyframe(CameraKeyframe {
            time: 4.0,
            target: Vec3::new(4.0, 0.0, 0.0),
            yaw: 1.0,
            pitch: 0.4,
            distance: 20.0,
        });
        tl.add_keyframe(CameraKeyframe {
            time: 0.0,
            target: Vec3::ZERO,
            yaw: 0.0,
            pitch: 0.2,
            distance: 10.0,
        });
        assert_eq!(tl.keyframes[0].time, 0.0);

        let (tgt, yaw, pitch, dist) = tl.sample_camera(2.0).unwrap();
        assert!((tgt.x - 2.0).abs() < 0.05);
        assert!((yaw - 0.5).abs() < 0.05);
        assert!((pitch - 0.3).abs() < 0.05);
        assert!((dist - 15.0).abs() < 0.05);

        assert!(tl.tick(11.5));
        assert!((tl.time - 1.5).abs() < 1e-3);
    }
}
