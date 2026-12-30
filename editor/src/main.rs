mod app;
mod blueprint;
mod brushes;
mod bulk_ops;
mod city_gen;
mod generators;
mod gpu_viewport;
mod graph_ui;
mod icons;
mod kitbash;
mod logic_studio;
mod materials_studio;
mod mesh;
mod modeling;
mod playtest;
mod scene;
mod sculpt;
mod spline;
mod templates;
mod theme;
mod timeline;
mod tools;
mod viewport;
mod weather;
mod world_painter;

use app::EditorApp;
use std::path::PathBuf;

fn parse_path_arg() -> Option<PathBuf> {
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--archivo" {
            return args.next().map(PathBuf::from);
        }
    }
    None
}

fn main() -> eframe::Result<()> {
    let initial = parse_path_arg();
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("Arco Editor v2.0 — Apex World Studio (Rust + egui + wgpu)")
            .with_inner_size([1560.0, 920.0])
            .with_min_inner_size([1024.0, 640.0]),
        renderer: eframe::Renderer::Wgpu,
        ..Default::default()
    };
    eframe::run_native(
        "Arco Editor",
        options,
        Box::new(move |cc| Ok(Box::new(EditorApp::new(cc, initial)))),
    )
}
