//! Construcción de mallas sólidas en CPU (8 primitivas), entidades de juego,
//! líneas auxiliares, *ray-triangle picking* y *raycast* contra superficie.

use crate::ai_nav::{compute_skeleton_pose, EnemyAiState, LiveEnemy, NavGrid};
use crate::game_entities::ExtendedEntityKind;
use crate::lights_studio::StudioLight;
use crate::mesh_edit::MeshEditState;
use crate::mesh_import::ImportedMesh;
use crate::particles_studio::ParticleRuntime;
use crate::playtest::ActionParticle;
use crate::symmetry::{append_symmetry_guides, SymmetryMode};
use crate::scene::{surface_color, SceneDocument, SceneObject};
use crate::studio_ext::AudioEmitter;
use bytemuck::{Pod, Zeroable};
use glam::{EulerRot, Mat4, Quat, Vec3};
use std::collections::{HashMap, HashSet};

#[repr(C)]
#[derive(Clone, Copy, Debug, Pod, Zeroable)]
pub struct GpuVertex {
    pub pos: [f32; 3],
    pub normal: [f32; 3],
    pub color: [f32; 4],
    /// x = metallic, y = roughness, z = selected (0|1), w = collider flag (0|1)
    pub params: [f32; 4],
    /// xy = UV, z = albedo_layer (0 = sin textura), w = normal_layer (0 = sin normal map)
    pub uv_tex: [f32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, Debug, Pod, Zeroable)]
pub struct LineVertex {
    pub pos: [f32; 3],
    pub color: [f32; 4],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PickTarget {
    Object(usize),
    Spawn,
    Goal,
    Entity(usize),
    EntityTarget(usize),
}

#[derive(Clone, Debug)]
pub struct SceneMeshData {
    pub solid_vertices: Vec<GpuVertex>,
    pub solid_indices: Vec<u32>,
    pub line_vertices: Vec<LineVertex>,
    pub scene_center: Vec3,
    pub scene_radius: f32,
    pub triangle_count: usize,
}

impl Default for SceneMeshData {
    fn default() -> Self {
        Self {
            solid_vertices: Vec::new(),
            solid_indices: Vec::new(),
            line_vertices: Vec::new(),
            scene_center: Vec3::ZERO,
            scene_radius: 12.0,
            triangle_count: 0,
        }
    }
}

pub fn object_rotation(rot_deg: [f64; 3]) -> Quat {
    let rx = (rot_deg[0] as f32).to_radians();
    let ry = (rot_deg[1] as f32).to_radians();
    let rz = (rot_deg[2] as f32).to_radians();
    // Paridad exacta con `Solid._rotation_matrix`: Rz @ Ry @ Rx
    Quat::from_euler(EulerRot::ZYX, rz, ry, rx)
}

pub fn object_model_matrix(obj: &SceneObject) -> Mat4 {
    let pos = Vec3::new(obj.center[0] as f32, obj.center[1] as f32, obj.center[2] as f32);
    Mat4::from_rotation_translation(object_rotation(obj.rotation), pos)
}

#[inline]
fn triplanar_uv(p: Vec3, n: Vec3) -> [f32; 2] {
    let an = n.abs();
    if an.x >= an.y && an.x >= an.z {
        [p.z * 0.5, p.y * 0.5]
    } else if an.z >= an.y {
        [p.x * 0.5, p.y * 0.5]
    } else {
        [p.x * 0.5, p.z * 0.5]
    }
}

fn push_tri(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    p0: Vec3,
    p1: Vec3,
    p2: Vec3,
    normal: Vec3,
    color: [f32; 4],
    params: [f32; 4],
) {
    let base = verts.len() as u32;
    for p in [p0, p1, p2] {
        let uv = triplanar_uv(p, normal);
        verts.push(GpuVertex {
            pos: p.to_array(),
            normal: normal.to_array(),
            color,
            params,
            uv_tex: [uv[0], uv[1], 0.0, 0.0],
        });
    }
    indices.push(base);
    indices.push(base + 1);
    indices.push(base + 2);
}

fn push_flat_tri(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    p0: Vec3,
    p1: Vec3,
    p2: Vec3,
    color: [f32; 4],
    params: [f32; 4],
) {
    let n = (p1 - p0).cross(p2 - p0).normalize_or_zero();
    push_tri(verts, indices, p0, p1, p2, n, color, params);
}

fn push_quad(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    p0: Vec3,
    p1: Vec3,
    p2: Vec3,
    p3: Vec3,
    color: [f32; 4],
    params: [f32; 4],
) {
    let n = (p1 - p0).cross(p2 - p0).normalize_or_zero();
    push_tri(verts, indices, p0, p1, p2, n, color, params);
    push_tri(verts, indices, p0, p2, p3, n, color, params);
}

fn append_box(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let h = size * 0.5;
    let c = [
        xform.transform_point3(Vec3::new(-h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, h.y, -h.z)),
        xform.transform_point3(Vec3::new(-h.x, h.y, -h.z)),
        xform.transform_point3(Vec3::new(-h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(h.x, h.y, h.z)),
        xform.transform_point3(Vec3::new(-h.x, h.y, h.z)),
    ];
    push_quad(verts, indices, c[0], c[3], c[2], c[1], color, params); // -Z
    push_quad(verts, indices, c[4], c[5], c[6], c[7], color, params); // +Z
    push_quad(verts, indices, c[0], c[4], c[7], c[3], color, params); // -X
    push_quad(verts, indices, c[1], c[2], c[6], c[5], color, params); // +X
    push_quad(verts, indices, c[0], c[1], c[5], c[4], color, params); // -Y
    push_quad(verts, indices, c[3], c[7], c[6], c[2], color, params); // +Y
}

fn append_ramp(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let h = size * 0.5;
    let c = [
        xform.transform_point3(Vec3::new(-h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(-h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(-h.x, h.y, h.z)),
        xform.transform_point3(Vec3::new(h.x, h.y, h.z)),
    ];
    push_quad(verts, indices, c[0], c[1], c[2], c[3], color, params);
    push_quad(verts, indices, c[3], c[2], c[5], c[4], color, params);
    push_quad(verts, indices, c[0], c[4], c[5], c[1], color, params);
    push_flat_tri(verts, indices, c[0], c[3], c[4], color, params);
    push_flat_tri(verts, indices, c[1], c[5], c[2], color, params);
}

fn append_stairs(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let steps = 6usize;
    let hy = size.y * 0.5;
    let hz = size.z * 0.5;
    let dy = size.y / steps as f32;
    let dz = size.z / steps as f32;
    for k in 0..steps {
        let step_h = (k + 1) as f32 * dy;
        let cy = -hy + step_h * 0.5;
        let cz = -hz + (k as f32 + 0.5) * dz;
        let local = Mat4::from_translation(Vec3::new(0.0, cy, cz));
        append_box(verts, indices, Vec3::new(size.x, step_h, dz), xform * local, color, params);
    }
}

fn append_arch(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let hx = size.x * 0.5;
    let hy = size.y * 0.5;
    let hz = size.z * 0.5;
    let rx = 0.32 * size.x;
    let ry = 0.35 * size.y;
    let y_spring = -hy + 0.45 * size.y;

    // Pilares laterales hasta la línea de arranque del arco
    let pillar_w = hx - rx;
    let pillar_h = y_spring + hy;
    let pillar_y = -hy + pillar_h * 0.5;
    append_box(
        verts,
        indices,
        Vec3::new(pillar_w, pillar_h, size.z),
        xform * Mat4::from_translation(Vec3::new(-hx + pillar_w * 0.5, pillar_y, 0.0)),
        color,
        params,
    );
    append_box(
        verts,
        indices,
        Vec3::new(pillar_w, pillar_h, size.z),
        xform * Mat4::from_translation(Vec3::new(hx - pillar_w * 0.5, pillar_y, 0.0)),
        color,
        params,
    );

    // Enjutas y arco semicircular (12 segmentos)
    let segs = 12usize;
    let outer_pt = |ang: f32| -> (f32, f32) {
        let dx = ang.cos();
        let dy = ang.sin();
        let tx = if dx.abs() > 1e-5 { hx / dx.abs() } else { f32::INFINITY };
        let ty = if dy > 1e-5 { (hy - y_spring) / dy } else { f32::INFINITY };
        let t = tx.min(ty);
        ((dx * t).clamp(-hx, hx), (y_spring + dy * t).clamp(y_spring, hy))
    };

    for i in 0..segs {
        let a0 = std::f32::consts::PI * (1.0 - (i as f32) / (segs as f32));
        let a1 = std::f32::consts::PI * (1.0 - ((i + 1) as f32) / (segs as f32));
        let (ix0, iy0) = (rx * a0.cos(), y_spring + ry * a0.sin());
        let (ix1, iy1) = (rx * a1.cos(), y_spring + ry * a1.sin());
        let (ox0, oy0) = outer_pt(a0);
        let (ox1, oy1) = outer_pt(a1);

        let f_i0 = xform.transform_point3(Vec3::new(ix0, iy0, hz));
        let f_i1 = xform.transform_point3(Vec3::new(ix1, iy1, hz));
        let f_o1 = xform.transform_point3(Vec3::new(ox1, oy1, hz));
        let f_o0 = xform.transform_point3(Vec3::new(ox0, oy0, hz));
        let b_i0 = xform.transform_point3(Vec3::new(ix0, iy0, -hz));
        let b_i1 = xform.transform_point3(Vec3::new(ix1, iy1, -hz));
        let b_o1 = xform.transform_point3(Vec3::new(ox1, oy1, -hz));
        let b_o0 = xform.transform_point3(Vec3::new(ox0, oy0, -hz));

        push_quad(verts, indices, f_i0, f_i1, f_o1, f_o0, color, params); // frente +Z
        push_quad(verts, indices, b_i1, b_i0, b_o0, b_o1, color, params); // atrás -Z
        push_quad(verts, indices, f_i1, f_i0, b_i0, b_i1, color, params); // intradós
        push_quad(verts, indices, f_o0, f_o1, b_o1, b_o0, color, params); // exterior
    }
}

fn append_torus(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    segments: usize,
    rings: usize,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let base = verts.len() as u32;
    let inv_s = Vec3::new(
        1.0 / size.x.max(1e-4),
        1.0 / size.y.max(1e-4),
        1.0 / size.z.max(1e-4),
    );
    for iseg in 0..segments {
        let u = std::f32::consts::TAU * (iseg as f32) / (segments as f32);
        let (su, cu) = u.sin_cos();
        for ir in 0..rings {
            let v = std::f32::consts::TAU * (ir as f32) / (rings as f32);
            let (sv, cv) = v.sin_cos();
            let rad = 0.35 + 0.15 * cv;
            let local = Vec3::new(rad * cu * size.x, 0.5 * sv * size.y, rad * su * size.z);
            let world = xform.transform_point3(local);
            let local_n = (Vec3::new(cv * cu, sv, cv * su) * inv_s).normalize_or_zero();
            let n = xform.transform_vector3(local_n).normalize_or_zero();
            verts.push(GpuVertex {
                pos: world.to_array(),
                normal: n.to_array(),
                color,
                params,
                uv_tex: [
                    (iseg as f32) / (segments as f32),
                    (ir as f32) / (rings as f32),
                    0.0,
                    0.0,
                ],
            });
        }
    }
    let stride = rings as u32;
    let nseg = segments as u32;
    for iseg in 0..nseg {
        let ns = (iseg + 1) % nseg;
        for ir in 0..stride {
            let nr = (ir + 1) % stride;
            let i00 = base + iseg * stride + ir;
            let i01 = base + iseg * stride + nr;
            let i10 = base + ns * stride + ir;
            let i11 = base + ns * stride + nr;
            indices.extend_from_slice(&[i00, i10, i11, i00, i11, i01]);
        }
    }
}

fn append_cylinder(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    radius: f32,
    height: f32,
    segments: usize,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let hy = height * 0.5;
    let up_n = xform.transform_vector3(Vec3::Y).normalize_or_zero();
    let down_n = -up_n;
    let bottom_c = xform.transform_point3(Vec3::new(0.0, -hy, 0.0));
    let top_c = xform.transform_point3(Vec3::new(0.0, hy, 0.0));
    for i in 0..segments {
        let a0 = std::f32::consts::TAU * (i as f32) / (segments as f32);
        let a1 = std::f32::consts::TAU * ((i + 1) as f32) / (segments as f32);
        let d0 = Vec3::new(a0.cos(), 0.0, a0.sin());
        let d1 = Vec3::new(a1.cos(), 0.0, a1.sin());
        let b0 = xform.transform_point3(Vec3::new(d0.x * radius, -hy, d0.z * radius));
        let b1 = xform.transform_point3(Vec3::new(d1.x * radius, -hy, d1.z * radius));
        let t0 = xform.transform_point3(Vec3::new(d0.x * radius, hy, d0.z * radius));
        let t1 = xform.transform_point3(Vec3::new(d1.x * radius, hy, d1.z * radius));
        let n0 = xform.transform_vector3(d0).normalize_or_zero();
        let n1 = xform.transform_vector3(d1).normalize_or_zero();
        let base = verts.len() as u32;
        for (p, n) in [(b0, n0), (t0, n0), (t1, n1), (b1, n1)] {
            let uv = triplanar_uv(p, n);
            verts.push(GpuVertex {
                pos: p.to_array(),
                normal: n.to_array(),
                color,
                params,
                uv_tex: [uv[0], uv[1], 0.0, 0.0],
            });
        }
        indices.extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
        push_tri(verts, indices, bottom_c, b0, b1, down_n, color, params);
        push_tri(verts, indices, top_c, t1, t0, up_n, color, params);
    }
}

fn append_cone(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    radius: f32,
    height: f32,
    segments: usize,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let hy = height * 0.5;
    let base_c = xform.transform_point3(Vec3::new(0.0, -hy, 0.0));
    let apex = xform.transform_point3(Vec3::new(0.0, hy, 0.0));
    let down_n = xform.transform_vector3(-Vec3::Y).normalize_or_zero();
    for i in 0..segments {
        let a0 = std::f32::consts::TAU * (i as f32) / (segments as f32);
        let a1 = std::f32::consts::TAU * ((i + 1) as f32) / (segments as f32);
        let p0 = xform.transform_point3(Vec3::new(a0.cos() * radius, -hy, a0.sin() * radius));
        let p1 = xform.transform_point3(Vec3::new(a1.cos() * radius, -hy, a1.sin() * radius));
        push_flat_tri(verts, indices, p0, apex, p1, color, params);
        push_tri(verts, indices, base_c, p0, p1, down_n, color, params);
    }
}

fn append_sphere(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    size: Vec3,
    rings: usize,
    segments: usize,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let radii = size * 0.5;
    let inv_radii = Vec3::new(
        1.0 / radii.x.max(1e-4),
        1.0 / radii.y.max(1e-4),
        1.0 / radii.z.max(1e-4),
    );
    let base = verts.len() as u32;
    let push_pt = |verts: &mut Vec<GpuVertex>, u: Vec3| {
        let local = u * radii;
        let world = xform.transform_point3(local);
        let local_n = (u * inv_radii).normalize_or_zero();
        let n = xform.transform_vector3(local_n).normalize_or_zero();
        let uv = triplanar_uv(world, n);
        verts.push(GpuVertex {
            pos: world.to_array(),
            normal: n.to_array(),
            color,
            params,
            uv_tex: [uv[0], uv[1], 0.0, 0.0],
        });
    };

    for r in 0..=rings {
        let phi = -std::f32::consts::FRAC_PI_2 + std::f32::consts::PI * (r as f32) / (rings as f32);
        let (sp, cp) = phi.sin_cos();
        for s in 0..segments {
            let theta = std::f32::consts::TAU * (s as f32) / (segments as f32);
            let (st, ct) = theta.sin_cos();
            push_pt(verts, Vec3::new(cp * ct, sp, cp * st));
        }
    }
    let stride = segments as u32;
    for r in 0..(rings as u32) {
        for s in 0..stride {
            let sn = (s + 1) % stride;
            let i00 = base + r * stride + s;
            let i01 = base + r * stride + sn;
            let i10 = base + (r + 1) * stride + s;
            let i11 = base + (r + 1) * stride + sn;
            indices.extend_from_slice(&[i00, i10, i11, i00, i11, i01]);
        }
    }
}

fn push_line(lines: &mut Vec<LineVertex>, a: Vec3, b: Vec3, color: [f32; 4]) {
    lines.push(LineVertex {
        pos: a.to_array(),
        color,
    });
    lines.push(LineVertex {
        pos: b.to_array(),
        color,
    });
}

fn append_wire_box(lines: &mut Vec<LineVertex>, size: Vec3, xform: Mat4, color: [f32; 4]) {
    let h = size * 0.5;
    let c = [
        xform.transform_point3(Vec3::new(-h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, -h.z)),
        xform.transform_point3(Vec3::new(h.x, h.y, -h.z)),
        xform.transform_point3(Vec3::new(-h.x, h.y, -h.z)),
        xform.transform_point3(Vec3::new(-h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(h.x, -h.y, h.z)),
        xform.transform_point3(Vec3::new(h.x, h.y, h.z)),
        xform.transform_point3(Vec3::new(-h.x, h.y, h.z)),
    ];
    const EDGES: [(usize, usize); 12] = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ];
    for (i, j) in EDGES {
        push_line(lines, c[i], c[j], color);
    }
}

fn append_circle(lines: &mut Vec<LineVertex>, center: Vec3, radius: f32, segments: usize, color: [f32; 4]) {
    for i in 0..segments {
        let a0 = std::f32::consts::TAU * (i as f32) / (segments as f32);
        let a1 = std::f32::consts::TAU * ((i + 1) as f32) / (segments as f32);
        let p0 = center + Vec3::new(a0.cos() * radius, 0.0, a0.sin() * radius);
        let p1 = center + Vec3::new(a1.cos() * radius, 0.0, a1.sin() * radius);
        push_line(lines, p0, p1, color);
    }
}

fn append_object_geometry_at(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    obj: &SceneObject,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
) {
    let size = Vec3::new(obj.size[0] as f32, obj.size[1] as f32, obj.size[2] as f32);
    match obj.kind.as_str() {
        "column" => append_cylinder(verts, indices, size.x * 0.5, size.y, 24, xform, color, params),
        "ramp" => append_ramp(verts, indices, size, xform, color, params),
        "cone" => append_cone(verts, indices, size.x * 0.5, size.y, 24, xform, color, params),
        "sphere" => append_sphere(verts, indices, size, 14, 24, xform, color, params),
        "stairs" => append_stairs(verts, indices, size, xform, color, params),
        "arch" => append_arch(verts, indices, size, xform, color, params),
        "torus" => append_torus(verts, indices, size, 24, 12, xform, color, params),
        _ => append_box(verts, indices, size, xform, color, params),
    }
}

fn append_imported_mesh(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    mesh: &ImportedMesh,
    size: Vec3,
    xform: Mat4,
    color: [f32; 4],
    params: [f32; 4],
    tex_layers: (u32, u32, [f32; 2]),
    flip_uv_v: bool,
) {
    let base = verts.len() as u32;
    let scaled_xform = xform * Mat4::from_scale(size);
    let nmat = scaled_xform.inverse().transpose();
    let (albedo_l, normal_l, uv_scale) = tex_layers;
    for i in 0..mesh.positions.len() {
        let p = scaled_xform.transform_point3(Vec3::from_array(mesh.positions[i]));
        let rn = mesh.normals.get(i).copied().unwrap_or([0.0, 1.0, 0.0]);
        let n = nmat.transform_vector3(Vec3::from_array(rn)).normalize_or_zero();
        let raw_uv = mesh.uvs.get(i).copied().unwrap_or([0.0, 0.0]);
        let v = if flip_uv_v { 1.0 - raw_uv[1] } else { raw_uv[1] };
        verts.push(GpuVertex {
            pos: p.to_array(),
            normal: n.to_array(),
            color,
            params,
            uv_tex: [
                raw_uv[0] * uv_scale[0],
                v * uv_scale[1],
                albedo_l as f32,
                normal_l as f32,
            ],
        });
    }
    for &idx in &mesh.indices {
        indices.push(base + idx);
    }
}

pub struct BuildOptions<'a> {
    pub show_grid: bool,
    pub show_colliders: bool,
    pub show_markers: bool,
    pub wireframe_overlay: bool,
    pub sim_time: Option<f32>,
    pub selected_objects: &'a HashSet<usize>,
    pub measure_points: Option<(Vec3, Option<Vec3>)>,
    pub spline_preview: Option<(&'a [Vec3], Vec<Vec3>)>,
    pub playtest_player: Option<(Vec3, f32, bool)>,
    pub playtest_trail: &'a [Vec3],
    pub show_jump_rings: bool,
    pub show_scale_ref: bool,
    pub scale_ref_pos: Vec3,
    pub brush_reticle: Option<(Vec3, f32, [f32; 4])>,
    pub camera_rail: Option<&'a [(Vec3, Vec3)]>,
    pub ghost_pos: Option<Vec3>,
    pub voxel_preview: Option<(Vec3, Vec3, bool)>,
    pub studio_lights: &'a [StudioLight],
    pub player_gliding: bool,
    pub symmetry_mode: SymmetryMode,
    pub grapple_line: Option<(Vec3, Vec3)>,
    pub playtest_particles: &'a [ActionParticle],
    /// Mapa `nombre_objeto -> ImportedMesh` precargado desde `MeshAssetCache`.
    pub imported_meshes: Option<&'a HashMap<String, ImportedMesh>>,
    /// Mapa `nombre_material -> (albedo_layer, normal_layer, uv_scale)`.
    pub tex_slots: Option<&'a HashMap<String, (u32, u32, [f32; 2])>>,
    pub audio_emitters: &'a [AudioEmitter],
    pub show_audio_gizmos: bool,
    pub mesh_edit: Option<&'a MeshEditState>,
    pub particle_runtime: Option<(&'a ParticleRuntime, Vec3)>,
    pub terrain_reticle: Option<(Vec3, f32)>,
    pub show_navmesh: bool,
    pub nav_grid: Option<&'a NavGrid>,
    pub live_enemies: &'a [LiveEnemy],
    pub opened_doors: Option<&'a HashSet<String>>,
    pub pressed_switches: Option<&'a HashSet<String>>,
    pub collected_items: Option<&'a HashSet<usize>>,
    pub playtest_active: bool,
}

pub fn build_scene_mesh(
    doc: &SceneDocument,
    primary: Option<PickTarget>,
    hidden: &HashSet<String>,
    opts: BuildOptions<'_>,
) -> SceneMeshData {
    let mut verts = Vec::with_capacity(doc.objects.len() * 96);
    let mut indices = Vec::with_capacity(doc.objects.len() * 144);
    let mut lines = Vec::with_capacity(3072);

    let mut min_b = Vec3::splat(f32::INFINITY);
    let mut max_b = Vec3::splat(f32::NEG_INFINITY);

    for (idx, obj) in doc.objects.iter().enumerate() {
        if hidden.contains(&obj.name) {
            continue;
        }
        let base_center = Vec3::new(obj.center[0] as f32, obj.center[1] as f32, obj.center[2] as f32);
        let center = match (opts.sim_time, &obj.mover) {
            (Some(t), Some(mover)) => {
                let s = (t * mover.speed as f32).sin();
                base_center
                    + Vec3::new(
                        mover.offset[0] as f32 * s,
                        mover.offset[1] as f32 * s,
                        mover.offset[2] as f32 * s,
                    )
            }
            _ => base_center,
        };
        let rot = object_rotation(obj.rotation);
        let xform = Mat4::from_rotation_translation(rot, center);
        let half = Vec3::new(obj.size[0] as f32, obj.size[1] as f32, obj.size[2] as f32) * 0.5;
        let extent = half.length();
        min_b = min_b.min(center - Vec3::splat(extent));
        max_b = max_b.max(center + Vec3::splat(extent));

        let mat_idx = obj.effective_material().min(doc.materials.len().saturating_sub(1));
        let mat = &doc.materials[mat_idx];
        let is_selected =
            opts.selected_objects.contains(&idx) || primary == Some(PickTarget::Object(idx));

        let color = if opts.show_colliders {
            if obj.collider {
                surface_color(obj.surface)
            } else {
                [mat.color[0] * 0.45, mat.color[1] * 0.45, mat.color[2] * 0.45, 1.0]
            }
        } else {
            mat.color
        };
        let params = [
            mat.metallic,
            mat.roughness,
            if is_selected { 1.0 } else { 0.0 },
            if obj.collider { 1.0 + obj.surface as f32 } else { 0.0 },
        ];
        let v_start = verts.len();
        let i_start = indices.len();
        let tex_info = opts
            .tex_slots
            .and_then(|m| m.get(&mat.name).copied())
            .unwrap_or((0, 0, [1.0, 1.0]));
        if let Some(em_mesh) = doc.studio.editable_meshes.get(&obj.name) {
            em_mesh.append_editable_mesh(
                half * 2.0,
                xform,
                color,
                params,
                tex_info,
                &mut verts,
                &mut indices,
            );
            if let Some(me) = opts.mesh_edit {
                if me.active && me.target_object.as_deref() == Some(obj.name.as_str()) {
                    em_mesh.append_overlays(half * 2.0, xform, me, &mut lines);
                }
            }
        } else if let Some(im) = opts.imported_meshes.and_then(|m| m.get(&obj.name)) {
            let flip_v = doc
                .studio
                .mesh_bindings
                .get(&obj.name)
                .map(|b| b.flip_uv_v)
                .unwrap_or(false);
            append_imported_mesh(
                &mut verts,
                &mut indices,
                im,
                half * 2.0,
                xform,
                color,
                params,
                tex_info,
                flip_v,
            );
        } else {
            append_object_geometry_at(&mut verts, &mut indices, obj, xform, color, params);
            if !opts.show_colliders && (tex_info.0 > 0 || tex_info.1 > 0) {
                for v in &mut verts[v_start..] {
                    v.uv_tex[0] *= tex_info.2[0];
                    v.uv_tex[1] *= tex_info.2[1];
                    v.uv_tex[2] = tex_info.0 as f32;
                    v.uv_tex[3] = tex_info.1 as f32;
                }
            }
        }

        if opts.wireframe_overlay {
            let wire_col = if is_selected {
                [1.0, 0.85, 0.35, 0.85]
            } else {
                [0.08, 0.12, 0.18, 0.65]
            };
            for tri in indices[i_start..].chunks_exact(3) {
                let p0 = Vec3::from_array(verts[tri[0] as usize].pos);
                let p1 = Vec3::from_array(verts[tri[1] as usize].pos);
                let p2 = Vec3::from_array(verts[tri[2] as usize].pos);
                push_line(&mut lines, p0, p1, wire_col);
                push_line(&mut lines, p1, p2, wire_col);
                push_line(&mut lines, p2, p0, wire_col);
            }
        }

        if is_selected {
            let obb_col = if primary == Some(PickTarget::Object(idx)) {
                [1.0, 0.78, 0.22, 1.0]
            } else {
                [1.0, 0.56, 0.14, 0.85]
            };
            append_wire_box(&mut lines, half * 2.04, xform, obb_col);
        } else if opts.show_colliders && obj.collider {
            append_wire_box(&mut lines, half * 2.01, xform, surface_color(obj.surface));
        }

        if let Some(mover) = &obj.mover {
            let offset = Vec3::new(
                mover.offset[0] as f32,
                mover.offset[1] as f32,
                mover.offset[2] as f32,
            );
            let p_neg = base_center - offset;
            let p_pos = base_center + offset;
            push_line(&mut lines, p_neg, p_pos, [0.22, 0.90, 1.0, 1.0]);
            append_wire_box(
                &mut lines,
                half * 2.0,
                Mat4::from_rotation_translation(rot, p_pos),
                [0.22, 0.90, 1.0, 0.65],
            );
            append_wire_box(
                &mut lines,
                half * 2.0,
                Mat4::from_rotation_translation(rot, p_neg),
                [0.22, 0.90, 1.0, 0.45],
            );
        }
    }

    // Marcadores 3D de Inicio, Meta y Entidades de juego.
    if opts.show_markers {
        let spawn = Vec3::new(
            doc.gameplay.spawn[0] as f32,
            doc.gameplay.spawn[1] as f32,
            doc.gameplay.spawn[2] as f32,
        );
        let spawn_sel = if primary == Some(PickTarget::Spawn) { 1.0 } else { 0.0 };
        let spawn_col = [0.10, 0.85, 0.42, 1.0];
        append_cylinder(&mut verts, &mut indices, 0.34, 1.1, 16, Mat4::from_translation(spawn), spawn_col, [0.1, 0.4, spawn_sel, 0.0]);
        append_sphere(
            &mut verts,
            &mut indices,
            Vec3::splat(0.56),
            10,
            16,
            Mat4::from_translation(spawn + Vec3::new(0.0, 0.72, 0.0)),
            [0.85, 0.98, 0.88, 1.0],
            [0.0, 0.35, spawn_sel, 0.0],
        );
        append_circle(&mut lines, spawn - Vec3::new(0.0, 0.55, 0.0), 0.75, 24, spawn_col);
        if spawn_sel > 0.5 {
            append_wire_box(&mut lines, Vec3::new(0.95, 1.75, 0.95), Mat4::from_translation(spawn + Vec3::new(0.0, 0.25, 0.0)), [1.0, 0.88, 0.35, 1.0]);
        }

        let goal = Vec3::new(
            doc.gameplay.goal[0] as f32,
            doc.gameplay.goal[1] as f32,
            doc.gameplay.goal[2] as f32,
        );
        let goal_r = doc.gameplay.goal_radius as f32;
        let goal_sel = if primary == Some(PickTarget::Goal) { 1.0 } else { 0.0 };
        let goal_col = [1.0, 0.72, 0.12, 1.0];
        append_cylinder(
            &mut verts,
            &mut indices,
            goal_r.clamp(0.4, 1.2) * 0.48,
            0.22,
            24,
            Mat4::from_translation(goal + Vec3::new(0.0, -0.5, 0.0)),
            goal_col,
            [0.85, 0.25, goal_sel, 0.0],
        );
        append_cylinder(
            &mut verts,
            &mut indices,
            0.13,
            3.0,
            16,
            Mat4::from_translation(goal + Vec3::new(0.0, 1.0, 0.0)),
            goal_col,
            [0.85, 0.25, goal_sel, 0.0],
        );
        append_sphere(
            &mut verts,
            &mut indices,
            Vec3::splat(0.72),
            12,
            18,
            Mat4::from_translation(goal + Vec3::new(0.0, 2.65, 0.0)),
            [1.0, 0.88, 0.28, 1.0],
            [0.7, 0.18, goal_sel, 0.0],
        );
        append_circle(&mut lines, goal - Vec3::new(0.0, 0.5, 0.0), goal_r, 36, goal_col);
        append_circle(&mut lines, goal + Vec3::new(0.0, 0.1, 0.0), goal_r * 0.75, 28, [1.0, 0.84, 0.3, 0.7]);
        if goal_sel > 0.5 {
            append_wire_box(&mut lines, Vec3::new(goal_r * 2.0, 3.6, goal_r * 2.0), Mat4::from_translation(goal + Vec3::new(0.0, 1.2, 0.0)), [1.0, 0.88, 0.35, 1.0]);
        }

        let t_anim = opts.sim_time.unwrap_or(0.0);
        for (ei, ent) in doc.entities.iter().enumerate() {
            let pos = Vec3::new(ent.position[0] as f32, ent.position[1] as f32, ent.position[2] as f32);
            let sel = if primary == Some(PickTarget::Entity(ei)) { 1.0 } else { 0.0 };
            let r = ent.radius as f32;
            match ent.kind.as_str() {
                "coin" => {
                    let spin = Quat::from_rotation_y(t_anim * 2.6 + ei as f32 * 0.5)
                        * Quat::from_rotation_x(std::f32::consts::FRAC_PI_2);
                    let bob = if opts.sim_time.is_some() {
                        (t_anim * 3.0 + pos.x).sin() * 0.16
                    } else {
                        0.0
                    };
                    append_torus(
                        &mut verts,
                        &mut indices,
                        Vec3::new(0.95, 0.32, 0.95),
                        18,
                        10,
                        Mat4::from_rotation_translation(spin, pos + Vec3::new(0.0, bob, 0.0)),
                        [1.0, 0.78, 0.10, 1.0],
                        [0.92, 0.20, sel, 0.0],
                    );
                    if sel > 0.5 {
                        append_circle(&mut lines, pos - Vec3::new(0.0, 0.45, 0.0), r, 24, [1.0, 0.9, 0.3, 1.0]);
                    }
                }
                "checkpoint" => {
                    let col = [0.14, 0.82, 0.98, 1.0];
                    append_cylinder(&mut verts, &mut indices, 0.14, 1.8, 12, Mat4::from_translation(pos + Vec3::new(0.0, 0.1, 0.0)), col, [0.15, 0.35, sel, 0.0]);
                    append_cone(&mut verts, &mut indices, 0.36, 0.7, 6, Mat4::from_translation(pos + Vec3::new(0.0, 1.35, 0.0)), [0.40, 0.98, 0.92, 1.0], [0.2, 0.2, sel, 0.0]);
                    append_circle(&mut lines, pos - Vec3::new(0.0, 0.7, 0.0), r, 28, col);
                }
                "teleporter" => {
                    let col = [0.72, 0.26, 1.0, 1.0];
                    let dst = Vec3::new(ent.target[0] as f32, ent.target[1] as f32, ent.target[2] as f32);
                    let dst_sel = if primary == Some(PickTarget::EntityTarget(ei)) { 1.0 } else { 0.0 };
                    let spin = Quat::from_rotation_y(t_anim * 1.4) * Quat::from_rotation_x(std::f32::consts::FRAC_PI_2);
                    append_torus(
                        &mut verts,
                        &mut indices,
                        Vec3::new(1.8, 0.45, 1.8),
                        22,
                        10,
                        Mat4::from_rotation_translation(spin, pos),
                        col,
                        [0.35, 0.2, sel, 0.0],
                    );
                    append_torus(
                        &mut verts,
                        &mut indices,
                        Vec3::new(1.3, 0.25, 1.3),
                        18,
                        8,
                        Mat4::from_translation(dst - Vec3::new(0.0, 0.5, 0.0)),
                        [0.45, 0.75, 1.0, 1.0],
                        [0.25, 0.25, dst_sel, 0.0],
                    );
                    push_line(&mut lines, pos, dst, [0.78, 0.48, 1.0, 0.85]);
                }
                _ => {}
            }
        }

        min_b = min_b.min(spawn - Vec3::ONE).min(goal - Vec3::splat(goal_r));
        max_b = max_b.max(spawn + Vec3::ONE).max(goal + Vec3::splat(goal_r));
    }

    // Rejilla de mundo y ejes RGB en el origen.
    if opts.show_grid {
        let extent = 40i32;
        for i in -extent..=extent {
            let v = i as f32;
            if i == 0 {
                continue;
            }
            let col = if i % 5 == 0 {
                [0.30, 0.34, 0.42, 0.65]
            } else {
                [0.20, 0.23, 0.29, 0.38]
            };
            push_line(&mut lines, Vec3::new(v, 0.0, -(extent as f32)), Vec3::new(v, 0.0, extent as f32), col);
            push_line(&mut lines, Vec3::new(-(extent as f32), 0.0, v), Vec3::new(extent as f32, 0.0, v), col);
        }
        push_line(&mut lines, Vec3::new(-40.0, 0.01, 0.0), Vec3::new(40.0, 0.01, 0.0), [0.88, 0.28, 0.28, 0.85]);
        push_line(&mut lines, Vec3::new(0.0, 0.01, -40.0), Vec3::new(0.0, 0.01, 40.0), [0.28, 0.56, 0.96, 0.85]);
        push_line(&mut lines, Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 6.0, 0.0), [0.28, 0.86, 0.40, 0.90]);
    }

    // Regla 3D interactiva (cruces en A/B, línea directa y catetos horizontal/vertical)
    if let Some((a, opt_b)) = opts.measure_points {
        let col_a = [1.0, 0.35, 0.92, 1.0];
        let col_b = [0.28, 0.96, 1.0, 1.0];
        let s = 0.45;
        push_line(&mut lines, a - Vec3::X * s, a + Vec3::X * s, col_a);
        push_line(&mut lines, a - Vec3::Y * s, a + Vec3::Y * s, col_a);
        push_line(&mut lines, a - Vec3::Z * s, a + Vec3::Z * s, col_a);
        if let Some(b) = opt_b {
            push_line(&mut lines, b - Vec3::X * s, b + Vec3::X * s, col_b);
            push_line(&mut lines, b - Vec3::Y * s, b + Vec3::Y * s, col_b);
            push_line(&mut lines, b - Vec3::Z * s, b + Vec3::Z * s, col_b);
            // Línea directa A -> B
            push_line(&mut lines, a, b, [1.0, 0.88, 0.25, 1.0]);
            // Catetos horizontal y vertical ΔY
            let corner = Vec3::new(b.x, a.y, b.z);
            push_line(&mut lines, a, corner, [0.35, 0.92, 1.0, 0.92]);
            push_line(&mut lines, corner, b, [1.0, 0.42, 0.42, 0.92]);

            // Parábola balística real del salto según `doc.gameplay`
            let analysis = crate::tools::analyze_jump(a, b, &doc.gameplay);
            let arc_col = if analysis.reachable {
                [0.22, 1.0, 0.45, 1.0]
            } else {
                [1.0, 0.28, 0.24, 1.0]
            };
            let g = doc.gameplay.gravity.abs().max(0.1) as f32;
            let v_jump = doc.gameplay.jump_speed.max(0.0) as f32;
            let v_move = doc.gameplay.move_speed.max(0.0) as f32;
            let h_vec = Vec3::new(b.x - a.x, 0.0, b.z - a.z);
            let h_dir = if h_vec.length() > 1e-4 {
                h_vec.normalize()
            } else {
                Vec3::ZERO
            };
            let t_max = if analysis.delta.y <= analysis.max_jump_height {
                let disc = (v_jump * v_jump - 2.0 * g * analysis.delta.y).max(0.0);
                (v_jump + disc.sqrt()) / g
            } else {
                (2.0 * v_jump / g).max(0.3)
            };
            let segs = 24usize;
            let mut prev = a;
            for k in 1..=segs {
                let t = t_max * (k as f32) / (segs as f32);
                let horiz = (v_move * t).min(analysis.horiz_dist.max(0.01));
                let p = a + h_dir * horiz + Vec3::new(0.0, v_jump * t - 0.5 * g * t * t, 0.0);
                push_line(&mut lines, prev, p, arc_col);
                prev = p;
            }
        }
    }

    if let Some((ctrl, curve)) = opts.spline_preview {
        let curve_col = [0.96, 0.66, 0.14, 1.0];
        let ctrl_col = [1.0, 0.86, 0.34, 1.0];
        for w in curve.windows(2) {
            push_line(&mut lines, w[0] + Vec3::Y * 0.08, w[1] + Vec3::Y * 0.08, curve_col);
        }
        for &cp in ctrl {
            let p = cp + Vec3::Y * 0.08;
            let s = 0.32;
            push_line(&mut lines, p - Vec3::X * s, p + Vec3::X * s, ctrl_col);
            push_line(&mut lines, p - Vec3::Z * s, p + Vec3::Z * s, ctrl_col);
            push_line(&mut lines, cp, cp + Vec3::Y * 1.1, ctrl_col);
        }
    }

    if let Some((p, yaw, won)) = opts.playtest_player {
        let body_col = if won {
            [0.98, 0.78, 0.18, 1.0]
        } else {
            [0.24, 0.84, 0.54, 1.0]
        };
        let rot = Quat::from_rotation_y(yaw);
        append_cylinder(
            &mut verts,
            &mut indices,
            0.36,
            1.15,
            16,
            Mat4::from_rotation_translation(rot, p - Vec3::Y * 0.2),
            body_col,
            [0.15, 0.35, 0.0, 1.0],
        );
        append_sphere(
            &mut verts,
            &mut indices,
            Vec3::splat(0.62),
            10,
            16,
            Mat4::from_translation(p + Vec3::Y * 0.62),
            [0.94, 0.96, 0.98, 1.0],
            [0.05, 0.30, 0.0, 1.0],
        );
        // Visor frontal para indicar orientación
        let visor_pos = p + rot * Vec3::new(0.0, 0.62, 0.28);
        append_box(
            &mut verts,
            &mut indices,
            Vec3::new(0.32, 0.11, 0.12),
            Mat4::from_rotation_translation(rot, visor_pos),
            [0.12, 0.14, 0.18, 1.0],
            [0.6, 0.2, 0.0, 1.0],
        );
        append_circle(&mut lines, p - Vec3::Y * 0.88, 0.48, 20, body_col);
        if opts.player_gliding {
            let wing_col = [0.40, 0.92, 1.0, 0.96];
            append_box(
                &mut verts,
                &mut indices,
                Vec3::new(1.9, 0.07, 0.52),
                Mat4::from_rotation_translation(rot, p + Vec3::Y * 1.15),
                wing_col,
                [0.2, 0.25, 0.0, 0.0],
            );
            append_wire_box(&mut lines, Vec3::new(1.96, 0.1, 0.58), Mat4::from_rotation_translation(rot, p + Vec3::Y * 1.15), [1.0, 1.0, 1.0, 0.8]);
        }
    }

    // Estela 3D de la última prueba jugable (Playtest)
    if opts.playtest_trail.len() >= 2 {
        let len = (opts.playtest_trail.len() - 1) as f32;
        for (i, w) in opts.playtest_trail.windows(2).enumerate() {
            let t = (i as f32) / len.max(1.0);
            let col = [
                0.28 + 0.68 * t,
                0.86 - 0.18 * t,
                0.96 - 0.78 * t,
                0.92,
            ];
            push_line(&mut lines, w[0], w[1], col);
            if i % 5 == 0 {
                push_line(&mut lines, w[0], w[0] + Vec3::Y * 0.22, col);
            }
        }
    }

    // Anillo de alcance de salto alrededor del colisionador primario seleccionado
    if opts.show_jump_rings {
        if let Some(PickTarget::Object(idx)) = primary {
            if let Some(obj) = doc.objects.get(idx) {
                if obj.collider && !hidden.contains(&obj.name) {
                    let reach = crate::tools::analyze_jump(Vec3::ZERO, Vec3::ZERO, &doc.gameplay).max_horiz_reach;
                    let base_r = (obj.size[0].max(obj.size[2]) as f32) * 0.5;
                    let top_c = Vec3::new(
                        obj.center[0] as f32,
                        (obj.center[1] + obj.size[1] * 0.5) as f32 + 0.06,
                        obj.center[2] as f32,
                    );
                    append_circle(&mut lines, top_c, base_r + reach, 48, [0.32, 0.90, 0.56, 0.92]);
                    append_circle(&mut lines, top_c, base_r + reach * 0.7, 36, [0.96, 0.76, 0.24, 0.55]);
                }
            }
        }
    }

    // Silueta humana de referencia de 1.80 m para validar proporciones de puertas/escaleras
    if opts.show_scale_ref {
        let b = opts.scale_ref_pos;
        let col = [0.80, 0.90, 1.0, 0.92];
        append_circle(&mut lines, b + Vec3::Y * 0.03, 0.34, 20, col);
        append_wire_box(&mut lines, Vec3::new(0.46, 0.95, 0.28), Mat4::from_translation(b + Vec3::Y * 1.0), col);
        append_circle(&mut lines, b + Vec3::Y * 1.65, 0.16, 16, col);
        push_line(&mut lines, b, b + Vec3::Y * 1.8, [0.38, 0.85, 0.98, 0.75]);
    }

    // Retícula 3D sobre la superficie apuntada (Esculpido / Dispersar / Camino)
    if let Some((hit, rad, col)) = opts.brush_reticle {
        let p = hit + Vec3::Y * 0.08;
        append_circle(&mut lines, p, rad.max(0.25), 36, col);
        append_circle(&mut lines, p, (rad * 0.35).max(0.12), 20, [col[0], col[1], col[2], col[3] * 0.65]);
        push_line(&mut lines, p - Vec3::X * 0.35, p + Vec3::X * 0.35, col);
        push_line(&mut lines, p - Vec3::Z * 0.35, p + Vec3::Z * 0.35, col);
    }

    // Fantasma Speedrun translúcido/luminoso en cian
    if let Some(gp) = opts.ghost_pos {
        let gc = [0.20, 0.92, 1.0, 0.92];
        append_cylinder(&mut verts, &mut indices, 0.30, 1.1, 12, Mat4::from_translation(gp - Vec3::Y * 0.2), [0.16, 0.85, 0.98, 1.0], [0.4, 0.15, 0.0, 0.0]);
        append_circle(&mut lines, gp - Vec3::Y * 0.82, 0.44, 18, gc);
        append_circle(&mut lines, gp + Vec3::Y * 0.62, 0.28, 16, gc);
    }

    // Riel 3D de cámara cinemática (keyframes de la Línea de Tiempo)
    if let Some(rail) = opts.camera_rail {
        if rail.len() >= 2 {
            let rail_col = [0.96, 0.72, 0.22, 0.92];
            for w in rail.windows(2) {
                push_line(&mut lines, w[0].0, w[1].0, rail_col);
            }
            for &(eye, tgt) in rail {
                let fwd = (tgt - eye).normalize_or_zero();
                let right = fwd.cross(Vec3::Y).normalize_or(Vec3::X);
                let up = right.cross(fwd).normalize_or(Vec3::Y);
                let c = eye + fwd * 1.1;
                let w = 0.46;
                let h = 0.28;
                let tl = c - right * w + up * h;
                let tr = c + right * w + up * h;
                let br = c + right * w - up * h;
                let bl = c - right * w - up * h;
                let fc = [0.40, 0.88, 1.0, 0.88];
                push_line(&mut lines, eye, tl, fc);
                push_line(&mut lines, eye, tr, fc);
                push_line(&mut lines, eye, br, fc);
                push_line(&mut lines, eye, bl, fc);
                push_line(&mut lines, tl, tr, fc);
                push_line(&mut lines, tr, br, fc);
                push_line(&mut lines, br, bl, fc);
                push_line(&mut lines, bl, tl, fc);
            }
        }
    }

    // Vista previa fantasma del Constructor Voxel 3D
    if let Some((vc, vsz, is_erase)) = opts.voxel_preview {
        let col = if is_erase {
            [1.0, 0.26, 0.22, 0.98]
        } else {
            [1.0, 0.72, 0.18, 0.96]
        };
        append_wire_box(&mut lines, vsz * 1.02, Mat4::from_translation(vc), col);
        append_wire_box(&mut lines, vsz * 0.94, Mat4::from_translation(vc), [col[0], col[1], col[2], 0.55]);
    }

    // Marcadores 3D de las luces del Estudio de Luces
    for l in opts.studio_lights {
        if !l.enabled {
            continue;
        }
        let lp = Vec3::from_array(l.position);
        let lc = [l.color[0], l.color[1], l.color[2], 1.0];
        append_sphere(&mut verts, &mut indices, Vec3::splat(0.36), 8, 12, Mat4::from_translation(lp), lc, [0.1, 0.15, 0.0, 0.0]);
        push_line(&mut lines, lp - Vec3::X * 0.45, lp + Vec3::X * 0.45, lc);
        push_line(&mut lines, lp - Vec3::Y * 0.45, lp + Vec3::Y * 0.45, lc);
        push_line(&mut lines, lp - Vec3::Z * 0.45, lp + Vec3::Z * 0.45, lc);
        append_circle(&mut lines, lp, l.radius.min(8.0) * 0.28, 24, [lc[0], lc[1], lc[2], 0.35]);
    }

    append_symmetry_guides(&mut lines, opts.symmetry_mode);

    // Terreno continuo (Heightmap + Splatting 4 canales)
    if let Some(hm) = &doc.studio.heightmap {
        if hm.enabled {
            let (hmin, hmax) = hm.append_heightmap_mesh(&mut verts, &mut indices);
            if hmin.is_finite() && hmax.is_finite() {
                min_b = min_b.min(hmin);
                max_b = max_b.max(hmax);
            }
        }
    }
    if let Some((hit, rad)) = opts.terrain_reticle {
        append_circle(&mut lines, hit + Vec3::Y * 0.12, rad.max(0.5), 32, [0.22, 0.94, 0.62, 0.95]);
        append_circle(&mut lines, hit + Vec3::Y * 0.12, (rad * 0.35).max(0.2), 18, [1.0, 0.85, 0.25, 0.85]);
    }
    // Partículas 3D HDR (billboards orientados a la cámara)
    if let Some((pr, eye_pos)) = opts.particle_runtime {
        pr.append_particle_geometry(eye_pos, &mut verts, &mut indices);
    }

    // NavMesh debug overlay
    if opts.show_navmesh {
        if let Some(ng) = opts.nav_grid {
            ng.append_debug_lines(&mut lines);
        }
    }

    // Entidades jugables extendidas v7.0
    let t_ent = opts.sim_time.unwrap_or(0.0);
    for (gi, ge) in doc.studio.game_entities.iter().enumerate() {
        if !ge.enabled {
            continue;
        }
        let gp = Vec3::new(ge.position[0] as f32, ge.position[1] as f32, ge.position[2] as f32);
        let col = [ge.color[0], ge.color[1], ge.color[2], 1.0];
        let collected = opts.collected_items.is_some_and(|s| s.contains(&gi));
        match ge.kind {
            ExtendedEntityKind::Door => {
                let open = opts.opened_doors.is_some_and(|s| s.contains(&ge.tag));
                let lift = if open { ge.size[1] as f32 * 0.9 } else { 0.0 };
                let sz = Vec3::new(ge.size[0] as f32, ge.size[1] as f32, ge.size[2] as f32);
                append_box(&mut verts, &mut indices, sz, Mat4::from_translation(gp + Vec3::Y * lift), col, [0.25, 0.55, 0.0, 0.0]);
                append_wire_box(&mut lines, sz + Vec3::splat(0.06), Mat4::from_translation(gp + Vec3::Y * lift), [1.0, 0.78, 0.25, 0.8]);
            }
            ExtendedEntityKind::Key => {
                if !collected {
                    let spin = Quat::from_rotation_y(t_ent * 2.4 + gi as f32);
                    let bob = (t_ent * 3.0 + gi as f32).sin() * 0.14;
                    append_torus(&mut verts, &mut indices, Vec3::new(0.75, 0.24, 0.75), 14, 8, Mat4::from_rotation_translation(spin, gp + Vec3::Y * (bob + 0.15)), col, [0.95, 0.2, 0.0, 0.0]);
                    append_box(&mut verts, &mut indices, Vec3::new(0.16, 0.65, 0.16), Mat4::from_rotation_translation(spin, gp + Vec3::Y * (bob - 0.3)), col, [0.95, 0.2, 0.0, 0.0]);
                }
            }
            ExtendedEntityKind::Switch => {
                let on = opts.pressed_switches.is_some_and(|s| s.contains(&ge.tag));
                let sw_col = if on { [0.20, 0.94, 0.48, 1.0] } else { [0.96, 0.26, 0.22, 1.0] };
                append_box(&mut verts, &mut indices, Vec3::new(0.85, 0.35, 0.85), Mat4::from_translation(gp - Vec3::Y * 0.35), [0.35, 0.38, 0.44, 1.0], [0.4, 0.5, 0.0, 0.0]);
                let tilt = Quat::from_rotation_z(if on { -0.55 } else { 0.55 });
                append_box(&mut verts, &mut indices, Vec3::new(0.18, 0.85, 0.18), Mat4::from_rotation_translation(tilt, gp + Vec3::Y * 0.12), sw_col, [0.2, 0.3, 0.0, 0.0]);
            }
            ExtendedEntityKind::TriggerZone => {
                if !opts.playtest_active {
                    let sz = Vec3::new(ge.radius * 2.0, ge.size[1] as f32, ge.radius * 2.0);
                    append_wire_box(&mut lines, sz, Mat4::from_translation(gp), [0.22, 0.88, 1.0, 0.85]);
                }
            }
            ExtendedEntityKind::HealthPack => {
                if !collected {
                    append_box(&mut verts, &mut indices, Vec3::new(0.72, 0.52, 0.52), Mat4::from_translation(gp), [0.94, 0.96, 0.98, 1.0], [0.1, 0.4, 0.0, 0.0]);
                    append_box(&mut verts, &mut indices, Vec3::new(0.38, 0.12, 0.58), Mat4::from_translation(gp), col, [0.1, 0.3, 0.0, 0.0]);
                    append_box(&mut verts, &mut indices, Vec3::new(0.12, 0.38, 0.58), Mat4::from_translation(gp), col, [0.1, 0.3, 0.0, 0.0]);
                }
            }
            ExtendedEntityKind::Powerup => {
                if !collected {
                    let spin = Quat::from_rotation_y(t_ent * 2.8) * Quat::from_rotation_x(0.4);
                    append_box(&mut verts, &mut indices, Vec3::splat(0.62), Mat4::from_rotation_translation(spin, gp), col, [0.6, 0.2, 0.0, 0.0]);
                    append_circle(&mut lines, gp - Vec3::Y * 0.5, ge.radius, 20, col);
                }
            }
            ExtendedEntityKind::NpcDialogue => {
                append_cylinder(&mut verts, &mut indices, 0.34, 1.0, 12, Mat4::from_translation(gp - Vec3::Y * 0.15), col, [0.1, 0.5, 0.0, 0.0]);
                append_sphere(&mut verts, &mut indices, Vec3::splat(0.56), 8, 12, Mat4::from_translation(gp + Vec3::Y * 0.62), [0.95, 0.86, 0.72, 1.0], [0.05, 0.5, 0.0, 0.0]);
                if !opts.playtest_active {
                    append_circle(&mut lines, gp - Vec3::Y * 0.65, ge.radius, 24, [0.35, 0.82, 1.0, 0.55]);
                }
            }
            ExtendedEntityKind::Enemy => {
                if !opts.playtest_active {
                    let pose = compute_skeleton_pose(EnemyAiState::Idle, t_ent);
                    append_articulated_enemy(&mut verts, &mut indices, gp, 0.0, col, pose);
                    append_circle(&mut lines, gp - Vec3::Y * 0.85, ge.detect_radius, 28, [0.96, 0.26, 0.24, 0.38]);
                }
            }
        }
    }
    if opts.playtest_active {
        for en in opts.live_enemies {
            if en.state == EnemyAiState::Defeated {
                continue;
            }
            let pose = compute_skeleton_pose(en.state, en.anim_phase);
            append_articulated_enemy(
                &mut verts,
                &mut indices,
                en.pos,
                en.yaw,
                [en.color[0], en.color[1], en.color[2], 1.0],
                pose,
            );
        }
    }

    // Marcadores 3D de emisores de audio espacial
    if opts.show_audio_gizmos {
        for em in opts.audio_emitters {
            if !em.enabled {
                continue;
            }
            let ap = Vec3::new(em.position[0] as f32, em.position[1] as f32, em.position[2] as f32);
            let ac = [0.68, 0.42, 1.0, 0.92];
            append_sphere(
                &mut verts,
                &mut indices,
                Vec3::splat(0.42),
                8,
                12,
                Mat4::from_translation(ap),
                ac,
                [0.2, 0.3, 0.0, 0.0],
            );
            append_circle(&mut lines, ap, em.radius.max(1.0) * 0.5, 28, [0.58, 0.38, 1.0, 0.45]);
            append_circle(&mut lines, ap, em.radius.max(1.0), 36, [0.22, 0.88, 1.0, 0.25]);
        }
    }

    // Cuerda luminosa del gancho de agarre en Playtest v5
    if let Some((a, b)) = opts.grapple_line {
        push_line(&mut lines, a, b, [0.22, 0.96, 1.0, 0.98]);
        let s = 0.35;
        push_line(&mut lines, b - Vec3::X * s, b + Vec3::X * s, [1.0, 0.85, 0.25, 1.0]);
        push_line(&mut lines, b - Vec3::Y * s, b + Vec3::Y * s, [1.0, 0.85, 0.25, 1.0]);
        push_line(&mut lines, b - Vec3::Z * s, b + Vec3::Z * s, [1.0, 0.85, 0.25, 1.0]);
    }
    // Partículas 3D de acción (chispas de monedas, polvo, dash)
    for pt in opts.playtest_particles {
        let r = 0.14 * (pt.life * 2.2).clamp(0.4, 1.4);
        let c = [pt.color[0], pt.color[1], pt.color[2], (pt.life * 2.5).clamp(0.15, 1.0)];
        push_line(&mut lines, pt.pos - Vec3::X * r, pt.pos + Vec3::X * r, c);
        push_line(&mut lines, pt.pos - Vec3::Y * r, pt.pos + Vec3::Y * r, c);
        push_line(&mut lines, pt.pos - Vec3::Z * r, pt.pos + Vec3::Z * r, c);
    }

    let (scene_center, scene_radius) = if min_b.is_finite() && max_b.is_finite() {
        let c = (min_b + max_b) * 0.5;
        let r = ((max_b - min_b).length() * 0.5).clamp(4.0, 120.0);
        (c, r)
    } else {
        (Vec3::ZERO, 12.0)
    };
    let triangle_count = indices.len() / 3;

    SceneMeshData {
        solid_vertices: verts,
        solid_indices: indices,
        line_vertices: lines,
        scene_center,
        scene_radius,
        triangle_count,
    }
}

fn append_articulated_enemy(
    verts: &mut Vec<GpuVertex>,
    indices: &mut Vec<u32>,
    pos: Vec3,
    yaw: f32,
    color: [f32; 4],
    pose: crate::ai_nav::SkeletonPose,
) {
    let base_rot = Quat::from_rotation_y(yaw);
    let root = Mat4::from_rotation_translation(base_rot, pos + Vec3::Y * pose.bob_y);
    let dark = [color[0] * 0.45, color[1] * 0.45, color[2] * 0.45, 1.0];
    append_box(verts, indices, Vec3::new(0.68, 0.78, 0.40), root, color, [0.2, 0.45, 0.0, 0.0]);
    let head_m = root * Mat4::from_rotation_translation(Quat::from_rotation_x(pose.head_nod), Vec3::new(0.0, 0.68, 0.0));
    append_box(verts, indices, Vec3::splat(0.46), head_m, color, [0.2, 0.4, 0.0, 0.0]);
    append_box(verts, indices, Vec3::new(0.32, 0.10, 0.08), head_m * Mat4::from_translation(Vec3::new(0.0, 0.04, 0.24)), [1.0, 0.90, 0.25, 1.0], [0.8, 0.2, 0.0, 0.0]);
    let arm_l = root * Mat4::from_rotation_translation(Quat::from_rotation_x(pose.arm_l_pitch), Vec3::new(-0.48, 0.04, 0.0));
    let arm_r = root * Mat4::from_rotation_translation(Quat::from_rotation_x(pose.arm_r_pitch), Vec3::new(0.48, 0.04, 0.0));
    append_box(verts, indices, Vec3::new(0.22, 0.64, 0.22), arm_l, dark, [0.2, 0.5, 0.0, 0.0]);
    append_box(verts, indices, Vec3::new(0.22, 0.64, 0.22), arm_r, dark, [0.2, 0.5, 0.0, 0.0]);
    let leg_l = root * Mat4::from_rotation_translation(Quat::from_rotation_x(pose.leg_l_pitch), Vec3::new(-0.18, -0.66, 0.0));
    let leg_r = root * Mat4::from_rotation_translation(Quat::from_rotation_x(pose.leg_r_pitch), Vec3::new(0.18, -0.66, 0.0));
    append_box(verts, indices, Vec3::new(0.24, 0.58, 0.24), leg_l, dark, [0.1, 0.6, 0.0, 0.0]);
    append_box(verts, indices, Vec3::new(0.24, 0.58, 0.24), leg_r, dark, [0.1, 0.6, 0.0, 0.0]);
}

/// Extrae hasta 8 luces puntuales dinámicas de la meta, inicio, entidades y superficies activas.
pub fn collect_scene_point_lights(
    doc: &SceneDocument,
    hidden: &HashSet<String>,
    sim_time: Option<f32>,
) -> Vec<crate::gpu_viewport::PointLightData> {
    let mut out = Vec::with_capacity(8);
    let pulse = sim_time.map(|t| 1.0 + 0.14 * (t * 3.2).sin()).unwrap_or(1.0);

    // 1. Meta (luz dorada cálida)
    out.push(crate::gpu_viewport::PointLightData {
        pos_radius: [
            doc.gameplay.goal[0] as f32,
            doc.gameplay.goal[1] as f32 + 1.6,
            doc.gameplay.goal[2] as f32,
            13.0,
        ],
        color_intensity: [1.0, 0.78, 0.28, 1.8 * pulse],
    });

    // 2. Entidades (portales, checkpoints, monedas)
    for ent in &doc.entities {
        if out.len() >= 8 {
            break;
        }
        let (col, rad, inten) = match ent.kind.as_str() {
            "teleporter" => ([0.72, 0.42, 1.0], 10.5, 1.7 * pulse),
            "checkpoint" => ([0.28, 0.80, 1.0], 9.0, 1.45),
            "coin" => ([1.0, 0.84, 0.25], 6.0, 0.95 * pulse),
            _ => continue,
        };
        out.push(crate::gpu_viewport::PointLightData {
            pos_radius: [
                ent.position[0] as f32,
                ent.position[1] as f32 + 0.6,
                ent.position[2] as f32,
                rad,
            ],
            color_intensity: [col[0], col[1], col[2], inten],
        });
    }

    // 3. Superficies de Daño (lava) o Impulso
    for obj in &doc.objects {
        if out.len() >= 8 {
            break;
        }
        if !obj.collider || hidden.contains(&obj.name) {
            continue;
        }
        let (col, inten) = match obj.surface {
            4 => ([1.0, 0.28, 0.14], 1.65 * pulse),
            5 => ([1.0, 0.70, 0.16], 1.25),
            _ => continue,
        };
        out.push(crate::gpu_viewport::PointLightData {
            pos_radius: [
                obj.center[0] as f32,
                obj.center[1] as f32 + obj.size[1] as f32 * 0.5 + 0.8,
                obj.center[2] as f32,
                9.5,
            ],
            color_intensity: [col[0], col[1], col[2], inten],
        });
    }

    out
}

/// Proyecta un punto del mundo a coordenadas de pantalla dentro de `rect`.
pub fn project_point(vp: Mat4, rect: egui::Rect, world: Vec3) -> Option<egui::Pos2> {
    let clip = vp * world.extend(1.0);
    if clip.w <= 0.05 {
        return None;
    }
    let ndc = clip.truncate() / clip.w;
    if ndc.z < -0.2 || ndc.z > 1.2 {
        return None;
    }
    let sx = rect.left() + (ndc.x * 0.5 + 0.5) * rect.width();
    let sy = rect.top() + (0.5 - ndc.y * 0.5) * rect.height();
    Some(egui::Pos2::new(sx, sy))
}

fn ray_triangle(origin: Vec3, dir: Vec3, v0: Vec3, v1: Vec3, v2: Vec3) -> Option<(f32, Vec3)> {
    let e1 = v1 - v0;
    let e2 = v2 - v0;
    let h = dir.cross(e2);
    let a = e1.dot(h);
    if a.abs() < 1e-6 {
        return None;
    }
    let f = 1.0 / a;
    let s = origin - v0;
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
    (t > 0.001).then(|| (t, e1.cross(e2).normalize_or_zero()))
}

fn test_mesh_hit(origin: Vec3, dir: Vec3, verts: &[GpuVertex], indices: &[u32]) -> Option<(f32, Vec3)> {
    let mut best: Option<(f32, Vec3)> = None;
    for tri in indices.chunks_exact(3) {
        let p0 = Vec3::from_array(verts[tri[0] as usize].pos);
        let p1 = Vec3::from_array(verts[tri[1] as usize].pos);
        let p2 = Vec3::from_array(verts[tri[2] as usize].pos);
        if let Some((t, n)) = ray_triangle(origin, dir, p0, p1, p2) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, n));
            }
        }
    }
    best
}

/// Raycast contra colisionadores visibles (excluyendo `exclude_objects`), con respaldo al plano `Y = 0`.
pub fn raycast_surface(
    doc: &SceneDocument,
    origin: Vec3,
    dir: Vec3,
    hidden: &HashSet<String>,
    exclude_objects: &HashSet<usize>,
) -> Option<(Vec3, Vec3)> {
    let dir = dir.normalize_or_zero();
    if dir.length_squared() < 0.5 {
        return None;
    }
    let mut best: Option<(f32, Vec3)> = None;
    let mut tmp_v = Vec::new();
    let mut tmp_i = Vec::new();
    for (idx, obj) in doc.objects.iter().enumerate() {
        if !obj.collider || hidden.contains(&obj.name) || exclude_objects.contains(&idx) {
            continue;
        }
        tmp_v.clear();
        tmp_i.clear();
        append_object_geometry_at(
            &mut tmp_v,
            &mut tmp_i,
            obj,
            object_model_matrix(obj),
            [1.0; 4],
            [0.0; 4],
        );
        if let Some((t, n)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, n));
            }
        }
    }
    if let Some((t, n)) = best {
        return Some((origin + dir * t, n));
    }
    if dir.y.abs() > 1e-4 {
        let t = -origin.y / dir.y;
        if t > 0.001 && t < 500.0 {
            return Some((origin + dir * t, Vec3::Y));
        }
    }
    None
}

pub fn pick_scene(
    doc: &SceneDocument,
    origin: Vec3,
    dir: Vec3,
    hidden: &HashSet<String>,
    locked: &HashSet<String>,
    show_markers: bool,
) -> Option<PickTarget> {
    let dir = dir.normalize_or_zero();
    if dir.length_squared() < 0.5 {
        return None;
    }
    let mut best: Option<(f32, PickTarget)> = None;
    let mut tmp_v = Vec::new();
    let mut tmp_i = Vec::new();

    for (idx, obj) in doc.objects.iter().enumerate() {
        if hidden.contains(&obj.name) || locked.contains(&obj.name) {
            continue;
        }
        tmp_v.clear();
        tmp_i.clear();
        append_object_geometry_at(
            &mut tmp_v,
            &mut tmp_i,
            obj,
            object_model_matrix(obj),
            [1.0; 4],
            [0.0; 4],
        );
        if let Some((t, _)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, PickTarget::Object(idx)));
            }
        }
    }

    if show_markers {
        let spawn = Vec3::new(
            doc.gameplay.spawn[0] as f32,
            doc.gameplay.spawn[1] as f32,
            doc.gameplay.spawn[2] as f32,
        );
        tmp_v.clear();
        tmp_i.clear();
        append_cylinder(&mut tmp_v, &mut tmp_i, 0.45, 1.8, 12, Mat4::from_translation(spawn + Vec3::new(0.0, 0.25, 0.0)), [1.0; 4], [0.0; 4]);
        if let Some((t, _)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, PickTarget::Spawn));
            }
        }

        let goal = Vec3::new(
            doc.gameplay.goal[0] as f32,
            doc.gameplay.goal[1] as f32,
            doc.gameplay.goal[2] as f32,
        );
        tmp_v.clear();
        tmp_i.clear();
        append_cylinder(&mut tmp_v, &mut tmp_i, 0.65, 3.6, 12, Mat4::from_translation(goal + Vec3::new(0.0, 1.2, 0.0)), [1.0; 4], [0.0; 4]);
        if let Some((t, _)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, PickTarget::Goal));
            }
        }

        for (ei, ent) in doc.entities.iter().enumerate() {
            let pos = Vec3::new(ent.position[0] as f32, ent.position[1] as f32, ent.position[2] as f32);
            tmp_v.clear();
            tmp_i.clear();
            append_sphere(&mut tmp_v, &mut tmp_i, Vec3::splat((ent.radius as f32).max(0.65) * 1.4), 6, 8, Mat4::from_translation(pos), [1.0; 4], [0.0; 4]);
            if let Some((t, _)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
                if best.is_none_or(|(bt, _)| t < bt) {
                    best = Some((t, PickTarget::Entity(ei)));
                }
            }
            if ent.kind == "teleporter" {
                let dst = Vec3::new(ent.target[0] as f32, ent.target[1] as f32, ent.target[2] as f32);
                tmp_v.clear();
                tmp_i.clear();
                append_cylinder(&mut tmp_v, &mut tmp_i, 0.85, 0.7, 10, Mat4::from_translation(dst - Vec3::new(0.0, 0.4, 0.0)), [1.0; 4], [0.0; 4]);
                if let Some((t, _)) = test_mesh_hit(origin, dir, &tmp_v, &tmp_i) {
                    if best.is_none_or(|(bt, _)| t < bt) {
                        best = Some((t, PickTarget::EntityTarget(ei)));
                    }
                }
            }
        }
    }

    best.map(|(_, target)| target)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_eight_primitives_generate_valid_indexed_triangles() {
        let doc = SceneDocument::showcase();
        let sel = HashSet::from([0usize, 1usize]);
        let mesh = build_scene_mesh(
            &doc,
            Some(PickTarget::Object(0)),
            &HashSet::new(),
            BuildOptions {
                show_grid: true,
                show_colliders: false,
                show_markers: true,
                wireframe_overlay: true,
                sim_time: Some(1.0),
                selected_objects: &sel,
                measure_points: None,
                spline_preview: None,
                playtest_player: None,
                playtest_trail: &[],
                show_jump_rings: false,
                show_scale_ref: false,
                scale_ref_pos: Vec3::ZERO,
                brush_reticle: None,
                camera_rail: None,
                ghost_pos: None,
                voxel_preview: None,
                studio_lights: &[],
                player_gliding: false,
                symmetry_mode: SymmetryMode::Off,
                grapple_line: None,
                playtest_particles: &[],
                imported_meshes: None,
                tex_slots: None,
                audio_emitters: &[],
                show_audio_gizmos: false,
                mesh_edit: None,
                particle_runtime: None,
                terrain_reticle: None,
                show_navmesh: false,
                nav_grid: None,
                live_enemies: &[],
                opened_doors: None,
                pressed_switches: None,
                collected_items: None,
                playtest_active: false,
            },
        );
        assert!(mesh.triangle_count > 1000);
        assert!(!mesh.line_vertices.is_empty());
        let vlen = mesh.solid_vertices.len() as u32;
        assert!(mesh.solid_indices.iter().all(|&i| i < vlen));
    }

    #[test]
    fn ray_picking_hits_object_and_respects_hidden_and_locked() {
        let doc = SceneDocument::example();
        let origin = Vec3::new(0.0, 10.0, 0.0);
        let dir = Vec3::new(0.0, -1.0, 0.0);
        let hit = pick_scene(&doc, origin, dir, &HashSet::new(), &HashSet::new(), false);
        assert_eq!(hit, Some(PickTarget::Object(0)));

        let mut hidden = HashSet::new();
        hidden.insert("Base".to_string());
        assert_eq!(pick_scene(&doc, origin, dir, &hidden, &HashSet::new(), false), None);

        let mut locked = HashSet::new();
        locked.insert("Base".to_string());
        assert_eq!(pick_scene(&doc, origin, dir, &HashSet::new(), &locked, false), None);
    }

    #[test]
    fn raycast_surface_hits_mesh_and_falls_back_to_zero_plane() {
        let doc = SceneDocument::example();
        let (hit, n) = raycast_surface(
            &doc,
            Vec3::new(0.0, 10.0, 0.0),
            Vec3::new(0.0, -1.0, 0.0),
            &HashSet::new(),
            &HashSet::new(),
        )
        .unwrap();
        assert!((hit.y - 0.5).abs() < 0.01);
        assert!(n.y > 0.9);

        let (ground, gn) = raycast_surface(
            &doc,
            Vec3::new(20.0, 10.0, 20.0),
            Vec3::new(0.0, -1.0, 0.0),
            &HashSet::new(),
            &HashSet::new(),
        )
        .unwrap();
        assert!(ground.y.abs() < 0.01);
        assert!(gn.y > 0.9);
    }

    #[test]
    fn measure_points_emit_ruler_lines_and_project_point_works() {
        let doc = SceneDocument::example();
        let sel = HashSet::new();
        let base_mesh = build_scene_mesh(
            &doc,
            None,
            &HashSet::new(),
            BuildOptions {
                show_grid: false,
                show_colliders: false,
                show_markers: false,
                wireframe_overlay: false,
                sim_time: None,
                selected_objects: &sel,
                measure_points: None,
                spline_preview: None,
                playtest_player: None,
                playtest_trail: &[],
                show_jump_rings: false,
                show_scale_ref: false,
                scale_ref_pos: Vec3::ZERO,
                brush_reticle: None,
                camera_rail: None,
                ghost_pos: None,
                voxel_preview: None,
                studio_lights: &[],
                player_gliding: false,
                symmetry_mode: SymmetryMode::Off,
                grapple_line: None,
                playtest_particles: &[],
                imported_meshes: None,
                tex_slots: None,
                audio_emitters: &[],
                show_audio_gizmos: false,
                mesh_edit: None,
                particle_runtime: None,
                terrain_reticle: None,
                show_navmesh: false,
                nav_grid: None,
                live_enemies: &[],
                opened_doors: None,
                pressed_switches: None,
                collected_items: None,
                playtest_active: false,
            },
        );
        let ruler_mesh = build_scene_mesh(
            &doc,
            None,
            &HashSet::new(),
            BuildOptions {
                show_grid: false,
                show_colliders: false,
                show_markers: false,
                wireframe_overlay: false,
                sim_time: None,
                selected_objects: &sel,
                measure_points: Some((Vec3::ZERO, Some(Vec3::new(3.0, 2.0, -4.0)))),
                spline_preview: None,
                playtest_player: None,
                playtest_trail: &[],
                show_jump_rings: false,
                show_scale_ref: false,
                scale_ref_pos: Vec3::ZERO,
                brush_reticle: None,
                camera_rail: None,
                ghost_pos: None,
                voxel_preview: None,
                studio_lights: &[],
                player_gliding: false,
                symmetry_mode: SymmetryMode::Off,
                grapple_line: None,
                playtest_particles: &[],
                imported_meshes: None,
                tex_slots: None,
                audio_emitters: &[],
                show_audio_gizmos: false,
                mesh_edit: None,
                particle_runtime: None,
                terrain_reticle: None,
                show_navmesh: false,
                nav_grid: None,
                live_enemies: &[],
                opened_doors: None,
                pressed_switches: None,
                collected_items: None,
                playtest_active: false,
            },
        );
        assert!(ruler_mesh.line_vertices.len() > base_mesh.line_vertices.len());

        let trail = [Vec3::ZERO, Vec3::new(1.0, 0.5, 0.0), Vec3::new(2.0, 0.0, 0.0)];
        let extra_mesh = build_scene_mesh(
            &doc,
            Some(PickTarget::Object(0)),
            &HashSet::new(),
            BuildOptions {
                show_grid: false,
                show_colliders: false,
                show_markers: false,
                wireframe_overlay: false,
                sim_time: None,
                selected_objects: &sel,
                measure_points: None,
                spline_preview: None,
                playtest_player: None,
                playtest_trail: &trail,
                show_jump_rings: true,
                show_scale_ref: true,
                scale_ref_pos: Vec3::ZERO,
                brush_reticle: None,
                camera_rail: None,
                ghost_pos: None,
                voxel_preview: None,
                studio_lights: &[],
                player_gliding: false,
                symmetry_mode: SymmetryMode::Off,
                grapple_line: None,
                playtest_particles: &[],
                imported_meshes: None,
                tex_slots: None,
                audio_emitters: &[],
                show_audio_gizmos: false,
                mesh_edit: None,
                particle_runtime: None,
                terrain_reticle: None,
                show_navmesh: false,
                nav_grid: None,
                live_enemies: &[],
                opened_doors: None,
                pressed_switches: None,
                collected_items: None,
                playtest_active: false,
            },
        );
        assert!(extra_mesh.line_vertices.len() > base_mesh.line_vertices.len());

        let view = Mat4::look_at_rh(Vec3::new(0.0, 5.0, 10.0), Vec3::ZERO, Vec3::Y);
        let proj = Mat4::perspective_rh(1.0, 1.0, 0.1, 100.0);
        let rect = egui::Rect::from_min_size(egui::Pos2::ZERO, egui::vec2(800.0, 800.0));
        let p = project_point(proj * view, rect, Vec3::ZERO).unwrap();
        assert!((p.x - 400.0).abs() < 1.0);
        assert!((p.y - 400.0).abs() < 1.0);
    }
}
