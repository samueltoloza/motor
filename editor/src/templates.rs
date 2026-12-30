//! Plantillas jugables listas para editar en `arco-editor` v0.8:
//! Arena de Pruebas, Torre Vertical, Islas Flotantes y Templo del Arco.

use crate::scene::{
    arco_palette, EnvironmentConfig, GameplayConfig, GameplayEntity, MoverSpec, SceneDocument,
    SceneObject,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LevelTemplate {
    CombatArena,
    VerticalTower,
    FloatingIslands,
    ArchTemple,
}

impl LevelTemplate {
    pub const ALL: &'static [LevelTemplate] = &[
        LevelTemplate::CombatArena,
        LevelTemplate::VerticalTower,
        LevelTemplate::FloatingIslands,
        LevelTemplate::ArchTemple,
    ];

    pub fn label(self) -> &'static str {
        match self {
            LevelTemplate::CombatArena => "Arena de Pruebas",
            LevelTemplate::VerticalTower => "Torre Vertical",
            LevelTemplate::FloatingIslands => "Islas Flotantes",
            LevelTemplate::ArchTemple => "Templo del Arco",
        }
    }

    pub fn from_id(id: u8) -> Self {
        match id {
            1 => LevelTemplate::VerticalTower,
            2 => LevelTemplate::FloatingIslands,
            3 => LevelTemplate::ArchTemple,
            _ => LevelTemplate::CombatArena,
        }
    }
}

fn add_box(
    doc: &mut SceneDocument,
    name: &str,
    center: [f64; 3],
    size: [f64; 3],
    mat: usize,
    group: &str,
) -> usize {
    let mut o = SceneObject::new(doc.unique_name(name), "box", center, size);
    o.material = Some(mat.min(doc.materials.len().saturating_sub(1)));
    o.group = group.into();
    let idx = doc.objects.len();
    doc.objects.push(o);
    idx
}

pub fn build_template(template: LevelTemplate) -> SceneDocument {
    let materials = arco_palette();
    let mut doc = SceneDocument {
        version: 2,
        objects: Vec::new(),
        nodes: Vec::new(),
        materials,
        gameplay: GameplayConfig::default(),
        entities: Vec::new(),
        environment: EnvironmentConfig::noon(),
        studio: Default::default(),
    };

    match template {
        LevelTemplate::CombatArena => {
            doc.environment = EnvironmentConfig::noon();
            add_box(&mut doc, "SueloArena", [0.0, -0.5, 0.0], [26.0, 1.0, 26.0], 3, "Arena");
            add_box(&mut doc, "PodioCentral", [0.0, 0.9, 0.0], [7.0, 1.8, 7.0], 11, "Arena");

            // 4 rampas hacia el podio central
            for (name, pos, rot_y) in [
                ("RampaSur", [0.0, 0.9, 5.5], 0.0),
                ("RampaNorte", [0.0, 0.9, -5.5], 180.0),
                ("RampaEste", [5.5, 0.9, 0.0], -90.0),
                ("RampaOeste", [-5.5, 0.9, 0.0], 90.0),
            ] {
                let mut r = SceneObject::new(name, "ramp", pos, [3.2, 1.8, 4.0]);
                r.rotation = [0.0, rot_y, 0.0];
                r.material = Some(6);
                r.group = "Arena".into();
                doc.objects.push(r);
            }

            // 4 columnas en esquinas
            for (sx, sz) in [(-10.0, -10.0), (10.0, -10.0), (-10.0, 10.0), (10.0, 10.0)] {
                let mut p = SceneObject::new(doc.unique_name("PilarArena"), "column", [sx, 3.0, sz], [1.6, 6.0, 1.6]);
                p.material = Some(11);
                p.group = "Arena".into();
                doc.objects.push(p);
            }

            // 2 trampolines laterales
            for (name, x) in [("ImpulsoOeste", -8.5), ("ImpulsoEste", 8.5)] {
                let idx = add_box(&mut doc, name, [x, 0.25, 0.0], [2.6, 0.5, 2.6], 9, "Arena");
                doc.objects[idx].surface = 5;
                doc.objects[idx].surface_param = 13;
            }

            // 2 portales enlazados
            doc.entities.push(GameplayEntity {
                name: "PortalA".into(),
                kind: "teleporter".into(),
                position: [-10.0, 1.2, -5.5],
                radius: 1.0,
                target: [10.0, 1.5, 5.5],
            });
            doc.entities.push(GameplayEntity {
                name: "PortalB".into(),
                kind: "teleporter".into(),
                position: [10.0, 1.2, -5.5],
                radius: 1.0,
                target: [-10.0, 1.5, 5.5],
            });

            // Anillo de 6 monedas
            for k in 0..6 {
                let ang = std::f64::consts::TAU * (k as f64) / 6.0;
                doc.entities.push(GameplayEntity {
                    name: doc.unique_entity_name("Moneda"),
                    kind: "coin".into(),
                    position: [ang.cos() * 7.8, 1.3, ang.sin() * 7.8],
                    radius: 0.85,
                    target: [0.0, 1.3, 0.0],
                });
            }

            doc.gameplay.spawn = [0.0, 1.2, 10.5];
            doc.gameplay.goal = [0.0, 3.0, 0.0];
        }
        LevelTemplate::VerticalTower => {
            doc.environment = EnvironmentConfig::sunset();
            add_box(&mut doc, "PatioBase", [0.0, -0.5, 0.0], [14.0, 1.0, 14.0], 2, "Torre");
            doc.objects[0].surface = 1;

            let mut cur_y = 0.0;
            for k in 0..6 {
                let ang = (k as f64) * 1.05;
                cur_y += 2.2;
                let px = ang.cos() * 5.2;
                let pz = ang.sin() * 5.2;
                let idx = add_box(&mut doc, "Repisa", [px, cur_y, pz], [3.8, 0.7, 3.8], if k % 2 == 0 { 11 } else { 3 }, "Torre");
                if k == 2 || k == 4 {
                    doc.objects[idx].mover = Some(MoverSpec {
                        offset: [0.0, 1.6, 0.0],
                        speed: 1.5,
                    });
                    doc.objects[idx].material = Some(6);
                }
                if k == 2 {
                    doc.entities.push(GameplayEntity {
                        name: "CP_Mitad".into(),
                        kind: "checkpoint".into(),
                        position: [px, cur_y + 1.4, pz],
                        radius: 1.3,
                        target: [px, cur_y + 1.4, pz],
                    });
                } else {
                    doc.entities.push(GameplayEntity {
                        name: doc.unique_entity_name("MonedaTorre"),
                        kind: "coin".into(),
                        position: [px, cur_y + 1.35, pz],
                        radius: 0.85,
                        target: [px, cur_y + 1.35, pz],
                    });
                }
            }

            add_box(&mut doc, "CimaTorre", [0.0, cur_y + 1.6, 0.0], [6.5, 0.9, 6.5], 11, "Torre");
            let mut spire = SceneObject::new("AgujaCentral", "column", [0.0, cur_y * 0.5, 0.0], [2.4, cur_y + 2.0, 2.4]);
            spire.material = Some(3);
            spire.group = "Torre".into();
            doc.objects.push(spire);

            doc.gameplay.spawn = [0.0, 1.2, 4.8];
            doc.gameplay.goal = [0.0, cur_y + 3.1, 0.0];
        }
        LevelTemplate::FloatingIslands => {
            doc.environment = EnvironmentConfig::alpine_fog();
            let b0 = add_box(&mut doc, "IslaInicio", [0.0, -0.6, 0.0], [9.0, 1.2, 9.0], 2, "Islas");
            doc.objects[b0].surface = 1;
            let b1 = add_box(&mut doc, "IslaHielo", [0.0, 0.2, -11.5], [7.0, 1.0, 7.0], 7, "Islas");
            doc.objects[b1].surface = 2;
            let b2 = add_box(&mut doc, "IslaSalto", [6.0, 1.2, -20.5], [5.5, 1.0, 5.5], 9, "Islas");
            doc.objects[b2].surface = 5;
            doc.objects[b2].surface_param = 14;
            let b3 = add_box(&mut doc, "PuenteMovil", [-2.0, 3.6, -27.5], [4.0, 0.7, 4.0], 6, "Islas");
            doc.objects[b3].mover = Some(MoverSpec {
                offset: [3.2, 0.0, 0.0],
                speed: 1.4,
            });
            add_box(&mut doc, "IslaMeta", [-2.0, 4.2, -37.5], [10.0, 1.4, 10.0], 11, "Islas");

            doc.entities.push(GameplayEntity {
                name: "CP_Hielo".into(),
                kind: "checkpoint".into(),
                position: [0.0, 1.7, -11.5],
                radius: 1.3,
                target: [0.0, 1.7, -11.5],
            });
            for (x, y, z) in [
                (0.0, 1.4, -6.0),
                (0.0, 2.0, -11.5),
                (6.0, 3.0, -20.5),
                (-2.0, 5.2, -27.5),
                (-2.0, 6.2, -34.5),
                (-4.2, 6.2, -37.5),
            ] {
                doc.entities.push(GameplayEntity {
                    name: doc.unique_entity_name("MonedaCielo"),
                    kind: "coin".into(),
                    position: [x, y, z],
                    radius: 0.85,
                    target: [x, y, z],
                });
            }
            doc.gameplay.spawn = [0.0, 1.4, 2.0];
            doc.gameplay.goal = [-2.0, 6.0, -39.0];
        }
        LevelTemplate::ArchTemple => {
            doc.environment = EnvironmentConfig::moonlight();
            add_box(&mut doc, "Explanada", [0.0, -0.5, -10.0], [18.0, 1.0, 32.0], 3, "Templo");

            for (name, z) in [("Arco1", -2.0), ("Arco2", -10.0), ("Arco3", -18.0)] {
                let mut a = SceneObject::new(name, "arch", [0.0, 3.2, z], [8.5, 6.4, 1.4]);
                a.material = Some(11);
                a.group = "Templo".into();
                doc.objects.push(a);
            }
            let mut stairs = SceneObject::new("Escalinata", "stairs", [0.0, 1.1, -21.5], [5.4, 2.2, 4.4]);
            stairs.material = Some(11);
            stairs.group = "Templo".into();
            doc.objects.push(stairs);

            add_box(&mut doc, "Santuario", [0.0, 1.1, -27.0], [9.5, 2.2, 7.0], 11, "Templo");
            let mut halo = SceneObject::new("CoronaToro", "torus", [0.0, 5.4, -27.0], [3.6, 0.9, 3.6]);
            halo.rotation = [90.0, 0.0, 0.0];
            halo.material = Some(4);
            halo.collider = false;
            halo.group = "Templo".into();
            doc.objects.push(halo);

            for (sx, z) in [(-6.5, -6.0), (6.5, -6.0), (-6.5, -14.0), (6.5, -14.0)] {
                let mut p = SceneObject::new(doc.unique_name("ColumnaTemplo"), "column", [sx, 2.8, z], [1.3, 5.6, 1.3]);
                p.material = Some(11);
                p.group = "Templo".into();
                doc.objects.push(p);
                doc.entities.push(GameplayEntity {
                    name: doc.unique_entity_name("MonedaTemplo"),
                    kind: "coin".into(),
                    position: [sx * 0.5, 1.3, z],
                    radius: 0.85,
                    target: [0.0, 1.3, z],
                });
            }

            doc.gameplay.spawn = [0.0, 1.2, 3.0];
            doc.gameplay.goal = [0.0, 3.4, -27.5];
        }
    }
    doc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_four_level_templates_validate_and_have_content() {
        for &tpl in LevelTemplate::ALL {
            let doc = build_template(tpl);
            doc.validate().unwrap();
            assert!(doc.collider_count() >= 4);
            assert!(!doc.entities.is_empty());
        }
    }
}
