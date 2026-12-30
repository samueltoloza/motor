//! Pinceles 3D interactivos para `arco-editor` v0.5:
//! pintar materiales PBR, pintar superficies físicas y dispersar props/entidades
//! con espaciado mínimo y PRNG determinista `xorshift64`.

use crate::scene::{GameplayEntity, SceneDocument, SceneObject};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BrushMode {
    None,
    MaterialPaint,
    SurfacePaint,
    Scatter,
}

impl BrushMode {
    pub fn label(self) -> &'static str {
        match self {
            BrushMode::None => "Normal",
            BrushMode::MaterialPaint => "Pintar Material",
            BrushMode::SurfacePaint => "Pintar Física",
            BrushMode::Scatter => "Dispersar",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ScatterKind {
    Tree,
    Rock,
    Pillar,
    Coin,
}

impl ScatterKind {
    pub const ALL: &'static [ScatterKind] = &[
        ScatterKind::Tree,
        ScatterKind::Rock,
        ScatterKind::Pillar,
        ScatterKind::Coin,
    ];

    pub fn label(self) -> &'static str {
        match self {
            ScatterKind::Tree => "Árbol",
            ScatterKind::Rock => "Roca",
            ScatterKind::Pillar => "Pilar",
            ScatterKind::Coin => "Moneda",
        }
    }
}

pub struct BrushState {
    pub mode: BrushMode,
    pub material_slot: usize,
    pub surface_id: u8,
    pub surface_param: u16,
    pub scatter_kind: ScatterKind,
    pub scatter_spacing: f32,
    pub scatter_jitter: f32,
    pub seed: u64,
    pub last_scatter_pos: Option<Vec3>,
    pub stroke_snapshotted: bool,
}

impl Default for BrushState {
    fn default() -> Self {
        Self {
            mode: BrushMode::None,
            material_slot: 0,
            surface_id: 2,
            surface_param: 12,
            scatter_kind: ScatterKind::Tree,
            scatter_spacing: 2.6,
            scatter_jitter: 0.22,
            seed: 0xA4C0_2026_0505_u64,
            last_scatter_pos: None,
            stroke_snapshotted: false,
        }
    }
}

impl BrushState {
    pub fn reset_stroke(&mut self) {
        self.stroke_snapshotted = false;
        self.last_scatter_pos = None;
    }

    fn next_unit(&mut self) -> f64 {
        let mut x = self.seed.max(1);
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.seed = x;
        ((x >> 11) as f64) / ((1u64 << 53) as f64)
    }

    fn next_scale(&mut self) -> f64 {
        let j = self.scatter_jitter.clamp(0.0, 0.7) as f64;
        1.0 + (self.next_unit() * 2.0 - 1.0) * j
    }

    /// Siembra una instancia sobre `hit` respetando `scatter_spacing`.
    /// Devuelve el número de objetos/entidades añadidos.
    pub fn scatter_at(&mut self, doc: &mut SceneDocument, hit: Vec3) -> usize {
        if let Some(prev) = self.last_scatter_pos {
            if prev.distance(hit) < self.scatter_spacing.max(0.4) {
                return 0;
            }
        }
        self.last_scatter_pos = Some(hit);

        let yaw = self.next_unit() * 360.0;
        let sc = self.next_scale();
        let mat_len = doc.materials.len().max(1);
        let [hx, hy, hz] = [hit.x as f64, hit.y as f64, hit.z as f64];

        match self.scatter_kind {
            ScatterKind::Tree => {
                let trunk_h = 2.2 * sc;
                let trunk_d = 0.52 * sc;
                let mut trunk = SceneObject::new(
                    doc.unique_name("Tronco"),
                    "column",
                    [hx, hy + trunk_h * 0.5, hz],
                    [trunk_d, trunk_h, trunk_d],
                );
                trunk.material = Some(6.min(mat_len - 1));
                trunk.rotation = [0.0, yaw, 0.0];
                trunk.group = "Bosque".into();

                let crown_h = 3.1 * sc;
                let crown_d = 2.6 * sc;
                let mut crown = SceneObject::new(
                    doc.unique_name("Copa"),
                    "cone",
                    [hx, hy + trunk_h + crown_h * 0.36, hz],
                    [crown_d, crown_h, crown_d],
                );
                crown.material = Some(5.min(mat_len - 1));
                crown.collider = false;
                crown.rotation = [0.0, yaw, 0.0];
                crown.group = "Bosque".into();

                doc.objects.push(trunk);
                doc.objects.push(crown);
                2
            }
            ScatterKind::Rock => {
                let sx = (1.1 + self.next_unit() * 0.9) * sc;
                let sy = (0.65 + self.next_unit() * 0.65) * sc;
                let sz = (1.0 + self.next_unit() * 0.9) * sc;
                let rx = (self.next_unit() - 0.5) * 28.0;
                let rz = (self.next_unit() - 0.5) * 28.0;
                let mut rock = SceneObject::new(
                    doc.unique_name("Roca"),
                    "sphere",
                    [hx, hy + sy * 0.38, hz],
                    [sx, sy, sz],
                );
                rock.material = Some(3.min(mat_len - 1));
                rock.rotation = [rx, yaw, rz];
                rock.group = "Rocas".into();
                doc.objects.push(rock);
                1
            }
            ScatterKind::Pillar => {
                let h = 3.2 * sc;
                let d = 0.95 * sc;
                let mut p = SceneObject::new(
                    doc.unique_name("Columna"),
                    "column",
                    [hx, hy + h * 0.5, hz],
                    [d, h, d],
                );
                p.material = Some(11.min(mat_len - 1));
                p.rotation = [0.0, yaw, 0.0];
                p.group = "Arquitectura".into();
                doc.objects.push(p);
                1
            }
            ScatterKind::Coin => {
                let name = doc.unique_entity_name("Moneda");
                doc.entities.push(GameplayEntity {
                    name,
                    kind: "coin".into(),
                    position: [hx, hy + 1.15, hz],
                    radius: 0.85,
                    target: [hx, hy + 1.15, hz],
                });
                1
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scatter_respects_spacing_and_produces_valid_scene() {
        let mut doc = SceneDocument::example();
        let mut brush = BrushState {
            mode: BrushMode::Scatter,
            scatter_spacing: 2.5,
            scatter_jitter: 0.25,
            ..Default::default()
        };

        brush.scatter_kind = ScatterKind::Tree;
        assert_eq!(brush.scatter_at(&mut doc, Vec3::ZERO), 2);
        // Demasiado cerca del punto anterior -> rechazado
        assert_eq!(brush.scatter_at(&mut doc, Vec3::new(0.8, 0.0, 0.5)), 0);
        // Lejos -> permitido
        brush.scatter_kind = ScatterKind::Rock;
        assert_eq!(brush.scatter_at(&mut doc, Vec3::new(4.0, 0.0, 0.0)), 1);
        brush.scatter_kind = ScatterKind::Pillar;
        assert_eq!(brush.scatter_at(&mut doc, Vec3::new(8.0, 0.0, 0.0)), 1);
        brush.scatter_kind = ScatterKind::Coin;
        assert_eq!(brush.scatter_at(&mut doc, Vec3::new(12.0, 0.0, 0.0)), 1);

        doc.validate().unwrap();
    }
}
