//! Entidades jugables extendidas (`studio.game_entities`) para crear juegos completos:
//! puertas con llave, llaves, interruptores, zonas trigger, enemigos IA, botiquines,
//! power-ups y NPCs con diálogo — guardables en JSON con 100% compatibilidad Python.

use crate::scene::SceneDocument;
use crate::script_engine::{EventTrigger, ScriptAction, ScriptRule};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum ExtendedEntityKind {
    Door,
    Key,
    Switch,
    TriggerZone,
    Enemy,
    HealthPack,
    Powerup,
    NpcDialogue,
}

impl ExtendedEntityKind {
    pub const ALL: &'static [ExtendedEntityKind] = &[
        ExtendedEntityKind::Door,
        ExtendedEntityKind::Key,
        ExtendedEntityKind::Switch,
        ExtendedEntityKind::TriggerZone,
        ExtendedEntityKind::Enemy,
        ExtendedEntityKind::HealthPack,
        ExtendedEntityKind::Powerup,
        ExtendedEntityKind::NpcDialogue,
    ];

    pub fn label(self) -> &'static str {
        match self {
            ExtendedEntityKind::Door => "Puerta",
            ExtendedEntityKind::Key => "Llave",
            ExtendedEntityKind::Switch => "Interruptor",
            ExtendedEntityKind::TriggerZone => "Zona Trigger",
            ExtendedEntityKind::Enemy => "Enemigo IA",
            ExtendedEntityKind::HealthPack => "Botiquín",
            ExtendedEntityKind::Powerup => "Power-Up",
            ExtendedEntityKind::NpcDialogue => "NPC Diálogo",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct GameEntity {
    pub id: String,
    pub name: String,
    pub kind: ExtendedEntityKind,
    pub position: [f64; 3],
    pub size: [f64; 3],
    pub radius: f32,
    pub tag: String,
    pub required_key: String,
    pub target_id: String,
    pub dialogue_text: String,
    pub hp: i32,
    pub damage: i32,
    pub speed: f32,
    pub detect_radius: f32,
    pub color: [f32; 3],
    pub enabled: bool,
}

impl Default for GameEntity {
    fn default() -> Self {
        Self::preset(ExtendedEntityKind::Key, "Llave_1", [0.0, 1.4, 0.0])
    }
}

impl GameEntity {
    pub fn preset(kind: ExtendedEntityKind, name: impl Into<String>, position: [f64; 3]) -> Self {
        let name = name.into();
        let slug = name.to_ascii_lowercase().replace(' ', "_");
        let (size, radius, required_key, target_id, dialogue, hp, dmg, spd, det, color) = match kind {
            ExtendedEntityKind::Door => ([3.2, 3.6, 0.65], 2.2, "llave_oro", "", "", 0, 0, 0.0, 0.0, [0.58, 0.36, 0.16]),
            ExtendedEntityKind::Key => ([0.8, 0.8, 0.8], 1.1, "", "", "", 0, 0, 0.0, 0.0, [1.0, 0.82, 0.16]),
            ExtendedEntityKind::Switch => ([0.9, 1.1, 0.9], 1.4, "", "puerta_1", "", 0, 0, 0.0, 0.0, [0.95, 0.28, 0.24]),
            ExtendedEntityKind::TriggerZone => ([4.0, 2.5, 4.0], 2.6, "", "", "", 0, 0, 0.0, 0.0, [0.22, 0.88, 1.0]),
            ExtendedEntityKind::Enemy => ([1.0, 1.8, 1.0], 0.9, "", "", "", 3, 20, 3.2, 11.0, [0.92, 0.22, 0.26]),
            ExtendedEntityKind::HealthPack => ([0.8, 0.8, 0.8], 1.1, "", "", "", 35, 0, 0.0, 0.0, [0.22, 0.92, 0.48]),
            ExtendedEntityKind::Powerup => ([0.85, 0.85, 0.85], 1.1, "", "", "", 0, 0, 0.0, 0.0, [0.76, 0.32, 1.0]),
            ExtendedEntityKind::NpcDialogue => ([1.0, 1.8, 1.0], 2.2, "", "", "¡Bienvenido! Encuentra la llave dorada para abrir la puerta.", 0, 0, 0.0, 0.0, [0.28, 0.72, 0.98]),
        };
        Self {
            id: slug.clone(),
            name,
            kind,
            position,
            size,
            radius,
            tag: slug,
            required_key: required_key.to_string(),
            target_id: target_id.to_string(),
            dialogue_text: dialogue.to_string(),
            hp,
            damage: dmg,
            speed: spd,
            detect_radius: det,
            color,
            enabled: true,
        }
    }
}

/// Inserta un kit completo de aventura (NPC, Llave, Puerta, Interruptor, Zona Trigger,
/// Enemigo IA, Botiquín y reglas de script conectadas) en 1 clic.
pub fn add_demo_adventure_kit(doc: &mut SceneDocument, origin: [f64; 3]) -> usize {
    let [ox, oy, oz] = origin;
    let mut key = GameEntity::preset(ExtendedEntityKind::Key, "LlaveOro", [ox - 3.5, oy + 1.4, oz + 2.0]);
    key.tag = "llave_oro".into();
    let mut door = GameEntity::preset(ExtendedEntityKind::Door, "PuertaSantuario", [ox, oy + 1.8, oz - 5.0]);
    door.tag = "puerta_santuario".into();
    door.required_key = "llave_oro".into();
    let mut sw = GameEntity::preset(ExtendedEntityKind::Switch, "PalancaNorte", [ox + 4.0, oy + 0.6, oz + 1.5]);
    sw.tag = "palanca_norte".into();
    sw.target_id = "puerta_santuario".into();
    let mut zone = GameEntity::preset(ExtendedEntityKind::TriggerZone, "ZonaAviso", [ox, oy + 1.2, oz + 4.0]);
    zone.tag = "zona_aviso".into();
    let mut enemy = GameEntity::preset(ExtendedEntityKind::Enemy, "GuardiaRojo", [ox + 2.5, oy + 1.0, oz - 2.2]);
    enemy.tag = "guardia_rojo".into();
    let med = GameEntity::preset(ExtendedEntityKind::HealthPack, "Botiquin_1", [ox - 4.0, oy + 1.0, oz - 1.5]);
    let mut npc = GameEntity::preset(ExtendedEntityKind::NpcDialogue, "GuiaArco", [ox - 2.0, oy + 1.0, oz + 4.5]);
    npc.dialogue_text = "Pulsa E para hablar, J para atacar y busca la llave dorada.".into();

    let added = vec![key, door, sw, zone, enemy, med, npc];
    let count = added.len();
    doc.studio.game_entities.extend(added);

    doc.studio.script_rules.push(ScriptRule {
        name: "Aviso inicial".into(),
        trigger: EventTrigger::OnEnterZone("zona_aviso".into()),
        actions: vec![ScriptAction::ShowDialogue {
            speaker: "Sistema".into(),
            text: "¡Zona de aventura! Derrota al guardia (J o pisotón) y abre la puerta.".into(),
            duration: 5.0,
        }],
        once: true,
        enabled: true,
    });
    doc.studio.script_rules.push(ScriptRule {
        name: "Llave abre santuario".into(),
        trigger: EventTrigger::OnKeyCollected("llave_oro".into()),
        actions: vec![
            ScriptAction::OpenDoor("puerta_santuario".into()),
            ScriptAction::AddScore(150),
            ScriptAction::ShowDialogue {
                speaker: "Guía".into(),
                text: "¡Conseguiste la Llave Dorada! La puerta se ha abierto.".into(),
                duration: 4.5,
            },
        ],
        once: true,
        enabled: true,
    });
    doc.studio.script_rules.push(ScriptRule {
        name: "Palanca abre puerta".into(),
        trigger: EventTrigger::OnSwitchPressed("palanca_norte".into()),
        actions: vec![ScriptAction::OpenDoor("puerta_santuario".into())],
        once: true,
        enabled: true,
    });
    doc.studio.script_rules.push(ScriptRule {
        name: "Recompensa guardia".into(),
        trigger: EventTrigger::OnEnemyDefeated("guardia_rojo".into()),
        actions: vec![
            ScriptAction::AddScore(250),
            ScriptAction::HealPlayer(20),
            ScriptAction::ShowDialogue {
                speaker: "Victoria".into(),
                text: "¡Guardia derrotado! +250 puntos y +20 HP.".into(),
                duration: 4.0,
            },
        ],
        once: true,
        enabled: true,
    });
    count
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_entity_presets_roundtrip_json() {
        let list: Vec<GameEntity> = ExtendedEntityKind::ALL
            .iter()
            .enumerate()
            .map(|(i, &k)| GameEntity::preset(k, format!("E_{i}"), [i as f64, 1.0, 0.0]))
            .collect();
        let json = serde_json::to_string(&list).expect("ser");
        let parsed: Vec<GameEntity> = serde_json::from_str(&json).expect("de");
        assert_eq!(parsed, list);
    }

    #[test]
    fn demo_adventure_kit_populates_entities_and_rules() {
        let mut doc = SceneDocument::example();
        let n = add_demo_adventure_kit(&mut doc, [0.0, 0.5, 0.0]);
        assert_eq!(n, 7);
        assert_eq!(doc.studio.game_entities.len(), 7);
        assert_eq!(doc.studio.script_rules.len(), 4);
    }
}
