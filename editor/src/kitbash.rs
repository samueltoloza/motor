//! Biblioteca de 12 conjuntos *Kitbash* modulares de varias piezas para
//! `arco-editor` v1.0 (Arquitectura, Naturaleza, Gameplay y Móviles).

use crate::scene::{GameplayEntity, MoverSpec, SceneDocument, SceneObject};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum KitbashCategory {
    All,
    Architecture,
    Nature,
    Gameplay,
    Movers,
}

impl KitbashCategory {
    pub const ALL: &'static [KitbashCategory] = &[
        KitbashCategory::All,
        KitbashCategory::Architecture,
        KitbashCategory::Nature,
        KitbashCategory::Gameplay,
        KitbashCategory::Movers,
    ];

    pub fn label(self) -> &'static str {
        match self {
            KitbashCategory::All => "Todo",
            KitbashCategory::Architecture => "Arquitectura",
            KitbashCategory::Nature => "Naturaleza",
            KitbashCategory::Gameplay => "Gameplay",
            KitbashCategory::Movers => "Móviles",
        }
    }
}

pub struct KitbashSpec {
    pub id: &'static str,
    pub name: &'static str,
    pub category: KitbashCategory,
    pub accent: [u8; 3],
    pub summary: &'static str,
}

pub const KITBASH_LIBRARY: &[KitbashSpec] = &[
    KitbashSpec { id: "watchtower", name: "Torre de Vigilancia", category: KitbashCategory::Architecture, accent: [196, 166, 128], summary: "Base, cuerpo, balcón y tejado cónico." },
    KitbashSpec { id: "suspension_bridge", name: "Puente Colgante", category: KitbashCategory::Architecture, accent: [164, 118, 72], summary: "Tablones, barandas y 4 pilares." },
    KitbashSpec { id: "mini_temple", name: "Templo Miniatura", category: KitbashCategory::Architecture, accent: [216, 206, 186], summary: "Podio, 4 columnas y frontón." },
    KitbashSpec { id: "monument_gate", name: "Puerta Monumental", category: KitbashCategory::Architecture, accent: [212, 188, 138], summary: "Arco doble con corona ornamental." },
    KitbashSpec { id: "lush_tree", name: "Árbol Frondoso", category: KitbashCategory::Nature, accent: [88, 178, 102], summary: "Tronco y doble copa escalonada." },
    KitbashSpec { id: "rock_cluster", name: "Grupo de Rocas", category: KitbashCategory::Nature, accent: [132, 138, 148], summary: "3 rocas orgánicas con colisión." },
    KitbashSpec { id: "jump_track", name: "Pista de Salto + Monedas", category: KitbashCategory::Gameplay, accent: [242, 186, 62], summary: "Trampolín, plataformas y 3 monedas." },
    KitbashSpec { id: "lava_trap", name: "Trampa de Lava", category: KitbashCategory::Gameplay, accent: [224, 82, 68], summary: "Fosa de daño con marco de piedra." },
    KitbashSpec { id: "portal_station", name: "Estación de Portal", category: KitbashCategory::Gameplay, accent: [168, 132, 218], summary: "Base con arco y portal enlazable." },
    KitbashSpec { id: "checkpoint_shrine", name: "Altar Checkpoint", category: KitbashCategory::Gameplay, accent: [96, 182, 232], summary: "Pedestal con pilares y checkpoint." },
    KitbashSpec { id: "vertical_elevator", name: "Ascensor Vertical", category: KitbashCategory::Movers, accent: [84, 196, 224], summary: "Estructura guía y cabina móvil Y." },
    KitbashSpec { id: "windmill_tower", name: "Plataforma Orbital", category: KitbashCategory::Movers, accent: [229, 152, 36], summary: "Torre central con pasarela oscilante." },
];

fn push_obj(
    doc: &mut SceneDocument,
    objs: &mut Vec<usize>,
    prefix: &str,
    kind: &str,
    center: [f64; 3],
    size: [f64; 3],
    mat: usize,
    group: &str,
    collider: bool,
) -> usize {
    let mut o = SceneObject::new(doc.unique_name(prefix), kind, center, size);
    o.material = Some(mat.min(doc.materials.len().saturating_sub(1)));
    o.group = group.into();
    o.collider = collider;
    let idx = doc.objects.len();
    doc.objects.push(o);
    objs.push(idx);
    idx
}

pub fn instantiate_kitbash(
    doc: &mut SceneDocument,
    id: &str,
    origin: [f64; 3],
) -> (Vec<usize>, Vec<usize>) {
    let [x, y, z] = origin;
    let mut objs = Vec::new();
    let mut ents = Vec::new();

    match id {
        "watchtower" => {
            push_obj(doc, &mut objs, "TorreBase", "box", [x, y + 0.6, z], [4.4, 1.2, 4.4], 3, "Torres", true);
            push_obj(doc, &mut objs, "TorreCuerpo", "box", [x, y + 4.0, z], [3.2, 5.6, 3.2], 11, "Torres", true);
            push_obj(doc, &mut objs, "TorreBalcon", "box", [x, y + 7.1, z], [4.6, 0.6, 4.6], 6, "Torres", true);
            push_obj(doc, &mut objs, "TorreTecho", "cone", [x, y + 9.2, z], [4.8, 3.6, 4.8], 4, "Torres", false);
        }
        "suspension_bridge" => {
            push_obj(doc, &mut objs, "PuenteTablero", "box", [x, y + 0.35, z], [3.2, 0.5, 11.0], 6, "Puentes", true);
            push_obj(doc, &mut objs, "BarandaIzq", "box", [x - 1.5, y + 1.0, z], [0.25, 0.9, 10.6], 6, "Puentes", true);
            push_obj(doc, &mut objs, "BarandaDer", "box", [x + 1.5, y + 1.0, z], [0.25, 0.9, 10.6], 6, "Puentes", true);
            for (px, pz) in [(-1.5, -5.0), (1.5, -5.0), (-1.5, 5.0), (1.5, 5.0)] {
                push_obj(doc, &mut objs, "PilarPuente", "column", [x + px, y + 1.8, z + pz], [0.65, 3.6, 0.65], 3, "Puentes", true);
            }
        }
        "mini_temple" => {
            push_obj(doc, &mut objs, "PodioTemplo", "box", [x, y + 0.5, z], [6.6, 1.0, 5.8], 11, "Templo", true);
            for (px, pz) in [(-2.4, -2.0), (2.4, -2.0), (-2.4, 2.0), (2.4, 2.0)] {
                push_obj(doc, &mut objs, "ColTemplo", "column", [x + px, y + 2.8, z + pz], [0.9, 3.6, 0.9], 11, "Templo", true);
            }
            push_obj(doc, &mut objs, "TechoTemplo", "box", [x, y + 4.9, z], [6.8, 0.7, 6.0], 3, "Templo", true);
            push_obj(doc, &mut objs, "Fronton", "cone", [x, y + 6.1, z], [5.8, 1.8, 5.8], 4, "Templo", false);
        }
        "monument_gate" => {
            push_obj(doc, &mut objs, "ArcoMon", "arch", [x, y + 2.8, z], [7.2, 5.6, 1.4], 11, "Puertas", true);
            push_obj(doc, &mut objs, "ToroMon", "torus", [x, y + 6.2, z], [2.4, 0.7, 2.4], 4, "Puertas", false);
            push_obj(doc, &mut objs, "PilarG_I", "column", [x - 4.0, y + 2.2, z], [1.2, 4.4, 1.2], 3, "Puertas", true);
            push_obj(doc, &mut objs, "PilarG_D", "column", [x + 4.0, y + 2.2, z], [1.2, 4.4, 1.2], 3, "Puertas", true);
        }
        "lush_tree" => {
            push_obj(doc, &mut objs, "TroncoK", "column", [x, y + 1.4, z], [0.65, 2.8, 0.65], 6, "Bosque", true);
            push_obj(doc, &mut objs, "CopaBaja", "cone", [x, y + 3.2, z], [3.2, 2.6, 3.2], 5, "Bosque", false);
            push_obj(doc, &mut objs, "CopaAlta", "cone", [x, y + 4.7, z], [2.2, 2.1, 2.2], 2, "Bosque", false);
        }
        "rock_cluster" => {
            let r1 = push_obj(doc, &mut objs, "RocaA", "sphere", [x, y + 0.6, z], [2.2, 1.4, 1.9], 3, "Rocas", true);
            doc.objects[r1].rotation = [8.0, 22.0, -5.0];
            let r2 = push_obj(doc, &mut objs, "RocaB", "sphere", [x + 1.4, y + 0.4, z + 0.8], [1.3, 0.9, 1.2], 3, "Rocas", true);
            doc.objects[r2].rotation = [-10.0, 64.0, 12.0];
            let r3 = push_obj(doc, &mut objs, "RocaC", "sphere", [x - 1.1, y + 0.35, z + 0.6], [1.1, 0.75, 1.0], 3, "Rocas", true);
            doc.objects[r3].rotation = [6.0, -35.0, -9.0];
        }
        "jump_track" => {
            let pad = push_obj(doc, &mut objs, "TrampolinK", "box", [x, y + 0.35, z], [2.8, 0.7, 2.8], 9, "Gameplay", true);
            doc.objects[pad].surface = 5;
            doc.objects[pad].surface_param = 13;
            push_obj(doc, &mut objs, "PlatAlta1", "box", [x, y + 3.2, z - 5.2], [3.4, 0.6, 3.4], 11, "Gameplay", true);
            push_obj(doc, &mut objs, "PlatAlta2", "box", [x, y + 4.4, z - 10.6], [3.8, 0.6, 3.8], 2, "Gameplay", true);
            for (cy, cz) in [(2.6, -2.5), (4.6, -5.2), (5.8, -10.6)] {
                let ei = doc.entities.len();
                doc.entities.push(GameplayEntity {
                    name: doc.unique_entity_name("MonedaK"),
                    kind: "coin".into(),
                    position: [x, y + cy, z + cz],
                    radius: 0.85,
                    target: [x, y + cy, z + cz],
                });
                ents.push(ei);
            }
        }
        "lava_trap" => {
            let lava = push_obj(doc, &mut objs, "LavaFosa", "box", [x, y + 0.2, z], [5.4, 0.4, 5.4], 9, "Trampas", true);
            doc.objects[lava].surface = 4;
            doc.objects[lava].surface_param = 25;
            push_obj(doc, &mut objs, "BordeN", "box", [x, y + 0.45, z - 2.9], [6.2, 0.9, 0.45], 3, "Trampas", true);
            push_obj(doc, &mut objs, "BordeS", "box", [x, y + 0.45, z + 2.9], [6.2, 0.9, 0.45], 3, "Trampas", true);
            push_obj(doc, &mut objs, "BordeE", "box", [x + 2.9, y + 0.45, z], [0.45, 0.9, 5.4], 3, "Trampas", true);
            push_obj(doc, &mut objs, "BordeO", "box", [x - 2.9, y + 0.45, z], [0.45, 0.9, 5.4], 3, "Trampas", true);
        }
        "portal_station" => {
            push_obj(doc, &mut objs, "BasePortal", "box", [x, y + 0.35, z], [4.4, 0.7, 4.4], 11, "Portales", true);
            push_obj(doc, &mut objs, "ArcoPortal", "arch", [x, y + 2.4, z], [4.2, 3.8, 0.9], 3, "Portales", true);
            let ei = doc.entities.len();
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("PortalK"),
                kind: "teleporter".into(),
                position: [x, y + 1.6, z],
                radius: 1.0,
                target: [x, y + 1.6, z - 10.0],
            });
            ents.push(ei);
        }
        "checkpoint_shrine" => {
            push_obj(doc, &mut objs, "AltarBase", "box", [x, y + 0.3, z], [3.8, 0.6, 3.8], 11, "Checkpoints", true);
            push_obj(doc, &mut objs, "AltarP1", "column", [x - 1.4, y + 1.5, z - 1.4], [0.55, 2.0, 0.55], 7, "Checkpoints", true);
            push_obj(doc, &mut objs, "AltarP2", "column", [x + 1.4, y + 1.5, z - 1.4], [0.55, 2.0, 0.55], 7, "Checkpoints", true);
            let ei = doc.entities.len();
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("CheckpointK"),
                kind: "checkpoint".into(),
                position: [x, y + 1.5, z],
                radius: 1.4,
                target: [x, y + 1.5, z],
            });
            ents.push(ei);
        }
        "vertical_elevator" => {
            push_obj(doc, &mut objs, "GuiaAscI", "column", [x - 2.0, y + 3.8, z], [0.5, 7.6, 0.5], 3, "Moviles", true);
            push_obj(doc, &mut objs, "GuiaAscD", "column", [x + 2.0, y + 3.8, z], [0.5, 7.6, 0.5], 3, "Moviles", true);
            let cab = push_obj(doc, &mut objs, "CabinaAsc", "box", [x, y + 3.6, z], [3.4, 0.55, 3.4], 6, "Moviles", true);
            doc.objects[cab].mover = Some(MoverSpec {
                offset: [0.0, 3.0, 0.0],
                speed: 1.4,
            });
        }
        "windmill_tower" | _ => {
            push_obj(doc, &mut objs, "NucOrbita", "column", [x, y + 2.6, z], [1.6, 5.2, 1.6], 3, "Moviles", true);
            let plat = push_obj(doc, &mut objs, "PasarelaMov", "box", [x + 4.2, y + 2.8, z], [4.2, 0.55, 2.6], 6, "Moviles", true);
            doc.objects[plat].mover = Some(MoverSpec {
                offset: [0.0, 0.0, 3.6],
                speed: 1.5,
            });
        }
    }

    (objs, ents)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_twelve_kitbash_assemblies_validate() {
        assert_eq!(KITBASH_LIBRARY.len(), 12);
        let mut doc = SceneDocument::example();
        for (k, spec) in KITBASH_LIBRARY.iter().enumerate() {
            let (objs, ents) = instantiate_kitbash(&mut doc, spec.id, [(k as f64) * 14.0, 0.0, 0.0]);
            assert!(!objs.is_empty() || !ents.is_empty());
        }
        doc.validate().unwrap();
    }
}
