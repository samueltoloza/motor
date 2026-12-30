//! Paneles UI modulares de Assets (v5.0):
//! - Content Browser (con miniaturas GPU y Drag & Drop al Viewport 3D)
//! - Audio 3D (emisores espaciales + SFX de Playtest + volumen maestro)
//! - Texturas PBR / Normal Maps / HDRI para el material seleccionado.

use crate::audio_studio::AudioEngine;
use crate::content_browser::{AssetKind, ContentAction, ContentBrowserState};
use crate::scene::SceneDocument;
use crate::studio_ext::{AudioEmitter, MaterialTextureBinding};
use crate::theme;
use egui::{Color32, RichText, Sense, Stroke, Ui, Vec2};
use std::path::Path;

pub fn show_content_browser(
    ui: &mut Ui,
    cb: &mut ContentBrowserState,
    has_selected_obj: bool,
) -> Option<ContentAction> {
    let mut action = None;
    let ctx = ui.ctx().clone();

    ui.horizontal_wrapped(|ui| {
        if ui.button("↻ Actualizar").clicked() {
            action = Some(ContentAction::Refresh);
        }
        if ui.button("+ Importar...").clicked() {
            action = Some(ContentAction::ImportExternalFile);
        }
        if ui
            .button("Pack Inicial (OBJ/PNG/HDR/WAV)")
            .on_hover_text("Genera modelos, texturas PBR, cielo HDR y sonidos WAV de prueba.")
            .clicked()
        {
            action = Some(ContentAction::GenerateStarterPack);
        }
        ui.separator();
        ui.add(
            egui::TextEdit::singleline(&mut cb.filter)
                .desired_width(140.0)
                .hint_text("Filtrar assets..."),
        );
        ui.label(RichText::new(&cb.last_scan_note).small().color(theme::TEXT_MUTED));
    });

    ui.horizontal_wrapped(|ui| {
        let active = cb.active_category();
        for &kind in AssetKind::ALL {
            if theme::pill_toggle(ui, kind.label(), active == kind, "").clicked() {
                cb.category = if kind == AssetKind::All {
                    None
                } else {
                    Some(kind)
                };
            }
        }
    });
    ui.add_space(4.0);

    let filter = cb.filter.trim().to_ascii_lowercase();
    let cat = cb.active_category();
    let filtered: Vec<_> = cb
        .entries
        .iter()
        .filter(|e| cat == AssetKind::All || e.kind == cat)
        .filter(|e| filter.is_empty() || e.rel_name.to_ascii_lowercase().contains(&filter))
        .cloned()
        .collect();

    if filtered.is_empty() {
        ui.label(
            RichText::new("No hay assets en esta categoría. Pulsa '+ Importar...' o 'Pack Inicial'.")
                .small()
                .color(theme::TEXT_MUTED),
        );
        return action;
    }

    let mut start_drag: Option<_> = None;
    egui::ScrollArea::vertical()
        .id_salt("cb_grid_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.horizontal_wrapped(|ui| {
                for entry in filtered {
                    let is_sel = cb.selected.as_ref() == Some(&entry.path);
                    let card_sz = Vec2::new(108.0, 92.0);
                    let (rect, resp) = ui.allocate_exact_size(card_sz, Sense::click_and_drag());
                    let bg = if is_sel {
                        theme::ACCENT.linear_multiply(0.24)
                    } else if resp.hovered() {
                        Color32::from_rgb(44, 49, 60)
                    } else {
                        Color32::from_rgb(30, 34, 42)
                    };
                    let stroke = if is_sel {
                        Stroke::new(1.5_f32, theme::ACCENT)
                    } else {
                        Stroke::new(1.0_f32, theme::BORDER)
                    };
                    ui.painter().rect(rect, 6.0, bg, stroke, egui::StrokeKind::Inside);

                    let thumb_rect = egui::Rect::from_center_size(
                        rect.center_top() + egui::vec2(0.0, 30.0),
                        Vec2::new(48.0, 44.0),
                    );
                    if entry.kind == AssetKind::Texture {
                        if let Some(tex) = cb.get_or_load_thumbnail(&ctx, &entry.path) {
                            ui.painter().image(
                                tex.id(),
                                thumb_rect,
                                egui::Rect::from_min_max(egui::Pos2::ZERO, egui::Pos2::new(1.0, 1.0)),
                                Color32::WHITE,
                            );
                        } else {
                            draw_kind_badge(ui, thumb_rect, &entry.ext, Color32::from_rgb(76, 175, 130));
                        }
                    } else {
                        let col = match entry.kind {
                            AssetKind::Model3D => Color32::from_rgb(92, 166, 240),
                            AssetKind::Audio => Color32::from_rgb(176, 118, 248),
                            AssetKind::Scene => Color32::from_rgb(240, 184, 72),
                            AssetKind::Prefab => Color32::from_rgb(235, 132, 74),
                            _ => theme::TEXT_MUTED,
                        };
                        draw_kind_badge(ui, thumb_rect, &entry.ext, col);
                    }

                    let short_name = entry
                        .path
                        .file_name()
                        .and_then(|s| s.to_str())
                        .unwrap_or(&entry.rel_name);
                    let display = if short_name.len() > 14 {
                        format!("{}…", &short_name[..13])
                    } else {
                        short_name.to_string()
                    };
                    ui.painter().text(
                        rect.center_bottom() - egui::vec2(0.0, 18.0),
                        egui::Align2::CENTER_CENTER,
                        display,
                        egui::FontId::proportional(10.5),
                        theme::TEXT_PRIMARY,
                    );
                    let kb = (entry.size_bytes as f32 / 1024.0).max(0.1);
                    ui.painter().text(
                        rect.center_bottom() - egui::vec2(0.0, 7.0),
                        egui::Align2::CENTER_CENTER,
                        format!("{kb:.1} KB"),
                        egui::FontId::proportional(9.0),
                        theme::TEXT_MUTED,
                    );

                    if resp.clicked() {
                        cb.selected = Some(entry.path.clone());
                    }
                    if resp.drag_started() {
                        start_drag = Some(entry.clone());
                    }
                    if resp.double_clicked() {
                        action = Some(match entry.kind {
                            AssetKind::Scene => ContentAction::OpenScene(entry.path.clone()),
                            AssetKind::Model3D => ContentAction::SpawnModel(entry.path.clone()),
                            AssetKind::Texture => {
                                if entry.ext == "hdr" {
                                    ContentAction::AssignHdri(entry.path.clone())
                                } else {
                                    ContentAction::AssignAlbedo(entry.path.clone())
                                }
                            }
                            AssetKind::Audio => ContentAction::PreviewAudio(entry.path.clone()),
                            AssetKind::Prefab => ContentAction::InstantiatePrefab(entry.path.clone()),
                            AssetKind::All => ContentAction::Refresh,
                        });
                    }
                    resp.context_menu(|ui| {
                        match entry.kind {
                            AssetKind::Scene => {
                                if ui.button("Abrir escena").clicked() {
                                    action = Some(ContentAction::OpenScene(entry.path.clone()));
                                    ui.close_menu();
                                }
                            }
                            AssetKind::Model3D => {
                                if ui.button("Crear objeto en escena").clicked() {
                                    action = Some(ContentAction::SpawnModel(entry.path.clone()));
                                    ui.close_menu();
                                }
                                if ui
                                    .add_enabled(has_selected_obj, egui::Button::new("Vincular al objeto seleccionado"))
                                    .clicked()
                                {
                                    action = Some(ContentAction::BindModelToSelected(entry.path.clone()));
                                    ui.close_menu();
                                }
                            }
                            AssetKind::Texture => {
                                if ui.button("Asignar como Albedo del material").clicked() {
                                    action = Some(ContentAction::AssignAlbedo(entry.path.clone()));
                                    ui.close_menu();
                                }
                                if ui.button("Asignar como Normal Map del material").clicked() {
                                    action = Some(ContentAction::AssignNormal(entry.path.clone()));
                                    ui.close_menu();
                                }
                                if ui.button("Usar como cielo HDRI").clicked() {
                                    action = Some(ContentAction::AssignHdri(entry.path.clone()));
                                    ui.close_menu();
                                }
                            }
                            AssetKind::Audio => {
                                if ui.button("▶ Escuchar").clicked() {
                                    action = Some(ContentAction::PreviewAudio(entry.path.clone()));
                                    ui.close_menu();
                                }
                                if ui.button("+ Colocar emisor 3D").clicked() {
                                    action = Some(ContentAction::SpawnAudioEmitter(entry.path.clone()));
                                    ui.close_menu();
                                }
                            }
                            AssetKind::Prefab => {
                                if ui.button("Instanciar prefab vinculado").clicked() {
                                    action = Some(ContentAction::InstantiatePrefab(entry.path.clone()));
                                    ui.close_menu();
                                }
                            }
                            AssetKind::All => {}
                        }
                    });
                    resp.on_hover_text(format!(
                        "{}\nDoble clic: usar | Arrastra al Viewport 3D | Clic der.: opciones",
                        entry.rel_name
                    ));
                }
            });
        });
    if let Some(d) = start_drag {
        cb.dragging_asset = Some(d);
    }
    action
}

fn draw_kind_badge(ui: &mut Ui, rect: egui::Rect, ext: &str, color: Color32) {
    ui.painter().rect(
        rect,
        6.0,
        color.linear_multiply(0.22),
        Stroke::new(1.0_f32, color),
        egui::StrokeKind::Inside,
    );
    ui.painter().text(
        rect.center(),
        egui::Align2::CENTER_CENTER,
        ext.to_ascii_uppercase(),
        egui::FontId::proportional(11.0),
        color,
    );
}

pub struct AudioPanelResult {
    pub dirty: bool,
    pub generate_starter: bool,
}

pub fn show_audio_studio_panel(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    audio: &mut AudioEngine,
    show_audio_gizmos: &mut bool,
    resolve_root: &Path,
) -> AudioPanelResult {
    let mut dirty = false;
    let mut generate_starter = false;

    ui.label(RichText::new("Motor de Audio (winmm nativo)").strong().color(theme::TEXT_PRIMARY));
    let mut vol = doc.studio.playtest_sfx.master_volume;
    if ui.add(egui::Slider::new(&mut vol, 0.0..=1.0).text("Volumen maestro")).changed() {
        doc.studio.playtest_sfx.master_volume = vol;
        audio.set_master_volume(vol);
        dirty = true;
    }
    ui.horizontal_wrapped(|ui| {
        if ui.checkbox(&mut doc.studio.playtest_sfx.enabled, "SFX Playtest").changed() {
            dirty = true;
        }
        ui.checkbox(show_audio_gizmos, "Gizmos 3D");
        if ui.button("⏹ Detener").clicked() {
            audio.stop_all();
        }
        if ui.button("Generar Pack WAV").clicked() {
            generate_starter = true;
        }
    });
    if let Some(cur) = &audio.currently_playing {
        ui.label(RichText::new(format!("Reproduciendo: {cur}")).small().color(theme::ACCENT));
    }

    ui.separator();
    ui.label(RichText::new("SFX de Playtest & BGM").strong().color(theme::TEXT_PRIMARY));
    for (label, field) in [
        ("Salto", &mut doc.studio.playtest_sfx.sfx_jump),
        ("Moneda", &mut doc.studio.playtest_sfx.sfx_coin),
        ("Meta", &mut doc.studio.playtest_sfx.sfx_goal),
        ("Música", &mut doc.studio.playtest_sfx.bgm_clip),
    ] {
        ui.horizontal(|ui| {
            ui.label(label);
            if ui.add(egui::TextEdit::singleline(field).desired_width(140.0)).changed() {
                dirty = true;
            }
            if ui.small_button("…").clicked() {
                if let Some(p) = rfd::FileDialog::new()
                    .add_filter("Audio", &["wav", "mp3", "ogg"])
                    .pick_file()
                {
                    *field = p
                        .strip_prefix(resolve_root)
                        .map(|r| r.to_string_lossy().replace('\\', "/"))
                        .unwrap_or_else(|_| p.to_string_lossy().to_string());
                    dirty = true;
                }
            }
            if ui.small_button("▶").clicked() && !field.is_empty() {
                let fp = if Path::new(field).is_absolute() {
                    Path::new(field).to_path_buf()
                } else {
                    resolve_root.join(field.as_str())
                };
                if label == "Música" {
                    audio.play_bgm(&fp, doc.studio.playtest_sfx.master_volume, true);
                } else {
                    audio.play_sfx_file(&fp);
                }
            }
        });
    }

    ui.separator();
    ui.label(RichText::new("Emisores 3D en Escena").strong().color(theme::TEXT_PRIMARY));
    if ui.button("+ Añadir Emisor").clicked() {
        let n = doc.studio.audio_emitters.len() + 1;
        doc.studio.audio_emitters.push(AudioEmitter {
            name: format!("Emisor_{n}"),
            position: [0.0, 1.5, 0.0],
            ..Default::default()
        });
        dirty = true;
    }

    let mut remove_idx = None;
    for (i, em) in doc.studio.audio_emitters.iter_mut().enumerate() {
        ui.push_id(i, |ui| {
            egui::Frame::group(ui.style()).show(ui, |ui| {
                ui.horizontal(|ui| {
                    if ui.checkbox(&mut em.enabled, "").changed() {
                        dirty = true;
                    }
                    if ui.add(egui::TextEdit::singleline(&mut em.name).desired_width(110.0)).changed() {
                        dirty = true;
                    }
                    if ui.small_button("▶").clicked() && !em.clip_path.is_empty() {
                        let fp = if Path::new(&em.clip_path).is_absolute() {
                            Path::new(&em.clip_path).to_path_buf()
                        } else {
                            resolve_root.join(&em.clip_path)
                        };
                        audio.play_bgm(&fp, em.volume, em.looping);
                    }
                    if ui.small_button("✕").clicked() {
                        remove_idx = Some(i);
                    }
                });
                ui.horizontal(|ui| {
                    if ui.add(egui::TextEdit::singleline(&mut em.clip_path).desired_width(155.0).hint_text("audio/clip.wav")).changed() {
                        dirty = true;
                    }
                    if ui.small_button("…").clicked() {
                        if let Some(p) = rfd::FileDialog::new()
                            .add_filter("Audio", &["wav", "mp3", "ogg"])
                            .pick_file()
                        {
                            em.clip_path = p
                                .strip_prefix(resolve_root)
                                .map(|r| r.to_string_lossy().replace('\\', "/"))
                                .unwrap_or_else(|_| p.to_string_lossy().to_string());
                            dirty = true;
                        }
                    }
                });
                ui.horizontal(|ui| {
                    if ui.add(egui::DragValue::new(&mut em.position[0]).speed(0.2).prefix("X ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut em.position[1]).speed(0.2).prefix("Y ")).changed() { dirty = true; }
                    if ui.add(egui::DragValue::new(&mut em.position[2]).speed(0.2).prefix("Z ")).changed() { dirty = true; }
                });
                ui.horizontal(|ui| {
                    if ui.add(egui::Slider::new(&mut em.radius, 2.0..=60.0).text("Radio")).changed() { dirty = true; }
                    if ui.add(egui::Slider::new(&mut em.volume, 0.0..=1.0).text("Vol")).changed() { dirty = true; }
                });
            });
        });
    }
    if let Some(ri) = remove_idx {
        doc.studio.audio_emitters.remove(ri);
        dirty = true;
    }

    AudioPanelResult {
        dirty,
        generate_starter,
    }
}

/// Sub-sección para asignar mapas Albedo / Normal y tiling UV al material actual.
pub fn show_material_texture_section(
    ui: &mut Ui,
    doc: &mut SceneDocument,
    mat_name: &str,
    resolve_root: &Path,
) -> bool {
    let mut changed = false;
    ui.label(RichText::new("Texturas PBR (PNG / BMP / TGA / JPG)").strong().color(theme::TEXT_PRIMARY));
    let bind = doc
        .studio
        .material_textures
        .entry(mat_name.to_string())
        .or_insert_with(MaterialTextureBinding::default);

    let mut albedo_buf = bind.albedo_path.clone().unwrap_or_default();
    ui.horizontal(|ui| {
        ui.label("Albedo:");
        if ui.add(egui::TextEdit::singleline(&mut albedo_buf).desired_width(130.0).hint_text("sin mapa")).changed() {
            bind.albedo_path = (!albedo_buf.trim().is_empty()).then_some(albedo_buf.clone());
            changed = true;
        }
        if ui.small_button("…").clicked() {
            if let Some(p) = rfd::FileDialog::new()
                .add_filter("Imagen", &["png", "jpg", "jpeg", "bmp", "tga", "ppm"])
                .pick_file()
            {
                let rel = p
                    .strip_prefix(resolve_root)
                    .map(|r| r.to_string_lossy().replace('\\', "/"))
                    .unwrap_or_else(|_| p.to_string_lossy().to_string());
                bind.albedo_path = Some(rel);
                changed = true;
            }
        }
        if ui.small_button("✕").clicked() {
            bind.albedo_path = None;
            changed = true;
        }
    });

    let mut normal_buf = bind.normal_path.clone().unwrap_or_default();
    ui.horizontal(|ui| {
        ui.label("Normal:");
        if ui.add(egui::TextEdit::singleline(&mut normal_buf).desired_width(130.0).hint_text("sin mapa")).changed() {
            bind.normal_path = (!normal_buf.trim().is_empty()).then_some(normal_buf.clone());
            changed = true;
        }
        if ui.small_button("…").clicked() {
            if let Some(p) = rfd::FileDialog::new()
                .add_filter("Normal Map", &["png", "jpg", "jpeg", "bmp", "tga", "ppm"])
                .pick_file()
            {
                let rel = p
                    .strip_prefix(resolve_root)
                    .map(|r| r.to_string_lossy().replace('\\', "/"))
                    .unwrap_or_else(|_| p.to_string_lossy().to_string());
                bind.normal_path = Some(rel);
                changed = true;
            }
        }
        if ui.small_button("✕").clicked() {
            bind.normal_path = None;
            changed = true;
        }
    });

    ui.horizontal(|ui| {
        if ui.add(egui::DragValue::new(&mut bind.uv_scale[0]).speed(0.1).range(0.05..=20.0).prefix("UV U ")).changed() {
            changed = true;
        }
        if ui.add(egui::DragValue::new(&mut bind.uv_scale[1]).speed(0.1).range(0.05..=20.0).prefix("V ")).changed() {
            changed = true;
        }
    });
    if ui.add(egui::Slider::new(&mut bind.normal_strength, 0.0..=2.5).text("Relieve")).changed() {
        changed = true;
    }
    if ui.add(egui::Slider::new(&mut bind.tex_blend, 0.0..=1.0).text("Mezcla")).changed() {
        changed = true;
    }

    if bind.albedo_path.is_none() && bind.normal_path.is_none() {
        doc.studio.material_textures.remove(mat_name);
    }
    changed
}
