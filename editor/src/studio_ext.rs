//! Extensión de persistencia de nivel superior (`studio`) para `SceneDocument`.
//!
//! Se almacena como clave JSON top-level opcional `"studio"` (omitida cuando está vacía)
//! para conservar compatibilidad 100% con `src/engine/geometry/editor.py`, que ignora claves
//! desconocidas a nivel raíz y nunca tolera campos extra dentro de `SceneObject`.

use crate::game_entities::GameEntity;
use crate::gpu_viewport::PostFxConfig;
use crate::heightmap_terrain::HeightmapTerrain;
use crate::hud_studio::HudConfig;
use crate::lights_studio::StudioLight;
use crate::mesh_edit::EditableMesh;
use crate::particles_studio::ParticleEmitter;
use crate::script_engine::ScriptRule;
use crate::weather::WeatherState;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SavedKeyframe {
    pub time: f32,
    pub target: [f32; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub distance: f32,
}

impl Default for SavedKeyframe {
    fn default() -> Self {
        Self {
            time: 0.0,
            target: [0.0, 1.5, 0.0],
            yaw: 0.58,
            pitch: 0.42,
            distance: 20.0,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SavedBookmark {
    pub target: [f32; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub distance: f32,
}

impl Default for SavedBookmark {
    fn default() -> Self {
        Self {
            target: [0.0, 1.5, 0.0],
            yaw: 0.58,
            pitch: 0.42,
            distance: 20.0,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct MeshBinding {
    pub asset_path: String,
    pub normalize: bool,
    pub flip_uv_v: bool,
}

impl Default for MeshBinding {
    fn default() -> Self {
        Self {
            asset_path: String::new(),
            normalize: true,
            flip_uv_v: false,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct MaterialTextureBinding {
    pub albedo_path: Option<String>,
    pub normal_path: Option<String>,
    pub uv_scale: [f32; 2],
    pub normal_strength: f32,
    pub tex_blend: f32,
}

impl Default for MaterialTextureBinding {
    fn default() -> Self {
        Self {
            albedo_path: None,
            normal_path: None,
            uv_scale: [1.0, 1.0],
            normal_strength: 1.0,
            tex_blend: 1.0,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PrefabInstanceLink {
    pub prefab_name: String,
    pub instance_id: String,
    pub part_index: usize,
}

impl Default for PrefabInstanceLink {
    fn default() -> Self {
        Self {
            prefab_name: String::new(),
            instance_id: String::new(),
            part_index: 0,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct AudioEmitter {
    pub name: String,
    pub clip_path: String,
    pub position: [f64; 3],
    pub radius: f32,
    pub volume: f32,
    pub looping: bool,
    pub spatial: bool,
    pub enabled: bool,
}

impl Default for AudioEmitter {
    fn default() -> Self {
        Self {
            name: "Audio_1".into(),
            clip_path: String::new(),
            position: [0.0, 1.5, 0.0],
            radius: 14.0,
            volume: 0.8,
            looping: true,
            spatial: true,
            enabled: true,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PlaytestSfxConfig {
    pub enabled: bool,
    pub master_volume: f32,
    pub sfx_jump: String,
    pub sfx_coin: String,
    pub sfx_goal: String,
    pub bgm_clip: String,
}

impl Default for PlaytestSfxConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            master_volume: 0.8,
            sfx_jump: String::new(),
            sfx_coin: String::new(),
            sfx_goal: String::new(),
            bgm_clip: String::new(),
        }
    }
}

impl PlaytestSfxConfig {
    pub fn is_default(&self) -> bool {
        self.enabled
            && (self.master_volume - 0.8).abs() < 1e-4
            && self.sfx_jump.is_empty()
            && self.sfx_coin.is_empty()
            && self.sfx_goal.is_empty()
            && self.bgm_clip.is_empty()
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct StudioExtension {
    pub lights: Vec<StudioLight>,
    pub weather: WeatherState,
    pub water_enabled: bool,
    pub water_level: f32,
    pub clouds_enabled: bool,
    pub post_fx: PostFxConfig,
    pub procedural_tex: f32,
    pub shading_mode: u8,
    pub camera_keyframes: Vec<SavedKeyframe>,
    pub timeline_duration: f32,
    /// Mapa `hijo -> padre` por nombre de objeto.
    pub parents: BTreeMap<String, String>,
    /// Vínculos `nombre_objeto -> PrefabInstanceLink`.
    pub prefab_links: BTreeMap<String, PrefabInstanceLink>,
    /// Vínculos `nombre_objeto -> MeshBinding` (`.obj`, `.glb`, `.gltf`).
    pub mesh_bindings: BTreeMap<String, MeshBinding>,
    /// Vínculos `nombre_material -> MaterialTextureBinding`.
    pub material_textures: BTreeMap<String, MaterialTextureBinding>,
    pub hdri_sky_path: Option<String>,
    pub hdri_exposure: f32,
    pub audio_emitters: Vec<AudioEmitter>,
    pub playtest_sfx: PlaytestSfxConfig,
    pub bookmarks: [Option<SavedBookmark>; 6],
    pub heightmap: Option<HeightmapTerrain>,
    pub editable_meshes: BTreeMap<String, EditableMesh>,
    pub particle_emitters: Vec<ParticleEmitter>,
    pub game_entities: Vec<GameEntity>,
    pub script_rules: Vec<ScriptRule>,
    pub level_script: String,
    pub hud: HudConfig,
}

impl Default for StudioExtension {
    fn default() -> Self {
        Self {
            lights: Vec::new(),
            weather: WeatherState::default(),
            water_enabled: false,
            water_level: -0.35,
            clouds_enabled: true,
            post_fx: PostFxConfig::default(),
            procedural_tex: 0.75,
            shading_mode: 0,
            camera_keyframes: Vec::new(),
            timeline_duration: 10.0,
            parents: BTreeMap::new(),
            prefab_links: BTreeMap::new(),
            mesh_bindings: BTreeMap::new(),
            material_textures: BTreeMap::new(),
            hdri_sky_path: None,
            hdri_exposure: 1.0,
            audio_emitters: Vec::new(),
            playtest_sfx: PlaytestSfxConfig::default(),
            bookmarks: [None, None, None, None, None, None],
            heightmap: None,
            editable_meshes: BTreeMap::new(),
            particle_emitters: Vec::new(),
            game_entities: Vec::new(),
            script_rules: Vec::new(),
            level_script: String::new(),
            hud: HudConfig::default(),
        }
    }
}

impl StudioExtension {
    pub fn is_empty(&self) -> bool {
        self.lights.is_empty()
            && self.weather == WeatherState::default()
            && !self.water_enabled
            && (self.water_level - (-0.35)).abs() < 1e-4
            && self.clouds_enabled
            && self.post_fx == PostFxConfig::default()
            && (self.procedural_tex - 0.75).abs() < 1e-4
            && self.shading_mode == 0
            && self.camera_keyframes.is_empty()
            && (self.timeline_duration - 10.0).abs() < 1e-4
            && self.parents.is_empty()
            && self.prefab_links.is_empty()
            && self.mesh_bindings.is_empty()
            && self.material_textures.is_empty()
            && self.hdri_sky_path.is_none()
            && (self.hdri_exposure - 1.0).abs() < 1e-4
            && self.audio_emitters.is_empty()
            && self.playtest_sfx.is_default()
            && self.bookmarks.iter().all(|b| b.is_none())
            && self.heightmap.is_none()
            && self.editable_meshes.is_empty()
            && self.particle_emitters.is_empty()
            && self.game_entities.is_empty()
            && self.script_rules.is_empty()
            && self.level_script.is_empty()
            && self.hud.is_default()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lights_studio::LightAnim;
    use crate::weather::WeatherKind;

    #[test]
    fn studio_extension_default_is_empty_and_roundtrips() {
        let empty = StudioExtension::default();
        assert!(empty.is_empty());

        let mut ext = StudioExtension::default();
        ext.lights.push(StudioLight {
            name: "Antorcha_1".into(),
            position: [1.0, 2.5, -3.0],
            color: [1.0, 0.6, 0.2],
            intensity: 3.0,
            radius: 12.0,
            anim: LightAnim::Flicker,
            enabled: true,
        });
        ext.weather.kind = WeatherKind::Rain;
        ext.parents.insert("Hijo".into(), "Padre".into());
        ext.mesh_bindings.insert(
            "Estatua".into(),
            MeshBinding {
                asset_path: "modelos/estatua.obj".into(),
                normalize: true,
                flip_uv_v: false,
            },
        );
        ext.material_textures.insert(
            "stone".into(),
            MaterialTextureBinding {
                albedo_path: Some("texturas/ladrillo_albedo.png".into()),
                normal_path: Some("texturas/ladrillo_normal.png".into()),
                uv_scale: [2.0, 2.0],
                normal_strength: 1.2,
                tex_blend: 0.9,
            },
        );
        ext.audio_emitters.push(AudioEmitter {
            name: "Fogata".into(),
            clip_path: "audio/ambiente.wav".into(),
            ..Default::default()
        });
        ext.bookmarks[0] = Some(SavedBookmark {
            target: [0.0, 2.0, 0.0],
            yaw: 1.0,
            pitch: 0.3,
            distance: 15.0,
        });
        assert!(!ext.is_empty());

        let json = serde_json::to_string_pretty(&ext).expect("serialize studio");
        let parsed: StudioExtension = serde_json::from_str(&json).expect("deserialize studio");
        assert_eq!(parsed, ext);
    }

    #[test]
    fn studio_extension_ignores_missing_fields_on_deserialize() {
        let parsed: StudioExtension = serde_json::from_str("{}").expect("empty object");
        assert!(parsed.is_empty());
    }
}
