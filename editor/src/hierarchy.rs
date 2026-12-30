//! Jerarquía real padre -> hijo (transformación propagada con traslación,
//! rotación Euler ZYX y escala) y Prefabs vinculados propagables en toda la escena.

use crate::generators::{instantiate_custom_prefab, save_custom_prefab, CustomPrefab};
use crate::mesh::object_rotation;
use crate::scene::{SceneDocument, SceneObject};
use crate::studio_ext::PrefabInstanceLink;
use glam::{EulerRot, Quat, Vec3};
use std::collections::{HashMap, HashSet};
use std::path::Path;

pub fn would_create_cycle(doc: &SceneDocument, child: &str, new_parent: &str) -> bool {
    if child == new_parent {
        return true;
    }
    let mut cur = new_parent;
    let mut visited = HashSet::new();
    while let Some(next) = doc.studio.parents.get(cur) {
        if next == child {
            return true;
        }
        if !visited.insert(next.as_str()) {
            return true;
        }
        cur = next.as_str();
    }
    false
}

pub fn set_parent(doc: &mut SceneDocument, child_name: &str, parent_name: &str) -> Result<(), String> {
    if !doc.objects.iter().any(|o| o.name == child_name) {
        return Err(format!("objeto hijo inexistente: '{child_name}'"));
    }
    if !doc.objects.iter().any(|o| o.name == parent_name) {
        return Err(format!("objeto padre inexistente: '{parent_name}'"));
    }
    if would_create_cycle(doc, child_name, parent_name) {
        return Err("no se puede emparentar: crearía un ciclo".into());
    }
    doc.studio
        .parents
        .insert(child_name.to_string(), parent_name.to_string());
    Ok(())
}

pub fn clear_parent(doc: &mut SceneDocument, child_name: &str) {
    doc.studio.parents.remove(child_name);
}

pub fn parent_of<'a>(doc: &'a SceneDocument, child_name: &str) -> Option<&'a str> {
    doc.studio.parents.get(child_name).map(|s| s.as_str())
}

pub fn children_of(doc: &SceneDocument, parent_name: &str) -> Vec<usize> {
    doc.objects
        .iter()
        .enumerate()
        .filter(|(_, o)| doc.studio.parents.get(&o.name).map(|s| s.as_str()) == Some(parent_name))
        .map(|(i, _)| i)
        .collect()
}

#[allow(dead_code)]
pub fn descendants_of(doc: &SceneDocument, parent_name: &str) -> Vec<usize> {
    let mut out = Vec::new();
    let mut visited = HashSet::new();
    let mut stack = vec![parent_name.to_string()];
    visited.insert(parent_name.to_string());
    while let Some(cur) = stack.pop() {
        for idx in children_of(doc, &cur) {
            let name = doc.objects[idx].name.clone();
            if visited.insert(name.clone()) {
                out.push(idx);
                stack.push(name);
            }
        }
    }
    out
}

/// Propaga el delta de traslación, rotación (sobre el pivote `old_center`) y escala
/// del padre hacia todos sus descendientes recursivamente.
pub fn propagate_parent_delta(
    doc: &mut SceneDocument,
    parent_idx: usize,
    old_center: [f64; 3],
    old_rot_deg: [f64; 3],
    old_size: [f64; 3],
    skip_indices: &HashSet<usize>,
) {
    let Some(parent_obj) = doc.objects.get(parent_idx) else {
        return;
    };
    let parent_name = parent_obj.name.clone();
    let new_c = Vec3::new(
        parent_obj.center[0] as f32,
        parent_obj.center[1] as f32,
        parent_obj.center[2] as f32,
    );
    let old_c = Vec3::new(old_center[0] as f32, old_center[1] as f32, old_center[2] as f32);
    let old_q = object_rotation(old_rot_deg);
    let new_q = object_rotation(parent_obj.rotation);
    let delta_q = new_q * old_q.inverse();
    let scale_ratio = Vec3::new(
        (parent_obj.size[0] as f32) / (old_size[0].max(0.01) as f32),
        (parent_obj.size[1] as f32) / (old_size[1].max(0.01) as f32),
        (parent_obj.size[2] as f32) / (old_size[2].max(0.01) as f32),
    );
    let d_pos = new_c - old_c;
    let moved = d_pos.length_squared() > 1e-10;
    let rotated = delta_q.angle_between(Quat::IDENTITY).abs() > 1e-6;
    let scaled = (scale_ratio - Vec3::ONE).length_squared() > 1e-8;
    if !moved && !rotated && !scaled {
        return;
    }

    let mut stack = vec![parent_name.clone()];
    let mut visited = HashSet::new();
    visited.insert(parent_name);
    let mut desc = Vec::new();
    while let Some(cur) = stack.pop() {
        for idx in children_of(doc, &cur) {
            let name = doc.objects[idx].name.clone();
            if visited.insert(name.clone()) {
                if !skip_indices.contains(&idx) {
                    desc.push(idx);
                }
                stack.push(name);
            }
        }
    }

    for idx in desc {
        if let Some(child) = doc.objects.get_mut(idx) {
            let cc = Vec3::new(
                child.center[0] as f32,
                child.center[1] as f32,
                child.center[2] as f32,
            );
            let rel = (cc - old_c) * scale_ratio;
            let nc = new_c + delta_q * rel;
            child.center = [nc.x as f64, nc.y as f64, nc.z as f64];

            if rotated {
                let cq = object_rotation(child.rotation);
                let nq = (delta_q * cq).normalize();
                let (rz, ry, rx) = nq.to_euler(EulerRot::ZYX);
                child.rotation = [
                    rx.to_degrees() as f64,
                    ry.to_degrees() as f64,
                    rz.to_degrees() as f64,
                ];
            }
            if scaled {
                child.size = [
                    (child.size[0] * scale_ratio.x as f64).max(0.05),
                    (child.size[1] * scale_ratio.y as f64).max(0.05),
                    (child.size[2] * scale_ratio.z as f64).max(0.05),
                ];
                if child.kind == "column" || child.kind == "cone" {
                    let avg = 0.5 * (child.size[0] + child.size[2]);
                    child.size[0] = avg;
                    child.size[2] = avg;
                }
            }
        }
    }
}

pub fn on_object_renamed(doc: &mut SceneDocument, old_name: &str, new_name: &str) {
    if old_name == new_name {
        return;
    }
    if let Some(p) = doc.studio.parents.remove(old_name) {
        doc.studio.parents.insert(new_name.to_string(), p);
    }
    for parent in doc.studio.parents.values_mut() {
        if parent == old_name {
            *parent = new_name.to_string();
        }
    }
    if let Some(b) = doc.studio.mesh_bindings.remove(old_name) {
        doc.studio.mesh_bindings.insert(new_name.to_string(), b);
    }
    if let Some(l) = doc.studio.prefab_links.remove(old_name) {
        doc.studio.prefab_links.insert(new_name.to_string(), l);
    }
    if let Some(em) = doc.studio.editable_meshes.remove(old_name) {
        doc.studio.editable_meshes.insert(new_name.to_string(), em);
    }
}

pub fn cleanup_stale_links(doc: &mut SceneDocument) {
    let valid: HashSet<String> = doc.objects.iter().map(|o| o.name.clone()).collect();
    doc.studio
        .parents
        .retain(|child, parent| valid.contains(child) && valid.contains(parent) && child != parent);
    doc.studio.mesh_bindings.retain(|k, _| valid.contains(k));
    doc.studio.prefab_links.retain(|k, _| valid.contains(k));
    doc.studio.editable_meshes.retain(|k, _| valid.contains(k));
}

pub fn instantiate_linked_prefab(
    doc: &mut SceneDocument,
    prefab: &CustomPrefab,
    origin: [f64; 3],
) -> Vec<usize> {
    let created = instantiate_custom_prefab(doc, prefab, origin);
    let mut max_n = 0usize;
    for link in doc.studio.prefab_links.values() {
        if link.prefab_name == prefab.name {
            if let Some(rest) = link.instance_id.rsplit('_').next() {
                if let Ok(v) = rest.parse::<usize>() {
                    max_n = max_n.max(v);
                }
            }
        }
    }
    let inst_id = format!("{}_{}", prefab.name, max_n + 1);
    for (part_idx, &obj_idx) in created.iter().enumerate() {
        if let Some(o) = doc.objects.get(obj_idx) {
            doc.studio.prefab_links.insert(
                o.name.clone(),
                PrefabInstanceLink {
                    prefab_name: prefab.name.clone(),
                    instance_id: inst_id.clone(),
                    part_index: part_idx,
                },
            );
        }
    }
    created
}

/// Toma la instancia de prefab vinculada del objeto `selected_idx`, guarda su estado
/// en disco y propaga propiedades + offsets relativos a todas las demás instancias
/// del mismo prefab en la escena.
pub fn propagate_prefab_from_selection(
    doc: &mut SceneDocument,
    selected_idx: usize,
    engine_root: &Path,
) -> Result<usize, String> {
    let sel_name = doc
        .objects
        .get(selected_idx)
        .ok_or("no hay objeto seleccionado")?
        .name
        .clone();
    let link = doc
        .studio
        .prefab_links
        .get(&sel_name)
        .cloned()
        .ok_or("el objeto seleccionado no pertenece a un prefab vinculado")?;

    let mut source_parts: Vec<(usize, usize)> = doc
        .objects
        .iter()
        .enumerate()
        .filter_map(|(idx, o)| {
            let l = doc.studio.prefab_links.get(&o.name)?;
            if l.prefab_name == link.prefab_name && l.instance_id == link.instance_id {
                Some((l.part_index, idx))
            } else {
                None
            }
        })
        .collect();
    source_parts.sort_by_key(|&(pi, _)| pi);
    if source_parts.is_empty() {
        return Err("instancia de prefab sin partes".into());
    }
    let src_objs: Vec<SceneObject> = source_parts
        .iter()
        .map(|&(_, idx)| doc.objects[idx].clone())
        .collect();
    save_custom_prefab(engine_root, &link.prefab_name, &src_objs)?;

    let anchor_src = src_objs[0].center;
    let mut other_instances: HashMap<String, Vec<(usize, usize)>> = HashMap::new();
    for (idx, o) in doc.objects.iter().enumerate() {
        if let Some(l) = doc.studio.prefab_links.get(&o.name) {
            if l.prefab_name == link.prefab_name && l.instance_id != link.instance_id {
                other_instances
                    .entry(l.instance_id.clone())
                    .or_default()
                    .push((l.part_index, idx));
            }
        }
    }

    let mut updated_instances = 0usize;
    for (_inst_id, mut parts) in other_instances {
        parts.sort_by_key(|&(pi, _)| pi);
        let anchor_dst = parts
            .first()
            .and_then(|&(_, idx)| doc.objects.get(idx))
            .map(|o| o.center)
            .unwrap_or([0.0, 0.0, 0.0]);
        for (pi, obj_idx) in parts {
            if let (Some(src), Some(dst)) = (src_objs.get(pi), doc.objects.get_mut(obj_idx)) {
                let rel = [
                    src.center[0] - anchor_src[0],
                    src.center[1] - anchor_src[1],
                    src.center[2] - anchor_src[2],
                ];
                dst.kind = src.kind.clone();
                dst.size = src.size;
                dst.material = src.material;
                dst.collider = src.collider;
                dst.surface = src.surface;
                dst.surface_param = src.surface_param;
                dst.rotation = src.rotation;
                dst.center = [
                    anchor_dst[0] + rel[0],
                    anchor_dst[1] + rel[1],
                    anchor_dst[2] + rel[2],
                ];
            }
        }
        updated_instances += 1;
    }
    Ok(updated_instances)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    #[test]
    fn parenting_prevents_cycles_and_propagates_translation_and_rotation() {
        let mut doc = SceneDocument::example();
        doc.objects.push(SceneObject::new("Hijo", "box", [2.0, 1.0, 0.0], [1.0, 1.0, 1.0]));
        let base_idx = 0;
        let child_idx = doc.objects.len() - 1;
        set_parent(&mut doc, "Hijo", "Base").expect("parent");
        assert!(set_parent(&mut doc, "Base", "Hijo").is_err());

        let old_c = doc.objects[base_idx].center;
        let old_r = doc.objects[base_idx].rotation;
        let old_s = doc.objects[base_idx].size;
        doc.objects[base_idx].center = [10.0, 0.0, 0.0];
        doc.objects[base_idx].rotation = [0.0, 90.0, 0.0];
        propagate_parent_delta(&mut doc, base_idx, old_c, old_r, old_s, &HashSet::new());

        let nc = doc.objects[child_idx].center;
        assert!((nc[0] - 10.0).abs() < 1e-3, "got x={}", nc[0]);
        assert!((nc[2] + 2.0).abs() < 1e-3, "got z={}", nc[2]);
    }

    #[test]
    fn rename_and_cleanup_keep_links_consistent() {
        let mut doc = SceneDocument::example();
        set_parent(&mut doc, "Pilar", "Base").unwrap();
        on_object_renamed(&mut doc, "Base", "Plataforma");
        assert_eq!(parent_of(&doc, "Pilar"), Some("Plataforma"));
        doc.objects.remove(0);
        cleanup_stale_links(&mut doc);
        assert!(doc.studio.parents.is_empty());
    }

    #[test]
    fn linked_prefab_propagates_changes_to_siblings() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or(Duration::from_secs(1))
            .as_nanos();
        let root = std::env::temp_dir().join(format!("arco_prefab_prop_{nanos}"));
        let mut doc = SceneDocument::example();
        let prefab = CustomPrefab {
            name: "FarolTest".into(),
            objects: vec![
                SceneObject::new("Poste", "box", [0.0, 1.0, 0.0], [0.4, 2.0, 0.4]),
                SceneObject::new("Foco", "sphere", [0.0, 2.3, 0.0], [0.6, 0.6, 0.6]),
            ],
        };
        let a = instantiate_linked_prefab(&mut doc, &prefab, [0.0, 0.0, 0.0]);
        let b = instantiate_linked_prefab(&mut doc, &prefab, [10.0, 0.0, 0.0]);
        doc.objects[a[0]].size = [0.8, 3.5, 0.8];
        doc.objects[a[0]].material = Some(9);
        let updated = propagate_prefab_from_selection(&mut doc, a[0], &root).expect("propagate");
        assert_eq!(updated, 1);
        assert_eq!(doc.objects[b[0]].size, [0.8, 3.5, 0.8]);
        assert_eq!(doc.objects[b[0]].material, Some(9));
        let _ = std::fs::remove_dir_all(&root);
    }
}
