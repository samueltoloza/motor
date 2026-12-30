//! Modal de Búsqueda y Reemplazo Masivo (`Ctrl+H`) para `arco-editor` v1.5:
//! renombrado en lote (buscar/reemplazar, prefijo, sufijo, numeración secuencial),
//! reemplazo de material, reemplazo de superficie física y escalado uniforme de nivel.

use crate::scene::{surface_name, SceneDocument};
use crate::theme;
use egui::RichText;
use std::collections::HashSet;

pub struct BulkOpsState {
    pub open: bool,
    pub only_selected: bool,
    pub find_text: String,
    pub replace_text: String,
    pub prefix: String,
    pub suffix: String,
    pub sequential_base: String,
    pub replace_mat_from: usize,
    pub replace_mat_to: usize,
    pub replace_surf_from: u8,
    pub replace_surf_to: u8,
    pub level_scale_factor: f64,
}

impl Default for BulkOpsState {
    fn default() -> Self {
        Self {
            open: false,
            only_selected: false,
            find_text: String::new(),
            replace_text: String::new(),
            prefix: String::new(),
            suffix: String::new(),
            sequential_base: "Bloque".into(),
            replace_mat_from: 0,
            replace_mat_to: 1,
            replace_surf_from: 0,
            replace_surf_to: 1,
            level_scale_factor: 1.0,
        }
    }
}

pub struct BulkOpsOutcome {
    pub snapshot_label: Option<String>,
    pub changed: bool,
    pub log: Option<String>,
}

fn sanitize_name(raw: &str) -> String {
    let cleaned: String = raw
        .trim()
        .replace('/', "_")
        .chars()
        .take(60)
        .collect();
    if cleaned.is_empty() { "Obj".into() } else { cleaned }
}

/// Renombra en lote buscando/reemplazando y añadiendo prefijo/sufijo, manteniendo nombres únicos.
pub fn batch_rename_objects(
    doc: &mut SceneDocument,
    indices: &[usize],
    find: &str,
    replace: &str,
    prefix: &str,
    suffix: &str,
) -> usize {
    let mut changed = 0usize;
    for &idx in indices {
        let Some(old) = doc.objects.get(idx).map(|o| o.name.clone()) else {
            continue;
        };
        let replaced = if !find.is_empty() {
            old.replace(find, replace)
        } else {
            old.clone()
        };
        let candidate_raw = format!("{prefix}{replaced}{suffix}");
        let candidate = sanitize_name(&candidate_raw);
        if candidate == old {
            continue;
        }
        let final_name = if doc.objects.iter().enumerate().any(|(i, o)| i != idx && o.name == candidate) {
            doc.unique_name(&format!("{candidate}_"))
        } else {
            candidate
        };
        if doc.rename_object(idx, final_name).is_ok() {
            changed += 1;
        }
    }
    changed
}

/// Renombra secuencialmente `Base_01`, `Base_02`, ...
pub fn batch_number_objects(doc: &mut SceneDocument, indices: &[usize], base: &str) -> usize {
    let clean_base = sanitize_name(base);
    let mut changed = 0usize;
    for (n, &idx) in indices.iter().enumerate() {
        if idx >= doc.objects.len() {
            continue;
        }
        let candidate = format!("{clean_base}_{:02}", n + 1);
        let final_name = if doc.objects.iter().enumerate().any(|(i, o)| i != idx && o.name == candidate) {
            doc.unique_name(&format!("{clean_base}_"))
        } else {
            candidate
        };
        if doc.rename_object(idx, final_name).is_ok() {
            changed += 1;
        }
    }
    changed
}

pub fn batch_replace_material(
    doc: &mut SceneDocument,
    indices: &[usize],
    from: usize,
    to: usize,
) -> usize {
    if to >= doc.materials.len() {
        return 0;
    }
    let mut count = 0usize;
    for &idx in indices {
        if let Some(o) = doc.objects.get_mut(idx) {
            if o.effective_material() == from {
                o.material = Some(to);
                count += 1;
            }
        }
    }
    count
}

pub fn batch_replace_surface(
    doc: &mut SceneDocument,
    indices: &[usize],
    from: u8,
    to: u8,
) -> usize {
    if to > 5 {
        return 0;
    }
    let mut count = 0usize;
    for &idx in indices {
        if let Some(o) = doc.objects.get_mut(idx) {
            if o.collider && o.surface == from {
                o.surface = to;
                count += 1;
            }
        }
    }
    count
}

/// Escala uniformemente posiciones, dimensiones, desplazamientos de móviles,
/// entidades, inicio y meta de todo el nivel.
pub fn scale_entire_level(doc: &mut SceneDocument, factor: f64) {
    let f = factor.clamp(0.25, 4.0);
    for o in &mut doc.objects {
        for c in &mut o.center {
            *c *= f;
        }
        for s in &mut o.size {
            *s = (*s * f).max(0.05);
        }
        if let Some(m) = &mut o.mover {
            for off in &mut m.offset {
                *off *= f;
            }
        }
    }
    for e in &mut doc.entities {
        for c in &mut e.position {
            *c *= f;
        }
        for c in &mut e.target {
            *c *= f;
        }
        e.radius = (e.radius * f).clamp(0.2, 20.0);
    }
    for c in &mut doc.gameplay.spawn {
        *c *= f;
    }
    for c in &mut doc.gameplay.goal {
        *c *= f;
    }
    doc.gameplay.goal_radius = (doc.gameplay.goal_radius * f).clamp(0.2, 100.0);
}

pub fn show_bulk_ops_modal(
    ctx: &egui::Context,
    state: &mut BulkOpsState,
    doc: &mut SceneDocument,
    selected_objects: &HashSet<usize>,
) -> BulkOpsOutcome {
    let mut outcome = BulkOpsOutcome {
        snapshot_label: None,
        changed: false,
        log: None,
    };
    if !state.open {
        return outcome;
    }

    let mut target_indices: Vec<usize> = if state.only_selected {
        let mut v: Vec<usize> = selected_objects.iter().copied().collect();
        v.sort_unstable();
        v
    } else {
        (0..doc.objects.len()).collect()
    };
    target_indices.retain(|&i| i < doc.objects.len());

    let mut open = state.open;
    egui::Window::new("Búsqueda y Reemplazo Masivo (Ctrl+H)")
        .open(&mut open)
        .collapsible(false)
        .resizable(false)
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .fixed_size([460.0, 0.0])
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.checkbox(&mut state.only_selected, "Solo selección");
                ui.label(
                    RichText::new(format!("Ámbito: {} objeto(s)", target_indices.len()))
                        .size(11.0)
                        .color(theme::ACCENT_TEXT),
                );
            });
            ui.add_space(4.0);

            theme::section_card(ui, "Renombrado en lote", |ui| {
                egui::Grid::new("bulk_rename_grid")
                    .num_columns(2)
                    .spacing([8.0, 4.0])
                    .show(ui, |ui| {
                        ui.label("Buscar:");
                        ui.add(egui::TextEdit::singleline(&mut state.find_text).desired_width(220.0));
                        ui.end_row();
                        ui.label("Reemplazar por:");
                        ui.add(egui::TextEdit::singleline(&mut state.replace_text).desired_width(220.0));
                        ui.end_row();
                        ui.label("Prefijo / Sufijo:");
                        ui.horizontal(|ui| {
                            ui.add(egui::TextEdit::singleline(&mut state.prefix).hint_text("Prefijo").desired_width(106.0));
                            ui.add(egui::TextEdit::singleline(&mut state.suffix).hint_text("Sufijo").desired_width(106.0));
                        });
                        ui.end_row();
                    });
                ui.horizontal(|ui| {
                    if ui.button("Aplicar renombrado").clicked() && !target_indices.is_empty() {
                        outcome.snapshot_label = Some("Renombrado masivo".into());
                        let n = batch_rename_objects(
                            doc,
                            &target_indices,
                            &state.find_text,
                            &state.replace_text,
                            &state.prefix,
                            &state.suffix,
                        );
                        outcome.changed = n > 0;
                        outcome.log = Some(format!("Renombrado masivo: {n} objeto(s) actualizado(s)."));
                    }
                    ui.separator();
                    ui.add(egui::TextEdit::singleline(&mut state.sequential_base).desired_width(92.0));
                    if ui.button("Numerar 01..").clicked() && !target_indices.is_empty() {
                        outcome.snapshot_label = Some("Numeración secuencial".into());
                        let n = batch_number_objects(doc, &target_indices, &state.sequential_base);
                        outcome.changed = n > 0;
                        outcome.log = Some(format!("Numeración secuencial aplicada a {n} objeto(s)."));
                    }
                });
            });

            theme::section_card(ui, "Reemplazar Material / Superficie Física", |ui| {
                let mat_len = doc.materials.len();
                state.replace_mat_from = state.replace_mat_from.min(mat_len.saturating_sub(1));
                state.replace_mat_to = state.replace_mat_to.min(mat_len.saturating_sub(1));
                ui.horizontal(|ui| {
                    ui.label("Mat:");
                    egui::ComboBox::from_id_salt("bulk_mat_from")
                        .selected_text(doc.materials.get(state.replace_mat_from).map(|m| m.name.as_str()).unwrap_or("—"))
                        .width(100.0)
                        .show_ui(ui, |ui| {
                            for (i, m) in doc.materials.iter().enumerate() {
                                ui.selectable_value(&mut state.replace_mat_from, i, &m.name);
                            }
                        });
                    ui.label("→");
                    egui::ComboBox::from_id_salt("bulk_mat_to")
                        .selected_text(doc.materials.get(state.replace_mat_to).map(|m| m.name.as_str()).unwrap_or("—"))
                        .width(100.0)
                        .show_ui(ui, |ui| {
                            for (i, m) in doc.materials.iter().enumerate() {
                                ui.selectable_value(&mut state.replace_mat_to, i, &m.name);
                            }
                        });
                    if ui.small_button("Aplicar").clicked() && !target_indices.is_empty() {
                        outcome.snapshot_label = Some("Reemplazar material masivo".into());
                        let n = batch_replace_material(doc, &target_indices, state.replace_mat_from, state.replace_mat_to);
                        outcome.changed = n > 0;
                        outcome.log = Some(format!("Material reemplazado en {n} objeto(s)."));
                    }
                });

                ui.horizontal(|ui| {
                    ui.label("Fís: ");
                    egui::ComboBox::from_id_salt("bulk_surf_from")
                        .selected_text(surface_name(state.replace_surf_from))
                        .width(100.0)
                        .show_ui(ui, |ui| {
                            for s in 0..=5u8 {
                                ui.selectable_value(&mut state.replace_surf_from, s, surface_name(s));
                            }
                        });
                    ui.label("→");
                    egui::ComboBox::from_id_salt("bulk_surf_to")
                        .selected_text(surface_name(state.replace_surf_to))
                        .width(100.0)
                        .show_ui(ui, |ui| {
                            for s in 0..=5u8 {
                                ui.selectable_value(&mut state.replace_surf_to, s, surface_name(s));
                            }
                        });
                    if ui.small_button("Aplicar").clicked() && !target_indices.is_empty() {
                        outcome.snapshot_label = Some("Reemplazar superficie masiva".into());
                        let n = batch_replace_surface(doc, &target_indices, state.replace_surf_from, state.replace_surf_to);
                        outcome.changed = n > 0;
                        outcome.log = Some(format!("Superficie reemplazada en {n} objeto(s)."));
                    }
                });
            });

            theme::section_card(ui, "Escalado Uniforme del Nivel", |ui| {
                ui.horizontal(|ui| {
                    ui.add(egui::Slider::new(&mut state.level_scale_factor, 0.5..=2.0).text("Factor"));
                    if ui.button("Escalar todo").clicked() && (state.level_scale_factor - 1.0).abs() > 0.01 {
                        outcome.snapshot_label = Some("Escalar nivel completo".into());
                        let f = state.level_scale_factor;
                        scale_entire_level(doc, f);
                        outcome.changed = true;
                        outcome.log = Some(format!("Nivel escalado ×{f:.2}."));
                        state.level_scale_factor = 1.0;
                    }
                });
                ui.label(
                    RichText::new("Escala objetos, plataformas móviles, entidades, Inicio y Meta.")
                        .size(10.5)
                        .color(theme::TEXT_MUTED),
                );
            });
        });
    state.open = open;
    outcome
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn batch_rename_and_number_preserve_uniqueness() {
        let mut doc = SceneDocument::example();
        let n = batch_rename_objects(&mut doc, &[0, 1], "Pilar", "Columna", "N_", "");
        assert_eq!(n, 2);
        assert_eq!(doc.objects[0].name, "N_Base");
        assert_eq!(doc.objects[1].name, "N_Columna");
        assert!(doc.validate().is_ok());

        let m = batch_number_objects(&mut doc, &[0, 1], "Item");
        assert_eq!(m, 2);
        assert_eq!(doc.objects[0].name, "Item_01");
        assert_eq!(doc.objects[1].name, "Item_02");
    }

    #[test]
    fn batch_replace_material_and_surface_work() {
        let mut doc = SceneDocument::example();
        let replaced = batch_replace_material(&mut doc, &[0, 1], 0, 2);
        assert_eq!(replaced, 1);
        assert_eq!(doc.objects[0].effective_material(), 2);
        assert_eq!(doc.objects[1].effective_material(), 1);
        let surf = batch_replace_surface(&mut doc, &[0, 1], 0, 2);
        assert_eq!(surf, 2);
        assert_eq!(doc.objects[0].surface, 2);
    }

    #[test]
    fn scale_entire_level_scales_all_coordinates() {
        let mut doc = SceneDocument::example();
        let old_spawn = doc.gameplay.spawn;
        let old_size = doc.objects[0].size;
        scale_entire_level(&mut doc, 2.0);
        assert!((doc.gameplay.spawn[2] - old_spawn[2] * 2.0).abs() < 1e-6);
        assert!((doc.objects[0].size[0] - old_size[0] * 2.0).abs() < 1e-6);
        assert!(doc.validate().is_ok());
    }
}
