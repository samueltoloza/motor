//! Explorador de Assets (*Content Browser*) con miniaturas en GPU,
//! categorías, filtro y estado de arrastrar-y-soltar (*drag & drop*) hacia el Viewport 3D.

use crate::textures::{load_image, resize_rgba};
use egui::{ColorImage, Context, TextureHandle, TextureOptions};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AssetKind {
    All,
    Scene,
    Model3D,
    Texture,
    Audio,
    Prefab,
}

impl AssetKind {
    pub const ALL: &'static [AssetKind] = &[
        AssetKind::All,
        AssetKind::Scene,
        AssetKind::Model3D,
        AssetKind::Texture,
        AssetKind::Audio,
        AssetKind::Prefab,
    ];

    pub fn label(self) -> &'static str {
        match self {
            AssetKind::All => "Todo",
            AssetKind::Scene => "Escenas",
            AssetKind::Model3D => "Modelos",
            AssetKind::Texture => "Texturas",
            AssetKind::Audio => "Audio",
            AssetKind::Prefab => "Prefabs",
        }
    }
}

#[derive(Clone, Debug)]
pub struct AssetEntry {
    pub path: PathBuf,
    pub rel_name: String,
    pub kind: AssetKind,
    pub size_bytes: u64,
    pub ext: String,
}

#[derive(Clone, Debug)]
pub enum ContentAction {
    OpenScene(PathBuf),
    SpawnModel(PathBuf),
    BindModelToSelected(PathBuf),
    AssignAlbedo(PathBuf),
    AssignNormal(PathBuf),
    AssignHdri(PathBuf),
    PreviewAudio(PathBuf),
    SpawnAudioEmitter(PathBuf),
    InstantiatePrefab(PathBuf),
    ImportExternalFile,
    GenerateStarterPack,
    Refresh,
}

#[derive(Default)]
pub struct ContentBrowserState {
    pub entries: Vec<AssetEntry>,
    pub category: Option<AssetKind>,
    pub filter: String,
    pub selected: Option<PathBuf>,
    pub dragging_asset: Option<AssetEntry>,
    pub thumbnails: HashMap<PathBuf, TextureHandle>,
    failed_thumbs: HashMap<PathBuf, ()>,
    pub last_scan_note: String,
}

fn classify_file(path: &Path) -> Option<(AssetKind, String)> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    let lower_name = path
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    let path_str = path.to_string_lossy().to_ascii_lowercase();
    if lower_name.ends_with(".autosave.json") || lower_name == "arco_editor_prefs.json" || lower_name == "proyecto.json" {
        return None;
    }
    let kind = match ext.as_str() {
        "obj" | "glb" | "gltf" => AssetKind::Model3D,
        "png" | "jpg" | "jpeg" | "bmp" | "tga" | "ppm" | "hdr" => AssetKind::Texture,
        "wav" | "mp3" | "ogg" => AssetKind::Audio,
        "json" => {
            if path_str.contains("prefab") {
                AssetKind::Prefab
            } else {
                AssetKind::Scene
            }
        }
        _ => return None,
    };
    Some((kind, ext))
}

fn walk_assets(root: &Path, dir: &Path, depth: u32, out: &mut Vec<AssetEntry>) {
    if depth > 3 || out.len() >= 256 {
        return;
    }
    let Ok(rd) = fs::read_dir(dir) else { return };
    for entry in rd.flatten() {
        let p = entry.path();
        if p.is_dir() {
            let name = p.file_name().and_then(|s| s.to_str()).unwrap_or("");
            if matches!(name, "target" | ".git" | "__pycache__" | "node_modules" | "tex_cache") {
                continue;
            }
            walk_assets(root, &p, depth + 1, out);
        } else if let Some((kind, ext)) = classify_file(&p) {
            let size_bytes = fs::metadata(&p).map(|m| m.len()).unwrap_or(0);
            let rel_name = p
                .strip_prefix(root)
                .map(|r| r.to_string_lossy().replace('\\', "/"))
                .unwrap_or_else(|_| {
                    p.file_name()
                        .and_then(|s| s.to_str())
                        .unwrap_or("asset")
                        .to_string()
                });
            out.push(AssetEntry {
                path: p,
                rel_name,
                kind,
                size_bytes,
                ext,
            });
        }
    }
}

impl ContentBrowserState {
    pub fn scan(&mut self, project_root: Option<&Path>, engine_root: &Path) {
        self.entries.clear();
        let primary_root = project_root.unwrap_or(engine_root);
        let folders = ["escenas", "modelos", "texturas", "audio", "prefabs", "build"];
        for sub in folders {
            let d = primary_root.join(sub);
            if d.is_dir() {
                walk_assets(primary_root, &d, 0, &mut self.entries);
            }
        }
        if project_root.is_some() {
            let eb = engine_root.join("build");
            if eb.is_dir() && primary_root != engine_root {
                walk_assets(engine_root, &eb, 0, &mut self.entries);
            }
        }
        self.entries.sort_by(|a, b| a.rel_name.cmp(&b.rel_name));
        self.entries.dedup_by(|a, b| a.path == b.path);
        self.last_scan_note = format!("{} asset(s)", self.entries.len());
    }

    pub fn active_category(&self) -> AssetKind {
        self.category.unwrap_or(AssetKind::All)
    }

    pub fn get_or_load_thumbnail(&mut self, ctx: &Context, path: &Path) -> Option<TextureHandle> {
        if let Some(h) = self.thumbnails.get(path) {
            return Some(h.clone());
        }
        if self.failed_thumbs.contains_key(path) || self.thumbnails.len() >= 64 {
            return None;
        }
        match load_image(path) {
            Ok(img) => {
                let small = resize_rgba(&img, 96, 96);
                let ci = ColorImage::from_rgba_unmultiplied(
                    [small.width as usize, small.height as usize],
                    &small.rgba,
                );
                let handle = ctx.load_texture(
                    format!("cb_thumb_{}", path.display()),
                    ci,
                    TextureOptions::LINEAR,
                );
                self.thumbnails.insert(path.to_path_buf(), handle.clone());
                Some(handle)
            }
            Err(_) => {
                self.failed_thumbs.insert(path.to_path_buf(), ());
                None
            }
        }
    }

    pub fn clear_thumbnails(&mut self) {
        self.thumbnails.clear();
        self.failed_thumbs.clear();
    }
}
