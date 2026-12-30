//! Configuración editable y persistente de atajos de teclado (`EditorPrefs.keybindings`).

use egui::Key;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ShortcutAction {
    Move,
    Rotate,
    Scale,
    Universal,
    Focus,
    Isolate,
    Duplicate,
    Delete,
    Playtest,
    VoxelMode,
    MeshEditMode,
    TerrainSculptMode,
    Blueprint,
    Presentation,
}

impl ShortcutAction {
    pub const ALL: &'static [ShortcutAction] = &[
        ShortcutAction::Move,
        ShortcutAction::Rotate,
        ShortcutAction::Scale,
        ShortcutAction::Universal,
        ShortcutAction::Focus,
        ShortcutAction::Isolate,
        ShortcutAction::Duplicate,
        ShortcutAction::Delete,
        ShortcutAction::Playtest,
        ShortcutAction::VoxelMode,
        ShortcutAction::MeshEditMode,
        ShortcutAction::TerrainSculptMode,
        ShortcutAction::Blueprint,
        ShortcutAction::Presentation,
    ];

    pub fn id(self) -> &'static str {
        match self {
            ShortcutAction::Move => "move",
            ShortcutAction::Rotate => "rotate",
            ShortcutAction::Scale => "scale",
            ShortcutAction::Universal => "universal",
            ShortcutAction::Focus => "focus",
            ShortcutAction::Isolate => "isolate",
            ShortcutAction::Duplicate => "duplicate",
            ShortcutAction::Delete => "delete",
            ShortcutAction::Playtest => "playtest",
            ShortcutAction::VoxelMode => "voxel",
            ShortcutAction::MeshEditMode => "mesh_edit",
            ShortcutAction::TerrainSculptMode => "terrain_sculpt",
            ShortcutAction::Blueprint => "blueprint",
            ShortcutAction::Presentation => "presentation",
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            ShortcutAction::Move => "Mover (gizmo)",
            ShortcutAction::Rotate => "Rotar (gizmo)",
            ShortcutAction::Scale => "Escalar (gizmo)",
            ShortcutAction::Universal => "Universal (gizmo)",
            ShortcutAction::Focus => "Enfocar selección",
            ShortcutAction::Isolate => "Aislar selección",
            ShortcutAction::Duplicate => "Duplicar selección (Ctrl+)",
            ShortcutAction::Delete => "Borrar selección",
            ShortcutAction::Playtest => "Playtest en vivo",
            ShortcutAction::VoxelMode => "Modo Vóxel 3D",
            ShortcutAction::MeshEditMode => "Editor de Malla",
            ShortcutAction::TerrainSculptMode => "Esculpir Terreno",
            ShortcutAction::Blueprint => "Plano 2D / Blueprint",
            ShortcutAction::Presentation => "Modo Presentación",
        }
    }

    pub fn default_key(self) -> &'static str {
        match self {
            ShortcutAction::Move => "W",
            ShortcutAction::Rotate => "E",
            ShortcutAction::Scale => "R",
            ShortcutAction::Universal => "T",
            ShortcutAction::Focus => "F",
            ShortcutAction::Isolate => "H",
            ShortcutAction::Duplicate => "D",
            ShortcutAction::Delete => "Delete",
            ShortcutAction::Playtest => "F5",
            ShortcutAction::VoxelMode => "B",
            ShortcutAction::MeshEditMode => "M",
            ShortcutAction::TerrainSculptMode => "N",
            ShortcutAction::Blueprint => "F2",
            ShortcutAction::Presentation => "F11",
        }
    }
}

pub fn parse_key(name: &str) -> Option<Key> {
    match name.trim().to_ascii_uppercase().as_str() {
        "A" => Some(Key::A),
        "B" => Some(Key::B),
        "C" => Some(Key::C),
        "D" => Some(Key::D),
        "E" => Some(Key::E),
        "F" => Some(Key::F),
        "G" => Some(Key::G),
        "H" => Some(Key::H),
        "I" => Some(Key::I),
        "J" => Some(Key::J),
        "K" => Some(Key::K),
        "L" => Some(Key::L),
        "M" => Some(Key::M),
        "N" => Some(Key::N),
        "O" => Some(Key::O),
        "P" => Some(Key::P),
        "Q" => Some(Key::Q),
        "R" => Some(Key::R),
        "S" => Some(Key::S),
        "T" => Some(Key::T),
        "U" => Some(Key::U),
        "V" => Some(Key::V),
        "W" => Some(Key::W),
        "X" => Some(Key::X),
        "Y" => Some(Key::Y),
        "Z" => Some(Key::Z),
        "DELETE" | "DEL" | "SUPR" => Some(Key::Delete),
        "BACKSPACE" => Some(Key::Backspace),
        "SPACE" => Some(Key::Space),
        "TAB" => Some(Key::Tab),
        "F1" => Some(Key::F1),
        "F2" => Some(Key::F2),
        "F3" => Some(Key::F3),
        "F4" => Some(Key::F4),
        "F5" => Some(Key::F5),
        "F6" => Some(Key::F6),
        "F7" => Some(Key::F7),
        "F8" => Some(Key::F8),
        "F9" => Some(Key::F9),
        "F10" => Some(Key::F10),
        "F11" => Some(Key::F11),
        "F12" => Some(Key::F12),
        _ => None,
    }
}

pub fn key_name(key: Key) -> Option<&'static str> {
    Some(match key {
        Key::A => "A", Key::B => "B", Key::C => "C", Key::D => "D", Key::E => "E",
        Key::F => "F", Key::G => "G", Key::H => "H", Key::I => "I", Key::J => "J",
        Key::K => "K", Key::L => "L", Key::M => "M", Key::N => "N", Key::O => "O",
        Key::P => "P", Key::Q => "Q", Key::R => "R", Key::S => "S", Key::T => "T",
        Key::U => "U", Key::V => "V", Key::W => "W", Key::X => "X", Key::Y => "Y",
        Key::Z => "Z",
        Key::Delete => "Delete",
        Key::Backspace => "Backspace",
        Key::Space => "Space",
        Key::Tab => "Tab",
        Key::F1 => "F1", Key::F2 => "F2", Key::F3 => "F3", Key::F4 => "F4",
        Key::F5 => "F5", Key::F6 => "F6", Key::F7 => "F7", Key::F8 => "F8",
        Key::F9 => "F9", Key::F10 => "F10", Key::F11 => "F11", Key::F12 => "F12",
        _ => return None,
    })
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct KeybindingsConfig {
    pub bindings: BTreeMap<String, String>,
}

impl Default for KeybindingsConfig {
    fn default() -> Self {
        let mut bindings = BTreeMap::new();
        for &a in ShortcutAction::ALL {
            bindings.insert(a.id().to_string(), a.default_key().to_string());
        }
        Self { bindings }
    }
}

impl KeybindingsConfig {
    pub fn key_label(&self, action: ShortcutAction) -> &str {
        self.bindings
            .get(action.id())
            .map(|s| s.as_str())
            .unwrap_or_else(|| action.default_key())
    }

    pub fn egui_key(&self, action: ShortcutAction) -> Option<Key> {
        parse_key(self.key_label(action))
    }

    pub fn set_key(&mut self, action: ShortcutAction, name: &str) {
        if parse_key(name).is_some() {
            self.bindings.insert(action.id().to_string(), name.to_string());
        }
    }

    pub fn reset_defaults(&mut self) {
        *self = Self::default();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keybindings_default_remap_and_roundtrip() {
        let mut kb = KeybindingsConfig::default();
        assert_eq!(kb.egui_key(ShortcutAction::Move), Some(Key::W));
        assert_eq!(kb.egui_key(ShortcutAction::Playtest), Some(Key::F5));
        kb.set_key(ShortcutAction::Move, "G");
        assert_eq!(kb.egui_key(ShortcutAction::Move), Some(Key::G));
        let json = serde_json::to_string(&kb).expect("ser");
        let parsed: KeybindingsConfig = serde_json::from_str(&json).expect("de");
        assert_eq!(parsed, kb);
        kb.reset_defaults();
        assert_eq!(kb.egui_key(ShortcutAction::Move), Some(Key::W));
    }
}
