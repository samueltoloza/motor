//! Gestor de Campaña y Balanceador de Dificultad (`campaign`) para `arco-editor` v4.0:
//! 5 perfiles de dificultad en 1 clic y generador de campaña progresiva de 5 niveles.

use crate::biome_gen::{generate_ice_citadel, generate_volcanic_fortress};
use crate::fantasy_gen::{generate_ancient_pyramid, generate_pirate_cove};
use crate::scene::SceneDocument;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DifficultyPreset {
    Relaxed,
    Standard,
    Challenge,
    ExtremeSpeedrun,
    LunarGravity,
}

impl DifficultyPreset {
    pub const ALL: &'static [DifficultyPreset] = &[
        DifficultyPreset::Relaxed,
        DifficultyPreset::Standard,
        DifficultyPreset::Challenge,
        DifficultyPreset::ExtremeSpeedrun,
        DifficultyPreset::LunarGravity,
    ];

    pub fn label(self) -> &'static str {
        match self {
            DifficultyPreset::Relaxed => "Relajado",
            DifficultyPreset::Standard => "Estándar",
            DifficultyPreset::Challenge => "Desafío",
            DifficultyPreset::ExtremeSpeedrun => "Speedrun",
            DifficultyPreset::LunarGravity => "Lunar",
        }
    }
}

pub fn apply_difficulty_preset(doc: &mut SceneDocument, preset: DifficultyPreset) {
    let (grav, spd, jmp, req_coins, mover_mult, dmg) = match preset {
        DifficultyPreset::Relaxed => (-15.0, 6.2, 8.2, false, 0.72, 10u16),
        DifficultyPreset::Standard => (-18.0, 5.5, 7.5, false, 1.0, 20),
        DifficultyPreset::Challenge => (-20.0, 5.5, 7.3, true, 1.35, 35),
        DifficultyPreset::ExtremeSpeedrun => (-22.0, 7.8, 8.4, true, 1.6, 50),
        DifficultyPreset::LunarGravity => (-7.2, 6.4, 6.2, false, 0.85, 15),
    };
    doc.gameplay.gravity = grav;
    doc.gameplay.move_speed = spd;
    doc.gameplay.jump_speed = jmp;
    doc.gameplay.require_all_coins = req_coins;
    for o in &mut doc.objects {
        if let Some(m) = &mut o.mover {
            m.speed = (m.speed * mover_mult).clamp(0.3, 18.0);
        }
        if o.collider && o.surface == 4 {
            o.surface_param = dmg;
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CampaignEntry {
    pub title: String,
    pub file: String,
    pub difficulty: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CampaignManifest {
    pub name: String,
    pub levels: Vec<CampaignEntry>,
}

pub fn generate_five_level_campaign(engine_root: &Path) -> Result<CampaignManifest, String> {
    let dir = engine_root.join("build");
    fs::create_dir_all(&dir).map_err(|e| format!("error creando build/: {e}"))?;

    let specs: [(&str, &str, DifficultyPreset, SceneDocument); 5] = [
        ("1. Valle del Despertar", "campana_01_valle.json", DifficultyPreset::Relaxed, SceneDocument::showcase()),
        ("2. Pirámide del Sol", "campana_02_piramide.json", DifficultyPreset::Standard, generate_ancient_pyramid(101)),
        ("3. Bahía Pirata", "campana_03_pirata.json", DifficultyPreset::Standard, generate_pirate_cove(202)),
        ("4. Ciudadela Helada", "campana_04_helada.json", DifficultyPreset::Challenge, generate_ice_citadel(303)),
        ("5. Fortaleza Volcánica", "campana_05_volcan.json", DifficultyPreset::ExtremeSpeedrun, generate_volcanic_fortress(404)),
    ];

    let mut levels = Vec::with_capacity(5);
    for (title, fname, diff, mut doc) in specs {
        apply_difficulty_preset(&mut doc, diff);
        let path = dir.join(fname);
        doc.save(&path)?;
        levels.push(CampaignEntry {
            title: title.into(),
            file: path.display().to_string(),
            difficulty: diff.label().into(),
        });
    }
    let manifest = CampaignManifest {
        name: "Campaña Arco v4.0".into(),
        levels,
    };
    let json = serde_json::to_string_pretty(&manifest)
        .map_err(|e| format!("error serializando campaña: {e}"))?;
    fs::write(dir.join("campana.json"), json)
        .map_err(|e| format!("error guardando campana.json: {e}"))?;
    Ok(manifest)
}

pub fn load_campaign_manifest(engine_root: &Path) -> Option<CampaignManifest> {
    let raw = fs::read_to_string(engine_root.join("build").join("campana.json")).ok()?;
    serde_json::from_str(&raw).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn difficulty_presets_keep_scene_valid() {
        let mut doc = SceneDocument::showcase();
        for &p in DifficultyPreset::ALL {
            apply_difficulty_preset(&mut doc, p);
            assert!(doc.validate().is_ok());
        }
    }

    #[test]
    fn generates_and_loads_five_level_campaign() {
        let tmp = std::env::temp_dir().join("arco_v4_campaign_test");
        let _ = fs::remove_dir_all(&tmp);
        let man = generate_five_level_campaign(&tmp).unwrap();
        assert_eq!(man.levels.len(), 5);
        let loaded = load_campaign_manifest(&tmp).unwrap();
        assert_eq!(loaded.levels.len(), 5);
        let _ = fs::remove_dir_all(&tmp);
    }
}
