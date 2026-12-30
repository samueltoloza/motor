//! Estudio visual de materiales PBR: esfera de vista previa en vivo (`egui::Painter`),
//! 5 paletas temáticas de escena completas (12 slots) y limpieza/conteo de materiales.

use crate::scene::{SceneDocument, SceneMaterial};
use crate::theme;
use egui::{Color32, Pos2, Stroke};

#[derive(Clone, Copy, Debug)]
pub struct MaterialThemePack {
    pub id: &'static str,
    pub name: &'static str,
    pub summary: &'static str,
}

pub const THEME_PACKS: &[MaterialThemePack] = &[
    MaterialThemePack {
        id: "arco",
        name: "Valle del Arco",
        summary: "Paleta equilibrada de estudio cálida",
    },
    MaterialThemePack {
        id: "cyber",
        name: "Ciberneón Sci-Fi",
        summary: "Grafito, cian, magenta y cromo",
    },
    MaterialThemePack {
        id: "desert",
        name: "Desierto Dorado",
        summary: "Arenisca, terracota, oasis y bronce",
    },
    MaterialThemePack {
        id: "volcano",
        name: "Volcán Obsidiana",
        summary: "Basalto, magma, ceniza y cobre",
    },
    MaterialThemePack {
        id: "frozen",
        name: "Reino Helado",
        summary: "Nieve polar, glaciar y aurora",
    },
];

fn make_pack_materials(entries: &[(&str, [f32; 3], f32, f32)]) -> Vec<SceneMaterial> {
    entries
        .iter()
        .map(|&(name, rgb, metallic, roughness)| SceneMaterial {
            name: name.into(),
            color: [rgb[0], rgb[1], rgb[2], 1.0],
            metallic,
            roughness,
        })
        .collect()
}

pub fn pack_materials(pack_id: &str) -> Option<Vec<SceneMaterial>> {
    let mats = match pack_id {
        "arco" => crate::scene::arco_palette(),
        "cyber" => make_pack_materials(&[
            ("neo_base", [0.11, 0.14, 0.21], 0.35, 0.42),
            ("cyan_core", [0.06, 0.86, 0.96], 0.25, 0.20),
            ("deck_slate", [0.18, 0.22, 0.30], 0.45, 0.48),
            ("steel_beam", [0.46, 0.52, 0.62], 0.85, 0.28),
            ("magenta_trim", [0.92, 0.16, 0.68], 0.20, 0.25),
            ("emerald_holo", [0.10, 0.88, 0.52], 0.15, 0.22),
            ("carbon", [0.07, 0.08, 0.10], 0.55, 0.55),
            ("ice_glass", [0.58, 0.90, 1.0], 0.10, 0.08),
            ("violet_wall", [0.34, 0.20, 0.56], 0.20, 0.45),
            ("electric_gold", [1.0, 0.72, 0.10], 0.92, 0.20),
            ("laser_red", [1.0, 0.12, 0.24], 0.10, 0.18),
            ("chrome_white", [0.84, 0.88, 0.94], 0.88, 0.16),
        ]),
        "desert" => make_pack_materials(&[
            ("arenisca", [0.86, 0.72, 0.48], 0.0, 0.82),
            ("terracota", [0.78, 0.34, 0.18], 0.0, 0.72),
            ("duna_clara", [0.92, 0.82, 0.60], 0.0, 0.88),
            ("roca_canyon", [0.54, 0.34, 0.24], 0.0, 0.86),
            ("arcilla_roja", [0.68, 0.24, 0.12], 0.0, 0.78),
            ("palmera", [0.22, 0.44, 0.16], 0.0, 0.84),
            ("cedro", [0.40, 0.22, 0.10], 0.0, 0.80),
            ("oasis_agua", [0.16, 0.74, 0.78], 0.05, 0.12),
            ("adobe", [0.74, 0.56, 0.36], 0.0, 0.90),
            ("bronce_solar", [0.88, 0.60, 0.22], 0.88, 0.26),
            ("carmesi", [0.84, 0.20, 0.10], 0.0, 0.48),
            ("marmol_sol", [0.94, 0.90, 0.80], 0.02, 0.46),
        ]),
        "volcano" => make_pack_materials(&[
            ("basalto", [0.16, 0.15, 0.17], 0.08, 0.84),
            ("magma", [0.98, 0.28, 0.05], 0.0, 0.22),
            ("ceniza", [0.30, 0.28, 0.27], 0.0, 0.92),
            ("obsidiana", [0.06, 0.06, 0.09], 0.35, 0.18),
            ("escoria", [0.42, 0.18, 0.12], 0.0, 0.88),
            ("musgo_gris", [0.22, 0.24, 0.18], 0.0, 0.90),
            ("madera_quem", [0.18, 0.10, 0.07], 0.0, 0.86),
            ("azufre", [0.86, 0.78, 0.16], 0.0, 0.58),
            ("tierra_osc", [0.26, 0.16, 0.12], 0.0, 0.90),
            ("oro_fundido", [1.0, 0.66, 0.12], 0.92, 0.22),
            ("brasa_viva", [1.0, 0.10, 0.02], 0.0, 0.16),
            ("granito_humo", [0.54, 0.48, 0.46], 0.12, 0.68),
        ]),
        "frozen" => make_pack_materials(&[
            ("glaciar", [0.54, 0.82, 0.96], 0.08, 0.22),
            ("pizarra_fria", [0.24, 0.30, 0.40], 0.12, 0.64),
            ("nieve_polar", [0.92, 0.96, 1.0], 0.0, 0.78),
            ("roca_artica", [0.36, 0.42, 0.52], 0.05, 0.74),
            ("aurora_rosa", [0.76, 0.40, 0.88], 0.10, 0.28),
            ("pino_nevado", [0.10, 0.34, 0.28], 0.0, 0.84),
            ("corteza_fria", [0.26, 0.20, 0.18], 0.0, 0.88),
            ("hielo_cristal", [0.64, 0.94, 1.0], 0.14, 0.08),
            ("escarcha_azul", [0.42, 0.62, 0.80], 0.05, 0.40),
            ("plata_polar", [0.84, 0.89, 0.96], 0.92, 0.18),
            ("aurora_verde", [0.20, 0.92, 0.68], 0.10, 0.24),
            ("marfil_frio", [0.86, 0.90, 0.94], 0.02, 0.54),
        ]),
        _ => return None,
    };
    Some(mats)
}

/// Aplica un tema completo de materiales preservando cualquier slot extra > 12.
pub fn apply_material_theme_pack(doc: &mut SceneDocument, pack_id: &str) -> bool {
    let Some(new_mats) = pack_materials(pack_id) else {
        return false;
    };
    for (i, m) in new_mats.into_iter().enumerate() {
        if i < doc.materials.len() {
            doc.materials[i] = m;
        } else {
            doc.materials.push(m);
        }
    }
    true
}

/// Cuenta cuántos objetos usan cada índice de material.
pub fn count_material_usage(doc: &SceneDocument) -> Vec<usize> {
    let mut counts = vec![0usize; doc.materials.len()];
    for obj in &doc.objects {
        let idx = obj.effective_material();
        if let Some(c) = counts.get_mut(idx) {
            *c += 1;
        }
    }
    counts
}

/// Elimina materiales sin uso (manteniendo siempre al menos el slot 0) y remapea
/// los índices de los objetos. Devuelve la cantidad eliminada.
pub fn prune_unused_materials(doc: &mut SceneDocument) -> usize {
    if doc.materials.len() <= 1 {
        return 0;
    }
    let usage = count_material_usage(doc);
    let mut remap = vec![0usize; doc.materials.len()];
    let mut kept = Vec::new();

    for (i, mat) in doc.materials.drain(..).enumerate() {
        if i == 0 || usage.get(i).copied().unwrap_or(0) > 0 {
            remap[i] = kept.len();
            kept.push(mat);
        } else {
            remap[i] = 0;
        }
    }
    let removed = doc.materials.capacity().max(remap.len()) - kept.len();
    let real_removed = remap.len() - kept.len();
    doc.materials = kept;
    for obj in &mut doc.objects {
        let cur = obj.effective_material();
        let next = remap.get(cur).copied().unwrap_or(0);
        obj.material = Some(next);
    }
    let _ = removed;
    real_removed
}

/// Pinta una esfera PBR 2D sombreada en tiempo real con `egui::Painter`.
pub fn paint_material_sphere_preview(ui: &mut egui::Ui, mat: &SceneMaterial, size: f32) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(size, size), egui::Sense::hover());
    let painter = ui.painter_at(rect);
    let center = rect.center();
    let r = size * 0.44;

    // Fondo circular oscuro con borde sutil
    painter.rect_filled(rect, 6.0, Color32::from_rgb(16, 17, 22));
    painter.rect_stroke(
        rect,
        6.0,
        Stroke::new(1.0_f32, theme::BORDER),
        egui::StrokeKind::Inside,
    );

    // Sombra suave bajo la esfera
    painter.circle_filled(
        Pos2::new(center.x + 1.0, center.y + r * 0.90),
        r * 0.72,
        Color32::from_black_alpha(110),
    );

    let br = mat.color[0].clamp(0.0, 1.0);
    let bg = mat.color[1].clamp(0.0, 1.0);
    let bb = mat.color[2].clamp(0.0, 1.0);
    let metallic = mat.metallic.clamp(0.0, 1.0);
    let rough = mat.roughness.clamp(0.04, 1.0);

    // Gradiente radial simulando luz direccional superior-izquierda + ambiente
    let steps = 22;
    let ambient = 0.24 + 0.14 * (1.0 - metallic);
    for i in 0..steps {
        let t = 1.0 - (i as f32) / (steps as f32);
        let lit = ambient + (1.0 - ambient) * (1.0 - t).powf(0.85);
        let off = Pos2::new(
            center.x - r * 0.30 * (1.0 - t),
            center.y - r * 0.32 * (1.0 - t),
        );
        let sky_tint = metallic * 0.22 * (1.0 - t);
        let rr = ((br * lit + sky_tint * 0.65).clamp(0.0, 1.0) * 255.0) as u8;
        let gg = ((bg * lit + sky_tint * 0.78).clamp(0.0, 1.0) * 255.0) as u8;
        let bb_c = ((bb * lit + sky_tint * 1.0).clamp(0.0, 1.0) * 255.0) as u8;
        painter.circle_filled(off, r * t, Color32::from_rgb(rr, gg, bb_c));
    }

    // Especular GGX aproximado según roughness y metallic
    let spec_pos = Pos2::new(center.x - r * 0.34, center.y - r * 0.36);
    let spec_radius = r * (0.10 + rough * 0.44);
    let spec_strength = ((1.0 - rough * 0.78) * (0.55 + metallic * 0.45)).clamp(0.05, 1.0);
    let sr = (1.0 * (1.0 - metallic) + br * metallic).clamp(0.0, 1.0);
    let sg = (1.0 * (1.0 - metallic) + bg * metallic).clamp(0.0, 1.0);
    let sb = (1.0 * (1.0 - metallic) + bb * metallic).clamp(0.0, 1.0);
    for layer in 0..4 {
        let lt = 1.0 - (layer as f32) * 0.22;
        let alpha = (spec_strength * (0.18 + 0.20 * (1.0 - lt)) * 255.0) as u8;
        painter.circle_filled(
            spec_pos,
            spec_radius * lt,
            Color32::from_rgba_unmultiplied(
                (sr * 255.0) as u8,
                (sg * 255.0) as u8,
                (sb * 255.0) as u8,
                alpha,
            ),
        );
    }

    // Rim Fresnel sutil en el contorno
    painter.circle_stroke(
        center,
        r,
        Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(210, 224, 250, 58)),
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::scene::SceneObject;

    #[test]
    fn all_five_theme_packs_apply_cleanly() {
        let mut doc = SceneDocument::showcase();
        assert_eq!(THEME_PACKS.len(), 5);
        for pack in THEME_PACKS {
            assert!(apply_material_theme_pack(&mut doc, pack.id));
            assert!(doc.materials.len() >= 12);
            for m in &doc.materials {
                m.validate().expect("material pack must be valid");
            }
        }
    }

    #[test]
    fn prune_unused_materials_remaps_indices() {
        let mut doc = SceneDocument::example();
        let mut obj = SceneObject::new("GoldBox", "box", [0.0, 1.0, 0.0], [1.0, 1.0, 1.0]);
        obj.material = Some(9);
        doc.objects.push(obj);
        let before = doc.materials.len();
        let removed = prune_unused_materials(&mut doc);
        assert!(removed > 0);
        assert_eq!(doc.materials.len(), before - removed);
        let gold_obj = doc.objects.iter().find(|o| o.name == "GoldBox").unwrap();
        let idx = gold_obj.effective_material();
        assert!(idx < doc.materials.len());
        assert_eq!(doc.materials[idx].name, "latón");
    }
}
