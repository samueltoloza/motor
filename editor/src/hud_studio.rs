//! Editor visual de UI / HUD y renderizador en vivo dentro del juego
//! (Menú Principal, HUD de partida, Diálogos, Pausa, Victoria y Derrota).

use crate::playtest::PlaytestState;
use crate::scene::SceneDocument;
use egui::{Align2, Color32, FontId, Pos2, Rect, RichText, Stroke, StrokeKind, Ui};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HudConfig {
    pub game_title: String,
    pub subtitle: String,
    pub accent_color: [u8; 3],
    pub bg_tint: [u8; 3],
    pub show_main_menu_in_game: bool,
    pub play_button_text: String,
    pub controls_hint: String,
    pub show_health_bar: bool,
    pub show_coins: bool,
    pub show_keys: bool,
    pub show_score: bool,
    pub show_timer: bool,
    pub show_objective: bool,
    pub objective_text: String,
    pub pause_title: String,
    pub victory_title: String,
    pub victory_message: String,
    pub defeat_title: String,
    pub hud_opacity: f32,
}

impl Default for HudConfig {
    fn default() -> Self {
        Self {
            game_title: "MI JUEGO ARCO".into(),
            subtitle: "Aventura 3D creada con Arco Editor".into(),
            accent_color: [229, 152, 36],
            bg_tint: [14, 16, 22],
            show_main_menu_in_game: true,
            play_button_text: "JUGAR".into(),
            controls_hint: "WASD Mover · Espacio Saltar · Shift Dash · J Atacar · E Interactuar · Esc Pausa".into(),
            show_health_bar: true,
            show_coins: true,
            show_keys: true,
            show_score: true,
            show_timer: true,
            show_objective: true,
            objective_text: "Recoge las monedas y alcanza la meta".into(),
            pause_title: "PAUSA".into(),
            victory_title: "¡VICTORIA!".into(),
            victory_message: "Nivel completado con éxito.".into(),
            defeat_title: "GAME OVER".into(),
            hud_opacity: 0.84,
        }
    }
}

impl HudConfig {
    pub fn is_default(&self) -> bool {
        *self == Self::default()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GameScreenState {
    MainMenu,
    Playing,
    Paused,
    Victory,
    Defeat,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HudOverlayAction {
    StartGame,
    Resume,
    Restart,
    NextLevel,
    ReturnToMenu,
    QuitGame,
}

#[allow(clippy::too_many_arguments)]
pub fn render_game_hud_overlay(
    ui: &mut Ui,
    rect: Rect,
    hud: &HudConfig,
    screen: GameScreenState,
    doc: &SceneDocument,
    playtest: &PlaytestState,
    is_standalone: bool,
    has_next_level: bool,
) -> Option<HudOverlayAction> {
    let mut action = None;
    let accent = Color32::from_rgb(hud.accent_color[0], hud.accent_color[1], hud.accent_color[2]);
    let bg_alpha = (hud.hud_opacity.clamp(0.25, 1.0) * 230.0) as u8;
    let bg_card = Color32::from_rgba_unmultiplied(hud.bg_tint[0], hud.bg_tint[1], hud.bg_tint[2], bg_alpha);
    let painter = ui.painter_at(rect);

    match screen {
        GameScreenState::Playing => {
            // Barra superior izquierda: Vida + Monedas + Llaves + Puntos
            let top_left = rect.left_top() + egui::vec2(16.0, 52.0);
            let mut y_off = 0.0;
            if hud.show_health_bar {
                let hp_frac = (playtest.hp.clamp(0, 100) as f32) / 100.0;
                let bar_bg = Rect::from_min_size(top_left, egui::vec2(190.0, 20.0));
                painter.rect(bar_bg, 4.0, bg_card, Stroke::new(1.0_f32, accent), StrokeKind::Inside);
                let fill_col = if hp_frac > 0.5 {
                    Color32::from_rgb(68, 204, 118)
                } else if hp_frac > 0.25 {
                    Color32::from_rgb(240, 178, 44)
                } else {
                    Color32::from_rgb(228, 74, 74)
                };
                let inner = Rect::from_min_size(
                    bar_bg.min + egui::vec2(2.0, 2.0),
                    egui::vec2((bar_bg.width() - 4.0) * hp_frac, bar_bg.height() - 4.0),
                );
                painter.rect_filled(inner, 3.0, fill_col);
                painter.text(
                    bar_bg.center(),
                    Align2::CENTER_CENTER,
                    format!("HP {} / 100", playtest.hp.max(0)),
                    FontId::proportional(11.0),
                    Color32::WHITE,
                );
                y_off += 26.0;
            }

            let mut stats = Vec::new();
            if hud.show_coins {
                let total_coins = doc.entities.iter().filter(|e| e.kind == "coin").count();
                stats.push(format!("Monedas: {}/{}", playtest.collected_coins.len(), total_coins));
            }
            if hud.show_keys {
                stats.push(format!("Llaves: {}", playtest.keys_collected.len()));
            }
            if hud.show_score {
                stats.push(format!("Puntos: {}", playtest.score));
            }
            if !stats.is_empty() {
                let badge = Rect::from_min_size(top_left + egui::vec2(0.0, y_off), egui::vec2(250.0, 22.0));
                painter.rect(badge, 4.0, bg_card, Stroke::new(1.0_f32, Color32::from_white_alpha(30)), StrokeKind::Inside);
                painter.text(
                    Pos2::new(badge.left() + 8.0, badge.center().y),
                    Align2::LEFT_CENTER,
                    stats.join("  ·  "),
                    FontId::proportional(11.5),
                    Color32::from_rgb(238, 240, 245),
                );
            }

            // Cronómetro + Objetivo (arriba derecha)
            if hud.show_timer || hud.show_objective {
                let tr = Rect::from_min_size(
                    rect.right_top() + egui::vec2(-268.0, 52.0),
                    egui::vec2(252.0, if hud.show_objective && hud.show_timer { 46.0 } else { 24.0 }),
                );
                painter.rect(tr, 4.0, bg_card, Stroke::new(1.0_f32, Color32::from_white_alpha(30)), StrokeKind::Inside);
                if hud.show_timer {
                    painter.text(
                        Pos2::new(tr.right() - 10.0, tr.top() + 13.0),
                        Align2::RIGHT_CENTER,
                        format!("{:.1} s", playtest.sim_time),
                        FontId::monospace(12.5),
                        accent,
                    );
                }
                if hud.show_objective {
                    painter.text(
                        Pos2::new(tr.right() - 10.0, if hud.show_timer { tr.top() + 33.0 } else { tr.center().y }),
                        Align2::RIGHT_CENTER,
                        &hud.objective_text,
                        FontId::proportional(10.5),
                        Color32::from_rgb(212, 218, 228),
                    );
                }
            }

            // Diálogo activo (abajo centro)
            if let Some((speaker, text, _rem)) = &playtest.active_dialogue {
                let dw = (rect.width() * 0.68).clamp(280.0, 680.0);
                let dr = Rect::from_center_size(
                    Pos2::new(rect.center().x, rect.bottom() - 78.0),
                    egui::vec2(dw, 68.0),
                );
                painter.rect(dr, 8.0, bg_card, Stroke::new(1.6_f32, accent), StrokeKind::Inside);
                painter.text(
                    Pos2::new(dr.left() + 14.0, dr.top() + 18.0),
                    Align2::LEFT_CENTER,
                    speaker,
                    FontId::proportional(12.5),
                    accent,
                );
                painter.text(
                    Pos2::new(dr.left() + 14.0, dr.top() + 44.0),
                    Align2::LEFT_CENTER,
                    text,
                    FontId::proportional(12.0),
                    Color32::WHITE,
                );
            }
        }
        GameScreenState::MainMenu => {
            painter.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(hud.bg_tint[0], hud.bg_tint[1], hud.bg_tint[2], 195));
            let card = Rect::from_center_size(rect.center(), egui::vec2(420.0, 260.0));
            painter.rect(card, 12.0, bg_card, Stroke::new(2.0_f32, accent), StrokeKind::Inside);
            painter.text(card.center_top() + egui::vec2(0.0, 56.0), Align2::CENTER_CENTER, &hud.game_title, FontId::proportional(30.0), Color32::WHITE);
            painter.text(card.center_top() + egui::vec2(0.0, 96.0), Align2::CENTER_CENTER, &hud.subtitle, FontId::proportional(13.5), Color32::from_rgb(190, 196, 210));
            let btn_rect = Rect::from_center_size(card.center() + egui::vec2(0.0, 32.0), egui::vec2(200.0, 40.0));
            let mut bui = ui.new_child(egui::UiBuilder::new().max_rect(btn_rect));
            if bui
                .add_sized(btn_rect.size(), egui::Button::new(RichText::new(&hud.play_button_text).strong().size(16.0).color(Color32::BLACK)).fill(accent))
                .clicked()
            {
                action = Some(HudOverlayAction::StartGame);
            }
            if is_standalone {
                let q_rect = Rect::from_center_size(card.center() + egui::vec2(0.0, 82.0), egui::vec2(130.0, 28.0));
                let mut qui = ui.new_child(egui::UiBuilder::new().max_rect(q_rect));
                if qui.add_sized(q_rect.size(), egui::Button::new("Salir")).clicked() {
                    action = Some(HudOverlayAction::QuitGame);
                }
            }
            painter.text(
                card.center_bottom() - egui::vec2(0.0, 18.0),
                Align2::CENTER_CENTER,
                &hud.controls_hint,
                FontId::proportional(10.0),
                Color32::from_rgb(156, 162, 178),
            );
        }
        GameScreenState::Paused => {
            painter.rect_filled(rect, 0.0, Color32::from_black_alpha(150));
            let card = Rect::from_center_size(rect.center(), egui::vec2(300.0, 220.0));
            painter.rect(card, 10.0, bg_card, Stroke::new(1.5_f32, accent), StrokeKind::Inside);
            let mut cui = ui.new_child(egui::UiBuilder::new().max_rect(card.shrink(20.0)));
            cui.vertical_centered(|ui| {
                ui.heading(RichText::new(&hud.pause_title).color(accent));
                ui.add_space(14.0);
                if ui.add_sized([180.0, 32.0], egui::Button::new("Reanudar")).clicked() {
                    action = Some(HudOverlayAction::Resume);
                }
                if ui.add_sized([180.0, 32.0], egui::Button::new("Reiniciar nivel")).clicked() {
                    action = Some(HudOverlayAction::Restart);
                }
                if ui.add_sized([180.0, 32.0], egui::Button::new("Menú principal")).clicked() {
                    action = Some(HudOverlayAction::ReturnToMenu);
                }
                if is_standalone && ui.add_sized([180.0, 30.0], egui::Button::new("Salir")).clicked() {
                    action = Some(HudOverlayAction::QuitGame);
                }
            });
        }
        GameScreenState::Victory => {
            painter.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(12, 24, 18, 175));
            let card = Rect::from_center_size(rect.center(), egui::vec2(360.0, 240.0));
            painter.rect(card, 10.0, bg_card, Stroke::new(2.0_f32, Color32::from_rgb(80, 220, 130)), StrokeKind::Inside);
            let mut cui = ui.new_child(egui::UiBuilder::new().max_rect(card.shrink(20.0)));
            cui.vertical_centered(|ui| {
                ui.heading(RichText::new(&hud.victory_title).color(Color32::from_rgb(100, 238, 148)));
                ui.label(&hud.victory_message);
                ui.label(RichText::new(format!("Tiempo: {:.2} s · Puntos: {}", playtest.sim_time, playtest.score)).monospace());
                if let Some(m) = playtest.medal {
                    ui.label(RichText::new(format!("Medalla: {m}")).strong().color(accent));
                }
                ui.add_space(12.0);
                if has_next_level && ui.add_sized([200.0, 34.0], egui::Button::new(RichText::new("Siguiente nivel").color(Color32::BLACK)).fill(accent)).clicked() {
                    action = Some(HudOverlayAction::NextLevel);
                }
                if ui.add_sized([200.0, 30.0], egui::Button::new("Jugar de nuevo")).clicked() {
                    action = Some(HudOverlayAction::Restart);
                }
                if ui.add_sized([200.0, 28.0], egui::Button::new("Menú principal")).clicked() {
                    action = Some(HudOverlayAction::ReturnToMenu);
                }
            });
        }
        GameScreenState::Defeat => {
            painter.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(36, 10, 12, 185));
            let card = Rect::from_center_size(rect.center(), egui::vec2(320.0, 200.0));
            painter.rect(card, 10.0, bg_card, Stroke::new(2.0_f32, Color32::from_rgb(232, 74, 74)), StrokeKind::Inside);
            let mut cui = ui.new_child(egui::UiBuilder::new().max_rect(card.shrink(20.0)));
            cui.vertical_centered(|ui| {
                ui.heading(RichText::new(&hud.defeat_title).color(Color32::from_rgb(245, 96, 96)));
                ui.label(format!("Puntuación final: {}", playtest.score));
                ui.add_space(14.0);
                if ui.add_sized([190.0, 34.0], egui::Button::new("Reintentar")).clicked() {
                    action = Some(HudOverlayAction::Restart);
                }
                if ui.add_sized([190.0, 30.0], egui::Button::new("Menú principal")).clicked() {
                    action = Some(HudOverlayAction::ReturnToMenu);
                }
            });
        }
    }
    action
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hud_config_default_and_roundtrip() {
        let h = HudConfig::default();
        assert!(h.is_default());
        let mut h2 = h.clone();
        h2.game_title = "Castillo Arco".into();
        assert!(!h2.is_default());
        let json = serde_json::to_string(&h2).expect("ser");
        let parsed: HudConfig = serde_json::from_str(&json).expect("de");
        assert_eq!(parsed, h2);
    }
}
