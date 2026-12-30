//! Paneles UI del estudio de juego completo (`v7.0`):
//! - **Entidades & IA**: puertas, llaves, interruptores, triggers, enemigos IA, NPCs, NavMesh A\*.
//! - **Scripting**: reglas visuales `Evento → Acciones` + editor de código **ArcoScript**.
//! - **UI / HUD**: diseñador visual de menú principal, barras, diálogos, pausa y victoria con vista previa.
//! - **Empaquetador `.exe`**: modal de exportación portable listo para cualquier PC.

use crate::ai_nav::NavGrid;
use crate::game_entities::{add_demo_adventure_kit, ExtendedEntityKind, GameEntity};
use crate::packager::{GamePackageConfig, PackageReport};
use crate::scene::SceneDocument;
use crate::script_engine::{default_sample_script, parse_level_script, EventTrigger, ScriptAction, ScriptRule};
use crate::theme;
use egui::{Color32, Context, RichText, Stroke, StrokeKind, Ui};

pub fn show_entities_ai_panel(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    show_navmesh: &mut bool,
    editor_nav: &mut Option<NavGrid>,
    cam_target: [f64; 3],
) -> (bool, Option<String>) {
    let mut dirty = false;
    let mut log = None;

    theme::section_card(ui, "Entidades Jugables Extendidas (v7.0)", |ui| {
        if ui
            .button("+ Kit Aventura Completo (Llave + Puerta + Enemigo + NPC + Reglas)")
            .clicked()
        {
            let n = add_demo_adventure_kit(doc, cam_target);
            *editor_nav = Some(NavGrid::build(doc));
            dirty = true;
            log = Some(format!("Kit Aventura añadido ({n} entidades + 4 reglas)."));
        }
        ui.horizontal_wrapped(|ui| {
            for &kind in ExtendedEntityKind::ALL {
                if ui.small_button(format!("+ {}", kind.label())).clicked() {
                    let idx = doc.studio.game_entities.len() + 1;
                    doc.studio.game_entities.push(GameEntity::preset(
                        kind,
                        format!("{}_{idx}", kind.label().replace(' ', "")),
                        [cam_target[0], cam_target[1].max(1.0), cam_target[2]],
                    ));
                    dirty = true;
                }
            }
        });
    });

    theme::section_card(ui, "NavMesh A* e IA Enemiga", |ui| {
        ui.horizontal_wrapped(|ui| {
            if ui.button("Construir NavMesh").clicked() {
                let ng = NavGrid::build(doc);
                let cells = ng.walkable_count();
                *editor_nav = Some(ng);
                *show_navmesh = true;
                dirty = true;
                log = Some(format!("NavMesh A* generado: {cells} celdas caminables."));
            }
            if ui.checkbox(show_navmesh, "Ver NavMesh en 3D").changed() {
                if *show_navmesh && editor_nav.is_none() {
                    *editor_nav = Some(NavGrid::build(doc));
                }
                dirty = true;
            }
        });
    });

    let mut rem_idx = None;
    for (i, ge) in doc.studio.game_entities.iter_mut().enumerate() {
        ui.push_id(("ge_item", i), |ui| {
            egui::Frame::group(ui.style()).show(ui, |ui| {
                ui.horizontal(|ui| {
                    if ui.checkbox(&mut ge.enabled, "").changed() {
                        dirty = true;
                    }
                    ui.label(RichText::new(ge.kind.label()).small().color(theme::ACCENT_TEXT));
                    if ui.add(egui::TextEdit::singleline(&mut ge.name).desired_width(110.0)).changed() {
                        dirty = true;
                    }
                    if ui.small_button("✕").clicked() {
                        rem_idx = Some(i);
                    }
                });
                ui.horizontal(|ui| {
                    ui.label("Tag:");
                    if ui.add(egui::TextEdit::singleline(&mut ge.tag).desired_width(95.0)).changed() {
                        dirty = true;
                    }
                    if ui.color_edit_button_rgb(&mut ge.color).changed() {
                        dirty = true;
                    }
                });
                ui.horizontal(|ui| {
                    if ui.add(egui::DragValue::new(&mut ge.position[0]).speed(0.2).prefix("X ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut ge.position[1]).speed(0.2).prefix("Y ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut ge.position[2]).speed(0.2).prefix("Z ")).changed() { dirty = true; }
                });
                match ge.kind {
                    ExtendedEntityKind::Door => {
                        ui.horizontal(|ui| {
                            ui.label("Llave req.:");
                            if ui.add(egui::TextEdit::singleline(&mut ge.required_key).desired_width(110.0)).changed() { dirty = true; }
                        });
                    }
                    ExtendedEntityKind::Switch => {
                        ui.horizontal(|ui| {
                            ui.label("Abre puerta:");
                            if ui.add(egui::TextEdit::singleline(&mut ge.target_id).desired_width(110.0)).changed() { dirty = true; }
                        });
                    }
                    ExtendedEntityKind::Enemy => {
                        ui.horizontal_wrapped(|ui| {
                            if ui.add(egui::DragValue::new(&mut ge.hp).range(1..=50).prefix("HP ")).changed() { dirty = true; }
                            if ui.add(egui::DragValue::new(&mut ge.damage).range(1..=80).prefix("Daño ")).changed() { dirty = true; }
                            if ui.add(egui::DragValue::new(&mut ge.speed).speed(0.2).range(0.5..=14.0).prefix("Vel ")).changed() { dirty = true; }
                            if ui.add(egui::DragValue::new(&mut ge.detect_radius).speed(0.5).range(2.0..=35.0).prefix("Rad ")).changed() { dirty = true; }
                        });
                    }
                    ExtendedEntityKind::NpcDialogue => {
                        if ui.add(egui::TextEdit::singleline(&mut ge.dialogue_text).desired_width(220.0).hint_text("Texto de diálogo...")).changed() {
                            dirty = true;
                        }
                    }
                    ExtendedEntityKind::HealthPack => {
                        if ui.add(egui::DragValue::new(&mut ge.hp).range(5..=100).prefix("Cura HP ")).changed() { dirty = true; }
                    }
                    ExtendedEntityKind::TriggerZone => {
                        if ui.add(egui::Slider::new(&mut ge.radius, 0.8..=12.0).text("Radio")).changed() { dirty = true; }
                    }
                    _ => {}
                }
            });
        });
    }
    if let Some(ri) = rem_idx {
        doc.studio.game_entities.remove(ri);
        dirty = true;
    }
    (dirty, log)
}

pub fn show_scripting_panel(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    script_status: &mut String,
) -> bool {
    let mut dirty = false;
    theme::section_card(ui, "Reglas Visuales (Evento → Acciones)", |ui| {
        if ui.button("+ Añadir Regla").clicked() {
            doc.studio.script_rules.push(ScriptRule {
                name: format!("Regla_{}", doc.studio.script_rules.len() + 1),
                trigger: EventTrigger::OnEnterZone("zona_1".into()),
                actions: vec![ScriptAction::ShowDialogue {
                    speaker: "Sistema".into(),
                    text: "Has entrado en la zona.".into(),
                    duration: 4.0,
                }],
                once: true,
                enabled: true,
            });
            dirty = true;
        }
        let mut rm = None;
        for (i, r) in doc.studio.script_rules.iter().enumerate() {
            ui.horizontal(|ui| {
                let st = if r.enabled { "●" } else { "○" };
                ui.label(RichText::new(format!("{st} {} — {}", r.name, r.trigger.summary())).small().strong().color(theme::TEXT_PRIMARY));
                if ui.small_button("✕").clicked() {
                    rm = Some(i);
                }
            });
            for a in &r.actions {
                ui.label(RichText::new(format!("   → {}", a.summary())).small().color(theme::TEXT_MUTED));
            }
        }
        if let Some(ri) = rm {
            doc.studio.script_rules.remove(ri);
            dirty = true;
        }
    });

    theme::section_card(ui, "ArcoScript (Código tipo Python ejecutable en Playtest)", |ui| {
        ui.horizontal_wrapped(|ui| {
            if ui.small_button("Cargar Ejemplo").clicked() {
                doc.studio.level_script = default_sample_script();
                dirty = true;
            }
            if ui.small_button("Validar Script").clicked() {
                match parse_level_script(&doc.studio.level_script) {
                    Ok(rules) => {
                        *script_status = format!("OK — {} regla(s) compiladas correctamente.", rules.len());
                    }
                    Err(e) => {
                        *script_status = format!("ERROR: {e}");
                    }
                }
            }
        });
        let edit = egui::TextEdit::multiline(&mut doc.studio.level_script)
            .font(egui::TextStyle::Monospace)
            .desired_rows(10)
            .desired_width(f32::INFINITY);
        if ui.add(edit).changed() {
            dirty = true;
        }
        if !script_status.is_empty() {
            let col = if script_status.starts_with("ERROR") {
                theme::DANGER
            } else {
                theme::SUCCESS
            };
            ui.label(RichText::new(script_status.as_str()).small().color(col));
        }
    });
    dirty
}

pub fn show_hud_editor_panel(ui: &mut Ui, doc: &mut SceneDocument) -> bool {
    let mut dirty = false;
    let h = &mut doc.studio.hud;

    theme::section_card(ui, "Diseño de Menú Principal y HUD del Juego", |ui| {
        ui.horizontal(|ui| {
            ui.label("Título:");
            dirty |= ui.add(egui::TextEdit::singleline(&mut h.game_title).desired_width(160.0)).changed();
        });
        ui.horizontal(|ui| {
            ui.label("Subtítulo:");
            dirty |= ui.add(egui::TextEdit::singleline(&mut h.subtitle).desired_width(160.0)).changed();
        });
        ui.horizontal(|ui| {
            ui.label("Botón Jugar:");
            dirty |= ui.add(egui::TextEdit::singleline(&mut h.play_button_text).desired_width(120.0)).changed();
        });
        ui.horizontal(|ui| {
            ui.label("Objetivo:");
            dirty |= ui.add(egui::TextEdit::singleline(&mut h.objective_text).desired_width(160.0)).changed();
        });
        ui.horizontal(|ui| {
            ui.label("Acento:");
            dirty |= ui.color_edit_button_srgb(&mut h.accent_color).changed();
            ui.label("Fondo:");
            dirty |= ui.color_edit_button_srgb(&mut h.bg_tint).changed();
        });
        dirty |= ui.add(egui::Slider::new(&mut h.hud_opacity, 0.35..=1.0).text("Opacidad")).changed();
    });

    theme::section_card(ui, "Elementos visibles", |ui| {
        dirty |= ui.checkbox(&mut h.show_main_menu_in_game, "Mostrar Menú Principal al pulsar Playtest (F5)").changed();
        dirty |= ui.checkbox(&mut h.show_health_bar, "Barra de vida (HP)").changed();
        dirty |= ui.checkbox(&mut h.show_coins, "Contador de monedas").changed();
        dirty |= ui.checkbox(&mut h.show_keys, "Contador de llaves").changed();
        dirty |= ui.checkbox(&mut h.show_score, "Puntuación").changed();
        dirty |= ui.checkbox(&mut h.show_timer, "Cronómetro").changed();
        dirty |= ui.checkbox(&mut h.show_objective, "Texto de objetivo").changed();
    });

    theme::section_card(ui, "Vista Previa del Menú", |ui| {
        let accent = Color32::from_rgb(h.accent_color[0], h.accent_color[1], h.accent_color[2]);
        let bg = Color32::from_rgb(h.bg_tint[0], h.bg_tint[1], h.bg_tint[2]);
        let (r, _) = ui.allocate_exact_size(egui::vec2(ui.available_width().max(180.0), 108.0), egui::Sense::hover());
        ui.painter().rect(r, 8.0, bg, Stroke::new(1.5_f32, accent), StrokeKind::Inside);
        ui.painter().text(r.center_top() + egui::vec2(0.0, 26.0), egui::Align2::CENTER_CENTER, &h.game_title, egui::FontId::proportional(16.0), Color32::WHITE);
        ui.painter().text(r.center_top() + egui::vec2(0.0, 48.0), egui::Align2::CENTER_CENTER, &h.subtitle, egui::FontId::proportional(10.0), Color32::from_rgb(190, 196, 210));
        let br = egui::Rect::from_center_size(r.center() + egui::vec2(0.0, 22.0), egui::vec2(108.0, 26.0));
        ui.painter().rect_filled(br, 5.0, accent);
        ui.painter().text(br.center(), egui::Align2::CENTER_CENTER, &h.play_button_text, egui::FontId::proportional(11.5), Color32::BLACK);
    });
    dirty
}

pub enum PackagerModalAction {
    Build,
    LaunchBuilt,
}

pub fn show_packager_modal(
    ctx: &Context,
    open: &mut bool,
    cfg: &mut GamePackageConfig,
    last_report: Option<&PackageReport>,
    last_error: Option<&str>,
    has_campaign: bool,
) -> Option<PackagerModalAction> {
    if !*open {
        return None;
    }
    let mut act = None;
    egui::Window::new("Exportar Juego Portable (.exe)")
        .open(open)
        .collapsible(false)
        .resizable(false)
        .default_width(420.0)
        .anchor(egui::Align2::CENTER_CENTER, egui::vec2(0.0, 0.0))
        .show(ctx, |ui| {
            ui.label(
                RichText::new("Empaqueta el ejecutable standalone + tu nivel/campaña + menú/HUD + assets en dist/<juego>/ listo para ejecutar en cualquier PC.")
                    .small()
                    .color(theme::TEXT_MUTED),
            );
            ui.add_space(6.0);
            egui::Grid::new("pkg_grid").num_columns(2).spacing([12.0, 6.0]).show(ui, |ui| {
                ui.label("Nombre del juego:");
                ui.add(egui::TextEdit::singleline(&mut cfg.game_name).desired_width(220.0));
                ui.end_row();
                ui.label("Autor:");
                ui.add(egui::TextEdit::singleline(&mut cfg.author).desired_width(220.0));
                ui.end_row();
                ui.label("Versión:");
                ui.add(egui::TextEdit::singleline(&mut cfg.version).desired_width(120.0));
                ui.end_row();
                ui.label("Carpeta salida:");
                ui.add(egui::TextEdit::singleline(&mut cfg.output_root).desired_width(220.0));
                ui.end_row();
            });
            ui.checkbox(&mut cfg.fullscreen, "Iniciar en pantalla completa");
            ui.add_enabled(
                has_campaign,
                egui::Checkbox::new(&mut cfg.include_campaign, "Incluir niveles de campaña (build/campana.json)"),
            );
            ui.separator();
            ui.horizontal(|ui| {
                if ui
                    .add(egui::Button::new(RichText::new("Exportar Juego (.exe)").strong().color(theme::ON_ACCENT)).fill(theme::ACCENT))
                    .clicked()
                {
                    act = Some(PackagerModalAction::Build);
                }
                if last_report.is_some() && ui.button("▶ Ejecutar .exe Generado").clicked() {
                    act = Some(PackagerModalAction::LaunchBuilt);
                }
            });
            if let Some(err) = last_error {
                ui.label(RichText::new(err).small().color(theme::DANGER));
            }
            if let Some(rep) = last_report {
                ui.separator();
                ui.label(RichText::new("¡Empaquetado completado!").strong().color(theme::SUCCESS));
                ui.label(RichText::new(format!("Ejecutable: {}", rep.exe_path.display())).small().monospace());
                ui.label(RichText::new(format!("{} nivel(es) · {} asset(s) copiados", rep.levels_packed, rep.assets_copied)).small().color(theme::TEXT_MUTED));
            }
        });
    act
}
