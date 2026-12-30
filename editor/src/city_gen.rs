//! Generadores Mega-Arquitectónicos para `arco-editor` v2.0:
//! - `generate_cyber_city`: rascacielos neón, puentes aéreos, monorraíl móvil y portal.
//! - `generate_dungeon_complex`: mazmorra conectada con salas, pasillos, brasas y tesoro.
//! - `generate_japanese_pagoda`: pagoda escalonada multipiso, puerta Torii y estanque.

use crate::materials_studio::apply_material_theme_pack;
use crate::scene::{EnvironmentConfig, GameplayConfig, GameplayEntity, MoverSpec, SceneDocument, SceneObject};

struct Rng(u64);
impl Rng {
    fn next_f64(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 33) as f64) / ((1u64 << 31) as f64)
    }
    fn range(&mut self, a: f64, b: f64) -> f64 {
        a + (b - a) * self.next_f64()
    }
}

pub fn generate_cyber_city(seed: u64, blocks: usize) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 155.0,
            sun_elevation: 9.0,
            sun_intensity: 0.9,
            sky_color: [0.04, 0.05, 0.13],
            fog_density: 0.48,
        },
        studio: Default::default(),
    };
    apply_material_theme_pack(&mut doc, "cyber");
    let mut rng = Rng(seed ^ 0xC17B_CAFE_1337);
    let n = blocks.clamp(4, 16);

    // Base urbana
    let mut street = SceneObject::new("AvenidaCentral", "box", [0.0, -0.5, -16.0], [34.0, 1.0, 56.0]);
    street.material = Some(2);
    street.group = "Ciudad".into();
    doc.objects.push(street);

    // Torres a ambos lados con bandas neón
    let mut roofs = Vec::new();
    for i in 0..n {
        let side = if i % 2 == 0 { -1.0 } else { 1.0 };
        let z = 2.0 - (i as f64) * 3.8;
        let x = side * rng.range(7.2, 11.8);
        let w = rng.range(4.2, 6.2);
        let d = rng.range(4.2, 6.0);
        let h = rng.range(6.0, 15.0);
        let mut tower = SceneObject::new(doc.unique_name("Torre_"), "box", [x, h * 0.5, z], [w, h, d]);
        tower.material = Some(0);
        tower.group = "Rascacielos".into();
        doc.objects.push(tower);

        let mut band = SceneObject::new(doc.unique_name("NeonB_"), "box", [x, h - 0.35, z], [w + 0.18, 0.42, d + 0.18]);
        band.collider = false;
        band.material = Some(if i % 3 == 0 { 1 } else if i % 3 == 1 { 4 } else { 5 });
        band.group = "Neon".into();
        doc.objects.push(band);

        if i < 4 {
            roofs.push([x, h, z]);
        }
    }

    // Recorrido aéreo con puentes y monorraíl móvil
    let mut plat_a = SceneObject::new("EstacionInicio", "box", [0.0, 1.0, 4.0], [6.5, 0.8, 6.5]);
    plat_a.material = Some(3);
    plat_a.group = "Recorrido".into();
    doc.objects.push(plat_a);

    let mut mono = SceneObject::new("Monorrail", "box", [0.0, 3.2, -10.0], [4.5, 0.6, 5.5]);
    mono.material = Some(9);
    mono.mover = Some(MoverSpec { offset: [0.0, 0.0, 6.5], speed: 1.4 });
    mono.group = "Recorrido".into();
    doc.objects.push(mono);

    let mut sky_bridge = SceneObject::new("PuenteAereo", "box", [0.0, 6.0, -24.0], [5.0, 0.7, 14.0]);
    sky_bridge.material = Some(3);
    sky_bridge.group = "Recorrido".into();
    doc.objects.push(sky_bridge);

    let mut finish = SceneObject::new("AzoteaMeta", "box", [0.0, 6.4, -35.0], [8.0, 1.2, 8.0]);
    finish.material = Some(11);
    finish.group = "Recorrido".into();
    doc.objects.push(finish);

    if let Some(r0) = roofs.first() {
        doc.entities.push(GameplayEntity {
            name: "PortalAzotea".into(),
            kind: "teleporter".into(),
            position: [0.0, 2.5, 1.5],
            radius: 1.4,
            target: [r0[0], r0[1] + 1.2, r0[2]],
        });
    }
    for k in 0..5 {
        doc.entities.push(GameplayEntity {
            name: format!("DataCoin_{}", k + 1),
            kind: "coin".into(),
            position: [0.0, 7.6, -18.5 - (k as f64) * 2.8],
            radius: 0.85,
            target: [0.0, 7.6, -20.0],
        });
    }
    doc.gameplay.spawn = [0.0, 2.2, 5.0];
    doc.gameplay.goal = [0.0, 7.8, -35.0];
    doc.gameplay.goal_radius = 2.2;
    doc
}

pub fn generate_dungeon_complex(seed: u64, rooms: usize) -> SceneDocument {
    let mut doc = SceneDocument {
        version: 1,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials: crate::scene::arco_palette(),
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig {
            sun_azimuth: 40.0,
            sun_elevation: 28.0,
            sun_intensity: 1.25,
            sky_color: [0.07, 0.06, 0.09],
            fog_density: 0.62,
        },
        studio: Default::default(),
    };
    let mut rng = Rng(seed ^ 0xD096_E091_5555);
    let n = rooms.clamp(3, 8);
    let mut cur_x = 0.0;
    let mut cur_z = 0.0;

    for i in 0..n {
        let w = rng.range(7.0, 10.0);
        let d = rng.range(7.0, 10.0);
        let y = if i % 2 == 1 { 0.8 } else { 0.0 };

        let mut floor = SceneObject::new(doc.unique_name("SalaSuelo_"), "box", [cur_x, y - 0.5, cur_z], [w, 1.0, d]);
        floor.material = Some(3);
        floor.group = "Mazmorra".into();
        doc.objects.push(floor);

        // Muros laterales dejando paso norte/sur
        for sx in [-1.0, 1.0] {
            let mut wall = SceneObject::new(doc.unique_name("Muro_"), "box", [cur_x + sx * (w * 0.5 - 0.3), y + 1.6, cur_z], [0.6, 3.2, d]);
            wall.material = Some(3);
            wall.group = "Mazmorra".into();
            doc.objects.push(wall);
        }
        // Antorchas de brasa en esquinas
        for sx in [-1.0, 1.0] {
            let mut torch = SceneObject::new(doc.unique_name("Antorcha_"), "sphere", [cur_x + sx * (w * 0.40), y + 1.8, cur_z - d * 0.32], [0.55, 0.55, 0.55]);
            torch.collider = false;
            torch.material = Some(10);
            torch.group = "Antorchas".into();
            doc.objects.push(torch);
        }

        if i == 0 {
            doc.gameplay.spawn = [cur_x, y + 1.2, cur_z + 2.0];
        } else if i == n - 1 {
            doc.gameplay.goal = [cur_x, y + 1.4, cur_z - 1.5];
            doc.gameplay.goal_radius = 2.0;
        } else {
            let mut trap = SceneObject::new(doc.unique_name("Trampa_"), "box", [cur_x, y + 0.06, cur_z], [2.4, 0.14, 2.4]);
            trap.surface = 4;
            trap.surface_param = 20;
            trap.material = Some(10);
            trap.group = "Trampas".into();
            doc.objects.push(trap);

            doc.entities.push(GameplayEntity {
                name: format!("Check_{i}"),
                kind: "checkpoint".into(),
                position: [cur_x, y + 1.1, cur_z + d * 0.3],
                radius: 1.4,
                target: [cur_x, y + 1.1, cur_z],
            });
        }

        doc.entities.push(GameplayEntity {
            name: format!("Oro_{}", i + 1),
            kind: "coin".into(),
            position: [cur_x + 2.0, y + 1.2, cur_z],
            radius: 0.85,
            target: [cur_x, y + 1.2, cur_z],
        });

        // Pasillo hacia la siguiente sala
        if i + 1 < n {
            let next_z = cur_z - d - 4.5;
            let mut corr = SceneObject::new(doc.unique_name("Pasillo_"), "box", [cur_x, y - 0.15, (cur_z + next_z) * 0.5], [3.6, 0.8, 5.8]);
            corr.material = Some(8);
            corr.group = "Mazmorra".into();
            doc.objects.push(corr);
            cur_z = next_z;
            cur_x += if i % 2 == 0 { 0.0 } else { rng.range(-1.5, 1.5) };
        }
    }
    doc
}

pub fn generate_japanese_pagoda(seed: u64, floors: usize) -> SceneDocument {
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
    let _ = seed;
    let n_floors = floors.clamp(3, 7);

    // Patio y puente sobre estanque
    let mut garden = SceneObject::new("Jardin", "box", [0.0, -0.5, 6.0], [22.0, 1.0, 16.0]);
    garden.material = Some(2);
    garden.surface = 1;
    garden.group = "Jardin".into();
    doc.objects.push(garden);

    let mut bridge = SceneObject::new("PuenteCeremonial", "box", [0.0, 0.25, -4.5], [4.2, 0.5, 7.0]);
    bridge.material = Some(6);
    bridge.group = "Jardin".into();
    doc.objects.push(bridge);

    // Puerta Torii frontal
    for sx in [-2.2, 2.2] {
        let mut p = SceneObject::new(doc.unique_name("ToriiP_"), "column", [sx, 2.4, 1.5], [0.55, 4.8, 0.55]);
        p.material = Some(4);
        p.group = "Torii".into();
        doc.objects.push(p);
    }
    let mut beam_top = SceneObject::new("ToriiVigaTop", "box", [0.0, 4.8, 1.5], [6.8, 0.48, 0.65]);
    beam_top.material = Some(4);
    beam_top.group = "Torii".into();
    doc.objects.push(beam_top);
    let mut beam_mid = SceneObject::new("ToriiVigaMid", "box", [0.0, 3.9, 1.5], [5.4, 0.34, 0.45]);
    beam_mid.material = Some(4);
    beam_mid.group = "Torii".into();
    doc.objects.push(beam_mid);

    // Plataforma base de la pagoda
    let mut base = SceneObject::new("PagodaBase", "box", [0.0, 0.0, -14.0], [14.0, 1.2, 14.0]);
    base.material = Some(3);
    base.group = "Pagoda".into();
    doc.objects.push(base);

    // Pisos escalonados con aleros y escaleras exteriores
    let mut y_cur = 0.6;
    for f in 0..n_floors {
        let shrink = (f as f64) * 1.35;
        let w = (10.2 - shrink).max(3.6);
        let h = 2.6;
        let mut core = SceneObject::new(doc.unique_name("PagodaPiso_"), "box", [0.0, y_cur + h * 0.5, -14.0], [w, h, w]);
        core.material = Some(11);
        core.group = "Pagoda".into();
        doc.objects.push(core);

        let mut roof = SceneObject::new(doc.unique_name("Alero_"), "box", [0.0, y_cur + h + 0.25, -14.0], [w + 2.6, 0.46, w + 2.6]);
        roof.material = Some(4);
        roof.group = "Pagoda".into();
        doc.objects.push(roof);

        if f + 1 < n_floors {
            let mut pad = SceneObject::new(doc.unique_name("SaltoPagoda_"), "box", [w * 0.5 + 1.1, y_cur + h * 0.65, -14.0], [1.9, 0.4, 2.2]);
            pad.surface = 5;
            pad.surface_param = 12;
            pad.material = Some(9);
            pad.group = "Pagoda".into();
            doc.objects.push(pad);

            doc.entities.push(GameplayEntity {
                name: format!("MonedaPagoda_{}", f + 1),
                kind: "coin".into(),
                position: [w * 0.5 + 1.1, y_cur + h * 0.65 + 1.2, -14.0],
                radius: 0.85,
                target: [0.0, y_cur + h, -14.0],
            });
        }
        y_cur += h + 0.48;
    }

    // Aguja dorada en la cima
    let mut spire = SceneObject::new("AgujaSantuario", "cone", [0.0, y_cur + 1.8, -14.0], [1.2, 3.6, 1.2]);
    spire.collider = false;
    spire.material = Some(9);
    spire.group = "Pagoda".into();
    doc.objects.push(spire);

    doc.gameplay.spawn = [0.0, 1.2, 9.5];
    doc.gameplay.goal = [0.0, y_cur + 0.9, -11.8];
    doc.gameplay.goal_radius = 2.4;
    doc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_three_mega_generators_validate() {
        assert!(generate_cyber_city(42, 8).validate().is_ok());
        assert!(generate_dungeon_complex(77, 5).validate().is_ok());
        assert!(generate_japanese_pagoda(99, 5).validate().is_ok());
    }
}
