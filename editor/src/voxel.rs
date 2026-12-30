//! Constructor Voxel 3D (`B`) para `arco-editor` v2.5:
//! coloca bloques, suelos 3×3, pilares y muros pegados exactamente a la cara
//! apuntada con vista previa fantasma 3D y prevención de duplicados.

use crate::scene::{SceneDocument, SceneObject};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum VoxelBrush {
    Single,
    Floor3x3,
    Pillar3,
    Wall3x2,
    Erase,
}

impl VoxelBrush {
    pub const ALL: &'static [VoxelBrush] = &[
        VoxelBrush::Single,
        VoxelBrush::Floor3x3,
        VoxelBrush::Pillar3,
        VoxelBrush::Wall3x2,
        VoxelBrush::Erase,
    ];

    pub fn label(self) -> &'static str {
        match self {
            VoxelBrush::Single => "1×1",
            VoxelBrush::Floor3x3 => "3×3",
            VoxelBrush::Pillar3 => "Pilar ×3",
            VoxelBrush::Wall3x2 => "Muro 3×2",
            VoxelBrush::Erase => "Borrar",
        }
    }
}

#[derive(Clone, Debug)]
pub struct VoxelState {
    pub active: bool,
    pub brush: VoxelBrush,
    pub size: f32,
    pub material_idx: usize,
    pub surface: u8,
    pub hover_cell: Option<(Vec3, Vec3)>,
}

impl Default for VoxelState {
    fn default() -> Self {
        Self {
            active: false,
            brush: VoxelBrush::Single,
            size: 1.0,
            material_idx: 0,
            surface: 0,
            hover_cell: None,
        }
    }
}

/// Ajusta el centro del nuevo bloque sobre la cara golpeada por el rayo.
pub fn snap_voxel_placement(hit: Vec3, normal: Vec3, step: f32) -> Vec3 {
    let s = step.clamp(0.25, 4.0);
    let n = if normal.length_squared() > 0.01 {
        normal.normalize()
    } else {
        Vec3::Y
    };
    let p = hit + n * (s * 0.5);
    Vec3::new(
        (p.x / s).round() * s,
        (p.y / s).round() * s,
        (p.z / s).round() * s,
    )
}

/// Devuelve `(offset_local, size_vec)` de la caja de vista previa para cada pincel.
pub fn preview_box_dims(brush: VoxelBrush, step: f32) -> (Vec3, Vec3) {
    let s = step.clamp(0.25, 4.0);
    match brush {
        VoxelBrush::Single | VoxelBrush::Erase => (Vec3::ZERO, Vec3::splat(s)),
        VoxelBrush::Floor3x3 => (Vec3::ZERO, Vec3::new(s * 3.0, s, s * 3.0)),
        VoxelBrush::Pillar3 => (Vec3::new(0.0, s, 0.0), Vec3::new(s, s * 3.0, s)),
        VoxelBrush::Wall3x2 => (Vec3::new(0.0, s * 0.5, 0.0), Vec3::new(s * 3.0, s * 2.0, s)),
    }
}

fn cell_occupied(doc: &SceneDocument, center: Vec3, step: f32) -> bool {
    let tol = (step * 0.42).max(0.15) as f64;
    doc.objects.iter().any(|o| {
        (o.center[0] - center.x as f64).abs() < tol
            && (o.center[1] - center.y as f64).abs() < tol
            && (o.center[2] - center.z as f64).abs() < tol
    })
}

/// Coloca bloques voxel en `cell_center` evitando celdas duplicadas.
pub fn apply_voxel_place(doc: &mut SceneDocument, cell_center: Vec3, state: &VoxelState) -> Vec<usize> {
    if state.brush == VoxelBrush::Erase {
        return Vec::new();
    }
    let s = state.size.clamp(0.25, 4.0);
    let offsets: Vec<Vec3> = match state.brush {
        VoxelBrush::Single => vec![Vec3::ZERO],
        VoxelBrush::Floor3x3 => {
            let mut v = Vec::with_capacity(9);
            for ix in -1..=1 {
                for iz in -1..=1 {
                    v.push(Vec3::new(ix as f32 * s, 0.0, iz as f32 * s));
                }
            }
            v
        }
        VoxelBrush::Pillar3 => vec![Vec3::ZERO, Vec3::new(0.0, s, 0.0), Vec3::new(0.0, s * 2.0, 0.0)],
        VoxelBrush::Wall3x2 => {
            let mut v = Vec::with_capacity(6);
            for iy in 0..=1 {
                for ix in -1..=1 {
                    v.push(Vec3::new(ix as f32 * s, iy as f32 * s, 0.0));
                }
            }
            v
        }
        VoxelBrush::Erase => Vec::new(),
    };

    let mat = state.material_idx.min(doc.materials.len().saturating_sub(1));
    let mut created = Vec::new();
    for off in offsets {
        if doc.objects.len() >= 4000 {
            break;
        }
        let c = cell_center + off;
        if cell_occupied(doc, c, s) {
            continue;
        }
        let name = doc.unique_name("Vox_");
        let mut o = SceneObject::new(
            name,
            "box",
            [c.x as f64, c.y as f64, c.z as f64],
            [s as f64, s as f64, s as f64],
        );
        o.material = Some(mat);
        o.surface = state.surface.min(5);
        o.group = "Voxel".into();
        created.push(doc.objects.len());
        doc.objects.push(o);
    }
    created
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn snap_voxel_places_flush_on_surface_faces() {
        let p_top = snap_voxel_placement(Vec3::new(0.1, 0.5, -0.2), Vec3::Y, 1.0);
        assert!((p_top.y - 1.0).abs() < 1e-4);
        let p_side = snap_voxel_placement(Vec3::new(1.5, 1.1, 0.0), Vec3::X, 1.0);
        assert!((p_side.x - 2.0).abs() < 1e-4);
    }

    #[test]
    fn voxel_brushes_create_valid_blocks_without_duplicates() {
        let mut doc = SceneDocument::example();
        let st = VoxelState {
            active: true,
            brush: VoxelBrush::Floor3x3,
            size: 1.0,
            material_idx: 2,
            surface: 1,
            hover_cell: None,
        };
        let c1 = apply_voxel_place(&mut doc, Vec3::new(10.0, 2.0, 10.0), &st);
        assert_eq!(c1.len(), 9);
        let c2 = apply_voxel_place(&mut doc, Vec3::new(10.0, 2.0, 10.0), &st);
        assert_eq!(c2.len(), 0);
        assert!(doc.validate().is_ok());
    }
}
