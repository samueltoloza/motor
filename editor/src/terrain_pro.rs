//! Generador de Terreno Pro FBM (`terrain_pro`) para `arco-editor` v4.0:
//! 4 estilos de relieve (*Isla, Cordillera, Mesetas, Archipiélago*), erosión térmica
//! por suavizado iterativo y excavador automático de ríos/senderos entre Inicio y Meta.

use crate::scene::{SceneDocument, SceneObject};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TerrainStyle {
    Island,
    MountainRange,
    Mesas,
    Archipelago,
}

impl TerrainStyle {
    pub const ALL: &'static [TerrainStyle] = &[
        TerrainStyle::Island,
        TerrainStyle::MountainRange,
        TerrainStyle::Mesas,
        TerrainStyle::Archipelago,
    ];

    pub fn label(self) -> &'static str {
        match self {
            TerrainStyle::Island => "Isla",
            TerrainStyle::MountainRange => "Cordillera",
            TerrainStyle::Mesas => "Mesetas",
            TerrainStyle::Archipelago => "Archipiélago",
        }
    }
}

#[derive(Clone, Debug)]
pub struct TerrainProConfig {
    pub style: TerrainStyle,
    pub cols: usize,
    pub rows: usize,
    pub tile_size: f64,
    pub max_height: f64,
    pub frequency: f64,
    pub octaves: usize,
    pub seed: u64,
}

impl Default for TerrainProConfig {
    fn default() -> Self {
        Self {
            style: TerrainStyle::Island,
            cols: 12,
            rows: 12,
            tile_size: 2.4,
            max_height: 7.5,
            frequency: 0.22,
            octaves: 4,
            seed: 42,
        }
    }
}

#[inline]
fn hash2(ix: i32, iz: i32, seed: u64) -> f64 {
    let mut h = (ix as u64).wrapping_mul(374_761_393)
        ^ (iz as u64).wrapping_mul(668_265_263)
        ^ seed.wrapping_mul(1_442_695_040_888_963_407);
    h = (h ^ (h >> 13)).wrapping_mul(1_274_126_177);
    ((h ^ (h >> 16)) & 0x00FF_FFFF) as f64 / (0x0100_0000 as f64)
}

fn value_noise(x: f64, z: f64, seed: u64) -> f64 {
    let ix = x.floor() as i32;
    let iz = z.floor() as i32;
    let fx = x - ix as f64;
    let fz = z - iz as f64;
    let sx = fx * fx * (3.0 - 2.0 * fx);
    let sz = fz * fz * (3.0 - 2.0 * fz);
    let a = hash2(ix, iz, seed);
    let b = hash2(ix + 1, iz, seed);
    let c = hash2(ix, iz + 1, seed);
    let d = hash2(ix + 1, iz + 1, seed);
    (a + (b - a) * sx) + ((c + (d - c) * sx) - (a + (b - a) * sx)) * sz
}

fn fbm(x: f64, z: f64, octaves: usize, seed: u64) -> f64 {
    let mut sum = 0.0;
    let mut amp = 0.5;
    let mut freq = 1.0;
    let mut norm = 0.0;
    for i in 0..octaves.clamp(1, 6) {
        sum += amp * value_noise(x * freq, z * freq, seed.wrapping_add(i as u64 * 97));
        norm += amp;
        amp *= 0.5;
        freq *= 2.03;
    }
    if norm > 0.0 { sum / norm } else { 0.5 }
}

pub fn generate_fbm_terrain(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    cfg: &TerrainProConfig,
) -> usize {
    let cols = cfg.cols.clamp(4, 20);
    let rows = cfg.rows.clamp(4, 20);
    let ts = cfg.tile_size.clamp(1.2, 6.0);
    let mh = cfg.max_height.clamp(1.5, 22.0);
    let freq = cfg.frequency.clamp(0.05, 0.8);
    let half_w = (cols as f64 - 1.0) * 0.5;
    let half_d = (rows as f64 - 1.0) * 0.5;
    let mat_len = doc.materials.len();
    let pick = |slot: usize| Some(slot.min(mat_len.saturating_sub(1)));
    let mut created = 0usize;

    for r in 0..rows {
        for c in 0..cols {
            if doc.objects.len() >= 4000 {
                return created;
            }
            let nx = (c as f64 - half_w) / half_w.max(1.0);
            let nz = (r as f64 - half_d) / half_d.max(1.0);
            let dist = (nx * nx + nz * nz).sqrt().min(1.4);
            let n = fbm(c as f64 * freq, r as f64 * freq, cfg.octaves, cfg.seed);

            let h_norm = match cfg.style {
                TerrainStyle::Island => (n * 1.15 * (1.0 - dist * 0.72)).clamp(0.08, 1.0),
                TerrainStyle::MountainRange => {
                    let ridge = 1.0 - (nx.abs() * 0.85).min(1.0);
                    (n * 0.75 + ridge * 0.45).clamp(0.10, 1.0)
                }
                TerrainStyle::Mesas => {
                    let q = (n * 4.0).round() / 4.0;
                    q.clamp(0.15, 1.0)
                }
                TerrainStyle::Archipelago => {
                    let raw = n - dist * 0.35;
                    if raw < 0.24 { 0.06 } else { (raw * 1.25).clamp(0.14, 1.0) }
                }
            };
            let h = (h_norm * mh).max(0.5);
            let x = origin[0] + (c as f64 - half_w) * ts;
            let z = origin[2] + (r as f64 - half_d) * ts;
            let (mat, surf) = if h_norm >= 0.78 {
                (pick(7), 2)
            } else if h_norm >= 0.56 {
                (pick(3), 0)
            } else if h_norm >= 0.22 {
                (pick(2), 1)
            } else {
                (pick(8), 3)
            };
            let mut tile = SceneObject::new(
                doc.unique_name("TPro_"),
                "box",
                [x, origin[1] + h * 0.5 - 0.5, z],
                [ts + 0.04, h, ts + 0.04],
            );
            tile.material = mat;
            tile.surface = surf;
            tile.group = "TerrenoPro".into();
            doc.objects.push(tile);
            created += 1;
        }
    }
    created
}

/// Erosión térmica / suavizado: promedia la altura de cada celda de terreno con sus vecinas cercanas.
pub fn apply_thermal_erosion(doc: &mut SceneDocument, iterations: usize) -> usize {
    let idxs: Vec<usize> = doc
        .objects
        .iter()
        .enumerate()
        .filter(|(_, o)| o.group == "TerrenoPro" || o.group == "Terreno")
        .map(|(i, _)| i)
        .collect();
    if idxs.len() < 4 {
        return 0;
    }
    let iters = iterations.clamp(1, 5);
    for _ in 0..iters {
        let snapshot: Vec<(f64, f64, f64)> = idxs
            .iter()
            .map(|&i| (doc.objects[i].center[0], doc.objects[i].center[2], doc.objects[i].size[1]))
            .collect();
        for (a_pos, &idx) in idxs.iter().enumerate() {
            let (ax, az, ah) = snapshot[a_pos];
            let mut sum = ah * 2.0;
            let mut wt = 2.0;
            for &(bx, bz, bh) in &snapshot {
                let d2 = (ax - bx).powi(2) + (az - bz).powi(2);
                if d2 > 0.01 && d2 <= 14.0 {
                    sum += bh;
                    wt += 1.0;
                }
            }
            let new_h = (sum / wt).max(0.4);
            let o = &mut doc.objects[idx];
            let bottom = o.center[1] - o.size[1] * 0.5;
            o.size[1] = new_h;
            o.center[1] = bottom + new_h * 0.5;
        }
    }
    idxs.len()
}

/// Excava un río (`is_river = true`) o nivela un sendero entre `spawn` y `goal`.
pub fn carve_river_or_path(
    doc: &mut SceneDocument,
    is_river: bool,
    width: f64,
    water_level: f64,
) -> usize {
    let sp = doc.gameplay.spawn;
    let gp = doc.gameplay.goal;
    let dx = gp[0] - sp[0];
    let dz = gp[2] - sp[2];
    let len2 = (dx * dx + dz * dz).max(1.0);
    let len = len2.sqrt();
    let w = width.clamp(1.2, 10.0);
    let mat_len = doc.materials.len();
    let mut touched = 0usize;

    for o in &mut doc.objects {
        if !o.collider {
            continue;
        }
        let px = o.center[0] - sp[0];
        let pz = o.center[2] - sp[2];
        let t = ((px * dx + pz * dz) / len2).clamp(0.0, 1.0);
        let sway = (t * std::f64::consts::TAU).sin() * (len * 0.08);
        let cx = sp[0] + dx * t - (dz / len) * sway;
        let cz = sp[2] + dz * t + (dx / len) * sway;
        let d = ((o.center[0] - cx).powi(2) + (o.center[2] - cz).powi(2)).sqrt();
        if d <= w {
            let bottom = o.center[1] - o.size[1] * 0.5;
            if is_river {
                let target_top = water_level - 0.35;
                let new_h = (target_top - bottom).max(0.35);
                o.size[1] = new_h;
                o.center[1] = bottom + new_h * 0.5;
                o.material = Some(7.min(mat_len.saturating_sub(1)));
                o.surface = 3;
            } else {
                let target_top = sp[1] + (gp[1] - sp[1]) * t - 0.5;
                let new_h = (target_top - bottom).max(0.45);
                o.size[1] = new_h;
                o.center[1] = bottom + new_h * 0.5;
                o.material = Some(11.min(mat_len.saturating_sub(1)));
                o.surface = 0;
            }
            touched += 1;
        }
    }
    touched
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fbm_terrain_erosion_and_carve_produce_valid_scene() {
        let mut doc = SceneDocument::example();
        let cfg = TerrainProConfig {
            style: TerrainStyle::Island,
            cols: 6,
            rows: 6,
            ..Default::default()
        };
        assert_eq!(generate_fbm_terrain(&mut doc, [0.0, 0.0, -4.0], &cfg), 36);
        assert!(apply_thermal_erosion(&mut doc, 2) >= 36);
        let _ = carve_river_or_path(&mut doc, false, 3.0, -0.3);
        let _ = carve_river_or_path(&mut doc, true, 2.2, -0.2);
        assert!(doc.validate().is_ok());
    }
}
