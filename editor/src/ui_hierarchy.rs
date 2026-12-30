//! Controles de Parenting real y Prefabs vinculados dentro de la Jerarquía / Inspector (v5.0).

use crate::hierarchy::{clear_parent, parent_of, set_parent, would_create_cycle};
use crate::scene::SceneDocument;
use crate::theme;
use egui::{RichText, Ui};

pub enum HierarchyExtAction {
    ParentChanged,
    PropagatePrefab(usize),
}

pub fn show_parenting_controls(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    sel_idx: usize,
) -> Option<HierarchyExtAction> {
    let mut act = None;
    let Some(obj) = doc.objects.get(sel_idx) else {
        return None;
    };
    let child_name = obj.name.clone();
    let cur_parent = parent_of(doc, &child_name).map(|s| s.to_string());
    let has_mesh = doc.studio.mesh_bindings.contains_key(&child_name);
    let prefab_link = doc.studio.prefab_links.get(&child_name).cloned();

    ui.label(RichText::new("Jerarquía / Vínculos").strong().color(theme::TEXT_PRIMARY));
    if has_mesh {
        let p = doc
            .studio
            .mesh_bindings
            .get(&child_name)
            .map(|b| b.asset_path.as_str())
            .unwrap_or("");
        ui.label(RichText::new(format!("Malla 3D: {p}")).small().color(theme::ACCENT));
    }
    if let Some(link) = prefab_link {
        ui.horizontal_wrapped(|ui| {
            ui.label(
                RichText::new(format!("Prefab: {} ({})", link.prefab_name, link.instance_id))
                    .small()
                    .color(egui::Color32::from_rgb(238, 168, 86)),
            );
            if ui.small_button("Propagar a todas las instancias").clicked() {
                act = Some(HierarchyExtAction::PropagatePrefab(sel_idx));
            }
        });
    }

    let mut new_parent_pick: Option<String> = None;
    let mut do_clear = false;
    ui.horizontal(|ui| {
        ui.label("Padre:");
        let label = cur_parent.as_deref().unwrap_or("(Raíz)");
        egui::ComboBox::from_id_salt(("parent_picker", sel_idx))
            .selected_text(label)
            .width(150.0)
            .show_ui(ui, |ui| {
                if ui.selectable_label(cur_parent.is_none(), "(Ninguno / Raíz)").clicked() {
                    do_clear = true;
                }
                for cand in &doc.objects {
                    if cand.name == child_name || would_create_cycle(doc, &child_name, &cand.name) {
                        continue;
                    }
                    let sel = cur_parent.as_deref() == Some(cand.name.as_str());
                    if ui.selectable_label(sel, &cand.name).clicked() {
                        new_parent_pick = Some(cand.name.clone());
                    }
                }
            });
        if cur_parent.is_some() && ui.small_button("✕").on_hover_text("Desemparentar").clicked() {
            do_clear = true;
        }
    });

    if do_clear {
        clear_parent(doc, &child_name);
        act = Some(HierarchyExtAction::ParentChanged);
    } else if let Some(pn) = new_parent_pick {
        if set_parent(doc, &child_name, &pn).is_ok() {
            act = Some(HierarchyExtAction::ParentChanged);
        }
    }
    act
}
