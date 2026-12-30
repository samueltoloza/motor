//! Terreno continuo real con mapa de alturas (*Heightmap*) y mezcla PBR de 4 canales
//! (*Splatting*: Hierba, Roca, Arena, Nieve), esculpible con brochas suaves, erosión térmica
//! y horneado opcional de colisionadores compatibles con el motor Python.

use crate::mesh::GpuVertex;
use crate::scene::{SceneDocument, SceneObject};
use glam::Vec3;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HeightmapBrush {
    Raise,
    Lower,
    Smooth,
    Flatten,
    PaintGrass,
    PaintRock,
    PaintSand,
    PaintSnow,
}

impl HeightmapBrush {
    pub const ALL: &'static [HeightmapBrush] = &[
        HeightmapBrush::Raise,
        HeightmapBrush::Lower,
        HeightmapBrush::Smooth,
        HeightmapBrush::Flatten,
        HeightmapBrush::PaintGrass,
        HeightmapBrush::PaintRock,
        HeightmapBrush::PaintSand,
        HeightmapBrush::PaintSnow,
    ];

    pub fn label(self) -> &'static str {
        match self {
            HeightmapBrush::Raise => "Elevar",
            HeightmapBrush::Lower => "Hundir",
            HeightmapBrush::Smooth => "Suavizar",
            HeightmapBrush::Flatten => "Aplanar",
            HeightmapBrush::PaintGrass => "Hierba",
            HeightmapBrush::PaintRock => "Roca",
            HeightmapBrush::PaintSand => "Arena",
            HeightmapBrush::PaintSnow => "Nieve",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct HeightmapTerrain {
    pub enabled: bool,
    pub grid_x: usize,
    pub grid_z: usize,
    pub world_size: [f32; 2],
    pub origin: [f32; 3],
    pub heights: Vec<f32>,
    /// Pesos normalizados `[Hierba, Roca, Arena, Nieve]` por vértice.
    pub splats: Vec<[f32; 4]>,
}

impl Default for HeightmapTerrain {
    fn default() -> Self {
        Self::new_flat(41, 41, [64.0, 64.0], [0.0, -0.4, -10.0])
    }
}

fn hash2(ix: i32, iz: i32, seed: u64) -> f32 {
    let mut h = seed
        .wrapping_add((ix as i64 as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15))
        .wrapping_add((iz as i64 as u64).wrapping_mul(0xBF58_476D_1CE4_E5B9));
    h = (h ^ (h >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    h = (h ^ (h >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    h ^= h >> 31;
    ((h >> 40) as f32) / ((1u64 << 24) as f32)
}

fn vnoise(x: f32, z: f32, seed: u64) -> f32 {
    let ix = x.floor() as i32;
    let iz = z.floor() as i32;
    let fx = x - ix as f32;
    let fz = z - iz as f32;
    let sx = fx * fx * (3.0 - 2.0 * fx);
    let sz = fz * fz * (3.0 - 2.0 * fz);
    let a = hash2(ix, iz, seed);
    let b = hash2(ix + 1, iz, seed);
    let c = hash2(ix, iz + 1, seed);
    let d = hash2(ix + 1, iz + 1, seed);
    let ab = a + (b - a) * sx;
    let cd = c + (d - c) * sx;
    ab + (cd - ab) * sz
}

fn fbm(x: f32, z: f32, seed: u64) -> f32 {
    let mut val = 0.0_f32;
    let mut amp = 0.5_f32;
    let mut freq = 1.0_f32;
    for oct in 0..4u64 {
        val += amp * vnoise(x * freq, z * freq, seed.wrapping_add(oct * 131));
        freq *= 2.03;
        amp *= 0.48;
    }
    val
}

fn normalize_splat(mut s: [f32; 4]) -> [f32; 4] {
    for v in &mut s {
        *v = v.max(0.0);
    }
    let sum = s[0] + s[1] + s[2] + s[3];
    if sum <= 1e-5 {
        [1.0, 0.0, 0.0, 0.0]
    } else {
        [s[0] / sum, s[1] / sum, s[2] / sum, s[3] / sum]
    }
}

impl HeightmapTerrain {
    pub fn new_flat(gx: usize, gz: usize, world_size: [f32; 2], origin: [f32; 3]) -> Self {
        let gx = gx.clamp(17, 65);
        let gz = gz.clamp(17, 65);
        let n = gx * gz;
        Self {
            enabled: false,
            grid_x: gx,
            grid_z: gz,
            world_size,
            origin,
            heights: vec![0.0; n],
            splats: vec![[1.0, 0.0, 0.0, 0.0]; n],
        }
    }

    pub fn ensure_buffers(&mut self) {
        self.grid_x = self.grid_x.clamp(17, 65);
        self.grid_z = self.grid_z.clamp(17, 65);
        let n = self.grid_x * self.grid_z;
        if self.heights.len() != n {
            self.heights.resize(n, 0.0);
        }
        if self.splats.len() != n {
            self.splats.resize(n, [1.0, 0.0, 0.0, 0.0]);
        }
    }

    pub fn idx(&self, ix: usize, iz: usize) -> usize {
        iz * self.grid_x + ix
    }

    pub fn vertex_pos(&self, ix: usize, iz: usize) -> Vec3 {
        let u = ix as f32 / (self.grid_x.max(2) - 1) as f32 - 0.5;
        let v = iz as f32 / (self.grid_z.max(2) - 1) as f32 - 0.5;
        let h = self.heights.get(self.idx(ix, iz)).copied().unwrap_or(0.0);
        Vec3::new(
            self.origin[0] + u * self.world_size[0],
            self.origin[1] + h,
            self.origin[2] + v * self.world_size[1],
        )
    }

    pub fn vertex_normal(&self, ix: usize, iz: usize) -> Vec3 {
        let lx = ix.saturating_sub(1);
        let rx = (ix + 1).min(self.grid_x - 1);
        let bz = iz.saturating_sub(1);
        let fz = (iz + 1).min(self.grid_z - 1);
        let dx = self.vertex_pos(rx, iz) - self.vertex_pos(lx, iz);
        let dz = self.vertex_pos(ix, fz) - self.vertex_pos(ix, bz);
        dz.cross(dx).normalize_or(Vec3::Y)
    }

    pub fn generate_preset(&mut self, preset: &str, seed: u64) {
        self.ensure_buffers();
        self.enabled = true;
        let (gx, gz) = (self.grid_x, self.grid_z);
        for iz in 0..gz {
            for ix in 0..gx {
                let u = ix as f32 / (gx - 1) as f32;
                let v = iz as f32 / (gz - 1) as f32;
                let du = u - 0.5;
                let dv = v - 0.5;
                let dist = (du * du + dv * dv).sqrt() * 2.0;
                let n = fbm(u * 4.5, v * 4.5, seed);
                let h = match preset {
                    "volcano" => {
                        let cone = (1.0 - dist * 1.05).max(0.0).powf(1.5) * 14.0;
                        let crater = if dist < 0.24 { (0.24 - dist) * 18.0 } else { 0.0 };
                        cone - crater + (n - 0.45) * 3.0
                    }
                    "canyon" => {
                        let river = (du * 6.5 + (v * 5.0).sin() * 0.7).abs();
                        let cliff = (river * 0.85).clamp(0.0, 1.0).powf(0.55) * 11.0;
                        cliff - 2.0 + (n - 0.5) * 2.6
                    }
                    "mesa" => {
                        let raw = n * 9.5;
                        (raw / 2.2).round() * 2.2 * (1.0 - (dist * 0.55).clamp(0.0, 0.7))
                    }
                    "flat" => 0.0,
                    _ => {
                        // "hills"
                        let ridge = (n - 0.35) * 10.5;
                        let basin = ((dist - 0.35).max(0.0) * 1.3).min(1.0);
                        ridge * (0.45 + 0.55 * basin)
                    }
                };
                let i = self.idx(ix, iz);
                self.heights[i] = h;
            }
        }
        self.auto_splat_by_slope_and_height();
    }

    pub fn auto_splat_by_slope_and_height(&mut self) {
        self.ensure_buffers();
        let (gx, gz) = (self.grid_x, self.grid_z);
        for iz in 0..gz {
            for ix in 0..gx {
                let i = self.idx(ix, iz);
                let h = self.heights[i];
                let ny = self.vertex_normal(ix, iz).y.clamp(0.0, 1.0);
                let slope = 1.0 - ny;
                let grass = ((ny - 0.62) * 3.2).clamp(0.0, 1.0) * (1.0 - ((h - 6.0) / 4.0).clamp(0.0, 1.0));
                let rock = (slope * 3.4).clamp(0.0, 1.0) + if h > 4.5 && h < 8.5 { 0.35 } else { 0.0 };
                let sand = if h < 0.8 { ((0.8 - h) * 0.9 + 0.25).clamp(0.0, 1.0) } else { 0.0 };
                let snow = ((h - 6.2) / 3.2).clamp(0.0, 1.0) * ny;
                self.splats[i] = normalize_splat([grass, rock, sand, snow]);
            }
        }
    }

    pub fn erode_thermal(&mut self, iterations: usize, talus: f32) {
        self.ensure_buffers();
        let (gx, gz) = (self.grid_x, self.grid_z);
        let mut next = self.heights.clone();
        for _ in 0..iterations.clamp(1, 20) {
            next.copy_from_slice(&self.heights);
            for iz in 1..(gz - 1) {
                for ix in 1..(gx - 1) {
                    let c = self.idx(ix, iz);
                    let hc = self.heights[c];
                    for (nx, nz) in [(ix - 1, iz), (ix + 1, iz), (ix, iz - 1), (ix, iz + 1)] {
                        let ni = self.idx(nx, nz);
                        let diff = hc - self.heights[ni];
                        if diff > talus {
                            let move_amt = (diff - talus) * 0.18;
                            next[c] -= move_amt;
                            next[ni] += move_amt;
                        }
                    }
                }
            }
            self.heights.copy_from_slice(&next);
        }
        self.auto_splat_by_slope_and_height();
    }

    pub fn apply_brush(
        &mut self,
        world_hit: Vec3,
        brush: HeightmapBrush,
        radius: f32,
        strength: f32,
        flatten_y: f32,
    ) {
        self.ensure_buffers();
        let r = radius.max(0.5);
        let r2 = r * r;
        let (gx, gz) = (self.grid_x, self.grid_z);
        let snapshot = if brush == HeightmapBrush::Smooth {
            Some(self.heights.clone())
        } else {
            None
        };
        for iz in 0..gz {
            for ix in 0..gx {
                let p = self.vertex_pos(ix, iz);
                let dx = p.x - world_hit.x;
                let dz = p.z - world_hit.z;
                let d2 = dx * dx + dz * dz;
                if d2 > r2 {
                    continue;
                }
                let t = 1.0 - (d2.sqrt() / r);
                let w = t * t * (3.0 - 2.0 * t); // smoothstep falloff
                let i = self.idx(ix, iz);
                match brush {
                    HeightmapBrush::Raise => self.heights[i] += strength * w * 0.55,
                    HeightmapBrush::Lower => self.heights[i] -= strength * w * 0.55,
                    HeightmapBrush::Flatten => {
                        let target_h = flatten_y - self.origin[1];
                        let k = (strength * w * 0.35).clamp(0.0, 1.0);
                        self.heights[i] = self.heights[i] + (target_h - self.heights[i]) * k;
                    }
                    HeightmapBrush::Smooth => {
                        if let Some(ref snap) = snapshot {
                            let mut sum = 0.0_f32;
                            let mut cnt = 0.0_f32;
                            for oz in iz.saturating_sub(1)..=(iz + 1).min(gz - 1) {
                                for ox in ix.saturating_sub(1)..=(ix + 1).min(gx - 1) {
                                    sum += snap[self.idx(ox, oz)];
                                    cnt += 1.0;
                                }
                            }
                            let avg = sum / cnt.max(1.0);
                            let k = (strength * w * 0.45).clamp(0.0, 1.0);
                            self.heights[i] = self.heights[i] + (avg - self.heights[i]) * k;
                        }
                    }
                    HeightmapBrush::PaintGrass
                    | HeightmapBrush::PaintRock
                    | HeightmapBrush::PaintSand
                    | HeightmapBrush::PaintSnow => {
                        let ch = match brush {
                            HeightmapBrush::PaintGrass => 0,
                            HeightmapBrush::PaintRock => 1,
                            HeightmapBrush::PaintSand => 2,
                            _ => 3,
                        };
                        let mut s = self.splats[i];
                        let k = (strength * w * 0.55).clamp(0.0, 1.0);
                        for c in 0..4 {
                            s[c] = if c == ch {
                                s[c] + (1.0 - s[c]) * k
                            } else {
                                s[c] * (1.0 - k)
                            };
                        }
                        self.splats[i] = normalize_splat(s);
                    }
                }
            }
        }
    }

    pub fn raycast_heightmap(&self, origin: Vec3, dir: Vec3) -> Option<Vec3> {
        if !self.enabled {
            return None;
        }
        let d = dir.normalize_or_zero();
        if d.length_squared() < 0.5 {
            return None;
        }
        let mut best_t = f32::INFINITY;
        let (gx, gz) = (self.grid_x, self.grid_z);
        for iz in 0..gz.saturating_sub(1) {
            for ix in 0..gx.saturating_sub(1) {
                let p00 = self.vertex_pos(ix, iz);
                let p10 = self.vertex_pos(ix + 1, iz);
                let p01 = self.vertex_pos(ix, iz + 1);
                let p11 = self.vertex_pos(ix + 1, iz + 1);
                for (a, b, c) in [(p00, p01, p10), (p10, p01, p11)] {
                    if let Some(t) = ray_tri(origin, d, a, b, c) {
                        if t < best_t {
                            best_t = t;
                        }
                    }
                }
            }
        }
        best_t.is_finite().then(|| origin + d * best_t)
    }

    pub fn append_heightmap_mesh(&self, verts: &mut Vec<GpuVertex>, indices: &mut Vec<u32>) -> (Vec3, Vec3) {
        if !self.enabled || self.grid_x < 2 || self.grid_z < 2 {
            return (Vec3::splat(f32::INFINITY), Vec3::splat(f32::NEG_INFINITY));
        }
        let base = verts.len() as u32;
        let (gx, gz) = (self.grid_x, self.grid_z);
        let c_grass = [0.22, 0.56, 0.20];
        let c_rock = [0.42, 0.40, 0.39];
        let c_sand = [0.82, 0.72, 0.46];
        let c_snow = [0.92, 0.95, 0.99];
        let mut min_b = Vec3::splat(f32::INFINITY);
        let mut max_b = Vec3::splat(f32::NEG_INFINITY);

        for iz in 0..gz {
            for ix in 0..gx {
                let p = self.vertex_pos(ix, iz);
                let n = self.vertex_normal(ix, iz);
                let s = self.splats.get(self.idx(ix, iz)).copied().unwrap_or([1.0, 0.0, 0.0, 0.0]);
                let rgb = [
                    c_grass[0] * s[0] + c_rock[0] * s[1] + c_sand[0] * s[2] + c_snow[0] * s[3],
                    c_grass[1] * s[0] + c_rock[1] * s[1] + c_sand[1] * s[2] + c_snow[1] * s[3],
                    c_grass[2] * s[0] + c_rock[2] * s[1] + c_sand[2] * s[2] + c_snow[2] * s[3],
                ];
                let rough = (0.86 * s[0] + 0.80 * s[1] + 0.92 * s[2] + 0.52 * s[3]).clamp(0.25, 1.0);
                min_b = min_b.min(p);
                max_b = max_b.max(p);
                verts.push(GpuVertex {
                    pos: p.to_array(),
                    normal: n.to_array(),
                    color: [rgb[0], rgb[1], rgb[2], 1.0],
                    params: [0.02, rough, 0.0, 1.0],
                    uv_tex: [p.x * 0.2, p.z * 0.2, 0.0, 0.0],
                });
            }
        }
        let stride = gx as u32;
        for iz in 0..(gz as u32 - 1) {
            for ix in 0..(gx as u32 - 1) {
                let i00 = base + iz * stride + ix;
                let i10 = base + iz * stride + ix + 1;
                let i01 = base + (iz + 1) * stride + ix;
                let i11 = base + (iz + 1) * stride + ix + 1;
                indices.extend_from_slice(&[i00, i01, i10, i10, i01, i11]);
            }
        }
        (min_b, max_b)
    }

    pub fn bake_colliders_to_scene(&self, doc: &mut SceneDocument, step: usize) -> usize {
        if !self.enabled {
            return 0;
        }
        let st = step.clamp(3, 12);
        let cell_w = self.world_size[0] / (self.grid_x - 1) as f32 * st as f32;
        let cell_d = self.world_size[1] / (self.grid_z - 1) as f32 * st as f32;
        let mut count = 0usize;
        let mut iz = 0;
        while iz + st <= self.grid_z {
            let mut ix = 0;
            while ix + st <= self.grid_x {
                let p = self.vertex_pos(ix + st / 2, iz + st / 2);
                let s = self.splats.get(self.idx(ix + st / 2, iz + st / 2)).copied().unwrap_or([1.0, 0.0, 0.0, 0.0]);
                let mat_id = if s[3] > 0.45 {
                    7
                } else if s[1] > 0.45 {
                    3
                } else if s[2] > 0.45 {
                    11
                } else {
                    2
                };
                let mut b = SceneObject::new(
                    doc.unique_name("TerrCol_"),
                    "box",
                    [p.x as f64, (p.y - 0.5) as f64, p.z as f64],
                    [cell_w as f64, 1.0, cell_d as f64],
                );
                b.material = Some(mat_id.min(doc.materials.len().saturating_sub(1)));
                b.surface = if s[0] > 0.4 { 1 } else if s[3] > 0.45 { 2 } else { 0 };
                b.group = "TerrenoHorneado".into();
                doc.objects.push(b);
                count += 1;
                ix += st;
            }
            iz += st;
        }
        count
    }
}

fn ray_tri(orig: Vec3, dir: Vec3, v0: Vec3, v1: Vec3, v2: Vec3) -> Option<f32> {
    let e1 = v1 - v0;
    let e2 = v2 - v0;
    let h = dir.cross(e2);
    let a = e1.dot(h);
    if a.abs() < 1e-6 {
        return None;
    }
    let f = 1.0 / a;
    let s = orig - v0;
    let u = f * s.dot(h);
    if !(0.0..=1.0).contains(&u) {
        return None;
    }
    let q = s.cross(e1);
    let v = f * dir.dot(q);
    if v < 0.0 || u + v > 1.0 {
        return None;
    }
    let t = f * e2.dot(q);
    (t > 1e-4).then_some(t)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn heightmap_presets_erosion_and_mesh_emit() {
        let mut hm = HeightmapTerrain::default();
        hm.generate_preset("volcano", 42);
        assert!(hm.enabled);
        hm.erode_thermal(3, 0.25);
        let mut v = Vec::new();
        let mut i = Vec::new();
        let (mn, mx) = hm.append_heightmap_mesh(&mut v, &mut i);
        assert_eq!(v.len(), hm.grid_x * hm.grid_z);
        assert_eq!(i.len(), (hm.grid_x - 1) * (hm.grid_z - 1) * 6);
        assert!(mx.y > mn.y);
    }

    #[test]
    fn heightmap_brush_and_raycast_work() {
        let mut hm = HeightmapTerrain::new_flat(21, 21, [20.0, 20.0], [0.0, 0.0, 0.0]);
        hm.enabled = true;
        let hit = hm.raycast_heightmap(Vec3::new(0.0, 10.0, 0.0), Vec3::new(0.0, -1.0, 0.0)).expect("hit");
        assert!(hit.y.abs() < 1e-3);
        hm.apply_brush(hit, HeightmapBrush::Raise, 4.0, 2.0, 0.0);
        let center_h = hm.heights[hm.idx(10, 10)];
        assert!(center_h > 0.5);
        hm.apply_brush(hit, HeightmapBrush::PaintSnow, 4.0, 1.0, 0.0);
        assert!(hm.splats[hm.idx(10, 10)][3] > 0.3);
        let json = serde_json::to_string(&hm).expect("ser");
        let parsed: HeightmapTerrain = serde_json::from_str(&json).expect("de");
        assert_eq!(parsed.grid_x, hm.grid_x);
    }
}
