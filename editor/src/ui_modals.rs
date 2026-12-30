//! Modal de **Atajos de Teclado Editables** (`keybindings.rs`) para `arco-editor` v6.0.

use crate::keybindings::{key_name, KeybindingsConfig, ShortcutAction};
use crate::theme;
use egui::{Context, RichText};

pub fn show_editable_shortcuts_modal(
    ctx: &Context,
    open: &mut bool,
    kb: &mut KeybindingsConfig,
    rebinding: &mut Option<ShortcutAction>,
) -> bool {
    let mut changed = false;
    if !*open {
        *rebinding = None;
        return false;
    }

    // Capturar tecla si estamos en modo reasignación
    if let Some(target) = *rebinding {
        let pressed = ctx.input(|i| {
            i.events.iter().find_map(|ev| match ev {
                egui::Event::Key { key, pressed: true, .. } => Some(*key),
                _ => None,
            })
        });
        if let Some(k) = pressed {
            if k == egui::Key::Escape {
                *rebinding = None;
            } else if let Some(name) = key_name(k) {
                kb.set_key(target, name);
                *rebinding = None;
                changed = true;
            }
        }
    }

    egui::Window::new("Atajos de Teclado (Editables)")
        .open(open)
        .collapsible(false)
        .resizable(true)
        .default_width(430.0)
        .anchor(egui::Align2::CENTER_CENTER, egui::vec2(0.0, 0.0))
        .show(ctx, |ui| {
            ui.label(
                RichText::new("Haz clic en la tecla de cualquier acción y pulsa la nueva tecla (Esc cancela). Se guarda automáticamente en tus preferencias.")
                    .small()
                    .color(theme::TEXT_MUTED),
            );
            ui.add_space(4.0);
            egui::Grid::new("kb_editable_grid")
                .num_columns(2)
                .striped(true)
                .spacing([20.0, 5.0])
                .show(ui, |ui| {
                    for &action in ShortcutAction::ALL {
                        ui.label(RichText::new(action.label()).color(theme::TEXT_PRIMARY));
                        let is_wait = *rebinding == Some(action);
                        let lbl = if is_wait {
                            "Pulsa tecla…".to_string()
                        } else {
                            kb.key_label(action).to_string()
                        };
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(lbl)
                                        .monospace()
                                        .color(if is_wait { theme::ON_ACCENT } else { theme::ACCENT_TEXT }),
                                )
                                .fill(if is_wait { theme::ACCENT } else { theme::CONTROL })
                                .min_size(egui::vec2(105.0, 22.0)),
                            )
                            .clicked()
                        {
                            *rebinding = if is_wait { None } else { Some(action) };
                        }
                        ui.end_row();
                    }
                });
            ui.separator();
            ui.horizontal(|ui| {
                if ui.button("Restablecer por defecto").clicked() {
                    kb.reset_defaults();
                    *rebinding = None;
                    changed = true;
                }
                ui.label(
                    RichText::new("Fijos: Ctrl+S Guardar · Ctrl+Z/Y Deshacer/Rehacer · Ctrl+K Paleta · Ctrl+H Reemplazo")
                        .small()
                        .color(theme::TEXT_DIM),
                );
            });
        });
    changed
}
