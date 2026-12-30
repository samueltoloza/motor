//! Editor real de mallas poligonales (*Vertex / Edge / Face*):
//! permite convertir primitivas en mallas editables, seleccionar y mover vértices,
//! aristas o caras, y aplicar *Extrude*, *Inset*, *Bevel* y *Subdivide* con guardado en JSON.

use crate::mesh::{GpuVertex, LineVertex};
use glam::{Mat4, Vec3};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MeshEditMode {
    Vertex,
    Edge,
    Face,
}

impl MeshEditMode {
    pub fn label(self) -> &'static str {
        match self {
            MeshEditMode::Vertex => "Vértice",
            MeshEditMode::Edge => "Arista",
            MeshEditMode::Face => "Cara",
        }
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EditableMesh {
    /// Coordenadas locales normalizadas (aprox. `[-0.5, 0.5]`).
    pub vertices: Vec<[f32; 3]>,
    /// Caras poligonales (cada una con ≥ 3 índices de vértice en orden CCW).
    pub faces: Vec<Vec<u32>>,
}

impl EditableMesh {
    pub fn from_primitive(kind: &str) -> Self {
        match kind {
            "ramp" => Self {
                vertices: vec![
                    [-0.5, -0.5, -0.5], // 0
                    [0.5, -0.5, -0.5],  // 1
                    [0.5, -0.5, 0.5],   // 2
                    [-0.5, -0.5, 0.5],  // 3
                    [-0.5, 0.5, -0.5],  // 4
                    [0.5, 0.5, -0.5],   // 5
                ],
                faces: vec![
                    vec![0, 1, 2, 3], // bottom
                    vec![0, 4, 5, 1], // back
                    vec![3, 2, 5, 4], // slope
                    vec![0, 3, 4],    // left
                    vec![1, 5, 2],    // right
                ],
            },
            "column" => {
                let segs = 12usize;
                let mut vertices = Vec::with_capacity(segs * 2);
                for i in 0..segs {
                    let a = std::f32::consts::TAU * (i as f32) / (segs as f32);
                    vertices.push([a.cos() * 0.5, -0.5, a.sin() * 0.5]);
                }
                for i in 0..segs {
                    let a = std::f32::consts::TAU * (i as f32) / (segs as f32);
                    vertices.push([a.cos() * 0.5, 0.5, a.sin() * 0.5]);
                }
                let mut faces = Vec::with_capacity(segs + 2);
                faces.push((0..segs as u32).collect()); // bottom
                faces.push((0..segs as u32).rev().map(|k| k + segs as u32).collect()); // top
                for i in 0..segs {
                    let j = (i + 1) % segs;
                    faces.push(vec![i as u32, (i + segs) as u32, (j + segs) as u32, j as u32]);
                }
                Self { vertices, faces }
            }
            "cone" => {
                let segs = 12usize;
                let mut vertices = Vec::with_capacity(segs + 1);
                for i in 0..segs {
                    let a = std::f32::consts::TAU * (i as f32) / (segs as f32);
                    vertices.push([a.cos() * 0.5, -0.5, a.sin() * 0.5]);
                }
                let apex = segs as u32;
                vertices.push([0.0, 0.5, 0.0]);
                let mut faces = Vec::with_capacity(segs + 1);
                faces.push((0..segs as u32).collect());
                for i in 0..segs {
                    let j = (i + 1) % segs;
                    faces.push(vec![i as u32, apex, j as u32]);
                }
                Self { vertices, faces }
            }
            _ => Self {
                // Caja limpia con 8 vértices y 6 quads CCW exteriores
                vertices: vec![
                    [-0.5, -0.5, -0.5], // 0
                    [0.5, -0.5, -0.5],  // 1
                    [0.5, 0.5, -0.5],   // 2
                    [-0.5, 0.5, -0.5],  // 3
                    [-0.5, -0.5, 0.5],  // 4
                    [0.5, -0.5, 0.5],   // 5
                    [0.5, 0.5, 0.5],    // 6
                    [-0.5, 0.5, 0.5],   // 7
                ],
                faces: vec![
                    vec![0, 3, 2, 1], // -Z
                    vec![4, 5, 6, 7], // +Z
                    vec![0, 4, 7, 3], // -X
                    vec![1, 2, 6, 5], // +X
                    vec![0, 1, 5, 4], // -Y
                    vec![3, 7, 6, 2], // +Y
                ],
            },
        }
    }

    pub fn face_normal(&self, face_idx: usize) -> Vec3 {
        let Some(f) = self.faces.get(face_idx) else { return Vec3::Y };
        if f.len() < 3 {
            return Vec3::Y;
        }
        let p0 = Vec3::from_array(self.vertices[f[0] as usize]);
        let p1 = Vec3::from_array(self.vertices[f[1] as usize]);
        let p2 = Vec3::from_array(self.vertices[f[2] as usize]);
        (p1 - p0).cross(p2 - p0).normalize_or(Vec3::Y)
    }

    pub fn face_centroid(&self, face_idx: usize) -> Vec3 {
        let Some(f) = self.faces.get(face_idx) else { return Vec3::ZERO };
        if f.is_empty() {
            return Vec3::ZERO;
        }
        let mut sum = Vec3::ZERO;
        for &vi in f {
            sum += Vec3::from_array(self.vertices[vi as usize]);
        }
        sum / f.len() as f32
    }

    pub fn translate_selection(
        &mut self,
        mode: MeshEditMode,
        sel_v: &HashSet<usize>,
        sel_e: &HashSet<(usize, usize)>,
        sel_f: &HashSet<usize>,
        delta: [f32; 3],
    ) {
        let mut verts = HashSet::new();
        match mode {
            MeshEditMode::Vertex => verts.extend(sel_v.iter().copied()),
            MeshEditMode::Edge => {
                for &(a, b) in sel_e {
                    verts.insert(a);
                    verts.insert(b);
                }
            }
            MeshEditMode::Face => {
                for &fi in sel_f {
                    if let Some(f) = self.faces.get(fi) {
                        for &vi in f {
                            verts.insert(vi as usize);
                        }
                    }
                }
            }
        }
        for vi in verts {
            if let Some(v) = self.vertices.get_mut(vi) {
                v[0] += delta[0];
                v[1] += delta[1];
                v[2] += delta[2];
            }
        }
    }

    pub fn extrude_faces(&mut self, face_indices: &[usize], distance: f32) -> Vec<usize> {
        let mut new_selection = Vec::new();
        for &fi in face_indices {
            if fi >= self.faces.len() || self.faces[fi].len() < 3 {
                continue;
            }
            let n = self.face_normal(fi);
            let old_ring = self.faces[fi].clone();
            let mut new_ring = Vec::with_capacity(old_ring.len());
            for &vi in &old_ring {
                let p = Vec3::from_array(self.vertices[vi as usize]) + n * distance;
                let ni = self.vertices.len() as u32;
                self.vertices.push(p.to_array());
                new_ring.push(ni);
            }
            let len = old_ring.len();
            for k in 0..len {
                let kn = (k + 1) % len;
                self.faces.push(vec![old_ring[k], old_ring[kn], new_ring[kn], new_ring[k]]);
            }
            self.faces[fi] = new_ring;
            new_selection.push(fi);
        }
        new_selection
    }

    pub fn inset_faces(&mut self, face_indices: &[usize], amount: f32) -> Vec<usize> {
        let t = amount.clamp(0.05, 0.85);
        let mut new_selection = Vec::new();
        for &fi in face_indices {
            if fi >= self.faces.len() || self.faces[fi].len() < 3 {
                continue;
            }
            let c = self.face_centroid(fi);
            let old_ring = self.faces[fi].clone();
            let mut inner_ring = Vec::with_capacity(old_ring.len());
            for &vi in &old_ring {
                let p = Vec3::from_array(self.vertices[vi as usize]);
                let ip = p.lerp(c, t);
                let ni = self.vertices.len() as u32;
                self.vertices.push(ip.to_array());
                inner_ring.push(ni);
            }
            let len = old_ring.len();
            for k in 0..len {
                let kn = (k + 1) % len;
                self.faces.push(vec![old_ring[k], old_ring[kn], inner_ring[kn], inner_ring[k]]);
            }
            self.faces[fi] = inner_ring;
            new_selection.push(fi);
        }
        new_selection
    }

    pub fn bevel_faces(&mut self, face_indices: &[usize], amount: f32) -> Vec<usize> {
        let a = amount.clamp(0.02, 0.45);
        let out = self.inset_faces(face_indices, a);
        for &fi in &out {
            let n = self.face_normal(fi);
            if let Some(f) = self.faces.get(fi) {
                for &vi in f {
                    if let Some(v) = self.vertices.get_mut(vi as usize) {
                        v[0] += n.x * a * 0.45;
                        v[1] += n.y * a * 0.45;
                        v[2] += n.z * a * 0.45;
                    }
                }
            }
        }
        out
    }

    pub fn subdivide_faces(&mut self, face_indices: &[usize]) {
        let mut sorted = face_indices.to_vec();
        sorted.sort_unstable();
        sorted.dedup();
        for &fi in sorted.iter().rev() {
            if fi >= self.faces.len() || self.faces[fi].len() < 3 {
                continue;
            }
            let ring = self.faces[fi].clone();
            let c = self.face_centroid(fi);
            let ci = self.vertices.len() as u32;
            self.vertices.push(c.to_array());
            let len = ring.len();
            let mut mids = Vec::with_capacity(len);
            for k in 0..len {
                let a = Vec3::from_array(self.vertices[ring[k] as usize]);
                let b = Vec3::from_array(self.vertices[ring[(k + 1) % len] as usize]);
                let mi = self.vertices.len() as u32;
                self.vertices.push(((a + b) * 0.5).to_array());
                mids.push(mi);
            }
            self.faces.remove(fi);
            for k in 0..len {
                let prev_m = mids[(k + len - 1) % len];
                self.faces.push(vec![ring[k], mids[k], ci, prev_m]);
            }
        }
    }

    pub fn append_editable_mesh(
        &self,
        size: Vec3,
        xform: Mat4,
        color: [f32; 4],
        params: [f32; 4],
        tex_info: (u32, u32, [f32; 2]),
        verts: &mut Vec<GpuVertex>,
        indices: &mut Vec<u32>,
    ) {
        let sx = xform * Mat4::from_scale(size);
        let (albedo_l, normal_l, uv_scale) = tex_info;
        for f in &self.faces {
            if f.len() < 3 {
                continue;
            }
            let p0 = sx.transform_point3(Vec3::from_array(self.vertices[f[0] as usize]));
            let p1 = sx.transform_point3(Vec3::from_array(self.vertices[f[1] as usize]));
            let p2 = sx.transform_point3(Vec3::from_array(self.vertices[f[2] as usize]));
            let n = (p1 - p0).cross(p2 - p0).normalize_or(Vec3::Y);
            let an = n.abs();
            for k in 1..(f.len() - 1) {
                let va = sx.transform_point3(Vec3::from_array(self.vertices[f[0] as usize]));
                let vb = sx.transform_point3(Vec3::from_array(self.vertices[f[k] as usize]));
                let vc = sx.transform_point3(Vec3::from_array(self.vertices[f[k + 1] as usize]));
                let base = verts.len() as u32;
                for p in [va, vb, vc] {
                    let uv = if an.x >= an.y && an.x >= an.z {
                        [p.z * 0.5 * uv_scale[0], p.y * 0.5 * uv_scale[1]]
                    } else if an.z >= an.y {
                        [p.x * 0.5 * uv_scale[0], p.y * 0.5 * uv_scale[1]]
                    } else {
                        [p.x * 0.5 * uv_scale[0], p.z * 0.5 * uv_scale[1]]
                    };
                    verts.push(GpuVertex {
                        pos: p.to_array(),
                        normal: n.to_array(),
                        color,
                        params,
                        uv_tex: [uv[0], uv[1], albedo_l as f32, normal_l as f32],
                    });
                }
                indices.extend_from_slice(&[base, base + 1, base + 2]);
            }
        }
    }

    pub fn append_overlays(
        &self,
        size: Vec3,
        xform: Mat4,
        state: &MeshEditState,
        lines: &mut Vec<LineVertex>,
    ) {
        let sx = xform * Mat4::from_scale(size);
        let push = |lines: &mut Vec<LineVertex>, a: Vec3, b: Vec3, c: [f32; 4]| {
            lines.push(LineVertex { pos: a.to_array(), color: c });
            lines.push(LineVertex { pos: b.to_array(), color: c });
        };
        for (fi, f) in self.faces.iter().enumerate() {
            let f_sel = state.mode == MeshEditMode::Face && state.selected_faces.contains(&fi);
            let len = f.len();
            for k in 0..len {
                let a_i = f[k] as usize;
                let b_i = f[(k + 1) % len] as usize;
                let key = (a_i.min(b_i), a_i.max(b_i));
                let e_sel = state.mode == MeshEditMode::Edge && state.selected_edges.contains(&key);
                let col = if f_sel || e_sel {
                    [1.0, 0.72, 0.14, 1.0]
                } else {
                    [0.24, 0.88, 1.0, 0.85]
                };
                let pa = sx.transform_point3(Vec3::from_array(self.vertices[a_i]));
                let pb = sx.transform_point3(Vec3::from_array(self.vertices[b_i]));
                push(lines, pa, pb, col);
            }
        }
        // Marcadores en vértices
        for (vi, v) in self.vertices.iter().enumerate() {
            let p = sx.transform_point3(Vec3::from_array(*v));
            let v_sel = state.mode == MeshEditMode::Vertex && state.selected_verts.contains(&vi);
            let r = if v_sel { 0.12 } else { 0.055 };
            let col = if v_sel {
                [1.0, 0.78, 0.12, 1.0]
            } else {
                [0.45, 0.94, 1.0, 0.75]
            };
            push(lines, p - Vec3::X * r, p + Vec3::X * r, col);
            push(lines, p - Vec3::Y * r, p + Vec3::Y * r, col);
            push(lines, p - Vec3::Z * r, p + Vec3::Z * r, col);
        }
    }

    pub fn pick_face(&self, size: Vec3, xform: Mat4, origin: Vec3, dir: Vec3) -> Option<usize> {
        let sx = xform * Mat4::from_scale(size);
        let d = dir.normalize_or_zero();
        let mut best: Option<(f32, usize)> = None;
        for (fi, f) in self.faces.iter().enumerate() {
            if f.len() < 3 {
                continue;
            }
            for k in 1..(f.len() - 1) {
                let p0 = sx.transform_point3(Vec3::from_array(self.vertices[f[0] as usize]));
                let p1 = sx.transform_point3(Vec3::from_array(self.vertices[f[k] as usize]));
                let p2 = sx.transform_point3(Vec3::from_array(self.vertices[f[k + 1] as usize]));
                let e1 = p1 - p0;
                let e2 = p2 - p0;
                let h = d.cross(e2);
                let a = e1.dot(h);
                if a.abs() < 1e-6 { continue; }
                let inv = 1.0 / a;
                let s = origin - p0;
                let u = inv * s.dot(h);
                if !(0.0..=1.0).contains(&u) { continue; }
                let q = s.cross(e1);
                let v = inv * d.dot(q);
                if v < 0.0 || u + v > 1.0 { continue; }
                let t = inv * e2.dot(q);
                if t > 1e-4 && best.is_none_or(|(bt, _)| t < bt) {
                    best = Some((t, fi));
                }
            }
        }
        best.map(|(_, fi)| fi)
    }

    pub fn pick_vertex(&self, size: Vec3, xform: Mat4, origin: Vec3, dir: Vec3) -> Option<usize> {
        let sx = xform * Mat4::from_scale(size);
        let d = dir.normalize_or_zero();
        let mut best: Option<(f32, usize)> = None;
        for (vi, v) in self.vertices.iter().enumerate() {
            let p = sx.transform_point3(Vec3::from_array(*v));
            let to_p = p - origin;
            let proj = to_p.dot(d);
            if proj <= 0.0 { continue; }
            let dist = (to_p - d * proj).length();
            if dist <= 0.35 && best.is_none_or(|(bd, _)| dist < bd) {
                best = Some((dist, vi));
            }
        }
        best.map(|(_, vi)| vi)
    }
}

#[derive(Clone, Debug)]
pub struct MeshEditState {
    pub active: bool,
    pub target_object: Option<String>,
    pub mode: MeshEditMode,
    pub selected_verts: HashSet<usize>,
    pub selected_edges: HashSet<(usize, usize)>,
    pub selected_faces: HashSet<usize>,
    pub extrude_dist: f32,
    pub inset_amount: f32,
    pub bevel_amount: f32,
    pub nudge_step: f32,
}

impl Default for MeshEditState {
    fn default() -> Self {
        Self {
            active: false,
            target_object: None,
            mode: MeshEditMode::Face,
            selected_verts: HashSet::new(),
            selected_edges: HashSet::new(),
            selected_faces: HashSet::new(),
            extrude_dist: 0.35,
            inset_amount: 0.25,
            bevel_amount: 0.16,
            nudge_step: 0.1,
        }
    }
}

impl MeshEditState {
    pub fn clear_selection(&mut self) {
        self.selected_verts.clear();
        self.selected_edges.clear();
        self.selected_faces.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn box_extrude_inset_bevel_and_subdivide_produce_valid_faces() {
        let mut m = EditableMesh::from_primitive("box");
        assert_eq!(m.vertices.len(), 8);
        assert_eq!(m.faces.len(), 6);

        let top = vec![5usize];
        m.extrude_faces(&top, 0.5);
        assert_eq!(m.vertices.len(), 12);
        assert_eq!(m.faces.len(), 10);

        m.inset_faces(&top, 0.25);
        assert_eq!(m.faces.len(), 14);

        m.bevel_faces(&top, 0.15);
        assert_eq!(m.faces.len(), 18);

        m.subdivide_faces(&[0]);
        assert!(m.faces.len() > 18);

        let json = serde_json::to_string(&m).expect("ser");
        let parsed: EditableMesh = serde_json::from_str(&json).expect("de");
        assert_eq!(parsed, m);
    }

    #[test]
    fn translate_and_pick_work() {
        let mut m = EditableMesh::from_primitive("box");
        let sel_f = HashSet::from([5usize]);
        m.translate_selection(MeshEditMode::Face, &HashSet::new(), &HashSet::new(), &sel_f, [0.0, 0.5, 0.0]);
        assert!((m.face_centroid(5).y - 1.0).abs() < 1e-4);
        let hit = m.pick_face(Vec3::splat(2.0), Mat4::IDENTITY, Vec3::new(0.0, 10.0, 0.0), Vec3::new(0.0, -1.0, 0.0));
        assert_eq!(hit, Some(5));
    }
}
