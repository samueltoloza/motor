//! Empaquetador de juegos portables (`.exe` + escenas + campaña + assets + `juego.manifest.json`).
//! Al ejecutar el `.exe` empaquetado junto a su `juego.manifest.json`, la aplicación arranca
//! automáticamente en **Modo Juego Standalone** (menú principal -> partida -> victoria -> siguiente nivel).

use crate::campaign::load_campaign_manifest;
use crate::hud_studio::HudConfig;
use crate::scene::SceneDocument;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct GamePackageConfig {
    pub game_name: String,
    pub author: String,
    pub version: String,
    pub fullscreen: bool,
    pub include_campaign: bool,
    pub output_root: String,
}

impl Default for GamePackageConfig {
    fn default() -> Self {
        Self {
            game_name: "MiJuegoArco".into(),
            author: "Estudio Arco".into(),
            version: "1.0.0".into(),
            fullscreen: false,
            include_campaign: true,
            output_root: "dist".into(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct GameManifest {
    pub game_name: String,
    pub author: String,
    pub version: String,
    pub fullscreen: bool,
    pub levels: Vec<String>,
    pub hud: HudConfig,
    #[serde(skip)]
    pub base_dir: PathBuf,
}

impl Default for GameManifest {
    fn default() -> Self {
        Self {
            game_name: "MiJuegoArco".into(),
            author: "Estudio Arco".into(),
            version: "1.0.0".into(),
            fullscreen: false,
            levels: vec!["escenas/principal.json".into()],
            hud: HudConfig::default(),
            base_dir: PathBuf::new(),
        }
    }
}

impl GameManifest {
    pub fn load(path: &Path) -> Result<Self, String> {
        let txt = fs::read_to_string(path).map_err(|e| e.to_string())?;
        let mut m: Self = serde_json::from_str(&txt).map_err(|e| format!("manifest inválido: {e}"))?;
        m.base_dir = path.parent().unwrap_or_else(|| Path::new(".")).to_path_buf();
        Ok(m)
    }

    pub fn level_path(&self, index: usize) -> Option<PathBuf> {
        self.levels.get(index).map(|rel| self.base_dir.join(rel))
    }
}

#[derive(Clone, Debug)]
pub struct PackageReport {
    #[allow(dead_code)]
    pub output_dir: PathBuf,
    pub exe_path: PathBuf,
    #[allow(dead_code)]
    pub manifest_path: PathBuf,
    pub levels_packed: usize,
    pub assets_copied: usize,
}

fn slugify(name: &str) -> String {
    let s: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() {
                c.to_ascii_lowercase()
            } else {
                '_'
            }
        })
        .collect();
    let trimmed = s.trim_matches('_');
    if trimmed.is_empty() {
        "mi_juego_arco".into()
    } else {
        trimmed.to_string()
    }
}

fn copy_dir_files(src: &Path, dst: &Path) -> usize {
    if !src.is_dir() {
        return 0;
    }
    let _ = fs::create_dir_all(dst);
    let mut copied = 0usize;
    if let Ok(rd) = fs::read_dir(src) {
        for e in rd.flatten() {
            let p = e.path();
            if p.is_file() {
                if let Some(fname) = p.file_name() {
                    if fs::copy(&p, dst.join(fname)).is_ok() {
                        copied += 1;
                    }
                }
            }
        }
    }
    copied
}

pub fn package_standalone_game(
    doc: &SceneDocument,
    cfg: &GamePackageConfig,
    current_exe: &Path,
    asset_root: &Path,
    engine_root: &Path,
) -> Result<PackageReport, String> {
    let slug = slugify(&cfg.game_name);
    let out_base = if Path::new(&cfg.output_root).is_absolute() {
        PathBuf::from(&cfg.output_root)
    } else {
        engine_root.join(&cfg.output_root)
    };
    let output_dir = out_base.join(&slug);
    let scenes_dir = output_dir.join("escenas");
    fs::create_dir_all(&scenes_dir).map_err(|e| e.to_string())?;

    // 1. Copiar ejecutable portable
    let exe_name = if cfg!(windows) {
        format!("{slug}.exe")
    } else {
        slug.clone()
    };
    let exe_path = output_dir.join(exe_name);
    if current_exe.is_file() {
        fs::copy(current_exe, &exe_path).map_err(|e| format!("no se pudo copiar ejecutable: {e}"))?;
    }

    // 2. Guardar escena principal
    let mut levels = Vec::new();
    let main_rel = "escenas/principal.json".to_string();
    doc.save(&output_dir.join(&main_rel))?;
    levels.push(main_rel);

    // 3. Empaquetar niveles de campaña si existen
    if cfg.include_campaign {
        if let Some(camp) = load_campaign_manifest(engine_root) {
            for (i, lvl) in camp.levels.iter().enumerate() {
                let src = engine_root.join(&lvl.file);
                if src.is_file() {
                    let rel = format!("escenas/campana_{:02}.json", i + 1);
                    if fs::copy(&src, output_dir.join(&rel)).is_ok() {
                        levels.push(rel);
                    }
                }
            }
        }
    }

    // 4. Copiar assets del proyecto (modelos, texturas, audio)
    let mut assets_copied = 0usize;
    for sub in ["modelos", "texturas", "audio"] {
        assets_copied += copy_dir_files(&asset_root.join(sub), &output_dir.join(sub));
    }

    // 5. Escribir juego.manifest.json y LEEME.txt
    let manifest = GameManifest {
        game_name: cfg.game_name.clone(),
        author: cfg.author.clone(),
        version: cfg.version.clone(),
        fullscreen: cfg.fullscreen,
        levels: levels.clone(),
        hud: doc.studio.hud.clone(),
        base_dir: output_dir.clone(),
    };
    let manifest_path = output_dir.join("juego.manifest.json");
    let json = serde_json::to_string_pretty(&manifest).map_err(|e| e.to_string())?;
    fs::write(&manifest_path, json).map_err(|e| e.to_string())?;

    let readme = format!(
        "{}\nVersión: {}\nAutor: {}\n\nEjecuta '{}' para jugar en modo standalone.\nControles: WASD mover, Espacio saltar, Shift dash, J atacar, E interactuar, Esc pausa.\n",
        cfg.game_name,
        cfg.version,
        cfg.author,
        exe_path.file_name().and_then(|s| s.to_str()).unwrap_or("juego.exe")
    );
    let _ = fs::write(output_dir.join("LEEME.txt"), readme);

    Ok(PackageReport {
        output_dir,
        exe_path,
        manifest_path,
        levels_packed: levels.len(),
        assets_copied,
    })
}

/// Detecta automáticamente un `juego.manifest.json` junto al ejecutable para iniciar en modo juego.
pub fn detect_sibling_manifest() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let cand = exe.parent()?.join("juego.manifest.json");
    cand.is_file().then_some(cand)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    #[test]
    fn packages_portable_game_folder_with_manifest_and_assets() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or(Duration::from_secs(1))
            .as_nanos();
        let root = std::env::temp_dir().join(format!("arco_pkg_{nanos}"));
        fs::create_dir_all(root.join("audio")).unwrap();
        let fake_exe = root.join("runner.exe");
        fs::write(&fake_exe, b"MZfake").unwrap();
        fs::write(root.join("audio").join("a.wav"), b"RIFF").unwrap();

        let doc = SceneDocument::example();
        let cfg = GamePackageConfig {
            game_name: "Super Arco Quest".into(),
            include_campaign: false,
            output_root: "dist".into(),
            ..Default::default()
        };
        let rep = package_standalone_game(&doc, &cfg, &fake_exe, &root, &root).expect("package");
        assert!(rep.exe_path.is_file());
        assert!(rep.manifest_path.is_file());
        assert_eq!(rep.levels_packed, 1);
        assert_eq!(rep.assets_copied, 1);
        let m = GameManifest::load(&rep.manifest_path).expect("load manifest");
        assert_eq!(m.game_name, "Super Arco Quest");
        assert!(m.level_path(0).unwrap().is_file());
        let _ = fs::remove_dir_all(&root);
    }
}
