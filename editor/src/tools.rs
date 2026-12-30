//! Utilidades de autoría para `arco-editor` v0.4:
//! regla 3D con análisis balístico de salto, marcadores de cámara y paleta de comandos.

use crate::scene::{EnvironmentConfig, GameplayConfig, SceneDocument};
use glam::Vec3;
use std::collections::{HashSet, VecDeque};

#[derive(Clone, Debug, Default)]
pub struct MeasureState {
    pub active: bool,
    pub point_a: Option<Vec3>,
    pub point_b: Option<Vec3>,
}

impl MeasureState {
    pub fn clear(&mut self) {
        self.point_a = None;
        self.point_b = None;
    }

    pub fn set_point(&mut self, p: Vec3) {
        match (self.point_a, self.point_b) {
            (None, _) | (Some(_), Some(_)) => {
                self.point_a = Some(p);
                self.point_b = None;
            }
            (Some(_), None) => {
                self.point_b = Some(p);
            }
        }
    }

    pub fn pair(&self) -> Option<(Vec3, Option<Vec3>)> {
        self.point_a.map(|a| (a, self.point_b))
    }
}

#[derive(Clone, Debug)]
pub struct JumpAnalysis {
    pub delta: Vec3,
    pub dist_3d: f32,
    pub horiz_dist: f32,
    pub max_jump_height: f32,
    pub max_horiz_reach: f32,
    pub reachable: bool,
    pub verdict: String,
}

pub fn analyze_jump(a: Vec3, b: Vec3, gameplay: &GameplayConfig) -> JumpAnalysis {
    let delta = b - a;
    let dist_3d = delta.length();
    let horiz_dist = delta.x.hypot(delta.z);
    let g = gameplay.gravity.abs().max(0.1) as f32;
    let v_jump = gameplay.jump_speed.max(0.0) as f32;
    let move_speed = gameplay.move_speed.max(0.0) as f32;
    let max_jump_height = (v_jump * v_jump) / (2.0 * g);

    let (max_horiz_reach, reachable, verdict) = if delta.y <= max_jump_height {
        let disc = (v_jump * v_jump - 2.0 * g * delta.y).max(0.0);
        let t_flight = (v_jump + disc.sqrt()) / g;
        let reach = move_speed * t_flight;
        if horiz_dist <= reach {
            (
                reach,
                true,
                format!("✓ Salto alcanzable (máx {reach:.1} m)"),
            )
        } else {
            (
                reach,
                false,
                format!("✗ Brecha demasiado larga (máx {reach:.1} m)"),
            )
        }
    } else {
        (
            0.0,
            false,
            format!("✗ Fuera de alcance (ΔY excede altura máx {max_jump_height:.1} m)"),
        )
    };

    JumpAnalysis {
        delta,
        dist_3d,
        horiz_dist,
        max_jump_height,
        max_horiz_reach,
        reachable,
        verdict,
    }
}

#[derive(Clone, Debug)]
pub struct CameraBookmark {
    pub name: String,
    pub target: Vec3,
    pub yaw: f32,
    pub pitch: f32,
    pub distance: f32,
    pub ortho: bool,
}

#[derive(Clone, Debug)]
pub struct ReachabilityReport {
    pub reachable_indices: HashSet<usize>,
    pub unreachable_indices: Vec<usize>,
    pub goal_reachable: bool,
    pub summary: String,
}

/// Valida mediante BFS qué colisionadores son alcanzables por salto desde `spawn`
/// y si `goal` queda sobre/junto a una plataforma alcanzable.
pub fn validate_reachability(doc: &SceneDocument) -> ReachabilityReport {
    let sp = Vec3::new(
        doc.gameplay.spawn[0] as f32,
        doc.gameplay.spawn[1] as f32,
        doc.gameplay.spawn[2] as f32,
    );
    let gp = Vec3::new(
        doc.gameplay.goal[0] as f32,
        doc.gameplay.goal[1] as f32,
        doc.gameplay.goal[2] as f32,
    );
    let colliders: Vec<usize> = doc
        .objects
        .iter()
        .enumerate()
        .filter(|(_, o)| o.collider)
        .map(|(i, _)| i)
        .collect();

    let mut reachable = HashSet::new();
    let mut queue = VecDeque::new();

    for &idx in &colliders {
        let o = &doc.objects[idx];
        let dx = (sp.x - o.center[0] as f32).abs() - o.size[0] as f32 * 0.5;
        let dz = (sp.z - o.center[2] as f32).abs() - o.size[2] as f32 * 0.5;
        let top_y = (o.center[1] + o.size[1] * 0.5) as f32;
        if dx <= 1.2 && dz <= 1.2 && (sp.y - top_y).abs() <= 4.0 {
            if reachable.insert(idx) {
                queue.push_back(idx);
            }
        }
    }

    while let Some(cur_i) = queue.pop_front() {
        let a = &doc.objects[cur_i];
        let a_top = (a.center[1] + a.size[1] * 0.5) as f32;
        let a_ext = a.mover.as_ref().map(|m| Vec3::new(m.offset[0].abs() as f32, m.offset[1].abs() as f32, m.offset[2].abs() as f32)).unwrap_or(Vec3::ZERO);

        for &nxt_i in &colliders {
            if reachable.contains(&nxt_i) {
                continue;
            }
            let b = &doc.objects[nxt_i];
            let b_top = (b.center[1] + b.size[1] * 0.5) as f32;
            let b_ext = b.mover.as_ref().map(|m| Vec3::new(m.offset[0].abs() as f32, m.offset[1].abs() as f32, m.offset[2].abs() as f32)).unwrap_or(Vec3::ZERO);

            let gap_x = ((a.center[0] - b.center[0]).abs() as f32)
                - (a.size[0] + b.size[0]) as f32 * 0.5
                - a_ext.x
                - b_ext.x;
            let gap_z = ((a.center[2] - b.center[2]).abs() as f32)
                - (a.size[2] + b.size[2]) as f32 * 0.5
                - a_ext.z
                - b_ext.z;
            let horiz_gap = gap_x.max(0.0).hypot(gap_z.max(0.0));
            let dy = (b_top - b_ext.y) - (a_top + a_ext.y);
            let boost = if a.surface == 5 { 1.8 } else { 1.0 };
            let mut gp_cfg = doc.gameplay.clone();
            gp_cfg.jump_speed *= boost;
            let res = analyze_jump(Vec3::ZERO, Vec3::new(horiz_gap, dy, 0.0), &gp_cfg);
            if res.reachable || (horiz_gap <= 0.6 && dy <= 0.8) {
                reachable.insert(nxt_i);
                queue.push_back(nxt_i);
            }
        }
    }

    let unreachable: Vec<usize> = colliders
        .iter()
        .copied()
        .filter(|i| !reachable.contains(i))
        .collect();
    let goal_reachable = reachable.iter().any(|&idx| {
        let o = &doc.objects[idx];
        let dx = (gp.x - o.center[0] as f32).abs() - o.size[0] as f32 * 0.5;
        let dz = (gp.z - o.center[2] as f32).abs() - o.size[2] as f32 * 0.5;
        let top_y = (o.center[1] + o.size[1] * 0.5) as f32;
        dx <= 1.8 && dz <= 1.8 && (gp.y - top_y).abs() <= 4.5
    });

    let summary = format!(
        "BFS: {}/{} colisionadores alcanzables · Meta: {}",
        reachable.len(),
        colliders.len(),
        if goal_reachable { "OK" } else { "NO ALCANZABLE" }
    );
    ReachabilityReport {
        reachable_indices: reachable,
        unreachable_indices: unreachable,
        goal_reachable,
        summary,
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum PaletteAction {
    Save,
    Export,
    ExportObj,
    PlayScene,
    PlayValley,
    Undo,
    Redo,
    AuditLevel,
    ToggleIsolate,
    ToggleMeasure,
    ToggleOrtho,
    ToggleSim,
    TogglePlaytest,
    ToggleSpline,
    ToggleTurntable,
    ToggleWater,
    ToggleClouds,
    TogglePointLights,
    TogglePerfOverlay,
    OpenBulkOps,
    SwitchBlueprint,
    SetWeather(u8),
    HollowRoom,
    ConnectSelected,
    ApplyMood(&'static str),
    AutoPaintBiomes,
    ExportMarkdownReport,
    SetCompareMode(i8),
    ToggleVoxelMode,
    AutoLightScene,
    SetColorGrade(u8),
    GenerateArchitect(&'static str),
    TogglePip,
    SettleSelection,
    ExportStl,
    ExportSvg,
    ExportHtmlSheet,
    ApplyWorkspace(&'static str),
    GenerateOrbitKeyframes,
    TogglePresentation,
    ExportFullPack,
    GenerateCampaign,
    CaptureTurntableSeq,
    SelectUnreachable,
    SelectByFilter(&'static str),
    GenerateWorld(&'static str),
    ToggleMinimap,
    ToggleBrush(u8),
    SetShading(u8),
    CameraView(&'static str),
    LoadTemplate(u8),
    AutoFixScene,
    ToggleJumpRings,
    ToggleScaleRef,
    RandomizeSelection,
    GroupSelection,
    InvertSelection,
    CaptureScreenshot,
    DropToFloor,
    SnapToGrid,
    ResetLayout,
    ShowShortcuts,
    AddPrimitive(String),
    AddEntity(String),
    SelectObject(usize),
    EnvPreset(&'static str),
    RecallBookmark(usize),
}

/// Ajusta sol, cielo y niebla de forma continua para `hour` en `[5.0, 22.0]`.
pub fn apply_time_of_day(env: &mut EnvironmentConfig, hour: f32) {
    let h = hour.clamp(5.0, 22.0);
    // Azimut progresa de este (-95°) a oeste (+95°)
    let day_t = (h - 5.0) / 17.0;
    env.sun_azimuth = -95.0 + day_t * 190.0;

    // Elevación solar: pico a las 12:30 (~72°), baja en amanecer/atardecer/noche
    let arc = ((h - 6.0) / 13.0 * std::f32::consts::PI).clamp(0.0, std::f32::consts::PI);
    let sun_sin = arc.sin();
    env.sun_elevation = (6.0 + sun_sin * 66.0).clamp(6.0, 82.0);
    env.sun_intensity = if h >= 19.5 || h <= 5.5 {
        0.75
    } else {
        0.95 + sun_sin * 2.1
    };

    let lerp3 = |a: [f32; 3], b: [f32; 3], t: f32| {
        let k = t.clamp(0.0, 1.0);
        [
            a[0] + (b[0] - a[0]) * k,
            a[1] + (b[1] - a[1]) * k,
            a[2] + (b[2] - a[2]) * k,
        ]
    };

    let night = [0.07, 0.10, 0.18];
    let dawn = [0.76, 0.44, 0.28];
    let noon = [0.46, 0.66, 0.88];
    let dusk = [0.80, 0.36, 0.24];

    env.sky_color = if h < 7.5 {
        lerp3(night, dawn, (h - 5.0) / 2.5)
    } else if h < 11.0 {
        lerp3(dawn, noon, (h - 7.5) / 3.5)
    } else if h < 16.5 {
        noon
    } else if h < 18.8 {
        lerp3(noon, dusk, (h - 16.5) / 2.3)
    } else {
        lerp3(dusk, night, (h - 18.8) / 2.7)
    };
    env.fog_density = if h >= 19.0 || h <= 6.5 { 0.36 } else { 0.16 + (1.0 - sun_sin) * 0.18 };
}

#[derive(Clone, Debug)]
pub struct PaletteItem {
    pub category: &'static str,
    pub label: String,
    pub action: PaletteAction,
}

#[derive(Clone, Debug, Default)]
pub struct CommandPaletteState {
    pub open: bool,
    pub query: String,
    pub selected_idx: usize,
    pub request_focus: bool,
}

impl CommandPaletteState {
    pub fn toggle(&mut self) {
        self.open = !self.open;
        if self.open {
            self.query.clear();
            self.selected_idx = 0;
            self.request_focus = true;
        }
    }

    pub fn close(&mut self) {
        self.open = false;
        self.request_focus = false;
    }
}

pub fn filter_palette_items(items: &[PaletteItem], query: &str) -> Vec<usize> {
    let q = query.trim().to_lowercase();
    if q.is_empty() {
        return (0..items.len()).collect();
    }
    let terms: Vec<&str> = q.split_whitespace().collect();
    let mut scored: Vec<(usize, usize)> = Vec::new();
    for (idx, item) in items.iter().enumerate() {
        let hay = format!("{} {}", item.category, item.label).to_lowercase();
        if terms.iter().all(|t| hay.contains(t)) {
            let label_low = item.label.to_lowercase();
            let score = if label_low.starts_with(&q) {
                0
            } else if label_low.contains(&q) {
                1
            } else {
                2
            };
            scored.push((score, idx));
        }
    }
    scored.sort_by_key(|&(s, i)| (s, i));
    scored.into_iter().map(|(_, i)| i).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn jump_analysis_distinguishes_reachable_high_and_drop_jumps() {
        let gp = GameplayConfig {
            gravity: -18.0,
            move_speed: 6.0,
            jump_speed: 7.5,
            ..Default::default()
        };
        // Salto corto plano -> alcanzable (altura máx ~1.56 m, alcance ~5.0 m)
        let ok = analyze_jump(Vec3::ZERO, Vec3::new(0.0, 0.0, -3.5), &gp);
        assert!(ok.reachable);
        assert!(ok.max_jump_height > 1.5 && ok.max_jump_height < 1.6);

        // Salto demasiado alto -> inalcanzable
        let too_high = analyze_jump(Vec3::ZERO, Vec3::new(0.0, 4.0, 0.0), &gp);
        assert!(!too_high.reachable);
        assert_eq!(too_high.max_horiz_reach, 0.0);
        assert!(too_high.verdict.contains("altura"));

        // Salto largo hacia abajo -> mayor alcance que en plano
        let drop = analyze_jump(Vec3::new(0.0, 3.0, 0.0), Vec3::new(0.0, 0.0, -6.0), &gp);
        assert!(drop.max_horiz_reach > ok.max_horiz_reach);
        assert!(drop.reachable);
    }

    #[test]
    fn palette_filter_matches_case_insensitive_substrings() {
        let items = vec![
            PaletteItem {
                category: "Acción",
                label: "Guardar escena".into(),
                action: PaletteAction::Save,
            },
            PaletteItem {
                category: "Primitiva",
                label: "Añadir Arco".into(),
                action: PaletteAction::AddPrimitive("arch".into()),
            },
            PaletteItem {
                category: "Entorno",
                label: "Atardecer dorado".into(),
                action: PaletteAction::EnvPreset("sunset"),
            },
        ];
        let r1 = filter_palette_items(&items, "arco");
        assert_eq!(r1, vec![1]);
        let r2 = filter_palette_items(&items, "entorno dor");
        assert_eq!(r2, vec![2]);
        let r3 = filter_palette_items(&items, "inexistente");
        assert!(r3.is_empty());
    }

    #[test]
    fn time_of_day_smoothly_updates_sun_and_sky() {
        let mut env = EnvironmentConfig::noon();
        apply_time_of_day(&mut env, 12.5);
        let noon_el = env.sun_elevation;
        let noon_int = env.sun_intensity;

        apply_time_of_day(&mut env, 21.0);
        assert!(env.sun_elevation < noon_el);
        assert!(env.sun_intensity < noon_int);
    }

    #[test]
    fn reachability_bfs_detects_isolated_island() {
        let mut doc = SceneDocument::example();
        let mut far = crate::scene::SceneObject::new("IslaLejana", "box", [80.0, 2.0, 80.0], [3.0, 1.0, 3.0]);
        far.collider = true;
        doc.objects.push(far);
        let far_idx = doc.objects.len() - 1;
        let rep = validate_reachability(&doc);
        assert!(rep.reachable_indices.contains(&0));
        assert!(rep.unreachable_indices.contains(&far_idx));
    }
}
