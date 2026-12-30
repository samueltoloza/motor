//! Importador 3D nativo en Rust (`.obj`, `.glb`, `.gltf`) sin dependencias externas.
//! Normaliza geometría al cubo unidad `[-0.5, 0.5]` conservando el tamaño original,
//! genera normales/UVs si faltan, soporta transformaciones jerárquicas glTF y cachea en RAM.

use glam::{Mat4, Quat, Vec3};
use serde_json::Value;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct ImportedMesh {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub uvs: Vec<[f32; 2]>,
    pub indices: Vec<u32>,
    pub bounds_min: [f32; 3],
    pub bounds_max: [f32; 3],
    #[allow(dead_code)]
    pub embedded_base_color: Option<[f32; 4]>,
    #[allow(dead_code)]
    pub embedded_texture_png: Option<Vec<u8>>,
    #[allow(dead_code)]
    pub format: String,
}

impl ImportedMesh {
    pub fn original_size(&self) -> [f64; 3] {
        [
            ((self.bounds_max[0] - self.bounds_min[0]).abs() as f64).max(0.1),
            ((self.bounds_max[1] - self.bounds_min[1]).abs() as f64).max(0.1),
            ((self.bounds_max[2] - self.bounds_min[2]).abs() as f64).max(0.1),
        ]
    }

    #[allow(dead_code)]
    pub fn original_center(&self) -> [f64; 3] {
        [
            0.5 * (self.bounds_min[0] + self.bounds_max[0]) as f64,
            0.5 * (self.bounds_min[1] + self.bounds_max[1]) as f64,
            0.5 * (self.bounds_min[2] + self.bounds_max[2]) as f64,
        ]
    }

    pub fn normalized_copy(&self) -> Self {
        let mut out = self.clone();
        let cx = 0.5 * (self.bounds_min[0] + self.bounds_max[0]);
        let cy = 0.5 * (self.bounds_min[1] + self.bounds_max[1]);
        let cz = 0.5 * (self.bounds_min[2] + self.bounds_max[2]);
        let sx = (self.bounds_max[0] - self.bounds_min[0]).max(1e-5);
        let sy = (self.bounds_max[1] - self.bounds_min[1]).max(1e-5);
        let sz = (self.bounds_max[2] - self.bounds_min[2]).max(1e-5);
        for p in &mut out.positions {
            p[0] = (p[0] - cx) / sx;
            p[1] = (p[1] - cy) / sy;
            p[2] = (p[2] - cz) / sz;
        }
        out.bounds_min = [-0.5, -0.5, -0.5];
        out.bounds_max = [0.5, 0.5, 0.5];
        out
    }

    #[allow(dead_code)]
    pub fn triangle_count(&self) -> usize {
        self.indices.len() / 3
    }
}

fn compute_bounds(positions: &[[f32; 3]]) -> ([f32; 3], [f32; 3]) {
    if positions.is_empty() {
        return ([-0.5; 3], [0.5; 3]);
    }
    let mut mn = [f32::INFINITY; 3];
    let mut mx = [f32::NEG_INFINITY; 3];
    for p in positions {
        for i in 0..3 {
            mn[i] = mn[i].min(p[i]);
            mx[i] = mx[i].max(p[i]);
        }
    }
    (mn, mx)
}

fn ensure_normals(positions: &[[f32; 3]], normals: &mut Vec<[f32; 3]>, indices: &[u32]) {
    if normals.len() == positions.len() && normals.iter().any(|n| n[0] != 0.0 || n[1] != 0.0 || n[2] != 0.0) {
        return;
    }
    normals.clear();
    normals.resize(positions.len(), [0.0, 0.0, 0.0]);
    for tri in indices.chunks_exact(3) {
        let (i0, i1, i2) = (tri[0] as usize, tri[1] as usize, tri[2] as usize);
        if i0 >= positions.len() || i1 >= positions.len() || i2 >= positions.len() {
            continue;
        }
        let p0 = Vec3::from_array(positions[i0]);
        let p1 = Vec3::from_array(positions[i1]);
        let p2 = Vec3::from_array(positions[i2]);
        let n = (p1 - p0).cross(p2 - p0);
        for idx in [i0, i1, i2] {
            normals[idx][0] += n.x;
            normals[idx][1] += n.y;
            normals[idx][2] += n.z;
        }
    }
    for n in normals.iter_mut() {
        let v = Vec3::from_array(*n).normalize_or_zero();
        *n = if v.length_squared() > 0.0 { v.to_array() } else { [0.0, 1.0, 0.0] };
    }
}

fn ensure_uvs(positions: &[[f32; 3]], normals: &[[f32; 3]], uvs: &mut Vec<[f32; 2]>) {
    if uvs.len() == positions.len() {
        return;
    }
    uvs.clear();
    uvs.reserve(positions.len());
    for (i, p) in positions.iter().enumerate() {
        let n = normals.get(i).copied().unwrap_or([0.0, 1.0, 0.0]);
        let (ax, ay, az) = (n[0].abs(), n[1].abs(), n[2].abs());
        if ax >= ay && ax >= az {
            uvs.push([p[2], p[1]]);
        } else if az >= ay {
            uvs.push([p[0], p[1]]);
        } else {
            uvs.push([p[0], p[2]]);
        }
    }
}

fn parse_obj_index(tok: &str, count: usize) -> Option<usize> {
    if tok.is_empty() {
        return None;
    }
    let idx = tok.parse::<i64>().ok()?;
    if idx > 0 {
        let u = (idx - 1) as usize;
        (u < count).then_some(u)
    } else if idx < 0 {
        let u = count as i64 + idx;
        (u >= 0 && (u as usize) < count).then_some(u as usize)
    } else {
        None
    }
}

pub fn load_obj_str(text: &str) -> Result<ImportedMesh, String> {
    let mut raw_pos: Vec<[f32; 3]> = Vec::new();
    let mut raw_uv: Vec<[f32; 2]> = Vec::new();
    let mut raw_n: Vec<[f32; 3]> = Vec::new();

    let mut positions: Vec<[f32; 3]> = Vec::new();
    let mut normals: Vec<[f32; 3]> = Vec::new();
    let mut uvs: Vec<[f32; 2]> = Vec::new();
    let mut indices: Vec<u32> = Vec::new();
    let mut has_any_n = false;
    let mut has_any_uv = false;

    for line in text.lines() {
        let line = line.split('#').next().unwrap_or("").trim();
        if line.is_empty() {
            continue;
        }
        let mut parts = line.split_whitespace();
        match parts.next() {
            Some("v") => {
                let x = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                let y = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                let z = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                raw_pos.push([x, y, z]);
            }
            Some("vt") => {
                let u = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                let v = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                raw_uv.push([u, 1.0 - v]);
            }
            Some("vn") => {
                let x = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                let y = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(1.0);
                let z = parts.next().and_then(|s| s.parse::<f32>().ok()).unwrap_or(0.0);
                let v = Vec3::new(x, y, z).normalize_or_zero();
                raw_n.push(v.to_array());
            }
            Some("f") => {
                let mut face_verts: Vec<u32> = Vec::new();
                for corner in parts {
                    let mut segs = corner.split('/');
                    let vi = match segs.next().and_then(|t| parse_obj_index(t, raw_pos.len())) {
                        Some(i) => i,
                        None => continue,
                    };
                    let ti = segs.next().and_then(|t| parse_obj_index(t, raw_uv.len()));
                    let ni = segs.next().and_then(|t| parse_obj_index(t, raw_n.len()));
                    let out_idx = positions.len() as u32;
                    positions.push(raw_pos[vi]);
                    if let Some(t) = ti {
                        uvs.push(raw_uv[t]);
                        has_any_uv = true;
                    } else {
                        uvs.push([0.0, 0.0]);
                    }
                    if let Some(n) = ni {
                        normals.push(raw_n[n]);
                        has_any_n = true;
                    } else {
                        normals.push([0.0, 0.0, 0.0]);
                    }
                    face_verts.push(out_idx);
                }
                if face_verts.len() >= 3 {
                    for k in 1..(face_verts.len() - 1) {
                        indices.push(face_verts[0]);
                        indices.push(face_verts[k]);
                        indices.push(face_verts[k + 1]);
                    }
                }
            }
            _ => {}
        }
    }
    if positions.is_empty() || indices.is_empty() {
        return Err("OBJ sin geometría válida".into());
    }
    if !has_any_n {
        normals.clear();
    }
    ensure_normals(&positions, &mut normals, &indices);
    if !has_any_uv {
        uvs.clear();
    }
    ensure_uvs(&positions, &normals, &mut uvs);
    let (bounds_min, bounds_max) = compute_bounds(&positions);
    Ok(ImportedMesh {
        positions,
        normals,
        uvs,
        indices,
        bounds_min,
        bounds_max,
        embedded_base_color: None,
        embedded_texture_png: None,
        format: "OBJ".into(),
    })
}

pub fn load_obj(path: &Path) -> Result<ImportedMesh, String> {
    let txt = fs::read_to_string(path).map_err(|e| format!("no se pudo leer OBJ: {e}"))?;
    load_obj_str(&txt)
}

fn decode_base64(input: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(input.len() * 3 / 4);
    let mut buf: u32 = 0;
    let mut bits: u32 = 0;
    for b in input.bytes() {
        let val = match b {
            b'A'..=b'Z' => (b - b'A') as u32,
            b'a'..=b'z' => (b - b'a' + 26) as u32,
            b'0'..=b'9' => (b - b'0' + 52) as u32,
            b'+' => 62,
            b'/' => 63,
            b'=' | b'\n' | b'\r' | b' ' | b'\t' => continue,
            _ => return Err("carácter base64 inválido".into()),
        };
        buf = (buf << 6) | val;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push(((buf >> bits) & 0xFF) as u8);
        }
    }
    Ok(out)
}

fn read_u32_le(bytes: &[u8], off: usize) -> Result<u32, String> {
    let slice = bytes.get(off..off + 4).ok_or("GLB truncado")?;
    Ok(u32::from_le_bytes([slice[0], slice[1], slice[2], slice[3]]))
}

fn read_f32_le(bytes: &[u8], off: usize) -> f32 {
    bytes
        .get(off..off + 4)
        .map(|s| f32::from_le_bytes([s[0], s[1], s[2], s[3]]))
        .unwrap_or(0.0)
}

fn accessor_slice<'a>(
    json: &Value,
    bins: &'a [Vec<u8>],
    acc_idx: usize,
) -> Option<(&'a [u8], usize, usize, u64, String)> {
    let acc = json.get("accessors")?.get(acc_idx)?;
    let bv_idx = acc.get("bufferView")?.as_u64()? as usize;
    let bv = json.get("bufferViews")?.get(bv_idx)?;
    let buf_idx = bv.get("buffer")?.as_u64().unwrap_or(0) as usize;
    let bin = bins.get(buf_idx)?;
    let bv_off = bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let acc_off = acc.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let bv_len = bv.get("byteLength").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let count = acc.get("count")?.as_u64()? as usize;
    let comp_type = acc.get("componentType")?.as_u64()?;
    let acc_type = acc.get("type")?.as_str()?.to_string();
    let stride = bv.get("byteStride").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let end = (bv_off + bv_len).min(bin.len());
    let start = (bv_off + acc_off).min(end);
    Some((&bin[start..end], count, stride, comp_type, acc_type))
}

fn node_local_matrix(node: &Value) -> Mat4 {
    if let Some(m) = node.get("matrix").and_then(|v| v.as_array()) {
        if m.len() == 16 {
            let mut arr = [0.0_f32; 16];
            for (i, v) in m.iter().enumerate() {
                arr[i] = v.as_f64().unwrap_or(0.0) as f32;
            }
            return Mat4::from_cols_array(&arr);
        }
    }
    let t = node
        .get("translation")
        .and_then(|v| v.as_array())
        .map(|a| {
            Vec3::new(
                a.first().and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                a.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                a.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
            )
        })
        .unwrap_or(Vec3::ZERO);
    let r = node
        .get("rotation")
        .and_then(|v| v.as_array())
        .map(|a| {
            Quat::from_xyzw(
                a.first().and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                a.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                a.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                a.get(3).and_then(|v| v.as_f64()).unwrap_or(1.0) as f32,
            )
        })
        .unwrap_or(Quat::IDENTITY);
    let s = node
        .get("scale")
        .and_then(|v| v.as_array())
        .map(|a| {
            Vec3::new(
                a.first().and_then(|v| v.as_f64()).unwrap_or(1.0) as f32,
                a.get(1).and_then(|v| v.as_f64()).unwrap_or(1.0) as f32,
                a.get(2).and_then(|v| v.as_f64()).unwrap_or(1.0) as f32,
            )
        })
        .unwrap_or(Vec3::ONE);
    Mat4::from_scale_rotation_translation(s, r, t)
}

fn append_gltf_mesh(
    json: &Value,
    bins: &[Vec<u8>],
    mesh_idx: usize,
    xform: Mat4,
    positions: &mut Vec<[f32; 3]>,
    normals: &mut Vec<[f32; 3]>,
    uvs: &mut Vec<[f32; 2]>,
    indices: &mut Vec<u32>,
    embedded_color: &mut Option<[f32; 4]>,
    embedded_png: &mut Option<Vec<u8>>,
) {
    let Some(prims) = json
        .get("meshes")
        .and_then(|v| v.get(mesh_idx))
        .and_then(|v| v.get("primitives"))
        .and_then(|v| v.as_array())
    else {
        return;
    };
    let normal_mat = xform.inverse().transpose();
    for prim in prims {
        let mode = prim.get("mode").and_then(|v| v.as_u64()).unwrap_or(4);
        if mode != 4 {
            continue;
        }
        let Some(attrs) = prim.get("attributes") else { continue };
        let Some(pos_acc) = attrs.get("POSITION").and_then(|v| v.as_u64()).map(|v| v as usize) else {
            continue;
        };
        let Some((pos_bytes, vcount, pos_stride, pos_ct, _)) = accessor_slice(json, bins, pos_acc) else {
            continue;
        };
        if pos_ct != 5126 || vcount == 0 {
            continue;
        }
        let ps = if pos_stride > 0 { pos_stride } else { 12 };
        let base = positions.len() as u32;
        for i in 0..vcount {
            let off = i * ps;
            let p = Vec3::new(
                read_f32_le(pos_bytes, off),
                read_f32_le(pos_bytes, off + 4),
                read_f32_le(pos_bytes, off + 8),
            );
            positions.push(xform.transform_point3(p).to_array());
        }

        if let Some(n_acc) = attrs.get("NORMAL").and_then(|v| v.as_u64()).map(|v| v as usize) {
            if let Some((nb, nc, ns, nct, _)) = accessor_slice(json, bins, n_acc) {
                if nct == 5126 && nc == vcount {
                    let s = if ns > 0 { ns } else { 12 };
                    for i in 0..vcount {
                        let off = i * s;
                        let n = Vec3::new(
                            read_f32_le(nb, off),
                            read_f32_le(nb, off + 4),
                            read_f32_le(nb, off + 8),
                        );
                        normals.push(normal_mat.transform_vector3(n).normalize_or_zero().to_array());
                    }
                } else {
                    normals.resize(normals.len() + vcount, [0.0, 0.0, 0.0]);
                }
            } else {
                normals.resize(normals.len() + vcount, [0.0, 0.0, 0.0]);
            }
        } else {
            normals.resize(normals.len() + vcount, [0.0, 0.0, 0.0]);
        }

        if let Some(uv_acc) = attrs.get("TEXCOORD_0").and_then(|v| v.as_u64()).map(|v| v as usize) {
            if let Some((ub, uc, us, uct, _)) = accessor_slice(json, bins, uv_acc) {
                if uct == 5126 && uc == vcount {
                    let s = if us > 0 { us } else { 8 };
                    for i in 0..vcount {
                        let off = i * s;
                        uvs.push([read_f32_le(ub, off), read_f32_le(ub, off + 4)]);
                    }
                } else {
                    uvs.resize(uvs.len() + vcount, [0.0, 0.0]);
                }
            } else {
                uvs.resize(uvs.len() + vcount, [0.0, 0.0]);
            }
        } else {
            uvs.resize(uvs.len() + vcount, [0.0, 0.0]);
        }

        if let Some(idx_acc) = prim.get("indices").and_then(|v| v.as_u64()).map(|v| v as usize) {
            if let Some((ib, ic, _, ict, _)) = accessor_slice(json, bins, idx_acc) {
                for i in 0..ic {
                    let val = match ict {
                        5121 => ib.get(i).copied().unwrap_or(0) as u32,
                        5123 => {
                            let o = i * 2;
                            ib.get(o..o + 2)
                                .map(|s| u16::from_le_bytes([s[0], s[1]]) as u32)
                                .unwrap_or(0)
                        }
                        5125 => {
                            let o = i * 4;
                            ib.get(o..o + 4)
                                .map(|s| u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
                                .unwrap_or(0)
                        }
                        _ => 0,
                    };
                    indices.push(base + val);
                }
            }
        } else {
            for i in 0..vcount {
                indices.push(base + i as u32);
            }
        }

        // Extraer material PBR (color base e imagen embebida) del primer primitivo con material
        if let Some(mat_idx) = prim.get("material").and_then(|v| v.as_u64()).map(|v| v as usize) {
            if let Some(mat) = json.get("materials").and_then(|v| v.get(mat_idx)) {
                let pbr = mat.get("pbrMetallicRoughness");
                if embedded_color.is_none() {
                    if let Some(cf) = pbr
                        .and_then(|p| p.get("baseColorFactor"))
                        .and_then(|v| v.as_array())
                    {
                        if cf.len() == 4 {
                            *embedded_color = Some([
                                cf[0].as_f64().unwrap_or(1.0) as f32,
                                cf[1].as_f64().unwrap_or(1.0) as f32,
                                cf[2].as_f64().unwrap_or(1.0) as f32,
                                cf[3].as_f64().unwrap_or(1.0) as f32,
                            ]);
                        }
                    }
                }
                if embedded_png.is_none() {
                    if let Some(tex_idx) = pbr
                        .and_then(|p| p.get("baseColorTexture"))
                        .and_then(|t| t.get("index"))
                        .and_then(|v| v.as_u64())
                        .map(|v| v as usize)
                    {
                        if let Some(img_idx) = json
                            .get("textures")
                            .and_then(|v| v.get(tex_idx))
                            .and_then(|t| t.get("source"))
                            .and_then(|v| v.as_u64())
                            .map(|v| v as usize)
                        {
                            if let Some(img) = json.get("images").and_then(|v| v.get(img_idx)) {
                                if let Some(bv_idx) = img.get("bufferView").and_then(|v| v.as_u64()).map(|v| v as usize) {
                                    if let Some(bv) = json.get("bufferViews").and_then(|v| v.get(bv_idx)) {
                                        let buf_idx = bv.get("buffer").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
                                        let off = bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
                                        let len = bv.get("byteLength").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
                                        if let Some(b) = bins.get(buf_idx).and_then(|x| x.get(off..off + len)) {
                                            *embedded_png = Some(b.to_vec());
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

fn traverse_node(
    json: &Value,
    bins: &[Vec<u8>],
    node_idx: usize,
    parent: Mat4,
    positions: &mut Vec<[f32; 3]>,
    normals: &mut Vec<[f32; 3]>,
    uvs: &mut Vec<[f32; 2]>,
    indices: &mut Vec<u32>,
    embedded_color: &mut Option<[f32; 4]>,
    embedded_png: &mut Option<Vec<u8>>,
    depth: u32,
) {
    if depth > 64 {
        return;
    }
    let Some(node) = json.get("nodes").and_then(|v| v.get(node_idx)) else {
        return;
    };
    let world = parent * node_local_matrix(node);
    if let Some(mi) = node.get("mesh").and_then(|v| v.as_u64()).map(|v| v as usize) {
        append_gltf_mesh(
            json,
            bins,
            mi,
            world,
            positions,
            normals,
            uvs,
            indices,
            embedded_color,
            embedded_png,
        );
    }
    if let Some(children) = node.get("children").and_then(|v| v.as_array()) {
        for c in children {
            if let Some(ci) = c.as_u64().map(|v| v as usize) {
                traverse_node(
                    json,
                    bins,
                    ci,
                    world,
                    positions,
                    normals,
                    uvs,
                    indices,
                    embedded_color,
                    embedded_png,
                    depth + 1,
                );
            }
        }
    }
}

fn parse_gltf_doc(json: &Value, bins: &[Vec<u8>], format: &str) -> Result<ImportedMesh, String> {
    let mut positions = Vec::new();
    let mut normals = Vec::new();
    let mut uvs = Vec::new();
    let mut indices = Vec::new();
    let mut embedded_color = None;
    let mut embedded_png = None;

    let default_scene = json.get("scene").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let root_nodes: Vec<usize> = json
        .get("scenes")
        .and_then(|v| v.get(default_scene))
        .and_then(|s| s.get("nodes"))
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|x| x.as_u64().map(|u| u as usize))
                .collect()
        })
        .unwrap_or_default();

    if !root_nodes.is_empty() {
        for ni in root_nodes {
            traverse_node(
                json,
                bins,
                ni,
                Mat4::IDENTITY,
                &mut positions,
                &mut normals,
                &mut uvs,
                &mut indices,
                &mut embedded_color,
                &mut embedded_png,
                0,
            );
        }
    } else if let Some(meshes) = json.get("meshes").and_then(|v| v.as_array()) {
        for mi in 0..meshes.len() {
            append_gltf_mesh(
                json,
                bins,
                mi,
                Mat4::IDENTITY,
                &mut positions,
                &mut normals,
                &mut uvs,
                &mut indices,
                &mut embedded_color,
                &mut embedded_png,
            );
        }
    }

    if positions.is_empty() || indices.is_empty() {
        return Err(format!("{format} sin triángulos válidos"));
    }
    ensure_normals(&positions, &mut normals, &indices);
    let uvs_valid = uvs.len() == positions.len() && uvs.iter().any(|u| u[0] != 0.0 || u[1] != 0.0);
    if !uvs_valid {
        uvs.clear();
        ensure_uvs(&positions, &normals, &mut uvs);
    }
    let (bounds_min, bounds_max) = compute_bounds(&positions);
    Ok(ImportedMesh {
        positions,
        normals,
        uvs,
        indices,
        bounds_min,
        bounds_max,
        embedded_base_color: embedded_color,
        embedded_texture_png: embedded_png,
        format: format.into(),
    })
}

pub fn load_glb_bytes(bytes: &[u8]) -> Result<ImportedMesh, String> {
    if bytes.len() < 12 {
        return Err("archivo GLB demasiado pequeño".into());
    }
    let magic = read_u32_le(bytes, 0)?;
    let version = read_u32_le(bytes, 4)?;
    if magic != 0x4654_6C67 || version != 2 {
        return Err("cabecera GLB inválida (se requiere glTF 2.0 binario)".into());
    }
    let mut off = 12usize;
    let mut json_bytes: Option<&[u8]> = None;
    let mut bin_chunk: Vec<u8> = Vec::new();
    while off + 8 <= bytes.len() {
        let len = read_u32_le(bytes, off)? as usize;
        let kind = read_u32_le(bytes, off + 4)?;
        off += 8;
        let chunk = bytes.get(off..off + len).ok_or("chunk GLB truncado")?;
        off += len;
        if kind == 0x4E4F_534A {
            json_bytes = Some(chunk);
        } else if kind == 0x004E_4942 {
            bin_chunk = chunk.to_vec();
        }
    }
    let jb = json_bytes.ok_or("GLB sin chunk JSON")?;
    let json: Value = serde_json::from_slice(jb).map_err(|e| format!("JSON GLB inválido: {e}"))?;
    parse_gltf_doc(&json, &[bin_chunk], "GLB")
}

pub fn load_glb(path: &Path) -> Result<ImportedMesh, String> {
    let bytes = fs::read(path).map_err(|e| format!("no se pudo leer GLB: {e}"))?;
    load_glb_bytes(&bytes)
}

pub fn load_gltf(path: &Path) -> Result<ImportedMesh, String> {
    let txt = fs::read_to_string(path).map_err(|e| format!("no se pudo leer glTF: {e}"))?;
    let json: Value = serde_json::from_str(&txt).map_err(|e| format!("JSON glTF inválido: {e}"))?;
    let base_dir = path.parent().unwrap_or_else(|| Path::new("."));
    let mut bins = Vec::new();
    if let Some(bufs) = json.get("buffers").and_then(|v| v.as_array()) {
        for b in bufs {
            let uri = b.get("uri").and_then(|v| v.as_str()).unwrap_or("");
            if let Some(pos) = uri.find(";base64,") {
                bins.push(decode_base64(&uri[pos + 8..])?);
            } else if !uri.is_empty() {
                bins.push(fs::read(base_dir.join(uri)).map_err(|e| format!("buffer '{uri}': {e}"))?);
            } else {
                bins.push(Vec::new());
            }
        }
    }
    parse_gltf_doc(&json, &bins, "GLTF")
}

pub fn load_mesh_any(path: &Path) -> Result<ImportedMesh, String> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    match ext.as_str() {
        "obj" => load_obj(path),
        "glb" => load_glb(path),
        "gltf" => load_gltf(path),
        _ => Err(format!("formato 3D no soportado: .{ext} (usa .obj, .glb o .gltf)")),
    }
}

#[derive(Default)]
pub struct MeshAssetCache {
    pub entries: HashMap<PathBuf, ImportedMesh>,
}

impl MeshAssetCache {
    pub fn get_or_load(&mut self, path: &Path) -> Result<&ImportedMesh, String> {
        if !self.entries.contains_key(path) {
            let mesh = load_mesh_any(path)?.normalized_copy();
            self.entries.insert(path.to_path_buf(), mesh);
        }
        self.entries
            .get(path)
            .ok_or_else(|| "error de caché de malla".into())
    }

    #[allow(dead_code)]
    pub fn invalidate(&mut self, path: &Path) {
        self.entries.remove(path);
    }

    #[allow(dead_code)]
    pub fn len(&self) -> usize {
        self.entries.len()
    }
}

/// Genera un modelo `.obj` de muestra (cristal / obelisco facetado) para probar importación.
pub fn generate_sample_obj(path: &Path) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let obj = r#"# Cristal facetado de muestra — Arco Editor v5.0
v 0.0 1.6 0.0
v 0.8 0.2 0.0
v 0.0 0.2 0.8
v -0.8 0.2 0.0
v 0.0 0.2 -0.8
v 0.0 -1.2 0.0
vt 0.5 1.0
vt 0.0 0.5
vt 0.5 0.5
vt 1.0 0.5
vt 0.5 0.0
f 1/1 3/3 2/2
f 1/1 4/4 3/3
f 1/1 5/2 4/4
f 1/1 2/4 5/3
f 6/5 2/2 3/3
f 6/5 3/3 4/4
f 6/5 4/4 5/2
f 6/5 5/3 2/4
"#;
    fs::write(path, obj).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn obj_quad_triangulates_and_computes_bounds() {
        let txt = "v 0 0 0\nv 2 0 0\nv 2 4 0\nv 0 4 0\nf 1 2 3 4\n";
        let m = load_obj_str(txt).expect("parse obj");
        assert_eq!(m.triangle_count(), 2);
        assert_eq!(m.original_size(), [2.0, 4.0, 0.1]);
        let n = m.normalized_copy();
        assert!((n.bounds_min[0] + 0.5).abs() < 1e-5);
        assert!((n.bounds_max[1] - 0.5).abs() < 1e-5);
    }

    #[test]
    fn glb_synthetic_triangle_loads_cleanly() {
        let verts: [[f32; 3]; 3] = [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]];
        let idx: [u16; 3] = [0, 1, 2];
        let mut bin = Vec::new();
        for v in verts {
            for c in v {
                bin.extend_from_slice(&c.to_le_bytes());
            }
        }
        for i in idx {
            bin.extend_from_slice(&i.to_le_bytes());
        }
        while bin.len() % 4 != 0 {
            bin.push(0);
        }
        let json = serde_json::json!({
            "asset": { "version": "2.0" },
            "scene": 0,
            "scenes": [{ "nodes": [0] }],
            "nodes": [{ "mesh": 0 }],
            "meshes": [{ "primitives": [{ "attributes": { "POSITION": 0 }, "indices": 1 }] }],
            "buffers": [{ "byteLength": bin.len() }],
            "bufferViews": [
                { "buffer": 0, "byteOffset": 0, "byteLength": 36 },
                { "buffer": 0, "byteOffset": 36, "byteLength": 6 }
            ],
            "accessors": [
                { "bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3" },
                { "bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR" }
            ]
        });
        let mut jb = serde_json::to_vec(&json).unwrap();
        while jb.len() % 4 != 0 {
            jb.push(b' ');
        }
        let total = 12 + 8 + jb.len() + 8 + bin.len();
        let mut glb = Vec::with_capacity(total);
        glb.extend_from_slice(&0x4654_6C67_u32.to_le_bytes());
        glb.extend_from_slice(&2_u32.to_le_bytes());
        glb.extend_from_slice(&(total as u32).to_le_bytes());
        glb.extend_from_slice(&(jb.len() as u32).to_le_bytes());
        glb.extend_from_slice(&0x4E4F_534A_u32.to_le_bytes());
        glb.extend_from_slice(&jb);
        glb.extend_from_slice(&(bin.len() as u32).to_le_bytes());
        glb.extend_from_slice(&0x004E_4942_u32.to_le_bytes());
        glb.extend_from_slice(&bin);

        let mesh = load_glb_bytes(&glb).expect("parse glb");
        assert_eq!(mesh.triangle_count(), 1);
        assert_eq!(mesh.format, "GLB");
        assert_eq!(mesh.normals.len(), 3);
        assert_eq!(mesh.uvs.len(), 3);
    }
}
