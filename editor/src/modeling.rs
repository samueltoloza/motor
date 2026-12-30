//! Modelador arquitectónico / CSG paramétrico para `arco-editor` v1.5:
//! - `hollow_room`: convierte una caja en habitación hueca (suelo + techo + 4 paredes, puerta opcional).
//! - `carve_opening`: recorta vano de puerta o ventana en un muro respetando su rotación local.
//! - `add_railings`: añade 4 barandillas/parapetos perimetrales sobre una plataforma.
//! - `connect_two_objects`: tiende un puente horizontal o escalera/rampa entre 2 objetos.
//! - `merge_bounding_box`: fusiona múltiples objetos en su AABB combinada.

use crate::mesh::object_rotation;
use crate::scene::{SceneDocument, SceneObject};
use glam::{EulerRot, Quat, Vec3};

fn make_local_piece(
    name: String,
    base: &SceneObject,
    local_offset: Vec3,
    size: [f64; 3],
) -> SceneObject {
    let rot = object_rotation(base.rotation);
    let world_pos = Vec3::new(
        base.center[0] as f32,
        base.center[1] as f32,
        base.center[2] as f32,
    ) + rot * local_offset;
    let mut o = SceneObject::new(name, "box", [world_pos.x as f64, world_pos.y as f64, world_pos.z as f64], size);
    o.rotation = base.rotation;
    o.material = base.material;
    o.collider = base.collider;
    o.surface = base.surface;
    o.group = base.group.clone();
    o
}

fn replace_at_index(doc: &mut SceneDocument, idx: usize, pieces: Vec<SceneObject>) -> Vec<usize> {
    if pieces.is_empty() {
        return Vec::new();
    }
    let mut created = Vec::with_capacity(pieces.len());
    let mut iter = pieces.into_iter();
    if let Some(first) = iter.next() {
        let old_name = doc.objects[idx].name.clone();
        let new_name = first.name.clone();
        doc.objects[idx] = first;
        for node in &mut doc.nodes {
            if node.target == old_name {
                node.target = new_name.clone();
            }
        }
        created.push(idx);
    }
    for p in iter {
        created.push(doc.objects.len());
        doc.objects.push(p);
    }
    created
}

/// Convierte un bloque sólido (`box`) en una habitación hueca (suelo, techo y 4 paredes).
pub fn hollow_room(
    doc: &mut SceneDocument,
    idx: usize,
    wall_thickness: f64,
    carve_door: bool,
) -> Result<Vec<usize>, String> {
    let base = doc
        .objects
        .get(idx)
        .cloned()
        .ok_or_else(|| "índice de objeto fuera de rango".to_string())?;
    let sx = base.size[0];
    let sy = base.size[1];
    let sz = base.size[2];
    if sx < 1.2 || sy < 1.2 || sz < 1.2 {
        return Err("el bloque debe medir al menos 1.2m en cada eje para ahuecarse".into());
    }
    let t = wall_thickness.clamp(0.15, (sx.min(sy).min(sz) * 0.25).max(0.15));
    let inner_h = (sy - 2.0 * t).max(0.4);
    let inner_z = (sz - 2.0 * t).max(0.4);

    let mut pieces = Vec::new();
    let base_name = base.name.clone();

    // Suelo y techo
    pieces.push(make_local_piece(
        format!("{base_name}_Suelo"),
        &base,
        Vec3::new(0.0, (-sy * 0.5 + t * 0.5) as f32, 0.0),
        [sx, t, sz],
    ));
    pieces.push(make_local_piece(
        doc.unique_name(&format!("{base_name}_Techo")),
        &base,
        Vec3::new(0.0, (sy * 0.5 - t * 0.5) as f32, 0.0),
        [sx, t, sz],
    ));
    // Pared trasera (-Z)
    pieces.push(make_local_piece(
        doc.unique_name(&format!("{base_name}_MuroN")),
        &base,
        Vec3::new(0.0, 0.0, (-sz * 0.5 + t * 0.5) as f32),
        [sx, inner_h, t],
    ));
    // Paredes laterales (-X, +X)
    pieces.push(make_local_piece(
        doc.unique_name(&format!("{base_name}_MuroO")),
        &base,
        Vec3::new((-sx * 0.5 + t * 0.5) as f32, 0.0, 0.0),
        [t, inner_h, inner_z],
    ));
    pieces.push(make_local_piece(
        doc.unique_name(&format!("{base_name}_MuroE")),
        &base,
        Vec3::new((sx * 0.5 - t * 0.5) as f32, 0.0, 0.0),
        [t, inner_h, inner_z],
    ));

    // Pared frontal (+Z), con o sin puerta
    let fz = (sz * 0.5 - t * 0.5) as f32;
    if carve_door && sx >= 2.0 && inner_h >= 1.6 {
        let door_w = (sx * 0.34).clamp(1.0, (sx - 2.0 * t - 0.3).max(1.0));
        let door_h = (inner_h * 0.72).clamp(1.2, (inner_h - 0.25).max(1.2));
        let side_w = ((sx - door_w) * 0.5).max(0.15);
        let lintel_h = (inner_h - door_h).max(0.15);
        let y_bot = -inner_h * 0.5;

        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_JambaI")),
            &base,
            Vec3::new((-(door_w + side_w) * 0.5) as f32, 0.0, fz),
            [side_w, inner_h, t],
        ));
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_JambaD")),
            &base,
            Vec3::new(((door_w + side_w) * 0.5) as f32, 0.0, fz),
            [side_w, inner_h, t],
        ));
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_Dintel")),
            &base,
            Vec3::new(0.0, (y_bot + door_h + lintel_h * 0.5) as f32, fz),
            [door_w, lintel_h, t],
        ));
    } else {
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_MuroS")),
            &base,
            Vec3::new(0.0, 0.0, fz),
            [sx, inner_h, t],
        ));
    }

    // Evitar nombres duplicados con objetos previos (salvo el propio `idx`)
    for (i, p) in pieces.iter_mut().enumerate() {
        if i > 0 && doc.objects.iter().enumerate().any(|(oi, o)| oi != idx && o.name == p.name) {
            p.name = doc.unique_name(&format!("{base_name}_p"));
        }
    }
    Ok(replace_at_index(doc, idx, pieces))
}

/// Recorta un vano de puerta o ventana sobre el eje horizontal más ancho de un muro.
pub fn carve_opening(
    doc: &mut SceneDocument,
    idx: usize,
    is_window: bool,
) -> Result<Vec<usize>, String> {
    let base = doc
        .objects
        .get(idx)
        .cloned()
        .ok_or_else(|| "índice de objeto fuera de rango".to_string())?;
    let width_axis = if base.size[0] >= base.size[2] { 0 } else { 2 };
    let w = base.size[width_axis];
    let h = base.size[1];
    if w < 1.2 || h < 1.4 {
        return Err("el muro debe medir al menos 1.2m de ancho y 1.4m de alto".into());
    }

    let open_w = (w * 0.40).clamp(0.7, (w - 0.5).max(0.7));
    let side_w = ((w - open_w) * 0.5).max(0.15);
    let side_off = (open_w + side_w) * 0.5;
    let base_name = base.name.clone();

    let mut pieces = Vec::new();
    let make_size = |along_w: f64, along_h: f64| -> [f64; 3] {
        let mut s = base.size;
        s[width_axis] = along_w;
        s[1] = along_h;
        s
    };
    let make_off = |along_w: f64, along_y: f64| -> Vec3 {
        let mut v = Vec3::ZERO;
        v[width_axis] = along_w as f32;
        v.y = along_y as f32;
        v
    };

    pieces.push(make_local_piece(
        format!("{base_name}_Izq"),
        &base,
        make_off(-side_off, 0.0),
        make_size(side_w, h),
    ));
    pieces.push(make_local_piece(
        doc.unique_name(&format!("{base_name}_Der")),
        &base,
        make_off(side_off, 0.0),
        make_size(side_w, h),
    ));

    if is_window {
        let sill_h = (h * 0.30).max(0.2);
        let lintel_h = (h * 0.24).max(0.2);
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_Ant")),
            &base,
            make_off(0.0, -h * 0.5 + sill_h * 0.5),
            make_size(open_w, sill_h),
        ));
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_Lin")),
            &base,
            make_off(0.0, h * 0.5 - lintel_h * 0.5),
            make_size(open_w, lintel_h),
        ));
    } else {
        let door_h = (h * 0.72).clamp(1.0, (h - 0.25).max(1.0));
        let lintel_h = (h - door_h).max(0.18);
        pieces.push(make_local_piece(
            doc.unique_name(&format!("{base_name}_Lin")),
            &base,
            make_off(0.0, h * 0.5 - lintel_h * 0.5),
            make_size(open_w, lintel_h),
        ));
    }

    Ok(replace_at_index(doc, idx, pieces))
}

/// Añade 4 barandillas/parapetos perimetrales sobre la cara superior del objeto.
pub fn add_railings(doc: &mut SceneDocument, idx: usize, height: f64) -> Result<Vec<usize>, String> {
    let base = doc
        .objects
        .get(idx)
        .cloned()
        .ok_or_else(|| "índice de objeto fuera de rango".to_string())?;
    let sx = base.size[0];
    let sy = base.size[1];
    let sz = base.size[2];
    if sx < 0.8 || sz < 0.8 {
        return Err("la plataforma es demasiado pequeña para añadir barandillas".into());
    }
    let h = height.clamp(0.3, 4.0);
    let t = (sx.min(sz) * 0.08).clamp(0.12, 0.35);
    let y = (sy * 0.5 + h * 0.5) as f32;
    let bname = base.name.clone();

    let defs = [
        ("N", Vec3::new(0.0, y, (-sz * 0.5 + t * 0.5) as f32), [sx, h, t]),
        ("S", Vec3::new(0.0, y, (sz * 0.5 - t * 0.5) as f32), [sx, h, t]),
        ("O", Vec3::new((-sx * 0.5 + t * 0.5) as f32, y, 0.0), [t, h, (sz - 2.0 * t).max(0.2)]),
        ("E", Vec3::new((sx * 0.5 - t * 0.5) as f32, y, 0.0), [t, h, (sz - 2.0 * t).max(0.2)]),
    ];
    let mut created = Vec::with_capacity(4);
    for (suffix, off, size) in defs {
        let mut o = make_local_piece(doc.unique_name(&format!("{bname}_Bar{suffix}_")), &base, off, size);
        o.collider = true;
        created.push(doc.objects.len());
        doc.objects.push(o);
    }
    Ok(created)
}

/// Conecta 2 objetos con un puente horizontal o una escalera/rampa orientada exactamente.
pub fn connect_two_objects(
    doc: &mut SceneDocument,
    idx_a: usize,
    idx_b: usize,
    steps_if_sloped: bool,
) -> Result<Vec<usize>, String> {
    if idx_a == idx_b {
        return Err("selecciona dos objetos distintos para conectarlos".into());
    }
    let a = doc
        .objects
        .get(idx_a)
        .ok_or_else(|| "índice A fuera de rango".to_string())?;
    let b = doc
        .objects
        .get(idx_b)
        .ok_or_else(|| "índice B fuera de rango".to_string())?;

    let top_a = Vec3::new(a.center[0] as f32, (a.center[1] + a.size[1] * 0.5) as f32, a.center[2] as f32);
    let top_b = Vec3::new(b.center[0] as f32, (b.center[1] + b.size[1] * 0.5) as f32, b.center[2] as f32);
    let diff = top_b - top_a;
    let horiz = Vec3::new(diff.x, 0.0, diff.z);
    let dist_xz = horiz.length();
    if dist_xz < 0.25 {
        return Err("los dos objetos están demasiado cerca en XZ para tender un puente".into());
    }

    let dir_xz = horiz / dist_xz;
    let yaw_deg = (-dir_xz.x.atan2(dir_xz.z)).to_degrees() as f64;
    let width = ((a.size[0].min(a.size[2]) + b.size[0].min(b.size[2])) * 0.35).clamp(1.2, 4.0);
    let mat = a.material;
    let grp = a.group.clone();
    let dy = diff.y.abs();

    if steps_if_sloped && dy > 0.35 {
        let count = ((dy / 0.40).ceil() as usize).clamp(3, 28);
        let step_len = (dist_xz / count as f32).max(0.45) as f64;
        let step_h = (dy / count as f32).max(0.18) as f64;
        let mut created = Vec::with_capacity(count);
        for i in 0..count {
            let t = (i as f32 + 0.5) / (count as f32);
            let p = top_a.lerp(top_b, t);
            let name = doc.unique_name("PuentePaso_");
            let mut o = SceneObject::new(
                name,
                "box",
                [p.x as f64, p.y as f64 - step_h * 0.5, p.z as f64],
                [width, step_h, step_len * 1.15],
            );
            o.rotation = [0.0, -yaw_deg, 0.0];
            o.material = mat;
            o.group = grp.clone();
            created.push(doc.objects.len());
            doc.objects.push(o);
        }
        return Ok(created);
    }

    // Puente o rampa inclinada única
    let mid = (top_a + top_b) * 0.5;
    let span = diff.length() as f64;
    let pitch_deg = diff.y.atan2(dist_xz).to_degrees() as f64;
    let rot_q = Quat::from_euler(
        EulerRot::ZYX,
        0.0,
        dir_xz.x.atan2(dir_xz.z),
        -pitch_deg.to_radians() as f32,
    );
    let (rz, ry, rx) = rot_q.to_euler(EulerRot::ZYX);
    let name = doc.unique_name("Puente_");
    let mut o = SceneObject::new(
        name,
        "box",
        [mid.x as f64, mid.y as f64 - 0.18, mid.z as f64],
        [width, 0.36, span.max(0.5)],
    );
    o.rotation = [
        rx.to_degrees() as f64,
        ry.to_degrees() as f64,
        rz.to_degrees() as f64,
    ];
    o.material = mat;
    o.group = grp;
    let idx = doc.objects.len();
    doc.objects.push(o);
    Ok(vec![idx])
}

/// Fusiona varios objetos en una sola caja AABB combinada.
pub fn merge_bounding_box(doc: &mut SceneDocument, indices: &[usize]) -> Result<usize, String> {
    if indices.len() < 2 {
        return Err("selecciona al menos 2 objetos para fusionar su AABB".into());
    }
    let mut sorted = indices.to_vec();
    sorted.sort_unstable();
    sorted.dedup();

    let mut min_p = Vec3::splat(f32::INFINITY);
    let mut max_p = Vec3::splat(f32::NEG_INFINITY);
    let mut template = None;

    for &i in &sorted {
        let Some(o) = doc.objects.get(i) else { continue };
        if template.is_none() {
            template = Some(o.clone());
        }
        let rot = object_rotation(o.rotation);
        let c = Vec3::new(o.center[0] as f32, o.center[1] as f32, o.center[2] as f32);
        let h = Vec3::new(o.size[0] as f32, o.size[1] as f32, o.size[2] as f32) * 0.5;
        for sx in [-1.0_f32, 1.0] {
            for sy in [-1.0_f32, 1.0] {
                for sz in [-1.0_f32, 1.0] {
                    let wp = c + rot * Vec3::new(h.x * sx, h.y * sy, h.z * sz);
                    min_p = min_p.min(wp);
                    max_p = max_p.max(wp);
                }
            }
        }
    }

    let tpl = template.ok_or_else(|| "no hay objetos válidos para fusionar".to_string())?;
    let center = (min_p + max_p) * 0.5;
    let size = (max_p - min_p).max(Vec3::splat(0.1));

    let removed_names: Vec<String> = sorted
        .iter()
        .filter_map(|&i| doc.objects.get(i).map(|o| o.name.clone()))
        .collect();
    for &i in sorted.iter().rev() {
        if i < doc.objects.len() {
            doc.objects.remove(i);
        }
    }
    doc.nodes.retain(|n| !removed_names.contains(&n.target));

    let mut merged = SceneObject::new(
        doc.unique_name(&format!("{}_Merged", tpl.name)),
        "box",
        [center.x as f64, center.y as f64, center.z as f64],
        [size.x as f64, size.y as f64, size.z as f64],
    );
    merged.material = tpl.material;
    merged.group = tpl.group;
    merged.collider = tpl.collider;
    merged.surface = tpl.surface;
    let new_idx = doc.objects.len();
    doc.objects.push(merged);
    Ok(new_idx)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hollow_room_with_door_produces_valid_geometry() {
        let mut doc = SceneDocument::example();
        let idx = doc.objects.len();
        doc.objects.push(SceneObject::new("Cuarto", "box", [0.0, 2.0, 0.0], [6.0, 4.0, 6.0]));
        let created = hollow_room(&mut doc, idx, 0.3, true).unwrap();
        assert_eq!(created.len(), 8); // suelo + techo + 3 muros + 2 jambas + dintel
        assert!(doc.validate().is_ok());
    }

    #[test]
    fn carve_opening_window_and_door_work() {
        let mut doc = SceneDocument::example();
        let idx = doc.objects.len();
        doc.objects.push(SceneObject::new("MuroA", "box", [0.0, 2.0, 0.0], [6.0, 3.0, 0.5]));
        let door = carve_opening(&mut doc, idx, false).unwrap();
        assert_eq!(door.len(), 3);
        let idx2 = doc.objects.len();
        doc.objects.push(SceneObject::new("MuroB", "box", [0.0, 2.0, 4.0], [6.0, 3.0, 0.5]));
        let win = carve_opening(&mut doc, idx2, true).unwrap();
        assert_eq!(win.len(), 4);
        assert!(doc.validate().is_ok());
    }

    #[test]
    fn add_railings_and_connect_and_merge_succeed() {
        let mut doc = SceneDocument::example();
        let i0 = doc.objects.len();
        doc.objects.push(SceneObject::new("PlatA", "box", [0.0, 0.0, 0.0], [4.0, 1.0, 4.0]));
        let i1 = doc.objects.len();
        doc.objects.push(SceneObject::new("PlatB", "box", [8.0, 2.0, 0.0], [4.0, 1.0, 4.0]));
        let rails = add_railings(&mut doc, i0, 1.0).unwrap();
        assert_eq!(rails.len(), 4);
        let steps = connect_two_objects(&mut doc, i0, i1, true).unwrap();
        assert!(steps.len() >= 3);
        let merged = merge_bounding_box(&mut doc, &[i0, i1]).unwrap();
        assert!(merged < doc.objects.len());
        assert!(doc.validate().is_ok());
    }
}
