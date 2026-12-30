//! Sistema de proyecto (`proyecto.json`), preferencias del editor y auto-guardado con recuperación.

use crate::keybindings::KeybindingsConfig;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const PROJECT_SUBDIRS: &[&str] = &["escenas", "modelos", "texturas", "audio", "prefabs"];

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct ProjectManifest {
    pub name: String,
    pub version: String,
    pub main_scene: String,
    pub created_at_note: String,
    #[serde(skip)]
    pub root_dir: PathBuf,
}

impl Default for ProjectManifest {
    fn default() -> Self {
        Self {
            name: "MiProyectoArco".into(),
            version: "5.0.0".into(),
            main_scene: "escenas/principal.json".into(),
            created_at_note: "Creado con Arco Editor v5.0".into(),
            root_dir: PathBuf::new(),
        }
    }
}

impl ProjectManifest {
    pub fn manifest_path(dir: &Path) -> PathBuf {
        dir.join("proyecto.json")
    }

    pub fn ensure_subdirs(&self) -> Result<(), String> {
        fs::create_dir_all(&self.root_dir).map_err(|e| e.to_string())?;
        for sub in PROJECT_SUBDIRS {
            fs::create_dir_all(self.root_dir.join(sub)).map_err(|e| e.to_string())?;
        }
        Ok(())
    }

    pub fn create_or_open(dir: &Path, name: &str) -> Result<Self, String> {
        let path = Self::manifest_path(dir);
        let mut manifest = if path.is_file() {
            let txt = fs::read_to_string(&path).map_err(|e| e.to_string())?;
            serde_json::from_str::<Self>(&txt).map_err(|e| format!("proyecto.json inválido: {e}"))?
        } else {
            Self {
                name: if name.trim().is_empty() {
                    dir.file_name()
                        .and_then(|s| s.to_str())
                        .unwrap_or("MiProyectoArco")
                        .to_string()
                } else {
                    name.trim().to_string()
                },
                ..Default::default()
            }
        };
        manifest.root_dir = dir.to_path_buf();
        manifest.ensure_subdirs()?;
        manifest.save()?;
        Ok(manifest)
    }

    pub fn save(&self) -> Result<(), String> {
        if self.root_dir.as_os_str().is_empty() {
            return Err("root_dir vacío en ProjectManifest".into());
        }
        let path = Self::manifest_path(&self.root_dir);
        let json = serde_json::to_string_pretty(self).map_err(|e| e.to_string())?;
        fs::write(path, json).map_err(|e| e.to_string())
    }

    pub fn main_scene_path(&self) -> PathBuf {
        self.root_dir.join(&self.main_scene)
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct EditorPrefs {
    pub recent_files: Vec<String>,
    pub recent_projects: Vec<String>,
    pub autosave_enabled: bool,
    pub autosave_interval_secs: u64,
    pub layout_preset: String,
    pub master_volume: f32,
    pub keybindings: KeybindingsConfig,
}

impl Default for EditorPrefs {
    fn default() -> Self {
        Self {
            recent_files: Vec::new(),
            recent_projects: Vec::new(),
            autosave_enabled: true,
            autosave_interval_secs: 60,
            layout_preset: "default".into(),
            master_volume: 0.8,
            keybindings: KeybindingsConfig::default(),
        }
    }
}

impl EditorPrefs {
    pub fn prefs_path(engine_root: &Path) -> PathBuf {
        engine_root.join("build").join("arco_editor_prefs.json")
    }

    pub fn load(engine_root: &Path) -> Self {
        let p = Self::prefs_path(engine_root);
        let Ok(txt) = fs::read_to_string(p) else {
            return Self::default();
        };
        serde_json::from_str(&txt).unwrap_or_default()
    }

    pub fn save(&self, engine_root: &Path) -> Result<(), String> {
        let p = Self::prefs_path(engine_root);
        if let Some(parent) = p.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let json = serde_json::to_string_pretty(self).map_err(|e| e.to_string())?;
        fs::write(p, json).map_err(|e| e.to_string())
    }

    pub fn push_recent_file(&mut self, path: &Path) {
        let s = path.to_string_lossy().to_string();
        self.recent_files.retain(|x| x != &s);
        self.recent_files.insert(0, s);
        self.recent_files.truncate(12);
    }

    pub fn push_recent_project(&mut self, path: &Path) {
        let s = path.to_string_lossy().to_string();
        self.recent_projects.retain(|x| x != &s);
        self.recent_projects.insert(0, s);
        self.recent_projects.truncate(8);
    }
}

pub fn autosave_path_for(scene_path: &Path) -> PathBuf {
    let stem = scene_path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("escena");
    let parent = scene_path.parent().unwrap_or_else(|| Path::new("."));
    parent.join(format!("{stem}.autosave.json"))
}

pub fn has_newer_autosave(scene_path: &Path) -> Option<PathBuf> {
    let auto = autosave_path_for(scene_path);
    if !auto.is_file() {
        return None;
    }
    let auto_mod = fs::metadata(&auto).ok()?.modified().ok()?;
    let scene_mod = fs::metadata(scene_path).ok().and_then(|m| m.modified().ok());
    match scene_mod {
        Some(sm) if auto_mod > sm => Some(auto),
        None => Some(auto),
        _ => None,
    }
}

pub fn remove_autosave(scene_path: &Path) {
    let auto = autosave_path_for(scene_path);
    let _ = fs::remove_file(auto);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or(Duration::from_secs(1))
            .as_nanos();
        std::env::temp_dir().join(format!("arco_proj_{tag}_{nanos}"))
    }

    #[test]
    fn project_create_and_reopen_creates_subdirs() {
        let dir = temp_dir("create");
        let p = ProjectManifest::create_or_open(&dir, "Aventura").expect("create project");
        assert_eq!(p.name, "Aventura");
        for sub in PROJECT_SUBDIRS {
            assert!(dir.join(sub).is_dir(), "missing {sub}");
        }
        assert!(dir.join("proyecto.json").is_file());

        let reopened = ProjectManifest::create_or_open(&dir, "Otro").expect("reopen");
        assert_eq!(reopened.name, "Aventura");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn prefs_roundtrip_and_recent_dedup() {
        let root = temp_dir("prefs");
        let mut prefs = EditorPrefs::default();
        prefs.push_recent_file(Path::new("a.json"));
        prefs.push_recent_file(Path::new("b.json"));
        prefs.push_recent_file(Path::new("a.json"));
        assert_eq!(prefs.recent_files[0], "a.json");
        assert_eq!(prefs.recent_files.len(), 2);
        prefs.push_recent_project(Path::new("C:/Proj1"));
        prefs.save(&root).expect("save prefs");
        let loaded = EditorPrefs::load(&root);
        assert_eq!(loaded, prefs);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn autosave_detection_and_cleanup() {
        let dir = temp_dir("auto");
        fs::create_dir_all(&dir).unwrap();
        let scene = dir.join("nivel.json");
        fs::write(&scene, "{}").unwrap();
        assert!(has_newer_autosave(&scene).is_none());

        let auto = autosave_path_for(&scene);
        std::thread::sleep(Duration::from_millis(25));
        fs::write(&auto, "{\"auto\":true}").unwrap();
        assert_eq!(has_newer_autosave(&scene), Some(auto.clone()));
        remove_autosave(&scene);
        assert!(!auto.exists());
        let _ = fs::remove_dir_all(&dir);
    }
}
