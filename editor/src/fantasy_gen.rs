//! 3 Mundos de Fantasía y Aventura (`fantasy_gen`) para `arco-editor` v3.5:
//! - `generate_pirate_cove`: bahía tropical con muelle, barco pirata y faro.
//! - `generate_space_station`: estación orbital de baja gravedad con anillos neón.
//! - `generate_ancient_pyramid`: pirámide escalonada del desierto con obeliscos y oasis.

use crate::materials_studio::apply_material_theme_pack;
use crate::scene::{EnvironmentConfig, GameplayConfig, GameplayEntity, MoverSpec, SceneDocument, SceneObject};

pub fn generate_pirate_cove(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig::sunset(),
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "desert");

    // Playa de arena
    let mut beach = SceneObject::new("PlayaArena", "box", [0.0, 0.0, 8.0], [16.0, 1.0, 9.0]);
    beach.material = Some(2);
    beach.group = "Bahia".into();
    doc.objects.push(beach);

    // Muelle de madera
    let mut dock = SceneObject::new("Muelle", "box", [0.0, 0.45, -1.5], [3.6, 0.45, 11.0]);
    dock.material = Some(6);
    dock.group = "Bahia".into();
    doc.objects.push(dock);

    // Barco pirata (casco + cubierta + mástil + vela)
    let mut hull = SceneObject::new("BarcoCasco", "box", [5.2, 0.6, -5.0], [4.4, 1.6, 9.8]);
    hull.material = Some(6);
    hull.group = "Barco".into();
    doc.objects.push(hull);
    let mut mast = SceneObject::new("Mastil", "column", [5.2, 4.4, -5.0], [0.42, 6.2, 0.42]);
    mast.material = Some(6);
    mast.group = "Barco".into();
    doc.objects.push(mast);
    let mut sail = SceneObject::new("Vela", "box", [5.2, 4.8, -4.6], [3.6, 3.2, 0.2]);
    sail.collider = false;
    sail.material = Some(11);
    sail.group = "Barco".into();
    doc.objects.push(sail);

    // Isla del faro
    let mut island = SceneObject::new("IslaFaro", "column", [-1.5, 0.4, -15.5], [12.0, 2.0, 12.0]);
    island.material = Some(3);
    island.group = "Faro".into();
    doc.objects.push(island);
    let mut lh = SceneObject::new("TorreFaro", "column", [-1.5, 5.2, -16.5], [3.2, 7.6, 3.2]);
    lh.material = Some(11);
    lh.group = "Faro".into();
    doc.objects.push(lh);
    let mut lh_top = SceneObject::new("LuzFaro", "sphere", [-1.5, 9.6, -16.5], [1.9, 1.6, 1.9]);
    lh_top.collider = false;
    lh_top.material = Some(9);
    lh_top.group = "Faro".into();
    doc.objects.push(lh_top);

    for k in 0..5 {
        doc.entities.push(GameplayEntity {
            name: format!("Doblon_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 1.7, 4.0 - (k as f64) * 3.2],
            radius: 0.85,
            target: [0.0, 1.7, 0.0],
        });
    }
    doc.gameplay.spawn = [0.0, 1.5, 10.5];
    doc.gameplay.goal = [-1.5, 2.6, -12.5];
    doc.gameplay.goal_radius = 2.2;
    doc
}

pub fn generate_space_station(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig {
            gravity: -7.5, // Baja gravedad orbital
            move_speed: 6.5,
            jump_speed: 6.2,
            ..Default::default()
        },
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 148.0,
            sun_elevation: 7.0,
            sun_intensity: 0.9,
            sky_color: [0.02, 0.03, 0.09],
            fog_density: 0.32,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "cyber");

    let mut hangar = SceneObject::new("HangarInicio", "box", [0.0, 0.0, 6.0], [10.0, 1.0, 9.0]);
    hangar.material = Some(2);
    hangar.group = "Estacion".into();
    doc.objects.push(hangar);

    let mut tunnel = SceneObject::new("PasilloOrbital", "box", [0.0, 0.4, -7.0], [4.2, 0.7, 14.0]);
    tunnel.material = Some(3);
    tunnel.group = "Estacion".into();
    doc.objects.push(tunnel);

    for z in [-2.0, -7.0, -12.0] {
        let mut ring = SceneObject::new(doc.unique_name("AnilloOrb_"), "torus", [0.0, 2.8, z], [6.4, 5.8, 0.9]);
        ring.collider = false;
        ring.rotation[0] = 90.0;
        ring.material = Some(1);
        ring.group = "Estacion".into();
        doc.objects.push(ring);
    }

    let mut shuttle = SceneObject::new("LanzaderaMovil", "box", [0.0, 2.2, -19.0], [4.2, 0.6, 4.2]);
    shuttle.material = Some(9);
    shuttle.mover = Some(MoverSpec { offset: [4.5, 1.8, 0.0], speed: 1.1 });
    shuttle.group = "Estacion".into();
    doc.objects.push(shuttle);

    let mut hub = SceneObject::new("NucleoMando", "column", [0.0, 3.8, -28.0], [12.0, 1.6, 12.0]);
    hub.material = Some(0);
    hub.group = "Estacion".into();
    doc.objects.push(hub);

    let mut dome = SceneObject::new("CupulaObserv", "sphere", [0.0, 5.0, -28.0], [8.5, 4.5, 8.5]);
    dome.collider = false;
    dome.material = Some(7);
    dome.group = "Estacion".into();
    doc.objects.push(dome);

    for k in 0..4 {
        doc.entities.push(GameplayEntity {
            name: format!("Celda_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 2.0, 0.0 - (k as f64) * 4.0],
            radius: 0.9,
            target: [0.0, 2.0, -10.0],
        });
    }
    doc.gameplay.spawn = [0.0, 1.5, 8.0];
    doc.gameplay.goal = [0.0, 5.8, -28.0];
    doc.gameplay.goal_radius = 2.6;
    doc
}

pub fn generate_ancient_pyramid(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: -42.0,
            sun_elevation: 32.0,
            sun_intensity: 2.9,
            sky_color: [0.46, 0.34, 0.22],
            fog_density: 0.38,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "desert");

    let mut sand = SceneObject::new("DunasBase", "box", [0.0, -0.5, -10.0], [38.0, 1.0, 42.0]);
    sand.material = Some(2);
    sand.group = "Desierto".into();
    doc.objects.push(sand);

    // Pirámide escalonada de 5 niveles
    for lvl in 0..5 {
        let w = 20.0 - (lvl as f64) * 3.4;
        let y = 0.8 + (lvl as f64) * 1.6;
        let mut tier = SceneObject::new(doc.unique_name("PiramideN_"), "box", [0.0, y, -12.0], [w, 1.6, w]);
        tier.material = Some(0);
        tier.group = "Piramide".into();
        doc.objects.push(tier);
    }
    let mut apex = SceneObject::new("CuspideOro", "cone", [0.0, 9.6, -12.0], [3.2, 2.4, 3.2]);
    apex.material = Some(9);
    apex.group = "Piramide".into();
    doc.objects.push(apex);

    // Obeliscos gemelos
    for sx in [-6.5, 6.5] {
        let mut ob = SceneObject::new(doc.unique_name("Obelisco_"), "box", [sx, 3.2, 4.0], [1.4, 6.4, 1.4]);
        ob.material = Some(1);
        ob.group = "Desierto".into();
        doc.objects.push(ob);
    }

    doc.entities.push(GameplayEntity {
        name: "PortalCamaraSecreta".into(),
        kind: "teleporter".into(),
        position: [0.0, 1.4, 2.5],
        radius: 1.4,
        target: [0.0, 9.6, -9.8],
    });
    doc.entities.push(GameplayEntity {
        name: "Reliquia1".into(),
        kind: "coin".into(),
        position: [-4.5, 1.6, 1.0],
        radius: 0.85,
        target: [0.0, 1.6, 0.0],
    });
    doc.gameplay.spawn = [0.0, 1.2, 8.5];
    doc.gameplay.goal = [0.0, 9.5, -12.0];
    doc.gameplay.goal_radius = 2.8;
    doc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_three_fantasy_generators_validate() {
        assert!(generate_pirate_cove(1).validate().is_ok());
        assert!(generate_space_station(2).validate().is_ok());
        assert!(generate_ancient_pyramid(3).validate().is_ok());
    }
}
