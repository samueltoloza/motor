//! Paneles Pro de `arco-editor` v6.0:
//! - Terreno continuo (Heightmap + Splatting 4 canales + erosión + horneado de colisionadores)
//! - Editor real de malla poligonal (`Vértice / Arista / Cara`: Extrude, Inset, Bevel, Subdividir)
//! - Estudio de Partículas 3D HDR guardables en escena
//! - Controles de Render Avanzado (`SSAO`, `Bloom HDR`, `SSR`, `Sombras de Foco`).

use crate::gpu_viewport::PostFxConfig;
use crate::heightmap_terrain::{HeightmapBrush, HeightmapTerrain};
use crate::mesh_edit::{EditableMesh, MeshEditMode, MeshEditState};
use crate::particles_studio::{ParticleEmitter, ParticlePreset};
use crate::scene::SceneDocument;
use crate::theme;
use egui::{RichText, Ui};

pub struct HeightmapPanelOutcome {
    pub dirty: bool,
    pub log: Option<String>,
}

#[allow(clippy::too_many_arguments)]
pub fn show_heightmap_panel(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    sculpt_active: &mut bool,
    brush: &mut HeightmapBrush,
    radius: &mut f32,
    strength: &mut f32,
    flatten_y: &mut f32,
    seed: u64,
) -> HeightmapPanelOutcome {
    let mut dirty = false;
    let mut log = None;

    theme::section_card(ui, "Terreno Continuo (Heightmap + Splatting)", |ui| {
        if doc.studio.heightmap.is_none() {
            ui.label(
                RichText::new("Activa una malla continua esculpible con mezcla PBR de 4 capas (Hierba, Roca, Arena, Nieve).")
                    .small()
                    .color(theme::TEXT_MUTED),
            );
            if ui.button("+ Crear Terreno Continuo (41×41)").clicked() {
                let mut hm = HeightmapTerrain::default();
                hm.generate_preset("hills", seed);
                doc.studio.heightmap = Some(hm);
                *sculpt_active = true;
                dirty = true;
                log = Some("Terreno continuo creado (41×41, 3200 tri suaves).".into());
            }
            return;
        }

        let hm = doc.studio.heightmap.as_mut().unwrap();
        if ui.checkbox(&mut hm.enabled, "Visible en Viewport 3D").changed() {
            dirty = true;
        }
        if ui.checkbox(sculpt_active, "Activar Esculpido en Vivo (arrastrar en terreno)").changed() {
            dirty = true;
        }

        ui.horizontal_wrapped(|ui| {
            for (lbl, id) in [
                ("Colinas", "hills"),
                ("Volcán", "volcano"),
                ("Cañón", "canyon"),
                ("Meseta", "mesa"),
                ("Plano", "flat"),
            ] {
                if ui.small_button(lbl).clicked() {
                    hm.generate_preset(id, seed);
                    dirty = true;
                    log = Some(format!("Heightmap generado: {lbl}."));
                }
            }
        });

        ui.horizontal(|ui| {
            if ui.small_button("Erosión Térmica").clicked() {
                hm.erode_thermal(5, 0.25);
                dirty = true;
                log = Some("Erosión térmica aplicada (5 pasadas).".into());
            }
            if ui.small_button("Auto-Splat (Pendiente)").clicked() {
                hm.auto_splat_by_slope_and_height();
                dirty = true;
            }
        });
        ui.horizontal(|ui| {
            if ui.add(egui::DragValue::new(&mut hm.world_size[0]).speed(1.0).range(16.0..=160.0).prefix("Ancho ")).changed() {
                dirty = true;
            }
            if ui.add(egui::DragValue::new(&mut hm.world_size[1]).speed(1.0).range(16.0..=160.0).prefix("Largo ")).changed() {
                dirty = true;
            }
        });
        if ui.add(egui::DragValue::new(&mut hm.origin[1]).speed(0.2).prefix("Altura Base Y ")).changed() {
            dirty = true;
        }
    });

    if doc.studio.heightmap.is_some() {
        theme::section_card(ui, "Brochas Suaves (Altura y Pintura)", |ui| {
            ui.horizontal_wrapped(|ui| {
                for &b in HeightmapBrush::ALL {
                    if theme::pill_toggle(ui, b.label(), *brush == b, "").clicked() {
                        *brush = b;
                    }
                }
            });
            ui.add(egui::Slider::new(radius, 1.5..=22.0).text("Radio (m)"));
            ui.add(egui::Slider::new(strength, 0.1..=2.5).text("Fuerza"));
            if *brush == HeightmapBrush::Flatten {
                ui.add(egui::DragValue::new(flatten_y).speed(0.2).prefix("Nivel Y "));
            }
        });

        theme::section_card(ui, "Compatibilidad con Motor Python", |ui| {
            ui.horizontal_wrapped(|ui| {
                if ui.button("Hornear Colisionadores").clicked() {
                    if let Some(hm) = doc.studio.heightmap.clone() {
                        let n = hm.bake_colliders_to_scene(doc, 6);
                        dirty = true;
                        log = Some(format!("Horneados {n} bloques colisionables desde el heightmap."));
                    }
                }
                if ui.small_button("Eliminar Terreno").clicked() {
                    doc.studio.heightmap = None;
                    *sculpt_active = false;
                    dirty = true;
                }
            });
        });
    }

    HeightmapPanelOutcome { dirty, log }
}

pub struct MeshEditOutcome {
    pub dirty: bool,
    pub log: Option<String>,
}

pub fn show_mesh_edit_panel(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    state: &mut MeshEditState,
    selected_idx: Option<usize>,
) -> MeshEditOutcome {
    let mut dirty = false;
    let mut log = None;

    let sel_info = selected_idx.and_then(|i| doc.objects.get(i).map(|o| (o.name.clone(), o.kind.clone())));

    theme::section_card(ui, "Editor Real de Malla (Vértices / Aristas / Caras)", |ui| {
        let Some((name, kind)) = sel_info else {
            ui.label(RichText::new("Selecciona un objeto en la escena para editar su topología.").small().color(theme::TEXT_MUTED));
            return;
        };
        let is_editable = doc.studio.editable_meshes.contains_key(&name);
        ui.label(RichText::new(format!("Objeto: {name} ({kind})")).strong().color(theme::ACCENT_TEXT));

        ui.horizontal_wrapped(|ui| {
            if !is_editable {
                if ui.button("Convertir a Malla Editable").clicked() {
                    let em = EditableMesh::from_primitive(&kind);
                    doc.studio.editable_meshes.insert(name.clone(), em);
                    state.active = true;
                    state.target_object = Some(name.clone());
                    state.clear_selection();
                    dirty = true;
                    log = Some(format!("'{name}' convertido a malla poligonal editable."));
                }
            } else {
                let active_here = state.active && state.target_object.as_deref() == Some(name.as_str());
                if theme::pill_toggle(ui, if active_here { "● Editando" } else { "Editar Malla" }, active_here, "").clicked() {
                    if active_here {
                        state.active = false;
                    } else {
                        state.active = true;
                        state.target_object = Some(name.clone());
                    }
                    dirty = true;
                }
                if ui.small_button("Revertir a Primitiva").clicked() {
                    doc.studio.editable_meshes.remove(&name);
                    if state.target_object.as_deref() == Some(name.as_str()) {
                        state.active = false;
                        state.target_object = None;
                        state.clear_selection();
                    }
                    dirty = true;
                    log = Some(format!("'{name}' revertido a primitiva estándar."));
                }
            }
        });

        if !doc.studio.editable_meshes.contains_key(&name) {
            return;
        }
        let em = doc.studio.editable_meshes.get_mut(&name).unwrap();
        ui.label(
            RichText::new(format!("{} vértices · {} caras poligonales", em.vertices.len(), em.faces.len()))
                .monospace()
                .size(11.0)
                .color(theme::TEXT_MUTED),
        );

        ui.horizontal(|ui| {
            for mode in [MeshEditMode::Vertex, MeshEditMode::Edge, MeshEditMode::Face] {
                if theme::pill_toggle(ui, mode.label(), state.mode == mode, "").clicked() {
                    state.mode = mode;
                    dirty = true;
                }
            }
        });
        ui.horizontal_wrapped(|ui| {
            if ui.small_button("Sel. Todo").clicked() {
                match state.mode {
                    MeshEditMode::Vertex => state.selected_verts = (0..em.vertices.len()).collect(),
                    MeshEditMode::Face => state.selected_faces = (0..em.faces.len()).collect(),
                    MeshEditMode::Edge => {
                        state.selected_edges.clear();
                        for f in &em.faces {
                            for k in 0..f.len() {
                                let a = f[k] as usize;
                                let b = f[(k + 1) % f.len()] as usize;
                                state.selected_edges.insert((a.min(b), a.max(b)));
                            }
                        }
                    }
                }
                dirty = true;
            }
            if ui.small_button("Cara Superior").clicked() {
                state.mode = MeshEditMode::Face;
                state.selected_faces.clear();
                let mut best_i = 0usize;
                let mut best_y = f32::NEG_INFINITY;
                for fi in 0..em.faces.len() {
                    let y = em.face_normal(fi).y;
                    if y > best_y {
                        best_y = y;
                        best_i = fi;
                    }
                }
                state.selected_faces.insert(best_i);
                dirty = true;
            }
            if ui.small_button("Ninguno").clicked() {
                state.clear_selection();
                dirty = true;
            }
        });

        ui.separator();
        ui.add(egui::DragValue::new(&mut state.nudge_step).speed(0.02).range(0.01..=2.0).prefix("Paso Δ "));
        let step = state.nudge_step;
        ui.horizontal_wrapped(|ui| {
            for (lbl, d) in [
                ("-X", [-step, 0.0, 0.0]),
                ("+X", [step, 0.0, 0.0]),
                ("-Y", [0.0, -step, 0.0]),
                ("+Y", [0.0, step, 0.0]),
                ("-Z", [0.0, 0.0, -step]),
                ("+Z", [0.0, 0.0, step]),
            ] {
                if ui.small_button(lbl).clicked() {
                    em.translate_selection(state.mode, &state.selected_verts, &state.selected_edges, &state.selected_faces, d);
                    dirty = true;
                }
            }
        });

        ui.separator();
        let faces: Vec<usize> = state.selected_faces.iter().copied().collect();
        ui.horizontal(|ui| {
            ui.add(egui::DragValue::new(&mut state.extrude_dist).speed(0.03).range(-2.0..=3.0).prefix("Dist "));
            if ui.add_enabled(!faces.is_empty(), egui::Button::new("Extrude")).clicked() {
                let ns = em.extrude_faces(&faces, state.extrude_dist);
                state.selected_faces = ns.into_iter().collect();
                dirty = true;
                log = Some("Extrusión aplicada.".into());
            }
        });
        ui.horizontal(|ui| {
            ui.add(egui::DragValue::new(&mut state.inset_amount).speed(0.02).range(0.05..=0.8).prefix("Inset "));
            if ui.add_enabled(!faces.is_empty(), egui::Button::new("Inset")).clicked() {
                let ns = em.inset_faces(&faces, state.inset_amount);
                state.selected_faces = ns.into_iter().collect();
                dirty = true;
                log = Some("Inset aplicado.".into());
            }
        });
        ui.horizontal(|ui| {
            ui.add(egui::DragValue::new(&mut state.bevel_amount).speed(0.02).range(0.02..=0.45).prefix("Bevel "));
            if ui.add_enabled(!faces.is_empty(), egui::Button::new("Bevel")).clicked() {
                let ns = em.bevel_faces(&faces, state.bevel_amount);
                state.selected_faces = ns.into_iter().collect();
                dirty = true;
                log = Some("Bevel aplicado.".into());
            }
            if ui.add_enabled(!faces.is_empty(), egui::Button::new("Subdividir")).clicked() {
                em.subdivide_faces(&faces);
                state.selected_faces.clear();
                dirty = true;
                log = Some("Subdivisión aplicada.".into());
            }
        });
    });

    MeshEditOutcome { dirty, log }
}

pub fn show_particles_panel(ui: &mut Ui, doc: &mut SceneDocument, cam_target: [f64; 3]) -> bool {
    let mut dirty = false;
    theme::section_card(ui, "Sistemas de Partículas 3D HDR (guardables)", |ui| {
        ui.label(
            RichText::new("Presets con emisión HDR para activar el Bloom multipaso real en GPU.")
                .small()
                .color(theme::TEXT_MUTED),
        );
        ui.horizontal_wrapped(|ui| {
            for &preset in ParticlePreset::ALL {
                if ui.small_button(format!("+ {}", preset.label())).clicked() {
                    let n = doc.studio.particle_emitters.len() + 1;
                    doc.studio.particle_emitters.push(ParticleEmitter::from_preset(
                        format!("{}_{n}", preset.label()),
                        preset,
                        cam_target,
                    ));
                    dirty = true;
                }
            }
        });
    });

    let mut remove_idx = None;
    for (i, em) in doc.studio.particle_emitters.iter_mut().enumerate() {
        ui.push_id(("pe_card", i), |ui| {
            egui::Frame::group(ui.style()).show(ui, |ui| {
                ui.horizontal(|ui| {
                    if ui.checkbox(&mut em.enabled, "").changed() {
                        dirty = true;
                    }
                    if ui.add(egui::TextEdit::singleline(&mut em.name).desired_width(120.0)).changed() {
                        dirty = true;
                    }
                    ui.label(RichText::new(em.preset.label()).small().color(theme::ACCENT_TEXT));
                    if ui.small_button("✕").clicked() {
                        remove_idx = Some(i);
                    }
                });
                ui.horizontal(|ui| {
                    if ui.add(egui::DragValue::new(&mut em.position[0]).speed(0.2).prefix("X ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut em.position[1]).speed(0.2).prefix("Y ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut em.position[2]).speed(0.2).prefix("Z ")).changed() { dirty = true; }
                });
                if ui.add(egui::Slider::new(&mut em.rate, 2.0..=80.0).text("Tasa/s")).changed() { dirty = true; }
                if ui.add(egui::Slider::new(&mut em.hdr_boost, 0.2..=4.0).text("Brillo HDR")).changed() { dirty = true; }
                if ui.add(egui::Slider::new(&mut em.size, 0.05..=1.2).text("Tamaño")).changed() { dirty = true; }
                ui.horizontal(|ui| {
                    ui.label("Inicio:");
                    if ui.color_edit_button_rgb(&mut em.color_start).changed() { dirty = true; }
                    ui.label("Fin:");
                    if ui.color_edit_button_rgb(&mut em.color_end).changed() { dirty = true; }
                });
            });
        });
    }
    if let Some(ri) = remove_idx {
        doc.studio.particle_emitters.remove(ri);
        dirty = true;
    }
    dirty
}

pub fn show_render_pro_section(ui: &mut Ui, post: &mut PostFxConfig) -> bool {
    let mut dirty = false;
    theme::section_card(ui, "Render Avanzado Multipaso (HDR + SSAO + SSR)", |ui| {
        dirty |= ui.add(egui::Slider::new(&mut post.bloom_glow, 0.0..=1.5).text("Bloom HDR")).changed();
        dirty |= ui.add(egui::Slider::new(&mut post.bloom_threshold, 0.25..=1.4).text("Umbral Bloom")).changed();
        dirty |= ui.add(egui::Slider::new(&mut post.ao_strength, 0.0..=1.5).text("SSAO Fuerza")).changed();
        dirty |= ui.add(egui::Slider::new(&mut post.ssao_radius, 0.1..=1.8).text("SSAO Radio")).changed();
        dirty |= ui.add(egui::Slider::new(&mut post.ssr_strength, 0.0..=1.0).text("Reflejos SSR")).changed();
        dirty |= ui.checkbox(&mut post.spot_shadows, "Sombras en Luz Puntual/Foco #1 (1024²)").changed();
    });
    dirty
}
