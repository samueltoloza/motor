//! Aplicación principal de `arco-editor` v5.0 — PROJECT & ASSETS STUDIO:
//! 9 paneles consolidados con sub-pestañas (`egui_dock`), persistencia total (`studio`),
//! sistema de proyectos (`proyecto.json`) + auto-guardado con recuperación, parenting real
//! padre→hijo, prefabs vinculados, importador 3D (`.obj`/`.glb`/`.gltf`), texturas PBR +
//! normal maps + cielos HDRI en GPU, audio nativo (`winmm`) y Content Browser con Drag & Drop.

use crate::analyzer::evaluate_level;
use crate::anim_studio::{apply_motion_preset, generate_orbit_keyframes, MotionPreset};
use crate::architect::{
    generate_aqueduct_bridge, generate_dome, generate_spiral_tower, generate_vaulted_tunnel,
};
use crate::audio_studio::{generate_starter_sfx_pack, AudioEngine};
use crate::biome_gen::{generate_ice_citadel, generate_racing_circuit, generate_volcanic_fortress};
use crate::blueprint::{show_blueprint_tab, BlueprintState};
use crate::brushes::{BrushMode, ScatterKind};
use crate::bulk_ops::{show_bulk_ops_modal, BulkOpsState};
use crate::campaign::{
    apply_difficulty_preset, generate_five_level_campaign, load_campaign_manifest,
    CampaignManifest, DifficultyPreset,
};
use crate::character_studio::{spawn_character, CharacterKind, CharacterSpec, PatrolMode};
use crate::cinema_pro::apply_cinema_preset;
use crate::city_gen::{generate_cyber_city, generate_dungeon_complex, generate_japanese_pagoda};
use crate::content_browser::{ContentAction, ContentBrowserState};
use crate::export_pro::{
    export_full_level_pack, export_html_level_sheet, export_stl_ascii, export_svg_blueprint,
};
use crate::fantasy_gen::{generate_ancient_pyramid, generate_pirate_cove, generate_space_station};
use crate::generators::{
    export_wavefront_obj, generate_canyon_valley, generate_castle_citadel, generate_maze_courtyard,
    generate_parkour_course, generate_sky_archipelago, generate_spiral_staircase,
    generate_terraced_terrain, list_custom_prefabs, save_custom_prefab,
    write_bmp_rgba, CustomPrefab,
};
use crate::gpu_viewport::{ColorGrade, PostFxConfig, ShadingMode};
use crate::graph_ui::{show_graph_canvas, GraphCanvasState};
use crate::heightmap_terrain::HeightmapTerrain;
use crate::hierarchy::{
    cleanup_stale_links, instantiate_linked_prefab, on_object_renamed, parent_of,
    propagate_parent_delta, propagate_prefab_from_selection,
};
use crate::hud_studio::{GameScreenState, HudOverlayAction};
use crate::keybindings::ShortcutAction;
use crate::kitbash::{instantiate_kitbash, KitbashCategory, KITBASH_LIBRARY};
use crate::lights_studio::LightAnim;
use crate::logic_studio::{
    add_boss_arena, add_bounce_chain, add_portal_pair, add_sync_elevators, add_timed_trap_corridor,
};
use crate::materials_studio::{
    apply_material_theme_pack, count_material_usage, paint_material_sphere_preview,
    prune_unused_materials, THEME_PACKS,
};
use crate::mega_worlds::{generate_cloud_temple, generate_medieval_village, generate_scifi_lab};
use crate::mesh_edit::{EditableMesh, MeshEditMode};
use crate::mesh_import::{generate_sample_obj, load_mesh_any};
use crate::modeling::{
    add_railings, carve_opening, connect_two_objects, hollow_room, merge_bounding_box,
};
use crate::packager::{package_standalone_game, GameManifest, GamePackageConfig, PackageReport};
use crate::particles_studio::{ParticleEmitter, ParticlePreset};
use crate::physics_sim::{settle_selection_instant, spawn_physics_stack, PhysicsSandbox};
use crate::project::{
    autosave_path_for, has_newer_autosave, remove_autosave, EditorPrefs, ProjectManifest,
};
use crate::prompt_builder::{parse_prompt_line, parse_prompt_script, PromptCommand, QUICK_RECIPES};
use crate::studio_ext::{AudioEmitter, MeshBinding, SavedBookmark, SavedKeyframe};
use crate::symmetry::{expand_with_symmetry, SymmetryMode};
use crate::terrain_pro::{
    apply_thermal_erosion, carve_river_or_path, generate_fbm_terrain, TerrainProConfig,
    TerrainStyle,
};
use crate::textures::generate_starter_textures;
use crate::sculpt::{apply_sculpt_brush, create_sculpt_grid, SculptTool};
use crate::spline::SplineBuildMode;
use crate::templates::{build_template, LevelTemplate};
use crate::timeline::{show_timeline_ui, CameraKeyframe, TimelineState};
use crate::ui_assets::{show_audio_studio_panel, show_content_browser, show_material_texture_section};
use crate::ui_game_studio::{
    show_entities_ai_panel, show_hud_editor_panel, show_packager_modal, show_scripting_panel,
    PackagerModalAction,
};
use crate::ui_hierarchy::{show_parenting_controls, HierarchyExtAction};
use crate::ui_modals::show_editable_shortcuts_modal;
use crate::ui_studio_panels::{
    show_heightmap_panel, show_mesh_edit_panel, show_particles_panel, show_render_pro_section,
};
use crate::voxel::{apply_voxel_place, VoxelBrush};
use crate::weather::WeatherKind;
use crate::world_painter::{
    apply_heightmap_stamp, auto_paint_biomes, mood_config, populate_ecosystem, EcosystemKind,
    StampShape, STUDIO_MOODS,
};
use crate::icons::{
    entity_icon, icon_button, icon_chip, paint_icon, primary_cta_button, primitive_icon,
    tiny_icon_button, tray_icon_button, Icon,
};
use crate::mesh::{raycast_surface, PickTarget};
use crate::scene::{
    arco_palette, entity_label, primitive_label, surface_color, surface_name, EnvironmentConfig,
    GameplayEntity, History, MoverSpec, PrefabKind, SceneDocument, SceneMaterial, SceneObject,
    ENTITY_KINDS, PRIMITIVES,
};
use crate::theme;
use crate::tools::{
    apply_time_of_day, filter_palette_items, validate_reachability, CameraBookmark,
    CommandPaletteState, PaletteAction, PaletteItem, ReachabilityReport,
};
use crate::viewport::{PlaytestAudioEvent, ToolMode, ViewportAction, ViewportState};
use egui::{Color32, Pos2, RichText};
use egui_dock::{DockArea, DockState, NodeIndex, TabViewer};
use std::collections::{BTreeMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::mpsc::{self, Receiver};
use std::thread;
use std::time::{Duration, Instant};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Tab {
    Hierarchy,
    Library,
    Viewport,
    Blueprint,
    Inspector,
    LookDev,
    WorldStudio,
    SimLogic,
    BottomPanel,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum LibrarySubTab {
    Kitbash,
    Assistant,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum LookDevSubTab {
    Materials,
    Environment,
    LightsFx,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum WorldSubTab {
    Painter,
    Heightmap,
    MeshEdit,
    TerrainPro,
    Generators,
    Characters,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum SimLogicSubTab {
    Physics,
    EntitiesAi,
    Scripting,
    HudEditor,
    Particles,
    Audio,
    Graph,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum BottomSubTab {
    Content,
    Timeline,
    Audit,
    Analysis,
    Campaign,
    Console,
    History,
    Profiler,
}

enum TaskEvent {
    Log(String),
    Done(String),
}

pub struct EditorApp {
    doc: SceneDocument,
    path: PathBuf,
    primary: Option<PickTarget>,
    selected_objects: HashSet<usize>,
    clipboard: Vec<SceneObject>,
    rename_buf: String,
    rename_target_idx: Option<usize>,
    selected_material: usize,
    selected_node: usize,
    history: History,
    viewport: ViewportState,
    graph_state: GraphCanvasState,
    palette: CommandPaletteState,
    bookmarks: [Option<CameraBookmark>; 6],
    isolate_saved_hidden: Option<HashSet<String>>,
    show_shortcuts: bool,
    ctx_menu: Option<(Pos2, [f64; 3])>,
    bottom_tab: BottomSubTab,
    hidden: HashSet<String>,
    locked: HashSet<String>,
    filter: String,
    logs: Vec<String>,
    diagnostics_report: Vec<String>,
    dock_state: DockState<Tab>,
    new_node_op: String,
    new_node_val: [f64; 3],
    stamp_kind: String,
    array_count: usize,
    array_step: [f64; 3],
    radial_count: usize,
    radial_radius: f64,
    batch_group_buf: String,
    batch_mat_idx: usize,
    batch_convert_kind: String,
    time_of_day: f32,
    dirty: bool,
    engine_root: PathBuf,
    task_rx: Option<Receiver<TaskEvent>>,
    proc_rx: Option<Receiver<String>>,
    task_label: Option<String>,
    recent_files: Vec<PathBuf>,
    custom_prefabs: Vec<CustomPrefab>,
    prefab_name_buf: String,
    gen_seed: u64,
    gen_cols: usize,
    gen_rows: usize,
    gen_height: f64,
    gen_pk_count: usize,
    gen_pk_diff: f64,
    gen_spiral_steps: usize,
    gen_spiral_radius: f64,
    gen_spiral_height: f64,
    last_autosave: Instant,
    capture_counter: usize,
    timeline: TimelineState,
    lib_category: KitbashCategory,
    lib_filter: String,
    active_stamp_kitbash: Option<String>,
    sculpt_grid_cols: usize,
    sculpt_grid_rows: usize,
    design_slots: [Option<(String, SceneDocument)>; 3],
    reachability: Option<ReachabilityReport>,
    batch_ring_radius: f64,
    blueprint: BlueprintState,
    bulk_ops: BulkOpsState,
    style_clipboard: Option<(usize, bool, u8, u16)>,
    wp_stamp_shape: StampShape,
    wp_stamp_radius: f64,
    wp_stamp_amp: f64,
    wp_eco_kind: EcosystemKind,
    wp_eco_count: usize,
    gen_mega_count: usize,
    selection_sets: [Vec<usize>; 4],
    last_dup_offset: [f64; 3],
    arch_param_n: usize,
    arch_param_size: f64,
    physics: PhysicsSandbox,
    phys_explosion_strength: f32,
    assistant_input: String,
    assistant_script: String,
    assistant_log: Vec<String>,
    terrain_cfg: TerrainProConfig,
    char_spec: CharacterSpec,
    campaign: Option<CampaignManifest>,
    presentation_mode: bool,
    project: Option<ProjectManifest>,
    prefs: EditorPrefs,
    audio: AudioEngine,
    content_browser: ContentBrowserState,
    autosave_recovery_path: Option<PathBuf>,
    library_tab: LibrarySubTab,
    lookdev_tab: LookDevSubTab,
    world_tab: WorldSubTab,
    sim_tab: SimLogicSubTab,
    rebinding_shortcut: Option<ShortcutAction>,
    script_status: String,
    packager_open: bool,
    packager_cfg: GamePackageConfig,
    packager_report: Option<PackageReport>,
    packager_error: Option<String>,
    standalone: Option<GameManifest>,
    standalone_level_idx: usize,
}

fn apply_workspace_layout(preset: &str) -> DockState<Tab> {
    match preset {
        "architect" => {
            let mut ds = DockState::new(vec![Tab::Viewport]);
            let root = ds.main_surface_mut();
            let [vp, _right] = root.split_right(NodeIndex::root(), 0.54, vec![Tab::Blueprint, Tab::Inspector]);
            let [_vp, _left] = root.split_left(vp, 0.22, vec![Tab::Hierarchy]);
            ds
        }
        "lookdev" => {
            let mut ds = DockState::new(vec![Tab::Viewport]);
            let root = ds.main_surface_mut();
            let [vp, _right] = root.split_right(NodeIndex::root(), 0.68, vec![Tab::LookDev, Tab::WorldStudio]);
            let [_vp, _bot] = root.split_below(vp, 0.76, vec![Tab::BottomPanel]);
            ds
        }
        "focus" => {
            let mut ds = DockState::new(vec![Tab::Viewport]);
            let root = ds.main_surface_mut();
            let [_vp, _right] = root.split_right(NodeIndex::root(), 0.80, vec![Tab::Inspector]);
            ds
        }
        _ => default_dock_state(),
    }
}

fn default_dock_state() -> DockState<Tab> {
    let mut dock_state = DockState::new(vec![Tab::Viewport, Tab::Blueprint]);
    let root = dock_state.main_surface_mut();
    let [center, _left] = root.split_left(NodeIndex::root(), 0.21, vec![Tab::Hierarchy, Tab::Library]);
    let [center, _right] = root.split_right(
        center,
        0.72,
        vec![
            Tab::Inspector,
            Tab::LookDev,
            Tab::WorldStudio,
            Tab::SimLogic,
        ],
    );
    let [_center, _bottom] = root.split_below(center, 0.74, vec![Tab::BottomPanel]);
    dock_state
}

impl EditorApp {
    pub fn new_with_mode(
        cc: &eframe::CreationContext<'_>,
        initial_path: Option<PathBuf>,
        standalone: Option<GameManifest>,
    ) -> Self {
        let initial_override = standalone
            .as_ref()
            .and_then(|m| m.level_path(0))
            .or(initial_path);
        let mut app = Self::new(cc, initial_override);
        if let Some(manifest) = standalone {
            app.viewport.standalone_mode = true;
            app.viewport.has_next_level = manifest.levels.len() > 1;
            app.viewport.game_screen = GameScreenState::MainMenu;
            app.viewport.show_grid = false;
            app.viewport.show_markers = false;
            app.viewport.show_audio_gizmos = false;
            app.doc.studio.hud = manifest.hud.clone();
            app.viewport.playtest.start(&app.doc);
            app.standalone = Some(manifest);
            app.standalone_level_idx = 0;
        }
        app
    }

    pub fn new(cc: &eframe::CreationContext<'_>, initial_path: Option<PathBuf>) -> Self {
        theme::apply_obsidian_theme(&cc.egui_ctx);
        let engine_root = detect_engine_root();
        let path = initial_path
            .unwrap_or_else(|| engine_root.join("build").join("nivel_estudio.json"));
        let mut logs = Vec::new();
        let doc = if path.exists() {
            match SceneDocument::load(&path) {
                Ok(d) => {
                    logs.push(format!("Escena cargada: {}", path.display()));
                    d
                }
                Err(e) => {
                    logs.push(format!("ERROR al cargar {}: {e}", path.display()));
                    SceneDocument::showcase()
                }
            }
        } else {
            let demo = SceneDocument::showcase();
            if let Err(e) = demo.save(&path) {
                logs.push(format!("Aviso guardando escena inicial: {e}"));
            } else {
                logs.push(format!("Escena de estudio creada en {}", path.display()));
            }
            demo
        };

        let mut viewport = ViewportState::new(cc.wgpu_render_state.clone());
        viewport
            .camera
            .reset_to_scene(glam::Vec3::new(0.0, 2.0, -9.0), 22.0);
        viewport.mark_dirty();

        let recent_files = scan_scene_files(&engine_root);
        let custom_prefabs = list_custom_prefabs(&engine_root);
        let rename_buf = doc.objects.first().map(|o| o.name.clone()).unwrap_or_default();
        let mut selected_objects = HashSet::new();
        let primary = if doc.objects.is_empty() {
            None
        } else {
            selected_objects.insert(0);
            Some(PickTarget::Object(0))
        };

        let mut graph_state = GraphCanvasState::default();
        graph_state.auto_layout(&doc.nodes);

        let capture_counter = next_capture_index(&engine_root);
        let campaign = load_campaign_manifest(&engine_root);
        let prefs = EditorPrefs::load(&engine_root);
        let mut audio = AudioEngine::default();
        audio.set_master_volume(prefs.master_volume);
        let mut content_browser = ContentBrowserState::default();
        content_browser.scan(None, &engine_root);
        let autosave_recovery_path = has_newer_autosave(&path);

        let mut app = Self {
            doc,
            path,
            primary,
            selected_objects,
            clipboard: Vec::new(),
            rename_buf,
            rename_target_idx: primary.map(|_| 0),
            selected_material: 0,
            selected_node: 0,
            history: History::default(),
            viewport,
            graph_state,
            palette: CommandPaletteState::default(),
            bookmarks: [None, None, None, None, None, None],
            isolate_saved_hidden: None,
            show_shortcuts: false,
            ctx_menu: None,
            bottom_tab: BottomSubTab::Content,
            hidden: HashSet::new(),
            locked: HashSet::new(),
            filter: String::new(),
            logs,
            diagnostics_report: Vec::new(),
            dock_state: default_dock_state(),
            new_node_op: "move".into(),
            new_node_val: [0.0, 1.0, 0.0],
            stamp_kind: "box".into(),
            array_count: 3,
            array_step: [0.0, 0.0, -4.0],
            radial_count: 6,
            radial_radius: 4.5,
            batch_group_buf: String::new(),
            batch_mat_idx: 0,
            batch_convert_kind: "box".into(),
            time_of_day: 13.0,
            dirty: false,
            engine_root,
            task_rx: None,
            proc_rx: None,
            task_label: None,
            recent_files,
            custom_prefabs,
            prefab_name_buf: String::new(),
            gen_seed: 42,
            gen_cols: 6,
            gen_rows: 6,
            gen_height: 4.2,
            gen_pk_count: 8,
            gen_pk_diff: 0.55,
            gen_spiral_steps: 14,
            gen_spiral_radius: 3.2,
            gen_spiral_height: 7.5,
            last_autosave: Instant::now(),
            capture_counter,
            timeline: TimelineState::default(),
            lib_category: KitbashCategory::All,
            lib_filter: String::new(),
            active_stamp_kitbash: None,
            sculpt_grid_cols: 10,
            sculpt_grid_rows: 10,
            design_slots: [None, None, None],
            reachability: None,
            batch_ring_radius: 6.0,
            blueprint: BlueprintState::default(),
            bulk_ops: BulkOpsState::default(),
            style_clipboard: None,
            wp_stamp_shape: StampShape::Volcano,
            wp_stamp_radius: 14.0,
            wp_stamp_amp: 4.5,
            wp_eco_kind: EcosystemKind::AlpineForest,
            wp_eco_count: 14,
            gen_mega_count: 8,
            selection_sets: [Vec::new(), Vec::new(), Vec::new(), Vec::new()],
            last_dup_offset: [3.0, 0.0, 0.0],
            arch_param_n: 4,
            arch_param_size: 5.5,
            physics: PhysicsSandbox::default(),
            phys_explosion_strength: 18.0,
            assistant_input: String::new(),
            assistant_script: "puente 12\n5 monedas\nbosque 8\niluminar".into(),
            assistant_log: vec!["Asistente listo. Escribe 'ayuda' o elige una receta.".into()],
            terrain_cfg: TerrainProConfig::default(),
            char_spec: CharacterSpec::default(),
            campaign,
            presentation_mode: false,
            project: None,
            prefs,
            audio,
            content_browser,
            autosave_recovery_path,
            library_tab: LibrarySubTab::Kitbash,
            lookdev_tab: LookDevSubTab::Materials,
            world_tab: WorldSubTab::Painter,
            sim_tab: SimLogicSubTab::Physics,
            rebinding_shortcut: None,
            script_status: String::new(),
            packager_open: false,
            packager_cfg: GamePackageConfig::default(),
            packager_report: None,
            packager_error: None,
            standalone: None,
            standalone_level_idx: 0,
        };
        app.apply_studio_from_doc();
        app
    }

    fn resolve_asset_root(&self) -> PathBuf {
        self.project
            .as_ref()
            .map(|p| p.root_dir.clone())
            .unwrap_or_else(|| self.engine_root.clone())
    }

    fn to_relative_asset_path(&self, full: &Path) -> String {
        let root = self.resolve_asset_root();
        full.strip_prefix(&root)
            .or_else(|_| full.strip_prefix(&self.engine_root))
            .map(|r| r.to_string_lossy().replace('\\', "/"))
            .unwrap_or_else(|_| full.to_string_lossy().to_string())
    }

    fn sync_studio_into_doc(&mut self) {
        let s = &mut self.doc.studio;
        s.lights = self.viewport.light_studio.lights.clone();
        s.weather = self.viewport.weather.clone();
        s.water_enabled = self.viewport.show_water;
        s.water_level = self.viewport.water_level;
        s.clouds_enabled = self.viewport.show_clouds;
        s.post_fx = self.viewport.post_fx;
        s.procedural_tex = self.viewport.procedural_tex;
        s.shading_mode = self.viewport.shading_mode as u8;
        s.timeline_duration = self.timeline.duration;
        s.camera_keyframes = self
            .timeline
            .keyframes
            .iter()
            .map(|k| SavedKeyframe {
                time: k.time,
                target: k.target.to_array(),
                yaw: k.yaw,
                pitch: k.pitch,
                distance: k.distance,
            })
            .collect();
        s.hdri_exposure = self.viewport.hdri_exposure;
        for i in 0..6 {
            s.bookmarks[i] = self.bookmarks[i].as_ref().map(|b| SavedBookmark {
                target: b.target.to_array(),
                yaw: b.yaw,
                pitch: b.pitch,
                distance: b.distance,
            });
        }
    }

    fn apply_studio_from_doc(&mut self) {
        let s = self.doc.studio.clone();
        self.viewport.light_studio.lights = s.lights;
        self.viewport.weather = s.weather;
        self.viewport.show_water = s.water_enabled;
        self.viewport.water_level = s.water_level;
        self.viewport.show_clouds = s.clouds_enabled;
        self.viewport.post_fx = s.post_fx;
        self.viewport.procedural_tex = s.procedural_tex;
        self.viewport.shading_mode = match s.shading_mode {
            1 => ShadingMode::Albedo,
            2 => ShadingMode::Normals,
            3 => ShadingMode::Slope,
            4 => ShadingMode::Surface,
            5 => ShadingMode::Toon,
            6 => ShadingMode::Clay,
            7 => ShadingMode::XRay,
            8 => ShadingMode::TechCad,
            9 => ShadingMode::HeatMap,
            10 => ShadingMode::Blueprint,
            11 => ShadingMode::MatcapGold,
            12 => ShadingMode::Synthwave,
            13 => ShadingMode::NightVision,
            14 => ShadingMode::PixelArt,
            15 => ShadingMode::Comic,
            16 => ShadingMode::Thermal,
            _ => ShadingMode::Pbr,
        };
        self.timeline.duration = s.timeline_duration.max(1.0);
        self.timeline.keyframes = s
            .camera_keyframes
            .into_iter()
            .map(|k| CameraKeyframe {
                time: k.time,
                target: glam::Vec3::from_array(k.target),
                yaw: k.yaw,
                pitch: k.pitch,
                distance: k.distance,
            })
            .collect();
        self.viewport.hdri_exposure = s.hdri_exposure.clamp(0.2, 4.0);
        self.audio.set_master_volume(s.playtest_sfx.master_volume);
        for i in 0..6 {
            self.bookmarks[i] = s.bookmarks[i].as_ref().map(|b| CameraBookmark {
                name: format!("Cámara {}", i + 1),
                target: glam::Vec3::from_array(b.target),
                yaw: b.yaw,
                pitch: b.pitch,
                distance: b.distance,
                ortho: false,
            });
        }
        let proj_root = self.project.as_ref().map(|p| p.root_dir.as_path());
        let errs = self
            .viewport
            .sync_asset_caches(&self.doc, proj_root, &self.engine_root);
        for e in errs {
            self.log(format!("AVISO asset: {e}"));
        }
    }

    fn refresh_asset_caches(&mut self) {
        let proj_root = self.project.as_ref().map(|p| p.root_dir.as_path());
        let errs = self
            .viewport
            .sync_asset_caches(&self.doc, proj_root, &self.engine_root);
        for e in errs {
            self.log(format!("AVISO asset: {e}"));
        }
    }

    fn new_project_dialog(&mut self) {
        if let Some(dir) = rfd::FileDialog::new().set_title("Seleccionar carpeta para Nuevo Proyecto").pick_folder() {
            let name = dir.file_name().and_then(|s| s.to_str()).unwrap_or("MiProyectoArco").to_string();
            match ProjectManifest::create_or_open(&dir, &name) {
                Ok(p) => {
                    let main_sc = p.main_scene_path();
                    if !main_sc.exists() {
                        self.sync_studio_into_doc();
                        let _ = self.doc.save(&main_sc);
                    }
                    self.prefs.push_recent_project(&dir);
                    let _ = self.prefs.save(&self.engine_root);
                    self.project = Some(p);
                    self.path = main_sc;
                    self.content_browser.clear_thumbnails();
                    self.content_browser.scan(self.project.as_ref().map(|m| m.root_dir.as_path()), &self.engine_root);
                    self.log(format!("Proyecto listo: {}", dir.display()));
                }
                Err(e) => self.log(format!("ERROR proyecto: {e}")),
            }
        }
    }

    fn open_project_dialog(&mut self) {
        if let Some(dir) = rfd::FileDialog::new().set_title("Abrir carpeta de Proyecto Arco").pick_folder() {
            match ProjectManifest::create_or_open(&dir, "") {
                Ok(p) => {
                    let main_sc = p.main_scene_path();
                    self.prefs.push_recent_project(&dir);
                    let _ = self.prefs.save(&self.engine_root);
                    self.project = Some(p);
                    self.content_browser.clear_thumbnails();
                    self.content_browser.scan(self.project.as_ref().map(|m| m.root_dir.as_path()), &self.engine_root);
                    if main_sc.is_file() {
                        self.load_path(main_sc);
                    }
                    self.log(format!("Proyecto abierto: {}", dir.display()));
                }
                Err(e) => self.log(format!("ERROR abriendo proyecto: {e}")),
            }
        }
    }

    fn import_external_asset_dialog(&mut self, filter_kind: &str) {
        let dialog = rfd::FileDialog::new();
        let dialog = match filter_kind {
            "model" => dialog.add_filter("Modelos 3D", &["obj", "glb", "gltf"]),
            "texture" => dialog.add_filter("Texturas / HDRI", &["png", "jpg", "jpeg", "bmp", "tga", "ppm", "hdr"]),
            "audio" => dialog.add_filter("Audio", &["wav", "mp3", "ogg"]),
            _ => dialog.add_filter("Assets Arco", &["obj", "glb", "gltf", "png", "jpg", "jpeg", "bmp", "tga", "hdr", "wav", "mp3"]),
        };
        let Some(src) = dialog.pick_file() else { return };
        let ext = src.extension().and_then(|s| s.to_str()).unwrap_or("").to_ascii_lowercase();
        let sub = match ext.as_str() {
            "obj" | "glb" | "gltf" => "modelos",
            "png" | "jpg" | "jpeg" | "bmp" | "tga" | "ppm" | "hdr" => "texturas",
            "wav" | "mp3" | "ogg" => "audio",
            _ => "build",
        };
        let root = self.resolve_asset_root();
        let dst_dir = root.join(sub);
        let _ = fs::create_dir_all(&dst_dir);
        let fname = src.file_name().unwrap_or_default();
        let dst = dst_dir.join(fname);
        if src != dst {
            if let Err(e) = fs::copy(&src, &dst) {
                self.log(format!("ERROR copiando asset: {e}"));
                return;
            }
        }
        self.content_browser.clear_thumbnails();
        self.content_browser.scan(self.project.as_ref().map(|m| m.root_dir.as_path()), &self.engine_root);
        self.log(format!("Asset importado en {}", dst.display()));
        match sub {
            "modelos" => self.spawn_imported_model(&dst, [0.0, 2.0, -4.0]),
            "texturas" if ext == "hdr" => {
                let rel = self.to_relative_asset_path(&dst);
                self.doc.studio.hdri_sky_path = Some(rel);
                self.viewport.invalidate_texture_uploads();
                self.refresh_asset_caches();
                self.dirty = true;
            }
            "texturas" => {
                if let Some(mat) = self.doc.materials.get(self.selected_material) {
                    let mname = mat.name.clone();
                    let rel = self.to_relative_asset_path(&dst);
                    self.doc.studio.material_textures.entry(mname).or_default().albedo_path = Some(rel);
                    self.viewport.invalidate_texture_uploads();
                    self.refresh_asset_caches();
                    self.dirty = true;
                }
            }
            _ => {}
        }
    }

    fn spawn_imported_model(&mut self, path: &Path, pos: [f64; 3]) {
        let size = match load_mesh_any(path) {
            Ok(m) => {
                let s = m.original_size();
                let max_d = s[0].max(s[1]).max(s[2]).max(0.1);
                let scale = (4.0 / max_d).min(3.0).max(0.25);
                [(s[0] * scale).max(0.4), (s[1] * scale).max(0.4), (s[2] * scale).max(0.4)]
            }
            Err(e) => {
                self.log(format!("ERROR importando modelo 3D: {e}"));
                return;
            }
        };
        self.history.snapshot("Importar modelo 3D", &self.doc);
        let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("Modelo");
        let name = self.doc.unique_name(&format!("{stem}_"));
        let mut obj = SceneObject::new(name.clone(), "box", pos, size);
        obj.group = "Modelos3D".into();
        let idx = self.doc.objects.len();
        self.doc.objects.push(obj);
        let rel = self.to_relative_asset_path(path);
        self.doc.studio.mesh_bindings.insert(
            name,
            MeshBinding {
                asset_path: rel.clone(),
                normalize: true,
                flip_uv_v: false,
            },
        );
        self.select_single(Some(PickTarget::Object(idx)));
        self.refresh_asset_caches();
        self.dirty = true;
        self.log(format!("Modelo 3D añadido: {rel}"));
    }

    fn generate_starter_asset_pack(&mut self) {
        let root = self.resolve_asset_root();
        let obj_path = root.join("modelos").join("cristal_muestra.obj");
        let _ = generate_sample_obj(&obj_path);
        match generate_starter_textures(&root.join("texturas")) {
            Ok(v) => self.log(format!("{} texturas/HDR generados.", v.len())),
            Err(e) => self.log(format!("ERROR texturas: {e}")),
        }
        match generate_starter_sfx_pack(&root.join("audio")) {
            Ok(v) => {
                let c_rel = self.to_relative_asset_path(&root.join("audio").join("moneda.wav"));
                let j_rel = self.to_relative_asset_path(&root.join("audio").join("salto.wav"));
                let g_rel = self.to_relative_asset_path(&root.join("audio").join("meta.wav"));
                let b_rel = self.to_relative_asset_path(&root.join("audio").join("ambiente.wav"));
                if self.doc.studio.playtest_sfx.sfx_coin.is_empty() {
                    self.doc.studio.playtest_sfx.sfx_coin = c_rel;
                }
                if self.doc.studio.playtest_sfx.sfx_jump.is_empty() {
                    self.doc.studio.playtest_sfx.sfx_jump = j_rel;
                }
                if self.doc.studio.playtest_sfx.sfx_goal.is_empty() {
                    self.doc.studio.playtest_sfx.sfx_goal = g_rel;
                }
                if self.doc.studio.playtest_sfx.bgm_clip.is_empty() {
                    self.doc.studio.playtest_sfx.bgm_clip = b_rel;
                }
                self.dirty = true;
                self.log(format!("{} archivos WAV generados y asignados a Playtest.", v.len()));
            }
            Err(e) => self.log(format!("ERROR SFX: {e}")),
        }
        self.content_browser.clear_thumbnails();
        self.content_browser.scan(self.project.as_ref().map(|m| m.root_dir.as_path()), &self.engine_root);
    }

    fn handle_content_action(&mut self, action: ContentAction) {
        match action {
            ContentAction::Refresh => {
                self.content_browser.clear_thumbnails();
                self.content_browser.scan(self.project.as_ref().map(|m| m.root_dir.as_path()), &self.engine_root);
            }
            ContentAction::ImportExternalFile => self.import_external_asset_dialog("any"),
            ContentAction::GenerateStarterPack => self.generate_starter_asset_pack(),
            ContentAction::OpenScene(p) => self.load_path(p),
            ContentAction::SpawnModel(p) => {
                let c = self.viewport.camera.target;
                self.spawn_imported_model(&p, [c.x as f64, (c.y as f64).max(1.0), c.z as f64]);
            }
            ContentAction::BindModelToSelected(p) => {
                if let Some(PickTarget::Object(idx)) = self.primary {
                    if let Some(o) = self.doc.objects.get(idx) {
                        let name = o.name.clone();
                        let rel = self.to_relative_asset_path(&p);
                        self.doc.studio.mesh_bindings.insert(
                            name,
                            MeshBinding { asset_path: rel, normalize: true, flip_uv_v: false },
                        );
                        self.refresh_asset_caches();
                        self.dirty = true;
                    }
                }
            }
            ContentAction::AssignAlbedo(p) => {
                if let Some(mat) = self.doc.materials.get(self.selected_material) {
                    let mname = mat.name.clone();
                    let rel = self.to_relative_asset_path(&p);
                    self.doc.studio.material_textures.entry(mname.clone()).or_default().albedo_path = Some(rel);
                    self.viewport.invalidate_texture_uploads();
                    self.refresh_asset_caches();
                    self.dirty = true;
                    self.log(format!("Albedo asignado a material '{mname}'."));
                }
            }
            ContentAction::AssignNormal(p) => {
                if let Some(mat) = self.doc.materials.get(self.selected_material) {
                    let mname = mat.name.clone();
                    let rel = self.to_relative_asset_path(&p);
                    self.doc.studio.material_textures.entry(mname.clone()).or_default().normal_path = Some(rel);
                    self.viewport.invalidate_texture_uploads();
                    self.refresh_asset_caches();
                    self.dirty = true;
                    self.log(format!("Normal Map asignado a material '{mname}'."));
                }
            }
            ContentAction::AssignHdri(p) => {
                let rel = self.to_relative_asset_path(&p);
                self.doc.studio.hdri_sky_path = Some(rel);
                self.viewport.invalidate_texture_uploads();
                self.refresh_asset_caches();
                self.dirty = true;
                self.log("Cielo HDRI actualizado.");
            }
            ContentAction::PreviewAudio(p) => {
                self.audio.play_sfx_file(&p);
            }
            ContentAction::SpawnAudioEmitter(p) => {
                let c = self.viewport.camera.target;
                let n = self.doc.studio.audio_emitters.len() + 1;
                let rel = self.to_relative_asset_path(&p);
                self.doc.studio.audio_emitters.push(AudioEmitter {
                    name: format!("Audio_{n}"),
                    clip_path: rel,
                    position: [c.x as f64, c.y as f64, c.z as f64],
                    ..Default::default()
                });
                self.dirty = true;
                self.viewport.mark_dirty();
            }
            ContentAction::InstantiatePrefab(p) => {
                if let Ok(txt) = fs::read_to_string(&p) {
                    if let Ok(pf) = serde_json::from_str::<CustomPrefab>(&txt) {
                        let c = self.viewport.camera.target;
                        self.instantiate_user_prefab(&pf, [c.x as f64, 0.0, c.z as f64]);
                    }
                }
            }
        }
    }

    fn log(&mut self, msg: impl Into<String>) {
        self.logs.push(msg.into());
        if self.logs.len() > 300 {
            self.logs.remove(0);
        }
    }

    fn select_single(&mut self, target: Option<PickTarget>) {
        self.primary = target;
        self.selected_objects.clear();
        if let Some(PickTarget::Object(idx)) = target {
            self.selected_objects.insert(idx);
        }
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn toggle_object_selection(&mut self, idx: usize) {
        if self.selected_objects.contains(&idx) {
            self.selected_objects.remove(&idx);
            if self.primary == Some(PickTarget::Object(idx)) {
                self.primary = self
                    .selected_objects
                    .iter()
                    .next()
                    .copied()
                    .map(PickTarget::Object);
            }
        } else {
            self.selected_objects.insert(idx);
            self.primary = Some(PickTarget::Object(idx));
        }
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn sync_rename_buf(&mut self) {
        if self.selected_objects.len() == 1 {
            if let Some(&idx) = self.selected_objects.iter().next() {
                self.rename_buf = self
                    .doc
                    .objects
                    .get(idx)
                    .map(|o| o.name.clone())
                    .unwrap_or_default();
                self.rename_target_idx = Some(idx);
                return;
            }
        }
        self.rename_buf.clear();
        self.rename_target_idx = None;
    }

    fn undo(&mut self) {
        if let Some(prev) = self.history.undo(&self.doc) {
            self.doc = prev;
            self.graph_state.sync_positions(&self.doc.nodes);
            self.clamp_selection();
            self.sync_rename_buf();
            self.viewport.mark_dirty();
            self.dirty = true;
            self.log("Deshacer.");
        }
    }

    fn redo(&mut self) {
        if let Some(next) = self.history.redo(&self.doc) {
            self.doc = next;
            self.graph_state.sync_positions(&self.doc.nodes);
            self.clamp_selection();
            self.sync_rename_buf();
            self.viewport.mark_dirty();
            self.dirty = true;
            self.log("Rehacer.");
        }
    }

    fn clamp_selection(&mut self) {
        let len = self.doc.objects.len();
        self.selected_objects.retain(|&i| i < len);
        match self.primary {
            Some(PickTarget::Object(i)) if i >= len => {
                self.primary = self
                    .selected_objects
                    .iter()
                    .next()
                    .copied()
                    .map(PickTarget::Object);
            }
            Some(PickTarget::Entity(i)) | Some(PickTarget::EntityTarget(i))
                if i >= self.doc.entities.len() =>
            {
                self.primary = None;
            }
            _ => {}
        }
        if self.selected_node >= self.doc.nodes.len() {
            self.selected_node = self.doc.nodes.len().saturating_sub(1);
        }
        if self.selected_material >= self.doc.materials.len() {
            self.selected_material = self.doc.materials.len().saturating_sub(1);
        }
    }

    fn toggle_isolate(&mut self) {
        if let Some(saved) = self.isolate_saved_hidden.take() {
            self.hidden = saved;
            self.viewport.mark_dirty();
            self.log("Modo aislado desactivado.");
        } else if !self.selected_objects.is_empty() {
            self.isolate_saved_hidden = Some(self.hidden.clone());
            self.hidden.clear();
            for (i, obj) in self.doc.objects.iter().enumerate() {
                if !self.selected_objects.contains(&i) {
                    self.hidden.insert(obj.name.clone());
                }
            }
            self.viewport.mark_dirty();
            self.log(format!(
                "Modo aislado: {} objeto(s) visible(s).",
                self.selected_objects.len()
            ));
        } else {
            self.log("Selecciona al menos un objeto para aislar (H).");
        }
    }

    fn snap_selected_to_grid(&mut self) {
        if self.selected_objects.is_empty() {
            return;
        }
        let step = self.viewport.snap_distance.max(0.05) as f64;
        self.history.snapshot("Ajustar a rejilla", &self.doc);
        for &idx in &self.selected_objects {
            if let Some(o) = self.doc.objects.get_mut(idx) {
                for c in &mut o.center {
                    *c = (*c / step).round() * step;
                }
            }
        }
        self.dirty = true;
        self.viewport.mark_dirty();
        self.log(format!("Selección ajustada a rejilla de {step:.2} m."));
    }

    fn save_bookmark(&mut self, slot: usize) {
        if slot >= 6 {
            return;
        }
        let cam = &self.viewport.camera;
        self.bookmarks[slot] = Some(CameraBookmark {
            name: format!("Cámara {}", slot + 1),
            target: cam.target,
            yaw: cam.yaw,
            pitch: cam.pitch,
            distance: cam.distance,
            ortho: cam.ortho,
        });
        self.log(format!("Marcador {} guardado (Ctrl+{}).", slot + 1, slot + 1));
    }

    fn recall_bookmark(&mut self, slot: usize) {
        if let Some(bm) = self.bookmarks.get(slot).and_then(|b| b.as_ref()) {
            self.viewport.camera.ortho = bm.ortho;
            self.viewport
                .camera
                .smooth_to(bm.target, bm.yaw, bm.pitch, bm.distance);
            self.log(format!("Cámara → {}.", bm.name));
        }
    }

    fn run_audit(&mut self) {
        self.diagnostics_report = self.doc.diagnostics();
        self.reachability = Some(validate_reachability(&self.doc));
        self.bottom_tab = BottomSubTab::Audit;
        for line in self.diagnostics_report.clone() {
            self.log(line);
        }
        if let Some(rep) = &self.reachability {
            self.log(rep.summary.clone());
        }
    }

    fn export_obj_direct(&mut self) {
        let obj_path = self.path.with_extension("obj");
        match export_wavefront_obj(&obj_path, self.viewport.current_mesh()) {
            Ok(tris) => self.log(format!("OBJ exportado OK ({tris} tri): {}", obj_path.display())),
            Err(e) => self.log(format!("ERROR exportando OBJ: {e}")),
        }
    }

    fn capture_turntable_sequence(&mut self) {
        let base_yaw = self.viewport.camera.yaw;
        let dir = self.engine_root.join("build").join("capturas");
        let mut ok_count = 0usize;
        for k in 0..8 {
            let yaw = base_yaw + (k as f32) * (std::f32::consts::TAU / 8.0);
            if let Ok((w, h, rgba)) = self.viewport.capture_at_yaw(&self.doc, &self.hidden, yaw) {
                let p = dir.join(format!("captura_{:03}.bmp", self.capture_counter));
                self.capture_counter += 1;
                if write_bmp_rgba(&p, w, h, &rgba).is_ok() {
                    ok_count += 1;
                }
            }
        }
        self.log(format!("Secuencia 360° guardada: {ok_count}/8 capturas BMP en {}.", dir.display()));
    }

    fn select_by_filter(&mut self, kind: &str) {
        self.selected_objects.clear();
        for (i, o) in self.doc.objects.iter().enumerate() {
            if self.hidden.contains(&o.name) || self.locked.contains(&o.name) {
                continue;
            }
            let keep = match kind {
                "colliders" => o.collider,
                "decor" => !o.collider,
                "movers" => o.mover.is_some(),
                "unreachable" => self
                    .reachability
                    .as_ref()
                    .is_some_and(|r| r.unreachable_indices.contains(&i)),
                _ => true,
            };
            if keep {
                self.selected_objects.insert(i);
            }
        }
        self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn generate_world(&mut self, id: &str) {
        let t = self.viewport.camera.target;
        let origin = [(t.x as f64).round(), 0.0, (t.z as f64).round()];
        self.history.snapshot(format!("Generar {id}"), &self.doc);
        match id {
            "cyber_city" => {
                self.doc = generate_cyber_city(self.gen_seed, self.gen_mega_count.clamp(4, 16));
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 5.0, -14.0), 34.0);
                self.apply_studio_mood("cyber");
                self.log(format!("Ciudad Ciberneón generada ({} objetos).", self.doc.objects.len()));
            }
            "dungeon" => {
                self.doc = generate_dungeon_complex(self.gen_seed, self.gen_mega_count.clamp(3, 8));
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 2.0, -18.0), 34.0);
                self.log(format!("Mazmorra generada ({} objetos).", self.doc.objects.len()));
            }
            "pagoda" => {
                self.doc = generate_japanese_pagoda(self.gen_seed, self.gen_mega_count.clamp(3, 7));
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 6.0, -10.0), 28.0);
                self.log(format!("Pagoda Imperial generada ({} objetos).", self.doc.objects.len()));
            }
            "volcano_fort" => {
                self.doc = generate_volcanic_fortress(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 3.0, -12.0), 30.0);
                self.apply_studio_mood("volcano");
                self.log(format!("Fortaleza Volcánica generada ({} objetos).", self.doc.objects.len()));
            }
            "ice_citadel" => {
                self.doc = generate_ice_citadel(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 2.5, -12.0), 28.0);
                self.apply_studio_mood("arctic");
                self.log(format!("Ciudadela Helada generada ({} objetos).", self.doc.objects.len()));
            }
            "racing_circuit" => {
                self.doc = generate_racing_circuit(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(8.0, 2.0, -6.0), 28.0);
                self.log(format!("Circuito de Velocidad generado ({} objetos).", self.doc.objects.len()));
            }
            "pirate_cove" => {
                self.doc = generate_pirate_cove(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.show_water = true;
                self.viewport.water_level = 0.05;
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 2.5, -6.0), 28.0);
                self.log(format!("Bahía Pirata generada ({} objetos).", self.doc.objects.len()));
            }
            "space_station" => {
                self.doc = generate_space_station(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.light_studio.auto_light_scene(&self.doc);
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 3.0, -10.0), 30.0);
                self.log(format!("Estación Espacial generada (baja gravedad, {} objetos).", self.doc.objects.len()));
            }
            "pyramid" => {
                self.doc = generate_ancient_pyramid(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 4.0, -10.0), 30.0);
                self.log(format!("Pirámide Antigua generada ({} objetos).", self.doc.objects.len()));
            }
            "cloud_temple" => {
                self.doc = generate_cloud_temple(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 4.5, -4.0), 28.0);
                self.log(format!("Templo en las Nubes generado ({} objetos).", self.doc.objects.len()));
            }
            "scifi_lab" => {
                self.doc = generate_scifi_lab(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.light_studio.auto_light_scene(&self.doc);
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 3.0, -10.0), 28.0);
                self.log(format!("Laboratorio Sci-Fi generado ({} objetos).", self.doc.objects.len()));
            }
            "medieval_village" => {
                self.doc = generate_medieval_village(self.gen_seed);
                self.hidden.clear();
                self.locked.clear();
                self.select_single(Some(PickTarget::Object(0)));
                self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 2.5, -10.0), 30.0);
                self.log(format!("Aldea Medieval generada ({} objetos).", self.doc.objects.len()));
            }
            _ => {
                let n = match id {
                    "castle" => generate_castle_citadel(&mut self.doc, origin, self.gen_seed),
                    "archipelago" => generate_sky_archipelago(&mut self.doc, origin, 7, self.gen_seed),
                    _ => generate_canyon_valley(&mut self.doc, origin, 8, self.gen_seed),
                };
                self.log(format!("Mundo '{id}' generado ({n} piezas/entidades)."));
            }
        }
        self.dirty = true;
        self.viewport.mark_dirty();
    }

    fn apply_studio_mood(&mut self, mood_id: &str) {
        let Some(cfg) = mood_config(mood_id) else { return };
        self.history.snapshot(format!("Atmósfera {mood_id}"), &self.doc);
        self.doc.environment = cfg.env;
        self.viewport.weather = cfg.weather;
        self.viewport.show_water = cfg.show_water;
        self.viewport.water_level = cfg.water_level;
        self.viewport.show_clouds = cfg.show_clouds;
        self.viewport.shading_mode = cfg.shading;
        self.viewport.post_fx = cfg.post_fx;
        self.time_of_day = cfg.time_of_day;
        apply_material_theme_pack(&mut self.doc, cfg.material_pack);
        self.dirty = true;
        self.viewport.mark_dirty();
        self.log(format!("Atmósfera '{mood_id}' aplicada."));
    }

    fn export_markdown_report(&mut self) {
        let rep = validate_reachability(&self.doc);
        let st = self.doc.stats();
        let stem = self
            .path
            .file_stem()
            .map(|s| s.to_string_lossy().to_string())
            .unwrap_or_else(|| "nivel".into());
        let out_path = self.engine_root.join("build").join(format!("{stem}_informe.md"));
        let reach_n = rep.reachable_indices.len();
        let tot_col = reach_n + rep.unreachable_indices.len();
        let pct = if tot_col > 0 { (reach_n as f32 / tot_col as f32) * 100.0 } else { 100.0 };
        let md = format!(
            "# Informe Técnico — {stem}\n\n\
            - **Archivo:** `{}`\n\
            - **Objetos:** {} ({} colisionadores · {} adornos · {} móviles)\n\
            - **Entidades:** {} ({} monedas · {} checkpoints · {} portales)\n\
            - **Materiales:** {}\n\
            - **Área caminable:** {:.1} m²\n\
            - **Rango vertical Y:** {:.1} m .. {:.1} m\n\
            - **Distancia Inicio → Meta:** {:.1} m\n\
            - **Jugabilidad BFS:** {} ({pct:.0}% alcanzable)\n\n\
            *Generado automáticamente por Arco Editor v2.0.*\n",
            self.path.display(),
            self.doc.objects.len(),
            self.doc.collider_count(),
            self.doc.decoration_count(),
            self.doc.mover_count(),
            self.doc.entities.len(),
            st.coin_count,
            st.checkpoint_count,
            st.portal_count,
            self.doc.materials.len(),
            st.walkable_area_m2,
            st.min_y,
            st.max_y,
            st.spawn_goal_dist,
            rep.summary,
        );
        if let Some(parent) = out_path.parent() {
            let _ = fs::create_dir_all(parent);
        }
        match fs::write(&out_path, md) {
            Ok(()) => self.log(format!("Informe exportado: {}", out_path.display())),
            Err(e) => self.log(format!("ERROR exportando informe: {e}")),
        }
    }

    fn export_stl_direct(&mut self) {
        let stem = self.path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| "nivel".into());
        let out_path = self.engine_root.join("build").join(format!("{stem}.stl"));
        match export_stl_ascii(&out_path, self.viewport.current_mesh(), &stem) {
            Ok(tris) => self.log(format!("STL 3D exportado: {} ({tris} triángulos).", out_path.display())),
            Err(e) => self.log(format!("ERROR exportando STL: {e}")),
        }
    }

    fn export_svg_direct(&mut self) {
        let stem = self.path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| "nivel".into());
        let out_path = self.engine_root.join("build").join(format!("{stem}_plano.svg"));
        match export_svg_blueprint(&out_path, &self.doc) {
            Ok(()) => self.log(format!("Plano vectorial SVG exportado: {}", out_path.display())),
            Err(e) => self.log(format!("ERROR exportando SVG: {e}")),
        }
    }

    fn export_html_direct(&mut self) {
        let stem = self.path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| "nivel".into());
        let rep = validate_reachability(&self.doc);
        let out_path = self.engine_root.join("build").join(format!("{stem}_ficha.html"));
        match export_html_level_sheet(&out_path, &self.doc, &stem, &rep.summary) {
            Ok(()) => self.log(format!("Ficha HTML exportada: {}", out_path.display())),
            Err(e) => self.log(format!("ERROR exportando HTML: {e}")),
        }
    }

    fn export_full_pack_direct(&mut self) {
        let stem = self.path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| "nivel".into());
        let dir = self.engine_root.join("build").join(format!("pack_{stem}"));
        let rep = validate_reachability(&self.doc);
        let bmp = self.viewport.capture_viewport_rgba().ok();
        let bmp_ref = bmp.as_ref().map(|(w, h, d)| (*w, *h, d.as_slice()));
        match export_full_level_pack(&dir, &stem, &self.doc, self.viewport.current_mesh(), &rep.summary, bmp_ref) {
            Ok(n) => self.log(format!("Pack Completo exportado ({n} archivos) en {}.", dir.display())),
            Err(e) => self.log(format!("ERROR exportando Pack Completo: {e}")),
        }
    }

    fn export_timeline_sequence_24(&mut self) {
        if self.timeline.keyframes.len() < 2 {
            self.log("AVISO: añade al menos 2 keyframes o usa 'Planos Cine' antes de exportar la secuencia.");
            return;
        }
        let dir = self.engine_root.join("build").join("secuencia");
        let _ = fs::create_dir_all(&dir);
        let dur = self.timeline.duration.max(1.0);
        let mut ok = 0usize;
        for i in 0..24usize {
            let t = dur * (i as f32) / 23.0;
            if let Some((tgt, yaw, pitch, dist)) = self.timeline.sample_camera(t) {
                if let Ok((w, h, rgba)) = self.viewport.capture_at_camera(&self.doc, &self.hidden, tgt, yaw, pitch, dist) {
                    if write_bmp_rgba(&dir.join(format!("frame_{:03}.bmp", i + 1)), w, h, &rgba).is_ok() {
                        ok += 1;
                    }
                }
            }
        }
        self.log(format!("Secuencia exportada: {ok}/24 fotogramas BMP en {}.", dir.display()));
    }

    fn sync_camera_rail(&mut self) {
        self.viewport.timeline_camera_samples.clear();
        if self.timeline.keyframes.len() >= 2 {
            let dur = self.timeline.duration.max(0.5);
            let steps = 16usize;
            for i in 0..=steps {
                let t = dur * (i as f32) / (steps as f32);
                if let Some((tgt, yaw, pitch, dist)) = self.timeline.sample_camera(t) {
                    let cp = pitch.cos();
                    let sp = pitch.sin();
                    let cy = yaw.cos();
                    let sy = yaw.sin();
                    let eye = tgt + glam::Vec3::new(dist * cp * sy, dist * sp, dist * cp * cy);
                    self.viewport.timeline_camera_samples.push((eye, tgt));
                }
            }
        }
    }

    fn run_auto_fix(&mut self) {
        self.history.snapshot("Auto-corregir escena", &self.doc);
        let fixes = self.doc.auto_fix();
        self.diagnostics_report = fixes.clone();
        self.bottom_tab = BottomSubTab::Audit;
        for f in fixes {
            self.log(f);
        }
        self.dirty = true;
        self.viewport.mark_dirty();
    }

    fn load_template(&mut self, tpl: LevelTemplate) {
        self.history.snapshot(format!("Plantilla {}", tpl.label()), &self.doc);
        self.doc = build_template(tpl);
        self.hidden.clear();
        self.locked.clear();
        self.isolate_saved_hidden = None;
        self.viewport.playtest.stop();
        self.viewport.playtest.clear_trail();
        self.viewport.spline.clear();
        self.graph_state.auto_layout(&self.doc.nodes);
        self.select_single((!self.doc.objects.is_empty()).then_some(PickTarget::Object(0)));
        self.viewport.camera.reset_to_scene(glam::Vec3::new(0.0, 2.0, -8.0), 22.0);
        self.dirty = true;
        self.viewport.mark_dirty();
        self.log(format!("Plantilla '{}' cargada.", tpl.label()));
    }

    fn autosave_path(&self) -> PathBuf {
        autosave_path_for(&self.path)
    }

    fn autosave_tick(&mut self) {
        if self.prefs.autosave_enabled
            && self.dirty
            && self.last_autosave.elapsed() >= Duration::from_secs(self.prefs.autosave_interval_secs.max(15))
        {
            self.sync_studio_into_doc();
            let p = self.autosave_path();
            if self.doc.save(&p).is_ok() {
                self.log(format!("Autoguardado: {}", p.display()));
            }
            self.last_autosave = Instant::now();
        }
    }

    fn recover_autosave(&mut self) {
        let p = self.autosave_recovery_path.clone().unwrap_or_else(|| self.autosave_path());
        if p.exists() {
            let orig_path = self.path.clone();
            self.load_path(p);
            self.path = orig_path;
            self.dirty = true;
            self.autosave_recovery_path = None;
        } else {
            self.log("No existe ningún archivo de autoguardado para esta escena.");
        }
    }

    fn group_selection(&mut self) {
        if self.selected_objects.is_empty() {
            return;
        }
        let mut n = 1usize;
        let gname = loop {
            let cand = format!("Grupo_{n}");
            if !self.doc.objects.iter().any(|o| o.group == cand) {
                break cand;
            }
            n += 1;
        };
        self.history.snapshot("Agrupar selección", &self.doc);
        for &i in &self.selected_objects {
            if let Some(o) = self.doc.objects.get_mut(i) {
                o.group = gname.clone();
            }
        }
        self.dirty = true;
        self.log(format!(
            "Agrupados {} objeto(s) en '{gname}'.",
            self.selected_objects.len()
        ));
    }

    fn invert_selection(&mut self) {
        let mut next = HashSet::new();
        for (i, o) in self.doc.objects.iter().enumerate() {
            if !self.hidden.contains(&o.name)
                && !self.locked.contains(&o.name)
                && !self.selected_objects.contains(&i)
            {
                next.insert(i);
            }
        }
        self.selected_objects = next;
        self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn select_same_material(&mut self, mat_idx: usize) {
        self.selected_objects.clear();
        for (i, o) in self.doc.objects.iter().enumerate() {
            if !self.hidden.contains(&o.name)
                && !self.locked.contains(&o.name)
                && o.effective_material() == mat_idx
            {
                self.selected_objects.insert(i);
            }
        }
        self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn select_same_kind(&mut self, kind: &str) {
        self.selected_objects.clear();
        for (i, o) in self.doc.objects.iter().enumerate() {
            if !self.hidden.contains(&o.name) && !self.locked.contains(&o.name) && o.kind == kind {
                self.selected_objects.insert(i);
            }
        }
        self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
    }

    fn capture_screenshot(&mut self) {
        match self.viewport.capture_viewport_rgba() {
            Ok((w, h, rgba)) => {
                let dir = self.engine_root.join("build").join("capturas");
                let out_path = dir.join(format!("captura_{:03}.bmp", self.capture_counter));
                self.capture_counter += 1;
                match write_bmp_rgba(&out_path, w, h, &rgba) {
                    Ok(()) => self.log(format!("Captura OK ({w}×{h}): {}", out_path.display())),
                    Err(e) => self.log(format!("ERROR guardando captura: {e}")),
                }
            }
            Err(e) => self.log(format!("ERROR capturando viewport GPU: {e}")),
        }
    }

    fn save_selection_as_prefab(&mut self) {
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        let objs: Vec<SceneObject> = indices
            .into_iter()
            .filter_map(|i| self.doc.objects.get(i).cloned())
            .collect();
        let name = if self.prefab_name_buf.trim().is_empty() {
            objs.first().map(|o| o.name.clone()).unwrap_or_default()
        } else {
            self.prefab_name_buf.clone()
        };
        match save_custom_prefab(&self.engine_root, &name, &objs) {
            Ok(p) => {
                self.custom_prefabs = list_custom_prefabs(&self.engine_root);
                self.prefab_name_buf.clear();
                self.log(format!("Prefab guardado: {}", p.display()));
            }
            Err(e) => self.log(format!("ERROR guardando prefab: {e}")),
        }
    }

    fn instantiate_user_prefab(&mut self, pf: &CustomPrefab, origin: [f64; 3]) {
        self.history.snapshot(format!("Prefab {}", pf.name), &self.doc);
        let created = instantiate_linked_prefab(&mut self.doc, pf, origin);
        self.selected_objects = created.into_iter().collect();
        self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
        self.sync_rename_buf();
        self.dirty = true;
        self.viewport.mark_dirty();
        self.log(format!("Prefab vinculado '{}' instanciado ({} piezas).", pf.name, pf.objects.len()));
    }

    fn save(&mut self) -> bool {
        self.sync_studio_into_doc();
        match self.doc.save(&self.path) {
            Ok(()) => {
                self.dirty = false;
                remove_autosave(&self.path);
                self.autosave_recovery_path = None;
                self.prefs.push_recent_file(&self.path);
                let _ = self.prefs.save(&self.engine_root);
                self.recent_files = scan_scene_files(&self.engine_root);
                self.log(format!("Guardado: {}", self.path.display()));
                true
            }
            Err(e) => {
                self.log(format!("ERROR guardando: {e}"));
                false
            }
        }
    }

    fn load_path(&mut self, p: PathBuf) {
        match SceneDocument::load(&p) {
            Ok(d) => {
                self.history.snapshot("Abrir escena", &self.doc);
                self.doc = d;
                self.path = p;
                self.hidden.clear();
                self.locked.clear();
                self.isolate_saved_hidden = None;
                self.graph_state.auto_layout(&self.doc.nodes);
                let first = (!self.doc.objects.is_empty()).then_some(PickTarget::Object(0));
                self.select_single(first);
                self.dirty = false;
                self.diagnostics_report.clear();
                self.autosave_recovery_path = has_newer_autosave(&self.path);
                self.prefs.push_recent_file(&self.path);
                let _ = self.prefs.save(&self.engine_root);
                self.recent_files = scan_scene_files(&self.engine_root);
                self.apply_studio_from_doc();
                self.log(format!("Abierto: {}", self.path.display()));
            }
            Err(e) => self.log(format!("ERROR abriendo {}: {e}", p.display())),
        }
    }

    fn open_dialog(&mut self) {
        if let Some(p) = rfd::FileDialog::new()
            .add_filter("Escena Arco (JSON)", &["json"])
            .pick_file()
        {
            self.load_path(p);
        }
    }

    fn save_as_dialog(&mut self) {
        if let Some(p) = rfd::FileDialog::new()
            .add_filter("Escena Arco (JSON)", &["json"])
            .set_file_name("nivel.json")
            .save_file()
        {
            self.path = p;
            self.save();
        }
    }

    fn python_exe(&self) -> PathBuf {
        let venv = self.engine_root.join(".venv").join("Scripts").join("python.exe");
        if venv.exists() {
            venv
        } else {
            PathBuf::from("python")
        }
    }

    fn export_async(&mut self) {
        if self.task_rx.is_some() {
            self.log("Ya hay una tarea en segundo plano ejecutándose.");
            return;
        }
        if !self.save() {
            return;
        }
        let py = self.python_exe();
        let root = self.engine_root.clone();
        let path_str = self.path.to_string_lossy().to_string();
        let (tx, rx) = mpsc::channel();
        self.task_rx = Some(rx);
        self.task_label = Some("Exportando...".into());
        thread::spawn(move || {
            let _ = tx.send(TaskEvent::Log("Compilando GLB, PNG y .zones...".into()));
            let out = Command::new(&py)
                .current_dir(&root)
                .args([
                    "-c",
                    "import sys; from pathlib import Path; from engine.geometry import SceneDocument; from engine.ui.editor import export_scene; p = Path(sys.argv[1]); doc = SceneDocument.load(p); export_scene(doc, p); print(f'{len(doc.objects)} objetos exportados en {p.parent}')",
                    &path_str,
                ])
                .output();
            match out {
                Ok(o) if o.status.success() => {
                    let msg = String::from_utf8_lossy(&o.stdout).trim().to_string();
                    let _ = tx.send(TaskEvent::Done(format!(
                        "Exportación OK (.glb/.png/.zones): {msg}"
                    )));
                }
                Ok(o) => {
                    let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                    let _ = tx.send(TaskEvent::Done(format!("ERROR exportando: {err}")));
                }
                Err(e) => {
                    let _ = tx.send(TaskEvent::Done(format!("ERROR ejecutando Python: {e}")));
                }
            }
        });
    }

    fn spawn_monitored_game(&mut self, args: Vec<String>, label: String) {
        let py = self.python_exe();
        let root = self.engine_root.clone();
        let (tx, rx) = mpsc::channel();
        self.proc_rx = Some(rx);
        self.log(format!("Lanzando {label}..."));
        thread::spawn(move || {
            let res = Command::new(&py).current_dir(&root).args(&args).output();
            match res {
                Ok(o) if o.status.success() => {
                    let msg = String::from_utf8_lossy(&o.stdout).trim().to_string();
                    if !msg.is_empty() {
                        let _ = tx.send(format!("{label} cerró OK: {msg}"));
                    }
                }
                Ok(o) => {
                    let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                    let _ = tx.send(format!("ERROR en {label}: {err}"));
                }
                Err(e) => {
                    let _ = tx.send(format!("ERROR lanzando {label}: {e}"));
                }
            }
        });
    }

    fn play_scene_async(&mut self) {
        if !self.save() {
            return;
        }
        let path_str = self.path.to_string_lossy().to_string();
        self.spawn_monitored_game(
            vec![
                "-m".into(),
                "games.plataformas.jugar_escena".into(),
                "--archivo".into(),
                path_str,
            ],
            "Jugar Escena".into(),
        );
    }

    fn play_valley(&mut self) {
        self.spawn_monitored_game(
            vec![
                "-m".into(),
                "games.plataformas.jugar_valle".into(),
                "--manual".into(),
                "--interpolar".into(),
            ],
            "Valle del Arco".into(),
        );
    }

    fn poll_tasks(&mut self, ctx: &egui::Context) {
        let mut finished = false;
        let mut pending = Vec::new();
        if let Some(rx) = &self.task_rx {
            while let Ok(ev) = rx.try_recv() {
                match ev {
                    TaskEvent::Log(s) => pending.push(s),
                    TaskEvent::Done(s) => {
                        pending.push(s);
                        finished = true;
                    }
                }
            }
            ctx.request_repaint_after(std::time::Duration::from_millis(80));
        }
        let mut proc_done = false;
        if let Some(rx) = &self.proc_rx {
            while let Ok(msg) = rx.try_recv() {
                pending.push(msg);
                proc_done = true;
            }
            ctx.request_repaint_after(std::time::Duration::from_millis(250));
        }
        for msg in pending {
            self.log(msg);
        }
        if finished {
            self.task_rx = None;
            self.task_label = None;
        }
        if proc_done {
            self.proc_rx = None;
        }
    }

    fn default_size_for(kind: &str) -> [f64; 3] {
        match kind {
            "column" => [1.2, 2.6, 1.2],
            "cone" => [2.0, 2.5, 2.0],
            "ramp" => [3.5, 1.5, 4.0],
            "sphere" => [1.5, 1.5, 1.5],
            "stairs" => [3.0, 2.2, 4.5],
            "arch" => [6.4, 5.0, 1.2],
            "torus" => [2.4, 0.7, 2.4],
            _ => [2.0, 1.2, 2.0],
        }
    }

    fn add_primitive_at(&mut self, kind: &str, base_pos: [f64; 3]) {
        let prefix = primitive_label(kind);
        self.history.snapshot(format!("Añadir {prefix}"), &self.doc);
        let name = self.doc.unique_name(prefix);
        let default_size = Self::default_size_for(kind);
        let mut obj = SceneObject::new(
            name.clone(),
            kind,
            [
                base_pos[0],
                base_pos[1] + default_size[1] * 0.5,
                base_pos[2],
            ],
            default_size,
        );
        obj.material = Some(self.selected_material.min(self.doc.materials.len() - 1));
        self.doc.objects.push(obj);
        let idx = self.doc.objects.len() - 1;
        let sym_created = expand_with_symmetry(&mut self.doc, &[idx], self.viewport.symmetry);
        self.selected_objects.clear();
        self.selected_objects.insert(idx);
        for s in sym_created {
            self.selected_objects.insert(s);
        }
        self.primary = Some(PickTarget::Object(idx));
        self.sync_rename_buf();
        self.viewport.mark_dirty();
        self.dirty = true;
        self.log(format!("Añadido '{name}' ({prefix})."));
    }

    fn add_primitive(&mut self, kind: &str) {
        let t = self.viewport.camera.target;
        self.add_primitive_at(
            kind,
            [
                (t.x as f64 * 2.0).round() / 2.0,
                0.0,
                (t.z as f64 * 2.0).round() / 2.0,
            ],
        );
    }

    fn add_entity_at(&mut self, kind: &str, pos: [f64; 3]) {
        self.history
            .snapshot(format!("Añadir {}", entity_label(kind)), &self.doc);
        let name = self.doc.unique_entity_name(entity_label(kind));
        self.doc.entities.push(GameplayEntity {
            name: name.clone(),
            kind: kind.into(),
            position: pos,
            radius: if kind == "checkpoint" { 1.4 } else { 0.9 },
            target: [pos[0], pos[1], pos[2] - 6.0],
        });
        let idx = self.doc.entities.len() - 1;
        self.select_single(Some(PickTarget::Entity(idx)));
        self.dirty = true;
        self.log(format!("Entidad '{name}' ({}) añadida.", entity_label(kind)));
    }

    fn add_entity(&mut self, kind: &str) {
        let t = self.viewport.camera.target;
        self.add_entity_at(
            kind,
            [
                (t.x as f64 * 2.0).round() / 2.0,
                1.4,
                (t.z as f64 * 2.0).round() / 2.0,
            ],
        );
    }

    fn add_prefab_at(&mut self, prefab: PrefabKind, origin: [f64; 3]) {
        self.history
            .snapshot(format!("Prefab {}", prefab.label()), &self.doc);
        let (created_objs, created_ents) = self.doc.add_prefab(prefab, origin);
        if !created_objs.is_empty() {
            self.selected_objects.clear();
            for &i in &created_objs {
                self.selected_objects.insert(i);
            }
            self.primary = Some(PickTarget::Object(created_objs[0]));
            self.sync_rename_buf();
        } else if let Some(&ei) = created_ents.first() {
            self.select_single(Some(PickTarget::Entity(ei)));
        }
        self.viewport.mark_dirty();
        self.dirty = true;
        self.log(format!(
            "Prefab '{}' añadido ({} piezas, {} entidades).",
            prefab.label(),
            created_objs.len(),
            created_ents.len()
        ));
    }

    fn add_prefab(&mut self, prefab: PrefabKind) {
        let t = self.viewport.camera.target;
        self.add_prefab_at(
            prefab,
            [
                (t.x as f64 * 2.0).round() / 2.0,
                0.0,
                (t.z as f64 * 2.0).round() / 2.0,
            ],
        );
    }

    fn copy_selected(&mut self) {
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        self.clipboard = indices
            .into_iter()
            .filter_map(|i| self.doc.objects.get(i).cloned())
            .collect();
        if !self.clipboard.is_empty() {
            self.log(format!("Copiados {} objeto(s).", self.clipboard.len()));
        }
    }

    fn paste_clipboard(&mut self) {
        if self.clipboard.is_empty() {
            return;
        }
        self.history.snapshot("Pegar selección", &self.doc);
        let items = self.clipboard.clone();
        self.selected_objects.clear();
        let mut first = None;
        for orig in items {
            let mut copy = orig;
            copy.name = self.doc.unique_name(&format!("{}_", copy.name));
            copy.center[0] += 1.5;
            copy.center[2] += 1.5;
            let idx = self.doc.objects.len();
            self.doc.objects.push(copy);
            self.selected_objects.insert(idx);
            if first.is_none() {
                first = Some(idx);
            }
        }
        self.primary = first.map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
        self.dirty = true;
        self.log(format!("Pegados {} objeto(s).", self.selected_objects.len()));
    }

    fn duplicate_selected(&mut self) {
        if self.selected_objects.is_empty() {
            return;
        }
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        self.history.snapshot("Duplicar selección", &self.doc);
        self.selected_objects.clear();
        let mut first = None;
        for idx in indices {
            if let Some(orig) = self.doc.objects.get(idx).cloned() {
                let mut copy = orig;
                copy.name = self.doc.unique_name(&format!("{}_", copy.name));
                copy.center[0] += 1.5;
                let new_idx = self.doc.objects.len();
                self.doc.objects.push(copy);
                self.selected_objects.insert(new_idx);
                if first.is_none() {
                    first = Some(new_idx);
                }
            }
        }
        self.primary = first.map(PickTarget::Object);
        self.sync_rename_buf();
        self.viewport.mark_dirty();
        self.dirty = true;
        self.log(format!("Duplicados {} objeto(s).", self.selected_objects.len()));
    }

    fn toggle_playtest(&mut self) {
        if self.viewport.playtest.active {
            self.viewport.playtest.stop();
            self.viewport.game_screen = GameScreenState::Playing;
            self.log("Playtest finalizado.");
        } else {
            self.viewport.sim_playing = false;
            self.viewport.spline.active = false;
            self.viewport.brush.mode = BrushMode::None;
            self.viewport.playtest.start(&self.doc);
            self.viewport.game_screen = if self.doc.studio.hud.show_main_menu_in_game {
                GameScreenState::MainMenu
            } else {
                GameScreenState::Playing
            };
            self.log("Playtest iniciado (WASD mover · Espacio saltar · J atacar · E interactuar · F5/Esc salir).");
        }
        self.viewport.mark_dirty();
    }

    fn handle_hud_action(&mut self, act: HudOverlayAction, ctx: &egui::Context) {
        match act {
            HudOverlayAction::StartGame => {
                self.viewport.playtest.restart(&self.doc);
                self.viewport.game_screen = GameScreenState::Playing;
                self.viewport.mark_dirty();
            }
            HudOverlayAction::Resume => {
                self.viewport.game_screen = GameScreenState::Playing;
            }
            HudOverlayAction::Restart => {
                self.viewport.playtest.restart(&self.doc);
                self.viewport.game_screen = GameScreenState::Playing;
                self.viewport.mark_dirty();
            }
            HudOverlayAction::ReturnToMenu => {
                self.viewport.game_screen = GameScreenState::MainMenu;
            }
            HudOverlayAction::NextLevel => {
                if let Some(m) = self.standalone.clone() {
                    let next = self.standalone_level_idx + 1;
                    if let Some(np) = m.level_path(next) {
                        if np.is_file() {
                            self.load_path(np);
                            self.standalone_level_idx = next;
                            self.viewport.has_next_level = next + 1 < m.levels.len();
                            self.viewport.playtest.restart(&self.doc);
                            self.viewport.game_screen = GameScreenState::Playing;
                            self.viewport.mark_dirty();
                        }
                    }
                }
            }
            HudOverlayAction::QuitGame => {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
    }

    fn toggle_spline(&mut self) {
        self.viewport.spline.active = !self.viewport.spline.active;
        if self.viewport.spline.active {
            self.viewport.playtest.stop();
            self.viewport.brush.mode = BrushMode::None;
            self.viewport.measure.active = false;
            self.log("Modo Camino activo: clic en 3D para añadir puntos (P/Esc salir).");
        }
        self.viewport.mark_dirty();
    }

    fn apply_quick_view(&mut self, name: &str) {
        match name {
            "top" => self.viewport.camera.set_preset(0.0, 1.46),
            "front" => self.viewport.camera.set_preset(0.0, 0.04),
            "side" => self.viewport.camera.set_preset(std::f32::consts::FRAC_PI_2, 0.04),
            _ => self.viewport.camera.set_preset(0.58, 0.42),
        }
    }

    fn randomize_selection(&mut self) {
        if self.selected_objects.is_empty() {
            return;
        }
        self.history.snapshot("Aleatorizar selección", &self.doc);
        let mut x = self.gen_seed.max(1);
        let mut next_u = || -> f64 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            ((x >> 11) as f64) / ((1u64 << 53) as f64)
        };
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        for idx in indices {
            if let Some(o) = self.doc.objects.get_mut(idx) {
                o.rotation[1] = (next_u() * 360.0).round();
                let sc = 0.85 + next_u() * 0.30;
                for s in &mut o.size {
                    *s = (*s * sc).clamp(0.1, 500.0);
                }
                if o.kind == "column" || o.kind == "cone" {
                    o.size[2] = o.size[0];
                }
            }
        }
        self.gen_seed = x % 99999 + 1;
        self.dirty = true;
        self.viewport.mark_dirty();
        self.log("Selección aleatorizada (rotación Y y escala ±15%).");
    }

    fn delete_selected(&mut self) {
        if let Some(PickTarget::Entity(ei)) | Some(PickTarget::EntityTarget(ei)) = self.primary {
            if self.selected_objects.is_empty() && ei < self.doc.entities.len() {
                self.history.snapshot("Eliminar entidad", &self.doc);
                let removed = self.doc.entities.remove(ei);
                self.primary = None;
                self.viewport.mark_dirty();
                self.dirty = true;
                self.log(format!("Entidad '{}' eliminada.", removed.name));
                return;
            }
        }
        if self.selected_objects.is_empty() {
            return;
        }
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        for &idx in &indices {
            if let Some(obj) = self.doc.objects.get(idx) {
                if self.doc.is_referenced_by_graph(&obj.name) {
                    self.log(format!("No se puede borrar '{}': usado en el grafo.", obj.name));
                    return;
                }
            }
        }
        let remaining_static = self
            .doc
            .objects
            .iter()
            .enumerate()
            .filter(|(i, o)| !self.selected_objects.contains(i) && o.collider && o.mover.is_none())
            .count();
        if remaining_static == 0 {
            self.log("Conserva al menos un sólido estático con colisión.");
            return;
        }
        self.history.snapshot("Eliminar selección", &self.doc);
        for idx in indices.into_iter().rev() {
            let name = self.doc.objects[idx].name.clone();
            self.doc.objects.remove(idx);
            self.hidden.remove(&name);
            self.locked.remove(&name);
        }
        cleanup_stale_links(&mut self.doc);
        self.selected_objects.clear();
        self.clamp_selection();
        self.sync_rename_buf();
        self.viewport.mark_dirty();
        self.dirty = true;
        self.log("Selección eliminada.");
    }

    fn drop_selected_to_floor(&mut self) {
        if self.selected_objects.is_empty() {
            return;
        }
        let exclude = self.selected_objects.clone();
        let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        let mut moved = 0usize;
        self.history.snapshot("Posar en suelo", &self.doc);
        for idx in indices {
            if let Some(obj) = self.doc.objects.get(idx) {
                let origin = glam::Vec3::new(
                    obj.center[0] as f32,
                    obj.center[1] as f32 + obj.size[1] as f32 * 0.5 + 0.05,
                    obj.center[2] as f32,
                );
                if let Some((hit, _)) =
                    raycast_surface(&self.doc, origin, -glam::Vec3::Y, &self.hidden, &exclude)
                {
                    let half_h = obj.size[1] * 0.5;
                    if let Some(target) = self.doc.objects.get_mut(idx) {
                        target.center[1] = hit.y as f64 + half_h;
                        moved += 1;
                    }
                }
            }
        }
        if moved > 0 {
            self.dirty = true;
            self.viewport.mark_dirty();
            self.log(format!("{moved} objeto(s) posado(s) sobre el suelo."));
        }
    }

    fn build_palette_items(&self) -> Vec<PaletteItem> {
        let mut items = vec![
            PaletteItem { category: "Acción", label: "Guardar escena (Ctrl+S)".into(), action: PaletteAction::Save },
            PaletteItem { category: "Acción", label: "Exportar GLB / PNG / .zones".into(), action: PaletteAction::Export },
            PaletteItem { category: "Acción", label: "Exportar malla 3D Wavefront (.obj)".into(), action: PaletteAction::ExportObj },
            PaletteItem { category: "Acción", label: "Búsqueda y Reemplazo Masivo (Ctrl+H)".into(), action: PaletteAction::OpenBulkOps },
            PaletteItem { category: "Vista", label: "Abrir Plano 2D / Blueprint CAD".into(), action: PaletteAction::SwitchBlueprint },
            PaletteItem { category: "Vista", label: "Alternar perfilador FPS en viewport".into(), action: PaletteAction::TogglePerfOverlay },
            PaletteItem { category: "Vista", label: "Sombreado: Toon / Cel-Shading".into(), action: PaletteAction::SetShading(5) },
            PaletteItem { category: "Clima", label: "Clima: Despejado".into(), action: PaletteAction::SetWeather(0) },
            PaletteItem { category: "Clima", label: "Clima: Lluvia".into(), action: PaletteAction::SetWeather(1) },
            PaletteItem { category: "Clima", label: "Clima: Nieve".into(), action: PaletteAction::SetWeather(2) },
            PaletteItem { category: "Clima", label: "Clima: Brasas volcánicas".into(), action: PaletteAction::SetWeather(3) },
            PaletteItem { category: "Clima", label: "Clima: Luciérnagas".into(), action: PaletteAction::SetWeather(4) },
            PaletteItem { category: "CSG", label: "Ahuecar sala con puerta".into(), action: PaletteAction::HollowRoom },
            PaletteItem { category: "CSG", label: "Conectar 2 objetos (Puente)".into(), action: PaletteAction::ConnectSelected },
            PaletteItem { category: "Acción", label: "Capturar secuencia 360° (8 BMP)".into(), action: PaletteAction::CaptureTurntableSeq },
            PaletteItem { category: "Vista", label: "Alternar agua animada".into(), action: PaletteAction::ToggleWater },
            PaletteItem { category: "Vista", label: "Alternar nubes procedurales".into(), action: PaletteAction::ToggleClouds },
            PaletteItem { category: "Vista", label: "Alternar luces puntuales dinámicas".into(), action: PaletteAction::TogglePointLights },
            PaletteItem { category: "Vista", label: "Alternar rotación Turntable 360°".into(), action: PaletteAction::ToggleTurntable },
            PaletteItem { category: "Selección", label: "Solo colisionadores".into(), action: PaletteAction::SelectByFilter("colliders") },
            PaletteItem { category: "Selección", label: "Solo adornos".into(), action: PaletteAction::SelectByFilter("decor") },
            PaletteItem { category: "Selección", label: "Solo piezas móviles".into(), action: PaletteAction::SelectByFilter("movers") },
            PaletteItem { category: "Selección", label: "Seleccionar plataformas inalcanzables (BFS)".into(), action: PaletteAction::SelectUnreachable },
            PaletteItem { category: "Generador", label: "Generar Ciudadela / Castillo".into(), action: PaletteAction::GenerateWorld("castle") },
            PaletteItem { category: "Generador", label: "Generar Archipiélago Flotante".into(), action: PaletteAction::GenerateWorld("archipelago") },
            PaletteItem { category: "Generador", label: "Generar Cañón con Río y Puentes".into(), action: PaletteAction::GenerateWorld("canyon") },
            PaletteItem { category: "Generador", label: "Generar Ciudad Ciberneón (completa)".into(), action: PaletteAction::GenerateWorld("cyber_city") },
            PaletteItem { category: "Generador", label: "Generar Mazmorra Conectada".into(), action: PaletteAction::GenerateWorld("dungeon") },
            PaletteItem { category: "Generador", label: "Generar Pagoda Imperial".into(), action: PaletteAction::GenerateWorld("pagoda") },
            PaletteItem { category: "Atmósfera", label: "Mood: Mañana en el Valle".into(), action: PaletteAction::ApplyMood("valley") },
            PaletteItem { category: "Atmósfera", label: "Mood: Tormenta Nocturna".into(), action: PaletteAction::ApplyMood("storm") },
            PaletteItem { category: "Atmósfera", label: "Mood: Infierno Volcánico".into(), action: PaletteAction::ApplyMood("volcano") },
            PaletteItem { category: "Atmósfera", label: "Mood: Reino Ártico (Aurora)".into(), action: PaletteAction::ApplyMood("arctic") },
            PaletteItem { category: "Atmósfera", label: "Mood: Metrópolis Ciberneón".into(), action: PaletteAction::ApplyMood("cyber") },
            PaletteItem { category: "Atmósfera", label: "Mood: Anime Cel-Shaded".into(), action: PaletteAction::ApplyMood("anime") },
            PaletteItem { category: "Mundo", label: "Auto-pintar biomas por altura".into(), action: PaletteAction::AutoPaintBiomes },
            PaletteItem { category: "Acción", label: "Exportar Informe de Nivel (.md)".into(), action: PaletteAction::ExportMarkdownReport },
            PaletteItem { category: "Vista", label: "Sombreado: Arcilla Studio".into(), action: PaletteAction::SetShading(6) },
            PaletteItem { category: "Vista", label: "Sombreado: Holograma / Rayos-X".into(), action: PaletteAction::SetShading(7) },
            PaletteItem { category: "Vista", label: "Split Compare: Desactivar".into(), action: PaletteAction::SetCompareMode(-1) },
            PaletteItem { category: "Vista", label: "Split Compare: Toon".into(), action: PaletteAction::SetCompareMode(5) },
            PaletteItem { category: "Vista", label: "Split Compare: Arcilla".into(), action: PaletteAction::SetCompareMode(6) },
            PaletteItem { category: "Vista", label: "Split Compare: Holograma".into(), action: PaletteAction::SetCompareMode(7) },
            PaletteItem { category: "Vista", label: "Sombreado: CAD Técnico".into(), action: PaletteAction::SetShading(8) },
            PaletteItem { category: "Vista", label: "Sombreado: Mapa de Calor / Altura".into(), action: PaletteAction::SetShading(9) },
            PaletteItem { category: "Herramienta", label: "Constructor Voxel 3D (B)".into(), action: PaletteAction::ToggleVoxelMode },
            PaletteItem { category: "Luces", label: "Auto-iluminar escena (Estudio 3D)".into(), action: PaletteAction::AutoLightScene },
            PaletteItem { category: "Color", label: "Grading: Neutro".into(), action: PaletteAction::SetColorGrade(0) },
            PaletteItem { category: "Color", label: "Grading: Cinematográfico".into(), action: PaletteAction::SetColorGrade(1) },
            PaletteItem { category: "Color", label: "Grading: Noir".into(), action: PaletteAction::SetColorGrade(2) },
            PaletteItem { category: "Color", label: "Grading: Warm Retro".into(), action: PaletteAction::SetColorGrade(3) },
            PaletteItem { category: "Color", label: "Grading: Cyber Frío".into(), action: PaletteAction::SetColorGrade(4) },
            PaletteItem { category: "Color", label: "Grading: Esmeralda".into(), action: PaletteAction::SetColorGrade(5) },
            PaletteItem { category: "Arquitecto", label: "Generar Acueducto con Arcos".into(), action: PaletteAction::GenerateArchitect("aqueduct") },
            PaletteItem { category: "Arquitecto", label: "Generar Cúpula / Domo".into(), action: PaletteAction::GenerateArchitect("dome") },
            PaletteItem { category: "Arquitecto", label: "Generar Túnel Abovedado".into(), action: PaletteAction::GenerateArchitect("tunnel") },
            PaletteItem { category: "Arquitecto", label: "Generar Torre Espiral".into(), action: PaletteAction::GenerateArchitect("spiral_tower") },
            PaletteItem { category: "Bioma v3", label: "Generar Fortaleza Volcánica".into(), action: PaletteAction::GenerateWorld("volcano_fort") },
            PaletteItem { category: "Bioma v3", label: "Generar Ciudadela Helada".into(), action: PaletteAction::GenerateWorld("ice_citadel") },
            PaletteItem { category: "Bioma v3", label: "Generar Circuito de Velocidad".into(), action: PaletteAction::GenerateWorld("racing_circuit") },
            PaletteItem { category: "Vista", label: "Sombreado: Plano Azul 3D".into(), action: PaletteAction::SetShading(10) },
            PaletteItem { category: "Vista", label: "Sombreado: Cromo / Oro Studio".into(), action: PaletteAction::SetShading(11) },
            PaletteItem { category: "Vista", label: "Alternar monitor PiP GPU".into(), action: PaletteAction::TogglePip },
            PaletteItem { category: "Física", label: "Asentar selección con gravedad".into(), action: PaletteAction::SettleSelection },
            PaletteItem { category: "Exportar", label: "Exportar malla 3D STL (.stl)".into(), action: PaletteAction::ExportStl },
            PaletteItem { category: "Exportar", label: "Exportar plano vectorial (.svg)".into(), action: PaletteAction::ExportSvg },
            PaletteItem { category: "Exportar", label: "Exportar ficha interactiva (.html)".into(), action: PaletteAction::ExportHtmlSheet },
            PaletteItem { category: "Diseño", label: "Layout: Arquitecto 2D + 3D".into(), action: PaletteAction::ApplyWorkspace("architect") },
            PaletteItem { category: "Diseño", label: "Layout: LookDev & Luces".into(), action: PaletteAction::ApplyWorkspace("lookdev") },
            PaletteItem { category: "Diseño", label: "Layout: Enfoque Limpio".into(), action: PaletteAction::ApplyWorkspace("focus") },
            PaletteItem { category: "Fantasía", label: "Generar Bahía Pirata".into(), action: PaletteAction::GenerateWorld("pirate_cove") },
            PaletteItem { category: "Fantasía", label: "Generar Estación Espacial".into(), action: PaletteAction::GenerateWorld("space_station") },
            PaletteItem { category: "Fantasía", label: "Generar Pirámide Antigua".into(), action: PaletteAction::GenerateWorld("pyramid") },
            PaletteItem { category: "Vista", label: "Sombreado: Synthwave 80s".into(), action: PaletteAction::SetShading(12) },
            PaletteItem { category: "Vista", label: "Sombreado: Visión Nocturna (NVG)".into(), action: PaletteAction::SetShading(13) },
            PaletteItem { category: "Cine", label: "Generar Órbita 360° (Timeline)".into(), action: PaletteAction::GenerateOrbitKeyframes },
            PaletteItem { category: "Vista", label: "Modo Presentación (F11)".into(), action: PaletteAction::TogglePresentation },
            PaletteItem { category: "Exportar", label: "Exportar Pack Completo (7 archivos)".into(), action: PaletteAction::ExportFullPack },
            PaletteItem { category: "Campaña", label: "Generar Campaña de 5 Niveles".into(), action: PaletteAction::GenerateCampaign },
            PaletteItem { category: "Mega-Mundo", label: "Generar Templo en las Nubes".into(), action: PaletteAction::GenerateWorld("cloud_temple") },
            PaletteItem { category: "Mega-Mundo", label: "Generar Laboratorio Sci-Fi".into(), action: PaletteAction::GenerateWorld("scifi_lab") },
            PaletteItem { category: "Mega-Mundo", label: "Generar Aldea Medieval".into(), action: PaletteAction::GenerateWorld("medieval_village") },
            PaletteItem { category: "Vista", label: "Sombreado: Pixel Art (Bayer 4×4)".into(), action: PaletteAction::SetShading(14) },
            PaletteItem { category: "Vista", label: "Sombreado: Cómic (Semitonos)".into(), action: PaletteAction::SetShading(15) },
            PaletteItem { category: "Vista", label: "Sombreado: Térmico (FLIR)".into(), action: PaletteAction::SetShading(16) },
            PaletteItem { category: "Acción", label: "Jugar escena actual".into(), action: PaletteAction::PlayScene },
            PaletteItem { category: "Acción", label: "Jugar Valle del Arco".into(), action: PaletteAction::PlayValley },
            PaletteItem { category: "Acción", label: "Deshacer (Ctrl+Z)".into(), action: PaletteAction::Undo },
            PaletteItem { category: "Acción", label: "Rehacer (Ctrl+Y)".into(), action: PaletteAction::Redo },
            PaletteItem { category: "Acción", label: "Auditar nivel (Diagnóstico)".into(), action: PaletteAction::AuditLevel },
            PaletteItem { category: "Acción", label: "Auto-corregir escena".into(), action: PaletteAction::AutoFixScene },
            PaletteItem { category: "Vista", label: "Alternar anillos de alcance de salto".into(), action: PaletteAction::ToggleJumpRings },
            PaletteItem { category: "Vista", label: "Alternar silueta de escala 1.8m".into(), action: PaletteAction::ToggleScaleRef },
            PaletteItem { category: "Plantilla", label: "Cargar Arena de Pruebas".into(), action: PaletteAction::LoadTemplate(0) },
            PaletteItem { category: "Plantilla", label: "Cargar Torre Vertical".into(), action: PaletteAction::LoadTemplate(1) },
            PaletteItem { category: "Plantilla", label: "Cargar Islas Flotantes".into(), action: PaletteAction::LoadTemplate(2) },
            PaletteItem { category: "Plantilla", label: "Cargar Templo del Arco".into(), action: PaletteAction::LoadTemplate(3) },
            PaletteItem { category: "Acción", label: "Posar selección en suelo (End)".into(), action: PaletteAction::DropToFloor },
            PaletteItem { category: "Acción", label: "Ajustar selección a rejilla".into(), action: PaletteAction::SnapToGrid },
            PaletteItem { category: "Vista", label: "Aislar selección (H)".into(), action: PaletteAction::ToggleIsolate },
            PaletteItem { category: "Vista", label: "Regla 3D y análisis de salto (M)".into(), action: PaletteAction::ToggleMeasure },
            PaletteItem { category: "Vista", label: "Alternar Ortográfica / Perspectiva".into(), action: PaletteAction::ToggleOrtho },
            PaletteItem { category: "Vista", label: "Alternar Minimapa 2D".into(), action: PaletteAction::ToggleMinimap },
            PaletteItem { category: "Vista", label: "Simular / Parar en viewport (Espacio)".into(), action: PaletteAction::ToggleSim },
            PaletteItem { category: "Acción", label: "Playtest 3D en viewport (F5)".into(), action: PaletteAction::TogglePlaytest },
            PaletteItem { category: "Herramienta", label: "Constructor de Caminos / Spline (P)".into(), action: PaletteAction::ToggleSpline },
            PaletteItem { category: "Acción", label: "Aleatorizar selección (Rot Y / Escala)".into(), action: PaletteAction::RandomizeSelection },
            PaletteItem { category: "Vista", label: "Sombreado: PBR".into(), action: PaletteAction::SetShading(0) },
            PaletteItem { category: "Vista", label: "Sombreado: Albedo".into(), action: PaletteAction::SetShading(1) },
            PaletteItem { category: "Vista", label: "Sombreado: Normales".into(), action: PaletteAction::SetShading(2) },
            PaletteItem { category: "Vista", label: "Sombreado: Pendiente".into(), action: PaletteAction::SetShading(3) },
            PaletteItem { category: "Vista", label: "Sombreado: Superficies físicas".into(), action: PaletteAction::SetShading(4) },
            PaletteItem { category: "Cámara", label: "Vista Superior".into(), action: PaletteAction::CameraView("top") },
            PaletteItem { category: "Cámara", label: "Vista Frontal".into(), action: PaletteAction::CameraView("front") },
            PaletteItem { category: "Cámara", label: "Vista Lateral".into(), action: PaletteAction::CameraView("side") },
            PaletteItem { category: "Cámara", label: "Vista Isométrica".into(), action: PaletteAction::CameraView("iso") },
            PaletteItem { category: "Acción", label: "Capturar imagen del viewport (F12)".into(), action: PaletteAction::CaptureScreenshot },
            PaletteItem { category: "Acción", label: "Agrupar selección (Ctrl+G)".into(), action: PaletteAction::GroupSelection },
            PaletteItem { category: "Acción", label: "Invertir selección (Ctrl+I)".into(), action: PaletteAction::InvertSelection },
            PaletteItem { category: "Pincel", label: "Modo Normal (gizmo)".into(), action: PaletteAction::ToggleBrush(0) },
            PaletteItem { category: "Pincel", label: "Pintar Material en 3D".into(), action: PaletteAction::ToggleBrush(1) },
            PaletteItem { category: "Pincel", label: "Pintar Física en 3D".into(), action: PaletteAction::ToggleBrush(2) },
            PaletteItem { category: "Pincel", label: "Dispersar props/monedas".into(), action: PaletteAction::ToggleBrush(3) },
            PaletteItem { category: "Vista", label: "Restaurar diseño de paneles".into(), action: PaletteAction::ResetLayout },
            PaletteItem { category: "Vista", label: "Mostrar atajos de teclado (F1)".into(), action: PaletteAction::ShowShortcuts },
            PaletteItem { category: "Entorno", label: "Preset: Mediodía".into(), action: PaletteAction::EnvPreset("noon") },
            PaletteItem { category: "Entorno", label: "Preset: Atardecer dorado".into(), action: PaletteAction::EnvPreset("sunset") },
            PaletteItem { category: "Entorno", label: "Preset: Noche lunar".into(), action: PaletteAction::EnvPreset("moonlight") },
            PaletteItem { category: "Entorno", label: "Preset: Neblina alpina".into(), action: PaletteAction::EnvPreset("alpine") },
        ];
        for &kind in PRIMITIVES {
            items.push(PaletteItem {
                category: "Primitiva",
                label: format!("Añadir {}", primitive_label(kind)),
                action: PaletteAction::AddPrimitive(kind.into()),
            });
        }
        for &ek in ENTITY_KINDS {
            items.push(PaletteItem {
                category: "Entidad",
                label: format!("Añadir {}", entity_label(ek)),
                action: PaletteAction::AddEntity(ek.into()),
            });
        }
        for (i, bm) in self.bookmarks.iter().enumerate() {
            if let Some(bm) = bm {
                items.push(PaletteItem {
                    category: "Cámara",
                    label: format!("Ir a {} ({})", bm.name, i + 1),
                    action: PaletteAction::RecallBookmark(i),
                });
            }
        }
        for (i, obj) in self.doc.objects.iter().enumerate() {
            items.push(PaletteItem {
                category: "Objeto",
                label: obj.name.clone(),
                action: PaletteAction::SelectObject(i),
            });
        }
        items
    }

    fn execute_palette_action(&mut self, action: PaletteAction) {
        match action {
            PaletteAction::Save => { self.save(); }
            PaletteAction::Export => self.export_async(),
            PaletteAction::ExportObj => self.export_obj_direct(),
            PaletteAction::CaptureTurntableSeq => self.capture_turntable_sequence(),
            PaletteAction::ToggleTurntable => self.viewport.turntable = !self.viewport.turntable,
            PaletteAction::ToggleWater => self.viewport.show_water = !self.viewport.show_water,
            PaletteAction::ToggleClouds => self.viewport.show_clouds = !self.viewport.show_clouds,
            PaletteAction::TogglePointLights => self.viewport.show_point_lights = !self.viewport.show_point_lights,
            PaletteAction::TogglePerfOverlay => self.viewport.show_perf_overlay = !self.viewport.show_perf_overlay,
            PaletteAction::OpenBulkOps => self.bulk_ops.open = true,
            PaletteAction::SwitchBlueprint => {
                if let Some((surf, node, tab_idx)) = self.dock_state.find_tab(&Tab::Blueprint) {
                    self.dock_state.set_active_tab((surf, node, tab_idx));
                    self.dock_state.set_focused_node_and_surface((surf, node));
                }
            }
            PaletteAction::SetWeather(w) => {
                self.viewport.weather.kind = match w {
                    1 => WeatherKind::Rain,
                    2 => WeatherKind::Snow,
                    3 => WeatherKind::Embers,
                    4 => WeatherKind::Fireflies,
                    _ => WeatherKind::Clear,
                };
                self.viewport.mark_dirty();
            }
            PaletteAction::HollowRoom => {
                if let Some(PickTarget::Object(idx)) = self.primary {
                    let snap = self.doc.clone();
                    match hollow_room(&mut self.doc, idx, 0.3, true) {
                        Ok(created) => {
                            self.history.snapshot("Ahuecar sala", &snap);
                            self.selected_objects = created.into_iter().collect();
                            self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.dirty = true;
                            self.viewport.mark_dirty();
                            self.log("Sala ahuecada con puerta.");
                        }
                        Err(e) => self.log(format!("AVISO CSG: {e}")),
                    }
                }
            }
            PaletteAction::ConnectSelected => {
                let mut v: Vec<usize> = self.selected_objects.iter().copied().collect();
                v.sort_unstable();
                if v.len() == 2 {
                    let snap = self.doc.clone();
                    match connect_two_objects(&mut self.doc, v[0], v[1], false) {
                        Ok(created) => {
                            self.history.snapshot("Conectar 2 objetos", &snap);
                            self.selected_objects = created.into_iter().collect();
                            self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.dirty = true;
                            self.viewport.mark_dirty();
                            self.log("Puente creado entre los dos objetos.");
                        }
                        Err(e) => self.log(format!("AVISO CSG: {e}")),
                    }
                }
            }
            PaletteAction::ApplyMood(id) => self.apply_studio_mood(id),
            PaletteAction::AutoPaintBiomes => {
                self.history.snapshot("Auto-pintar biomas", &self.doc);
                let n = auto_paint_biomes(&mut self.doc, self.viewport.water_level as f64);
                self.dirty = true;
                self.viewport.mark_dirty();
                self.log(format!("Biomas aplicados a {n} plataforma(s)."));
            }
            PaletteAction::ExportMarkdownReport => self.export_markdown_report(),
            PaletteAction::SetCompareMode(m) => {
                self.viewport.compare_mode = match m {
                    0 => Some(ShadingMode::Pbr),
                    1 => Some(ShadingMode::Albedo),
                    2 => Some(ShadingMode::Normals),
                    3 => Some(ShadingMode::Slope),
                    4 => Some(ShadingMode::Surface),
                    5 => Some(ShadingMode::Toon),
                    6 => Some(ShadingMode::Clay),
                    7 => Some(ShadingMode::XRay),
                    8 => Some(ShadingMode::TechCad),
                    9 => Some(ShadingMode::HeatMap),
                    10 => Some(ShadingMode::Blueprint),
                    11 => Some(ShadingMode::MatcapGold),
                    12 => Some(ShadingMode::Synthwave),
                    13 => Some(ShadingMode::NightVision),
                    14 => Some(ShadingMode::PixelArt),
                    15 => Some(ShadingMode::Comic),
                    16 => Some(ShadingMode::Thermal),
                    _ => None,
                };
            }
            PaletteAction::ToggleVoxelMode => {
                self.viewport.voxel.active = !self.viewport.voxel.active;
                if self.viewport.voxel.active {
                    self.viewport.sculpt.tool = SculptTool::None;
                    self.viewport.brush.mode = BrushMode::None;
                    self.viewport.spline.active = false;
                }
                self.viewport.mark_dirty();
            }
            PaletteAction::AutoLightScene => {
                self.viewport.light_studio.auto_light_scene(&self.doc);
                self.viewport.mark_dirty();
                self.log(format!("Auto-iluminación creada ({} luces).", self.viewport.light_studio.lights.len()));
            }
            PaletteAction::SetColorGrade(g) => {
                self.viewport.post_fx.grade = match g {
                    1 => ColorGrade::Cinematic,
                    2 => ColorGrade::Noir,
                    3 => ColorGrade::WarmRetro,
                    4 => ColorGrade::CyberCold,
                    5 => ColorGrade::Emerald,
                    _ => ColorGrade::Neutral,
                };
            }
            PaletteAction::GenerateArchitect(kind) => {
                let t = self.viewport.camera.target;
                let origin = [(t.x as f64).round(), 0.0, (t.z as f64).round()];
                self.history.snapshot(format!("Arquitecto {kind}"), &self.doc);
                let n = match kind {
                    "aqueduct" => generate_aqueduct_bridge(&mut self.doc, origin, self.arch_param_n, self.arch_param_size),
                    "dome" => generate_dome(&mut self.doc, origin, self.arch_param_size, self.arch_param_n),
                    "tunnel" => generate_vaulted_tunnel(&mut self.doc, origin, self.arch_param_n + 2, self.arch_param_size.clamp(3.2, 7.5)),
                    _ => generate_spiral_tower(&mut self.doc, origin, self.arch_param_n, self.arch_param_size.clamp(2.8, 7.0)),
                };
                self.dirty = true;
                self.viewport.mark_dirty();
                self.log(format!("Estructura '{kind}' generada ({n} piezas)."));
            }
            PaletteAction::TogglePip => self.viewport.show_pip = !self.viewport.show_pip,
            PaletteAction::SettleSelection => {
                let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
                indices.sort_unstable();
                if !indices.is_empty() {
                    self.history.snapshot("Asentar con gravedad", &self.doc);
                    let n = settle_selection_instant(&mut self.doc, &indices);
                    self.dirty = true;
                    self.viewport.mark_dirty();
                    self.log(format!("{n} objeto(s) asentado(s) con gravedad."));
                }
            }
            PaletteAction::ExportStl => self.export_stl_direct(),
            PaletteAction::ExportSvg => self.export_svg_direct(),
            PaletteAction::ExportHtmlSheet => self.export_html_direct(),
            PaletteAction::ApplyWorkspace(p) => self.dock_state = apply_workspace_layout(p),
            PaletteAction::GenerateOrbitKeyframes => {
                let c = self.viewport.camera.target;
                let d = self.viewport.camera.distance;
                generate_orbit_keyframes(&mut self.timeline, c, d, self.viewport.camera.pitch);
                self.sync_camera_rail();
                self.viewport.mark_dirty();
                self.log("Órbita 360° de 5 keyframes creada en la Línea de Tiempo.");
            }
            PaletteAction::TogglePresentation => self.presentation_mode = !self.presentation_mode,
            PaletteAction::ExportFullPack => self.export_full_pack_direct(),
            PaletteAction::GenerateCampaign => {
                match generate_five_level_campaign(&self.engine_root) {
                    Ok(m) => {
                        self.log(format!("Campaña generada ({} niveles) en build/campana.json.", m.levels.len()));
                        self.campaign = Some(m);
                        self.bottom_tab = BottomSubTab::Campaign;
                    }
                    Err(e) => self.log(format!("ERROR generando campaña: {e}")),
                }
            }
            PaletteAction::SelectUnreachable => {
                self.reachability = Some(validate_reachability(&self.doc));
                self.select_by_filter("unreachable");
            }
            PaletteAction::SelectByFilter(f) => self.select_by_filter(f),
            PaletteAction::GenerateWorld(w) => self.generate_world(w),
            PaletteAction::PlayScene => self.play_scene_async(),
            PaletteAction::PlayValley => self.play_valley(),
            PaletteAction::Undo => self.undo(),
            PaletteAction::Redo => self.redo(),
            PaletteAction::AuditLevel => self.run_audit(),
            PaletteAction::AutoFixScene => self.run_auto_fix(),
            PaletteAction::ToggleJumpRings => {
                self.viewport.show_jump_rings = !self.viewport.show_jump_rings;
                self.viewport.mark_dirty();
            }
            PaletteAction::ToggleScaleRef => {
                self.viewport.show_scale_ref = !self.viewport.show_scale_ref;
                self.viewport.mark_dirty();
            }
            PaletteAction::LoadTemplate(id) => self.load_template(LevelTemplate::from_id(id)),
            PaletteAction::ToggleIsolate => self.toggle_isolate(),
            PaletteAction::ToggleMeasure => {
                self.viewport.measure.active = !self.viewport.measure.active;
                if !self.viewport.measure.active {
                    self.viewport.measure.clear();
                }
                self.viewport.mark_dirty();
            }
            PaletteAction::ToggleOrtho => {
                self.viewport.camera.ortho = !self.viewport.camera.ortho;
            }
            PaletteAction::ToggleMinimap => {
                self.viewport.show_minimap = !self.viewport.show_minimap;
            }
            PaletteAction::ToggleBrush(mode_id) => {
                self.viewport.brush.mode = match mode_id {
                    1 => BrushMode::MaterialPaint,
                    2 => BrushMode::SurfacePaint,
                    3 => BrushMode::Scatter,
                    _ => BrushMode::None,
                };
                self.viewport.brush.reset_stroke();
            }
            PaletteAction::GroupSelection => self.group_selection(),
            PaletteAction::InvertSelection => self.invert_selection(),
            PaletteAction::CaptureScreenshot => self.capture_screenshot(),
            PaletteAction::ToggleSim => {
                self.viewport.playtest.stop();
                self.viewport.sim_playing = !self.viewport.sim_playing;
                if !self.viewport.sim_playing {
                    self.viewport.sim_time = 0.0;
                }
                self.viewport.mark_dirty();
            }
            PaletteAction::TogglePlaytest => self.toggle_playtest(),
            PaletteAction::ToggleSpline => self.toggle_spline(),
            PaletteAction::RandomizeSelection => self.randomize_selection(),
            PaletteAction::SetShading(m) => {
                self.viewport.shading_mode = match m {
                    1 => ShadingMode::Albedo,
                    2 => ShadingMode::Normals,
                    3 => ShadingMode::Slope,
                    4 => ShadingMode::Surface,
                    5 => ShadingMode::Toon,
                    6 => ShadingMode::Clay,
                    7 => ShadingMode::XRay,
                    8 => ShadingMode::TechCad,
                    9 => ShadingMode::HeatMap,
                    10 => ShadingMode::Blueprint,
                    11 => ShadingMode::MatcapGold,
                    12 => ShadingMode::Synthwave,
                    13 => ShadingMode::NightVision,
                    14 => ShadingMode::PixelArt,
                    15 => ShadingMode::Comic,
                    16 => ShadingMode::Thermal,
                    _ => ShadingMode::Pbr,
                };
            }
            PaletteAction::CameraView(v) => self.apply_quick_view(v),
            PaletteAction::DropToFloor => self.drop_selected_to_floor(),
            PaletteAction::SnapToGrid => self.snap_selected_to_grid(),
            PaletteAction::ResetLayout => self.dock_state = default_dock_state(),
            PaletteAction::ShowShortcuts => self.show_shortcuts = true,
            PaletteAction::AddPrimitive(kind) => self.add_primitive(&kind),
            PaletteAction::AddEntity(kind) => self.add_entity(&kind),
            PaletteAction::SelectObject(idx) => {
                if let Some(obj) = self.doc.objects.get(idx) {
                    let c = glam::Vec3::new(obj.center[0] as f32, obj.center[1] as f32, obj.center[2] as f32);
                    let r = glam::Vec3::new(obj.size[0] as f32, obj.size[1] as f32, obj.size[2] as f32).length() * 0.5;
                    self.select_single(Some(PickTarget::Object(idx)));
                    self.viewport.camera.frame(c, r.max(1.5));
                }
            }
            PaletteAction::EnvPreset(name) => {
                self.history.snapshot("Preset de entorno", &self.doc);
                self.doc.environment = match name {
                    "sunset" => EnvironmentConfig::sunset(),
                    "moonlight" => EnvironmentConfig::moonlight(),
                    "alpine" => EnvironmentConfig::alpine_fog(),
                    _ => EnvironmentConfig::noon(),
                };
                self.dirty = true;
            }
            PaletteAction::RecallBookmark(slot) => self.recall_bookmark(slot),
        }
    }

    fn show_command_palette(&mut self, ctx: &egui::Context) {
        if !self.palette.open {
            return;
        }
        let items = self.build_palette_items();
        let matches = filter_palette_items(&items, &self.palette.query);
        if self.palette.selected_idx >= matches.len() {
            self.palette.selected_idx = 0;
        }

        let mut chosen: Option<PaletteAction> = None;
        let mut should_close = false;
        if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            should_close = true;
        }
        if ctx.input(|i| i.key_pressed(egui::Key::ArrowDown)) && !matches.is_empty() {
            self.palette.selected_idx = (self.palette.selected_idx + 1) % matches.len();
        }
        if ctx.input(|i| i.key_pressed(egui::Key::ArrowUp)) && !matches.is_empty() {
            self.palette.selected_idx = (self.palette.selected_idx + matches.len() - 1) % matches.len();
        }
        if ctx.input(|i| i.key_pressed(egui::Key::Enter)) {
            if let Some(&item_idx) = matches.get(self.palette.selected_idx) {
                chosen = Some(items[item_idx].action.clone());
                should_close = true;
            }
        }

        egui::Window::new("Paleta de comandos")
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_TOP, egui::vec2(0.0, 90.0))
            .fixed_size(egui::vec2(460.0, 340.0))
            .show(ctx, |ui| {
                let edit = ui.add(
                    egui::TextEdit::singleline(&mut self.palette.query)
                        .desired_width(f32::INFINITY)
                        .hint_text("Escribe un comando, primitiva, objeto o entorno..."),
                );
                if self.palette.request_focus {
                    edit.request_focus();
                    self.palette.request_focus = false;
                }
                ui.separator();
                egui::ScrollArea::vertical().max_height(265.0).show(ui, |ui| {
                    for (row_idx, &item_idx) in matches.iter().enumerate() {
                        let item = &items[item_idx];
                        let selected = row_idx == self.palette.selected_idx;
                        let lbl = format!("[{}]  {}", item.category, item.label);
                        if ui.selectable_label(selected, lbl).clicked() {
                            chosen = Some(item.action.clone());
                            should_close = true;
                        }
                    }
                    if matches.is_empty() {
                        ui.label(RichText::new("Sin coincidencias.").weak());
                    }
                });
            });

        if let Some(act) = chosen {
            self.execute_palette_action(act);
        }
        if should_close {
            self.palette.close();
        }
    }

    fn show_shortcuts_modal(&mut self, ctx: &egui::Context) {
        if show_editable_shortcuts_modal(
            ctx,
            &mut self.show_shortcuts,
            &mut self.prefs.keybindings,
            &mut self.rebinding_shortcut,
        ) {
            let _ = self.prefs.save(&self.engine_root);
            self.log("Atajos de teclado actualizados y guardados.");
        }
    }

    fn show_context_menu(&mut self, ctx: &egui::Context) {
        let Some((pos, hit)) = self.ctx_menu else {
            return;
        };
        let mut close = ctx.input(|i| i.key_pressed(egui::Key::Escape));
        let mut add_prim: Option<&'static str> = None;
        let mut add_pf: Option<PrefabKind> = None;
        let mut add_ent: Option<&'static str> = None;
        let mut do_drop = false;
        let mut do_isolate = false;
        let mut do_dup = false;
        let mut do_del = false;

        let resp = egui::Area::new(egui::Id::new("viewport_ctx_menu"))
            .order(egui::Order::Foreground)
            .fixed_pos(pos)
            .show(ctx, |ui| {
                egui::Frame::popup(ui.style()).show(ui, |ui| {
                    ui.set_min_width(185.0);
                    ui.label(RichText::new(format!("({:.1}, {:.1}, {:.1})", hit[0], hit[1], hit[2])).weak().size(10.5));
                    ui.separator();
                    ui.menu_button("+ Primitiva aquí", |ui| {
                        for &k in PRIMITIVES {
                            if ui.button(primitive_label(k)).clicked() {
                                add_prim = Some(k);
                                close = true;
                            }
                        }
                    });
                    ui.menu_button("+ Prefab aquí", |ui| {
                        for &pf in PrefabKind::ALL {
                            if ui.button(pf.label()).clicked() {
                                add_pf = Some(pf);
                                close = true;
                            }
                        }
                    });
                    ui.menu_button("+ Entidad aquí", |ui| {
                        for &ek in ENTITY_KINDS {
                            if ui.button(entity_label(ek)).clicked() {
                                add_ent = Some(ek);
                                close = true;
                            }
                        }
                    });
                    ui.separator();
                    if ui.button("Posar en suelo (End)").clicked() {
                        do_drop = true;
                        close = true;
                    }
                    if ui.button("Aislar selección (H)").clicked() {
                        do_isolate = true;
                        close = true;
                    }
                    if ui.button("Duplicar").clicked() {
                        do_dup = true;
                        close = true;
                    }
                    if ui.button("Borrar").clicked() {
                        do_del = true;
                        close = true;
                    }
                    ui.separator();
                    if ui.button("Editar Malla (Vértice/Cara)").clicked() {
                        if let Some(PickTarget::Object(idx)) = self.primary {
                            if let Some(o) = self.doc.objects.get(idx) {
                                let name = o.name.clone();
                                let kind = o.kind.clone();
                                self.doc
                                    .studio
                                    .editable_meshes
                                    .entry(name.clone())
                                    .or_insert_with(|| EditableMesh::from_primitive(&kind));
                                self.viewport.mesh_edit.active = true;
                                self.viewport.mesh_edit.target_object = Some(name);
                                self.world_tab = WorldSubTab::MeshEdit;
                                self.viewport.mark_dirty();
                                self.dirty = true;
                            }
                        }
                        close = true;
                    }
                    if ui.button("Esculpir Terreno Aquí").clicked() {
                        if self.doc.studio.heightmap.is_none() {
                            let mut hm = HeightmapTerrain::default();
                            hm.generate_preset("hills", self.gen_seed);
                            self.doc.studio.heightmap = Some(hm);
                            self.dirty = true;
                        }
                        self.viewport.terrain_sculpt_active = true;
                        self.world_tab = WorldSubTab::Heightmap;
                        self.viewport.mark_dirty();
                        close = true;
                    }
                    if ui.button("+ Fuego (Partículas HDR)").clicked() {
                        let n = self.doc.studio.particle_emitters.len() + 1;
                        self.doc.studio.particle_emitters.push(ParticleEmitter::from_preset(
                            format!("Fuego_{n}"),
                            ParticlePreset::Fire,
                            [hit[0], hit[1] + 0.3, hit[2]],
                        ));
                        self.sim_tab = SimLogicSubTab::Particles;
                        self.dirty = true;
                        close = true;
                    }
                    if ui.button("+ Emisor Audio aquí").clicked() {
                        let n = self.doc.studio.audio_emitters.len() + 1;
                        self.doc.studio.audio_emitters.push(AudioEmitter {
                            name: format!("Audio_{n}"),
                            position: [hit[0], hit[1] + 1.0, hit[2]],
                            ..Default::default()
                        });
                        self.sim_tab = SimLogicSubTab::Audio;
                        self.dirty = true;
                        self.viewport.mark_dirty();
                        close = true;
                    }
                });
            });

        if ctx.input(|i| i.pointer.primary_clicked())
            && !resp.response.rect.contains(ctx.input(|i| i.pointer.hover_pos().unwrap_or_default()))
        {
            close = true;
        }

        if let Some(k) = add_prim {
            self.add_primitive_at(k, hit);
        }
        if let Some(pf) = add_pf {
            self.add_prefab_at(pf, hit);
        }
        if let Some(ek) = add_ent {
            self.add_entity_at(ek, [hit[0], hit[1] + 1.2, hit[2]]);
        }
        if do_drop { self.drop_selected_to_floor(); }
        if do_isolate { self.toggle_isolate(); }
        if do_dup { self.duplicate_selected(); }
        if do_del { self.delete_selected(); }
        if close {
            self.ctx_menu = None;
        }
    }

    fn handle_shortcuts(&mut self, ctx: &egui::Context) -> bool {
        if self.rebinding_shortcut.is_some() {
            return false;
        }
        if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::K)) {
            self.palette.toggle();
            return false;
        }
        if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::H)) {
            self.bulk_ops.open = !self.bulk_ops.open;
            return false;
        }
        if ctx.input(|i| i.key_pressed(egui::Key::F1)) {
            self.show_shortcuts = !self.show_shortcuts;
        }
        if ctx.input(|i| i.key_pressed(egui::Key::F11)) {
            self.presentation_mode = !self.presentation_mode;
        }
        if ctx.input(|i| i.key_pressed(egui::Key::F5)) {
            self.toggle_playtest();
        }
        if ctx.input(|i| i.key_pressed(egui::Key::F12)) {
            self.capture_screenshot();
        }
        if ctx.input(|i| i.key_pressed(egui::Key::Escape)) && !self.palette.open {
            if self.viewport.playtest.active {
                self.viewport.playtest.stop();
                self.viewport.mark_dirty();
            }
            if self.viewport.spline.active {
                self.viewport.spline.active = false;
                self.viewport.mark_dirty();
            }
            if self.viewport.brush.mode != BrushMode::None {
                self.viewport.brush.mode = BrushMode::None;
                self.viewport.brush.reset_stroke();
            }
        }
        if self.palette.open || self.bulk_ops.open {
            return false;
        }
        let typing = ctx.wants_keyboard_input();
        if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::S)) {
            self.save();
        }
        if !typing {
            if ctx.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::Z))
                || ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::Y))
            {
                self.redo();
            } else if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::Z)) {
                self.undo();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::A)) {
                self.selected_objects.clear();
                for (i, o) in self.doc.objects.iter().enumerate() {
                    if !self.hidden.contains(&o.name) && !self.locked.contains(&o.name) {
                        self.selected_objects.insert(i);
                    }
                }
                self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
                self.sync_rename_buf();
                self.viewport.mark_dirty();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::C)) {
                self.copy_selected();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::V)) {
                self.paste_clipboard();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::D)) {
                let mut indices: Vec<usize> = self.selected_objects.iter().copied().collect();
                indices.sort_unstable();
                if !indices.is_empty() {
                    let off = self.last_dup_offset;
                    self.history.snapshot("Duplicar con offset", &self.doc);
                    let created = self.doc.linear_array(&indices, 1, off);
                    self.selected_objects = created.into_iter().collect();
                    self.primary = self.selected_objects.iter().next().copied().map(PickTarget::Object);
                    self.sync_rename_buf();
                    self.dirty = true;
                    self.viewport.mark_dirty();
                    self.log(format!("Duplicado con desplazamiento ({:.1}, {:.1}, {:.1}).", off[0], off[1], off[2]));
                }
            } else if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::D)) {
                self.duplicate_selected();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::G)) {
                self.group_selection();
            }
            if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::I)) {
                self.invert_selection();
            }
            let k_del = self.prefs.keybindings.egui_key(ShortcutAction::Delete).unwrap_or(egui::Key::Delete);
            let k_iso = self.prefs.keybindings.egui_key(ShortcutAction::Isolate).unwrap_or(egui::Key::H);
            let k_vox = self.prefs.keybindings.egui_key(ShortcutAction::VoxelMode).unwrap_or(egui::Key::B);
            let k_mesh = self.prefs.keybindings.egui_key(ShortcutAction::MeshEditMode).unwrap_or(egui::Key::M);
            let k_terr = self.prefs.keybindings.egui_key(ShortcutAction::TerrainSculptMode).unwrap_or(egui::Key::N);
            if ctx.input(|i| i.key_pressed(k_del)) {
                self.delete_selected();
            }
            if ctx.input(|i| i.key_pressed(egui::Key::End)) {
                self.drop_selected_to_floor();
            }
            if ctx.input(|i| i.key_pressed(k_iso)) {
                self.toggle_isolate();
            }
            if ctx.input(|i| i.key_pressed(egui::Key::P)) {
                self.toggle_spline();
            }
            if ctx.input(|i| i.key_pressed(k_mesh)) {
                self.viewport.mesh_edit.active = !self.viewport.mesh_edit.active;
                if self.viewport.mesh_edit.active {
                    self.world_tab = WorldSubTab::MeshEdit;
                    self.viewport.terrain_sculpt_active = false;
                }
                self.viewport.mark_dirty();
            }
            if ctx.input(|i| i.key_pressed(k_terr)) {
                self.viewport.terrain_sculpt_active = !self.viewport.terrain_sculpt_active;
                if self.viewport.terrain_sculpt_active {
                    self.world_tab = WorldSubTab::Heightmap;
                    self.viewport.mesh_edit.active = false;
                }
                self.viewport.mark_dirty();
            }
            if ctx.input(|i| i.key_pressed(k_vox)) {
                self.viewport.voxel.active = !self.viewport.voxel.active;
                if self.viewport.voxel.active {
                    self.viewport.sculpt.tool = SculptTool::None;
                    self.viewport.brush.mode = BrushMode::None;
                    self.viewport.spline.active = false;
                }
                self.viewport.mark_dirty();
            }
            // Marcadores de cámara 1..6 (Ctrl+N guarda, N recuerda)
            let num_keys = [
                egui::Key::Num1,
                egui::Key::Num2,
                egui::Key::Num3,
                egui::Key::Num4,
                egui::Key::Num5,
                egui::Key::Num6,
            ];
            let ctrl = ctx.input(|i| i.modifiers.ctrl);
            for (slot, &key) in num_keys.iter().enumerate() {
                if ctx.input(|i| i.key_pressed(key)) {
                    if ctrl {
                        self.save_bookmark(slot);
                    } else {
                        self.recall_bookmark(slot);
                    }
                }
            }
            let right_down = ctx.input(|i| i.pointer.secondary_down());
            if !right_down {
                if ctx.input(|i| i.key_pressed(egui::Key::W)) {
                    self.viewport.tool = ToolMode::Translate;
                }
                if ctx.input(|i| i.key_pressed(egui::Key::E)) {
                    self.viewport.tool = ToolMode::Rotate;
                }
                if ctx.input(|i| i.key_pressed(egui::Key::R)) {
                    self.viewport.tool = ToolMode::Scale;
                }
                if ctx.input(|i| i.key_pressed(egui::Key::T)) {
                    self.viewport.tool = ToolMode::Universal;
                }
                if ctx.input(|i| i.key_pressed(egui::Key::G)) {
                    self.viewport.local_space = !self.viewport.local_space;
                }
            }
        }
        !typing
    }

    fn toolbar(&mut self, ctx: &egui::Context) {
        egui::TopBottomPanel::top("toolbar")
            .frame(
                egui::Frame::NONE
                    .fill(theme::PANEL)
                    .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
                    .inner_margin(egui::Margin::symmetric(10, 5)),
            )
            .show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                // Marca Obsidian Amber
                let (dot_rect, _) = ui.allocate_exact_size(egui::vec2(8.0, 16.0), egui::Sense::hover());
                ui.painter().circle_filled(dot_rect.center(), 3.8, theme::ACCENT);
                ui.label(
                    RichText::new("ARCO EDITOR")
                        .strong()
                        .size(13.5)
                        .color(theme::TEXT_PRIMARY),
                );
                egui::Frame::NONE
                    .fill(theme::CARD)
                    .corner_radius(3.0)
                    .inner_margin(egui::Margin::symmetric(5, 1))
                    .show(ui, |ui| {
                        ui.label(RichText::new("v7.0").monospace().size(10.5).color(theme::ACCENT_TEXT));
                    });
                if let Some(proj) = &self.project {
                    ui.label(RichText::new(format!("[{}]", proj.name)).small().color(theme::INFO));
                }
                ui.separator();

                ui.menu_button("Archivo", |ui| {
                    if ui.button("Nuevo Proyecto...").clicked() {
                        self.new_project_dialog();
                        ui.close_menu();
                    }
                    if ui.button("Abrir Proyecto...").clicked() {
                        self.open_project_dialog();
                        ui.close_menu();
                    }
                    ui.separator();
                    if ui.button("Importar Modelo 3D (.glb/.gltf/.obj)...").clicked() {
                        self.import_external_asset_dialog("model");
                        ui.close_menu();
                    }
                    if ui.button("Importar Textura PBR / HDRI...").clicked() {
                        self.import_external_asset_dialog("texture");
                        ui.close_menu();
                    }
                    if ui.button("Importar Audio (.wav/.mp3)...").clicked() {
                        self.import_external_asset_dialog("audio");
                        ui.close_menu();
                    }
                    ui.separator();
                    if !self.prefs.recent_files.is_empty() {
                        let recents = self.prefs.recent_files.clone();
                        ui.menu_button("Recientes", |ui| {
                            for r in recents {
                                let p = PathBuf::from(&r);
                                let lbl = p.file_name().and_then(|s| s.to_str()).unwrap_or(&r);
                                if ui.button(lbl).on_hover_text(&r).clicked() {
                                    self.load_path(p);
                                    ui.close_menu();
                                }
                            }
                        });
                    }
                    if ui.button("Nuevo (Estudio)").clicked() {
                        self.history.snapshot("Nueva escena estudio", &self.doc);
                        self.doc = SceneDocument::showcase();
                        self.hidden.clear();
                        self.locked.clear();
                        self.isolate_saved_hidden = None;
                        self.graph_state.auto_layout(&self.doc.nodes);
                        self.select_single(Some(PickTarget::Object(0)));
                        self.dirty = true;
                        ui.close_menu();
                    }
                    if ui.button("Nuevo (Minimal)").clicked() {
                        self.history.snapshot("Nueva escena minimal", &self.doc);
                        self.doc = SceneDocument::example();
                        self.hidden.clear();
                        self.locked.clear();
                        self.isolate_saved_hidden = None;
                        self.graph_state.auto_layout(&self.doc.nodes);
                        self.select_single(Some(PickTarget::Object(0)));
                        self.dirty = true;
                        ui.close_menu();
                    }
                    ui.menu_button("Plantillas jugables", |ui| {
                        for &tpl in LevelTemplate::ALL {
                            if ui.button(tpl.label()).clicked() {
                                self.load_template(tpl);
                                ui.close_menu();
                            }
                        }
                    });
                    ui.separator();
                    if ui.button("Abrir...").clicked() {
                        self.open_dialog();
                        ui.close_menu();
                    }
                    if ui.button("Guardar (Ctrl+S)").clicked() {
                        self.save();
                        ui.close_menu();
                    }
                    if ui.button("Guardar como...").clicked() {
                        self.save_as_dialog();
                        ui.close_menu();
                    }
                    if ui.button("Recuperar autoguardado").clicked() {
                        self.recover_autosave();
                        ui.close_menu();
                    }
                    ui.separator();
                    if ui.button("Exportar malla 3D (.obj)").clicked() {
                        self.export_obj_direct();
                        ui.close_menu();
                    }
                    if ui.button("Exportar Informe de Nivel (.md)").clicked() {
                        self.export_markdown_report();
                        ui.close_menu();
                    }
                    if ui.button("Exportar STL 3D (.stl)").clicked() {
                        self.export_stl_direct();
                        ui.close_menu();
                    }
                    if ui.button("Exportar Plano Vectorial (.svg)").clicked() {
                        self.export_svg_direct();
                        ui.close_menu();
                    }
                    if ui.button("Exportar Ficha Interactiva (.html)").clicked() {
                        self.export_html_direct();
                        ui.close_menu();
                    }
                    ui.separator();
                    if ui.button("Exportar Pack Completo (7 archivos)").clicked() {
                        self.export_full_pack_direct();
                        ui.close_menu();
                    }
                    if ui.button("Exportar Juego Portable (.exe)...").clicked() {
                        self.packager_cfg.game_name = self.doc.studio.hud.game_title.clone();
                        self.packager_open = true;
                        ui.close_menu();
                    }
                });

                ui.menu_button("Diseño", |ui| {
                    for (lbl, id) in [
                        ("Estudio Completo", "full"),
                        ("Arquitecto 2D + 3D", "architect"),
                        ("LookDev & Luces", "lookdev"),
                        ("Enfoque Limpio", "focus"),
                    ] {
                        if ui.button(lbl).clicked() {
                            self.dock_state = apply_workspace_layout(id);
                            ui.close_menu();
                        }
                    }
                });

                ui.menu_button("Atmósfera", |ui| {
                    ui.set_min_width(185.0);
                    for mood in STUDIO_MOODS {
                        ui.horizontal(|ui| {
                            let (sw, _) = ui.allocate_exact_size(egui::vec2(8.0, 14.0), egui::Sense::hover());
                            ui.painter().rect_filled(sw, 2.0, Color32::from_rgb(mood.accent[0], mood.accent[1], mood.accent[2]));
                            if ui.button(mood.name).on_hover_text(mood.summary).clicked() {
                                self.apply_studio_mood(mood.id);
                                ui.close_menu();
                            }
                        });
                    }
                });

                ui.menu_button("Vista", |ui| {
                    if ui.button("Búsqueda y Reemplazo Masivo (Ctrl+H)").clicked() {
                        self.bulk_ops.open = true;
                        ui.close_menu();
                    }
                    if ui.button("Abrir Plano 2D / Blueprint").clicked() {
                        if let Some((surf, node, tab_idx)) = self.dock_state.find_tab(&Tab::Blueprint) {
                            self.dock_state.set_active_tab((surf, node, tab_idx));
                            self.dock_state.set_focused_node_and_surface((surf, node));
                        }
                        ui.close_menu();
                    }
                    if ui.button("Paleta de comandos (Ctrl+K)").clicked() {
                        self.palette.toggle();
                        ui.close_menu();
                    }
                    if ui.button("Aislar selección (H)").clicked() {
                        self.toggle_isolate();
                        ui.close_menu();
                    }
                    if ui.button("Restaurar diseño de paneles").clicked() {
                        self.dock_state = default_dock_state();
                        ui.close_menu();
                    }
                    if ui.button("Atajos de teclado (F1)").clicked() {
                        self.show_shortcuts = true;
                        ui.close_menu();
                    }
                    ui.separator();
                    ui.menu_button("Seleccionar por tipo", |ui| {
                        if ui.button("Solo colisionadores").clicked() {
                            self.select_by_filter("colliders");
                            ui.close_menu();
                        }
                        if ui.button("Solo adornos").clicked() {
                            self.select_by_filter("decor");
                            ui.close_menu();
                        }
                        if ui.button("Solo móviles").clicked() {
                            self.select_by_filter("movers");
                            ui.close_menu();
                        }
                    });
                    ui.menu_button("Vistas rápidas", |ui| {
                        for (lbl, id) in [
                            ("Superior", "top"),
                            ("Frontal", "front"),
                            ("Lateral", "side"),
                            ("Isométrica", "iso"),
                        ] {
                            if ui.button(lbl).clicked() {
                                self.apply_quick_view(id);
                                ui.close_menu();
                            }
                        }
                    });
                    ui.menu_button("Marcadores de cámara", |ui| {
                        for slot in 0..6 {
                            let label = self.bookmarks[slot]
                                .as_ref()
                                .map(|b| format!("Ir a {} ({})", b.name, slot + 1))
                                .unwrap_or_else(|| format!("Vacío ({})", slot + 1));
                            ui.horizontal(|ui| {
                                if ui.button(label).clicked() {
                                    self.recall_bookmark(slot);
                                    ui.close_menu();
                                }
                                if ui.small_button("Guardar").clicked() {
                                    self.save_bookmark(slot);
                                }
                            });
                        }
                    });
                });

                theme::segmented_frame(ui, |ui| {
                    if tray_icon_button(
                        ui,
                        Icon::Undo,
                        false,
                        self.history.can_undo(),
                        "Deshacer (Ctrl+Z)",
                    )
                    .clicked()
                    {
                        self.undo();
                    }
                    if tray_icon_button(
                        ui,
                        Icon::Redo,
                        false,
                        self.history.can_redo(),
                        "Rehacer (Ctrl+Y)",
                    )
                    .clicked()
                    {
                        self.redo();
                    }
                    if tray_icon_button(
                        ui,
                        Icon::Save,
                        self.dirty,
                        true,
                        if self.dirty {
                            "Guardar escena (Ctrl+S) — cambios pendientes"
                        } else {
                            "Guardar escena (Ctrl+S)"
                        },
                    )
                    .clicked()
                    {
                        self.save();
                    }
                });

                theme::segmented_frame(ui, |ui| {
                    for (mode, icon) in [
                        (ToolMode::Translate, Icon::Move),
                        (ToolMode::Rotate, Icon::Rotate),
                        (ToolMode::Scale, Icon::Scale),
                        (ToolMode::Universal, Icon::Universal),
                    ] {
                        if tray_icon_button(
                            ui,
                            icon,
                            self.viewport.tool == mode,
                            true,
                            mode.label(),
                        )
                        .clicked()
                        {
                            self.viewport.tool = mode;
                        }
                    }
                });
                if theme::pill_toggle(
                    ui,
                    if self.viewport.local_space { "Local (G)" } else { "Global (G)" },
                    self.viewport.local_space,
                    "Alternar espacio de transformación Local / Global (G)",
                )
                .clicked()
                {
                    self.viewport.local_space = !self.viewport.local_space;
                }
                if theme::pill_toggle(
                    ui,
                    "Snap",
                    self.viewport.snapping,
                    "Activar / desactivar ajuste a rejilla",
                )
                .clicked()
                {
                    self.viewport.snapping = !self.viewport.snapping;
                }
                if self.viewport.snapping {
                    ui.add(
                        egui::DragValue::new(&mut self.viewport.snap_distance)
                            .speed(0.05)
                            .range(0.05..=5.0)
                            .suffix(" m"),
                    );
                    egui::ComboBox::from_id_salt("snap_ang_cb")
                        .width(56.0)
                        .selected_text(format!("{}°", self.viewport.snap_angle_deg as i32))
                        .show_ui(ui, |ui| {
                            for ang in [5.0_f32, 15.0, 45.0, 90.0] {
                                ui.selectable_value(&mut self.viewport.snap_angle_deg, ang, format!("{}°", ang as i32));
                            }
                        });
                    if ui.small_button("Ajustar").on_hover_text("Redondear posición de selección a la rejilla").clicked() {
                        self.snap_selected_to_grid();
                    }
                }

                ui.separator();
                if icon_chip(ui, Icon::Command, "Ctrl+K", self.palette.open, "Paleta de comandos").clicked() {
                    self.palette.toggle();
                }
                let busy = self.task_rx.is_some();
                if ui.add_enabled(!busy, egui::Button::new(self.task_label.as_deref().unwrap_or("Exportar GLB"))).clicked() {
                    self.export_async();
                }
                if primary_cta_button(
                    ui,
                    Icon::Play,
                    "Jugar Escena",
                    "Guardar y ejecutar la escena actual",
                )
                .clicked()
                {
                    self.play_scene_async();
                }
                if icon_button(
                    ui,
                    Icon::Map,
                    false,
                    true,
                    "Ejecutar Valle del Arco",
                )
                .clicked()
                {
                    self.play_valley();
                }
            });
        });

        egui::TopBottomPanel::bottom("statusbar")
            .frame(
                egui::Frame::NONE
                    .fill(theme::BG_DEEP)
                    .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
                    .inner_margin(egui::Margin::symmetric(10, 3)),
            )
            .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(format!(
                        "{}  |  {} obj ({} col · {} adorno · {} móviles · {} sel)  |  {} ent  |  {} mat  |  {} nodos",
                        self.path.display(),
                        self.doc.objects.len(),
                        self.doc.collider_count(),
                        self.doc.decoration_count(),
                        self.doc.mover_count(),
                        self.selected_objects.len(),
                        self.doc.entities.len(),
                        self.doc.materials.len(),
                        self.doc.nodes.len(),
                    ))
                    .monospace()
                    .size(10.5)
                    .color(theme::TEXT_MUTED),
                );
                if self.viewport.playtest.active {
                    ui.separator();
                    ui.label(RichText::new("PLAYTEST (F5)").size(10.5).strong().color(theme::SUCCESS));
                }
                if self.viewport.spline.active {
                    ui.separator();
                    ui.label(RichText::new("CAMINO (P)").size(10.5).strong().color(theme::ACCENT_TEXT));
                }
                if self.viewport.sculpt.tool != SculptTool::None {
                    ui.separator();
                    ui.label(RichText::new(format!("ESCULPIR: {}", self.viewport.sculpt.tool.label())).size(10.5).strong().color(theme::ACCENT_TEXT));
                }
                if self.viewport.brush.mode != BrushMode::None {
                    ui.separator();
                    ui.label(RichText::new(format!("PINCEL: {}", self.viewport.brush.mode.label())).size(10.5).strong().color(theme::ACCENT_TEXT));
                }
                if self.viewport.measure.active {
                    ui.separator();
                    ui.label(RichText::new("REGLA (M)").size(10.5).strong().color(theme::INFO));
                }
                if self.isolate_saved_hidden.is_some() {
                    ui.separator();
                    ui.label(RichText::new("AISLADO (H)").size(10.5).strong().color(theme::ACCENT_TEXT));
                }
                if let Some(label) = &self.task_label {
                    ui.separator();
                    ui.spinner();
                    ui.label(RichText::new(label).size(10.5).color(theme::TEXT_PRIMARY));
                }
                if self.dirty {
                    ui.separator();
                    ui.label(RichText::new("Sin guardar").size(10.5).strong().color(theme::ACCENT_TEXT));
                }
            });
        });
    }
}

struct ArcoTabs<'a> {
    app: &'a mut EditorApp,
    allow_hotkeys: bool,
}

impl TabViewer for ArcoTabs<'_> {
    type Tab = Tab;

    fn title(&mut self, tab: &mut Self::Tab) -> egui::WidgetText {
        match tab {
            Tab::Hierarchy => "Jerarquía".into(),
            Tab::Library => "Biblioteca".into(),
            Tab::Viewport => "Viewport 3D".into(),
            Tab::Blueprint => "Plano 2D".into(),
            Tab::Inspector => "Inspector".into(),
            Tab::LookDev => "LookDev".into(),
            Tab::WorldStudio => "Mundo".into(),
            Tab::SimLogic => "Sim & Audio".into(),
            Tab::BottomPanel => "Estudio Inferior".into(),
        }
    }

    fn ui(&mut self, ui: &mut egui::Ui, tab: &mut Self::Tab) {
        match tab {
            Tab::Hierarchy => self.show_hierarchy(ui),
            Tab::Library => {
                ui.horizontal(|ui| {
                    ui.selectable_value(&mut self.app.library_tab, LibrarySubTab::Kitbash, "Kitbash & Prefabs");
                    ui.selectable_value(&mut self.app.library_tab, LibrarySubTab::Assistant, "Asistente IA");
                });
                ui.separator();
                match self.app.library_tab {
                    LibrarySubTab::Kitbash => self.show_library(ui),
                    LibrarySubTab::Assistant => self.show_assistant(ui),
                }
            }
            Tab::Viewport => self.show_viewport(ui),
            Tab::Blueprint => self.show_blueprint(ui),
            Tab::Inspector => self.show_inspector(ui),
            Tab::LookDev => {
                ui.horizontal_wrapped(|ui| {
                    ui.selectable_value(&mut self.app.lookdev_tab, LookDevSubTab::Materials, "Materiales");
                    ui.selectable_value(&mut self.app.lookdev_tab, LookDevSubTab::Environment, "Entorno & HDRI");
                    ui.selectable_value(&mut self.app.lookdev_tab, LookDevSubTab::LightsFx, "Luces & FX");
                });
                ui.separator();
                egui::ScrollArea::vertical().id_salt("lookdev_scroll").auto_shrink([false, false]).show(ui, |ui| {
                    match self.app.lookdev_tab {
                        LookDevSubTab::Materials => self.show_materials(ui),
                        LookDevSubTab::Environment => self.show_environment(ui),
                        LookDevSubTab::LightsFx => self.show_lights_fx(ui),
                    }
                });
            }
            Tab::WorldStudio => {
                ui.horizontal_wrapped(|ui| {
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::Painter, "Pintor");
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::Heightmap, "Heightmap");
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::MeshEdit, "Malla");
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::TerrainPro, "Terreno");
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::Generators, "Generador");
                    ui.selectable_value(&mut self.app.world_tab, WorldSubTab::Characters, "Personajes");
                });
                ui.separator();
                egui::ScrollArea::vertical().id_salt("world_scroll").auto_shrink([false, false]).show(ui, |ui| {
                    match self.app.world_tab {
                        WorldSubTab::Painter => self.show_world_painter(ui),
                        WorldSubTab::Heightmap => {
                            let res = show_heightmap_panel(
                                ui,
                                &mut self.app.doc,
                                &mut self.app.viewport.terrain_sculpt_active,
                                &mut self.app.viewport.terrain_brush,
                                &mut self.app.viewport.terrain_brush_radius,
                                &mut self.app.viewport.terrain_brush_strength,
                                &mut self.app.viewport.terrain_flatten_y,
                                self.app.gen_seed,
                            );
                            if res.dirty {
                                self.app.dirty = true;
                                self.app.viewport.mark_dirty();
                            }
                            if let Some(m) = res.log {
                                self.app.log(m);
                            }
                        }
                        WorldSubTab::MeshEdit => {
                            let sel_idx = match self.app.primary {
                                Some(PickTarget::Object(i)) => Some(i),
                                _ => None,
                            };
                            let res = show_mesh_edit_panel(
                                ui,
                                &mut self.app.doc,
                                &mut self.app.viewport.mesh_edit,
                                sel_idx,
                            );
                            if res.dirty {
                                self.app.dirty = true;
                                self.app.viewport.mark_dirty();
                            }
                            if let Some(m) = res.log {
                                self.app.log(m);
                            }
                        }
                        WorldSubTab::TerrainPro => self.show_terrain_pro(ui),
                        WorldSubTab::Generators => self.show_generators(ui),
                        WorldSubTab::Characters => self.show_characters(ui),
                    }
                });
            }
            Tab::SimLogic => {
                ui.horizontal_wrapped(|ui| {
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::Physics, "Física 3D");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::EntitiesAi, "Entidades & IA");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::Scripting, "Scripts");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::HudEditor, "UI / HUD");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::Particles, "Partículas");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::Audio, "Audio 3D");
                    ui.selectable_value(&mut self.app.sim_tab, SimLogicSubTab::Graph, "Grafo");
                });
                ui.separator();
                match self.app.sim_tab {
                    SimLogicSubTab::Physics => self.show_physics_sim(ui),
                    SimLogicSubTab::EntitiesAi => {
                        let ct = self.app.viewport.camera.target;
                        let (dirty, log) = egui::ScrollArea::vertical()
                            .id_salt("ent_ai_scroll")
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                show_entities_ai_panel(
                                    ui,
                                    &mut self.app.doc,
                                    &mut self.app.viewport.show_navmesh,
                                    &mut self.app.viewport.editor_nav_grid,
                                    [ct.x as f64, ct.y as f64, ct.z as f64],
                                )
                            })
                            .inner;
                        if dirty {
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                        if let Some(m) = log {
                            self.app.log(m);
                        }
                    }
                    SimLogicSubTab::Scripting => {
                        let dirty = egui::ScrollArea::vertical()
                            .id_salt("script_scroll")
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                show_scripting_panel(ui, &mut self.app.doc, &mut self.app.script_status)
                            })
                            .inner;
                        if dirty {
                            self.app.dirty = true;
                        }
                    }
                    SimLogicSubTab::HudEditor => {
                        let dirty = egui::ScrollArea::vertical()
                            .id_salt("hud_scroll")
                            .auto_shrink([false, false])
                            .show(ui, |ui| show_hud_editor_panel(ui, &mut self.app.doc))
                            .inner;
                        if dirty {
                            self.app.dirty = true;
                        }
                    }
                    SimLogicSubTab::Particles => {
                        let ct = self.app.viewport.camera.target;
                        let changed = egui::ScrollArea::vertical()
                            .id_salt("particles_scroll")
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                show_particles_panel(ui, &mut self.app.doc, [ct.x as f64, ct.y as f64, ct.z as f64])
                            })
                            .inner;
                        if changed {
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                    }
                    SimLogicSubTab::Audio => {
                        let root = self.app.resolve_asset_root();
                        let res = egui::ScrollArea::vertical()
                            .id_salt("audio_scroll")
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                show_audio_studio_panel(
                                    ui,
                                    &mut self.app.doc,
                                    &mut self.app.audio,
                                    &mut self.app.viewport.show_audio_gizmos,
                                    &root,
                                )
                            })
                            .inner;
                        if res.dirty {
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                        if res.generate_starter {
                            self.app.generate_starter_asset_pack();
                        }
                    }
                    SimLogicSubTab::Graph => self.show_graph(ui),
                }
            }
            Tab::BottomPanel => self.show_files_console(ui),
        }
    }
}

impl ArcoTabs<'_> {
    fn show_hierarchy(&mut self, ui: &mut egui::Ui) {
        // 1. Fila compacta de creación (siempre visible arriba)
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 4.0;
            ui.menu_button("+ Primitiva", |ui| {
                for &kind in PRIMITIVES {
                    if ui.button(primitive_label(kind)).clicked() {
                        self.app.add_primitive(kind);
                        ui.close_menu();
                    }
                }
            });
            ui.menu_button("+ Prefab", |ui| {
                for &pf in PrefabKind::ALL {
                    if ui.button(pf.label()).clicked() {
                        self.app.add_prefab(pf);
                        ui.close_menu();
                    }
                }
                if !self.app.custom_prefabs.is_empty() {
                    ui.separator();
                    ui.label(RichText::new("Mis Prefabs").weak().size(10.5));
                    let list = self.app.custom_prefabs.clone();
                    for pf in list {
                        if ui.button(pf.name.clone()).clicked() {
                            let t = self.app.viewport.camera.target;
                            self.app.instantiate_user_prefab(&pf, [t.x as f64, 0.0, t.z as f64]);
                            ui.close_menu();
                        }
                    }
                }
            });
            ui.menu_button("+ Entidad", |ui| {
                for &ek in ENTITY_KINDS {
                    if ui.button(entity_label(ek)).clicked() {
                        self.app.add_entity(ek);
                        ui.close_menu();
                    }
                }
            });
        });

        ui.add_space(4.0);

        // 2. Buscador enmarcado con icono de lupa y botón de limpiar
        egui::Frame::NONE
            .fill(theme::BG_DEEP)
            .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
            .corner_radius(4.0)
            .inner_margin(egui::Margin::symmetric(6, 4))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 5.0;
                    let (sr, _) = ui.allocate_exact_size(egui::vec2(13.0, 13.0), egui::Sense::hover());
                    paint_icon(ui.painter(), sr, Icon::Search, theme::TEXT_DIM);
                    let show_clear = !self.app.filter.is_empty();
                    let edit_w = (ui.available_width() - if show_clear { 18.0 } else { 0.0 }).max(40.0);
                    ui.add_sized(
                        egui::vec2(edit_w, 16.0),
                        egui::TextEdit::singleline(&mut self.app.filter)
                            .frame(false)
                            .hint_text("Filtrar escena..."),
                    );
                    if show_clear && ui.small_button("×").on_hover_text("Limpiar filtro").clicked() {
                        self.app.filter.clear();
                    }
                });
            });

        ui.add_space(4.0);

        // 3. Marcadores rápidos Inicio / Meta en bandeja segmentada
        let marker_btn = |ui: &mut egui::Ui, label: &str, dot_col: Color32, active: bool, w: f32| {
            let (rect, resp) = ui.allocate_exact_size(egui::vec2(w, 22.0), egui::Sense::click());
            let bg = if active {
                theme::ACCENT_SOFT
            } else if resp.hovered() {
                theme::CONTROL_HOVER
            } else {
                Color32::TRANSPARENT
            };
            let border = if active {
                theme::ACCENT_BORDER
            } else if resp.hovered() {
                theme::BORDER_STRONG
            } else {
                Color32::TRANSPARENT
            };
            if bg != Color32::TRANSPARENT {
                ui.painter().rect_filled(rect, egui::CornerRadius::same(3), bg);
            }
            if border != Color32::TRANSPARENT {
                ui.painter().rect_stroke(
                    rect,
                    egui::CornerRadius::same(3),
                    egui::Stroke::new(1.0_f32, border),
                    egui::StrokeKind::Inside,
                );
            }
            let dot_pos = egui::pos2(rect.left() + 12.0, rect.center().y);
            ui.painter().circle_filled(dot_pos, 3.2, dot_col);
            ui.painter().text(
                egui::pos2(dot_pos.x + 8.0, rect.center().y),
                egui::Align2::LEFT_CENTER,
                label,
                egui::FontId::proportional(11.5),
                if active || resp.hovered() {
                    theme::TEXT_PRIMARY
                } else {
                    theme::TEXT_MUTED
                },
            );
            resp
        };
        egui::Frame::NONE
            .fill(theme::BG_DEEP)
            .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
            .corner_radius(4.0)
            .inner_margin(egui::Margin::same(2))
            .show(ui, |ui| {
                let half_w = ((ui.available_width() - 4.0) * 0.5).max(52.0);
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 4.0;
                    if marker_btn(
                        ui,
                        "Inicio",
                        theme::SUCCESS,
                        self.app.primary == Some(PickTarget::Spawn),
                        half_w,
                    )
                    .on_hover_text("Seleccionar punto de inicio (Spawn)")
                    .clicked()
                    {
                        self.app.select_single(Some(PickTarget::Spawn));
                    }
                    if marker_btn(
                        ui,
                        "Meta",
                        theme::ACCENT,
                        self.app.primary == Some(PickTarget::Goal),
                        half_w,
                    )
                    .on_hover_text("Seleccionar meta (Goal)")
                    .clicked()
                    {
                        self.app.select_single(Some(PickTarget::Goal));
                    }
                });
            });

        ui.add_space(5.0);

        let q = self.app.filter.to_lowercase();
        let footer_h = 34.0;
        let tree_h = (ui.available_height() - footer_h - 24.0).max(110.0);

        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 3.0;
            ui.label(RichText::new("Conjuntos:").size(10.0).color(theme::TEXT_DIM));
            for slot in 0..4 {
                let has = !self.app.selection_sets[slot].is_empty();
                let lbl = format!("S{}", slot + 1);
                let resp = ui
                    .add(egui::Button::new(RichText::new(&lbl).monospace().size(10.0).color(if has { theme::ACCENT_TEXT } else { theme::TEXT_DIM })).small())
                    .on_hover_text("Clic: seleccionar conjunto · Shift+Clic: guardar selección actual");
                if resp.clicked() {
                    if ui.input(|i| i.modifiers.shift) || !has {
                        let mut v: Vec<usize> = self.app.selected_objects.iter().copied().collect();
                        v.sort_unstable();
                        self.app.selection_sets[slot] = v;
                        self.app.log(format!("Conjunto {lbl} guardado ({} obj).", self.app.selection_sets[slot].len()));
                    } else {
                        let valid: Vec<usize> = self.app.selection_sets[slot]
                            .iter()
                            .copied()
                            .filter(|&i| i < self.app.doc.objects.len())
                            .collect();
                        if !valid.is_empty() {
                            self.app.selected_objects = valid.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.sync_rename_buf();
                            self.app.viewport.mark_dirty();
                        }
                    }
                }
            }
        });
        ui.add_space(2.0);

        // 4. Outliner a ancho completo con barra de scroll pegada al borde derecho
        egui::ScrollArea::vertical()
            .id_salt("hierarchy_tree")
            .max_height(tree_h)
            .auto_shrink([false, false])
            .show(ui, |ui| {
                // Primero: grupos de geometría del nivel
                let mut groups: BTreeMap<String, Vec<(usize, String, String, bool, bool)>> =
                    BTreeMap::new();
                for (i, o) in self.app.doc.objects.iter().enumerate() {
                    if !q.is_empty()
                        && !o.name.to_lowercase().contains(&q)
                        && !o.group.to_lowercase().contains(&q)
                    {
                        continue;
                    }
                    let gname = if o.group.is_empty() {
                        "Sin grupo".to_string()
                    } else {
                        o.group.clone()
                    };
                    groups.entry(gname).or_default().push((
                        i,
                        o.name.clone(),
                        o.kind.clone(),
                        o.collider,
                        o.mover.is_some(),
                    ));
                }

                for (gname, rows) in groups {
                    let all_hidden = rows.iter().all(|(_, n, _, _, _)| self.app.hidden.contains(n));
                    let all_locked = rows.iter().all(|(_, n, _, _, _)| self.app.locked.contains(n));
                    let count = rows.len();
                    let header_id = ui.make_persistent_id(format!("grp_{gname}"));
                    let mut state = egui::collapsing_header::CollapsingState::load_with_default_open(
                        ui.ctx(),
                        header_id,
                        true,
                    );

                    let hdr_frame = egui::Frame::NONE
                        .fill(theme::CARD)
                        .corner_radius(3.0)
                        .inner_margin(egui::Margin::symmetric(4, 2))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = 3.0;
                                if tiny_icon_button(
                                    ui,
                                    if state.is_open() { Icon::ChevronDown } else { Icon::ChevronRight },
                                    theme::TEXT_MUTED,
                                    "Expandir / contraer grupo",
                                )
                                .clicked()
                                {
                                    state.toggle(ui);
                                }
                                if ui
                                    .selectable_label(
                                        false,
                                        RichText::new(&gname).strong().color(theme::TEXT_PRIMARY),
                                    )
                                    .on_hover_text("Seleccionar todo el grupo")
                                    .clicked()
                                {
                                    self.app.selected_objects.clear();
                                    for (idx, _, _, _, _) in &rows {
                                        self.app.selected_objects.insert(*idx);
                                    }
                                    self.app.primary = rows.first().map(|(i, _, _, _, _)| PickTarget::Object(*i));
                                    self.app.sync_rename_buf();
                                    self.app.viewport.mark_dirty();
                                }
                                ui.label(
                                    RichText::new(format!("{count}"))
                                        .monospace()
                                        .size(10.5)
                                        .color(theme::TEXT_DIM),
                                );
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    ui.spacing_mut().item_spacing.x = 2.0;
                                    if tiny_icon_button(
                                        ui,
                                        if all_locked { Icon::Lock } else { Icon::Unlock },
                                        if all_locked { theme::ACCENT_TEXT } else { theme::TEXT_DIM },
                                        "Bloquear / desbloquear grupo",
                                    )
                                    .clicked()
                                    {
                                        for (_, n, _, _, _) in &rows {
                                            if all_locked {
                                                self.app.locked.remove(n);
                                            } else {
                                                self.app.locked.insert(n.clone());
                                            }
                                        }
                                    }
                                    if tiny_icon_button(
                                        ui,
                                        if all_hidden { Icon::EyeOff } else { Icon::Eye },
                                        if all_hidden { theme::TEXT_DIM } else { theme::TEXT_MUTED },
                                        "Mostrar / ocultar grupo",
                                    )
                                    .clicked()
                                    {
                                        for (_, n, _, _, _) in &rows {
                                            if all_hidden {
                                                self.app.hidden.remove(n);
                                            } else {
                                                self.app.hidden.insert(n.clone());
                                            }
                                        }
                                        self.app.viewport.mark_dirty();
                                    }
                                });
                            });
                        });

                    state.show_body_indented(&hdr_frame.response, ui, |ui| {
                        for (idx, name, kind, collider, is_mover) in rows {
                            let is_hidden = self.app.hidden.contains(&name);
                            let is_locked = self.app.locked.contains(&name);
                            let selected = self.app.selected_objects.contains(&idx);
                            let row_resp = egui::Frame::NONE
                                .fill(if selected {
                                    theme::ACCENT_SOFT
                                } else {
                                    Color32::TRANSPARENT
                                })
                                .corner_radius(3.0)
                                .inner_margin(egui::Margin::symmetric(4, 1))
                                .show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.horizontal(|ui| {
                                        ui.spacing_mut().item_spacing.x = 4.0;
                                        let icon_col = if selected {
                                            theme::ACCENT_TEXT
                                        } else if is_hidden {
                                            theme::TEXT_DIM
                                        } else if is_mover {
                                            theme::INFO
                                        } else {
                                            theme::TEXT_MUTED
                                        };
                                        let (ir, _) = ui.allocate_exact_size(egui::vec2(13.0, 13.0), egui::Sense::hover());
                                        paint_icon(ui.painter(), ir, primitive_icon(&kind), icon_col);
                                        let has_parent = parent_of(&self.app.doc, &name).is_some();
                                        let has_mesh = self.app.doc.studio.mesh_bindings.contains_key(&name);
                                        let has_prefab = self.app.doc.studio.prefab_links.contains_key(&name);
                                        let mut disp = if has_parent { format!("└─ {name}") } else { name.clone() };
                                        if has_mesh {
                                            disp.push_str(" [3D]");
                                        }
                                        if has_prefab {
                                            disp.push_str(" [P]");
                                        }
                                        let mut text = RichText::new(disp);
                                        if is_hidden {
                                            text = text.color(theme::TEXT_DIM);
                                        } else if selected {
                                            text = text.color(theme::TEXT_PRIMARY).strong();
                                        } else if is_mover {
                                            text = text.color(theme::INFO);
                                        } else if !collider {
                                            text = text.color(theme::TEXT_MUTED);
                                        }
                                        if ui.selectable_label(selected, text).clicked() {
                                            if ui.input(|i| i.modifiers.shift) {
                                                self.app.toggle_object_selection(idx);
                                            } else {
                                                self.app.select_single(Some(PickTarget::Object(idx)));
                                            }
                                        }
                                        if is_mover {
                                            let (mr, _) = ui.allocate_exact_size(egui::vec2(11.0, 11.0), egui::Sense::hover());
                                            paint_icon(ui.painter(), mr, Icon::Mover, theme::INFO);
                                        }
                                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                            ui.spacing_mut().item_spacing.x = 2.0;
                                            if tiny_icon_button(
                                                ui,
                                                if is_locked { Icon::Lock } else { Icon::Unlock },
                                                if is_locked { theme::ACCENT_TEXT } else { theme::TEXT_DIM },
                                                "Bloquear / desbloquear objeto",
                                            )
                                            .clicked()
                                            {
                                                if is_locked {
                                                    self.app.locked.remove(&name);
                                                } else {
                                                    self.app.locked.insert(name.clone());
                                                }
                                            }
                                            if tiny_icon_button(
                                                ui,
                                                if is_hidden { Icon::EyeOff } else { Icon::Eye },
                                                if is_hidden { theme::TEXT_DIM } else { theme::TEXT_MUTED },
                                                "Mostrar / ocultar objeto",
                                            )
                                            .clicked()
                                            {
                                                if is_hidden {
                                                    self.app.hidden.remove(&name);
                                                } else {
                                                    self.app.hidden.insert(name.clone());
                                                }
                                                self.app.viewport.mark_dirty();
                                            }
                                        });
                                    });
                                });
                            if selected {
                                let bar = egui::Rect::from_min_max(
                                    row_resp.response.rect.left_top(),
                                    egui::pos2(row_resp.response.rect.left() + 2.0, row_resp.response.rect.bottom()),
                                );
                                ui.painter().rect_filled(bar, 1.0, theme::ACCENT);
                            }
                        }
                    });
                    ui.add_space(4.0);
                }

                // Después: sección de Entidades (monedas, checkpoints, portales)
                if !self.app.doc.entities.is_empty() {
                    let ents: Vec<(usize, String, String)> = self
                        .app
                        .doc
                        .entities
                        .iter()
                        .enumerate()
                        .filter(|(_, e)| q.is_empty() || e.name.to_lowercase().contains(&q))
                        .map(|(i, e)| (i, e.name.clone(), e.kind.clone()))
                        .collect();
                    if !ents.is_empty() {
                        let ent_id = ui.make_persistent_id("grp_entities_section");
                        let mut state = egui::collapsing_header::CollapsingState::load_with_default_open(
                            ui.ctx(),
                            ent_id,
                            true,
                        );
                        let ent_hdr = egui::Frame::NONE
                            .fill(theme::CARD)
                            .corner_radius(3.0)
                            .inner_margin(egui::Margin::symmetric(4, 2))
                            .show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal(|ui| {
                                    ui.spacing_mut().item_spacing.x = 3.0;
                                    if tiny_icon_button(
                                        ui,
                                        if state.is_open() { Icon::ChevronDown } else { Icon::ChevronRight },
                                        theme::TEXT_MUTED,
                                        "Expandir / contraer entidades",
                                    )
                                    .clicked()
                                    {
                                        state.toggle(ui);
                                    }
                                    ui.label(RichText::new("Entidades").strong().color(theme::TEXT_PRIMARY));
                                    ui.label(
                                        RichText::new(format!("{}", ents.len()))
                                            .monospace()
                                            .size(10.5)
                                            .color(theme::TEXT_DIM),
                                    );
                                });
                            });
                        state.show_body_indented(&ent_hdr.response, ui, |ui| {
                            for (ei, name, kind) in ents {
                                let (col, badge) = match kind.as_str() {
                                    "coin" => (theme::ACCENT_TEXT, "Moneda"),
                                    "checkpoint" => (theme::INFO, "CP"),
                                    _ => (theme::PORTAL, "Portal"),
                                };
                                let sel = self.app.primary == Some(PickTarget::Entity(ei));
                                let row_resp = egui::Frame::NONE
                                    .fill(if sel { theme::ACCENT_SOFT } else { Color32::TRANSPARENT })
                                    .corner_radius(3.0)
                                    .inner_margin(egui::Margin::symmetric(4, 1))
                                    .show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.horizontal(|ui| {
                                            ui.spacing_mut().item_spacing.x = 4.0;
                                            let (ir, _) = ui.allocate_exact_size(egui::vec2(13.0, 13.0), egui::Sense::hover());
                                            paint_icon(ui.painter(), ir, entity_icon(&kind), col);
                                            if ui.selectable_label(sel, RichText::new(&name).color(col)).clicked() {
                                                self.app.select_single(Some(PickTarget::Entity(ei)));
                                            }
                                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                                ui.label(RichText::new(badge).size(10.0).color(theme::TEXT_DIM));
                                            });
                                        });
                                    });
                                if sel {
                                    let bar = egui::Rect::from_min_max(
                                        row_resp.response.rect.left_top(),
                                        egui::pos2(row_resp.response.rect.left() + 2.0, row_resp.response.rect.bottom()),
                                    );
                                    ui.painter().rect_filled(bar, 1.0, theme::ACCENT);
                                }
                            }
                        });
                    }
                }
            });

        // 5. Pie de panel compacto para acciones sobre la selección
        ui.add_space(3.0);
        ui.separator();
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 4.0;
            if ui.small_button("Duplicar").clicked() {
                self.app.duplicate_selected();
            }
            if ui.small_button("Borrar").clicked() {
                self.app.delete_selected();
            }
            let hidden_count = self.app.hidden.len();
            let show_lbl = if hidden_count > 0 {
                format!("Mostrar ({hidden_count})")
            } else {
                "Mostrar".to_string()
            };
            let show_btn = if hidden_count > 0 {
                egui::Button::new(RichText::new(show_lbl).color(theme::ACCENT_TEXT).size(11.5))
            } else {
                egui::Button::new(RichText::new(show_lbl).size(11.5))
            };
            if ui.add(show_btn).on_hover_text("Mostrar todos los objetos ocultos").clicked() {
                self.app.hidden.clear();
                self.app.isolate_saved_hidden = None;
                self.app.viewport.mark_dirty();
            }
        });
    }

    fn show_viewport(&mut self, ui: &mut egui::Ui) {
        let out = self.app.viewport.show(
            ui,
            &self.app.doc,
            self.app.primary,
            &self.app.selected_objects,
            &self.app.hidden,
            &self.app.locked,
            self.allow_hotkeys,
        );
        if let Some(hact) = out.hud_action {
            self.app.handle_hud_action(hact, ui.ctx());
        }
        if let Some(action) = out.action {
            match action {
                ViewportAction::SelectSingle(target) => self.app.select_single(target),
                ViewportAction::ToggleObject(idx) => self.app.toggle_object_selection(idx),
                ViewportAction::SelectBox(hits, additive) => {
                    if !additive {
                        self.app.selected_objects.clear();
                    }
                    for i in hits {
                        self.app.selected_objects.insert(i);
                    }
                    self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                    self.app.sync_rename_buf();
                    self.app.viewport.mark_dirty();
                }
                ViewportAction::StampAt(pos) => {
                    if let Some(kb_id) = self.app.active_stamp_kitbash.clone() {
                        self.app.history.snapshot(format!("Estampar {kb_id}"), &self.app.doc);
                        let (objs, ents) = instantiate_kitbash(&mut self.app.doc, &kb_id, pos);
                        if !objs.is_empty() {
                            self.app.selected_objects = objs.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                        } else if let Some(&ei) = ents.first() {
                            self.app.select_single(Some(PickTarget::Entity(ei)));
                        }
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    } else {
                        let kind = self.app.stamp_kind.clone();
                        self.app.add_primitive_at(&kind, pos);
                    }
                }
                ViewportAction::SculptAt(hit) => {
                    if !self.app.viewport.sculpt.stroke_snapshotted {
                        self.app.history.snapshot("Esculpir terreno", &self.app.doc);
                        self.app.viewport.sculpt.stroke_snapshotted = true;
                    }
                    if apply_sculpt_brush(&mut self.app.doc, &self.app.viewport.sculpt, hit) > 0 {
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
                ViewportAction::VoxelPlace(cell) => {
                    self.app.history.snapshot("Colocar bloques voxel", &self.app.doc);
                    let created = apply_voxel_place(&mut self.app.doc, cell, &self.app.viewport.voxel);
                    if !created.is_empty() {
                        let mut all_c = created.clone();
                        let sym = expand_with_symmetry(&mut self.app.doc, &created, self.app.viewport.symmetry);
                        all_c.extend(sym);
                        self.app.selected_objects = all_c.into_iter().collect();
                        self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
                ViewportAction::VoxelErase(idx) => {
                    if idx < self.app.doc.objects.len() {
                        self.app.history.snapshot("Borrar bloque voxel", &self.app.doc);
                        self.app.select_single(Some(PickTarget::Object(idx)));
                        self.app.delete_selected();
                    }
                }
                ViewportAction::ContextRequest(pos, hit) => {
                    self.app.ctx_menu = Some((pos, hit));
                }
                ViewportAction::PaintMaterial(idx) => {
                    if !self.app.viewport.brush.stroke_snapshotted {
                        self.app.history.snapshot("Pintar material", &self.app.doc);
                        self.app.viewport.brush.stroke_snapshotted = true;
                    }
                    let slot = self.app.viewport.brush.material_slot.min(self.app.doc.materials.len().saturating_sub(1));
                    if let Some(o) = self.app.doc.objects.get_mut(idx) {
                        if o.material != Some(slot) {
                            o.material = Some(slot);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                    }
                }
                ViewportAction::EyedropMaterial(idx) => {
                    if let Some(o) = self.app.doc.objects.get(idx) {
                        self.app.viewport.brush.material_slot = o.effective_material();
                        self.app.log(format!("Cuentagotas → material {}.", o.effective_material()));
                    }
                }
                ViewportAction::PaintSurface(idx) => {
                    if !self.app.viewport.brush.stroke_snapshotted {
                        self.app.history.snapshot("Pintar física", &self.app.doc);
                        self.app.viewport.brush.stroke_snapshotted = true;
                    }
                    let sid = self.app.viewport.brush.surface_id;
                    let param = self.app.viewport.brush.surface_param;
                    if let Some(o) = self.app.doc.objects.get_mut(idx) {
                        if o.collider && (o.surface != sid || o.surface_param != param) {
                            o.surface = sid;
                            o.surface_param = param;
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                    }
                }
                ViewportAction::ScatterAt(hit) => {
                    if !self.app.viewport.brush.stroke_snapshotted {
                        self.app.history.snapshot("Dispersar pincel", &self.app.doc);
                        self.app.viewport.brush.stroke_snapshotted = true;
                    }
                    if self.app.viewport.brush.scatter_at(&mut self.app.doc, hit) > 0 {
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
                ViewportAction::TerrainSculptAt(hit) => {
                    if let Some(hm) = &mut self.app.doc.studio.heightmap {
                        hm.apply_brush(
                            hit,
                            self.app.viewport.terrain_brush,
                            self.app.viewport.terrain_brush_radius,
                            self.app.viewport.terrain_brush_strength,
                            self.app.viewport.terrain_flatten_y,
                        );
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
                ViewportAction::MeshEditPick(ro, rd, shift) => {
                    if let Some(tname) = self.app.viewport.mesh_edit.target_object.clone() {
                        if let Some(obj) = self.app.doc.objects.iter().find(|o| o.name == tname) {
                            let xf = crate::mesh::object_model_matrix(obj);
                            let sz = glam::Vec3::new(obj.size[0] as f32, obj.size[1] as f32, obj.size[2] as f32);
                            if let Some(em) = self.app.doc.studio.editable_meshes.get(&tname) {
                                match self.app.viewport.mesh_edit.mode {
                                    MeshEditMode::Face => {
                                        if let Some(fi) = em.pick_face(sz, xf, ro, rd) {
                                            if !shift {
                                                self.app.viewport.mesh_edit.selected_faces.clear();
                                            }
                                            if !self.app.viewport.mesh_edit.selected_faces.insert(fi) && shift {
                                                self.app.viewport.mesh_edit.selected_faces.remove(&fi);
                                            }
                                            self.app.viewport.mark_dirty();
                                        }
                                    }
                                    MeshEditMode::Vertex => {
                                        if let Some(vi) = em.pick_vertex(sz, xf, ro, rd) {
                                            if !shift {
                                                self.app.viewport.mesh_edit.selected_verts.clear();
                                            }
                                            if !self.app.viewport.mesh_edit.selected_verts.insert(vi) && shift {
                                                self.app.viewport.mesh_edit.selected_verts.remove(&vi);
                                            }
                                            self.app.viewport.mark_dirty();
                                        }
                                    }
                                    MeshEditMode::Edge => {
                                        if let Some(fi) = em.pick_face(sz, xf, ro, rd) {
                                            if !shift {
                                                self.app.viewport.mesh_edit.selected_edges.clear();
                                            }
                                            if let Some(f) = em.faces.get(fi) {
                                                for k in 0..f.len() {
                                                    let a = f[k] as usize;
                                                    let b = f[(k + 1) % f.len()] as usize;
                                                    self.app.viewport.mesh_edit.selected_edges.insert((a.min(b), a.max(b)));
                                                }
                                            }
                                            self.app.viewport.mark_dirty();
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                ViewportAction::CaptureRequested => {
                    self.app.capture_screenshot();
                }
            }
        }
        if out.drag_started {
            self.app.history.snapshot("Transformar con gizmo", &self.app.doc);
        }
        if !out.objects_transformed.is_empty() {
            let skip: HashSet<usize> = out.objects_transformed.iter().map(|&(i, _, _, _)| i).collect();
            for (idx, center, rot_deg, size) in out.objects_transformed {
                let prev = self.app.doc.objects.get(idx).map(|o| (o.center, o.rotation, o.size));
                if let Some(obj) = self.app.doc.objects.get_mut(idx) {
                    obj.center = center;
                    obj.rotation = rot_deg;
                    obj.size = size;
                }
                if let Some((oc, or, os)) = prev {
                    propagate_parent_delta(&mut self.app.doc, idx, oc, or, os, &skip);
                }
            }
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }
        if let Some((target, center)) = out.marker_transformed {
            match target {
                PickTarget::Spawn => self.app.doc.gameplay.spawn = center,
                PickTarget::Goal => self.app.doc.gameplay.goal = center,
                PickTarget::Entity(i) => {
                    if let Some(e) = self.app.doc.entities.get_mut(i) {
                        e.position = center;
                    }
                }
                PickTarget::EntityTarget(i) => {
                    if let Some(e) = self.app.doc.entities.get_mut(i) {
                        e.target = center;
                    }
                }
                PickTarget::Object(_) => {}
            }
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }
    }

    fn show_inspector(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("inspector_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
            if self.app.selected_objects.len() >= 2 {
                self.show_batch_inspector(ui);
                return;
            }
            match self.app.primary {
                Some(PickTarget::Object(idx)) if idx < self.app.doc.objects.len() => {
                    self.show_object_inspector(ui, idx);
                }
                Some(PickTarget::Entity(ei)) | Some(PickTarget::EntityTarget(ei))
                    if ei < self.app.doc.entities.len() =>
                {
                    self.show_entity_inspector(ui, ei);
                }
                Some(PickTarget::Spawn) => {
                    ui.heading(RichText::new("Inicio (Spawn)").color(theme::SUCCESS));
                    self.show_gameplay_editor(ui);
                }
                Some(PickTarget::Goal) => {
                    ui.heading(RichText::new("Meta (Goal)").color(theme::ACCENT_TEXT));
                    self.show_gameplay_editor(ui);
                }
                _ => {
                    ui.heading("Escena");
                    ui.label("Selecciona uno o varios objetos (Shift+clic o caja), Inicio, Meta o una Entidad.");
                    self.show_gameplay_editor(ui);
                }
            }
        });
    }

    fn show_batch_inspector(&mut self, ui: &mut egui::Ui) {
        let count = self.app.selected_objects.len();
        let mut indices: Vec<usize> = self.app.selected_objects.iter().copied().collect();
        indices.sort_unstable();
        ui.heading(RichText::new(format!("Multiselección ({count})")).color(theme::ACCENT_TEXT));
        ui.add_space(4.0);

        theme::section_card(ui, "Grupo y Material", |ui| {
            ui.label(RichText::new("Asignar grupo:").size(11.5).color(theme::TEXT_MUTED));
            ui.horizontal(|ui| {
                ui.text_edit_singleline(&mut self.app.batch_group_buf);
                if ui.small_button("Aplicar").clicked() {
                    let g = self.app.batch_group_buf.trim().replace('/', "_");
                    self.app.history.snapshot("Asignar grupo en lote", &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.group = g.clone();
                        }
                    }
                    self.app.dirty = true;
                }
            });

            ui.label(RichText::new("Asignar material:").size(11.5).color(theme::TEXT_MUTED));
            ui.horizontal(|ui| {
                let cur = self.app.batch_mat_idx.min(self.app.doc.materials.len().saturating_sub(1));
                egui::ComboBox::from_id_salt("batch_mat")
                    .selected_text(format!("{cur}: {}", self.app.doc.materials[cur].name))
                    .show_ui(ui, |ui| {
                        for (mi, mat) in self.app.doc.materials.iter().enumerate() {
                            ui.selectable_value(&mut self.app.batch_mat_idx, mi, format!("{mi}: {}", mat.name));
                        }
                    });
                if ui.small_button("Aplicar").clicked() {
                    self.app.history.snapshot("Asignar material en lote", &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.material = Some(cur);
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            });
        });

        theme::section_card(ui, "Alinear y Distribuir", |ui| {
        for (axis, lbl) in [(0usize, "X"), (1, "Y"), (2, "Z")] {
            ui.horizontal(|ui| {
                ui.label(format!("{lbl}:"));
                if ui.small_button("Min").clicked() {
                    let target = indices.iter().filter_map(|&i| self.app.doc.objects.get(i).map(|o| o.center[axis] - o.size[axis] * 0.5)).fold(f64::INFINITY, f64::min);
                    self.app.history.snapshot(format!("Alinear Min {lbl}"), &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.center[axis] = target + o.size[axis] * 0.5;
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
                if ui.small_button("Centro").clicked() {
                    let sum: f64 = indices.iter().filter_map(|&i| self.app.doc.objects.get(i).map(|o| o.center[axis])).sum();
                    let avg = sum / indices.len().max(1) as f64;
                    self.app.history.snapshot(format!("Alinear Centro {lbl}"), &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.center[axis] = avg;
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
                if ui.small_button("Max").clicked() {
                    let target = indices.iter().filter_map(|&i| self.app.doc.objects.get(i).map(|o| o.center[axis] + o.size[axis] * 0.5)).fold(f64::NEG_INFINITY, f64::max);
                    self.app.history.snapshot(format!("Alinear Max {lbl}"), &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.center[axis] = target - o.size[axis] * 0.5;
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
                if indices.len() >= 3 && ui.small_button("Distribuir").clicked() {
                    let mut sorted = indices.clone();
                    sorted.sort_by(|&a, &b| self.app.doc.objects[a].center[axis].partial_cmp(&self.app.doc.objects[b].center[axis]).unwrap_or(std::cmp::Ordering::Equal));
                    let lo = self.app.doc.objects[*sorted.first().unwrap()].center[axis];
                    let hi = self.app.doc.objects[*sorted.last().unwrap()].center[axis];
                    let n = (sorted.len() - 1) as f64;
                    self.app.history.snapshot(format!("Distribuir {lbl}"), &self.app.doc);
                    for (k, &i) in sorted.iter().enumerate() {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.center[axis] = lo + (hi - lo) * (k as f64 / n);
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            });
        }
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new("Apilar:").size(11.0).color(theme::TEXT_MUTED));
            for (lbl, axis) in [("X", 0usize), ("Y", 1), ("Z", 2)] {
                if ui.small_button(lbl).clicked() {
                    self.app.history.snapshot(format!("Apilar en {lbl}"), &self.app.doc);
                    self.app.doc.stack_along_axis(&indices, axis);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            }
            if ui.small_button("Igualar Rot").clicked() {
                self.app.history.snapshot("Igualar rotación", &self.app.doc);
                self.app.doc.align_rotation_to_first(&indices);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            if ui.small_button("Igualar Tamaño").clicked() {
                self.app.history.snapshot("Igualar tamaño", &self.app.doc);
                self.app.doc.match_size_to_first(&indices);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        });
        ui.horizontal(|ui| {
            ui.label(RichText::new("Círculo R:").size(11.0).color(theme::TEXT_MUTED));
            ui.add(egui::DragValue::new(&mut self.app.batch_ring_radius).speed(0.2).range(1.0..=60.0));
            if ui.small_button("Anillo").clicked() {
                self.app.history.snapshot("Distribuir en círculo", &self.app.doc);
                self.app.doc.arrange_circle(&indices, self.app.batch_ring_radius, true);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        });
        });
        theme::section_card(ui, "Variación y Conversión", |ui| {
            ui.horizontal_wrapped(|ui| {
                if ui.small_button("Aleatorizar (Rot Y / ±15%)").clicked() {
                    self.app.randomize_selection();
                }
                if indices.len() == 2 && ui.small_button("Intercambiar pos").clicked() {
                    let a = indices[0];
                    let b = indices[1];
                    if a < self.app.doc.objects.len() && b < self.app.doc.objects.len() {
                        self.app.history.snapshot("Intercambiar posiciones", &self.app.doc);
                        let ca = self.app.doc.objects[a].center;
                        let cb = self.app.doc.objects[b].center;
                        self.app.doc.objects[a].center = cb;
                        self.app.doc.objects[b].center = ca;
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
            });
            ui.horizontal(|ui| {
                egui::ComboBox::from_id_salt("batch_conv_kind")
                    .width(105.0)
                    .selected_text(primitive_label(&self.app.batch_convert_kind))
                    .show_ui(ui, |ui| {
                        for &k in PRIMITIVES {
                            ui.selectable_value(
                                &mut self.app.batch_convert_kind,
                                k.to_string(),
                                primitive_label(k),
                            );
                        }
                    });
                if ui.small_button("Convertir").clicked() {
                    let target_k = self.app.batch_convert_kind.clone();
                    self.app.history.snapshot("Convertir primitiva en lote", &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.kind = target_k.clone();
                            if target_k == "column" || target_k == "cone" {
                                o.size[2] = o.size[0];
                            }
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            });
        });

        ui.horizontal(|ui| {
            ui.add(egui::TextEdit::singleline(&mut self.app.prefab_name_buf).hint_text("Nombre prefab...").desired_width(120.0));
            if ui.small_button("Guardar Prefab").clicked() {
                self.app.save_selection_as_prefab();
            }
        });

        ui.separator();
        ui.horizontal_wrapped(|ui| {
            if icon_chip(ui, Icon::ArrowDown, "Posar en suelo", false, "Posar selección sobre la superficie").clicked() {
                self.app.drop_selected_to_floor();
            }
            if ui.button("Ajustar a rejilla").clicked() {
                self.app.snap_selected_to_grid();
            }
            if ui.button("Espejo X").clicked() {
                self.app.history.snapshot("Espejo X", &self.app.doc);
                let created = self.app.doc.mirror_objects(&indices, 0);
                self.app.selected_objects = created.into_iter().collect();
                self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            if ui.button("Espejo Z").clicked() {
                self.app.history.snapshot("Espejo Z", &self.app.doc);
                let created = self.app.doc.mirror_objects(&indices, 2);
                self.app.selected_objects = created.into_iter().collect();
                self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            if ui.button("Colisión ON").clicked() {
                self.app.history.snapshot("Colisión ON en lote", &self.app.doc);
                for &i in &indices {
                    if let Some(o) = self.app.doc.objects.get_mut(i) {
                        o.collider = true;
                    }
                }
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            if ui.button("Colisión OFF").clicked() {
                self.app.history.snapshot("Colisión OFF en lote", &self.app.doc);
                for &i in &indices {
                    if let Some(o) = self.app.doc.objects.get_mut(i) {
                        o.collider = false;
                        o.mover = None;
                        o.surface = 0;
                        o.surface_param = 0;
                    }
                }
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        });
        ui.horizontal_wrapped(|ui| {
            if indices.len() == 2 {
                if ui.small_button("Conectar (Puente)").clicked() {
                    let snap = self.app.doc.clone();
                    match connect_two_objects(&mut self.app.doc, indices[0], indices[1], false) {
                        Ok(created) => {
                            self.app.history.snapshot("Conectar con puente", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Puente creado entre 2 objetos.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
                if ui.small_button("Conectar (Escalera)").clicked() {
                    let snap = self.app.doc.clone();
                    match connect_two_objects(&mut self.app.doc, indices[0], indices[1], true) {
                        Ok(created) => {
                            self.app.history.snapshot("Conectar con escalera", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Escalera de conexión creada.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
            }
            if ui.small_button("Fusionar AABB").clicked() {
                let snap = self.app.doc.clone();
                match merge_bounding_box(&mut self.app.doc, &indices) {
                    Ok(merged) => {
                        self.app.history.snapshot("Fusionar AABB", &snap);
                        self.app.select_single(Some(PickTarget::Object(merged)));
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log("Selección fusionada en una sola caja AABB.");
                    }
                    Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                }
            }
            if ui.small_button("Reemplazo Masivo (Ctrl+H)").clicked() {
                self.app.bulk_ops.only_selected = true;
                self.app.bulk_ops.open = true;
            }
            if let Some((mat_id, col, surf, sparam)) = self.app.style_clipboard {
                if ui.small_button("Pegar Estilo").clicked() {
                    self.app.history.snapshot("Pegar estilo en lote", &self.app.doc);
                    for &i in &indices {
                        if let Some(o) = self.app.doc.objects.get_mut(i) {
                            o.material = Some(mat_id);
                            o.collider = col;
                            if col {
                                o.surface = surf;
                                o.surface_param = sparam;
                            } else {
                                o.mover = None;
                                o.surface = 0;
                                o.surface_param = 0;
                            }
                        }
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            }
        });
        ui.separator();
        ui.horizontal(|ui| {
            if ui.button("Duplicar lote").clicked() {
                self.app.duplicate_selected();
            }
            if ui.button("Borrar lote").clicked() {
                self.app.delete_selected();
            }
        });
    }

    fn show_object_inspector(&mut self, ui: &mut egui::Ui, idx: usize) {
        if self.app.rename_target_idx != Some(idx) {
            self.app.sync_rename_buf();
        }
        let mut edited = self.app.doc.objects[idx].clone();
        let mut changed = false;
        let mut drag_start = false;

        ui.horizontal(|ui| {
            ui.text_edit_singleline(&mut self.app.rename_buf);
            if ui.small_button("Renombrar").clicked() {
                let next_name = self.app.rename_buf.clone();
                let snapshot = self.app.doc.clone();
                match self.app.doc.rename_object(idx, next_name) {
                    Ok(()) => {
                        let old_name = edited.name.clone();
                        let new_name = self.app.doc.objects[idx].name.clone();
                        if self.app.hidden.remove(&old_name) {
                            self.app.hidden.insert(new_name.clone());
                        }
                        if self.app.locked.remove(&old_name) {
                            self.app.locked.insert(new_name.clone());
                        }
                        on_object_renamed(&mut self.app.doc, &old_name, &new_name);
                        self.app.history.snapshot("Renombrar objeto", &snapshot);
                        edited = self.app.doc.objects[idx].clone();
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                    Err(e) => self.app.log(format!("ERROR renombrando: {e}")),
                }
            }
        });
        ui.label(RichText::new(format!("Primitiva: {}", primitive_label(&edited.kind))).size(11.0).color(theme::TEXT_MUTED));
        ui.horizontal(|ui| {
            ui.label(RichText::new("Grupo:").color(theme::TEXT_MUTED));
            if ui.text_edit_singleline(&mut edited.group).changed() {
                edited.group = edited.group.replace('/', "_");
                changed = true;
            }
        });
        ui.add_space(4.0);

        theme::section_card(ui, "Transformación", |ui| {
            let (ds, ch) = theme::vec3_rgb(ui, "Posición (m)", &mut edited.center, 0.1, -1e4..=1e4, "");
            drag_start |= ds;
            changed |= ch.is_some();

            let (ds, ch) = theme::vec3_rgb(ui, "Rotación (°)", &mut edited.rotation, 1.0, -36000.0..=36000.0, "°");
            drag_start |= ds;
            changed |= ch.is_some();

            let (ds, ch) = theme::vec3_rgb(ui, "Dimensiones (m)", &mut edited.size, 0.05, 0.05..=500.0, "");
            drag_start |= ds;
            if let Some(k) = ch {
                changed = true;
                if (edited.kind == "column" || edited.kind == "cone") && (k == 0 || k == 2) {
                    let d = edited.size[k];
                    edited.size[0] = d;
                    edited.size[2] = d;
                }
            }

            ui.add_space(4.0);
            ui.horizontal_wrapped(|ui| {
                if icon_chip(ui, Icon::ArrowDown, "Al suelo", false, "Posar sobre el suelo (End)").clicked() {
                    if changed {
                        self.app.doc.objects[idx] = edited.clone();
                        changed = false;
                    }
                    self.app.drop_selected_to_floor();
                    edited = self.app.doc.objects[idx].clone();
                }
                if ui.small_button("Ajustar").clicked() {
                    self.app.snap_selected_to_grid();
                    edited = self.app.doc.objects[idx].clone();
                }
                if ui.small_button("+90° Y").clicked() {
                    drag_start = true;
                    edited.rotation[1] = (edited.rotation[1] + 90.0) % 360.0;
                    changed = true;
                }
                if ui.small_button("Rot 0").clicked() {
                    drag_start = true;
                    edited.rotation = [0.0, 0.0, 0.0];
                    changed = true;
                }
                if ui.small_button("×2").clicked() {
                    drag_start = true;
                    for s in &mut edited.size {
                        *s = (*s * 2.0).min(500.0);
                    }
                    changed = true;
                }
                if ui.small_button("÷2").clicked() {
                    drag_start = true;
                    for s in &mut edited.size {
                        *s = (*s * 0.5).max(0.05);
                    }
                    changed = true;
                }
            });
            ui.horizontal_wrapped(|ui| {
                if ui.small_button("Sel. mismo mat").clicked() {
                    self.app.select_same_material(edited.effective_material());
                }
                if ui.small_button("Sel. misma prim").clicked() {
                    self.app.select_same_kind(&edited.kind.clone());
                }
                if ui.small_button("Centrar XZ").clicked() {
                    drag_start = true;
                    edited.center[0] = 0.0;
                    edited.center[2] = 0.0;
                    changed = true;
                }
                if ui.small_button("Apoyar Y=0").clicked() {
                    drag_start = true;
                    edited.center[1] = edited.size[1] * 0.5;
                    changed = true;
                }
                if ui.small_button("Asentar (Fís)").on_hover_text("Dejar caer con gravedad hasta apoyar sobre el suelo/objeto inferior").clicked() {
                    self.app.history.snapshot("Asentar con gravedad", &self.app.doc);
                    settle_selection_instant(&mut self.app.doc, &[idx]);
                    edited = self.app.doc.objects[idx].clone();
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
                if ui.small_button("Copiar Estilo").clicked() {
                    self.app.style_clipboard = Some((
                        edited.effective_material(),
                        edited.collider,
                        edited.surface,
                        edited.surface_param,
                    ));
                    self.app.log(format!("Estilo copiado de '{}'.", edited.name));
                }
                if let Some((mat_id, col, surf, sparam)) = self.app.style_clipboard {
                    if ui.small_button("Pegar Estilo").clicked() {
                        drag_start = true;
                        edited.material = Some(mat_id);
                        edited.collider = col;
                        edited.surface = if col { surf } else { 0 };
                        edited.surface_param = if col { sparam } else { 0 };
                        if !col {
                            edited.mover = None;
                        }
                        changed = true;
                    }
                }
                if ui.small_button("Aplicar Simetría").clicked() {
                    if self.app.viewport.symmetry != SymmetryMode::Off {
                        self.app.history.snapshot("Aplicar simetría", &self.app.doc);
                        let created = expand_with_symmetry(&mut self.app.doc, &[idx], self.app.viewport.symmetry);
                        self.app.selected_objects = created.into_iter().collect();
                        self.app.selected_objects.insert(idx);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
            });
            ui.add_space(2.0);
            ui.label(RichText::new("Presets de Movimiento").size(11.0).color(theme::TEXT_MUTED));
            ui.horizontal_wrapped(|ui| {
                for &mp in MotionPreset::ALL {
                    if ui.small_button(mp.label()).clicked() {
                        self.app.history.snapshot(format!("Animación {}", mp.label()), &self.app.doc);
                        apply_motion_preset(&mut self.app.doc, &[idx], mp);
                        edited = self.app.doc.objects[idx].clone();
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                }
            });
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 3.0;
                for (lbl, axis, sign) in [
                    ("+X", 0usize, 1.0_f64),
                    ("-X", 0, -1.0),
                    ("+Y", 1, 1.0),
                    ("-Y", 1, -1.0),
                    ("+Z", 2, 1.0),
                    ("-Z", 2, -1.0),
                ] {
                    if ui.small_button(lbl).clicked() {
                        if changed {
                            self.app.doc.objects[idx] = edited.clone();
                            changed = false;
                        }
                        self.app.history.snapshot(format!("Extruir {lbl}"), &self.app.doc);
                        if let Some(ni) = self.app.doc.extrude_adjacent(idx, axis, sign) {
                            self.app.select_single(Some(PickTarget::Object(ni)));
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            return;
                        }
                    }
                }
            });
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 3.0;
                ui.label(RichText::new("Dividir:").size(11.0).color(theme::TEXT_MUTED));
                for (lbl, axis) in [("X", 0usize), ("Y", 1), ("Z", 2)] {
                    if ui.small_button(lbl).clicked() {
                        if changed {
                            self.app.doc.objects[idx] = edited.clone();
                            changed = false;
                        }
                        self.app.history.snapshot(format!("Dividir en {lbl}"), &self.app.doc);
                        if let Some(ni) = self.app.doc.split_object(idx, axis) {
                            self.app.selected_objects.insert(ni);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            return;
                        }
                    }
                }
            });
            ui.horizontal(|ui| {
                ui.add(egui::TextEdit::singleline(&mut self.app.prefab_name_buf).hint_text("Nombre prefab...").desired_width(120.0));
                if ui.small_button("Guardar Prefab").clicked() {
                    self.app.save_selection_as_prefab();
                }
            });
        });

        theme::section_card(ui, "Material PBR", |ui| {
            let cur_mat = edited.effective_material().min(self.app.doc.materials.len().saturating_sub(1));
            let mut chosen_mat = cur_mat;
            egui::ComboBox::from_label("Slot")
                .selected_text(format!("{cur_mat}: {}", self.app.doc.materials[cur_mat].name))
                .show_ui(ui, |ui| {
                    for (mi, mat) in self.app.doc.materials.iter().enumerate() {
                        ui.selectable_value(&mut chosen_mat, mi, format!("{mi}: {}", mat.name));
                    }
                });
            if chosen_mat != cur_mat {
                drag_start = true;
                edited.material = Some(chosen_mat);
                changed = true;
            }
        });

        theme::section_card(ui, "Física y superficie", |ui| {
            let prev_col = edited.collider;
            if ui.checkbox(&mut edited.collider, "Tiene colisión").changed() {
                drag_start = true;
                changed = true;
                if !edited.collider {
                    edited.mover = None;
                    edited.surface = 0;
                    edited.surface_param = 0;
                }
            }
            if prev_col && edited.collider {
                egui::ComboBox::from_label("Superficie")
                    .selected_text(surface_name(edited.surface))
                    .show_ui(ui, |ui| {
                        for sid in 0..=5u8 {
                            let col = surface_color(sid);
                            let swatch = Color32::from_rgb(
                                (col[0] * 255.0) as u8,
                                (col[1] * 255.0) as u8,
                                (col[2] * 255.0) as u8,
                            );
                            let lbl = RichText::new(format!("{sid}: {}", surface_name(sid))).color(swatch);
                            if ui.selectable_value(&mut edited.surface, sid, lbl).changed() {
                                drag_start = true;
                                changed = true;
                            }
                        }
                    });
                if edited.surface == 4 || edited.surface == 5 {
                    let lbl = if edited.surface == 4 { "Daño al pisar:" } else { "Impulso vertical:" };
                    ui.horizontal(|ui| {
                        ui.label(lbl);
                        let mut p = edited.surface_param as u32;
                        let r = ui.add(egui::DragValue::new(&mut p).range(0..=65535));
                        drag_start |= r.drag_started();
                        if r.changed() {
                            edited.surface_param = p as u16;
                            changed = true;
                        }
                    });
                }
                let mut is_mover = edited.mover.is_some();
                if ui.checkbox(&mut is_mover, "Pieza móvil (oscilante)").changed() {
                    drag_start = true;
                    edited.mover = if is_mover { Some(MoverSpec::default()) } else { None };
                    changed = true;
                }
                if let Some(mover) = &mut edited.mover {
                    let (ds, ch) = theme::vec3_rgb(ui, "Desplazamiento (m)", &mut mover.offset, 0.1, -200.0..=200.0, "");
                    drag_start |= ds;
                    changed |= ch.is_some();
                    ui.horizontal(|ui| {
                        ui.label("Velocidad (rad/s):");
                        let r = ui.add(egui::DragValue::new(&mut mover.speed).speed(0.05).range(0.0..=25.0));
                        drag_start |= r.drag_started();
                        changed |= r.changed();
                    });
                }
            }
        });

        if drag_start {
            self.app.history.snapshot(format!("Editar {}", edited.name), &self.app.doc);
        }
        if changed {
            let prev = self.app.doc.objects.get(idx).map(|o| (o.center, o.rotation, o.size));
            self.app.doc.objects[idx] = edited;
            if let Some((oc, or, os)) = prev {
                propagate_parent_delta(&mut self.app.doc, idx, oc, or, os, &HashSet::new());
            }
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }

        // Controles de Parenting real y Prefabs vinculados (v5.0)
        if let Some(hact) = show_parenting_controls(ui, &mut self.app.doc, idx) {
            match hact {
                HierarchyExtAction::ParentChanged => {
                    self.app.dirty = true;
                }
                HierarchyExtAction::PropagatePrefab(si) => {
                    match propagate_prefab_from_selection(&mut self.app.doc, si, &self.app.engine_root) {
                        Ok(n) => {
                            self.app.custom_prefabs = list_custom_prefabs(&self.app.engine_root);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Prefab propagado a {n} instancia(s) hermana(s)."));
                        }
                        Err(e) => self.app.log(format!("ERROR propagando prefab: {e}")),
                    }
                }
            }
        }
        // Vínculo opcional a malla 3D externa (.obj / .glb / .gltf)
        if let Some(obj_name) = self.app.doc.objects.get(idx).map(|o| o.name.clone()) {
            let cur_mesh = self.app.doc.studio.mesh_bindings.get(&obj_name).cloned();
            ui.horizontal_wrapped(|ui| {
                if ui.small_button("Asignar malla 3D...").clicked() {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter("Modelos 3D", &["obj", "glb", "gltf"])
                        .pick_file()
                    {
                        let rel = self.app.to_relative_asset_path(&p);
                        self.app.doc.studio.mesh_bindings.insert(
                            obj_name.clone(),
                            MeshBinding { asset_path: rel, normalize: true, flip_uv_v: false },
                        );
                        self.app.refresh_asset_caches();
                        self.app.dirty = true;
                    }
                }
                if let Some(mut mb) = cur_mesh {
                    if ui.checkbox(&mut mb.flip_uv_v, "Invertir V").changed() {
                        self.app.doc.studio.mesh_bindings.insert(obj_name.clone(), mb);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                    }
                    if ui.small_button("Quitar malla").clicked() {
                        self.app.doc.studio.mesh_bindings.remove(&obj_name);
                        self.app.refresh_asset_caches();
                        self.app.dirty = true;
                    }
                }
            });
        }

        theme::section_card(ui, "Arquitectura / CSG", |ui| {
            let is_box = self.app.doc.objects.get(idx).is_some_and(|o| o.kind == "box");
            ui.horizontal_wrapped(|ui| {
                if ui.add_enabled(is_box, egui::Button::new("Ahuecar Sala").small()).clicked() {
                    let snap = self.app.doc.clone();
                    match hollow_room(&mut self.app.doc, idx, 0.3, false) {
                        Ok(created) => {
                            self.app.history.snapshot("Ahuecar sala", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Bloque convertido en sala hueca.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
                if ui.add_enabled(is_box, egui::Button::new("Ahuecar + Puerta").small()).clicked() {
                    let snap = self.app.doc.clone();
                    match hollow_room(&mut self.app.doc, idx, 0.3, true) {
                        Ok(created) => {
                            self.app.history.snapshot("Ahuecar sala con puerta", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Bloque convertido en sala hueca con puerta.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
                if ui.add_enabled(is_box, egui::Button::new("Recortar Puerta").small()).clicked() {
                    let snap = self.app.doc.clone();
                    match carve_opening(&mut self.app.doc, idx, false) {
                        Ok(created) => {
                            self.app.history.snapshot("Recortar puerta", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Vano de puerta recortado.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
                if ui.add_enabled(is_box, egui::Button::new("Recortar Ventana").small()).clicked() {
                    let snap = self.app.doc.clone();
                    match carve_opening(&mut self.app.doc, idx, true) {
                        Ok(created) => {
                            self.app.history.snapshot("Recortar ventana", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Vano de ventana recortado.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
                if ui.small_button("Añadir Barandillas").clicked() {
                    let snap = self.app.doc.clone();
                    match add_railings(&mut self.app.doc, idx, 1.0) {
                        Ok(created) => {
                            self.app.history.snapshot("Añadir barandillas", &snap);
                            self.app.selected_objects = created.into_iter().collect();
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("4 barandillas perimetrales añadidas.");
                        }
                        Err(e) => self.app.log(format!("AVISO CSG: {e}")),
                    }
                }
            });
        });

        theme::section_card(ui, "Herramientas de Modelado", |ui| {
        egui::CollapsingHeader::new("Arrays y Espejo").default_open(false).show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label("Copias:");
                ui.add(egui::DragValue::new(&mut self.app.array_count).range(1..=32));
            });
            ui.horizontal(|ui| {
                for s in &mut self.app.array_step {
                    ui.add(egui::DragValue::new(s).speed(0.1));
                }
            });
            if ui.button("Array lineal").clicked() {
                self.app.history.snapshot("Array lineal", &self.app.doc);
                let created = self.app.doc.linear_array(&[idx], self.app.array_count, self.app.array_step);
                self.app.selected_objects = created.into_iter().collect();
                self.app.selected_objects.insert(idx);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            ui.separator();
            ui.horizontal(|ui| {
                ui.label("N:");
                ui.add(egui::DragValue::new(&mut self.app.radial_count).range(2..=24));
                ui.label("Radio:");
                ui.add(egui::DragValue::new(&mut self.app.radial_radius).speed(0.1).range(0.5..=60.0));
            });
            if ui.button("Array radial").clicked() {
                self.app.history.snapshot("Array radial", &self.app.doc);
                let created = self.app.doc.radial_array(idx, self.app.radial_count, self.app.radial_radius);
                self.app.selected_objects = created.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
            ui.separator();
            ui.horizontal(|ui| {
                if ui.button("Espejo X").clicked() {
                    self.app.history.snapshot("Espejo X", &self.app.doc);
                    let created = self.app.doc.mirror_objects(&[idx], 0);
                    if let Some(&ni) = created.first() {
                        self.app.select_single(Some(PickTarget::Object(ni)));
                    }
                    self.app.dirty = true;
                }
                if ui.button("Espejo Z").clicked() {
                    self.app.history.snapshot("Espejo Z", &self.app.doc);
                    let created = self.app.doc.mirror_objects(&[idx], 2);
                    if let Some(&ni) = created.first() {
                        self.app.select_single(Some(PickTarget::Object(ni)));
                    }
                    self.app.dirty = true;
                }
            });
        });
        });

        ui.horizontal_wrapped(|ui| {
            if ui.button("Enfocar (F)").clicked() {
                let o = &self.app.doc.objects[idx];
                let c = glam::Vec3::new(o.center[0] as f32, o.center[1] as f32, o.center[2] as f32);
                let r = glam::Vec3::new(o.size[0] as f32, o.size[1] as f32, o.size[2] as f32).length() * 0.5;
                self.app.viewport.camera.frame(c, r.max(1.2));
            }
            if ui.button("Aislar (H)").clicked() {
                self.app.toggle_isolate();
            }
            if ui.button("Duplicar").clicked() {
                self.app.duplicate_selected();
            }
            if ui.button("Borrar").clicked() {
                self.app.delete_selected();
            }
        });
    }

    fn show_entity_inspector(&mut self, ui: &mut egui::Ui, ei: usize) {
        let mut ent = self.app.doc.entities[ei].clone();
        let mut changed = false;
        let mut drag_start = false;
        ui.heading(RichText::new(entity_label(&ent.kind)).color(theme::ACCENT_TEXT));
        ui.add_space(4.0);
        theme::section_card(ui, "Entidad", |ui| {
            ui.horizontal(|ui| {
                ui.label("Nombre:");
                changed |= ui.text_edit_singleline(&mut ent.name).changed();
            });
            egui::ComboBox::from_label("Tipo")
                .selected_text(entity_label(&ent.kind))
                .show_ui(ui, |ui| {
                    for &ek in ENTITY_KINDS {
                        if ui.selectable_value(&mut ent.kind, ek.into(), entity_label(ek)).changed() {
                            drag_start = true;
                            changed = true;
                        }
                    }
                });
            let (ds, ch) = theme::vec3_rgb(ui, "Posición (m)", &mut ent.position, 0.1, -1e4..=1e4, "");
            drag_start |= ds;
            changed |= ch.is_some();
            ui.horizontal(|ui| {
                ui.label("Radio:");
                let r = ui.add(egui::DragValue::new(&mut ent.radius).speed(0.05).range(0.2..=20.0).suffix(" m"));
                drag_start |= r.drag_started();
                changed |= r.changed();
            });
            if ent.kind == "teleporter" {
                ui.separator();
                let (ds, ch) = theme::vec3_rgb(ui, "Destino del Portal (m)", &mut ent.target, 0.1, -1e4..=1e4, "");
                drag_start |= ds;
                changed |= ch.is_some();
                if ui.button("Mover destino con gizmo").clicked() {
                    self.app.select_single(Some(PickTarget::EntityTarget(ei)));
                }
            }
        });
        if drag_start {
            self.app.history.snapshot("Editar entidad", &self.app.doc);
        }
        if changed {
            ent.name = ent.name.replace('/', "_");
            self.app.doc.entities[ei] = ent;
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }
        ui.separator();
        if ui.button("Borrar entidad").clicked() {
            self.app.delete_selected();
        }
    }

    fn show_gameplay_editor(&mut self, ui: &mut egui::Ui) {
        let mut changed = false;
        let mut drag_start = false;
        let mut g = self.app.doc.gameplay.clone();

        theme::section_card(ui, "Reglas de Juego", |ui| {
            let (ds, ch) = theme::vec3_rgb(ui, "Posición de Inicio", &mut g.spawn, 0.1, -1e4..=1e4, "");
            drag_start |= ds;
            changed |= ch.is_some();

            let (ds, ch) = theme::vec3_rgb(ui, "Posición de Meta", &mut g.goal, 0.1, -1e4..=1e4, "");
            drag_start |= ds;
            changed |= ch.is_some();

            ui.horizontal(|ui| {
                ui.label("Radio meta:");
                let r = ui.add(egui::DragValue::new(&mut g.goal_radius).speed(0.05).range(0.3..=50.0).suffix(" m"));
                drag_start |= r.drag_started();
                changed |= r.changed();
            });
            ui.separator();
            changed |= ui.checkbox(&mut g.require_all_coins, "Exigir todas las monedas para ganar").changed();
            ui.horizontal(|ui| {
                ui.label("Gravedad:");
                let r = ui.add(egui::DragValue::new(&mut g.gravity).speed(0.2).range(-100.0..=-0.5));
                drag_start |= r.drag_started();
                changed |= r.changed();
            });
            ui.horizontal(|ui| {
                ui.label("Vel. caminar:");
                let r = ui.add(egui::DragValue::new(&mut g.move_speed).speed(0.1).range(0.5..=40.0));
                drag_start |= r.drag_started();
                changed |= r.changed();
            });
            ui.horizontal(|ui| {
                ui.label("Vel. salto:");
                let r = ui.add(egui::DragValue::new(&mut g.jump_speed).speed(0.1).range(0.0..=40.0));
                drag_start |= r.drag_started();
                changed |= r.changed();
            });
        });

        if drag_start {
            self.app.history.snapshot("Editar reglas de juego", &self.app.doc);
        }
        if changed {
            self.app.doc.gameplay = g;
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }
    }

    fn show_environment(&mut self, ui: &mut egui::Ui) {
        theme::section_card(ui, "Hora del día y Presets", |ui| {
            if ui
                .add(
                    egui::Slider::new(&mut self.app.time_of_day, 5.0..=22.0)
                        .text("Hora")
                        .custom_formatter(|v, _| {
                            let h = v.floor() as i32;
                            let m = ((v.fract() * 60.0).round() as i32).min(59);
                            format!("{h:02}:{m:02}")
                        }),
                )
                .changed()
            {
                apply_time_of_day(&mut self.app.doc.environment, self.app.time_of_day);
                self.app.dirty = true;
            }
            ui.horizontal_wrapped(|ui| {
                if ui.button("Mediodía").clicked() {
                    self.app.history.snapshot("Preset Mediodía", &self.app.doc);
                    self.app.doc.environment = EnvironmentConfig::noon();
                    self.app.time_of_day = 13.0;
                    self.app.dirty = true;
                }
                if ui.button("Atardecer dorado").clicked() {
                    self.app.history.snapshot("Preset Atardecer", &self.app.doc);
                    self.app.doc.environment = EnvironmentConfig::sunset();
                    self.app.time_of_day = 18.0;
                    self.app.dirty = true;
                }
                if ui.button("Noche lunar").clicked() {
                    self.app.history.snapshot("Preset Noche lunar", &self.app.doc);
                    self.app.doc.environment = EnvironmentConfig::moonlight();
                    self.app.time_of_day = 21.5;
                    self.app.dirty = true;
                }
                if ui.button("Neblina alpina").clicked() {
                    self.app.history.snapshot("Preset Neblina alpina", &self.app.doc);
                    self.app.doc.environment = EnvironmentConfig::alpine_fog();
                    self.app.time_of_day = 9.5;
                    self.app.dirty = true;
                }
            });
        });

        theme::section_card(ui, "Atmósfera", |ui| {
            let env = &mut self.app.doc.environment;
            let mut changed = false;
            changed |= ui.add(egui::Slider::new(&mut env.sun_azimuth, -180.0..=180.0).text("Azimut sol (°)")).changed();
            changed |= ui.add(egui::Slider::new(&mut env.sun_elevation, 5.0..=89.0).text("Elevación sol (°)")).changed();
            changed |= ui.add(egui::Slider::new(&mut env.sun_intensity, 0.2..=6.0).text("Intensidad sol")).changed();
            ui.horizontal(|ui| {
                ui.label("Color cielo (lineal):");
                changed |= ui.color_edit_button_rgb(&mut env.sky_color).changed();
            });
            changed |= ui.add(egui::Slider::new(&mut env.fog_density, 0.0..=1.0).text("Neblina")).changed();
            if changed {
                self.app.dirty = true;
            }
        });
        theme::section_card(ui, "Clima 3D en Tiempo Real", |ui| {
            let prev = self.app.viewport.weather.kind;
            ui.horizontal_wrapped(|ui| {
                for &wk in WeatherKind::ALL {
                    ui.selectable_value(&mut self.app.viewport.weather.kind, wk, wk.label());
                }
            });
            if prev != self.app.viewport.weather.kind {
                self.app.viewport.mark_dirty();
            }
            if self.app.viewport.weather.kind != WeatherKind::Clear {
                ui.add(egui::Slider::new(&mut self.app.viewport.weather.intensity, 0.1..=1.0).text("Intensidad"));
                ui.add(egui::Slider::new(&mut self.app.viewport.weather.wind_x, -6.0..=6.0).text("Viento X"));
                ui.add(egui::Slider::new(&mut self.app.viewport.weather.wind_z, -6.0..=6.0).text("Viento Z"));
            }
        });
        theme::section_card(ui, "Cielo HDRI Equirectangular (.hdr / .png / .jpg)", |ui| {
            let mut hdri_buf = self.app.doc.studio.hdri_sky_path.clone().unwrap_or_default();
            let mut hchanged = false;
            let root = self.app.resolve_asset_root();
            ui.horizontal(|ui| {
                if ui.add(egui::TextEdit::singleline(&mut hdri_buf).desired_width(145.0).hint_text("texturas/cielo.hdr")).changed() {
                    self.app.doc.studio.hdri_sky_path = (!hdri_buf.trim().is_empty()).then_some(hdri_buf.clone());
                    hchanged = true;
                }
                if ui.small_button("…").clicked() {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter("HDRI / Imagen", &["hdr", "png", "jpg", "jpeg", "bmp", "tga"])
                        .pick_file()
                    {
                        let rel = p
                            .strip_prefix(&root)
                            .map(|r| r.to_string_lossy().replace('\\', "/"))
                            .unwrap_or_else(|_| p.to_string_lossy().to_string());
                        self.app.doc.studio.hdri_sky_path = Some(rel);
                        hchanged = true;
                    }
                }
                if ui.small_button("✕").clicked() {
                    self.app.doc.studio.hdri_sky_path = None;
                    hchanged = true;
                }
            });
            if ui.add(egui::Slider::new(&mut self.app.doc.studio.hdri_exposure, 0.2..=3.5).text("Exposición HDRI")).changed() {
                self.app.viewport.hdri_exposure = self.app.doc.studio.hdri_exposure;
                self.app.dirty = true;
            }
            if hchanged {
                self.app.viewport.invalidate_texture_uploads();
                self.app.refresh_asset_caches();
                self.app.dirty = true;
            }
        });
        theme::section_card(ui, "Post-Proceso GPU y Playtest", |ui| {
            ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.exposure, 0.5..=2.0).text("Exposición"));
            ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.saturation, 0.0..=1.8).text("Saturación"));
            ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.vignette, 0.0..=0.7).text("Viñeta"));
            ui.horizontal(|ui| {
                if ui.small_button("Restablecer Post-FX").clicked() {
                    self.app.viewport.post_fx = PostFxConfig::default();
                }
                ui.checkbox(&mut self.app.viewport.playtest.allow_double_jump, "Doble salto (F5)");
            });
        });
        self.show_gameplay_editor(ui);
    }

    fn show_assistant(&mut self, ui: &mut egui::Ui) {
        let mut run_cmds: Vec<PromptCommand> = Vec::new();
        ui.label(RichText::new("Asistente Local de Construcción").strong().color(theme::ACCENT_TEXT));
        ui.horizontal(|ui| {
            let enter = ui
                .add(
                    egui::TextEdit::singleline(&mut self.app.assistant_input)
                        .desired_width((ui.available_width() - 62.0).max(80.0))
                        .hint_text("Ej: torre 5, puente 12, lluvia, synthwave..."),
                )
                .lost_focus()
                && ui.input(|i| i.key_pressed(egui::Key::Enter));
            if ui.small_button("Ejecutar").clicked() || enter {
                let line = std::mem::take(&mut self.app.assistant_input);
                if !line.trim().is_empty() {
                    self.app.assistant_log.push(format!("> {line}"));
                    run_cmds.push(parse_prompt_line(&line));
                }
            }
        });
        ui.add_space(4.0);
        ui.label(RichText::new("Recetas (1 clic)").size(11.0).color(theme::TEXT_MUTED));
        ui.horizontal_wrapped(|ui| {
            for &(label, script) in QUICK_RECIPES {
                if ui.small_button(label).clicked() {
                    self.app.assistant_script = script.to_string();
                    self.app.assistant_log.push(format!("Receta: {label}"));
                    run_cmds.extend(parse_prompt_script(script));
                }
            }
        });
        ui.add_space(4.0);
        ui.label(RichText::new("Script multilínea").size(11.0).color(theme::TEXT_MUTED));
        ui.add(
            egui::TextEdit::multiline(&mut self.app.assistant_script)
                .desired_rows(4)
                .desired_width(f32::INFINITY),
        );
        if ui.button("Ejecutar Script").clicked() {
            let sc = self.app.assistant_script.clone();
            run_cmds.extend(parse_prompt_script(&sc));
        }
        ui.separator();
        egui::ScrollArea::vertical()
            .id_salt("assistant_log_scroll")
            .stick_to_bottom(true)
            .auto_shrink([false, false])
            .show(ui, |ui| {
                for l in &self.app.assistant_log {
                    ui.label(RichText::new(l).monospace().size(10.5).color(theme::TEXT_PRIMARY));
                }
            });

        for cmd in run_cmds {
            let origin = {
                let t = self.app.viewport.camera.target;
                [(t.x as f64).round(), 0.0, (t.z as f64).round()]
            };
            let msg = match cmd {
                PromptCommand::CreateTower(n) => {
                    self.app.history.snapshot("Asistente: torre", &self.app.doc);
                    let cnt = generate_spiral_tower(&mut self.app.doc, origin, n, 3.6);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    format!("Torre espiral ({n} pisos, {cnt} piezas) creada.")
                }
                PromptCommand::CreateBridge(len) => {
                    self.app.history.snapshot("Asistente: puente", &self.app.doc);
                    let spans = (len / 5.0).round().clamp(2.0, 6.0) as usize;
                    let cnt = generate_aqueduct_bridge(&mut self.app.doc, origin, spans, 4.5);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    format!("Puente acueducto creado ({cnt} piezas).")
                }
                PromptCommand::CreateCoinRow(n) => {
                    self.app.history.snapshot("Asistente: monedas", &self.app.doc);
                    for i in 0..n {
                        self.app.doc.entities.push(GameplayEntity {
                            name: self.app.doc.unique_entity_name("Moneda"),
                            kind: "coin".into(),
                            position: [origin[0], origin[1] + 1.8, origin[2] - (i as f64) * 2.2],
                            radius: 0.85,
                            target: [0.0, 1.8, 0.0],
                        });
                    }
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    format!("{n} moneda(s) colocadas.")
                }
                PromptCommand::CreateForest(n) => {
                    self.app.history.snapshot("Asistente: bosque", &self.app.doc);
                    let placed = crate::world_painter::populate_ecosystem(&mut self.app.doc, crate::world_painter::EcosystemKind::AlpineForest, n, self.app.gen_seed);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    format!("Bosque poblado ({placed} árboles).")
                }
                PromptCommand::SetMood(id) => {
                    self.app.apply_studio_mood(id);
                    format!("Atmósfera '{id}' aplicada.")
                }
                PromptCommand::SetShading(m) => {
                    self.app.execute_palette_action(PaletteAction::SetShading(m));
                    format!("Modo de sombreado #{m} activado.")
                }
                PromptCommand::SetWeather(w) => {
                    self.app.execute_palette_action(PaletteAction::SetWeather(w));
                    "Clima actualizado.".into()
                }
                PromptCommand::SetWater(opt) => {
                    if let Some(lvl) = opt {
                        self.app.viewport.show_water = true;
                        self.app.viewport.water_level = lvl;
                        format!("Agua activada en Y = {lvl:.2}.")
                    } else {
                        self.app.viewport.show_water = false;
                        "Agua desactivada.".into()
                    }
                }
                PromptCommand::GenerateWorld(id) => {
                    self.app.generate_world(id);
                    format!("Mundo '{id}' generado.")
                }
                PromptCommand::AutoLight => {
                    self.app.viewport.light_studio.auto_light_scene(&self.app.doc);
                    self.app.viewport.mark_dirty();
                    "Escena auto-iluminada.".into()
                }
                PromptCommand::AutoBiomes => {
                    self.app.history.snapshot("Asistente: biomas", &self.app.doc);
                    let n = crate::world_painter::auto_paint_biomes(&mut self.app.doc, self.app.viewport.water_level as f64);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    format!("Biomas pintados en {n} bloque(s).")
                }
                PromptCommand::SpawnPhysics(domino) => {
                    self.app.history.snapshot("Asistente: física", &self.app.doc);
                    let c = spawn_physics_stack(&mut self.app.doc, origin, domino);
                    self.app.physics.start_with_selection(&self.app.doc, &c);
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    if domino { "Fila de dominós física lanzada.".into() } else { "Torre física creada.".into() }
                }
                PromptCommand::Explode => {
                    if !self.app.physics.active {
                        self.app.physics.start_dynamic_props(&self.app.doc);
                    }
                    self.app.physics.apply_explosion(&self.app.doc, self.app.viewport.camera.target, 16.0, 20.0);
                    self.app.viewport.mark_dirty();
                    "¡Explosión radial ejecutada!".into()
                }
                PromptCommand::AutoFix => {
                    self.app.run_auto_fix();
                    "Auto-corrección ejecutada.".into()
                }
                PromptCommand::OrbitCamera => {
                    generate_orbit_keyframes(&mut self.app.timeline, self.app.viewport.camera.target, self.app.viewport.camera.distance, self.app.viewport.camera.pitch);
                    self.app.sync_camera_rail();
                    self.app.viewport.mark_dirty();
                    "Órbita 360° generada en Timeline.".into()
                }
                PromptCommand::ClearLogs => {
                    self.app.logs.clear();
                    "Consola limpiada.".into()
                }
                PromptCommand::Help => "Comandos: torre N, puente L, N monedas, bosque N, lluvia/nieve/brasas, noche/tormenta/volcan, synthwave/toon/holo/nvg, pirata/espacio/piramide/ciudad/pagoda, iluminar, biomas, cajas/dominos, explosion, orbita, arreglar.".into(),
                PromptCommand::Unknown(u) => format!("No entendí '{u}'. Escribe 'ayuda'."),
            };
            self.app.assistant_log.push(msg);
            if self.app.assistant_log.len() > 80 {
                self.app.assistant_log.remove(0);
            }
        }
    }

    fn show_library(&mut self, ui: &mut egui::Ui) {
        ui.horizontal_wrapped(|ui| {
            for &cat in KitbashCategory::ALL {
                ui.selectable_value(&mut self.app.lib_category, cat, cat.label());
            }
        });
        ui.add(
            egui::TextEdit::singleline(&mut self.app.lib_filter)
                .desired_width(f32::INFINITY)
                .hint_text("Buscar en biblioteca kitbash..."),
        );
        if let Some(active_id) = self.app.active_stamp_kitbash.clone() {
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("Estampando: {active_id} (Alt+Clic)")).size(11.0).color(theme::ACCENT_TEXT));
                if ui.small_button("Cancelar").clicked() {
                    self.app.active_stamp_kitbash = None;
                }
            });
        }
        ui.separator();

        let q = self.app.lib_filter.trim().to_lowercase();
        let origin = {
            let t = self.app.viewport.camera.target;
            [(t.x as f64).round(), 0.0, (t.z as f64).round()]
        };

        egui::ScrollArea::vertical()
            .id_salt("library_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                for spec in KITBASH_LIBRARY {
                    if self.app.lib_category != KitbashCategory::All && spec.category != self.app.lib_category {
                        continue;
                    }
                    if !q.is_empty()
                        && !spec.name.to_lowercase().contains(&q)
                        && !spec.summary.to_lowercase().contains(&q)
                    {
                        continue;
                    }
                    let is_stamping = self.app.active_stamp_kitbash.as_deref() == Some(spec.id);
                    egui::Frame::NONE
                        .fill(if is_stamping { theme::ACCENT_SOFT } else { theme::CARD })
                        .stroke(egui::Stroke::new(
                            1.0_f32,
                            if is_stamping { theme::ACCENT_BORDER } else { theme::BORDER },
                        ))
                        .corner_radius(4.0)
                        .inner_margin(egui::Margin::same(7))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal(|ui| {
                                let (sw, _) = ui.allocate_exact_size(egui::vec2(6.0, 28.0), egui::Sense::hover());
                                ui.painter().rect_filled(
                                    sw,
                                    2.0,
                                    Color32::from_rgb(spec.accent[0], spec.accent[1], spec.accent[2]),
                                );
                                ui.vertical(|ui| {
                                    ui.label(RichText::new(spec.name).strong().color(theme::TEXT_PRIMARY));
                                    ui.label(RichText::new(spec.summary).size(10.5).color(theme::TEXT_MUTED));
                                });
                            });
                            ui.horizontal(|ui| {
                                if ui.small_button("Añadir").clicked() {
                                    self.app.history.snapshot(format!("Kitbash {}", spec.name), &self.app.doc);
                                    let (objs, ents) = instantiate_kitbash(&mut self.app.doc, spec.id, origin);
                                    if !objs.is_empty() {
                                        self.app.selected_objects = objs.into_iter().collect();
                                        self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                                    } else if let Some(&ei) = ents.first() {
                                        self.app.select_single(Some(PickTarget::Entity(ei)));
                                    }
                                    self.app.dirty = true;
                                    self.app.viewport.mark_dirty();
                                    self.app.log(format!("Kitbash '{}' añadido.", spec.name));
                                }
                                if theme::pill_toggle(ui, "Estampar", is_stamping, "Usar Alt+Clic en el viewport").clicked() {
                                    self.app.active_stamp_kitbash = if is_stamping {
                                        None
                                    } else {
                                        Some(spec.id.to_string())
                                    };
                                }
                            });
                        });
                    ui.add_space(4.0);
                }

                if !self.app.custom_prefabs.is_empty() {
                    ui.separator();
                    ui.label(RichText::new("Mis Prefabs").strong().color(theme::ACCENT_TEXT));
                    let list = self.app.custom_prefabs.clone();
                    for pf in list {
                        ui.horizontal(|ui| {
                            ui.label(&pf.name);
                            if ui.small_button("Instanciar").clicked() {
                                self.app.instantiate_user_prefab(&pf, origin);
                            }
                        });
                    }
                }
            });
    }

    fn show_timeline(&mut self, ui: &mut egui::Ui) {
        let out = show_timeline_ui(ui, &mut self.app.timeline, &self.app.doc);
        if out.add_keyframe_requested {
            let cam = &self.app.viewport.camera;
            self.app.timeline.add_keyframe(CameraKeyframe {
                time: self.app.timeline.time,
                target: cam.target,
                yaw: cam.yaw,
                pitch: cam.pitch,
                distance: cam.distance,
            });
            self.app.sync_camera_rail();
            self.app.viewport.mark_dirty();
            self.app.log(format!("Keyframe de cámara añadido en {:.2}s.", self.app.timeline.time));
        }
        if out.orbit_keyframes_requested {
            generate_orbit_keyframes(
                &mut self.app.timeline,
                self.app.viewport.camera.target,
                self.app.viewport.camera.distance,
                self.app.viewport.camera.pitch,
            );
            self.app.sync_camera_rail();
            self.app.viewport.mark_dirty();
            self.app.log("Órbita 360° generada (5 keyframes).");
        }
        if let Some(cp) = out.cinema_preset_requested {
            apply_cinema_preset(
                &mut self.app.timeline,
                cp,
                &self.app.doc,
                self.app.viewport.camera.target,
                self.app.viewport.camera.distance,
            );
            self.app.sync_camera_rail();
            self.app.viewport.mark_dirty();
            self.app.log(format!("Plano cinemático '{}' generado.", cp.label()));
        }
        if out.export_sequence_requested {
            self.app.export_timeline_sequence_24();
        }
        if out.capture_turntable_requested {
            self.app.capture_turntable_sequence();
        }
        if let Some(idx) = out.select_object {
            self.app.select_single(Some(PickTarget::Object(idx)));
        }
        if out.scrub_changed || self.app.timeline.playing {
            self.app.viewport.sim_time = self.app.timeline.time;
            self.app.viewport.sim_playing = self.app.timeline.playing;
            self.app.viewport.mark_dirty();
            if self.app.timeline.follow_camera_track {
                if let Some((tgt, yaw, pitch, dist)) = self.app.timeline.sample_camera(self.app.timeline.time) {
                    self.app.viewport.camera.target = tgt;
                    self.app.viewport.camera.yaw = yaw;
                    self.app.viewport.camera.pitch = pitch;
                    self.app.viewport.camera.distance = dist;
                }
            }
        }
    }

    fn show_generators(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("generators_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
            theme::section_card(ui, "Esculpido de Terreno 3D", |ui| {
                ui.horizontal(|ui| {
                    ui.label("Malla:");
                    ui.add(egui::DragValue::new(&mut self.app.sculpt_grid_cols).range(4..=18));
                    ui.label("×");
                    ui.add(egui::DragValue::new(&mut self.app.sculpt_grid_rows).range(4..=18));
                    if ui.small_button("Crear terreno").clicked() {
                        let t = self.app.viewport.camera.target;
                        self.app.history.snapshot("Crear malla esculpible", &self.app.doc);
                        let n = create_sculpt_grid(
                            &mut self.app.doc,
                            [(t.x as f64).round(), 0.0, (t.z as f64).round()],
                            self.app.sculpt_grid_cols,
                            self.app.sculpt_grid_rows,
                            2.2,
                            1.6,
                        );
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Malla esculpible creada ({n} bloques)."));
                    }
                });
                ui.horizontal_wrapped(|ui| {
                    for &tool in SculptTool::ALL {
                        if ui.selectable_value(&mut self.app.viewport.sculpt.tool, tool, tool.label()).clicked() {
                            self.app.viewport.sculpt.reset_stroke();
                            if tool != SculptTool::None {
                                self.app.viewport.brush.mode = BrushMode::None;
                                self.app.viewport.spline.active = false;
                            }
                        }
                    }
                });
                if self.app.viewport.sculpt.tool != SculptTool::None {
                    ui.add(egui::Slider::new(&mut self.app.viewport.sculpt.radius, 1.5..=14.0).text("Radio (m)"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.sculpt.strength, 0.1..=1.8).text("Fuerza"));
                    if self.app.viewport.sculpt.tool == SculptTool::Flatten {
                        ui.add(egui::Slider::new(&mut self.app.viewport.sculpt.target_height, 0.4..=16.0).text("Altura obj."));
                    }
                }
            });

            theme::section_card(ui, "Pinceles 3D", |ui| {
            ui.horizontal_wrapped(|ui| {
                for mode in [
                    BrushMode::None,
                    BrushMode::MaterialPaint,
                    BrushMode::SurfacePaint,
                    BrushMode::Scatter,
                ] {
                    if ui.selectable_value(&mut self.app.viewport.brush.mode, mode, mode.label()).clicked() {
                        self.app.viewport.brush.reset_stroke();
                    }
                }
            });
            match self.app.viewport.brush.mode {
                BrushMode::MaterialPaint => {
                    let slot = self.app.viewport.brush.material_slot.min(self.app.doc.materials.len().saturating_sub(1));
                    egui::ComboBox::from_label("Material")
                        .selected_text(format!("{slot}: {}", self.app.doc.materials[slot].name))
                        .show_ui(ui, |ui| {
                            for (mi, mat) in self.app.doc.materials.iter().enumerate() {
                                ui.selectable_value(&mut self.app.viewport.brush.material_slot, mi, format!("{mi}: {}", mat.name));
                            }
                        });
                    ui.label(RichText::new("Alt+clic sobre un objeto copia su material.").size(11.0).color(theme::TEXT_MUTED));
                }
                BrushMode::SurfacePaint => {
                    egui::ComboBox::from_label("Superficie")
                        .selected_text(surface_name(self.app.viewport.brush.surface_id))
                        .show_ui(ui, |ui| {
                            for sid in 0..=5u8 {
                                ui.selectable_value(&mut self.app.viewport.brush.surface_id, sid, format!("{sid}: {}", surface_name(sid)));
                            }
                        });
                    if self.app.viewport.brush.surface_id == 4 || self.app.viewport.brush.surface_id == 5 {
                        let mut p = self.app.viewport.brush.surface_param as u32;
                        if ui.add(egui::DragValue::new(&mut p).range(0..=65535)).changed() {
                            self.app.viewport.brush.surface_param = p as u16;
                        }
                    }
                }
                BrushMode::Scatter => {
                    ui.horizontal_wrapped(|ui| {
                        for &sk in ScatterKind::ALL {
                            ui.selectable_value(&mut self.app.viewport.brush.scatter_kind, sk, sk.label());
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.viewport.brush.scatter_spacing, 0.5..=12.0).text("Espaciado (m)"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.brush.scatter_jitter, 0.0..=0.6).text("Variación escala"));
                }
                BrushMode::None => {
                    ui.label(RichText::new("Activa un pincel para pintar materiales, superficies físicas o dispersar árboles/rocas/monedas.").size(11.0).color(theme::TEXT_MUTED));
                }
            }
            });

            theme::section_card(ui, "Constructor de Caminos (Spline 3D)", |ui| {
                ui.horizontal_wrapped(|ui| {
                    if theme::pill_toggle(
                        ui,
                        if self.app.viewport.spline.active {
                            "Modo Camino ACTIVO (P)"
                        } else {
                            "Activar Camino (P)"
                        },
                        self.app.viewport.spline.active,
                        "Clic en el viewport para colocar puntos de control Catmull-Rom",
                    )
                    .clicked()
                    {
                        self.app.toggle_spline();
                    }
                    ui.label(
                        RichText::new(format!("{} pts", self.app.viewport.spline.points.len()))
                            .monospace()
                            .size(11.0)
                            .color(theme::TEXT_MUTED),
                    );
                });
                ui.horizontal_wrapped(|ui| {
                    for &sm in SplineBuildMode::ALL {
                        ui.selectable_value(&mut self.app.viewport.spline.mode, sm, sm.label());
                    }
                });
                ui.add(egui::Slider::new(&mut self.app.viewport.spline.spacing, 1.0..=6.0).text("Espaciado (m)"));
                ui.add(egui::Slider::new(&mut self.app.viewport.spline.width, 0.5..=6.0).text("Ancho (m)"));
                ui.add(egui::Slider::new(&mut self.app.viewport.spline.height, 0.25..=5.0).text("Alto (m)"));
                if ui.checkbox(&mut self.app.viewport.spline.closed, "Circuito cerrado").changed() {
                    self.app.viewport.mark_dirty();
                }
                ui.horizontal_wrapped(|ui| {
                    if ui.small_button("Deshacer punto").clicked() {
                        self.app.viewport.spline.undo_point();
                        self.app.viewport.mark_dirty();
                    }
                    if ui.small_button("Limpiar").clicked() {
                        self.app.viewport.spline.clear();
                        self.app.viewport.mark_dirty();
                    }
                    let ready = self.app.viewport.spline.points.len() >= 2;
                    if ui.add_enabled(ready, egui::Button::new("Construir en Escena")).clicked() {
                        self.app.history.snapshot("Construir camino spline", &self.app.doc);
                        let n = self.app.viewport.spline.build_into_scene(&mut self.app.doc);
                        self.app.viewport.spline.clear();
                        self.app.viewport.spline.active = false;
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Camino spline construido ({n} piezas/entidades)."));
                    }
                });
            });

            theme::section_card(ui, "Generadores Procedimentales", |ui| {
            ui.horizontal(|ui| {
                ui.label("Semilla:");
                ui.add(egui::DragValue::new(&mut self.app.gen_seed).range(1..=999999));
                if icon_button(ui, Icon::Dice, false, true, "Nueva semilla aleatoria").clicked() {
                    self.app.gen_seed = self.app.gen_seed.wrapping_mul(6364136223846793005).wrapping_add(1) % 99999 + 1;
                }
            });
            let origin = {
                let t = self.app.viewport.camera.target;
                [(t.x as f64).round(), 0.0, (t.z as f64).round()]
            };

            ui.separator();
            ui.label(RichText::new("1. Terreno escalonado").strong());
            ui.horizontal(|ui| {
                ui.label("C:");
                ui.add(egui::DragValue::new(&mut self.app.gen_cols).range(3..=20));
                ui.label("F:");
                ui.add(egui::DragValue::new(&mut self.app.gen_rows).range(3..=20));
                ui.label("Alt:");
                ui.add(egui::DragValue::new(&mut self.app.gen_height).speed(0.2).range(1.0..=14.0));
            });
            if ui.button("Generar Terreno").clicked() {
                self.app.history.snapshot("Generar terreno", &self.app.doc);
                let n = generate_terraced_terrain(&mut self.app.doc, origin, self.app.gen_cols, self.app.gen_rows, 2.5, self.app.gen_height, self.app.gen_seed);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log(format!("Terreno escalonado generado ({n} bloques)."));
            }

            ui.separator();
            ui.label(RichText::new("2. Circuito de Parkour jugable").strong());
            ui.horizontal(|ui| {
                ui.label("Plataformas:");
                ui.add(egui::DragValue::new(&mut self.app.gen_pk_count).range(3..=20));
                ui.add(egui::Slider::new(&mut self.app.gen_pk_diff, 0.1..=1.0).text("Dif."));
            });
            if ui.button("Generar Parkour").clicked() {
                self.app.history.snapshot("Generar parkour", &self.app.doc);
                let n = generate_parkour_course(&mut self.app.doc, origin, self.app.gen_pk_count, self.app.gen_pk_diff, self.app.gen_seed);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log(format!("Parkour generado ({n} piezas/entidades)."));
            }

            ui.separator();
            ui.label(RichText::new("3. Laberinto / Patio murado").strong());
            if ui.button("Generar Laberinto (5×5)").clicked() {
                self.app.history.snapshot("Generar laberinto", &self.app.doc);
                let n = generate_maze_courtyard(&mut self.app.doc, origin, 5, 5, 3.6, self.app.gen_seed);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log(format!("Laberinto generado ({n} piezas/monedas)."));
            }

            ui.separator();
            ui.label(RichText::new("4. Escalera de caracol").strong());
            ui.horizontal(|ui| {
                ui.label("Peldaños:");
                ui.add(egui::DragValue::new(&mut self.app.gen_spiral_steps).range(4..=40));
                ui.label("R:");
                ui.add(egui::DragValue::new(&mut self.app.gen_spiral_radius).speed(0.1).range(1.5..=10.0));
                ui.label("H:");
                ui.add(egui::DragValue::new(&mut self.app.gen_spiral_height).speed(0.2).range(2.0..=28.0));
            });
            if ui.button("Generar Escalera").clicked() {
                self.app.history.snapshot("Generar escalera caracol", &self.app.doc);
                let n = generate_spiral_staircase(&mut self.app.doc, origin, self.app.gen_spiral_steps, self.app.gen_spiral_radius, self.app.gen_spiral_height);
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log(format!("Escalera de caracol generada ({n} piezas)."));
            }
            ui.separator();
            ui.label(RichText::new("Mundos completos (1 clic)").strong());
            ui.horizontal_wrapped(|ui| {
                if ui.button("Ciudadela").clicked() {
                    self.app.generate_world("castle");
                }
                if ui.button("Archipiélago").clicked() {
                    self.app.generate_world("archipelago");
                }
                if ui.button("Cañón").clicked() {
                    self.app.generate_world("canyon");
                }
            });
            ui.separator();
            ui.label(RichText::new("Mega-Mundos Temáticos (reemplaza escena)").strong().color(theme::ACCENT_TEXT));
            ui.horizontal(|ui| {
                ui.label("Escala/Pisos:");
                ui.add(egui::DragValue::new(&mut self.app.gen_mega_count).range(3..=16));
            });
            ui.horizontal_wrapped(|ui| {
                if ui.button("Ciudad Ciberneón").clicked() {
                    self.app.generate_world("cyber_city");
                }
                if ui.button("Mazmorra").clicked() {
                    self.app.generate_world("dungeon");
                }
                if ui.button("Pagoda Imperial").clicked() {
                    self.app.generate_world("pagoda");
                }
                if ui.button("Fortaleza Volcánica").clicked() {
                    self.app.generate_world("volcano_fort");
                }
                if ui.button("Ciudadela Helada").clicked() {
                    self.app.generate_world("ice_citadel");
                }
                if ui.button("Circuito Velocidad").clicked() {
                    self.app.generate_world("racing_circuit");
                }
                if ui.button("Bahía Pirata").clicked() {
                    self.app.generate_world("pirate_cove");
                }
                if ui.button("Estación Espacial").clicked() {
                    self.app.generate_world("space_station");
                }
                if ui.button("Pirámide Antigua").clicked() {
                    self.app.generate_world("pyramid");
                }
                if ui.button("Templo Nubes").clicked() {
                    self.app.generate_world("cloud_temple");
                }
                if ui.button("Lab Sci-Fi").clicked() {
                    self.app.generate_world("scifi_lab");
                }
                if ui.button("Aldea Medieval").clicked() {
                    self.app.generate_world("medieval_village");
                }
            });
            ui.separator();
            ui.label(RichText::new("Arquitecto Paramétrico v2.5").strong().color(theme::ACCENT_TEXT));
            ui.horizontal(|ui| {
                ui.label("Secciones:");
                ui.add(egui::DragValue::new(&mut self.app.arch_param_n).range(2..=10));
                ui.label("Tam/Alt:");
                ui.add(egui::DragValue::new(&mut self.app.arch_param_size).speed(0.25).range(2.8..=12.0));
            });
            ui.horizontal_wrapped(|ui| {
                for (lbl, id) in [
                    ("Acueducto", "aqueduct"),
                    ("Cúpula / Domo", "dome"),
                    ("Túnel", "tunnel"),
                    ("Torre Espiral", "spiral_tower"),
                ] {
                    if ui.small_button(lbl).clicked() {
                        self.app.history.snapshot(format!("Arquitecto {lbl}"), &self.app.doc);
                        let n = match id {
                            "aqueduct" => generate_aqueduct_bridge(&mut self.app.doc, origin, self.app.arch_param_n, self.app.arch_param_size),
                            "dome" => generate_dome(&mut self.app.doc, origin, self.app.arch_param_size, self.app.arch_param_n),
                            "tunnel" => generate_vaulted_tunnel(&mut self.app.doc, origin, self.app.arch_param_n + 2, self.app.arch_param_size.clamp(3.2, 7.5)),
                            _ => generate_spiral_tower(&mut self.app.doc, origin, self.app.arch_param_n, self.app.arch_param_size.clamp(2.8, 7.0)),
                        };
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("{lbl} generado ({n} piezas)."));
                    }
                }
            });
            });
        });
    }

    fn show_lights_fx(&mut self, ui: &mut egui::Ui) {
        if show_render_pro_section(ui, &mut self.app.viewport.post_fx) {
            self.app.dirty = true;
        }
        egui::ScrollArea::vertical()
            .id_salt("lights_fx_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                theme::section_card(ui, "Constructor Voxel 3D (B)", |ui| {
                    let mut v_active = self.app.viewport.voxel.active;
                    if ui.checkbox(&mut v_active, "Activar modo Bloques en viewport").changed() {
                        self.app.viewport.voxel.active = v_active;
                        if v_active {
                            self.app.viewport.sculpt.tool = SculptTool::None;
                            self.app.viewport.brush.mode = BrushMode::None;
                            self.app.viewport.spline.active = false;
                        }
                        self.app.viewport.mark_dirty();
                    }
                    ui.horizontal_wrapped(|ui| {
                        for &vb in VoxelBrush::ALL {
                            if ui.selectable_label(self.app.viewport.voxel.brush == vb, vb.label()).clicked() {
                                self.app.viewport.voxel.brush = vb;
                                self.app.viewport.mark_dirty();
                            }
                        }
                    });
                    ui.horizontal(|ui| {
                        ui.label("Tamaño:");
                        for &sz in &[0.5_f32, 1.0, 2.0] {
                            if ui.selectable_label((self.app.viewport.voxel.size - sz).abs() < 0.05, format!("{sz}m")).clicked() {
                                self.app.viewport.voxel.size = sz;
                            }
                        }
                    });
                    let mat_len = self.app.doc.materials.len();
                    self.app.viewport.voxel.material_idx = self.app.viewport.voxel.material_idx.min(mat_len.saturating_sub(1));
                    egui::ComboBox::from_id_salt("voxel_mat_cb")
                        .selected_text(format!(
                            "Mat {}: {}",
                            self.app.viewport.voxel.material_idx,
                            self.app.doc.materials.get(self.app.viewport.voxel.material_idx).map(|m| m.name.as_str()).unwrap_or("—")
                        ))
                        .show_ui(ui, |ui| {
                            for (i, m) in self.app.doc.materials.iter().enumerate() {
                                ui.selectable_value(&mut self.app.viewport.voxel.material_idx, i, format!("{i}: {}", m.name));
                            }
                        });
                    egui::ComboBox::from_id_salt("voxel_surf_cb")
                        .selected_text(format!("Física: {}", surface_name(self.app.viewport.voxel.surface)))
                        .show_ui(ui, |ui| {
                            for s in 0..=5u8 {
                                ui.selectable_value(&mut self.app.viewport.voxel.surface, s, surface_name(s));
                            }
                        });
                });

                theme::section_card(ui, "Color Grading y Post-FX GPU", |ui| {
                    ui.horizontal_wrapped(|ui| {
                        for &g in ColorGrade::ALL {
                            ui.selectable_value(&mut self.app.viewport.post_fx.grade, g, g.label());
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.bloom_glow, 0.0..=1.5).text("Glow / Bloom"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.ao_strength, 0.0..=1.5).text("AO contacto"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.height_fog, 0.0..=1.0).text("Niebla altura"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.exposure, 0.5..=2.0).text("Exposición"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.saturation, 0.0..=1.8).text("Saturación"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.vignette, 0.0..=0.7).text("Viñeta"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.rim_boost, 0.0..=1.5).text("Rim Light"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.ink_outline, 0.0..=1.0).text("Tinta borde"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.crt_scanlines, 0.0..=1.0).text("Scanlines CRT"));
                    ui.add(egui::Slider::new(&mut self.app.viewport.post_fx.chroma_shift, 0.0..=1.0).text("Aberr. crom."));
                    if ui.small_button("Restablecer Post-FX").clicked() {
                        self.app.viewport.post_fx = PostFxConfig::default();
                    }
                });

                theme::section_card(ui, "Estudio de Luces 3D (máx 8 GPU)", |ui| {
                    let cam_pos = self.app.viewport.camera.target + glam::Vec3::Y * 2.5;
                    ui.horizontal_wrapped(|ui| {
                        if ui.button("Auto-iluminar escena").clicked() {
                            self.app.viewport.light_studio.auto_light_scene(&self.app.doc);
                            self.app.viewport.mark_dirty();
                            self.app.log("Escena auto-iluminada con luces 3D.");
                        }
                        for (lbl, id) in [
                            ("Antorcha", "torch"),
                            ("Cian", "cyan_neon"),
                            ("Magenta", "magenta_neon"),
                            ("Cálida", "warm_lamp"),
                            ("Cristal", "emerald_crystal"),
                            ("Arcoíris", "strobe"),
                        ] {
                            if ui.small_button(lbl).clicked() {
                                self.app.viewport.light_studio.add_preset(id, cam_pos);
                                self.app.viewport.mark_dirty();
                            }
                        }
                    });
                    let mut remove_idx = None;
                    let mut light_changed = false;
                    let sel = self.app.viewport.light_studio.selected.min(self.app.viewport.light_studio.lights.len().saturating_sub(1));
                    self.app.viewport.light_studio.selected = sel;
                    for i in 0..self.app.viewport.light_studio.lights.len() {
                        let l = &mut self.app.viewport.light_studio.lights[i];
                        ui.horizontal(|ui| {
                            light_changed |= ui.checkbox(&mut l.enabled, "").changed();
                            if ui.selectable_label(self.app.viewport.light_studio.selected == i, &l.name).clicked() {
                                self.app.viewport.light_studio.selected = i;
                            }
                            if ui.small_button("×").clicked() {
                                remove_idx = Some(i);
                            }
                        });
                    }
                    if let Some(ri) = remove_idx {
                        self.app.viewport.light_studio.lights.remove(ri);
                        light_changed = true;
                    }
                    if let Some(l) = self.app.viewport.light_studio.lights.get_mut(self.app.viewport.light_studio.selected) {
                        ui.separator();
                        light_changed |= ui.color_edit_button_rgb(&mut l.color).changed();
                        light_changed |= ui.add(egui::Slider::new(&mut l.intensity, 0.2..=8.0).text("Intensidad")).changed();
                        light_changed |= ui.add(egui::Slider::new(&mut l.radius, 2.0..=30.0).text("Radio (m)")).changed();
                        ui.horizontal_wrapped(|ui| {
                            for &a in LightAnim::ALL {
                                light_changed |= ui.selectable_value(&mut l.anim, a, a.label()).changed();
                            }
                        });
                        ui.horizontal(|ui| {
                            light_changed |= ui.add(egui::DragValue::new(&mut l.position[0]).speed(0.2).prefix("X ")).changed();
                            light_changed |= ui.add(egui::DragValue::new(&mut l.position[1]).speed(0.2).prefix("Y ")).changed();
                            light_changed |= ui.add(egui::DragValue::new(&mut l.position[2]).speed(0.2).prefix("Z ")).changed();
                        });
                        if ui.small_button("Mover a foco de cámara").clicked() {
                            l.position = cam_pos.to_array();
                            light_changed = true;
                        }
                    }
                    if light_changed {
                        self.app.viewport.mark_dirty();
                    }
                });
            });
    }

    fn show_terrain_pro(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("terrain_pro_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                theme::section_card(ui, "Generador de Terreno FBM", |ui| {
                    ui.horizontal_wrapped(|ui| {
                        for &st in TerrainStyle::ALL {
                            ui.selectable_value(&mut self.app.terrain_cfg.style, st, st.label());
                        }
                    });
                    ui.horizontal(|ui| {
                        ui.label("C:");
                        ui.add(egui::DragValue::new(&mut self.app.terrain_cfg.cols).range(4..=18));
                        ui.label("F:");
                        ui.add(egui::DragValue::new(&mut self.app.terrain_cfg.rows).range(4..=18));
                        ui.label("Oct:");
                        ui.add(egui::DragValue::new(&mut self.app.terrain_cfg.octaves).range(1..=6));
                    });
                    ui.add(egui::Slider::new(&mut self.app.terrain_cfg.max_height, 2.0..=18.0).text("Altura máx"));
                    ui.add(egui::Slider::new(&mut self.app.terrain_cfg.frequency, 0.08..=0.55).text("Frecuencia"));
                    ui.horizontal(|ui| {
                        ui.label("Semilla:");
                        ui.add(egui::DragValue::new(&mut self.app.terrain_cfg.seed).range(1..=999999));
                        if ui.button("Generar Terreno Pro").clicked() {
                            let t = self.app.viewport.camera.target;
                            self.app.history.snapshot("Generar Terreno Pro FBM", &self.app.doc);
                            let n = generate_fbm_terrain(
                                &mut self.app.doc,
                                [(t.x as f64).round(), 0.0, (t.z as f64).round()],
                                &self.app.terrain_cfg,
                            );
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Terreno FBM generado ({n} bloques)."));
                        }
                    });
                });

                theme::section_card(ui, "Erosión, Ríos y Senderos", |ui| {
                    ui.horizontal_wrapped(|ui| {
                        if ui.button("Erosión Térmica").clicked() {
                            self.app.history.snapshot("Erosión térmica", &self.app.doc);
                            let n = apply_thermal_erosion(&mut self.app.doc, 2);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Erosión suavizada en {n} celdas."));
                        }
                        if ui.button("Excavar Río").clicked() {
                            self.app.history.snapshot("Excavar río", &self.app.doc);
                            let n = carve_river_or_path(&mut self.app.doc, true, 3.2, self.app.viewport.water_level as f64);
                            self.app.viewport.show_water = true;
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Cauce de río excavado ({n} celdas)."));
                        }
                        if ui.button("Trazar Sendero").clicked() {
                            self.app.history.snapshot("Trazar sendero", &self.app.doc);
                            let n = carve_river_or_path(&mut self.app.doc, false, 2.8, self.app.viewport.water_level as f64);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Sendero nivelado entre Inicio y Meta ({n} celdas)."));
                        }
                    });
                });
            });
    }

    fn show_characters(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("characters_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                theme::section_card(ui, "Ensamblador de Personajes y Enemigos", |ui| {
                    ui.horizontal_wrapped(|ui| {
                        for &ck in CharacterKind::ALL {
                            ui.selectable_value(&mut self.app.char_spec.kind, ck, ck.label());
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.char_spec.scale, 0.5..=3.0).text("Escala"));
                    ui.horizontal_wrapped(|ui| {
                        for &pm in PatrolMode::ALL {
                            ui.selectable_value(&mut self.app.char_spec.patrol, pm, pm.label());
                        }
                    });
                    if self.app.char_spec.patrol != PatrolMode::Static {
                        ui.add(egui::Slider::new(&mut self.app.char_spec.patrol_range, 1.0..=10.0).text("Rango"));
                    }
                    let mat_len = self.app.doc.materials.len();
                    self.app.char_spec.primary_mat = self.app.char_spec.primary_mat.min(mat_len.saturating_sub(1));
                    self.app.char_spec.accent_mat = self.app.char_spec.accent_mat.min(mat_len.saturating_sub(1));
                    ui.horizontal(|ui| {
                        ui.label("Base:");
                        egui::ComboBox::from_id_salt("char_p_mat")
                            .selected_text(self.app.doc.materials.get(self.app.char_spec.primary_mat).map(|m| m.name.as_str()).unwrap_or("—"))
                            .width(95.0)
                            .show_ui(ui, |ui| {
                                for (i, m) in self.app.doc.materials.iter().enumerate() {
                                    ui.selectable_value(&mut self.app.char_spec.primary_mat, i, &m.name);
                                }
                            });
                        ui.label("Acento:");
                        egui::ComboBox::from_id_salt("char_a_mat")
                            .selected_text(self.app.doc.materials.get(self.app.char_spec.accent_mat).map(|m| m.name.as_str()).unwrap_or("—"))
                            .width(95.0)
                            .show_ui(ui, |ui| {
                                for (i, m) in self.app.doc.materials.iter().enumerate() {
                                    ui.selectable_value(&mut self.app.char_spec.accent_mat, i, &m.name);
                                }
                            });
                    });
                    if ui.button("Colocar Personaje en Escena").clicked() {
                        let t = self.app.viewport.camera.target;
                        self.app.history.snapshot(format!("Personaje {}", self.app.char_spec.kind.label()), &self.app.doc);
                        let created = spawn_character(
                            &mut self.app.doc,
                            [(t.x as f64).round(), 0.0, (t.z as f64).round()],
                            &self.app.char_spec,
                        );
                        self.app.selected_objects = created.into_iter().collect();
                        self.app.primary = self.app.selected_objects.iter().next().copied().map(PickTarget::Object);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Personaje '{}' añadido.", self.app.char_spec.kind.label()));
                    }
                });
            });
    }

    fn show_physics_sim(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("physics_sim_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                theme::section_card(ui, "Sandbox de Física 3D en Vivo", |ui| {
                    let active = self.app.physics.active;
                    ui.horizontal_wrapped(|ui| {
                        if ui.button(if active { "Reiniciar (Props)" } else { "Simular Props" }).clicked() {
                            self.app.physics.start_dynamic_props(&self.app.doc);
                            self.app.log(format!("Física iniciada ({} cuerpo(s)).", self.app.physics.bodies.len()));
                        }
                        if ui.add_enabled(!self.app.selected_objects.is_empty(), egui::Button::new("Simular Selección")).clicked() {
                            let mut v: Vec<usize> = self.app.selected_objects.iter().copied().collect();
                            v.sort_unstable();
                            self.app.physics.start_with_selection(&self.app.doc, &v);
                        }
                        if active && ui.button(if self.app.physics.paused { "Reanudar" } else { "Pausar" }).clicked() {
                            self.app.physics.paused = !self.app.physics.paused;
                        }
                    });
                    ui.horizontal_wrapped(|ui| {
                        if active && ui.small_button("Guardar poses").clicked() {
                            self.app.physics.stop_keep_positions();
                            self.app.dirty = true;
                            self.app.log("Posiciones físicas fijadas en la escena.");
                        }
                        if self.app.physics.pre_sim_snapshot.is_some() && ui.small_button("Restaurar poses").clicked() {
                            if let Some(snap) = self.app.physics.restore_snapshot() {
                                self.app.doc = snap;
                                self.app.clamp_selection();
                                self.app.viewport.mark_dirty();
                                self.app.log("Escena restaurada antes de la simulación.");
                            }
                        }
                        if active && ui.small_button("Despertar todos").clicked() {
                            self.app.physics.wake_all();
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.physics.gravity, -40.0..=-1.0).text("Gravedad"));
                    ui.add(egui::Slider::new(&mut self.app.physics.restitution, 0.0..=0.9).text("Rebote"));
                    ui.add(egui::Slider::new(&mut self.app.physics.friction, 0.5..=0.99).text("Fricción"));
                    ui.label(
                        RichText::new(format!("Cuerpos activos: {}", self.app.physics.bodies.len()))
                            .monospace()
                            .size(11.0)
                            .color(if active { theme::SUCCESS } else { theme::TEXT_MUTED }),
                    );
                });

                theme::section_card(ui, "Acciones y Destrucción", |ui| {
                    let tgt = self.app.viewport.camera.target;
                    let eye = self.app.viewport.camera.eye();
                    let fwd = (tgt - eye).normalize_or(glam::Vec3::NEG_Z);
                    ui.add(egui::Slider::new(&mut self.app.phys_explosion_strength, 6.0..=40.0).text("Fuerza exp."));
                    ui.horizontal_wrapped(|ui| {
                        if ui.button("¡Explosión en foco!").clicked() {
                            if !self.app.physics.active {
                                self.app.physics.start_dynamic_props(&self.app.doc);
                            }
                            self.app.physics.apply_explosion(&self.app.doc, tgt, 16.0, self.app.phys_explosion_strength);
                            self.app.viewport.mark_dirty();
                            self.app.log("¡Explosión radial aplicada!");
                        }
                        if ui.button("Lanzar Bola").clicked() {
                            self.app.physics.spawn_wrecking_ball(&mut self.app.doc, eye + fwd * 3.0, fwd);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log("Bola de demolición lanzada.");
                        }
                        if ui.small_button("Asentar sel. (1 clic)").clicked() && !self.app.selected_objects.is_empty() {
                            let mut v: Vec<usize> = self.app.selected_objects.iter().copied().collect();
                            v.sort_unstable();
                            self.app.history.snapshot("Asentar selección", &self.app.doc);
                            settle_selection_instant(&mut self.app.doc, &v);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                    });
                    ui.separator();
                    let origin = [(tgt.x as f64).round(), 0.0, (tgt.z as f64).round()];
                    ui.horizontal_wrapped(|ui| {
                        if ui.button("+ Torre de Cajas").clicked() {
                            self.app.history.snapshot("Torre física", &self.app.doc);
                            let c = spawn_physics_stack(&mut self.app.doc, origin, false);
                            self.app.selected_objects = c.into_iter().collect();
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                        if ui.button("+ Fila de Dominós").clicked() {
                            self.app.history.snapshot("Dominós", &self.app.doc);
                            let c = spawn_physics_stack(&mut self.app.doc, origin, true);
                            self.app.selected_objects = c.into_iter().collect();
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                    });
                });
            });
    }

    fn show_world_painter(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_salt("world_painter_scroll")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                theme::section_card(ui, "Director de Atmósfera (6 Moods · 1 clic)", |ui| {
                    let mut pick = None;
                    for mood in STUDIO_MOODS {
                        ui.horizontal(|ui| {
                            let (sw, _) = ui.allocate_exact_size(egui::vec2(6.0, 22.0), egui::Sense::hover());
                            ui.painter().rect_filled(sw, 2.0, Color32::from_rgb(mood.accent[0], mood.accent[1], mood.accent[2]));
                            if ui.button(RichText::new(mood.name).strong()).on_hover_text(mood.summary).clicked() {
                                pick = Some(mood.id);
                            }
                        });
                    }
                    if let Some(id) = pick {
                        self.app.apply_studio_mood(id);
                    }
                });

                theme::section_card(ui, "Estampas de Relieve (Heightmap)", |ui| {
                    ui.horizontal_wrapped(|ui| {
                        for &sh in StampShape::ALL {
                            ui.selectable_value(&mut self.app.wp_stamp_shape, sh, sh.label());
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.wp_stamp_radius, 4.0..=45.0).text("Radio (m)"));
                    ui.add(egui::Slider::new(&mut self.app.wp_stamp_amp, 1.0..=14.0).text("Altura (m)"));
                    if ui.button("Estampar en centro de cámara").clicked() {
                        let t = self.app.viewport.camera.target;
                        let snap = self.app.doc.clone();
                        let n = apply_heightmap_stamp(
                            &mut self.app.doc,
                            self.app.wp_stamp_shape,
                            [t.x as f64, 0.0, t.z as f64],
                            self.app.wp_stamp_radius,
                            self.app.wp_stamp_amp,
                        );
                        if n > 0 {
                            self.app.history.snapshot(format!("Estampa {}", self.app.wp_stamp_shape.label()), &snap);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                        }
                        self.app.log(format!("Estampa '{}' aplicada a {n} bloque(s).", self.app.wp_stamp_shape.label()));
                    }
                });

                theme::section_card(ui, "Biomas y Ecosistemas Automáticos", |ui| {
                    if ui.button("Auto-pintar biomas por altura").on_hover_text("Asigna nieve, granito, pradera y lodo según altura y agua").clicked() {
                        self.app.history.snapshot("Auto-pintar biomas", &self.app.doc);
                        let n = auto_paint_biomes(&mut self.app.doc, self.app.viewport.water_level as f64);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Biomas automáticos aplicados a {n} bloque(s)."));
                    }
                    ui.separator();
                    ui.horizontal_wrapped(|ui| {
                        for &ek in EcosystemKind::ALL {
                            ui.selectable_value(&mut self.app.wp_eco_kind, ek, ek.label());
                        }
                    });
                    ui.add(egui::Slider::new(&mut self.app.wp_eco_count, 3..=40).text("Cantidad"));
                    if ui.button("Poblar ecosistema").clicked() {
                        self.app.history.snapshot(format!("Poblar {}", self.app.wp_eco_kind.label()), &self.app.doc);
                        let n = populate_ecosystem(&mut self.app.doc, self.app.wp_eco_kind, self.app.wp_eco_count, self.app.gen_seed);
                        self.app.gen_seed = self.app.gen_seed.wrapping_add(17);
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Ecosistema '{}' poblado ({n} elementos).", self.app.wp_eco_kind.label()));
                    }
                });
            });
    }

    fn show_blueprint(&mut self, ui: &mut egui::Ui) {
        let out = show_blueprint_tab(
            ui,
            &mut self.app.blueprint,
            &mut self.app.doc,
            self.app.primary,
            &mut self.app.selected_objects,
            &self.app.hidden,
            &self.app.locked,
            self.app.viewport.camera.eye(),
            self.app.viewport.camera.target,
            &self.app.viewport.playtest.trail,
        );
        if let Some(lbl) = out.snapshot_label {
            self.app.history.snapshot(lbl, &self.app.doc);
        }
        if let Some(tgt) = out.select_primary {
            self.app.primary = Some(tgt);
            self.app.sync_rename_buf();
            self.app.viewport.mark_dirty();
        }
        if let Some(p) = out.focus_world {
            self.app.viewport.camera.frame(p, 6.0);
        }
        if out.changed {
            self.app.dirty = true;
            self.app.viewport.mark_dirty();
        }
        if let Some(msg) = out.log {
            self.app.log(msg);
        }
    }

    fn show_materials(&mut self, ui: &mut egui::Ui) {
        let usage = count_material_usage(&self.app.doc);
        ui.horizontal_wrapped(|ui| {
            if ui.button("+ Material").clicked() && self.app.doc.materials.len() < 256 {
                self.app.history.snapshot("Nuevo material", &self.app.doc);
                let n = self.app.doc.materials.len();
                self.app.doc.materials.push(SceneMaterial {
                    name: format!("mat_{n}"),
                    color: [0.65, 0.70, 0.78, 1.0],
                    metallic: 0.0,
                    roughness: 0.6,
                });
                self.app.selected_material = n;
                self.app.dirty = true;
            }
            if ui.button("Duplicar").clicked() && self.app.doc.materials.len() < 256 {
                if let Some(orig) = self.app.doc.materials.get(self.app.selected_material).cloned() {
                    self.app.history.snapshot("Duplicar material", &self.app.doc);
                    let n = self.app.doc.materials.len();
                    self.app.doc.materials.push(SceneMaterial {
                        name: format!("{}_copia", orig.name),
                        ..orig
                    });
                    self.app.selected_material = n;
                    self.app.dirty = true;
                }
            }
            if ui.small_button("Sel. objetos").clicked() {
                self.app.select_same_material(self.app.selected_material);
            }
            if ui.small_button("Limpiar sin usar").clicked() {
                self.app.history.snapshot("Limpiar materiales sin usar", &self.app.doc);
                let removed = prune_unused_materials(&mut self.app.doc);
                self.app.selected_material = self.app.selected_material.min(self.app.doc.materials.len().saturating_sub(1));
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log(format!("Materiales sin uso eliminados: {removed}."));
            }
            if ui.button("Restaurar").clicked() {
                self.app.history.snapshot("Restaurar paleta", &self.app.doc);
                self.app.doc.materials = arco_palette();
                self.app.selected_material = 0;
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        });
        ui.separator();

        let mat_count = self.app.doc.materials.len();
        egui::ScrollArea::vertical().id_salt("materials_list_scroll").max_height(185.0).show(ui, |ui| {
            for i in 0..mat_count {
                let mat = &self.app.doc.materials[i];
                let used = usage.get(i).copied().unwrap_or(0);
                let c = Color32::from_rgb(
                    (mat.color[0].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8,
                    (mat.color[1].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8,
                    (mat.color[2].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8,
                );
                ui.horizontal(|ui| {
                    let (rect, _) = ui.allocate_exact_size(egui::vec2(16.0, 16.0), egui::Sense::hover());
                    ui.painter().rect_filled(rect, 3.0, c);
                    if ui.selectable_label(self.app.selected_material == i, format!("{i}: {}", mat.name)).clicked() {
                        self.app.selected_material = i;
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(format!("{used}"))
                                .monospace()
                                .size(10.0)
                                .color(if used > 0 { theme::TEXT_MUTED } else { theme::TEXT_DIM }),
                        );
                    });
                });
            }
        });

        ui.separator();
        if let Some(mat) = self.app.doc.materials.get_mut(self.app.selected_material) {
            let mut changed = false;
            ui.horizontal(|ui| {
                paint_material_sphere_preview(ui, mat, 74.0);
                ui.vertical(|ui| {
                    ui.label(RichText::new(format!("Slot {}", self.app.selected_material)).strong());
                    changed |= ui.add(egui::TextEdit::singleline(&mut mat.name).desired_width(150.0)).changed();
                    let mut rgba = mat.color;
                    ui.horizontal(|ui| {
                        ui.label("Color:");
                        if ui.color_edit_button_rgba_unmultiplied(&mut rgba).changed() {
                            mat.color = rgba;
                            changed = true;
                        }
                    });
                });
            });
            changed |= ui.add(egui::Slider::new(&mut mat.metallic, 0.0..=1.0).text("Metallic")).changed();
            changed |= ui.add(egui::Slider::new(&mut mat.roughness, 0.05..=1.0).text("Roughness")).changed();
            if changed {
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        }

        if let Some(mat_name) = self.app.doc.materials.get(self.app.selected_material).map(|m| m.name.clone()) {
            let root = self.app.resolve_asset_root();
            if show_material_texture_section(ui, &mut self.app.doc, &mat_name, &root) {
                self.app.viewport.invalidate_texture_uploads();
                self.app.refresh_asset_caches();
                self.app.dirty = true;
            }
        }

        ui.add_space(4.0);
        theme::section_card(ui, "Temas de Escena (1 clic · 12 slots)", |ui| {
            let mut apply_pack = None;
            ui.horizontal_wrapped(|ui| {
                for pack in THEME_PACKS {
                    if ui.small_button(pack.name).on_hover_text(pack.summary).clicked() {
                        apply_pack = Some((pack.id, pack.name));
                    }
                }
            });
            if let Some((pid, pname)) = apply_pack {
                self.app.history.snapshot(format!("Tema {pname}"), &self.app.doc);
                if apply_material_theme_pack(&mut self.app.doc, pid) {
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    self.app.log(format!("Tema visual '{pname}' aplicado a la escena."));
                }
            }
        });

        ui.add_space(4.0);
        theme::section_card(ui, "Presets PBR Rápidos", |ui| {
            let presets: [(&str, [f32; 4], f32, f32); 8] = [
                ("Oro", [0.95, 0.72, 0.22, 1.0], 0.92, 0.22),
                ("Acero", [0.62, 0.66, 0.72, 1.0], 0.88, 0.28),
                ("Hielo", [0.58, 0.84, 0.96, 1.0], 0.12, 0.10),
                ("Lava", [0.94, 0.24, 0.08, 1.0], 0.0, 0.35),
                ("Obsidiana", [0.06, 0.06, 0.08, 1.0], 0.25, 0.16),
                ("Madera", [0.36, 0.21, 0.11, 1.0], 0.0, 0.78),
                ("Mármol", [0.84, 0.82, 0.78, 1.0], 0.0, 0.24),
                ("Césped", [0.18, 0.48, 0.20, 1.0], 0.0, 0.85),
            ];
            let mut pick = None;
            ui.horizontal_wrapped(|ui| {
                for (name, col, met, rough) in presets {
                    if ui.small_button(name).clicked() {
                        pick = Some((name, col, met, rough));
                    }
                }
            });
            if let Some((name, col, met, rough)) = pick {
                self.app.history.snapshot(format!("Preset PBR {name}"), &self.app.doc);
                if let Some(mat) = self.app.doc.materials.get_mut(self.app.selected_material) {
                    mat.name = name.to_string();
                    mat.color = col;
                    mat.metallic = met;
                    mat.roughness = rough;
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                }
            }
        });

        if !self.app.selected_objects.is_empty() {
            ui.add_space(6.0);
            if ui.button("Aplicar a selección").clicked() {
                self.app.history.snapshot("Aplicar material", &self.app.doc);
                for &idx in &self.app.selected_objects {
                    if let Some(obj) = self.app.doc.objects.get_mut(idx) {
                        obj.material = Some(self.app.selected_material);
                    }
                }
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
            }
        }
    }

    fn show_graph(&mut self, ui: &mut egui::Ui) {
        let origin = {
            let t = self.app.viewport.camera.target;
            [(t.x as f64).round(), 0.0, (t.z as f64).round()]
        };
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new("Mecánicas:").size(11.0).color(theme::ACCENT_TEXT));
            if ui.small_button("+ Ascensores").clicked() {
                self.app.history.snapshot("Ascensores sincronizados", &self.app.doc);
                let c = add_sync_elevators(&mut self.app.doc, origin);
                self.app.selected_objects = c.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log("3 ascensores sincronizados añadidos.");
            }
            if ui.small_button("+ Portales A↔B").clicked() {
                self.app.history.snapshot("Par de portales", &self.app.doc);
                let (objs, _) = add_portal_pair(&mut self.app.doc, origin);
                self.app.selected_objects = objs.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log("Par de portales A↔B enlazados añadido.");
            }
            if ui.small_button("+ Trampas").clicked() {
                self.app.history.snapshot("Pasillo de trampas", &self.app.doc);
                let c = add_timed_trap_corridor(&mut self.app.doc, origin);
                self.app.selected_objects = c.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log("Pasillo de trampas con monedas añadido.");
            }
            if ui.small_button("+ Trampolines").clicked() {
                self.app.history.snapshot("Cadena de trampolines", &self.app.doc);
                let c = add_bounce_chain(&mut self.app.doc, origin);
                self.app.selected_objects = c.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log("Cadena de 3 trampolines calibrada añadida.");
            }
            if ui.small_button("+ Arena Jefe").clicked() {
                self.app.history.snapshot("Arena de jefe", &self.app.doc);
                let c = add_boss_arena(&mut self.app.doc, origin);
                self.app.selected_objects = c.into_iter().collect();
                self.app.dirty = true;
                self.app.viewport.mark_dirty();
                self.app.log("Arena de jefe con pilares y anillo de brasas añadida.");
            }
        });
        ui.separator();
        let target_idx = match self.app.primary {
            Some(PickTarget::Object(i)) => i,
            _ => self.app.selected_objects.iter().next().copied().unwrap_or(0),
        };
        let out = show_graph_canvas(
            ui,
            &mut self.app.graph_state,
            &mut self.app.doc,
            &mut self.app.selected_node,
            &mut self.app.new_node_op,
            &mut self.app.new_node_val,
            target_idx,
        );
        if let Some(snap) = out.snapshot_before {
            self.app.history.snapshot("Editar grafo", &snap);
        }
        if out.dirty {
            self.app.dirty = true;
        }
        if let Some(msg) = out.log_msg {
            self.app.log(msg);
        }
        if out.run_requested {
            self.app.history.snapshot("Ejecutar grafo", &self.app.doc);
            match self.app.doc.run_from_zero() {
                Ok(n) => {
                    self.app.dirty = true;
                    self.app.viewport.mark_dirty();
                    self.app.log(format!("Grafo ejecutado ({n} nodos)."));
                }
                Err(e) => self.app.log(format!("ERROR ejecutando grafo: {e}")),
            }
        }
    }

    fn show_files_console(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Content, "Assets");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Timeline, "Timeline");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Console, "Consola");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Audit, "Escenas y Auditoría");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Analysis, "Análisis");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Campaign, "Campaña");
            ui.selectable_value(&mut self.app.bottom_tab, BottomSubTab::Profiler, "Perfilador");
            ui.selectable_value(
                &mut self.app.bottom_tab,
                BottomSubTab::History,
                format!("Historial ({})", self.app.history.past_labels().len()),
            );
            ui.separator();
            if icon_chip(ui, Icon::Search, "Auditar Nivel", false, "Comprobar presupuesto, colisiones y warnings").clicked() {
                self.app.run_audit();
            }
            if ui.small_button("Auto-corregir").on_hover_text("Reparar materiales fuera de rango, adornos y spawn").clicked() {
                self.app.run_auto_fix();
            }
            if ui.small_button("Validar BFS").on_hover_text("Comprobar alcance de salto desde Inicio hasta Meta").clicked() {
                self.app.reachability = Some(validate_reachability(&self.app.doc));
                self.app.bottom_tab = BottomSubTab::Audit;
            }
            if self.app.reachability.as_ref().is_some_and(|r| !r.unreachable_indices.is_empty()) {
                if ui.small_button("Sel. inalcanzables").clicked() {
                    self.app.select_by_filter("unreachable");
                }
            }
            ui.separator();
            for (slot, name) in [(0usize, "A"), (1, "B"), (2, "C")] {
                let has = self.app.design_slots[slot].is_some();
                if ui.small_button(format!("G.{name}")).on_hover_text("Guardar snapshot de comparación").clicked() {
                    self.app.design_slots[slot] = Some((name.into(), self.app.doc.clone()));
                    self.app.log(format!("Snapshot {name} guardado."));
                }
                if has && ui.small_button(format!("C.{name}")).on_hover_text("Restaurar snapshot").clicked() {
                    if let Some((_, snap)) = self.app.design_slots[slot].clone() {
                        self.app.history.snapshot(format!("Cargar snapshot {name}"), &self.app.doc);
                        self.app.doc = snap;
                        self.app.clamp_selection();
                        self.app.dirty = true;
                        self.app.viewport.mark_dirty();
                        self.app.log(format!("Snapshot {name} cargado."));
                    }
                }
            }
            if self.app.bottom_tab == BottomSubTab::Console && ui.small_button("Limpiar").clicked() {
                self.app.logs.clear();
            }
        });
        ui.separator();

        match self.app.bottom_tab {
            BottomSubTab::Content => {
                let has_sel = matches!(self.app.primary, Some(PickTarget::Object(_)));
                if let Some(act) = show_content_browser(ui, &mut self.app.content_browser, has_sel) {
                    self.app.handle_content_action(act);
                }
            }
            BottomSubTab::Timeline => {
                self.show_timeline(ui);
            }
            BottomSubTab::Console => {
                egui::ScrollArea::vertical()
                    .id_salt("console_scroll")
                    .stick_to_bottom(true)
                    .show(ui, |ui| {
                        for line in &self.app.logs {
                            let col = if line.starts_with("ERROR") {
                                theme::DANGER
                            } else if line.starts_with("AVISO") {
                                theme::ACCENT_TEXT
                            } else if line.contains("OK") || line.contains("Guardado") {
                                theme::SUCCESS
                            } else {
                                theme::TEXT_PRIMARY
                            };
                            ui.label(RichText::new(line).monospace().size(11.5).color(col));
                        }
                    });
            }
            BottomSubTab::Audit => {
                ui.columns(2, |cols| {
                    cols[0].horizontal(|ui| {
                        ui.label(RichText::new("Escenas en build/").strong());
                        if ui.small_button("Actualizar").clicked() {
                            self.app.recent_files = scan_scene_files(&self.app.engine_root);
                        }
                    });
                    let files = self.app.recent_files.clone();
                    egui::ScrollArea::vertical().id_salt("files_scroll").show(&mut cols[0], |ui| {
                        for f in files {
                            let name = f.file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| f.display().to_string());
                            let active = f == self.app.path;
                            if ui.selectable_label(active, name).clicked() {
                                self.app.load_path(f);
                            }
                        }
                    });

                    let budget = self.app.doc.budget();
                    let st = self.app.doc.stats();
                    cols[1].label(RichText::new("Presupuesto y Métricas").strong());
                    egui::ScrollArea::vertical().id_salt("budget_scroll").show(&mut cols[1], |ui| {
                        ui.label(
                            RichText::new(format!(
                                "Área caminable: {:.1} m²  ·  Rango Y: {:.1}..{:.1} m  ·  Inicio→Meta: {:.1} m",
                                st.walkable_area_m2, st.min_y, st.max_y, st.spawn_goal_dist
                            ))
                            .monospace()
                            .size(10.5)
                            .color(theme::TEXT_PRIMARY),
                        );
                        ui.label(
                            RichText::new(format!(
                                "Monedas: {}  ·  Checkpoints: {}  ·  Portales: {}",
                                st.coin_count, st.checkpoint_count, st.portal_count
                            ))
                            .size(10.5)
                            .color(theme::TEXT_MUTED),
                        );
                        let kinds_str = budget.by_kind.iter().map(|(k, c)| format!("{k}: {c}")).collect::<Vec<_>>().join("  ·  ");
                        let groups_str = budget.by_group.iter().map(|(g, c)| format!("{g}: {c}")).collect::<Vec<_>>().join("  ·  ");
                        ui.label(RichText::new(format!("Primitivas: {kinds_str}")).size(11.0).color(theme::TEXT_MUTED));
                        ui.label(RichText::new(format!("Grupos: {groups_str}")).size(11.0).color(theme::TEXT_MUTED));
                        if let Some(rep) = &self.app.reachability {
                            let reach_n = rep.reachable_indices.len();
                            let total_col = reach_n + rep.unreachable_indices.len();
                            let pct = if total_col > 0 { (reach_n as f32 / total_col as f32) * 100.0 } else { 100.0 };
                            ui.label(
                                RichText::new(format!("{} ({pct:.0}% alcanzable)", rep.summary))
                                    .size(11.0)
                                    .strong()
                                    .color(if rep.goal_reachable { theme::SUCCESS } else { theme::DANGER }),
                            );
                        }
                        if !self.app.diagnostics_report.is_empty() {
                            ui.separator();
                            for w in &self.app.diagnostics_report {
                                let col = if w.starts_with("AVISO") {
                                    theme::ACCENT_TEXT
                                } else if w.starts_with("OK") {
                                    theme::SUCCESS
                                } else {
                                    theme::TEXT_MUTED
                                };
                                ui.label(RichText::new(w).size(11.0).color(col));
                            }
                        }
                    });
                });
            }
            BottomSubTab::Analysis => {
                let rep = evaluate_level(
                    &self.app.doc,
                    self.app.viewport.current_mesh().triangle_count,
                    self.app.viewport.last_point_lights,
                );
                let grade_col = match rep.grade {
                    "S" | "A" => theme::SUCCESS,
                    "B" => theme::ACCENT_TEXT,
                    _ => theme::DANGER,
                };
                ui.columns(2, |cols| {
                    cols[0].horizontal(|ui| {
                        ui.label(RichText::new(rep.grade).strong().size(34.0).color(grade_col));
                        ui.vertical(|ui| {
                            ui.label(RichText::new(format!("Puntuación: {}/100", rep.total_score)).strong().size(14.0));
                            ui.label(RichText::new("Balance automático del nivel").size(10.5).color(theme::TEXT_MUTED));
                        });
                    });
                    for (lbl, val) in [
                        ("Jugabilidad", rep.playability),
                        ("Ritmo", rep.pacing),
                        ("Variedad", rep.variety),
                        ("Rendimiento", rep.performance),
                    ] {
                        cols[0].add(egui::ProgressBar::new((val as f32) / 100.0).text(format!("{lbl}: {val}%")));
                    }
                    cols[1].label(RichText::new("Recomendaciones").strong());
                    egui::ScrollArea::vertical().id_salt("analysis_tips_scroll").show(&mut cols[1], |ui| {
                        for tip in &rep.tips {
                            ui.label(RichText::new(format!("• {tip}")).size(11.0).color(theme::TEXT_PRIMARY));
                        }
                    });
                });
            }
            BottomSubTab::Campaign => {
                ui.horizontal_wrapped(|ui| {
                    if ui.button("Generar Campaña (5 Niveles)").clicked() {
                        match generate_five_level_campaign(&self.app.engine_root) {
                            Ok(m) => {
                                self.app.log(format!("Campaña creada ({} niveles).", m.levels.len()));
                                self.app.campaign = Some(m);
                            }
                            Err(e) => self.app.log(format!("ERROR campaña: {e}")),
                        }
                    }
                    ui.separator();
                    ui.label(RichText::new("Dificultad:").size(11.0).color(theme::TEXT_MUTED));
                    for &dp in DifficultyPreset::ALL {
                        if ui.small_button(dp.label()).clicked() {
                            self.app.history.snapshot(format!("Dificultad {}", dp.label()), &self.app.doc);
                            apply_difficulty_preset(&mut self.app.doc, dp);
                            self.app.dirty = true;
                            self.app.viewport.mark_dirty();
                            self.app.log(format!("Dificultad '{}' aplicada.", dp.label()));
                        }
                    }
                });
                if let Some(man) = self.app.campaign.clone() {
                    ui.separator();
                    ui.horizontal_wrapped(|ui| {
                        for lvl in &man.levels {
                            if ui.button(format!("{} [{}]", lvl.title, lvl.difficulty)).clicked() {
                                self.app.load_path(PathBuf::from(&lvl.file));
                            }
                        }
                    });
                } else {
                    ui.label(RichText::new("Pulsa 'Generar Campaña (5 Niveles)' para crear la progresión en build/.").size(11.0).color(theme::TEXT_MUTED));
                }
            }
            BottomSubTab::Profiler => {
                let tri_count = self.app.viewport.current_mesh().triangle_count;
                let line_count = self.app.viewport.current_mesh().line_vertices.len() / 2;
                let pl_count = self.app.viewport.last_point_lights;
                let wp_count = self.app.viewport.last_weather_particles;
                let samples: Vec<f32> = self.app.viewport.frame_times_ms.iter().copied().collect();
                let (min_ms, avg_ms, max_ms) = if samples.is_empty() {
                    (0.0_f32, 0.0_f32, 0.0_f32)
                } else {
                    let mut mn = f32::MAX;
                    let mut mx = 0.0_f32;
                    let mut sum = 0.0_f32;
                    for &v in &samples {
                        mn = mn.min(v);
                        mx = mx.max(v);
                        sum += v;
                    }
                    (mn, sum / (samples.len() as f32), mx)
                };
                let fps_avg = if avg_ms > 0.01 { 1000.0 / avg_ms } else { 0.0 };
                let fps_min = if max_ms > 0.01 { 1000.0 / max_ms } else { 0.0 };
                let fps_max = if min_ms > 0.01 { 1000.0 / min_ms } else { 0.0 };

                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(format!("FPS prom: {fps_avg:.0} ({avg_ms:.1} ms)")).strong().color(theme::ACCENT_TEXT));
                    ui.label(RichText::new(format!("Mín: {fps_min:.0} · Máx: {fps_max:.0}")).monospace().size(11.0).color(theme::TEXT_MUTED));
                    ui.separator();
                    ui.label(RichText::new(format!(
                        "Triángulos: {tri_count}  ·  Líneas: {line_count}  ·  Luces dinámicas: {pl_count}/8  ·  Partículas clima: {wp_count}"
                    )).monospace().size(10.5).color(theme::TEXT_MUTED));
                    ui.checkbox(&mut self.app.viewport.show_perf_overlay, "Mostrar en viewport");
                });
                let avail = egui::vec2(ui.available_width().max(180.0), ui.available_height().clamp(58.0, 120.0));
                let (rect, _) = ui.allocate_exact_size(avail, egui::Sense::hover());
                let painter = ui.painter_at(rect);
                painter.rect_filled(rect, 4.0, Color32::from_rgb(16, 17, 22));
                painter.rect_stroke(rect, 4.0, egui::Stroke::new(1.0_f32, theme::BORDER), egui::StrokeKind::Inside);
                let y60 = rect.bottom() - (16.6_f32 / 50.0).clamp(0.0, 1.0) * rect.height();
                let y30 = rect.bottom() - (33.3_f32 / 50.0).clamp(0.0, 1.0) * rect.height();
                painter.line_segment([Pos2::new(rect.left(), y60), Pos2::new(rect.right(), y60)], egui::Stroke::new(0.8_f32, Color32::from_rgba_unmultiplied(70, 210, 120, 100)));
                painter.line_segment([Pos2::new(rect.left(), y30), Pos2::new(rect.right(), y30)], egui::Stroke::new(0.8_f32, Color32::from_rgba_unmultiplied(235, 160, 50, 90)));
                painter.text(Pos2::new(rect.left() + 6.0, y60 - 2.0), egui::Align2::LEFT_BOTTOM, "60 FPS (16.6ms)", egui::FontId::monospace(9.5), Color32::from_rgba_unmultiplied(110, 225, 150, 165));
                painter.text(Pos2::new(rect.left() + 6.0, y30 - 2.0), egui::Align2::LEFT_BOTTOM, "30 FPS (33.3ms)", egui::FontId::monospace(9.5), Color32::from_rgba_unmultiplied(245, 185, 85, 150));
                if samples.len() >= 2 {
                    let n = samples.len();
                    let pts: Vec<Pos2> = samples
                        .iter()
                        .enumerate()
                        .map(|(i, &ms)| {
                            let tx = (i as f32) / ((n - 1).max(1) as f32);
                            let ty = (ms / 50.0).clamp(0.0, 1.0);
                            Pos2::new(rect.left() + tx * rect.width(), rect.bottom() - ty * rect.height())
                        })
                        .collect();
                    let line_col = if avg_ms <= 17.5 {
                        theme::SUCCESS
                    } else if avg_ms <= 33.5 {
                        theme::ACCENT
                    } else {
                        theme::DANGER
                    };
                    painter.add(egui::Shape::line(pts, egui::Stroke::new(1.6_f32, line_col)));
                }
            }
            BottomSubTab::History => {
                let past: Vec<String> = self.app.history.past_labels().iter().map(|s| s.to_string()).collect();
                let future: Vec<String> = self.app.history.future_labels().iter().map(|s| s.to_string()).collect();
                let mut jump_past = None;
                let mut jump_future = None;
                egui::ScrollArea::vertical().id_salt("history_scroll").show(ui, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        for (i, lbl) in past.iter().enumerate() {
                            if ui.small_button(format!("#{i} {lbl}")).clicked() {
                                jump_past = Some(i);
                            }
                        }
                        ui.label(RichText::new("● Actual").strong().color(theme::ACCENT_TEXT));
                        for (i, lbl) in future.iter().enumerate().rev() {
                            if ui.button(RichText::new(format!("↷ {lbl}")).weak()).clicked() {
                                jump_future = Some(i);
                            }
                        }
                    });
                });
                if let Some(idx) = jump_past {
                    if let Some(d) = self.app.history.jump_to_past(idx, &self.app.doc) {
                        self.app.doc = d;
                        self.app.graph_state.sync_positions(&self.app.doc.nodes);
                        self.app.clamp_selection();
                        self.app.sync_rename_buf();
                        self.app.viewport.mark_dirty();
                        self.app.dirty = true;
                    }
                } else if let Some(idx) = jump_future {
                    if let Some(d) = self.app.history.jump_to_future(idx, &self.app.doc) {
                        self.app.doc = d;
                        self.app.graph_state.sync_positions(&self.app.doc.nodes);
                        self.app.clamp_selection();
                        self.app.sync_rename_buf();
                        self.app.viewport.mark_dirty();
                        self.app.dirty = true;
                    }
                }
            }
        }
    }
}

impl eframe::App for EditorApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_tasks(ctx);
        self.autosave_tick();
        self.sync_camera_rail();

        // Eventos sonoros del Playtest
        if !self.viewport.audio_events.is_empty() {
            let events: Vec<_> = self.viewport.audio_events.drain(..).collect();
            if self.doc.studio.playtest_sfx.enabled {
                let root = self.resolve_asset_root();
                for ev in events {
                    let rel = match ev {
                        PlaytestAudioEvent::Jump => &self.doc.studio.playtest_sfx.sfx_jump,
                        PlaytestAudioEvent::Coin => &self.doc.studio.playtest_sfx.sfx_coin,
                        PlaytestAudioEvent::Goal => &self.doc.studio.playtest_sfx.sfx_goal,
                    };
                    if !rel.is_empty() {
                        let fp = if Path::new(rel).is_absolute() {
                            PathBuf::from(rel)
                        } else {
                            root.join(rel)
                        };
                        self.audio.play_sfx_file(&fp);
                    }
                }
            }
        }
        if !self.viewport.playtest.pending_sfx.is_empty() {
            let sfx_list: Vec<_> = self.viewport.playtest.pending_sfx.drain(..).collect();
            let root = self.resolve_asset_root();
            for s in sfx_list {
                let fp = if Path::new(&s).is_absolute() {
                    PathBuf::from(&s)
                } else {
                    root.join(&s)
                };
                self.audio.play_sfx_file(&fp);
            }
        }

        // Modo Juego Standalone (ejecutable empaquetado con `juego.manifest.json`)
        if self.standalone.is_some() {
            if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
                self.viewport.game_screen = match self.viewport.game_screen {
                    GameScreenState::Playing => GameScreenState::Paused,
                    GameScreenState::Paused => GameScreenState::Playing,
                    other => other,
                };
            }
            egui::CentralPanel::default()
                .frame(egui::Frame::NONE.fill(theme::BG_DEEP))
                .show(ctx, |ui| {
                    let mut viewer = ArcoTabs { app: self, allow_hotkeys: false };
                    viewer.show_viewport(ui);
                });
            return;
        }

        // Drag & Drop desde el Content Browser al Viewport 3D
        if let Some(dragged) = self.content_browser.dragging_asset.clone() {
            let pointer_pos = ctx.input(|i| i.pointer.hover_pos());
            let released = ctx.input(|i| i.pointer.primary_released());
            if let Some(pp) = pointer_pos {
                egui::Area::new(egui::Id::new("cb_drag_pill"))
                    .order(egui::Order::Tooltip)
                    .fixed_pos(pp + egui::vec2(12.0, 12.0))
                    .show(ctx, |ui| {
                        egui::Frame::NONE
                            .fill(theme::ACCENT)
                            .corner_radius(4.0)
                            .inner_margin(egui::Margin::symmetric(8, 3))
                            .show(ui, |ui| {
                                ui.label(
                                    RichText::new(format!("Soltar: {}", dragged.path.file_name().and_then(|s| s.to_str()).unwrap_or("asset")))
                                        .color(theme::ON_ACCENT)
                                        .strong()
                                        .size(11.0),
                                );
                            });
                    });
            }
            if released {
                self.content_browser.dragging_asset = None;
                if let (Some(pp), Some(vp_rect)) = (pointer_pos, self.viewport.last_rect) {
                    if vp_rect.contains(pp) {
                        match dragged.kind {
                            crate::content_browser::AssetKind::Model3D => {
                                self.handle_content_action(ContentAction::SpawnModel(dragged.path));
                            }
                            crate::content_browser::AssetKind::Texture => {
                                if dragged.ext == "hdr" {
                                    self.handle_content_action(ContentAction::AssignHdri(dragged.path));
                                } else {
                                    self.handle_content_action(ContentAction::AssignAlbedo(dragged.path));
                                }
                            }
                            crate::content_browser::AssetKind::Audio => {
                                self.handle_content_action(ContentAction::SpawnAudioEmitter(dragged.path));
                            }
                            crate::content_browser::AssetKind::Prefab => {
                                self.handle_content_action(ContentAction::InstantiatePrefab(dragged.path));
                            }
                            _ => {}
                        }
                    }
                }
            }
        }
        let dt = ctx.input(|i| i.unstable_dt).clamp(0.001, 0.05);
        if self.physics.active && !self.physics.paused {
            self.physics.step(&mut self.doc, dt);
            self.viewport.mark_dirty();
            ctx.request_repaint();
        }
        if self.timeline.tick(dt) {
            self.viewport.sim_time = self.timeline.time;
            self.viewport.sim_playing = self.timeline.playing;
            self.viewport.mark_dirty();
            if self.timeline.follow_camera_track {
                if let Some((tgt, yaw, pitch, dist)) = self.timeline.sample_camera(self.timeline.time) {
                    self.viewport.camera.target = tgt;
                    self.viewport.camera.yaw = yaw;
                    self.viewport.camera.pitch = pitch;
                    self.viewport.camera.distance = dist;
                }
            }
            ctx.request_repaint();
        }
        let allow_hotkeys = self.handle_shortcuts(ctx);
        if self.presentation_mode {
            egui::CentralPanel::default()
                .frame(egui::Frame::NONE.fill(theme::BG_DEEP))
                .show(ctx, |ui| {
                    let mut viewer = ArcoTabs { app: self, allow_hotkeys };
                    viewer.show_viewport(ui);
                    let chip_rect = egui::Rect::from_min_size(
                        ui.max_rect().right_top() + egui::vec2(-170.0, 56.0),
                        egui::vec2(158.0, 26.0),
                    );
                    let mut cui = ui.new_child(egui::UiBuilder::new().max_rect(chip_rect));
                    if cui.button("Salir Presentación (F11)").clicked() {
                        viewer.app.presentation_mode = false;
                    }
                });
            return;
        }
        self.toolbar(ctx);
        if self.autosave_recovery_path.is_some() {
            egui::TopBottomPanel::top("autosave_recovery_banner")
                .frame(egui::Frame::NONE.fill(theme::ACCENT_SOFT).inner_margin(egui::Margin::symmetric(12, 5)))
                .show(ctx, |ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            RichText::new("Se encontró un autoguardado más reciente para esta escena.")
                                .color(theme::ACCENT_TEXT)
                                .strong(),
                        );
                        if ui.button("Recuperar").clicked() {
                            self.recover_autosave();
                        }
                        if ui.button("Descartar").clicked() {
                            remove_autosave(&self.path);
                            self.autosave_recovery_path = None;
                        }
                    });
                });
        }
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(theme::BG_DEEP))
            .show(ctx, |ui| {
            let mut dock_state = std::mem::replace(&mut self.dock_state, DockState::new(vec![]));
            let mut viewer = ArcoTabs {
                app: self,
                allow_hotkeys,
            };
            DockArea::new(&mut dock_state)
                .style(theme::dock_style(ui.style().as_ref()))
                .show_inside(ui, &mut viewer);
            self.dock_state = dock_state;
        });
        self.show_context_menu(ctx);
        self.show_command_palette(ctx);
        self.show_shortcuts_modal(ctx);
        let has_camp = self.engine_root.join("build").join("campana.json").is_file();
        if let Some(pact) = show_packager_modal(
            ctx,
            &mut self.packager_open,
            &mut self.packager_cfg,
            self.packager_report.as_ref(),
            self.packager_error.as_deref(),
            has_camp,
        ) {
            match pact {
                PackagerModalAction::Build => {
                    self.sync_studio_into_doc();
                    let cur_exe = std::env::current_exe().unwrap_or_default();
                    let asset_root = self.resolve_asset_root();
                    match package_standalone_game(&self.doc, &self.packager_cfg, &cur_exe, &asset_root, &self.engine_root) {
                        Ok(rep) => {
                            self.log(format!("Juego empaquetado OK en {}", rep.exe_path.display()));
                            self.packager_error = None;
                            self.packager_report = Some(rep);
                        }
                        Err(e) => {
                            self.packager_error = Some(e.clone());
                            self.log(format!("ERROR empaquetando: {e}"));
                        }
                    }
                }
                PackagerModalAction::LaunchBuilt => {
                    if let Some(rep) = &self.packager_report {
                        let _ = Command::new(&rep.exe_path).spawn();
                    }
                }
            }
        }
        let bulk_out = show_bulk_ops_modal(ctx, &mut self.bulk_ops, &mut self.doc, &self.selected_objects);
        if let Some(lbl) = bulk_out.snapshot_label {
            self.history.snapshot(lbl, &self.doc);
        }
        if bulk_out.changed {
            self.sync_rename_buf();
            self.dirty = true;
            self.viewport.mark_dirty();
        }
        if let Some(msg) = bulk_out.log {
            self.log(msg);
        }
    }

    fn on_exit(&mut self) {
        self.audio.stop_all();
        self.prefs.master_volume = self.audio.master_volume;
        let _ = self.prefs.save(&self.engine_root);
        self.viewport.shutdown();
    }
}

fn scan_scene_files(engine_root: &Path) -> Vec<PathBuf> {
    let dir = engine_root.join("build");
    let mut out = Vec::new();
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("json"))
            {
                out.push(p);
            }
        }
    }
    out.sort();
    out
}

fn next_capture_index(engine_root: &Path) -> usize {
    let dir = engine_root.join("build").join("capturas");
    let mut max_n = 0usize;
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let Some(name) = entry.file_name().into_string().ok() else {
                continue;
            };
            if let Some(rest) = name.strip_prefix("captura_").and_then(|s| s.strip_suffix(".bmp")) {
                if let Ok(n) = rest.parse::<usize>() {
                    max_n = max_n.max(n);
                }
            }
        }
    }
    max_n + 1
}

fn detect_engine_root() -> PathBuf {
    if let Ok(cwd) = std::env::current_dir() {
        if cwd.join("pyproject.toml").exists() {
            return cwd;
        }
        if let Some(parent) = cwd.parent() {
            if parent.join("pyproject.toml").exists() {
                return parent.to_path_buf();
            }
        }
    }
    Path::new(".").to_path_buf()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn next_capture_index_continues_past_existing_bmps() {
        let tmp = std::env::temp_dir().join("arco_editor_v6_capture_idx_test");
        let _ = fs::remove_dir_all(&tmp);
        assert_eq!(next_capture_index(&tmp), 1);

        let dir = tmp.join("build").join("capturas");
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("captura_001.bmp"), b"x").unwrap();
        fs::write(dir.join("captura_007.bmp"), b"x").unwrap();
        fs::write(dir.join("otra.bmp"), b"x").unwrap();
        assert_eq!(next_capture_index(&tmp), 8);

        let _ = fs::remove_dir_all(&tmp);
    }
}
