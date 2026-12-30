//! Asistentes de mecánicas jugables en 1 clic (`logic_studio`) para `arco-editor` v2.0.
//! Inserta sistemas listos para jugar: ascensores sincronizados, par de portales A↔B,
//! pasillo de trampas, cadena de trampolines calibrada con gravedad y arena de jefe.

use crate::scene::{GameplayEntity, MoverSpec, SceneDocument, SceneObject};

pub fn add_sync_elevators(doc: &mut SceneDocument, origin: [f64; 3]) -> Vec<usize> {
    let mut created = Vec::new();
    for i in 0..3 {
        let mut p = SceneObject::new(
            doc.unique_name("Ascensor_"),
            "box",
            [origin[0] + (i as f64 - 1.0) * 4.5, origin[1] + 0.5 + (i as f64) * 1.1, origin[2]],
            [3.2, 0.6, 3.2],
        );
        p.mover = Some(MoverSpec {
            offset: [0.0, 2.2 + (i as f64) * 0.6, 0.0],
            speed: 1.15 + (i as f64) * 0.35,
        });
        p.material = Some(9.min(doc.materials.len().saturating_sub(1)));
        p.group = "Mecanicas".into();
        created.push(doc.objects.len());
        doc.objects.push(p);
    }
    created
}

pub fn add_portal_pair(doc: &mut SceneDocument, origin: [f64; 3]) -> (Vec<usize>, Vec<usize>) {
    let mut objs = Vec::new();
    let mut ents = Vec::new();
    let pos_a = [origin[0] - 4.5, origin[1] + 1.4, origin[2]];
    let pos_b = [origin[0] + 4.5, origin[1] + 1.4, origin[2]];

    for (tag, p) in [("A", pos_a), ("B", pos_b)] {
        let mut arch = SceneObject::new(
            doc.unique_name(&format!("MarcoPortal{tag}_")),
            "arch",
            [p[0], origin[1] + 1.8, p[2]],
            [3.2, 3.6, 0.9],
        );
        arch.collider = false;
        arch.material = Some(7.min(doc.materials.len().saturating_sub(1)));
        arch.group = "Portales".into();
        objs.push(doc.objects.len());
        doc.objects.push(arch);
    }
    let ea = doc.entities.len();
    doc.entities.push(GameplayEntity {
        name: doc.unique_entity_name("PortalA_"),
        kind: "teleporter".into(),
        position: pos_a,
        radius: 1.3,
        target: [pos_b[0], pos_b[1] + 0.3, pos_b[2] + 1.8],
    });
    ents.push(ea);
    let eb = doc.entities.len();
    doc.entities.push(GameplayEntity {
        name: doc.unique_entity_name("PortalB_"),
        kind: "teleporter".into(),
        position: pos_b,
        radius: 1.3,
        target: [pos_a[0], pos_a[1] + 0.3, pos_a[2] + 1.8],
    });
    ents.push(eb);
    (objs, ents)
}

pub fn add_timed_trap_corridor(doc: &mut SceneDocument, origin: [f64; 3]) -> Vec<usize> {
    let mut created = Vec::new();
    for i in 0..5 {
        let z = origin[2] - (i as f64) * 3.2;
        let is_trap = i % 2 == 1;
        let mut seg = SceneObject::new(
            doc.unique_name(if is_trap { "TrampaPiso_" } else { "IslaSegura_" }),
            "box",
            [origin[0], origin[1], z],
            [4.5, 0.6, 2.8],
        );
        if is_trap {
            seg.surface = 4;
            seg.surface_param = 20;
            seg.material = Some(10.min(doc.materials.len().saturating_sub(1)));
        } else {
            seg.material = Some(3.min(doc.materials.len().saturating_sub(1)));
        }
        seg.group = "Mecanicas".into();
        created.push(doc.objects.len());
        doc.objects.push(seg);

        if is_trap {
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("MonedaTrampa_"),
                kind: "coin".into(),
                position: [origin[0], origin[1] + 1.5, z],
                radius: 0.85,
                target: [origin[0], origin[1] + 1.5, z],
            });
        }
    }
    created
}

/// Cadena de 3 trampolines calibrada con `doc.gameplay.gravity`.
pub fn add_bounce_chain(doc: &mut SceneDocument, origin: [f64; 3]) -> Vec<usize> {
    let g = doc.gameplay.gravity.abs().max(2.0);
    let mut created = Vec::new();
    let step_y = 3.6_f64;
    let boost = ((2.0 * g * (step_y + 1.4)).sqrt()).clamp(10.0, 38.0).round() as u16;
    for i in 0..3 {
        let mut pad = SceneObject::new(
            doc.unique_name("Trampolin_"),
            "box",
            [origin[0], origin[1] + (i as f64) * step_y, origin[2] - (i as f64) * 4.5],
            [3.2, 0.55, 3.2],
        );
        pad.surface = 5;
        pad.surface_param = boost;
        pad.material = Some(9.min(doc.materials.len().saturating_sub(1)));
        pad.group = "Mecanicas".into();
        created.push(doc.objects.len());
        doc.objects.push(pad);
    }
    created
}

pub fn add_boss_arena(doc: &mut SceneDocument, origin: [f64; 3]) -> Vec<usize> {
    let mut created = Vec::new();
    let mut floor = SceneObject::new(
        doc.unique_name("ArenaSuelo_"),
        "column",
        [origin[0], origin[1] - 0.5, origin[2]],
        [18.0, 1.0, 18.0],
    );
    floor.material = Some(3.min(doc.materials.len().saturating_sub(1)));
    floor.group = "ArenaJefe".into();
    created.push(doc.objects.len());
    doc.objects.push(floor);

    let mut ring = SceneObject::new(
        doc.unique_name("AnilloBrasas_"),
        "torus",
        [origin[0], origin[1] + 0.1, origin[2]],
        [18.4, 0.9, 18.4],
    );
    ring.surface = 4;
    ring.surface_param = 18;
    ring.material = Some(10.min(doc.materials.len().saturating_sub(1)));
    ring.group = "ArenaJefe".into();
    created.push(doc.objects.len());
    doc.objects.push(ring);

    for k in 0..6 {
        let a = std::f64::consts::TAU * (k as f64) / 6.0;
        let mut p = SceneObject::new(
            doc.unique_name("PilarArena_"),
            "column",
            [origin[0] + a.cos() * 6.2, origin[1] + 2.0, origin[2] + a.sin() * 6.2],
            [1.1, 4.0, 1.1],
        );
        p.material = Some(11.min(doc.materials.len().saturating_sub(1)));
        p.group = "ArenaJefe".into();
        created.push(doc.objects.len());
        doc.objects.push(p);
    }

    let mut center = SceneObject::new(
        doc.unique_name("AltarJefe_"),
        "column",
        [origin[0], origin[1] + 0.6, origin[2]],
        [4.2, 1.2, 4.2],
    );
    center.material = Some(9.min(doc.materials.len().saturating_sub(1)));
    center.group = "ArenaJefe".into();
    created.push(doc.objects.len());
    doc.objects.push(center);
    created
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_five_logic_studio_assistants_validate() {
        let mut doc = SceneDocument::example();
        assert_eq!(add_sync_elevators(&mut doc, [0.0, 0.0, 0.0]).len(), 3);
        let (po, pe) = add_portal_pair(&mut doc, [10.0, 0.0, 0.0]);
        assert_eq!(po.len(), 2);
        assert_eq!(pe.len(), 2);
        assert_eq!(add_timed_trap_corridor(&mut doc, [-12.0, 0.0, 0.0]).len(), 5);
        assert_eq!(add_bounce_chain(&mut doc, [0.0, 0.0, -18.0]).len(), 3);
        assert_eq!(add_boss_arena(&mut doc, [25.0, 0.0, -25.0]).len(), 9);
        assert!(doc.validate().is_ok());
    }
}
