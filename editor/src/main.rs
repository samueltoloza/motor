mod ai_nav;
mod analyzer;
mod anim_studio;
mod app;
mod architect;
mod audio_studio;
mod biome_gen;
mod blueprint;
mod brushes;
mod bulk_ops;
mod campaign;
mod character_studio;
mod cinema_pro;
mod city_gen;
mod content_browser;
mod export_pro;
mod fantasy_gen;
mod game_entities;
mod generators;
mod gpu_viewport;
mod graph_ui;
mod heightmap_terrain;
mod hierarchy;
mod hud_studio;
mod icons;
mod keybindings;
mod kitbash;
mod lights_studio;
mod logic_studio;
mod materials_studio;
mod mega_worlds;
mod mesh;
mod mesh_edit;
mod mesh_import;
mod modeling;
mod packager;
mod particles_studio;
mod physics_sim;
mod playtest;
mod project;
mod prompt_builder;
mod scene;
mod script_engine;
mod sculpt;
mod spline;
mod studio_ext;
mod symmetry;
mod templates;
mod terrain_pro;
mod textures;
mod theme;
mod timeline;
mod tools;
mod ui_assets;
mod ui_game_studio;
mod ui_hierarchy;
mod ui_modals;
mod ui_studio_panels;
mod viewport;
mod voxel;
mod weather;
mod world_painter;

use app::EditorApp;
use packager::{detect_sibling_manifest, GameManifest};
use std::path::PathBuf;

fn parse_args() -> (Option<PathBuf>, Option<PathBuf>) {
    let mut initial = None;
    let mut play_manifest = None;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--archivo" {
            initial = args.next().map(PathBuf::from);
        } else if arg == "--jugar" {
            play_manifest = args.next().map(PathBuf::from);
        }
    }
    if play_manifest.is_none() {
        play_manifest = detect_sibling_manifest();
    }
    (initial, play_manifest)
}

fn main() -> eframe::Result<()> {
    let (initial, manifest_path) = parse_args();
    let standalone = manifest_path.as_deref().and_then(|p| GameManifest::load(p).ok());
    let (title, fullscreen) = if let Some(ref m) = standalone {
        (format!("{} v{}", m.game_name, m.version), m.fullscreen)
    } else {
        (
            "Arco Editor v7.0 — FULL GAME & PACKAGER STUDIO (Rust + egui + wgpu)".into(),
            false,
        )
    };
    let mut vb = egui::ViewportBuilder::default()
        .with_title(title)
        .with_inner_size([1560.0, 920.0])
        .with_min_inner_size([1024.0, 640.0]);
    if fullscreen {
        vb = vb.with_fullscreen(true);
    }
    let options = eframe::NativeOptions {
        viewport: vb,
        renderer: eframe::Renderer::Wgpu,
        ..Default::default()
    };
    eframe::run_native(
        "Arco Editor",
        options,
        Box::new(move |cc| Ok(Box::new(EditorApp::new_with_mode(cc, initial, standalone)))),
    )
}
