//! Ensamblador de Personajes y Enemigos Multipieza (`character_studio`) para `arco-editor` v4.0:
//! 7 arquetipos escalables con patrulla automática (*Estático, X, Z, Flotante*).

use crate::scene::{MoverSpec, SceneDocument, SceneObject};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CharacterKind {
    Knight,
    CyberBot,
    StoneGolem,
    Wizard,
    SkeletonBoss,
    SkyDrone,
    Turret,
}

impl CharacterKind {
    pub const ALL: &'static [CharacterKind] = &[
        CharacterKind::Knight,
        CharacterKind::CyberBot,
        CharacterKind::StoneGolem,
        CharacterKind::Wizard,
        CharacterKind::SkeletonBoss,
        CharacterKind::SkyDrone,
        CharacterKind::Turret,
    ];

    pub fn label(self) -> &'static str {
        match self {
            CharacterKind::Knight => "Caballero",
            CharacterKind::CyberBot => "Robot Ciber",
            CharacterKind::StoneGolem => "Gólem",
            CharacterKind::Wizard => "Hechicero",
            CharacterKind::SkeletonBoss => "Jefe Esqueleto",
            CharacterKind::SkyDrone => "Dron Volador",
            CharacterKind::Turret => "Torreta",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PatrolMode {
    Static,
    PatrolX,
    PatrolZ,
    Hover,
}

impl PatrolMode {
    pub const ALL: &'static [PatrolMode] = &[
        PatrolMode::Static,
        PatrolMode::PatrolX,
        PatrolMode::PatrolZ,
        PatrolMode::Hover,
    ];

    pub fn label(self) -> &'static str {
        match self {
            PatrolMode::Static => "Estático",
            PatrolMode::PatrolX => "Patrulla X",
            PatrolMode::PatrolZ => "Patrulla Z",
            PatrolMode::Hover => "Flotante",
        }
    }
}

#[derive(Clone, Debug)]
pub struct CharacterSpec {
    pub kind: CharacterKind,
    pub scale: f64,
    pub primary_mat: usize,
    pub accent_mat: usize,
    pub patrol: PatrolMode,
    pub patrol_range: f64,
}

impl Default for CharacterSpec {
    fn default() -> Self {
        Self {
            kind: CharacterKind::Knight,
            scale: 1.0,
            primary_mat: 3,
            accent_mat: 9,
            patrol: PatrolMode::Static,
            patrol_range: 3.5,
        }
    }
}

pub fn spawn_character(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    spec: &CharacterSpec,
) -> Vec<usize> {
    let sc = spec.scale.clamp(0.5, 3.0);
    let mat_len = doc.materials.len();
    let p_mat = Some(spec.primary_mat.min(mat_len.saturating_sub(1)));
    let a_mat = Some(spec.accent_mat.min(mat_len.saturating_sub(1)));
    let mover = match spec.patrol {
        PatrolMode::Static => None,
        PatrolMode::PatrolX => Some(MoverSpec { offset: [spec.patrol_range, 0.0, 0.0], speed: 1.5 }),
        PatrolMode::PatrolZ => Some(MoverSpec { offset: [0.0, 0.0, spec.patrol_range], speed: 1.5 }),
        PatrolMode::Hover => Some(MoverSpec { offset: [0.0, (spec.patrol_range * 0.35).max(0.6), 0.0], speed: 2.1 }),
    };

    let mut created = Vec::new();
    let mut add = |tag: &str, kind: &str, off: [f64; 3], size: [f64; 3], is_accent: bool, coll: bool| {
        if doc.objects.len() >= 4000 {
            return;
        }
        let mut o = SceneObject::new(
            doc.unique_name(&format!("{tag}_")),
            kind,
            [origin[0] + off[0] * sc, origin[1] + off[1] * sc, origin[2] + off[2] * sc],
            [size[0] * sc, size[1] * sc, size[2] * sc],
        );
        o.material = if is_accent { a_mat } else { p_mat };
        o.collider = coll;
        o.mover = if coll { mover.clone() } else { None };
        o.group = "Personajes".into();
        created.push(doc.objects.len());
        doc.objects.push(o);
    };

    match spec.kind {
        CharacterKind::Knight => {
            add("Cab", "box", [0.0, 0.9, 0.0], [0.85, 1.0, 0.55], false, true);
            add("CabCabeza", "sphere", [0.0, 1.72, 0.0], [0.58, 0.58, 0.58], false, false);
            add("CabEscudo", "box", [-0.62, 0.92, 0.25], [0.18, 0.85, 0.62], true, false);
            add("CabEspada", "box", [0.58, 1.25, 0.22], [0.12, 1.25, 0.14], true, false);
            add("CabCresta", "cone", [0.0, 2.15, 0.0], [0.28, 0.36, 0.28], true, false);
        }
        CharacterKind::CyberBot => {
            add("BotCuerpo", "box", [0.0, 1.0, 0.0], [1.0, 1.1, 0.8], false, true);
            add("BotCabeza", "box", [0.0, 1.85, 0.0], [0.68, 0.52, 0.62], false, false);
            add("BotVisor", "box", [0.0, 1.88, 0.32], [0.56, 0.16, 0.08], true, false);
            add("BotAntena", "column", [0.0, 2.35, 0.0], [0.08, 0.52, 0.08], true, false);
        }
        CharacterKind::StoneGolem => {
            add("GolemTorso", "box", [0.0, 1.5, 0.0], [1.8, 1.7, 1.2], false, true);
            add("GolemCabeza", "box", [0.0, 2.55, 0.1], [0.95, 0.72, 0.88], false, false);
            add("GolemBrazoI", "box", [-1.25, 1.35, 0.0], [0.65, 1.6, 0.75], false, false);
            add("GolemBrazoD", "box", [1.25, 1.35, 0.0], [0.65, 1.6, 0.75], false, false);
            add("GolemNucleo", "sphere", [0.0, 1.55, 0.62], [0.52, 0.52, 0.52], true, false);
        }
        CharacterKind::Wizard => {
            add("MagoTunica", "cone", [0.0, 0.95, 0.0], [1.05, 1.9, 1.05], false, true);
            add("MagoCabeza", "sphere", [0.0, 1.85, 0.0], [0.52, 0.52, 0.52], false, false);
            add("MagoSombrero", "cone", [0.0, 2.45, 0.0], [0.95, 0.85, 0.95], true, false);
            add("MagoBaston", "column", [0.65, 1.25, 0.15], [0.12, 2.2, 0.12], true, false);
        }
        CharacterKind::SkeletonBoss => {
            add("JefeBase", "box", [0.0, 1.4, 0.0], [1.5, 1.6, 0.9], false, true);
            add("JefeCraneo", "sphere", [0.0, 2.65, 0.0], [1.0, 0.95, 0.95], false, false);
            add("JefeCorona", "torus", [0.0, 3.2, 0.0], [1.1, 0.28, 1.1], true, false);
            add("JefeHombreraI", "sphere", [-1.05, 2.05, 0.0], [0.75, 0.75, 0.75], true, false);
            add("JefeHombreraD", "sphere", [1.05, 2.05, 0.0], [0.75, 0.75, 0.75], true, false);
        }
        CharacterKind::SkyDrone => {
            add("DronCuerpo", "sphere", [0.0, 2.6, 0.0], [1.05, 0.65, 1.05], false, true);
            add("DronAnillo", "torus", [0.0, 2.6, 0.0], [1.75, 0.22, 1.75], true, false);
            add("DronOjo", "sphere", [0.0, 2.6, 0.5], [0.36, 0.36, 0.36], true, false);
        }
        CharacterKind::Turret => {
            add("TorretaBase", "column", [0.0, 0.5, 0.0], [1.3, 1.0, 1.3], false, true);
            add("TorretaCabeza", "sphere", [0.0, 1.25, 0.0], [0.95, 0.8, 0.95], false, false);
            add("TorretaCanon", "box", [0.0, 1.28, 0.72], [0.28, 0.28, 1.15], true, false);
        }
    }
    created
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_seven_characters_and_patrols_validate() {
        let mut doc = SceneDocument::example();
        for (i, &kind) in CharacterKind::ALL.iter().enumerate() {
            let spec = CharacterSpec {
                kind,
                scale: 1.2,
                primary_mat: 3,
                accent_mat: 9,
                patrol: PatrolMode::ALL[i % PatrolMode::ALL.len()],
                patrol_range: 3.0,
            };
            assert!(spawn_character(&mut doc, [i as f64 * 4.0, 0.0, 0.0], &spec).len() >= 3);
        }
        assert!(doc.validate().is_ok());
    }
}
