//! Viewport 3D interactivo respaldado por `GpuViewport` (`wgpu`), multiselección
//! con marquee y gizmo conjunto (`transform-gizmo-egui`), regla 3D con análisis de salto,
//! cámara suave + modo ortográfico, simulación en vivo, menú contextual y gizmo de ejes.

use crate::ai_nav::NavGrid;
use crate::brushes::{BrushMode, BrushState};
use crate::gpu_viewport::{GpuViewport, PostFxConfig, RenderFx, ShadingMode};
use crate::heightmap_terrain::HeightmapBrush;
use crate::hud_studio::{render_game_hud_overlay, GameScreenState, HudOverlayAction};
use crate::lights_studio::LightStudioState;
use crate::mesh_edit::MeshEditState;
use crate::mesh_import::{ImportedMesh, MeshAssetCache};
use crate::particles_studio::ParticleRuntime;
use crate::symmetry::SymmetryMode;
use crate::textures::{load_image, resize_rgba};
use crate::voxel::{preview_box_dims, snap_voxel_placement, VoxelBrush, VoxelState};
use crate::weather::{append_weather_lines, WeatherKind, WeatherState};
use std::collections::{HashMap, VecDeque};
use std::path::Path;
use crate::icons::{icon_button, icon_chip, Icon};
use crate::mesh::{
    build_scene_mesh, collect_scene_point_lights, object_rotation, pick_scene, project_point,
    raycast_surface, BuildOptions, PickTarget, SceneMeshData,
};
use crate::playtest::{PlaytestInput, PlaytestState};
use crate::scene::SceneDocument;
use crate::sculpt::{SculptState, SculptTool};
use crate::spline::SplineState;
use crate::theme;
use crate::tools::{analyze_jump, MeasureState};
use egui::{Color32, Pos2, Rect, Sense, Stroke, StrokeKind};
use glam::{DMat4, DQuat, DVec3, EulerRot, Mat4, Vec3, Vec4};
use std::collections::HashSet;
use transform_gizmo_egui::{
    enum_set, math::Transform as GizmoTransform, mint, Gizmo, GizmoConfig, GizmoExt, GizmoMode,
    GizmoOrientation,
};

const FOV_Y: f32 = 1.04; // ~60°

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolMode {
    Translate,
    Rotate,
    Scale,
    Universal,
}

impl ToolMode {
    pub fn label(self) -> &'static str {
        match self {
            ToolMode::Translate => "Mover (W)",
            ToolMode::Rotate => "Rotar (E)",
            ToolMode::Scale => "Escalar (R)",
            ToolMode::Universal => "Universal (T)",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PipSource {
    TopDown,
    FromSpawn,
    FromGoal,
    TimelineCam,
}

impl PipSource {
    pub const ALL: &'static [PipSource] = &[
        PipSource::TopDown,
        PipSource::FromSpawn,
        PipSource::FromGoal,
        PipSource::TimelineCam,
    ];

    pub fn label(self) -> &'static str {
        match self {
            PipSource::TopDown => "Sup",
            PipSource::FromSpawn => "Inicio",
            PipSource::FromGoal => "Meta",
            PipSource::TimelineCam => "Cine",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PlaytestAudioEvent {
    Jump,
    Coin,
    Goal,
}

pub enum ViewportAction {
    SelectSingle(Option<PickTarget>),
    ToggleObject(usize),
    SelectBox(Vec<usize>, bool),
    StampAt([f64; 3]),
    ContextRequest(Pos2, [f64; 3]),
    PaintMaterial(usize),
    EyedropMaterial(usize),
    PaintSurface(usize),
    ScatterAt(Vec3),
    SculptAt(Vec3),
    VoxelPlace(Vec3),
    VoxelErase(usize),
    TerrainSculptAt(Vec3),
    MeshEditPick(Vec3, Vec3, bool),
    CaptureRequested,
}

#[derive(Clone, Copy, Debug)]
struct CameraGoal {
    target: Vec3,
    yaw: f32,
    pitch: f32,
    distance: f32,
}

pub struct OrbitFlyCamera {
    pub yaw: f32,
    pub pitch: f32,
    pub distance: f32,
    pub target: Vec3,
    pub ortho: bool,
    goal: Option<CameraGoal>,
}

impl Default for OrbitFlyCamera {
    fn default() -> Self {
        Self {
            yaw: 0.58,
            pitch: 0.42,
            distance: 24.0,
            target: Vec3::new(0.0, 1.5, -8.0),
            ortho: false,
            goal: None,
        }
    }
}

impl OrbitFlyCamera {
    pub fn reset_to_scene(&mut self, center: Vec3, radius: f32) {
        self.yaw = 0.58;
        self.pitch = 0.42;
        self.target = center;
        self.distance = (radius * 1.9).clamp(6.0, 110.0);
        self.goal = None;
    }

    pub fn smooth_to(&mut self, target: Vec3, yaw: f32, pitch: f32, distance: f32) {
        self.goal = Some(CameraGoal {
            target,
            yaw,
            pitch: pitch.clamp(-1.48, 1.48),
            distance: distance.clamp(1.5, 180.0),
        });
    }

    pub fn frame(&mut self, center: Vec3, radius: f32) {
        self.smooth_to(center, self.yaw, self.pitch, (radius * 2.6).clamp(3.2, 120.0));
    }

    pub fn set_preset(&mut self, yaw: f32, pitch: f32) {
        self.smooth_to(self.target, yaw, pitch, self.distance);
    }

    pub fn tick(&mut self, dt: f32) -> bool {
        let Some(goal) = self.goal else { return false };
        let k = 1.0 - (-12.0 * dt).exp();
        self.target = self.target.lerp(goal.target, k);
        // Interpolación angular más corta para yaw
        let mut dyaw = goal.yaw - self.yaw;
        while dyaw > std::f32::consts::PI {
            dyaw -= std::f32::consts::TAU;
        }
        while dyaw < -std::f32::consts::PI {
            dyaw += std::f32::consts::TAU;
        }
        self.yaw += dyaw * k;
        self.pitch += (goal.pitch - self.pitch) * k;
        self.distance += (goal.distance - self.distance) * k;

        let done = (self.target - goal.target).length() < 0.02
            && dyaw.abs() < 0.005
            && (self.pitch - goal.pitch).abs() < 0.005
            && (self.distance - goal.distance).abs() < 0.05;
        if done {
            self.target = goal.target;
            self.yaw = goal.yaw;
            self.pitch = goal.pitch;
            self.distance = goal.distance;
            self.goal = None;
            return false;
        }
        true
    }

    pub fn eye(&self) -> Vec3 {
        let cp = self.pitch.cos();
        let sp = self.pitch.sin();
        let cy = self.yaw.cos();
        let sy = self.yaw.sin();
        self.target + Vec3::new(self.distance * cp * sy, self.distance * sp, self.distance * cp * cy)
    }

    pub fn forward(&self) -> Vec3 {
        (self.target - self.eye()).normalize_or_zero()
    }

    pub fn view_matrix(&self) -> Mat4 {
        Mat4::look_at_rh(self.eye(), self.target, Vec3::Y)
    }

    fn ortho_half_extents(&self, aspect: f32) -> (f32, f32) {
        let hh = (self.distance * (FOV_Y * 0.5).tan()).max(0.5);
        (hh * aspect.max(0.1), hh)
    }

    /// Proyección con profundidad `[0, 1]` para `wgpu`.
    pub fn proj_matrix_wgpu(&self, aspect: f32) -> Mat4 {
        if self.ortho {
            let (hw, hh) = self.ortho_half_extents(aspect);
            Mat4::orthographic_rh(-hw, hw, -hh, hh, -120.0, 400.0)
        } else {
            Mat4::perspective_rh(FOV_Y, aspect.max(0.1), 0.1, 400.0)
        }
    }

    /// Proyección con profundidad `[-1, 1]` para `transform-gizmo-egui`.
    pub fn proj_matrix_gl(&self, aspect: f32) -> Mat4 {
        if self.ortho {
            let (hw, hh) = self.ortho_half_extents(aspect);
            Mat4::orthographic_rh_gl(-hw, hw, -hh, hh, -120.0, 400.0)
        } else {
            Mat4::perspective_rh_gl(FOV_Y, aspect.max(0.1), 0.1, 400.0)
        }
    }

    pub fn view_proj_wgpu(&self, aspect: f32) -> Mat4 {
        self.proj_matrix_wgpu(aspect) * self.view_matrix()
    }

    pub fn orbit(&mut self, dx: f32, dy: f32) {
        self.goal = None;
        self.yaw -= dx * 0.0075;
        self.pitch = (self.pitch + dy * 0.0075).clamp(-1.48, 1.48);
    }

    pub fn pan(&mut self, dx: f32, dy: f32) {
        self.goal = None;
        let view = self.view_matrix();
        let right = Vec3::new(view.x_axis.x, view.y_axis.x, view.z_axis.x);
        let up = Vec3::new(view.x_axis.y, view.y_axis.y, view.z_axis.y);
        let scale = self.distance * 0.0017;
        self.target -= right * (dx * scale);
        self.target += up * (dy * scale);
    }

    pub fn fly(&mut self, fwd: f32, right_amt: f32, up_amt: f32, speed: f32) {
        self.goal = None;
        let forward = self.forward();
        let right = forward.cross(Vec3::Y).normalize_or_zero();
        let delta = (forward * fwd + right * right_amt + Vec3::Y * up_amt) * speed;
        self.target += delta;
    }

    pub fn zoom(&mut self, scroll_y: f32) {
        self.goal = None;
        self.distance = (self.distance * (-scroll_y * 0.0016).exp()).clamp(1.5, 180.0);
    }

    pub fn ray_from_screen(&self, rect: Rect, pos: Pos2) -> (Vec3, Vec3) {
        let nx = ((pos.x - rect.left()) / rect.width().max(1.0)) * 2.0 - 1.0;
        let ny = 1.0 - ((pos.y - rect.top()) / rect.height().max(1.0)) * 2.0;
        let aspect = rect.width() / rect.height().max(1.0);
        let inv_vp = self.view_proj_wgpu(aspect).inverse();
        let near = inv_vp * Vec4::new(nx, ny, 0.0, 1.0);
        let far = inv_vp * Vec4::new(nx, ny, 1.0, 1.0);
        let o = near.truncate() / near.w;
        let f = far.truncate() / far.w;
        (o, (f - o).normalize_or_zero())
    }
}

pub struct ViewportState {
    pub camera: OrbitFlyCamera,
    pub gizmo: Gizmo,
    pub tool: ToolMode,
    pub local_space: bool,
    pub snapping: bool,
    pub snap_distance: f32,
    pub snap_angle_deg: f32,
    pub show_grid: bool,
    pub show_shadows: bool,
    pub show_colliders: bool,
    pub show_markers: bool,
    pub show_microgrid: bool,
    pub show_jump_rings: bool,
    pub show_scale_ref: bool,
    pub show_clouds: bool,
    pub show_water: bool,
    pub water_level: f32,
    pub show_point_lights: bool,
    pub turntable: bool,
    pub wireframe_overlay: bool,
    pub minimap_zoom: f32,
    pub shading_mode: ShadingMode,
    pub sim_playing: bool,
    pub sim_time: f32,
    pub fly_speed: f32,
    pub measure: MeasureState,
    pub brush: BrushState,
    pub sculpt: SculptState,
    pub spline: SplineState,
    pub playtest: PlaytestState,
    pub show_minimap: bool,
    pub show_pip: bool,
    pub pip_source: PipSource,
    pub weather: WeatherState,
    pub post_fx: PostFxConfig,
    pub procedural_tex: f32,
    pub compare_mode: Option<ShadingMode>,
    pub split_x_norm: f32,
    pub show_world_labels: bool,
    pub show_camera_rail: bool,
    pub show_letterbox: bool,
    pub show_rule_of_thirds: bool,
    pub timeline_camera_samples: Vec<(Vec3, Vec3)>,
    pub voxel: VoxelState,
    pub symmetry: SymmetryMode,
    pub light_studio: LightStudioState,
    pub hover_normal: Option<Vec3>,
    pub frame_times_ms: VecDeque<f32>,
    pub show_perf_overlay: bool,
    pub last_weather_particles: usize,
    pub last_point_lights: usize,
    pub hover_world: Option<Vec3>,
    pub hdri_enabled: bool,
    pub hdri_exposure: f32,
    pub normal_strength: f32,
    pub tex_blend: f32,
    pub show_audio_gizmos: bool,
    pub show_navmesh: bool,
    pub editor_nav_grid: Option<NavGrid>,
    pub game_screen: GameScreenState,
    pub standalone_mode: bool,
    pub has_next_level: bool,
    pub terrain_sculpt_active: bool,
    pub terrain_brush: HeightmapBrush,
    pub terrain_brush_radius: f32,
    pub terrain_brush_strength: f32,
    pub terrain_flatten_y: f32,
    pub terrain_hover_hit: Option<Vec3>,
    pub mesh_edit: MeshEditState,
    pub particle_runtime: ParticleRuntime,
    pub audio_events: Vec<PlaytestAudioEvent>,
    pub last_rect: Option<Rect>,
    pub mesh_cache: MeshAssetCache,
    imported_meshes_snapshot: HashMap<String, ImportedMesh>,
    tex_slots: HashMap<String, (u32, u32, [f32; 2])>,
    uploaded_albedo_paths: HashMap<String, u32>,
    uploaded_normal_paths: HashMap<String, u32>,
    uploaded_hdri_path: Option<String>,
    clock_sec: f32,
    smooth_dt: f32,
    gpu: Option<GpuViewport>,
    cached_mesh: SceneMeshData,
    mesh_dirty: bool,
    gizmo_dragging: bool,
    marquee_start: Option<Pos2>,
    marquee_cur: Option<Pos2>,
    right_drag_accum: f32,
}

impl ViewportState {
    pub fn new(render_state: Option<egui_wgpu::RenderState>) -> Self {
        let gpu = render_state.map(GpuViewport::new);
        Self {
            camera: OrbitFlyCamera::default(),
            gizmo: Gizmo::default(),
            tool: ToolMode::Translate,
            local_space: false,
            snapping: false,
            snap_distance: 0.5,
            snap_angle_deg: 15.0,
            show_grid: true,
            show_shadows: true,
            show_colliders: false,
            show_markers: true,
            show_microgrid: true,
            show_jump_rings: false,
            show_scale_ref: false,
            show_clouds: true,
            show_water: false,
            water_level: -0.35,
            show_point_lights: true,
            turntable: false,
            wireframe_overlay: false,
            minimap_zoom: 1.0,
            shading_mode: ShadingMode::Pbr,
            sim_playing: false,
            sim_time: 0.0,
            fly_speed: 1.0,
            measure: MeasureState::default(),
            brush: BrushState::default(),
            sculpt: SculptState::default(),
            spline: SplineState::default(),
            playtest: PlaytestState::default(),
            show_minimap: true,
            show_pip: false,
            pip_source: PipSource::TopDown,
            weather: WeatherState::default(),
            post_fx: PostFxConfig::default(),
            procedural_tex: 0.75,
            compare_mode: None,
            split_x_norm: 0.5,
            show_world_labels: true,
            show_camera_rail: true,
            show_letterbox: false,
            show_rule_of_thirds: false,
            timeline_camera_samples: Vec::new(),
            voxel: VoxelState::default(),
            symmetry: SymmetryMode::Off,
            light_studio: LightStudioState::default(),
            hover_normal: None,
            frame_times_ms: VecDeque::with_capacity(96),
            show_perf_overlay: false,
            last_weather_particles: 0,
            last_point_lights: 0,
            hover_world: None,
            hdri_enabled: false,
            hdri_exposure: 1.0,
            normal_strength: 1.0,
            tex_blend: 1.0,
            show_audio_gizmos: true,
            show_navmesh: false,
            editor_nav_grid: None,
            game_screen: GameScreenState::Playing,
            standalone_mode: false,
            has_next_level: false,
            terrain_sculpt_active: false,
            terrain_brush: HeightmapBrush::Raise,
            terrain_brush_radius: 6.5,
            terrain_brush_strength: 0.9,
            terrain_flatten_y: 0.0,
            terrain_hover_hit: None,
            mesh_edit: MeshEditState::default(),
            particle_runtime: ParticleRuntime::default(),
            audio_events: Vec::new(),
            last_rect: None,
            mesh_cache: MeshAssetCache::default(),
            imported_meshes_snapshot: HashMap::new(),
            tex_slots: HashMap::new(),
            uploaded_albedo_paths: HashMap::new(),
            uploaded_normal_paths: HashMap::new(),
            uploaded_hdri_path: None,
            clock_sec: 0.0,
            smooth_dt: 1.0 / 60.0,
            gpu,
            cached_mesh: SceneMeshData::default(),
            mesh_dirty: true,
            gizmo_dragging: false,
            marquee_start: None,
            marquee_cur: None,
            right_drag_accum: 0.0,
        }
    }

    pub fn mark_dirty(&mut self) {
        self.mesh_dirty = true;
    }

    pub fn invalidate_texture_uploads(&mut self) {
        self.uploaded_albedo_paths.clear();
        self.uploaded_normal_paths.clear();
        self.uploaded_hdri_path = None;
        self.tex_slots.clear();
        self.mesh_dirty = true;
    }

    pub fn sync_asset_caches(
        &mut self,
        doc: &SceneDocument,
        project_root: Option<&Path>,
        engine_root: &Path,
    ) -> Vec<String> {
        let mut errs = Vec::new();
        let resolve = |rel: &str| -> std::path::PathBuf {
            let p = Path::new(rel);
            if p.is_absolute() && p.exists() {
                return p.to_path_buf();
            }
            if let Some(pr) = project_root {
                let c = pr.join(p);
                if c.exists() {
                    return c;
                }
            }
            engine_root.join(p)
        };

        // 1. Mallas 3D importadas
        self.imported_meshes_snapshot.clear();
        for (obj_name, binding) in &doc.studio.mesh_bindings {
            if binding.asset_path.is_empty() {
                continue;
            }
            let full = resolve(&binding.asset_path);
            match self.mesh_cache.get_or_load(&full) {
                Ok(m) => {
                    self.imported_meshes_snapshot.insert(obj_name.clone(), m.clone());
                }
                Err(e) => errs.push(format!("Malla '{obj_name}': {e}")),
            }
        }

        // 2. Texturas PBR (hasta 15 capas de albedo + 15 de normal map)
        self.tex_slots.clear();
        if let Some(gpu) = &self.gpu {
            for (mat_name, bind) in &doc.studio.material_textures {
                let mut a_layer = 0u32;
                let mut n_layer = 0u32;
                if let Some(ap) = bind.albedo_path.as_deref().filter(|s| !s.is_empty()) {
                    if let Some(&existing) = self.uploaded_albedo_paths.get(ap) {
                        a_layer = existing;
                    } else if self.uploaded_albedo_paths.len() < 15 {
                        let full = resolve(ap);
                        match load_image(&full) {
                            Ok(img) => {
                                let r = resize_rgba(&img, 512, 512);
                                let slot = (self.uploaded_albedo_paths.len() + 1) as u32;
                                gpu.upload_pbr_layer(slot, false, &r.rgba);
                                self.uploaded_albedo_paths.insert(ap.to_string(), slot);
                                a_layer = slot;
                            }
                            Err(e) => errs.push(format!("Albedo '{mat_name}': {e}")),
                        }
                    }
                }
                if let Some(np) = bind.normal_path.as_deref().filter(|s| !s.is_empty()) {
                    if let Some(&existing) = self.uploaded_normal_paths.get(np) {
                        n_layer = existing;
                    } else if self.uploaded_normal_paths.len() < 15 {
                        let full = resolve(np);
                        match load_image(&full) {
                            Ok(img) => {
                                let r = resize_rgba(&img, 512, 512);
                                let slot = (self.uploaded_normal_paths.len() + 1) as u32;
                                gpu.upload_pbr_layer(slot, true, &r.rgba);
                                self.uploaded_normal_paths.insert(np.to_string(), slot);
                                n_layer = slot;
                            }
                            Err(e) => errs.push(format!("Normal '{mat_name}': {e}")),
                        }
                    }
                }
                if a_layer > 0 || n_layer > 0 {
                    self.tex_slots.insert(mat_name.clone(), (a_layer, n_layer, bind.uv_scale));
                    self.normal_strength = bind.normal_strength;
                    self.tex_blend = bind.tex_blend;
                }
            }

            // 3. Cielo HDRI
            if let Some(hp) = doc.studio.hdri_sky_path.as_deref().filter(|s| !s.is_empty()) {
                if self.uploaded_hdri_path.as_deref() != Some(hp) {
                    let full = resolve(hp);
                    match load_image(&full) {
                        Ok(img) => {
                            let r = resize_rgba(&img, 1024, 512);
                            gpu.upload_hdri_sky(&r.rgba);
                            self.uploaded_hdri_path = Some(hp.to_string());
                            self.hdri_enabled = true;
                        }
                        Err(e) => errs.push(format!("HDRI: {e}")),
                    }
                } else {
                    self.hdri_enabled = true;
                }
                self.hdri_exposure = doc.studio.hdri_exposure;
            } else {
                self.hdri_enabled = false;
                self.uploaded_hdri_path = None;
            }
        }
        self.mesh_dirty = true;
        errs
    }

    pub fn msaa_samples(&self) -> u32 {
        self.gpu.as_ref().map(|g| g.sample_count()).unwrap_or(0)
    }

    pub fn capture_viewport_rgba(&self) -> Result<(u32, u32, Vec<u8>), String> {
        let gpu = self
            .gpu
            .as_ref()
            .ok_or_else(|| "viewport GPU no inicializado".to_string())?;
        gpu.capture_rgba()
    }

    pub fn shutdown(&mut self) {
        if let Some(gpu) = &mut self.gpu {
            gpu.shutdown();
        }
    }

    pub fn current_mesh(&self) -> &SceneMeshData {
        &self.cached_mesh
    }

    /// Renderiza y captura un fotograma GPU desde un ángulo orbital específico (para secuencia 360°).
    pub fn capture_at_camera(
        &mut self,
        doc: &SceneDocument,
        hidden: &HashSet<String>,
        target: Vec3,
        yaw: f32,
        pitch: f32,
        distance: f32,
    ) -> Result<(u32, u32, Vec<u8>), String> {
        let (pt, py, pp, pd) = (self.camera.target, self.camera.yaw, self.camera.pitch, self.camera.distance);
        self.camera.target = target;
        self.camera.yaw = yaw;
        self.camera.pitch = pitch;
        self.camera.distance = distance;
        let res = self.capture_at_yaw(doc, hidden, yaw);
        self.camera.target = pt;
        self.camera.yaw = py;
        self.camera.pitch = pp;
        self.camera.distance = pd;
        res
    }

    pub fn capture_at_yaw(
        &mut self,
        doc: &SceneDocument,
        hidden: &HashSet<String>,
        yaw: f32,
    ) -> Result<(u32, u32, Vec<u8>), String> {
        let prev_yaw = self.camera.yaw;
        self.camera.yaw = yaw;
        let aspect = (self.gpu.as_ref().map(|_| 16.0 / 9.0)).unwrap_or(1.77);
        let vp = self.camera.view_proj_wgpu(aspect);
        let eye = self.camera.eye();
        let lights = if self.show_point_lights {
            collect_scene_point_lights(doc, hidden, Some(self.clock_sec))
        } else {
            Vec::new()
        };
        let res = if let Some(gpu) = &mut self.gpu {
            gpu.render(
                vp,
                eye,
                self.cached_mesh.scene_center,
                self.cached_mesh.scene_radius,
                &doc.environment,
                self.shading_mode,
                self.show_shadows,
                self.show_microgrid,
                self.clock_sec,
                self.show_clouds,
                self.show_water,
                self.water_level,
                &lights,
                RenderFx {
                    post: self.post_fx,
                    procedural_tex: self.procedural_tex,
                    compare_mode: self.compare_mode,
                    split_x_ndc: self.split_x_norm * 2.0 - 1.0,
                    hdri_enabled: self.hdri_enabled,
                    hdri_exposure: self.hdri_exposure,
                    normal_strength: self.normal_strength,
                    tex_blend: self.tex_blend,
                },
            );
            gpu.capture_rgba()
        } else {
            Err("viewport GPU no inicializado".into())
        };
        self.camera.yaw = prev_yaw;
        res
    }
}

pub struct ViewportOutcome {
    pub action: Option<ViewportAction>,
    pub drag_started: bool,
    pub objects_transformed: Vec<(usize, [f64; 3], [f64; 3], [f64; 3])>,
    pub marker_transformed: Option<(PickTarget, [f64; 3])>,
    pub hud_action: Option<HudOverlayAction>,
}

fn object_transform(obj: &crate::scene::SceneObject) -> GizmoTransform {
    let q = object_rotation(obj.rotation);
    GizmoTransform::from_scale_rotation_translation(
        DVec3::new(obj.size[0], obj.size[1], obj.size[2]),
        DQuat::from_xyzw(q.x as f64, q.y as f64, q.z as f64, q.w as f64),
        DVec3::new(obj.center[0], obj.center[1], obj.center[2]),
    )
}

fn marker_transform(doc: &SceneDocument, target: PickTarget) -> Option<GizmoTransform> {
    let pos = match target {
        PickTarget::Spawn => doc.gameplay.spawn,
        PickTarget::Goal => doc.gameplay.goal,
        PickTarget::Entity(i) => doc.entities.get(i)?.position,
        PickTarget::EntityTarget(i) => doc.entities.get(i)?.target,
        PickTarget::Object(_) => return None,
    };
    Some(GizmoTransform::from_scale_rotation_translation(
        DVec3::ONE,
        DQuat::IDENTITY,
        DVec3::new(pos[0], pos[1], pos[2]),
    ))
}

fn draw_orientation_gizmo(ui: &mut egui::Ui, rect: Rect, camera: &mut OrbitFlyCamera) -> bool {
    let size = 72.0;
    let center = Pos2::new(rect.right() - size * 0.5 - 12.0, rect.top() + 50.0 + size * 0.5);
    let gizmo_rect = Rect::from_center_size(center, egui::vec2(size, size));
    let painter = ui.painter_at(gizmo_rect.expand(12.0));
    painter.circle_filled(center, 33.0, Color32::from_rgba_unmultiplied(17, 17, 19, 205));
    painter.circle_stroke(center, 33.0, Stroke::new(1.0_f32, theme::BORDER));

    let view = camera.view_matrix();
    let axes: [(Vec3, &str, Color32, f32, f32); 3] = [
        (Vec3::X, "X", theme::AXIS_X, std::f32::consts::FRAC_PI_2, 0.04),
        (Vec3::Y, "Y", theme::AXIS_Y, 0.0, 1.46),
        (Vec3::Z, "Z", theme::AXIS_Z, 0.0, 0.04),
    ];

    let mut items: Vec<(f32, Pos2, &str, Color32, f32, f32)> = axes
        .iter()
        .map(|&(axis, lbl, col, yaw, pitch)| {
            let v = view.transform_vector3(axis);
            let p = Pos2::new(center.x + v.x * 23.0, center.y - v.y * 23.0);
            (v.z, p, lbl, col, yaw, pitch)
        })
        .collect();
    items.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));

    let pointer_pos = ui.input(|i| i.pointer.hover_pos());
    let clicked = ui.input(|i| i.pointer.primary_clicked());
    let mut consumed = false;

    for (_, p, lbl, col, yaw, pitch) in items {
        painter.line_segment([center, p], Stroke::new(2.0_f32, col));
        let hovered = pointer_pos.is_some_and(|mp| mp.distance(p) <= 9.5);
        painter.circle_filled(p, if hovered { 9.0 } else { 7.5 }, col);
        painter.text(
            p,
            egui::Align2::CENTER_CENTER,
            lbl,
            egui::FontId::proportional(10.0),
            Color32::WHITE,
        );
        if hovered && clicked {
            camera.set_preset(yaw, pitch);
            consumed = true;
        }
    }
    consumed
}

impl ViewportState {
    #[allow(clippy::too_many_arguments)]
    pub fn show(
        &mut self,
        ui: &mut egui::Ui,
        doc: &SceneDocument,
        primary: Option<PickTarget>,
        selected_objects: &HashSet<usize>,
        hidden: &HashSet<String>,
        locked: &HashSet<String>,
        allow_hotkeys: bool,
    ) -> ViewportOutcome {
        let dt = ui.input(|i| i.unstable_dt).clamp(0.001, 0.05);
        self.smooth_dt = self.smooth_dt * 0.9 + dt * 0.1;
        self.frame_times_ms.push_back(dt * 1000.0);
        if self.frame_times_ms.len() > 90 {
            self.frame_times_ms.pop_front();
        }
        self.clock_sec += dt;
        if self.turntable && !self.playtest.active {
            self.camera.yaw += 0.35 * dt;
            ui.ctx().request_repaint();
        }
        if self.show_water || self.show_clouds || self.weather.kind != WeatherKind::Clear {
            ui.ctx().request_repaint();
        }
        if !doc.studio.particle_emitters.is_empty() && doc.studio.particle_emitters.iter().any(|e| e.enabled) {
            self.particle_runtime.step(&doc.studio.particle_emitters, dt);
            self.mesh_dirty = true;
            ui.ctx().request_repaint();
        } else if self.particle_runtime.active_count() > 0 {
            self.particle_runtime.clear();
            self.mesh_dirty = true;
        }
        if self.camera.tick(dt) {
            ui.ctx().request_repaint();
        }
        if self.playtest.active && self.game_screen == GameScreenState::Playing {
            let right_down = ui.input(|i| i.pointer.secondary_down());
            let (mut fwd, mut right_m, mut jump, mut jump_held, mut dash, mut slam, mut restart, mut toggle_fp, mut toggle_slow, mut warp_cp, mut grapple_req, mut attack_p, mut interact_p) =
                (0.0, 0.0, false, false, false, false, false, false, false, false, false, false, false);
            if !right_down {
                ui.input(|i| {
                    if i.key_down(egui::Key::W) || i.key_down(egui::Key::ArrowUp) { fwd += 1.0; }
                    if i.key_down(egui::Key::S) || i.key_down(egui::Key::ArrowDown) { fwd -= 1.0; }
                    if i.key_down(egui::Key::D) || i.key_down(egui::Key::ArrowRight) { right_m += 1.0; }
                    if i.key_down(egui::Key::A) || i.key_down(egui::Key::ArrowLeft) { right_m -= 1.0; }
                    if i.key_pressed(egui::Key::Space) { jump = true; }
                    if i.key_down(egui::Key::Space) { jump_held = true; }
                    if i.key_pressed(egui::Key::R) { restart = true; }
                    if i.key_pressed(egui::Key::V) { toggle_fp = true; }
                    if i.key_pressed(egui::Key::Q) { toggle_slow = true; }
                    if i.key_pressed(egui::Key::Tab) { warp_cp = true; }
                    if i.key_pressed(egui::Key::G) { grapple_req = true; }
                    if i.key_pressed(egui::Key::J) { attack_p = true; }
                    if i.key_pressed(egui::Key::E) { interact_p = true; }
                    if i.key_pressed(egui::Key::C) || i.modifiers.ctrl { slam = true; }
                    if i.modifiers.shift { dash = true; }
                });
            }
            if toggle_fp {
                self.playtest.first_person = !self.playtest.first_person;
            }
            if toggle_slow {
                self.playtest.slow_mo = !self.playtest.slow_mo;
            }
            if warp_cp {
                self.playtest.warp_next_checkpoint(doc);
            }
            if restart {
                self.playtest.restart(doc);
            } else {
                let grapple_target = if grapple_req {
                    self.hover_world.or_else(|| {
                        let ro = self.camera.eye();
                        let rd = self.camera.forward();
                        raycast_surface(doc, ro, rd, hidden, &HashSet::new()).map(|(p, _)| p)
                    })
                } else {
                    None
                };
                let prev_coins = self.playtest.collected_coins.len();
                let prev_won = self.playtest.reached_goal;
                let prev_grounded = self.playtest.grounded;
                let cam_fwd = self.camera.forward();
                let cam_fwd_xz = Vec3::new(cam_fwd.x, 0.0, cam_fwd.z).normalize_or_zero();
                let cam_right_xz = cam_fwd_xz.cross(Vec3::Y).normalize_or_zero();
                self.playtest.step(
                    doc,
                    hidden,
                    PlaytestInput {
                        move_fwd: fwd,
                        move_right: right_m,
                        jump_pressed: jump,
                        jump_held,
                        dash_pressed: dash,
                        slam_pressed: slam,
                        grapple_target,
                        attack_pressed: attack_p,
                        interact_pressed: interact_p,
                        cam_forward_xz: cam_fwd_xz,
                        cam_right_xz,
                    },
                    dt,
                );
                if jump && prev_grounded {
                    self.audio_events.push(PlaytestAudioEvent::Jump);
                }
                if self.playtest.collected_coins.len() > prev_coins {
                    self.audio_events.push(PlaytestAudioEvent::Coin);
                }
                if self.playtest.reached_goal && !prev_won {
                    self.audio_events.push(PlaytestAudioEvent::Goal);
                    if self.standalone_mode || doc.studio.hud.show_main_menu_in_game {
                        self.game_screen = GameScreenState::Victory;
                    }
                }
                if self.playtest.defeated {
                    self.game_screen = GameScreenState::Defeat;
                }
            }
            let follow_k = (1.0 - (-8.0 * dt).exp()).clamp(0.05, 0.45);
            if self.playtest.first_person {
                self.camera.target = self.playtest.pos + Vec3::Y * 0.65;
                self.camera.distance = 1.6;
            } else {
                self.camera.target = self
                    .camera
                    .target
                    .lerp(self.playtest.pos + Vec3::Y * 0.55, follow_k);
            }
            self.mesh_dirty = true;
            ui.ctx().request_repaint();
        } else if self.sim_playing {
            self.sim_time += dt;
            self.mesh_dirty = true;
            ui.ctx().request_repaint();
        }

        if self.mesh_dirty || self.weather.kind != WeatherKind::Clear {
            if self.mesh_dirty {
                let spline_preview = if self.spline.active || !self.spline.points.is_empty() {
                    Some((self.spline.points.as_slice(), self.spline.sample_curve(12)))
                } else {
                    None
                };
                let playtest_player = self
                    .playtest
                    .active
                    .then_some((self.playtest.pos, self.playtest.yaw, self.playtest.reached_goal));
                let active_sim_time = if self.playtest.active {
                    Some(self.playtest.sim_time)
                } else if self.sim_playing {
                    Some(self.sim_time)
                } else {
                    None
                };
                let scale_ref_pos = match primary {
                    Some(PickTarget::Object(idx)) => doc
                        .objects
                        .get(idx)
                        .map(|o| {
                            Vec3::new(
                                (o.center[0] + o.size[0] * 0.5 + 1.0) as f32,
                                (o.center[1] - o.size[1] * 0.5) as f32,
                                o.center[2] as f32,
                            )
                        })
                        .unwrap_or(self.camera.target),
                    _ => Vec3::new(self.camera.target.x, 0.0, self.camera.target.z),
                };
                let brush_reticle = self.hover_world.and_then(|hp| {
                    if self.sculpt.tool != SculptTool::None {
                        Some((hp, self.sculpt.radius, [0.96, 0.65, 0.14, 0.95]))
                    } else if self.brush.mode == BrushMode::Scatter {
                        Some((hp, self.brush.scatter_spacing * 0.5, [0.36, 0.88, 0.56, 0.92]))
                    } else if self.spline.active {
                        Some((hp, 0.55, [1.0, 0.86, 0.34, 0.92]))
                    } else {
                        None
                    }
                });
                self.cached_mesh = build_scene_mesh(
                    doc,
                    primary,
                    hidden,
                    BuildOptions {
                        show_grid: self.show_grid,
                        show_colliders: self.show_colliders,
                        show_markers: self.show_markers,
                        wireframe_overlay: self.wireframe_overlay,
                        sim_time: active_sim_time,
                        selected_objects,
                        measure_points: self.measure.pair(),
                        spline_preview,
                        playtest_player,
                        playtest_trail: &self.playtest.trail,
                        show_jump_rings: self.show_jump_rings,
                        show_scale_ref: self.show_scale_ref,
                        scale_ref_pos,
                        brush_reticle,
                        camera_rail: if self.show_camera_rail && self.timeline_camera_samples.len() >= 2 {
                            Some(self.timeline_camera_samples.as_slice())
                        } else {
                            None
                        },
                        ghost_pos: if self.playtest.active {
                            self.playtest.sample_ghost(self.playtest.sim_time)
                        } else {
                            None
                        },
                        voxel_preview: if self.voxel.active && !self.playtest.active {
                            self.voxel.hover_cell.map(|(c, sz)| (c, sz, self.voxel.brush == VoxelBrush::Erase))
                        } else {
                            None
                        },
                        studio_lights: &self.light_studio.lights,
                        player_gliding: self.playtest.active && self.playtest.gliding,
                        symmetry_mode: self.symmetry,
                        grapple_line: if self.playtest.active {
                            self.playtest.grapple_anchor.map(|a| (self.playtest.pos, a))
                        } else {
                            None
                        },
                        playtest_particles: if self.playtest.active {
                            &self.playtest.particles
                        } else {
                            &[]
                        },
                        imported_meshes: Some(&self.imported_meshes_snapshot),
                        tex_slots: Some(&self.tex_slots),
                        audio_emitters: &doc.studio.audio_emitters,
                        show_audio_gizmos: self.show_audio_gizmos && !self.playtest.active,
                        mesh_edit: self.mesh_edit.active.then_some(&self.mesh_edit),
                        particle_runtime: (self.particle_runtime.active_count() > 0)
                            .then_some((&self.particle_runtime, self.camera.eye())),
                        terrain_reticle: if self.terrain_sculpt_active && !self.playtest.active {
                            self.terrain_hover_hit.map(|h| (h, self.terrain_brush_radius))
                        } else {
                            None
                        },
                        show_navmesh: self.show_navmesh,
                        nav_grid: if self.playtest.active {
                            Some(&self.playtest.nav_grid)
                        } else {
                            self.editor_nav_grid.as_ref()
                        },
                        live_enemies: &self.playtest.enemies,
                        opened_doors: self.playtest.active.then_some(&self.playtest.opened_doors),
                        pressed_switches: self.playtest.active.then_some(&self.playtest.pressed_switches),
                        collected_items: self.playtest.active.then_some(&self.playtest.collected_items),
                        playtest_active: self.playtest.active,
                    },
                );
                self.mesh_dirty = false;
            }
            if self.weather.kind != WeatherKind::Clear {
                let mut frame_mesh = self.cached_mesh.clone();
                self.last_weather_particles = append_weather_lines(
                    &mut frame_mesh.line_vertices,
                    &self.weather,
                    self.camera.target,
                    self.clock_sec,
                );
                if let Some(gpu) = &mut self.gpu {
                    gpu.upload_mesh(&frame_mesh);
                }
            } else {
                self.last_weather_particles = 0;
                if let Some(gpu) = &mut self.gpu {
                    gpu.upload_mesh(&self.cached_mesh);
                }
            }
        }

        let available = ui.available_size();
        let size = egui::vec2(available.x.max(200.0), available.y.max(160.0));
        let (rect, response) = ui.allocate_exact_size(size, Sense::click_and_drag());
        self.last_rect = Some(rect);
        let painter = ui.painter_at(rect);

        let aspect = rect.width() / rect.height().max(1.0);
        let view = self.camera.view_matrix();
        let proj_wgpu = self.camera.proj_matrix_wgpu(aspect);
        let proj_gl = self.camera.proj_matrix_gl(aspect);
        let vp_wgpu = proj_wgpu * view;

        let mut pip_tex_opt: Option<(egui::TextureId, Vec3, Vec3)> = None;
        if let Some(gpu) = &mut self.gpu {
            let ppp = ui.ctx().pixels_per_point();
            let pw = (rect.width() * ppp).round().max(64.0) as u32;
            let ph = (rect.height() * ppp).round().max(64.0) as u32;
            gpu.ensure_size(pw, ph);
            let mut lights = if self.show_point_lights {
                self.light_studio.to_point_lights(self.clock_sec)
            } else {
                Vec::new()
            };
            if self.show_point_lights && lights.len() < 8 {
                for l in collect_scene_point_lights(doc, hidden, Some(self.clock_sec)) {
                    if lights.len() >= 8 {
                        break;
                    }
                    lights.push(l);
                }
            }
            self.last_point_lights = lights.len();
            let fx = RenderFx {
                post: self.post_fx,
                procedural_tex: self.procedural_tex,
                compare_mode: self.compare_mode,
                split_x_ndc: self.split_x_norm * 2.0 - 1.0,
                hdri_enabled: self.hdri_enabled,
                hdri_exposure: self.hdri_exposure,
                normal_strength: self.normal_strength,
                tex_blend: self.tex_blend,
            };
            let tex_id = gpu.render(
                vp_wgpu,
                self.camera.eye(),
                self.cached_mesh.scene_center,
                self.cached_mesh.scene_radius,
                &doc.environment,
                self.shading_mode,
                self.show_shadows,
                self.show_microgrid,
                self.clock_sec,
                self.show_clouds,
                self.show_water,
                self.water_level,
                &lights,
                fx,
            );
            painter.image(
                tex_id,
                rect,
                Rect::from_min_max(Pos2::ZERO, Pos2::new(1.0, 1.0)),
                Color32::WHITE,
            );
            if self.show_pip {
                let (pip_eye, pip_tgt) = match self.pip_source {
                    PipSource::TopDown => {
                        let c = self.cached_mesh.scene_center;
                        let h = (self.cached_mesh.scene_radius * 1.9).max(18.0);
                        (c + Vec3::new(0.0, h, 0.5), c)
                    }
                    PipSource::FromSpawn => {
                        let sp = Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + 2.6, doc.gameplay.spawn[2] as f32);
                        let gp = Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + 1.5, doc.gameplay.goal[2] as f32);
                        (sp, gp)
                    }
                    PipSource::FromGoal => {
                        let gp = Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + 3.2, doc.gameplay.goal[2] as f32);
                        let sp = Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + 1.5, doc.gameplay.spawn[2] as f32);
                        (gp, sp)
                    }
                    PipSource::TimelineCam => {
                        if let Some((e, t)) = self.timeline_camera_samples.first().copied() {
                            (e, t)
                        } else {
                            let c = self.cached_mesh.scene_center;
                            (c + Vec3::new(16.0, 10.0, 16.0), c)
                        }
                    }
                };
                let pip_view = Mat4::look_at_rh(pip_eye, pip_tgt, Vec3::Y);
                let pip_proj = Mat4::perspective_rh(1.0, 16.0 / 9.0, 0.2, 320.0);
                let pip_tid = gpu.render_pip(
                    pip_proj * pip_view,
                    pip_eye,
                    self.cached_mesh.scene_center,
                    self.cached_mesh.scene_radius,
                    &doc.environment,
                    self.shading_mode,
                    self.clock_sec,
                    self.show_clouds,
                    self.show_water,
                    self.water_level,
                    &lights,
                    fx,
                );
                pip_tex_opt = Some((pip_tid, pip_eye, pip_tgt));
            }
        } else {
            painter.rect_filled(rect, 4.0, theme::BG_DEEP);
            painter.text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                "RenderState de wgpu no disponible.\nEjecuta el editor con backend wgpu.",
                egui::FontId::proportional(14.0),
                theme::ACCENT_TEXT,
            );
        }

        // Gizmo 3D interactivo (`transform-gizmo-egui`) — oculto en simulación y regla
        let mut drag_started = false;
        let mut objects_transformed = Vec::new();
        let mut marker_transformed = None;
        let mut gizmo_hovered = false;

        let marker_active = matches!(
            primary,
            Some(
                PickTarget::Spawn
                    | PickTarget::Goal
                    | PickTarget::Entity(_)
                    | PickTarget::EntityTarget(_)
            )
        ) && selected_objects.is_empty();

        if !self.playtest.active
            && !self.sim_playing
            && !self.measure.active
            && !self.spline.active
            && self.sculpt.tool == SculptTool::None
            && self.brush.mode == BrushMode::None
            && !self.terrain_sculpt_active
            && !self.mesh_edit.active
        {
            let view_d = DMat4::from_cols_array(&view.to_cols_array().map(|v| v as f64));
            let proj_d = DMat4::from_cols_array(&proj_gl.to_cols_array().map(|v| v as f64));

            if marker_active {
                if let Some(sel) = primary {
                    if let Some(current_t) = marker_transform(doc, sel) {
                        self.gizmo.update_config(GizmoConfig {
                            view_matrix: mint::RowMatrix4::from(
                                view_d.transpose().to_cols_array_2d(),
                            ),
                            projection_matrix: mint::RowMatrix4::from(
                                proj_d.transpose().to_cols_array_2d(),
                            ),
                            viewport: rect,
                            modes: enum_set!(
                                GizmoMode::TranslateX
                                    | GizmoMode::TranslateY
                                    | GizmoMode::TranslateZ
                                    | GizmoMode::TranslateXY
                                    | GizmoMode::TranslateXZ
                                    | GizmoMode::TranslateYZ
                            ),
                            orientation: GizmoOrientation::Global,
                            snapping: self.snapping,
                            snap_distance: self.snap_distance,
                            snap_scale: self.snap_distance.max(0.05),
                            snap_angle: self.snap_angle_deg.to_radians(),
                            ..Default::default()
                        });
                        let gizmo_ui = ui.new_child(egui::UiBuilder::new().max_rect(rect));
                        if let Some((_res, new_transforms)) =
                            self.gizmo.interact(&gizmo_ui, &[current_t])
                        {
                            if !self.gizmo_dragging {
                                drag_started = true;
                                self.gizmo_dragging = true;
                            }
                            if let Some(nt) = new_transforms.first() {
                                marker_transformed = Some((
                                    sel,
                                    [nt.translation.x, nt.translation.y, nt.translation.z],
                                ));
                            }
                            gizmo_hovered = true;
                        } else {
                            self.gizmo_dragging = false;
                            gizmo_hovered = self.gizmo.is_focused();
                        }
                    }
                }
            } else {
                let mut active_indices: Vec<usize> = selected_objects
                    .iter()
                    .copied()
                    .filter(|&i| doc.objects.get(i).is_some_and(|o| !locked.contains(&o.name)))
                    .collect();
                active_indices.sort_unstable();
                if !active_indices.is_empty() {
                    let transforms: Vec<GizmoTransform> = active_indices
                        .iter()
                        .map(|&i| object_transform(&doc.objects[i]))
                        .collect();
                    let modes = match self.tool {
                        ToolMode::Translate => enum_set!(
                            GizmoMode::TranslateX
                                | GizmoMode::TranslateY
                                | GizmoMode::TranslateZ
                                | GizmoMode::TranslateXY
                                | GizmoMode::TranslateXZ
                                | GizmoMode::TranslateYZ
                        ),
                        ToolMode::Rotate => enum_set!(
                            GizmoMode::RotateX | GizmoMode::RotateY | GizmoMode::RotateZ
                        ),
                        ToolMode::Scale => enum_set!(
                            GizmoMode::ScaleX
                                | GizmoMode::ScaleY
                                | GizmoMode::ScaleZ
                                | GizmoMode::ScaleUniform
                        ),
                        ToolMode::Universal => GizmoMode::all(),
                    };
                    let orientation = if self.local_space && active_indices.len() == 1 {
                        GizmoOrientation::Local
                    } else {
                        GizmoOrientation::Global
                    };
                    self.gizmo.update_config(GizmoConfig {
                        view_matrix: mint::RowMatrix4::from(
                            view_d.transpose().to_cols_array_2d(),
                        ),
                        projection_matrix: mint::RowMatrix4::from(
                            proj_d.transpose().to_cols_array_2d(),
                        ),
                        viewport: rect,
                        modes,
                        orientation,
                        snapping: self.snapping,
                        snap_distance: self.snap_distance,
                        snap_scale: self.snap_distance.max(0.05),
                        snap_angle: self.snap_angle_deg.to_radians(),
                        ..Default::default()
                    });
                    let gizmo_ui = ui.new_child(egui::UiBuilder::new().max_rect(rect));
                    if let Some((_res, new_transforms)) =
                        self.gizmo.interact(&gizmo_ui, &transforms)
                    {
                        if !self.gizmo_dragging {
                            drag_started = true;
                            self.gizmo_dragging = true;
                        }
                        for (idx, nt) in active_indices.iter().copied().zip(new_transforms.iter()) {
                            let center = [nt.translation.x, nt.translation.y, nt.translation.z];
                            let mut size = [
                                nt.scale.x.max(0.01),
                                nt.scale.y.max(0.01),
                                nt.scale.z.max(0.01),
                            ];
                            if let Some(obj) = doc.objects.get(idx) {
                                if obj.kind == "column" || obj.kind == "cone" {
                                    size[2] = size[0];
                                }
                            }
                            let q = glam::Quat::from_xyzw(
                                nt.rotation.v.x as f32,
                                nt.rotation.v.y as f32,
                                nt.rotation.v.z as f32,
                                nt.rotation.s as f32,
                            )
                            .normalize();
                            let (rz, ry, rx) = q.to_euler(EulerRot::ZYX);
                            let rot_deg = [
                                rx.to_degrees() as f64,
                                ry.to_degrees() as f64,
                                rz.to_degrees() as f64,
                            ];
                            objects_transformed.push((idx, center, rot_deg, size));
                        }
                        gizmo_hovered = true;
                    } else {
                        self.gizmo_dragging = false;
                        gizmo_hovered = self.gizmo.is_focused();
                    }
                } else {
                    self.gizmo_dragging = false;
                }
            }
        } else {
            self.gizmo_dragging = false;
        }

        // Navegación de cámara orbital + vuelo + menú contextual en clic derecho corto
        let right_down = response.dragged_by(egui::PointerButton::Secondary);
        let right_started = response.drag_started_by(egui::PointerButton::Secondary);
        let right_stopped = response.drag_stopped_by(egui::PointerButton::Secondary);
        let shift_down = ui.input(|i| i.modifiers.shift);
        let alt_down = ui.input(|i| i.modifiers.alt);
        if response.hovered() && !gizmo_hovered {
            let scroll = ui.input(|i| i.smooth_scroll_delta.y);
            if scroll.abs() > 0.01 {
                self.camera.zoom(scroll);
            }
        }
        if right_started {
            self.right_drag_accum = 0.0;
        }
        if !gizmo_hovered {
            if right_down && shift_down {
                let d = response.drag_delta();
                self.right_drag_accum += d.length();
                self.camera.pan(d.x, d.y);
            } else if right_down {
                let d = response.drag_delta();
                self.right_drag_accum += d.length();
                if d.length_sq() > 0.0 {
                    self.camera.orbit(d.x, d.y);
                }
                let speed = (if shift_down { 28.0 } else { 11.0 }) * self.fly_speed.clamp(0.25, 4.0) * dt;
                let (mut fwd, mut right_amt, mut up_amt) = (0.0, 0.0, 0.0);
                ui.input(|i| {
                    if i.key_down(egui::Key::W) { fwd += 1.0; }
                    if i.key_down(egui::Key::S) { fwd -= 1.0; }
                    if i.key_down(egui::Key::D) { right_amt += 1.0; }
                    if i.key_down(egui::Key::A) { right_amt -= 1.0; }
                    if i.key_down(egui::Key::E) { up_amt += 1.0; }
                    if i.key_down(egui::Key::Q) { up_amt -= 1.0; }
                });
                if fwd != 0.0 || right_amt != 0.0 || up_amt != 0.0 {
                    self.camera.fly(fwd, right_amt, up_amt, speed);
                    ui.ctx().request_repaint();
                }
            } else if response.dragged_by(egui::PointerButton::Middle) {
                let d = response.drag_delta();
                self.camera.pan(d.x, d.y);
            }
        }

        // Atajos de viewport
        if allow_hotkeys && !right_down {
            if response.hovered() && ui.input(|i| i.key_pressed(egui::Key::Space)) {
                self.sim_playing = !self.sim_playing;
                if !self.sim_playing {
                    self.sim_time = 0.0;
                }
                self.mesh_dirty = true;
            }
            if ui.input(|i| i.key_pressed(egui::Key::M)) {
                self.measure.active = !self.measure.active;
                if !self.measure.active {
                    self.measure.clear();
                }
                self.mesh_dirty = true;
            }
            if ui.input(|i| i.key_pressed(egui::Key::F)) {
                if !selected_objects.is_empty() {
                    let mut min_p = Vec3::splat(f32::INFINITY);
                    let mut max_p = Vec3::splat(f32::NEG_INFINITY);
                    for &idx in selected_objects {
                        if let Some(obj) = doc.objects.get(idx) {
                            let c = Vec3::new(obj.center[0] as f32, obj.center[1] as f32, obj.center[2] as f32);
                            let r = Vec3::new(obj.size[0] as f32, obj.size[1] as f32, obj.size[2] as f32).length() * 0.5;
                            min_p = min_p.min(c - Vec3::splat(r));
                            max_p = max_p.max(c + Vec3::splat(r));
                        }
                    }
                    if min_p.is_finite() {
                        let c = (min_p + max_p) * 0.5;
                        let r = ((max_p - min_p).length() * 0.5).max(1.5);
                        self.camera.frame(c, r);
                    }
                } else {
                    match primary {
                        Some(PickTarget::Spawn) => {
                            let s = doc.gameplay.spawn;
                            self.camera.frame(Vec3::new(s[0] as f32, s[1] as f32, s[2] as f32), 2.5);
                        }
                        Some(PickTarget::Goal) => {
                            let g = doc.gameplay.goal;
                            self.camera.frame(Vec3::new(g[0] as f32, g[1] as f32, g[2] as f32), (doc.gameplay.goal_radius as f32).max(2.5));
                        }
                        Some(PickTarget::Entity(ei)) => {
                            if let Some(ent) = doc.entities.get(ei) {
                                let p = ent.position;
                                self.camera.frame(Vec3::new(p[0] as f32, p[1] as f32, p[2] as f32), 2.0);
                            }
                        }
                        Some(PickTarget::EntityTarget(ei)) => {
                            if let Some(ent) = doc.entities.get(ei) {
                                let p = ent.target;
                                self.camera.frame(Vec3::new(p[0] as f32, p[1] as f32, p[2] as f32), 2.0);
                            }
                        }
                        _ => self.camera.reset_to_scene(
                            self.cached_mesh.scene_center,
                            self.cached_mesh.scene_radius,
                        ),
                    }
                }
            }
        }

        // Gizmo interactivo de orientación 3D (esquina superior derecha)
        let ori_consumed = draw_orientation_gizmo(ui, rect, &mut self.camera);

        let mut action = None;

        // Menú contextual con clic derecho corto
        if (response.secondary_clicked() || (right_stopped && self.right_drag_accum < 4.5))
            && !ori_consumed
        {
            if let Some(pos) = response.interact_pointer_pos().or_else(|| ui.input(|i| i.pointer.hover_pos())) {
                let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                let hit = raycast_surface(doc, ro, rd, hidden, &HashSet::new())
                    .map(|(p, _)| [p.x as f64, p.y as f64, p.z as f64])
                    .unwrap_or([self.camera.target.x as f64, 0.0, self.camera.target.z as f64]);
                action = Some(ViewportAction::ContextRequest(pos, hit));
            }
        }

        // Selección por caja (marquee) con arrastre izquierdo en vacío
        if !ori_consumed
            && !gizmo_hovered
            && !alt_down
            && !self.playtest.active
            && !self.measure.active
            && !self.spline.active
            && self.sculpt.tool == SculptTool::None
            && self.brush.mode == BrushMode::None
        {
            if response.drag_started_by(egui::PointerButton::Primary) {
                if let Some(pos) = response.interact_pointer_pos() {
                    self.marquee_start = Some(pos);
                    self.marquee_cur = Some(pos);
                }
            }
            if let Some(_start) = self.marquee_start {
                if response.dragged_by(egui::PointerButton::Primary) {
                    if let Some(pos) = ui.input(|i| i.pointer.hover_pos()) {
                        self.marquee_cur = Some(pos);
                    }
                }
                if response.drag_stopped_by(egui::PointerButton::Primary) {
                    if let (Some(a), Some(b)) = (self.marquee_start.take(), self.marquee_cur.take()) {
                        let box_rect = Rect::from_two_pos(a, b);
                        if box_rect.width() > 6.0 && box_rect.height() > 6.0 {
                            let mut hits = Vec::new();
                            for (i, obj) in doc.objects.iter().enumerate() {
                                if hidden.contains(&obj.name) || locked.contains(&obj.name) {
                                    continue;
                                }
                                let c = Vec3::new(
                                    obj.center[0] as f32,
                                    obj.center[1] as f32,
                                    obj.center[2] as f32,
                                );
                                if let Some(sp) = project_point(vp_wgpu, rect, c) {
                                    if box_rect.contains(sp) {
                                        hits.push(i);
                                    }
                                }
                            }
                            action = Some(ViewportAction::SelectBox(hits, shift_down));
                        }
                    }
                }
            }
        } else {
            self.marquee_start = None;
            self.marquee_cur = None;
        }

        if let (Some(a), Some(b)) = (self.marquee_start, self.marquee_cur) {
            let box_rect = Rect::from_two_pos(a, b);
            painter.rect_filled(box_rect, 2.0, Color32::from_rgba_unmultiplied(245, 158, 11, 38));
            painter.rect_stroke(
                box_rect,
                2.0,
                Stroke::new(1.2_f32, theme::ACCENT),
                StrokeKind::Inside,
            );
        }

        // Pinceles 3D interactivos (Pintar Material / Pintar Física / Dispersar)
        let mut minimap_consumed = false;
        if self.show_minimap && rect.width() > 380.0 && rect.height() > 280.0 {
            let map_sz = 160.0;
            let map_rect = Rect::from_min_size(
                Pos2::new(rect.right() - map_sz - 12.0, rect.bottom() - map_sz - 36.0),
                egui::vec2(map_sz, map_sz),
            );
            let mp = ui.painter_at(map_rect);
            mp.rect_filled(map_rect, 4.0, Color32::from_rgba_unmultiplied(17, 17, 19, 218));
            mp.rect_stroke(
                map_rect,
                4.0,
                Stroke::new(1.0_f32, theme::BORDER),
                StrokeKind::Inside,
            );

            let (mut min_x, mut max_x, mut min_z, mut max_z) = (-18.0_f32, 18.0_f32, -32.0_f32, 16.0_f32);
            for o in &doc.objects {
                min_x = min_x.min((o.center[0] - o.size[0] * 0.5) as f32 - 2.0);
                max_x = max_x.max((o.center[0] + o.size[0] * 0.5) as f32 + 2.0);
                min_z = min_z.min((o.center[2] - o.size[2] * 0.5) as f32 - 2.0);
                max_z = max_z.max((o.center[2] + o.size[2] * 0.5) as f32 + 2.0);
            }
            let span = ((max_x - min_x).max(max_z - min_z).max(16.0)) / self.minimap_zoom.clamp(0.6, 3.0);
            let cx_m = (min_x + max_x) * 0.5;
            let cz_m = (min_z + max_z) * 0.5;
            let to_map = |wx: f32, wz: f32| -> Pos2 {
                let u = 0.5 + (wx - cx_m) / span;
                let v = 0.5 + (wz - cz_m) / span;
                Pos2::new(
                    map_rect.left() + u * map_rect.width(),
                    map_rect.top() + v * map_rect.height(),
                )
            };

            for (idx, o) in doc.objects.iter().enumerate() {
                if hidden.contains(&o.name) {
                    continue;
                }
                let p0 = to_map((o.center[0] - o.size[0] * 0.5) as f32, (o.center[2] - o.size[2] * 0.5) as f32);
                let p1 = to_map((o.center[0] + o.size[0] * 0.5) as f32, (o.center[2] + o.size[2] * 0.5) as f32);
                let col = if selected_objects.contains(&idx) {
                    theme::ACCENT_TEXT
                } else if o.mover.is_some() {
                    theme::INFO
                } else {
                    let mat_i = o.effective_material().min(doc.materials.len().saturating_sub(1));
                    let mc = doc.materials[mat_i].color;
                    Color32::from_rgba_unmultiplied(
                        (mc[0].powf(1.0 / 2.2) * 230.0) as u8,
                        (mc[1].powf(1.0 / 2.2) * 230.0) as u8,
                        (mc[2].powf(1.0 / 2.2) * 230.0) as u8,
                        195,
                    )
                };
                mp.rect_filled(Rect::from_two_pos(p0, p1), 1.0, col);
            }
            for ent in &doc.entities {
                if ent.kind == "coin" {
                    let p = to_map(ent.position[0] as f32, ent.position[2] as f32);
                    mp.circle_filled(p, 2.2, theme::ACCENT_TEXT);
                }
            }
            // Curva spline y estela de playtest sobre el minimapa
            if self.spline.points.len() >= 2 {
                let sc = self.spline.sample_curve(8);
                for w in sc.windows(2) {
                    mp.line_segment(
                        [to_map(w[0].x, w[0].z), to_map(w[1].x, w[1].z)],
                        Stroke::new(1.4_f32, theme::ACCENT),
                    );
                }
            }
            if self.playtest.trail.len() >= 2 {
                for w in self.playtest.trail.windows(2) {
                    mp.line_segment(
                        [to_map(w[0].x, w[0].z), to_map(w[1].x, w[1].z)],
                        Stroke::new(1.2_f32, theme::INFO),
                    );
                }
            }

            let sp = to_map(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[2] as f32);
            let gp = to_map(doc.gameplay.goal[0] as f32, doc.gameplay.goal[2] as f32);
            mp.circle_filled(sp, 3.8, theme::SUCCESS);
            mp.circle_filled(gp, 4.2, theme::ACCENT);

            // Brújula "N" superior
            mp.text(
                Pos2::new(map_rect.center().x, map_rect.top() + 9.0),
                egui::Align2::CENTER_CENTER,
                "N",
                egui::FontId::monospace(10.0),
                theme::TEXT_MUTED,
            );

            // Botones compactos de zoom - / +
            let btn_m = Rect::from_min_size(map_rect.left_top() + egui::vec2(5.0, 5.0), egui::vec2(16.0, 16.0));
            let btn_p = Rect::from_min_size(map_rect.left_top() + egui::vec2(23.0, 5.0), egui::vec2(16.0, 16.0));
            mp.rect_filled(btn_m, 3.0, theme::CONTROL);
            mp.rect_filled(btn_p, 3.0, theme::CONTROL);
            mp.text(btn_m.center(), egui::Align2::CENTER_CENTER, "-", egui::FontId::monospace(11.0), theme::TEXT_PRIMARY);
            mp.text(btn_p.center(), egui::Align2::CENTER_CENTER, "+", egui::FontId::monospace(11.0), theme::TEXT_PRIMARY);

            let cam_p = to_map(self.camera.target.x, self.camera.target.z);
            let eye_p = to_map(self.camera.eye().x, self.camera.eye().z);
            let fwd = (cam_p - eye_p).normalized();
            let dir_pt = cam_p + fwd * 8.0;
            mp.line_segment([cam_p, dir_pt], Stroke::new(1.5_f32, Color32::WHITE));
            mp.circle_filled(cam_p, 2.8, Color32::WHITE);

            if let Some(hpos) = ui.input(|i| i.pointer.hover_pos()) {
                if map_rect.contains(hpos) {
                    let clicked = ui.input(|i| i.pointer.primary_clicked());
                    if clicked && btn_m.contains(hpos) {
                        self.minimap_zoom = (self.minimap_zoom - 0.25).clamp(0.6, 3.0);
                        minimap_consumed = true;
                    } else if clicked && btn_p.contains(hpos) {
                        self.minimap_zoom = (self.minimap_zoom + 0.25).clamp(0.6, 3.0);
                        minimap_consumed = true;
                    } else if ui.input(|i| i.pointer.primary_down()) {
                        let u = (hpos.x - map_rect.left()) / map_rect.width();
                        let v = (hpos.y - map_rect.top()) / map_rect.height();
                        let wx = cx_m + (u - 0.5) * span;
                        let wz = cz_m + (v - 0.5) * span;
                        if self.playtest.active {
                            self.playtest.pos = Vec3::new(wx, self.playtest.pos.y.max(4.0), wz);
                            self.playtest.vel = Vec3::ZERO;
                        } else {
                            self.camera.smooth_to(
                                Vec3::new(wx, self.camera.target.y, wz),
                                self.camera.yaw,
                                self.camera.pitch,
                                self.camera.distance,
                            );
                        }
                        minimap_consumed = true;
                    }
                }
            }
        }

        // Actualizar lectura de coordenadas 3D bajo el cursor y retícula
        if response.hovered() && !ori_consumed && !minimap_consumed {
            if let Some(pos) = ui.input(|i| i.pointer.hover_pos()) {
                let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                let prev_h = self.hover_world;
                let prev_v = self.voxel.hover_cell;
                if let Some((hp, hn)) = raycast_surface(doc, ro, rd, hidden, &HashSet::new()) {
                    self.hover_world = Some(hp);
                    self.hover_normal = Some(hn);
                    if self.voxel.active {
                        let base = snap_voxel_placement(hp, hn, self.voxel.size);
                        let (off, sz) = preview_box_dims(self.voxel.brush, self.voxel.size);
                        self.voxel.hover_cell = Some((base + off, sz));
                    } else {
                        self.voxel.hover_cell = None;
                    }
                } else {
                    self.hover_world = None;
                    self.hover_normal = None;
                    self.voxel.hover_cell = None;
                }
                if (self.sculpt.tool != SculptTool::None || self.brush.mode == BrushMode::Scatter || self.spline.active)
                    && prev_h != self.hover_world
                    || (self.voxel.active && prev_v != self.voxel.hover_cell)
                {
                    self.mesh_dirty = true;
                }
            }
        } else {
            self.hover_world = None;
            self.hover_normal = None;
            if self.voxel.hover_cell.take().is_some() {
                self.mesh_dirty = true;
            }
        }

        if self.terrain_sculpt_active && !self.playtest.active && !ori_consumed && !minimap_consumed {
            if let Some(pos) = ui.input(|i| i.pointer.hover_pos()) {
                if rect.contains(pos) {
                    let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                    let next_hit = doc
                        .studio
                        .heightmap
                        .as_ref()
                        .and_then(|hm| hm.raycast_heightmap(ro, rd));
                    if next_hit != self.terrain_hover_hit {
                        self.terrain_hover_hit = next_hit;
                        self.mesh_dirty = true;
                    }
                    if let Some(hit) = next_hit {
                        if (ui.input(|i| i.pointer.primary_down()) || response.clicked_by(egui::PointerButton::Primary))
                            && response.hovered()
                        {
                            action = Some(ViewportAction::TerrainSculptAt(hit));
                        }
                    }
                }
            }
        } else if self.mesh_edit.active && !self.playtest.active && !ori_consumed && !minimap_consumed {
            if response.clicked_by(egui::PointerButton::Primary) && response.hovered() {
                if let Some(pos) = response.interact_pointer_pos() {
                    let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                    let shift = ui.input(|i| i.modifiers.shift);
                    action = Some(ViewportAction::MeshEditPick(ro, rd, shift));
                }
            }
        } else if self.voxel.active && !self.playtest.active && !ori_consumed && !minimap_consumed {
            if response.clicked_by(egui::PointerButton::Primary) && response.hovered() {
                let ctrl_down = ui.input(|i| i.modifiers.ctrl);
                if self.voxel.brush == VoxelBrush::Erase || ctrl_down {
                    if let Some(pos) = response.interact_pointer_pos() {
                        let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                        if let Some(PickTarget::Object(idx)) = pick_scene(doc, ro, rd, hidden, locked, false) {
                            action = Some(ViewportAction::VoxelErase(idx));
                        }
                    }
                } else if let (Some(hit), Some(n)) = (self.hover_world, self.hover_normal) {
                    let cell = snap_voxel_placement(hit, n, self.voxel.size);
                    action = Some(ViewportAction::VoxelPlace(cell));
                }
            }
        } else if self.sculpt.tool != SculptTool::None && !ori_consumed && !minimap_consumed {
            if ui.input(|i| i.pointer.primary_released()) {
                self.sculpt.reset_stroke();
            }
            if (ui.input(|i| i.pointer.primary_down()) || response.clicked_by(egui::PointerButton::Primary))
                && response.hovered()
            {
                if let Some(hit) = self.hover_world {
                    action = Some(ViewportAction::SculptAt(hit));
                }
            }
        } else if self.brush.mode != BrushMode::None && !ori_consumed && !minimap_consumed {
            let primary_down = ui.input(|i| i.pointer.primary_down());
            let primary_clicked = response.clicked_by(egui::PointerButton::Primary);
            if ui.input(|i| i.pointer.primary_released()) {
                self.brush.reset_stroke();
            }
            if (primary_down || primary_clicked) && response.hovered() {
                if let Some(pos) = ui.input(|i| i.pointer.hover_pos()) {
                    let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                    match self.brush.mode {
                        BrushMode::MaterialPaint => {
                            if let Some(PickTarget::Object(idx)) =
                                pick_scene(doc, ro, rd, hidden, locked, false)
                            {
                                action = Some(if alt_down {
                                    ViewportAction::EyedropMaterial(idx)
                                } else {
                                    ViewportAction::PaintMaterial(idx)
                                });
                            }
                        }
                        BrushMode::SurfacePaint => {
                            if let Some(PickTarget::Object(idx)) =
                                pick_scene(doc, ro, rd, hidden, locked, false)
                            {
                                action = Some(ViewportAction::PaintSurface(idx));
                            }
                        }
                        BrushMode::Scatter => {
                            if let Some((hit, _)) =
                                raycast_surface(doc, ro, rd, hidden, &HashSet::new())
                            {
                                action = Some(ViewportAction::ScatterAt(hit));
                            }
                        }
                        BrushMode::None => {}
                    }
                }
            }
        } else if !ori_consumed && !minimap_consumed && !gizmo_hovered && !self.playtest.active && response.clicked_by(egui::PointerButton::Primary) {
            if let Some(pos) = response.interact_pointer_pos() {
                let (ro, rd) = self.camera.ray_from_screen(rect, pos);
                if self.spline.active {
                    if let Some((hit, _n)) = raycast_surface(doc, ro, rd, hidden, &HashSet::new()) {
                        self.spline.add_point(hit);
                        self.mesh_dirty = true;
                    }
                } else if self.measure.active {
                    if let Some((hit, _n)) = raycast_surface(doc, ro, rd, hidden, &HashSet::new()) {
                        self.measure.set_point(hit);
                        self.mesh_dirty = true;
                    }
                } else if alt_down {
                    if let Some((hit, _n)) = raycast_surface(doc, ro, rd, hidden, &HashSet::new()) {
                        action = Some(ViewportAction::StampAt([
                            hit.x as f64,
                            hit.y as f64,
                            hit.z as f64,
                        ]));
                    }
                } else {
                    let hit = pick_scene(doc, ro, rd, hidden, locked, self.show_markers);
                    if shift_down {
                        if let Some(PickTarget::Object(idx)) = hit {
                            action = Some(ViewportAction::ToggleObject(idx));
                        } else {
                            action = Some(ViewportAction::SelectSingle(hit));
                        }
                    } else {
                        action = Some(ViewportAction::SelectSingle(hit));
                    }
                }
            }
        }

        // Etiqueta flotante de la Regla 3D y análisis de salto
        if let (Some(a), Some(b)) = (self.measure.point_a, self.measure.point_b) {
            let analysis = analyze_jump(a, b, &doc.gameplay);
            let mid = (a + b) * 0.5 + Vec3::new(0.0, 0.8, 0.0);
            let screen_pos = project_point(vp_wgpu, rect, mid)
                .unwrap_or_else(|| Pos2::new(rect.center().x, rect.top() + 84.0));
            let clamped = Pos2::new(
                screen_pos.x.clamp(rect.left() + 14.0, (rect.right() - 290.0).max(rect.left() + 14.0)),
                screen_pos.y.clamp(rect.top() + 48.0, (rect.bottom() - 110.0).max(rect.top() + 48.0)),
            );
            let card_rect = Rect::from_min_size(clamped, egui::vec2(276.0, 68.0));
            let mut card_ui = ui.new_child(egui::UiBuilder::new().max_rect(card_rect));
            egui::Frame::NONE
                .fill(Color32::from_rgba_unmultiplied(26, 26, 30, 236))
                .corner_radius(4.0)
                .stroke(Stroke::new(
                    1.2_f32,
                    if analysis.reachable {
                        theme::SUCCESS
                    } else {
                        theme::DANGER
                    },
                ))
                .inner_margin(egui::Margin::symmetric(8, 6))
                .show(&mut card_ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            egui::RichText::new(format!(
                                "Dist: {:.2} m  (horiz {:.2} m)",
                                analysis.dist_3d, analysis.horiz_dist
                            ))
                            .strong()
                            .size(11.5),
                        );
                        if ui.small_button("×").clicked() {
                            self.measure.clear();
                            self.mesh_dirty = true;
                        }
                    });
                    ui.label(
                        egui::RichText::new(format!(
                            "ΔX {:+.2} · ΔY {:+.2} · ΔZ {:+.2}  (Hmáx {:.1} / Alc {:.1})",
                            analysis.delta.x,
                            analysis.delta.y,
                            analysis.delta.z,
                            analysis.max_jump_height,
                            analysis.max_horiz_reach,
                        ))
                        .monospace()
                        .size(10.0),
                    );
                    ui.label(
                        egui::RichText::new(analysis.verdict)
                            .color(if analysis.reachable {
                                theme::SUCCESS
                            } else {
                                theme::DANGER
                            })
                            .size(11.0),
                    );
                });
        }

        // Barra flotante superior dentro del viewport (una sola fila limpia, sin recorte)
        let top_bar_rect = Rect::from_min_size(
            rect.left_top() + egui::vec2(10.0, 10.0),
            egui::vec2((rect.width() - 20.0).max(220.0), 40.0),
        );
        let mut bar_ui = ui.new_child(egui::UiBuilder::new().max_rect(top_bar_rect));
        egui::Frame::NONE
            .fill(Color32::from_rgba_unmultiplied(24, 24, 28, 232))
            .corner_radius(4.0)
            .stroke(Stroke::new(1.0_f32, theme::BORDER))
            .inner_margin(egui::Margin::symmetric(8, 5))
            .show(&mut bar_ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.0;
                    let sim_lbl = if self.sim_playing { "Parar" } else { "Simular" };
                    let sim_icon = if self.sim_playing { Icon::Pause } else { Icon::Play };
                    if icon_chip(
                        ui,
                        sim_icon,
                        sim_lbl,
                        self.sim_playing,
                        "Previsualizar móviles y entidades en vivo (Espacio)",
                    )
                    .clicked()
                    {
                        self.playtest.stop();
                        self.sim_playing = !self.sim_playing;
                        if !self.sim_playing {
                            self.sim_time = 0.0;
                        }
                        self.mesh_dirty = true;
                    }

                    let pt_lbl = if self.playtest.active { "Salir" } else { "Probar" };
                    if icon_chip(
                        ui,
                        if self.playtest.active { Icon::Pause } else { Icon::Play },
                        pt_lbl,
                        self.playtest.active,
                        "Jugar directamente dentro del viewport 3D (F5)",
                    )
                    .clicked()
                    {
                        if self.playtest.active {
                            self.playtest.stop();
                        } else {
                            self.sim_playing = false;
                            self.spline.active = false;
                            self.brush.mode = BrushMode::None;
                            self.playtest.start(doc);
                        }
                        self.mesh_dirty = true;
                    }

                    if theme::pill_toggle(
                        ui,
                        "Bloques",
                        self.voxel.active,
                        "Constructor Voxel 3D — clic para construir bloques pegados a caras (B)",
                    )
                    .clicked()
                    {
                        self.voxel.active = !self.voxel.active;
                        if self.voxel.active {
                            self.sculpt.tool = SculptTool::None;
                            self.brush.mode = BrushMode::None;
                            self.spline.active = false;
                        }
                        self.mesh_dirty = true;
                    }

                    theme::segmented_frame(ui, |ui| {
                        for (mode, lbl) in [
                            (ShadingMode::Pbr, "PBR"),
                            (ShadingMode::Toon, "Toon"),
                            (ShadingMode::Clay, "Arcilla"),
                            (ShadingMode::XRay, "Holo"),
                            (ShadingMode::TechCad, "CAD"),
                            (ShadingMode::HeatMap, "Calor"),
                            (ShadingMode::Blueprint, "Plano"),
                            (ShadingMode::MatcapGold, "Cromo"),
                            (ShadingMode::Synthwave, "Synth"),
                            (ShadingMode::NightVision, "NVG"),
                            (ShadingMode::PixelArt, "Pixel"),
                            (ShadingMode::Comic, "Cómic"),
                            (ShadingMode::Thermal, "Term"),
                            (ShadingMode::Albedo, "Alb"),
                            (ShadingMode::Normals, "Norm"),
                            (ShadingMode::Slope, "Pend"),
                            (ShadingMode::Surface, "Fís"),
                        ] {
                            if theme::pill_toggle(ui, lbl, self.shading_mode == mode, "").clicked() {
                                self.shading_mode = mode;
                            }
                        }
                    });

                    let tex_on = self.procedural_tex > 0.05;
                    if theme::pill_toggle(
                        ui,
                        "Tex",
                        tex_on,
                        "Alternar texturas procedurales GPU (mampostería, magma, hielo, metal)",
                    )
                    .clicked()
                    {
                        self.procedural_tex = if tex_on { 0.0 } else { 0.75 };
                    }

                    let split_lbl = match self.compare_mode {
                        None => "Split",
                        Some(ShadingMode::Toon) => "Split: Toon",
                        Some(ShadingMode::Clay) => "Split: Arcilla",
                        Some(ShadingMode::XRay) => "Split: Holo",
                        Some(ShadingMode::TechCad) => "Split: CAD",
                        Some(ShadingMode::HeatMap) => "Split: Calor",
                        Some(ShadingMode::Blueprint) => "Split: Plano",
                        Some(ShadingMode::MatcapGold) => "Split: Cromo",
                        Some(ShadingMode::Synthwave) => "Split: Synth",
                        Some(ShadingMode::NightVision) => "Split: NVG",
                        Some(ShadingMode::PixelArt) => "Split: Pixel",
                        Some(ShadingMode::Comic) => "Split: Cómic",
                        Some(ShadingMode::Thermal) => "Split: Term",
                        Some(ShadingMode::Slope) => "Split: Pend",
                        Some(ShadingMode::Surface) => "Split: Fís",
                        Some(_) => "Split: On",
                    };
                    ui.menu_button(split_lbl, |ui| {
                        if ui.selectable_label(self.compare_mode.is_none(), "Desactivado").clicked() {
                            self.compare_mode = None;
                        }
                        for (m, name) in [
                            (ShadingMode::Toon, "Toon / Cel"),
                            (ShadingMode::Clay, "Arcilla Studio"),
                            (ShadingMode::XRay, "Holograma / Rayos-X"),
                            (ShadingMode::TechCad, "CAD Técnico"),
                            (ShadingMode::HeatMap, "Mapa de Calor / Altura"),
                            (ShadingMode::Blueprint, "Plano Azul 3D"),
                            (ShadingMode::MatcapGold, "Cromo / Oro Studio"),
                            (ShadingMode::Synthwave, "Synthwave 80s"),
                            (ShadingMode::NightVision, "Visión Nocturna (NVG)"),
                            (ShadingMode::PixelArt, "Pixel Art (Bayer 4×4)"),
                            (ShadingMode::Comic, "Cómic (Semitonos)"),
                            (ShadingMode::Thermal, "Térmico (FLIR)"),
                            (ShadingMode::Slope, "Pendiente"),
                            (ShadingMode::Surface, "Superficie física"),
                        ] {
                            if ui.selectable_label(self.compare_mode == Some(m), name).clicked() {
                                self.compare_mode = Some(m);
                            }
                        }
                    });

                    let proj_lbl = if self.camera.ortho { "Orto" } else { "Persp" };
                    if theme::pill_toggle(
                        ui,
                        proj_lbl,
                        self.camera.ortho,
                        "Alternar Ortográfica / Perspectiva",
                    )
                    .clicked()
                    {
                        self.camera.ortho = !self.camera.ortho;
                    }

                    if icon_chip(
                        ui,
                        Icon::Ruler,
                        "Medir",
                        self.measure.active,
                        "Regla 3D y análisis balístico de salto (M)",
                    )
                    .clicked()
                    {
                        self.measure.active = !self.measure.active;
                        if !self.measure.active {
                            self.measure.clear();
                        }
                        self.mesh_dirty = true;
                    }

                    if icon_chip(
                        ui,
                        Icon::Map,
                        "Mapa",
                        self.show_minimap,
                        "Mostrar / ocultar minimapa 2D",
                    )
                    .clicked()
                    {
                        self.show_minimap = !self.show_minimap;
                    }

                    if theme::pill_toggle(
                        ui,
                        "PiP",
                        self.show_pip,
                        "Monitor secundario GPU en tiempo real (Picture-in-Picture)",
                    )
                    .clicked()
                    {
                        self.show_pip = !self.show_pip;
                    }

                    let prev_sym = self.symmetry;
                    ui.menu_button(format!("Sim: {}", self.symmetry.label()), |ui| {
                        for &sm in SymmetryMode::ALL {
                            ui.selectable_value(&mut self.symmetry, sm, format!("Simetría {}", sm.label()));
                        }
                    });
                    if prev_sym != self.symmetry {
                        self.mesh_dirty = true;
                    }

                    let prev_w = self.wireframe_overlay;
                    let prev_g = self.show_grid;
                    let prev_c = self.show_colliders;
                    let prev_m = self.show_markers;
                    let prev_jr = self.show_jump_rings;
                    let prev_sr = self.show_scale_ref;
                    ui.menu_button("Capas", |ui| {
                        ui.set_min_width(176.0);
                        ui.checkbox(&mut self.show_grid, "Rejilla");
                        ui.checkbox(&mut self.show_shadows, "Sombras");
                        ui.checkbox(&mut self.show_microgrid, "Métrica");
                        ui.checkbox(&mut self.wireframe_overlay, "Alambre");
                        ui.checkbox(&mut self.show_colliders, "Colisión");
                        ui.checkbox(&mut self.show_markers, "Marcadores");
                        ui.checkbox(&mut self.show_jump_rings, "Alcance de salto");
                        ui.checkbox(&mut self.show_scale_ref, "Ref. jugador 1.8m");
                        ui.separator();
                        ui.checkbox(&mut self.show_clouds, "Nubes animadas");
                        ui.checkbox(&mut self.show_point_lights, "Luces dinámicas");
                        ui.checkbox(&mut self.show_water, "Agua animada");
                        if self.show_water {
                            ui.add(egui::Slider::new(&mut self.water_level, -6.0..=10.0).text("Nivel"));
                        }
                        ui.checkbox(&mut self.turntable, "Rotar cámara (360°)");
                        ui.checkbox(&mut self.show_perf_overlay, "Perfilador FPS en vista");
                        ui.checkbox(&mut self.show_world_labels, "Etiquetas 3D flotantes");
                        ui.checkbox(&mut self.show_camera_rail, "Riel de cámara 3D");
                        ui.checkbox(&mut self.show_letterbox, "Bandas cine (2.39:1)");
                        ui.checkbox(&mut self.show_rule_of_thirds, "Regla de los tercios");
                        ui.add(egui::Slider::new(&mut self.procedural_tex, 0.0..=1.0).text("Detalle GPU"));
                        if !self.playtest.trail.is_empty() && ui.small_button("Limpiar estela playtest").clicked() {
                            self.playtest.clear_trail();
                            self.mesh_dirty = true;
                        }
                        ui.separator();
                        ui.label(egui::RichText::new("Vel. cámara vuelo").size(11.0).color(theme::TEXT_MUTED));
                        ui.add(egui::Slider::new(&mut self.fly_speed, 0.4..=3.0).suffix("×"));
                        ui.separator();
                        ui.label(egui::RichText::new("Vistas rápidas").size(11.0).color(theme::TEXT_MUTED));
                        ui.horizontal(|ui| {
                            if ui.small_button("Sup").clicked() {
                                self.camera.set_preset(0.0, 1.46);
                            }
                            if ui.small_button("Frente").clicked() {
                                self.camera.set_preset(0.0, 0.04);
                            }
                            if ui.small_button("Lat").clicked() {
                                self.camera.set_preset(std::f32::consts::FRAC_PI_2, 0.04);
                            }
                            if ui.small_button("Iso").clicked() {
                                self.camera.set_preset(0.58, 0.42);
                            }
                        });
                    });
                    if prev_w != self.wireframe_overlay
                        || prev_g != self.show_grid
                        || prev_c != self.show_colliders
                        || prev_m != self.show_markers
                        || prev_jr != self.show_jump_rings
                        || prev_sr != self.show_scale_ref
                    {
                        self.mesh_dirty = true;
                    }

                    if icon_button(
                        ui,
                        Icon::Camera,
                        false,
                        true,
                        "Capturar imagen BMP del viewport (F12)",
                    )
                    .clicked()
                    {
                        action = Some(ViewportAction::CaptureRequested);
                    }
                });
            });

        // Guías de director: Bandas Letterbox 2.39:1 y Regla de los tercios
        if self.show_letterbox {
            let target_h = rect.width() / 2.39;
            if rect.height() > target_h {
                let bar_h = (rect.height() - target_h) * 0.5;
                painter.rect_filled(Rect::from_min_max(rect.left_top(), Pos2::new(rect.right(), rect.top() + bar_h)), 0.0, Color32::BLACK);
                painter.rect_filled(Rect::from_min_max(Pos2::new(rect.left(), rect.bottom() - bar_h), rect.right_bottom()), 0.0, Color32::BLACK);
            }
        }
        if self.show_rule_of_thirds {
            let c_grid = Stroke::new(1.0_f32, Color32::from_rgba_unmultiplied(245, 210, 120, 95));
            for f in [1.0_f32 / 3.0, 2.0 / 3.0] {
                let x = rect.left() + rect.width() * f;
                let y = rect.top() + rect.height() * f;
                painter.line_segment([Pos2::new(x, rect.top()), Pos2::new(x, rect.bottom())], c_grid);
                painter.line_segment([Pos2::new(rect.left(), y), Pos2::new(rect.right(), y)], c_grid);
            }
        }

        // Control interactivo de la cortina divisoria Split-Screen en GPU
        if let Some(cmp_mode) = self.compare_mode {
            let sx = rect.left() + self.split_x_norm * rect.width();
            let handle = Rect::from_center_size(Pos2::new(sx, rect.center().y), egui::vec2(18.0, rect.height().max(80.0)));
            let hresp = ui.interact(handle, ui.id().with("split_drag"), Sense::drag());
            if hresp.dragged() {
                if let Some(pos) = ui.input(|i| i.pointer.interact_pos()) {
                    self.split_x_norm = ((pos.x - rect.left()) / rect.width().max(1.0)).clamp(0.08, 0.92);
                }
            }
            if hresp.hovered() || hresp.dragged() {
                ui.ctx().set_cursor_icon(egui::CursorIcon::ResizeHorizontal);
            }
            painter.circle_filled(Pos2::new(sx, rect.center().y), 9.0, theme::ACCENT);
            painter.text(
                Pos2::new(sx, rect.center().y),
                egui::Align2::CENTER_CENTER,
                "⇄",
                egui::FontId::proportional(11.0),
                Color32::from_rgb(16, 16, 18),
            );
            let cmp_name = match cmp_mode {
                ShadingMode::Toon => "Toon",
                ShadingMode::Clay => "Arcilla",
                ShadingMode::XRay => "Holograma",
                ShadingMode::TechCad => "CAD",
                ShadingMode::HeatMap => "Calor",
                ShadingMode::Blueprint => "Plano",
                ShadingMode::MatcapGold => "Cromo",
                ShadingMode::Synthwave => "Synth",
                ShadingMode::NightVision => "NVG",
                ShadingMode::PixelArt => "Pixel",
                ShadingMode::Comic => "Cómic",
                ShadingMode::Thermal => "Term",
                ShadingMode::Slope => "Pendiente",
                ShadingMode::Surface => "Física",
                _ => "Comp",
            };
            painter.text(
                Pos2::new((sx + 10.0).min(rect.right() - 75.0), rect.top() + 58.0),
                egui::Align2::LEFT_TOP,
                cmp_name,
                egui::FontId::proportional(11.0),
                theme::ACCENT_TEXT,
            );
        }

        // Etiquetas 3D flotantes sobre Inicio, Meta, Portales, Checkpoints y objeto seleccionado
        if self.show_world_labels && !self.playtest.active {
            let draw_chip = |pos_w: Vec3, label: &str, col: Color32| {
                if let Some(sp) = project_point(vp_wgpu, rect, pos_w) {
                    if rect.shrink(18.0).contains(sp) {
                        let w = (label.len() as f32) * 5.8 + 12.0;
                        let cr = Rect::from_center_size(sp, egui::vec2(w, 16.0));
                        painter.rect_filled(cr, 3.0, Color32::from_rgba_unmultiplied(15, 16, 20, 205));
                        painter.rect_stroke(cr, 3.0, Stroke::new(0.8_f32, col), StrokeKind::Inside);
                        painter.text(sp, egui::Align2::CENTER_CENTER, label, egui::FontId::proportional(9.5), col);
                    }
                }
            };
            draw_chip(
                Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + 1.85, doc.gameplay.spawn[2] as f32),
                "Inicio",
                Color32::from_rgb(95, 235, 150),
            );
            draw_chip(
                Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + 2.1, doc.gameplay.goal[2] as f32),
                "Meta",
                theme::ACCENT_TEXT,
            );
            for ent in &doc.entities {
                if ent.kind == "checkpoint" || ent.kind == "teleporter" {
                    let col = if ent.kind == "checkpoint" {
                        Color32::from_rgb(100, 210, 255)
                    } else {
                        Color32::from_rgb(205, 130, 255)
                    };
                    draw_chip(
                        Vec3::new(ent.position[0] as f32, ent.position[1] as f32 + 2.0, ent.position[2] as f32),
                        &ent.name,
                        col,
                    );
                }
            }
            if let Some(PickTarget::Object(idx)) = primary {
                if let Some(o) = doc.objects.get(idx) {
                    let top = Vec3::new(o.center[0] as f32, (o.center[1] + o.size[1] * 0.5) as f32 + 0.85, o.center[2] as f32);
                    let lbl = format!("{} ({:.1}×{:.1}×{:.1}m)", o.name, o.size[0], o.size[1], o.size[2]);
                    draw_chip(top, &lbl, theme::TEXT_PRIMARY);
                }
            }
        }

        // HUD flotante compacto durante Playtest v3 en viewport
        if self.playtest.active {
            let total_coins = doc.entities.iter().filter(|e| e.kind == "coin").count();
            let hud_pt_rect = Rect::from_center_size(
                Pos2::new(rect.center().x, rect.top() + 66.0),
                egui::vec2((rect.width() - 32.0).min(660.0).max(260.0), 30.0),
            );
            let mut pt_ui = ui.new_child(egui::UiBuilder::new().max_rect(hud_pt_rect));
            let dash_txt = if self.playtest.dash_cd <= 0.01 {
                "Dash LISTO".to_string()
            } else {
                format!("Dash {:.1}s", self.playtest.dash_cd)
            };
            let best_txt = self
                .playtest
                .best_time_sec
                .map(|b| format!(" · Récord {b:.2}s"))
                .unwrap_or_default();
            egui::Frame::NONE
                .fill(Color32::from_rgba_unmultiplied(17, 17, 19, 232))
                .corner_radius(4.0)
                .stroke(Stroke::new(
                    1.2_f32,
                    if self.playtest.reached_goal {
                        theme::ACCENT
                    } else {
                        theme::SUCCESS
                    },
                ))
                .inner_margin(egui::Margin::symmetric(10, 4))
                .show(&mut pt_ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            egui::RichText::new(format!(
                                "HP {} · {:.1}s{} · 🪙{}/{} · {} · Salto×{} · {}",
                                self.playtest.hp,
                                self.playtest.sim_time,
                                best_txt,
                                self.playtest.collected_coins.len(),
                                total_coins,
                                dash_txt,
                                if self.playtest.allow_double_jump { self.playtest.air_jumps_left + 1 } else { 1 },
                                self.playtest.status_msg
                            ))
                            .strong()
                            .size(11.0)
                            .color(if self.playtest.reached_goal {
                                theme::ACCENT_TEXT
                            } else {
                                theme::TEXT_PRIMARY
                            }),
                        );
                    });
                });
        }

        // Monitor secundario Picture-in-Picture GPU (esquina inferior izquierda sobre el HUD)
        if let Some((pip_tid, pip_eye, pip_tgt)) = pip_tex_opt {
            let pip_w = 248.0;
            let pip_h = 140.0;
            let top_y = rect.bottom() - pip_h - 60.0;
            let pip_box = Rect::from_min_size(Pos2::new(rect.left() + 10.0, top_y.max(rect.top() + 58.0)), egui::vec2(pip_w, pip_h + 24.0));
            let mut pip_ui = ui.new_child(egui::UiBuilder::new().max_rect(pip_box));
            egui::Frame::NONE
                .fill(Color32::from_rgba_unmultiplied(15, 16, 20, 238))
                .corner_radius(4.0)
                .stroke(Stroke::new(1.2_f32, theme::ACCENT_BORDER))
                .inner_margin(egui::Margin::same(3))
                .show(&mut pip_ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 3.0;
                        for &ps in PipSource::ALL {
                            ui.selectable_value(&mut self.pip_source, ps, ps.label());
                        }
                        if ui.small_button("Ir").on_hover_text("Adoptar esta cámara en el viewport principal").clicked() {
                            let d = pip_tgt - pip_eye;
                            let dist = d.length().max(2.0);
                            let yaw = (-d.x).atan2(-d.z);
                            let pitch = ((-d.y) / dist).asin().clamp(-1.45, 1.45);
                            self.camera.smooth_to(pip_tgt, yaw, pitch, dist);
                        }
                    });
                    let img_rect = ui.allocate_exact_size(egui::vec2(pip_w - 6.0, pip_h - 6.0), Sense::hover()).0;
                    ui.painter().image(
                        pip_tid,
                        img_rect,
                        Rect::from_min_max(Pos2::ZERO, Pos2::new(1.0, 1.0)),
                        Color32::WHITE,
                    );
                });
        }

        // Perfilador FPS Sparkline flotante opcional
        if self.show_perf_overlay && self.frame_times_ms.len() >= 2 {
            let ov_rect = Rect::from_min_size(
                rect.left_bottom() + egui::vec2(10.0, -96.0),
                egui::vec2(198.0, 62.0),
            );
            painter.rect_filled(ov_rect, 4.0, Color32::from_rgba_unmultiplied(15, 16, 20, 224));
            painter.rect_stroke(ov_rect, 4.0, Stroke::new(1.0_f32, theme::BORDER), StrokeKind::Inside);
            let n = self.frame_times_ms.len();
            let graph = ov_rect.shrink2(egui::vec2(6.0, 14.0)).translate(egui::vec2(0.0, 4.0));
            let y60 = graph.bottom() - (16.6_f32 / 50.0).clamp(0.0, 1.0) * graph.height();
            painter.line_segment(
                [Pos2::new(graph.left(), y60), Pos2::new(graph.right(), y60)],
                Stroke::new(0.8_f32, Color32::from_rgba_unmultiplied(70, 210, 120, 90)),
            );
            let pts: Vec<Pos2> = self
                .frame_times_ms
                .iter()
                .enumerate()
                .map(|(i, &ms)| {
                    let tx = (i as f32) / ((n - 1).max(1) as f32);
                    let ty = (ms / 50.0).clamp(0.0, 1.0);
                    Pos2::new(graph.left() + tx * graph.width(), graph.bottom() - ty * graph.height())
                })
                .collect();
            let avg_ms: f32 = self.frame_times_ms.iter().sum::<f32>() / (n as f32);
            let line_col = if avg_ms <= 17.5 {
                theme::SUCCESS
            } else if avg_ms <= 33.5 {
                theme::ACCENT
            } else {
                theme::DANGER
            };
            painter.add(egui::Shape::line(pts, Stroke::new(1.4_f32, line_col)));
            painter.text(
                ov_rect.left_top() + egui::vec2(6.0, 3.0),
                egui::Align2::LEFT_TOP,
                format!("{:.0} FPS · {:.1} ms · {} part", 1000.0 / avg_ms.max(0.1), avg_ms, self.last_weather_particles),
                egui::FontId::monospace(9.5),
                theme::TEXT_MUTED,
            );
        }

        // HUD inferior flotante
        let fps = 1.0 / self.smooth_dt.max(0.001);
        let mode_hint = if self.playtest.active {
            let tags = format!(
                "{}{}{}",
                if self.playtest.first_person { "1P" } else { "3P" },
                if self.playtest.gliding { "·PLANEO" } else { "" },
                if self.playtest.slow_mo { "·SLOW" } else { "" },
            );
            format!(
                "PLAYTEST v4 ({tags}): WASD · Espacio ×2/Planear · Shift dash · C slam · Q slow · Tab warp · V vista · R"
            )
        } else if self.voxel.active {
            format!(
                "VOXEL ({} · {:.1}m): clic construir · Ctrl+clic borrar · B o Esc salir",
                self.voxel.brush.label(),
                self.voxel.size
            )
        } else if self.sculpt.tool != SculptTool::None {
            format!(
                "ESCULPIR ({}): arrastrar en terreno · radio {:.1} m · Esc salir",
                self.sculpt.tool.label(),
                self.sculpt.radius
            )
        } else if self.spline.active {
            format!(
                "CAMINO ({} pts): clic en 3D para añadir punto · P o Esc salir",
                self.spline.points.len()
            )
        } else if self.brush.mode != BrushMode::None {
            format!("PINCEL ACTIVO: {} · Clic/arrastrar en 3D · Esc para salir", self.brush.mode.label())
        } else if self.measure.active {
            "REGLA ACTIVA: clic en 2 puntos para medir alcance de salto · M o × para salir".to_string()
        } else if let Some(hp) = self.hover_world {
            format!("Cursor ({:.1}, {:.1}, {:.1}) · Shift: multisel · Alt: colocar · Ctrl+K", hp.x, hp.y, hp.z)
        } else {
            "Caja: arrastrar · Multisel: Shift · Colocar: Alt · Ctrl+K".to_string()
        };
        let stats_text = format!(
            "{fps:.0} FPS ({:.1} ms) · MSAA {}× · {} tri · {} sel  |  {mode_hint}",
            self.smooth_dt * 1000.0,
            self.msaa_samples(),
            self.cached_mesh.triangle_count,
            selected_objects.len(),
        );
        let hud_bg = Rect::from_min_max(
            rect.left_bottom() + egui::vec2(10.0, -28.0),
            rect.left_bottom() + egui::vec2((rect.width() - 20.0).min(920.0).max(200.0), -8.0),
        );
        painter.rect_filled(hud_bg, 4.0, Color32::from_rgba_unmultiplied(17, 17, 19, 210));
        painter.rect_stroke(
            hud_bg,
            4.0,
            Stroke::new(1.0_f32, theme::BORDER),
            StrokeKind::Inside,
        );
        ui.painter_at(hud_bg.shrink2(egui::vec2(6.0, 0.0))).text(
            hud_bg.left_center() + egui::vec2(8.0, 0.0),
            egui::Align2::LEFT_CENTER,
            stats_text,
            egui::FontId::monospace(10.5),
            theme::TEXT_MUTED,
        );

        painter.rect_stroke(
            rect,
            4.0,
            Stroke::new(1.0_f32, theme::BORDER),
            StrokeKind::Inside,
        );

        let hud_action = if self.playtest.active || self.standalone_mode {
            render_game_hud_overlay(
                ui,
                rect,
                &doc.studio.hud,
                self.game_screen,
                doc,
                &self.playtest,
                self.standalone_mode,
                self.has_next_level,
            )
        } else {
            None
        };

        ViewportOutcome {
            action,
            drag_started,
            objects_transformed,
            marker_transformed,
            hud_action,
        }
    }
}
