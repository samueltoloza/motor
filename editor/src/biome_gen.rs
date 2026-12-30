//! 3 Mega-Biomas jugables v3.0 (`biome_gen`):
//! - `generate_volcanic_fortress`: fortaleza de obsidiana sobre foso de magma.
//! - `generate_ice_citadel`: ciudadela helada con puentes resbaladizos y cristal.
//! - `generate_racing_circuit`: circuito elevado de velocidad con peraltes y derrape.

use crate::materials_studio::apply_material_theme_pack;
use crate::scene::{EnvironmentConfig, GameplayConfig, GameplayEntity, MoverSpec, SceneDocument, SceneObject};

pub fn generate_volcanic_fortress(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: -68.0,
            sun_elevation: 16.0,
            sun_intensity: 3.1,
            sky_color: [0.34, 0.12, 0.08],
            fog_density: 0.56,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "volcano");

    // Foso de magma
    let mut magma = SceneObject::new("FosoMagma", "box", [0.0, -1.0, -12.0], [42.0, 0.8, 48.0]);
    magma.surface = 4;
    magma.surface_param = 25;
    magma.material = Some(1);
    magma.group = "Volcan".into();
    doc.objects.push(magma);

    let mut entry = SceneObject::new("BastionEntrada", "box", [0.0, 0.2, 6.0], [8.5, 1.4, 7.5]);
    entry.material = Some(0);
    entry.group = "Fortaleza".into();
    doc.objects.push(entry);

    let mut bridge = SceneObject::new("PuenteLevadizo", "box", [0.0, 0.9, -4.5], [4.0, 0.6, 5.2]);
    bridge.material = Some(9);
    bridge.mover = Some(MoverSpec { offset: [0.0, 1.2, 2.2], speed: 1.3 });
    bridge.group = "Fortaleza".into();
    doc.objects.push(bridge);

    let mut keep = SceneObject::new("CiudadelaCentral", "box", [0.0, 1.0, -18.0], [16.0, 3.0, 14.0]);
    keep.material = Some(3);
    keep.group = "Fortaleza".into();
    doc.objects.push(keep);

    for sx in [-6.8, 6.8] {
        for sz in [-12.0, -24.0] {
            let mut tower = SceneObject::new(doc.unique_name("TorreVolc_"), "column", [sx, 5.2, sz], [2.8, 8.8, 2.8]);
            tower.material = Some(0);
            tower.group = "Fortaleza".into();
            doc.objects.push(tower);
            let mut flame = SceneObject::new(doc.unique_name("Fuego_"), "cone", [sx, 10.4, sz], [2.0, 2.2, 2.0]);
            flame.collider = false;
            flame.material = Some(10);
            flame.group = "Fortaleza".into();
            doc.objects.push(flame);
        }
    }

    let mut throne = SceneObject::new("TronoObsidiana", "box", [0.0, 3.2, -22.0], [4.8, 1.4, 4.4]);
    throne.material = Some(9);
    throne.group = "Fortaleza".into();
    doc.objects.push(throne);

    for k in 0..4 {
        doc.entities.push(GameplayEntity {
            name: format!("GemaVolc_{}", k + 1),
            kind: "coin".into(),
            position: [(k as f64 - 1.5) * 2.8, 3.4, -15.5],
            radius: 0.85,
            target: [0.0, 3.4, -15.5],
        });
    }
    doc.gameplay.spawn = [0.0, 1.8, 7.5];
    doc.gameplay.goal = [0.0, 4.6, -22.0];
    doc.gameplay.goal_radius = 2.2;
    doc
}

pub fn generate_ice_citadel(_seed: u64) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 118.0,
            sun_elevation: 12.0,
            sun_intensity: 1.55,
            sky_color: [0.08, 0.16, 0.28],
            fog_density: 0.60,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "frozen");

    let mut plaza = SceneObject::new("PlazaHelada", "box", [0.0, 0.0, 6.0], [10.0, 1.2, 8.0]);
    plaza.material = Some(2);
    plaza.group = "Glaciar".into();
    doc.objects.push(plaza);

    let mut ice_road = SceneObject::new("PuenteHielo", "box", [0.0, 0.1, -6.5], [4.5, 0.7, 17.0]);
    ice_road.surface = 2;
    ice_road.material = Some(7);
    ice_road.group = "Glaciar".into();
    doc.objects.push(ice_road);

    let mut bounce = SceneObject::new("ImpulsoGlaciar", "box", [0.0, 0.6, -17.0], [3.6, 0.6, 3.6]);
    bounce.surface = 5;
    bounce.surface_param = 14;
    bounce.material = Some(10);
    bounce.group = "Glaciar".into();
    doc.objects.push(bounce);

    let mut terrace = SceneObject::new("TerrazaAurora", "box", [0.0, 4.0, -26.0], [12.0, 1.4, 10.0]);
    terrace.material = Some(2);
    terrace.group = "Glaciar".into();
    doc.objects.push(terrace);

    for sx in [-5.4, 5.4] {
        let mut spire = SceneObject::new(doc.unique_name("AgujaHielo_"), "cone", [sx, 7.6, -26.0], [2.2, 6.4, 2.2]);
        spire.collider = false;
        spire.material = Some(7);
        spire.group = "Glaciar".into();
        doc.objects.push(spire);
    }
    doc.entities.push(GameplayEntity {
        name: "PortalAtajoHielo".into(),
        kind: "teleporter".into(),
        position: [-3.5, 1.8, 5.0],
        radius: 1.4,
        target: [3.2, 5.6, -23.0],
    });
    for k in 0..5 {
        doc.entities.push(GameplayEntity {
            name: format!("Cristal_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 1.6, 1.0 - (k as f64) * 3.4],
            radius: 0.85,
            target: [0.0, 1.6, -10.0],
        });
    }
    doc.gameplay.spawn = [0.0, 1.6, 8.0];
    doc.gameplay.goal = [0.0, 5.6, -27.5];
    doc.gameplay.goal_radius = 2.2;
    doc
}

pub fn generate_racing_circuit(_seed: u64) -> SceneDocument {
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
    let segs: &[([f64; 3], [f64; 3], [f64; 3], usize, u8)] = &[
        ([0.0, 0.0, 8.0], [7.0, 0.8, 12.0], [0.0, 0.0, 0.0], 3, 0),
        ([0.0, 0.9, -3.0], [6.5, 0.6, 10.0], [-10.0, 0.0, 0.0], 9, 0),
        ([0.0, 1.8, -14.0], [8.0, 0.8, 12.0], [0.0, 0.0, 0.0], 7, 2),
        ([10.0, 1.8, -20.0], [14.0, 0.8, 6.8], [0.0, 0.0, 0.0], 3, 0),
        ([18.0, 2.7, -12.0], [6.8, 0.6, 11.0], [10.0, 0.0, 0.0], 9, 0),
        ([18.0, 3.6, -1.0], [8.5, 0.9, 10.0], [0.0, 0.0, 0.0], 2, 1),
    ];
    for (i, &(c, s, r, mat, surf)) in segs.iter().enumerate() {
        let mut o = SceneObject::new(doc.unique_name("Pista_"), "box", c, s);
        o.rotation = r;
        o.material = Some(mat);
        o.surface = surf;
        o.group = "Circuito".into();
        doc.objects.push(o);
        if i == 2 || i == 4 {
            doc.entities.push(GameplayEntity {
                name: format!("CP_{i}"),
                kind: "checkpoint".into(),
                position: [c[0], c[1] + 1.5, c[2]],
                radius: 2.0,
                target: [c[0], c[1] + 1.5, c[2]],
            });
        }
    }
    let mut finish_arch = SceneObject::new("ArcoMetaPista", "arch", [18.0, 6.4, 2.5], [7.8, 4.8, 1.2]);
    finish_arch.collider = false;
    finish_arch.material = Some(4);
    finish_arch.group = "Circuito".into();
    doc.objects.push(finish_arch);

    for k in 0..5 {
        doc.entities.push(GameplayEntity {
            name: format!("Turbo_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 1.8, 8.0 - (k as f64) * 5.0],
            radius: 0.9,
            target: [0.0, 1.8, 0.0],
        });
    }
    doc.gameplay.spawn = [0.0, 1.4, 12.0];
    doc.gameplay.goal = [18.0, 5.0, 2.0];
    doc.gameplay.goal_radius = 2.6;
    doc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_three_v3_biome_generators_validate() {
        assert!(generate_volcanic_fortress(1).validate().is_ok());
        assert!(generate_ice_citadel(2).validate().is_ok());
        assert!(generate_racing_circuit(3).validate().is_ok());
    }
}
