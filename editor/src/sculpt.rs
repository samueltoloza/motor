//! Esculpido 3D de terreno en tiempo real para `arco-editor` v1.0:
//! genera mallas esculpibles de bloques y aplica pinceles gaussianos
//! (`Elevar`, `Hundir`, `Suavizar`, `Aplanar`, `Pintar Bioma`).

use crate::scene::{SceneDocument, SceneObject};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SculptTool {
    None,
    Raise,
    Lower,
    Smooth,
    Flatten,
    BiomePaint,
}

impl SculptTool {
    pub const ALL: &'static [SculptTool] = &[
        SculptTool::None,
        SculptTool::Raise,
        SculptTool::Lower,
        SculptTool::Smooth,
        SculptTool::Flatten,
        SculptTool::BiomePaint,
    ];

    pub fn label(self) -> &'static str {
        match self {
            SculptTool::None => "Off",
            SculptTool::Raise => "Elevar",
            SculptTool::Lower => "Hundir",
            SculptTool::Smooth => "Suavizar",
            SculptTool::Flatten => "Aplanar",
            SculptTool::BiomePaint => "Bioma",
        }
    }
}

pub struct SculptState {
    pub tool: SculptTool,
    pub radius: f32,
    pub strength: f32,
    pub target_height: f32,
    pub stroke_snapshotted: bool,
}

impl Default for SculptState {
    fn default() -> Self {
        Self {
            tool: SculptTool::None,
            radius: 5.0,
            strength: 0.45,
            target_height: 2.5,
            stroke_snapshotted: false,
        }
    }
}

impl SculptState {
    pub fn reset_stroke(&mut self) {
        self.stroke_snapshotted = false;
    }
}

/// Crea una cuadrícula uniforme de columnas de terreno listas para esculpir.
pub fn create_sculpt_grid(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    cols: usize,
    rows: usize,
    cell: f64,
    base_h: f64,
) -> usize {
    let cols = cols.clamp(4, 20);
    let rows = rows.clamp(4, 20);
    let cs = cell.clamp(1.0, 6.0);
    let h = base_h.clamp(0.4, 12.0);
    let cx = (cols as f64 - 1.0) * 0.5;
    let cz = (rows as f64 - 1.0) * 0.5;
    let grass_mat = 2.min(doc.materials.len().saturating_sub(1));
    let mut added = 0usize;

    for r in 0..rows {
        for c in 0..cols {
            let x = origin[0] + (c as f64 - cx) * cs;
            let z = origin[2] + (r as f64 - cz) * cs;
            let mut o = SceneObject::new(
                doc.unique_name("SueloEsc"),
                "box",
                [x, origin[1] + h * 0.5, z],
                [cs, h, cs],
            );
            o.material = Some(grass_mat);
            o.surface = 1;
            o.collider = true;
            o.group = "TerrenoEsculpido".into();
            doc.objects.push(o);
            added += 1;
        }
    }
    added
}

/// Aplica el pincel de esculpido actual alrededor de `hit`. Devuelve bloques modificados.
pub fn apply_sculpt_brush(doc: &mut SceneDocument, state: &SculptState, hit: Vec3) -> usize {
    if state.tool == SculptTool::None {
        return 0;
    }
    let rad = state.radius.max(0.8) as f64;
    let strength = state.strength.clamp(0.05, 2.0) as f64;
    let hx = hit.x as f64;
    let hz = hit.z as f64;
    let mat_len = doc.materials.len().max(1);

    // Recoger candidatos dentro del radio en XZ
    let mut targets: Vec<(usize, f64, f64)> = Vec::new();
    for (i, o) in doc.objects.iter().enumerate() {
        if o.kind != "box" || !o.collider || o.mover.is_some() {
            continue;
        }
        // Priorizar bloques de terreno esculpido/generado o cualquier bloque vertical tipo columna
        let is_terrain = o.group == "TerrenoEsculpido" || o.group == "TerrenoGen";
        if !is_terrain && (o.size[0] > 12.0 || o.size[2] > 12.0) {
            continue;
        }
        let d = (o.center[0] - hx).hypot(o.center[2] - hz);
        if d <= rad {
            let norm = d / rad;
            let w = (-norm * norm * 2.4).exp();
            let top_y = o.center[1] + o.size[1] * 0.5;
            targets.push((i, w, top_y));
        }
    }
    if targets.is_empty() {
        return 0;
    }

    let avg_top = targets.iter().map(|&(_, _, y)| y).sum::<f64>() / (targets.len() as f64);
    let mut modified = 0usize;

    for (idx, w, top_y) in targets {
        let Some(o) = doc.objects.get_mut(idx) else {
            continue;
        };
        let min_y = o.center[1] - o.size[1] * 0.5;
        match state.tool {
            SculptTool::Raise => {
                let new_h = (o.size[1] + strength * 0.55 * w).clamp(0.3, 40.0);
                o.size[1] = new_h;
                o.center[1] = min_y + new_h * 0.5;
                modified += 1;
            }
            SculptTool::Lower => {
                let new_h = (o.size[1] - strength * 0.55 * w).clamp(0.3, 40.0);
                o.size[1] = new_h;
                o.center[1] = min_y + new_h * 0.5;
                modified += 1;
            }
            SculptTool::Smooth => {
                let new_top = top_y + (avg_top - top_y) * (strength * 0.45 * w).clamp(0.0, 1.0);
                let new_h = (new_top - min_y).clamp(0.3, 40.0);
                o.size[1] = new_h;
                o.center[1] = min_y + new_h * 0.5;
                modified += 1;
            }
            SculptTool::Flatten => {
                let goal_top = state.target_height as f64;
                let new_top = top_y + (goal_top - top_y) * (strength * 0.55 * w).clamp(0.0, 1.0);
                let new_h = (new_top - min_y).clamp(0.3, 40.0);
                o.size[1] = new_h;
                o.center[1] = min_y + new_h * 0.5;
                modified += 1;
            }
            SculptTool::BiomePaint => {
                let h = o.size[1];
                let (mat, surf) = if h >= 5.0 {
                    (7.min(mat_len - 1), 2u8) // cima nevada / hielo
                } else if h >= 2.6 {
                    (3.min(mat_len - 1), 0u8) // roca
                } else if h <= 0.8 {
                    (8.min(mat_len - 1), 3u8) // lodo / orilla
                } else {
                    (2.min(mat_len - 1), 1u8) // pradera / hierba
                };
                if o.material != Some(mat) || o.surface != surf {
                    o.material = Some(mat);
                    o.surface = surf;
                    modified += 1;
                }
            }
            SculptTool::None => {}
        }
    }
    modified
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sculpt_grid_and_all_tools_produce_valid_scene() {
        let mut doc = SceneDocument::example();
        let added = create_sculpt_grid(&mut doc, [0.0, 0.0, 0.0], 6, 6, 2.0, 1.5);
        assert_eq!(added, 36);

        let mut st = SculptState {
            radius: 4.5,
            strength: 1.0,
            target_height: 3.0,
            ..Default::default()
        };
        for &tool in &[
            SculptTool::Raise,
            SculptTool::Lower,
            SculptTool::Smooth,
            SculptTool::Flatten,
            SculptTool::BiomePaint,
        ] {
            st.tool = tool;
            assert!(apply_sculpt_brush(&mut doc, &st, Vec3::ZERO) > 0);
        }
        doc.validate().unwrap();
    }
}
