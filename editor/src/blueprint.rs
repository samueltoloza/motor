//! Editor de Planos 2D / Blueprint CAD (11ª pestaña acoplable) para `arco-editor` v1.5.
//! Permite seleccionar/mover objetos en planta XZ, dibujar salas rectangulares 3D,
//! trazar muros orientados A→B, colocar entidades, ver cono de cámara y rastro de Playtest.

use crate::mesh::PickTarget;
use crate::scene::{GameplayEntity, SceneDocument, SceneObject};
use crate::theme;
use egui::{Color32, Pos2, Rect, RichText, Sense, Stroke};
use glam::Vec3;
use std::collections::HashSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BlueprintTool {
    SelectMove,
    DrawRoom,
    DrawWall,
    PlaceCoin,
    PlaceCheckpoint,
    PlacePortal,
}

impl BlueprintTool {
    pub const ALL: &'static [BlueprintTool] = &[
        BlueprintTool::SelectMove,
        BlueprintTool::DrawRoom,
        BlueprintTool::DrawWall,
        BlueprintTool::PlaceCoin,
        BlueprintTool::PlaceCheckpoint,
        BlueprintTool::PlacePortal,
    ];

    pub fn label(self) -> &'static str {
        match self {
            BlueprintTool::SelectMove => "Sel / Mover",
            BlueprintTool::DrawRoom => "Sala 3D",
            BlueprintTool::DrawWall => "Muro A→B",
            BlueprintTool::PlaceCoin => "Moneda",
            BlueprintTool::PlaceCheckpoint => "Check",
            BlueprintTool::PlacePortal => "Portal",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BlueprintView {
    TopXZ,
    FrontXY,
    SideZY,
}

impl BlueprintView {
    pub const ALL: &'static [BlueprintView] = &[
        BlueprintView::TopXZ,
        BlueprintView::FrontXY,
        BlueprintView::SideZY,
    ];

    pub fn label(self) -> &'static str {
        match self {
            BlueprintView::TopXZ => "Planta XZ",
            BlueprintView::FrontXY => "Alzado XY",
            BlueprintView::SideZY => "Perfil ZY",
        }
    }
}

pub struct BlueprintState {
    pub view: BlueprintView,
    pub center_xz: [f32; 2],
    pub zoom: f32,
    pub grid_snap: f32,
    pub tool: BlueprintTool,
    pub room_base_y: f64,
    pub room_height: f64,
    pub wall_thickness: f64,
    pub wall_height: f64,
    pub draw_start_xz: Option<[f32; 2]>,
    pub drag_obj: Option<(usize, [f64; 3], [f32; 2])>,
    pub drag_snapshot_taken: bool,
}

impl Default for BlueprintState {
    fn default() -> Self {
        Self {
            view: BlueprintView::TopXZ,
            center_xz: [0.0, -4.0],
            zoom: 18.0,
            grid_snap: 0.5,
            tool: BlueprintTool::SelectMove,
            room_base_y: 0.0,
            room_height: 1.0,
            wall_thickness: 0.5,
            wall_height: 3.0,
            draw_start_xz: None,
            drag_obj: None,
            drag_snapshot_taken: false,
        }
    }
}

#[inline]
pub fn project_ortho_2d(view: BlueprintView, p: [f64; 3]) -> [f32; 2] {
    match view {
        BlueprintView::TopXZ => [p[0] as f32, p[2] as f32],
        BlueprintView::FrontXY => [p[0] as f32, -(p[1] as f32)],
        BlueprintView::SideZY => [p[2] as f32, -(p[1] as f32)],
    }
}

pub struct BlueprintOutcome {
    pub changed: bool,
    pub snapshot_label: Option<String>,
    pub select_primary: Option<PickTarget>,
    pub focus_world: Option<Vec3>,
    pub log: Option<String>,
}

#[inline]
pub fn world_to_screen(rect: Rect, center_xz: [f32; 2], zoom: f32, xz: [f32; 2]) -> Pos2 {
    let c = rect.center();
    Pos2::new(
        c.x + (xz[0] - center_xz[0]) * zoom,
        c.y + (xz[1] - center_xz[1]) * zoom,
    )
}

#[inline]
pub fn screen_to_world(rect: Rect, center_xz: [f32; 2], zoom: f32, p: Pos2) -> [f32; 2] {
    let c = rect.center();
    let z = zoom.max(1.0);
    [
        center_xz[0] + (p.x - c.x) / z,
        center_xz[1] + (p.y - c.y) / z,
    ]
}

#[inline]
fn snap_val(v: f32, step: f32) -> f32 {
    if step <= 0.001 {
        v
    } else {
        (v / step).round() * step
    }
}

/// Calcula centro, tamaño `[len, h, thickness]` y ángulo Y (grados) de un muro entre `a` y `b`.
pub fn wall_transform_from_segment(
    a: [f32; 2],
    b: [f32; 2],
    base_y: f64,
    height: f64,
    thickness: f64,
) -> Option<([f64; 3], [f64; 3], f64)> {
    let dx = b[0] - a[0];
    let dz = b[1] - a[1];
    let len = (dx * dx + dz * dz).sqrt();
    if len < 0.25 {
        return None;
    }
    let cx = (a[0] + b[0]) * 0.5;
    let cz = (a[1] + b[1]) * 0.5;
    let cy = base_y + height * 0.5;
    // Con `Ry`: eje X local (1,0,0) -> (cos(ry), 0, -sin(ry))
    let yaw_deg = (-dz).atan2(dx).to_degrees() as f64;
    Some(([cx as f64, cy, cz as f64], [len as f64, height.max(0.2), thickness.max(0.1)], yaw_deg))
}

fn object_footprint_corners(obj: &SceneObject) -> [[f32; 2]; 4] {
    let ry = (obj.rotation[1] as f32).to_radians();
    let (sy, cy) = ry.sin_cos();
    let hx = (obj.size[0] * 0.5) as f32;
    let hz = (obj.size[2] * 0.5) as f32;
    let cx = obj.center[0] as f32;
    let cz = obj.center[2] as f32;
    let local = [[-hx, -hz], [hx, -hz], [hx, hz], [-hx, hz]];
    let mut out = [[0.0; 2]; 4];
    for i in 0..4 {
        let lx = local[i][0];
        let lz = local[i][1];
        out[i] = [cx + lx * cy + lz * sy, cz - lx * sy + lz * cy];
    }
    out
}

fn point_in_obj_xz(obj: &SceneObject, xz: [f32; 2]) -> bool {
    let dx = xz[0] - obj.center[0] as f32;
    let dz = xz[1] - obj.center[2] as f32;
    let ry = (obj.rotation[1] as f32).to_radians();
    let (sy, cy) = ry.sin_cos();
    let lx = dx * cy - dz * sy;
    let lz = dx * sy + dz * cy;
    let hx = (obj.size[0] * 0.5).max(0.25) as f32;
    let hz = (obj.size[2] * 0.5).max(0.25) as f32;
    lx.abs() <= hx && lz.abs() <= hz
}

#[allow(clippy::too_many_arguments)]
pub fn show_blueprint_tab(
    ui: &mut egui::Ui,
    state: &mut BlueprintState,
    doc: &mut SceneDocument,
    primary: Option<PickTarget>,
    selected_objects: &mut HashSet<usize>,
    hidden: &HashSet<String>,
    locked: &HashSet<String>,
    cam_eye: Vec3,
    cam_target: Vec3,
    playtest_trail: &[Vec3],
) -> BlueprintOutcome {
    let mut outcome = BlueprintOutcome {
        changed: false,
        snapshot_label: None,
        select_primary: None,
        focus_world: None,
        log: None,
    };

    // Barra superior de herramientas CAD
    egui::Frame::NONE
        .fill(theme::PANEL)
        .stroke(Stroke::new(1.0_f32, theme::BORDER))
        .inner_margin(egui::Margin::symmetric(8, 5))
        .show(ui, |ui| {
            ui.horizontal_wrapped(|ui| {
                for &v in BlueprintView::ALL {
                    if ui.selectable_label(state.view == v, v.label()).clicked() {
                        state.view = v;
                        state.draw_start_xz = None;
                        state.drag_obj = None;
                        if v != BlueprintView::TopXZ {
                            state.tool = BlueprintTool::SelectMove;
                            state.center_xz = [if v == BlueprintView::SideZY { -4.0 } else { 0.0 }, -2.5];
                        } else {
                            state.center_xz = [0.0, -4.0];
                        }
                    }
                }
                ui.separator();
                for &tool in BlueprintTool::ALL {
                    let allowed = state.view == BlueprintView::TopXZ || tool == BlueprintTool::SelectMove;
                    if ui.add_enabled(allowed, egui::SelectableLabel::new(state.tool == tool, tool.label())).clicked() {
                        state.tool = tool;
                        state.draw_start_xz = None;
                        state.drag_obj = None;
                    }
                }
                ui.separator();
                ui.label(RichText::new("Rejilla:").size(11.0).color(theme::TEXT_MUTED));
                for &snap in &[0.5_f32, 1.0, 2.0] {
                    if ui.selectable_label((state.grid_snap - snap).abs() < 0.01, format!("{snap}m")).clicked() {
                        state.grid_snap = snap;
                    }
                }
                ui.separator();
                ui.label(RichText::new("Y:").size(11.0).color(theme::TEXT_MUTED));
                ui.add(egui::DragValue::new(&mut state.room_base_y).speed(0.25).range(-50.0..=100.0).fixed_decimals(1));
                ui.label(RichText::new("Alt:").size(11.0).color(theme::TEXT_MUTED));
                if state.tool == BlueprintTool::DrawWall {
                    ui.add(egui::DragValue::new(&mut state.wall_height).speed(0.25).range(0.5..=30.0).fixed_decimals(1));
                } else {
                    ui.add(egui::DragValue::new(&mut state.room_height).speed(0.25).range(0.2..=30.0).fixed_decimals(1));
                }
                if ui.small_button("Encuadrar").clicked() {
                    if !doc.objects.is_empty() {
                        let (mut min_x, mut max_x, mut min_z, mut max_z) = (f32::MAX, f32::MIN, f32::MAX, f32::MIN);
                        for o in &doc.objects {
                            min_x = min_x.min((o.center[0] - o.size[0] * 0.5) as f32);
                            max_x = max_x.max((o.center[0] + o.size[0] * 0.5) as f32);
                            min_z = min_z.min((o.center[2] - o.size[2] * 0.5) as f32);
                            max_z = max_z.max((o.center[2] + o.size[2] * 0.5) as f32);
                        }
                        state.center_xz = [(min_x + max_x) * 0.5, (min_z + max_z) * 0.5];
                        let span = (max_x - min_x).max(max_z - min_z).max(8.0);
                        state.zoom = (ui.available_width().min(ui.available_height().max(260.0)) * 0.72 / span).clamp(4.0, 60.0);
                    }
                }
            });
        });

    let avail = ui.available_size().max(egui::vec2(200.0, 180.0));
    let (rect, resp) = ui.allocate_exact_size(avail, Sense::click_and_drag());
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, 0.0, Color32::from_rgb(16, 18, 24));

    // Paneo y zoom
    if resp.hovered() {
        let scroll = ui.input(|i| i.smooth_scroll_delta.y);
        if scroll.abs() > 0.01 {
            let hover_pos = ui.input(|i| i.pointer.hover_pos()).unwrap_or(rect.center());
            let before = screen_to_world(rect, state.center_xz, state.zoom, hover_pos);
            state.zoom = (state.zoom * (scroll * 0.002).exp()).clamp(3.0, 80.0);
            let after = screen_to_world(rect, state.center_xz, state.zoom, hover_pos);
            state.center_xz[0] += before[0] - after[0];
            state.center_xz[1] += before[1] - after[1];
        }
    }
    if resp.dragged_by(egui::PointerButton::Secondary) || resp.dragged_by(egui::PointerButton::Middle) {
        let d = resp.drag_delta();
        state.center_xz[0] -= d.x / state.zoom.max(1.0);
        state.center_xz[1] -= d.y / state.zoom.max(1.0);
    }

    // Rejilla CAD menor / mayor
    let w_min = screen_to_world(rect, state.center_xz, state.zoom, rect.left_top());
    let w_max = screen_to_world(rect, state.center_xz, state.zoom, rect.right_bottom());
    let step = if state.zoom < 8.0 { 4.0 } else if state.zoom < 16.0 { 2.0 } else { 1.0 };
    let mut gx = (w_min[0] / step).floor() * step;
    while gx <= w_max[0] {
        let sx = world_to_screen(rect, state.center_xz, state.zoom, [gx, 0.0]).x;
        let is_major = (gx / (step * 4.0)).round() * (step * 4.0) - gx == 0.0;
        let col = if gx.abs() < 0.001 {
            Color32::from_rgba_unmultiplied(80, 145, 255, 175)
        } else if is_major {
            Color32::from_rgb(42, 46, 58)
        } else {
            Color32::from_rgb(26, 29, 38)
        };
        painter.line_segment([Pos2::new(sx, rect.top()), Pos2::new(sx, rect.bottom())], Stroke::new(1.0_f32, col));
        gx += step;
    }
    let mut gz = (w_min[1] / step).floor() * step;
    while gz <= w_max[1] {
        let sy = world_to_screen(rect, state.center_xz, state.zoom, [0.0, gz]).y;
        let is_major = (gz / (step * 4.0)).round() * (step * 4.0) - gz == 0.0;
        let col = if gz.abs() < 0.001 {
            Color32::from_rgba_unmultiplied(235, 90, 90, 175)
        } else if is_major {
            Color32::from_rgb(42, 46, 58)
        } else {
            Color32::from_rgb(26, 29, 38)
        };
        painter.line_segment([Pos2::new(rect.left(), sy), Pos2::new(rect.right(), sy)], Stroke::new(1.0_f32, col));
        gz += step;
    }

    // Objetos proyectados en la vista ortográfica activa (XZ / XY / ZY)
    let mut order: Vec<usize> = (0..doc.objects.len())
        .filter(|&i| !hidden.contains(&doc.objects[i].name))
        .collect();
    match state.view {
        BlueprintView::TopXZ => order.sort_by(|&a, &b| doc.objects[a].center[1].total_cmp(&doc.objects[b].center[1])),
        BlueprintView::FrontXY => order.sort_by(|&a, &b| doc.objects[a].center[2].total_cmp(&doc.objects[b].center[2])),
        BlueprintView::SideZY => order.sort_by(|&a, &b| doc.objects[a].center[0].total_cmp(&doc.objects[b].center[0])),
    }

    for &idx in &order {
        let obj = &doc.objects[idx];
        let mat_col = doc
            .materials
            .get(obj.effective_material())
            .map(|m| m.color)
            .unwrap_or([0.4, 0.5, 0.7, 1.0]);
        let is_sel = selected_objects.contains(&idx) || primary == Some(PickTarget::Object(idx));
        let alpha = if obj.collider { 145 } else { 72 };
        let fill = Color32::from_rgba_unmultiplied(
            (mat_col[0] * 255.0) as u8,
            (mat_col[1] * 255.0) as u8,
            (mat_col[2] * 255.0) as u8,
            alpha,
        );
        let stroke = if is_sel {
            Stroke::new(2.0_f32, theme::ACCENT)
        } else if locked.contains(&obj.name) {
            Stroke::new(1.0_f32, Color32::from_rgb(130, 130, 145))
        } else {
            Stroke::new(1.0_f32, Color32::from_rgba_unmultiplied(230, 235, 245, 70))
        };
        let (pts, px_w, px_h) = match state.view {
            BlueprintView::TopXZ => {
                let corners = object_footprint_corners(obj);
                let v = corners.iter().map(|&c| world_to_screen(rect, state.center_xz, state.zoom, c)).collect();
                (v, (obj.size[0] as f32) * state.zoom, (obj.size[2] as f32) * state.zoom)
            }
            BlueprintView::FrontXY => {
                let hx = (obj.size[0] * 0.5) as f32;
                let hy = (obj.size[1] * 0.5) as f32;
                let cx = obj.center[0] as f32;
                let cy = -(obj.center[1] as f32);
                let v = [
                    [cx - hx, cy - hy], [cx + hx, cy - hy], [cx + hx, cy + hy], [cx - hx, cy + hy],
                ].iter().map(|&c| world_to_screen(rect, state.center_xz, state.zoom, c)).collect();
                (v, (obj.size[0] as f32) * state.zoom, (obj.size[1] as f32) * state.zoom)
            }
            BlueprintView::SideZY => {
                let hz = (obj.size[2] * 0.5) as f32;
                let hy = (obj.size[1] * 0.5) as f32;
                let cz = obj.center[2] as f32;
                let cy = -(obj.center[1] as f32);
                let v = [
                    [cz - hz, cy - hy], [cz + hz, cy - hy], [cz + hz, cy + hy], [cz - hz, cy + hy],
                ].iter().map(|&c| world_to_screen(rect, state.center_xz, state.zoom, c)).collect();
                (v, (obj.size[2] as f32) * state.zoom, (obj.size[1] as f32) * state.zoom)
            }
        };
        painter.add(egui::Shape::convex_polygon(pts, fill, stroke));

        // Flecha de plataforma móvil
        if let Some(m) = &obj.mover {
            let p0_w = project_ortho_2d(
                state.view,
                [obj.center[0] - m.offset[0], obj.center[1] - m.offset[1], obj.center[2] - m.offset[2]],
            );
            let p1_w = project_ortho_2d(
                state.view,
                [obj.center[0] + m.offset[0], obj.center[1] + m.offset[1], obj.center[2] + m.offset[2]],
            );
            let p0 = world_to_screen(rect, state.center_xz, state.zoom, p0_w);
            let p1 = world_to_screen(rect, state.center_xz, state.zoom, p1_w);
            painter.line_segment([p0, p1], Stroke::new(1.6_f32, Color32::from_rgb(70, 220, 250)));
        }

        if px_w > 34.0 && px_h > 14.0 {
            let center = world_to_screen(
                rect,
                state.center_xz,
                state.zoom,
                project_ortho_2d(state.view, obj.center),
            );
            painter.text(
                center,
                egui::Align2::CENTER_CENTER,
                &obj.name,
                egui::FontId::proportional(9.5),
                Color32::from_rgba_unmultiplied(245, 246, 250, if is_sel { 255 } else { 190 }),
            );
        }
    }

    // Rastro de Playtest
    if playtest_trail.len() >= 2 {
        for seg in playtest_trail.windows(2) {
            let a = world_to_screen(rect, state.center_xz, state.zoom, [seg[0].x, seg[0].z]);
            let b = world_to_screen(rect, state.center_xz, state.zoom, [seg[1].x, seg[1].z]);
            painter.line_segment([a, b], Stroke::new(1.6_f32, Color32::from_rgb(250, 200, 70)));
        }
    }

    // Enlaces de portales y marcadores de entidades / Spawn / Goal
    for (ei, ent) in doc.entities.iter().enumerate() {
        let p = world_to_screen(rect, state.center_xz, state.zoom, [ent.position[0] as f32, ent.position[2] as f32]);
        let col = match ent.kind.as_str() {
            "coin" => Color32::from_rgb(250, 200, 50),
            "checkpoint" => Color32::from_rgb(80, 190, 255),
            _ => {
                let dst = world_to_screen(rect, state.center_xz, state.zoom, [ent.target[0] as f32, ent.target[2] as f32]);
                painter.line_segment([p, dst], Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(195, 110, 255, 150)));
                painter.circle_stroke(dst, 4.0, Stroke::new(1.2_f32, Color32::from_rgb(195, 110, 255)));
                Color32::from_rgb(195, 110, 255)
            }
        };
        let sel = primary == Some(PickTarget::Entity(ei));
        painter.circle_filled(p, if sel { 6.0 } else { 4.2 }, col);
    }

    let sp = world_to_screen(rect, state.center_xz, state.zoom, project_ortho_2d(state.view, doc.gameplay.spawn));
    let gp = world_to_screen(rect, state.center_xz, state.zoom, project_ortho_2d(state.view, doc.gameplay.goal));
    painter.circle_filled(sp, 6.5, Color32::from_rgb(35, 215, 115));
    painter.text(sp + egui::vec2(8.0, -8.0), egui::Align2::LEFT_BOTTOM, "Inicio", egui::FontId::proportional(10.0), Color32::from_rgb(110, 240, 160));
    painter.circle_filled(gp, 7.0, Color32::from_rgb(245, 175, 45));
    painter.text(gp + egui::vec2(8.0, -8.0), egui::Align2::LEFT_BOTTOM, "Meta", egui::FontId::proportional(10.0), Color32::from_rgb(255, 210, 110));

    // En vistas de alzado/perfil, mostrar línea horizontal de altura máxima de salto desde Inicio
    if state.view != BlueprintView::TopXZ {
        let max_h = (doc.gameplay.jump_speed.powi(2) / (2.0 * doc.gameplay.gravity.abs().max(0.1))) as f32;
        let jump_top_y = -(doc.gameplay.spawn[1] as f32 + max_h);
        let sy = world_to_screen(rect, state.center_xz, state.zoom, [0.0, jump_top_y]).y;
        painter.line_segment(
            [Pos2::new(rect.left(), sy), Pos2::new(rect.right(), sy)],
            Stroke::new(1.0_f32, Color32::from_rgba_unmultiplied(110, 235, 150, 110)),
        );
        painter.text(
            Pos2::new(rect.left() + 8.0, sy - 2.0),
            egui::Align2::LEFT_BOTTOM,
            format!("Salto máx (+{max_h:.1}m)"),
            egui::FontId::monospace(9.5),
            Color32::from_rgba_unmultiplied(110, 235, 150, 175),
        );
    }

    // Cono de cámara 3D en vivo
    let cam_p = world_to_screen(rect, state.center_xz, state.zoom, [cam_eye.x, cam_eye.z]);
    let dir = glam::Vec2::new(cam_target.x - cam_eye.x, cam_target.z - cam_eye.z).normalize_or_zero();
    if dir.length_squared() > 0.01 {
        let perp = glam::Vec2::new(-dir.y, dir.x);
        let cone_len = 28.0;
        let l_pt = cam_p + egui::vec2(dir.x - perp.x * 0.55, dir.y - perp.y * 0.55) * cone_len;
        let r_pt = cam_p + egui::vec2(dir.x + perp.x * 0.55, dir.y + perp.y * 0.55) * cone_len;
        painter.line_segment([cam_p, l_pt], Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(240, 245, 255, 150)));
        painter.line_segment([cam_p, r_pt], Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(240, 245, 255, 150)));
        painter.circle_filled(cam_p, 3.8, Color32::WHITE);
    }

    // Interacción del lienzo según herramienta
    let hover_pos = resp.hover_pos().or_else(|| resp.interact_pointer_pos());
    let snapped_cursor = hover_pos.map(|p| {
        let w = screen_to_world(rect, state.center_xz, state.zoom, p);
        [snap_val(w[0], state.grid_snap), snap_val(w[1], state.grid_snap)]
    });

    match state.tool {
        BlueprintTool::SelectMove => {
            let hit_fn = |o: &SceneObject, w: [f32; 2]| -> bool {
                match state.view {
                    BlueprintView::TopXZ => point_in_obj_xz(o, w),
                    BlueprintView::FrontXY => {
                        (w[0] - o.center[0] as f32).abs() <= (o.size[0] * 0.5).max(0.25) as f32
                            && (w[1] - (-(o.center[1] as f32))).abs() <= (o.size[1] * 0.5).max(0.25) as f32
                    }
                    BlueprintView::SideZY => {
                        (w[0] - o.center[2] as f32).abs() <= (o.size[2] * 0.5).max(0.25) as f32
                            && (w[1] - (-(o.center[1] as f32))).abs() <= (o.size[1] * 0.5).max(0.25) as f32
                    }
                }
            };
            if resp.drag_started_by(egui::PointerButton::Primary) {
                if let Some(p) = resp.interact_pointer_pos() {
                    let w = screen_to_world(rect, state.center_xz, state.zoom, p);
                    if let Some(&idx) = order.iter().rev().find(|&&i| hit_fn(&doc.objects[i], w)) {
                        selected_objects.clear();
                        selected_objects.insert(idx);
                        outcome.select_primary = Some(PickTarget::Object(idx));
                        if !locked.contains(&doc.objects[idx].name) {
                            state.drag_obj = Some((idx, doc.objects[idx].center, w));
                            state.drag_snapshot_taken = false;
                        }
                    }
                }
            } else if resp.dragged_by(egui::PointerButton::Primary) {
                if let (Some((idx, start_c, start_w)), Some(p)) = (state.drag_obj, resp.interact_pointer_pos()) {
                    if let Some(o) = doc.objects.get_mut(idx) {
                        if !state.drag_snapshot_taken {
                            outcome.snapshot_label = Some("Mover en Plano 2D".into());
                            state.drag_snapshot_taken = true;
                        }
                        let cur_w = screen_to_world(rect, state.center_xz, state.zoom, p);
                        match state.view {
                            BlueprintView::TopXZ => {
                                o.center[0] = snap_val(start_c[0] as f32 + (cur_w[0] - start_w[0]), state.grid_snap) as f64;
                                o.center[2] = snap_val(start_c[2] as f32 + (cur_w[1] - start_w[1]), state.grid_snap) as f64;
                            }
                            BlueprintView::FrontXY => {
                                o.center[0] = snap_val(start_c[0] as f32 + (cur_w[0] - start_w[0]), state.grid_snap) as f64;
                                o.center[1] = snap_val(start_c[1] as f32 - (cur_w[1] - start_w[1]), state.grid_snap) as f64;
                            }
                            BlueprintView::SideZY => {
                                o.center[2] = snap_val(start_c[2] as f32 + (cur_w[0] - start_w[0]), state.grid_snap) as f64;
                                o.center[1] = snap_val(start_c[1] as f32 - (cur_w[1] - start_w[1]), state.grid_snap) as f64;
                            }
                        }
                        outcome.changed = true;
                    }
                }
            } else if resp.drag_stopped_by(egui::PointerButton::Primary) {
                state.drag_obj = None;
                state.drag_snapshot_taken = false;
            } else if resp.clicked_by(egui::PointerButton::Primary) || resp.double_clicked() {
                if let Some(p) = resp.interact_pointer_pos() {
                    let w = screen_to_world(rect, state.center_xz, state.zoom, p);
                    if let Some(&idx) = order.iter().rev().find(|&&i| hit_fn(&doc.objects[i], w)) {
                        selected_objects.clear();
                        selected_objects.insert(idx);
                        outcome.select_primary = Some(PickTarget::Object(idx));
                        if resp.double_clicked() {
                            let c = doc.objects[idx].center;
                            outcome.focus_world = Some(Vec3::new(c[0] as f32, c[1] as f32, c[2] as f32));
                        }
                    } else if sp.distance(p) < 10.0 {
                        outcome.select_primary = Some(PickTarget::Spawn);
                    } else if gp.distance(p) < 10.0 {
                        outcome.select_primary = Some(PickTarget::Goal);
                    }
                }
            }
        }
        BlueprintTool::DrawRoom => {
            if resp.drag_started_by(egui::PointerButton::Primary) {
                state.draw_start_xz = snapped_cursor;
            }
            if let (Some(a), Some(b)) = (state.draw_start_xz, snapped_cursor) {
                let pa = world_to_screen(rect, state.center_xz, state.zoom, a);
                let pb = world_to_screen(rect, state.center_xz, state.zoom, b);
                let pr = Rect::from_two_pos(pa, pb);
                painter.rect_filled(pr, 0.0, Color32::from_rgba_unmultiplied(229, 152, 36, 55));
                painter.rect_stroke(pr, 0.0, Stroke::new(1.8_f32, theme::ACCENT), egui::StrokeKind::Inside);
                painter.text(
                    pr.center(),
                    egui::Align2::CENTER_CENTER,
                    format!("{:.1}×{:.1}m", (b[0] - a[0]).abs(), (b[1] - a[1]).abs()),
                    egui::FontId::proportional(11.0),
                    theme::ACCENT_TEXT,
                );
            }
            if resp.drag_stopped_by(egui::PointerButton::Primary) {
                if let (Some(a), Some(b)) = (state.draw_start_xz.take(), snapped_cursor) {
                    let sx = (b[0] - a[0]).abs() as f64;
                    let sz = (b[1] - a[1]).abs() as f64;
                    if sx >= 0.4 && sz >= 0.4 {
                        outcome.snapshot_label = Some("Dibujar sala en Plano 2D".into());
                        let name = doc.unique_name("Sala_");
                        let obj = SceneObject::new(
                            name,
                            "box",
                            [
                                ((a[0] + b[0]) * 0.5) as f64,
                                state.room_base_y + state.room_height * 0.5,
                                ((a[1] + b[1]) * 0.5) as f64,
                            ],
                            [sx, state.room_height.max(0.2), sz],
                        );
                        let new_idx = doc.objects.len();
                        doc.objects.push(obj);
                        selected_objects.clear();
                        selected_objects.insert(new_idx);
                        outcome.select_primary = Some(PickTarget::Object(new_idx));
                        outcome.changed = true;
                        outcome.log = Some(format!("Sala 3D dibujada ({sx:.1}×{:.1}×{sz:.1}m).", state.room_height));
                    }
                }
            }
        }
        BlueprintTool::DrawWall => {
            if resp.drag_started_by(egui::PointerButton::Primary) {
                state.draw_start_xz = snapped_cursor;
            }
            if let (Some(a), Some(b)) = (state.draw_start_xz, snapped_cursor) {
                let pa = world_to_screen(rect, state.center_xz, state.zoom, a);
                let pb = world_to_screen(rect, state.center_xz, state.zoom, b);
                painter.line_segment([pa, pb], Stroke::new(3.0_f32, theme::ACCENT));
                let len = ((b[0] - a[0]).powi(2) + (b[1] - a[1]).powi(2)).sqrt();
                painter.text(
                    Pos2::new((pa.x + pb.x) * 0.5, (pa.y + pb.y) * 0.5 - 10.0),
                    egui::Align2::CENTER_BOTTOM,
                    format!("{len:.1}m"),
                    egui::FontId::proportional(11.0),
                    theme::ACCENT_TEXT,
                );
            }
            if resp.drag_stopped_by(egui::PointerButton::Primary) {
                if let (Some(a), Some(b)) = (state.draw_start_xz.take(), snapped_cursor) {
                    if let Some((center, size, yaw)) = wall_transform_from_segment(
                        a,
                        b,
                        state.room_base_y,
                        state.wall_height,
                        state.wall_thickness,
                    ) {
                        outcome.snapshot_label = Some("Trazar muro en Plano 2D".into());
                        let name = doc.unique_name("Muro_");
                        let mut obj = SceneObject::new(name, "box", center, size);
                        obj.rotation[1] = yaw;
                        let new_idx = doc.objects.len();
                        doc.objects.push(obj);
                        selected_objects.clear();
                        selected_objects.insert(new_idx);
                        outcome.select_primary = Some(PickTarget::Object(new_idx));
                        outcome.changed = true;
                        outcome.log = Some(format!("Muro trazado ({:.1}m, rot Y {:.0}°).", size[0], yaw));
                    }
                }
            }
        }
        BlueprintTool::PlaceCoin | BlueprintTool::PlaceCheckpoint | BlueprintTool::PlacePortal => {
            if resp.clicked_by(egui::PointerButton::Primary) {
                if let Some(xz) = snapped_cursor {
                    let kind = match state.tool {
                        BlueprintTool::PlaceCoin => "coin",
                        BlueprintTool::PlaceCheckpoint => "checkpoint",
                        _ => "teleporter",
                    };
                    outcome.snapshot_label = Some(format!("Colocar {kind} en Plano 2D"));
                    let name = doc.unique_entity_name(match kind {
                        "coin" => "Moneda",
                        "checkpoint" => "Checkpoint",
                        _ => "Portal",
                    });
                    let ent = GameplayEntity {
                        name: name.clone(),
                        kind: kind.into(),
                        position: [xz[0] as f64, state.room_base_y + 1.0, xz[1] as f64],
                        radius: if kind == "coin" { 0.8 } else { 1.4 },
                        target: [xz[0] as f64, state.room_base_y + 1.5, xz[1] as f64 - 6.0],
                    };
                    let ei = doc.entities.len();
                    doc.entities.push(ent);
                    outcome.select_primary = Some(PickTarget::Entity(ei));
                    outcome.changed = true;
                    outcome.log = Some(format!("Entidad '{name}' colocada desde Plano 2D."));
                }
            }
        }
    }

    // HUD de coordenadas y ayudas
    if let Some(xz) = snapped_cursor {
        painter.text(
            rect.left_bottom() + egui::vec2(10.0, -8.0),
            egui::Align2::LEFT_BOTTOM,
            format!("Cursor XZ: ({:.1}, {:.1}) m  ·  Zoom: {:.0} px/m  ·  Rueda: zoom  ·  Clic der./medio: mover vista", xz[0], xz[1], state.zoom),
            egui::FontId::monospace(10.5),
            Color32::from_rgba_unmultiplied(210, 215, 225, 200),
        );
    }

    outcome
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn world_screen_roundtrip_matches() {
        let rect = Rect::from_min_size(Pos2::new(100.0, 50.0), egui::vec2(800.0, 600.0));
        let center = [3.5, -7.2];
        let zoom = 22.5;
        let orig = [-4.2, 8.7];
        let s = world_to_screen(rect, center, zoom, orig);
        let back = screen_to_world(rect, center, zoom, s);
        assert!((back[0] - orig[0]).abs() < 1e-4);
        assert!((back[1] - orig[1]).abs() < 1e-4);
    }

    #[test]
    fn wall_transform_computes_exact_length_and_yaw() {
        let (c, s, yaw) = wall_transform_from_segment([0.0, 0.0], [0.0, 4.0], 0.0, 3.0, 0.5).unwrap();
        assert!((c[0] - 0.0).abs() < 1e-5);
        assert!((c[1] - 1.5).abs() < 1e-5);
        assert!((c[2] - 2.0).abs() < 1e-5);
        assert!((s[0] - 4.0).abs() < 1e-5);
        assert!((yaw - (-90.0)).abs() < 1e-3);
    }

    #[test]
    fn ortho_elevation_and_profile_projections_invert_y() {
        let p = [3.0, 4.5, -7.0];
        assert_eq!(project_ortho_2d(BlueprintView::TopXZ, p), [3.0, -7.0]);
        assert_eq!(project_ortho_2d(BlueprintView::FrontXY, p), [3.0, -4.5]);
        assert_eq!(project_ortho_2d(BlueprintView::SideZY, p), [-7.0, -4.5]);
    }
}
