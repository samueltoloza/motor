//! 3 Nuevos Mega-Mundos Icónicos v4.0 (`mega_worlds`):
//! - `generate_cloud_temple`: islas flotantes en las nubes con santuario dorado.
//! - `generate_scifi_lab`: laboratorio futurista con 2 reactores y pasarelas.
//! - `generate_medieval_village`: aldea medieval amurallada con plaza y fuente.

use crate::materials_studio::apply_material_theme_pack;
use crate::scene::{EnvironmentConfig, GameplayConfig, GameplayEntity, MoverSpec, SceneDocument, SceneObject};

pub fn generate_cloud_temple(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 52.0,
            sun_elevation: 38.0,
            sun_intensity: 2.8,
            sky_color: [0.34, 0.56, 0.88],
            fog_density: 0.28,
        },
        studio: Default::default(),
    };
    let islands: &[([f64; 3], [f64; 3], usize)] = &[
        ([0.0, 2.0, 10.0], [9.5, 2.2, 9.5], 2),
        ([0.0, 3.2, -3.0], [6.5, 1.8, 6.5], 11),
        ([0.0, 5.0, -16.0], [11.5, 2.4, 11.5], 11),
    ];
    for (i, &(c, s, m)) in islands.iter().enumerate() {
        let mut isl = SceneObject::new(doc.unique_name("IslaNube_"), "box", c, s);
        isl.material = Some(m);
        isl.group = "TemploNubes".into();
        doc.objects.push(isl);

        let mut cloud = SceneObject::new(doc.unique_name("Nube_"), "sphere", [c[0], c[1] - 1.6, c[2]], [s[0] * 1.15, 1.8, s[2] * 1.15]);
        cloud.collider = false;
        cloud.material = Some(7);
        cloud.group = "Nubes".into();
        doc.objects.push(cloud);

        if i == 2 {
            let mut arch = SceneObject::new("SantuarioArco", "arch", [c[0], c[1] + 4.2, c[2] - 2.0], [7.2, 5.8, 1.4]);
            arch.collider = false;
            arch.material = Some(9);
            arch.group = "TemploNubes".into();
            doc.objects.push(arch);
        }
    }
    let mut bridge1 = SceneObject::new("PuenteNube1", "box", [0.0, 3.3, 3.5], [3.2, 0.45, 5.8]);
    bridge1.rotation[0] = -10.0;
    bridge1.material = Some(6);
    bridge1.group = "TemploNubes".into();
    doc.objects.push(bridge1);

    let mut bridge2 = SceneObject::new("PuenteNube2", "box", [0.0, 4.9, -9.5], [3.2, 0.45, 6.8]);
    bridge2.rotation[0] = -12.0;
    bridge2.material = Some(6);
    bridge2.group = "TemploNubes".into();
    doc.objects.push(bridge2);

    for k in 0..5 {
        doc.entities.push(GameplayEntity {
            name: format!("Orbe_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 5.2 + (k as f64) * 0.4, 5.0 - (k as f64) * 4.5],
            radius: 0.85,
            target: [0.0, 6.0, 0.0],
        });
    }
    doc.gameplay.spawn = [0.0, 3.8, 12.0];
    doc.gameplay.goal = [0.0, 7.2, -18.0];
    doc.gameplay.goal_radius = 2.4;
    doc
}

pub fn generate_scifi_lab(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 140.0,
            sun_elevation: 18.0,
            sun_intensity: 1.1,
            sky_color: [0.05, 0.08, 0.16],
            fog_density: 0.42,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "cyber");

    let mut floor = SceneObject::new("LabSuelo", "box", [0.0, -0.5, -10.0], [28.0, 1.0, 34.0]);
    floor.material = Some(2);
    floor.group = "Laboratorio".into();
    doc.objects.push(floor);

    for sx in [-7.5, 7.5] {
        let mut core = SceneObject::new(doc.unique_name("Reactor_"), "column", [sx, 3.5, -10.0], [2.4, 7.0, 2.4]);
        core.material = Some(1);
        core.group = "Reactores".into();
        doc.objects.push(core);
        let mut ring = SceneObject::new(doc.unique_name("AnilloReact_"), "torus", [sx, 3.5, -10.0], [4.2, 0.65, 4.2]);
        ring.collider = false;
        ring.material = Some(4);
        ring.group = "Reactores".into();
        doc.objects.push(ring);
    }

    let mut elev = SceneObject::new("ElevadorLab", "box", [0.0, 1.2, -4.0], [4.0, 0.5, 4.0]);
    elev.material = Some(9);
    elev.mover = Some(MoverSpec { offset: [0.0, 3.8, 0.0], speed: 1.25 });
    elev.group = "Laboratorio".into();
    doc.objects.push(elev);

    let mut catwalk = SceneObject::new("PasarelaAlta", "box", [0.0, 5.0, -16.0], [20.0, 0.55, 4.2]);
    catwalk.material = Some(3);
    catwalk.group = "Laboratorio".into();
    doc.objects.push(catwalk);

    doc.entities.push(GameplayEntity {
        name: "PortalLabA".into(),
        kind: "teleporter".into(),
        position: [-7.5, 6.4, -16.0],
        radius: 1.3,
        target: [7.5, 6.4, -16.0],
    });
    doc.gameplay.spawn = [0.0, 1.2, 3.5];
    doc.gameplay.goal = [0.0, 6.4, -16.0];
    doc.gameplay.goal_radius = 2.2;
    doc
}

pub fn generate_medieval_village(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig::noon(),
        studio: Default::default(),
    };

    let mut ground = SceneObject::new("AldeaSuelo", "box", [0.0, -0.5, -10.0], [34.0, 1.0, 34.0]);
    ground.material = Some(2);
    ground.surface = 1;
    ground.group = "Aldea".into();
    doc.objects.push(ground);

    // Fuente central
    let mut f_base = SceneObject::new("FuenteBase", "column", [0.0, 0.4, -10.0], [4.6, 0.8, 4.6]);
    f_base.material = Some(11);
    f_base.group = "Plaza".into();
    doc.objects.push(f_base);
    let mut f_water = SceneObject::new("FuenteAgua", "column", [0.0, 0.82, -10.0], [3.6, 0.2, 3.6]);
    f_water.collider = false;
    f_water.material = Some(7);
    f_water.group = "Plaza".into();
    doc.objects.push(f_water);

    // 3 casas con tejados
    for (x, z) in [(-8.0, -10.0), (8.0, -10.0), (0.0, -20.0)] {
        let mut house = SceneObject::new(doc.unique_name("Casa_"), "box", [x, 2.0, z], [5.8, 4.0, 5.2]);
        house.material = Some(11);
        house.group = "Casas".into();
        doc.objects.push(house);
        let mut roof = SceneObject::new(doc.unique_name("Tejado_"), "cone", [x, 5.4, z], [7.2, 2.8, 7.2]);
        roof.collider = false;
        roof.material = Some(4);
        roof.group = "Casas".into();
        doc.objects.push(roof);
    }

    // 4 torres de muralla en las esquinas
    for sx in [-14.0, 14.0] {
        for sz in [4.0, -24.0] {
            let mut tower = SceneObject::new(doc.unique_name("TorreAldea_"), "column", [sx, 4.0, sz], [3.2, 8.0, 3.2]);
            tower.material = Some(3);
            tower.group = "Muralla".into();
            doc.objects.push(tower);
        }
    }

    doc.entities.push(GameplayEntity {
        name: "CheckPlaza".into(),
        kind: "checkpoint".into(),
        position: [0.0, 1.5, -5.0],
        radius: 1.5,
        target: [0.0, 1.5, -10.0],
    });
    doc.gameplay.spawn = [0.0, 1.2, 4.5];
    doc.gameplay.goal = [0.0, 1.5, -15.5];
    doc.gameplay.goal_radius = 2.4;
    doc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_three_v4_mega_worlds_validate() {
        assert!(generate_cloud_temple(1).validate().is_ok());
        assert!(generate_scifi_lab(2).validate().is_ok());
        assert!(generate_medieval_village(3).validate().is_ok());
    }
}
