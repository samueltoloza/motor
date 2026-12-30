//! Canvas visual interactivo del Grafo de Acciones (`ActionNode`) con
//! tarjetas arrastrables, cables Bezier cúbicos, auto-organización y validación de ciclos.

use crate::scene::{ActionNode, SceneDocument};
use crate::theme;
use egui::{Color32, Pos2, Rect, RichText, Sense, Stroke, Vec2};
use std::collections::HashSet;

const CARD_W: f32 = 178.0;
const CARD_H: f32 = 74.0;
const PORT_RADIUS: f32 = 6.5;

pub struct GraphCanvasState {
    pub pan: Vec2,
    pub zoom: f32,
    pub node_positions: Vec<Pos2>,
    pub dragging_wire_from: Option<usize>,
    dragging_node: Option<usize>,
    initialized_len: usize,
}

impl Default for GraphCanvasState {
    fn default() -> Self {
        Self {
            pan: Vec2::ZERO,
            zoom: 1.0,
            node_positions: Vec::new(),
            dragging_wire_from: None,
            dragging_node: None,
            initialized_len: 0,
        }
    }
}

impl GraphCanvasState {
    pub fn sync_positions(&mut self, nodes: &[ActionNode]) {
        if self.node_positions.len() != nodes.len() {
            if self.initialized_len == 0 && !nodes.is_empty() {
                self.auto_layout(nodes);
            } else {
                while self.node_positions.len() < nodes.len() {
                    let i = self.node_positions.len();
                    let col = (i % 4) as f32;
                    let row = (i / 4) as f32;
                    self.node_positions.push(Pos2::new(40.0 + col * 230.0, 40.0 + row * 116.0));
                }
                self.node_positions.truncate(nodes.len());
            }
            self.initialized_len = nodes.len();
        }
    }

    pub fn auto_layout(&mut self, nodes: &[ActionNode]) {
        self.node_positions = vec![Pos2::ZERO; nodes.len()];
        let mut incoming = HashSet::new();
        for n in nodes {
            if let Some(next) = n.next_node {
                incoming.insert(next);
            }
        }
        let mut placed = HashSet::new();
        let mut row = 0usize;

        let mut place_chain = |start: usize, row_idx: &mut usize, pos: &mut [Pos2]| {
            let mut cur = Some(start);
            let mut col = 0usize;
            let mut moved = false;
            while let Some(idx) = cur {
                if idx >= nodes.len() || !placed.insert(idx) {
                    break;
                }
                pos[idx] = Pos2::new(40.0 + col as f32 * 230.0, 36.0 + (*row_idx) as f32 * 112.0);
                col += 1;
                moved = true;
                cur = nodes[idx].next_node;
            }
            if moved {
                *row_idx += 1;
            }
        };

        // Empezar por el nodo 0 si existe, luego por raíces sin entrada, luego restos.
        if !nodes.is_empty() {
            place_chain(0, &mut row, &mut self.node_positions);
        }
        for i in 0..nodes.len() {
            if !incoming.contains(&i) {
                place_chain(i, &mut row, &mut self.node_positions);
            }
        }
        for i in 0..nodes.len() {
            place_chain(i, &mut row, &mut self.node_positions);
        }
        self.initialized_len = nodes.len();
    }
}

fn op_color(op: &str) -> (Color32, &'static str) {
    match op {
        "move" => (Color32::from_rgb(52, 92, 146), "MOV"),
        "rotate" => (Color32::from_rgb(166, 110, 28), "ROT"),
        _ => (Color32::from_rgb(104, 74, 148), "ESC"),
    }
}

fn draw_bezier_wire(
    painter: &egui::Painter,
    from: Pos2,
    to: Pos2,
    color: Color32,
    thickness: f32,
) {
    let dx = ((to.x - from.x).abs() * 0.5).max(46.0);
    let cp1 = Pos2::new(from.x + dx, from.y);
    let cp2 = Pos2::new(to.x - dx, to.y);
    painter.add(egui::epaint::CubicBezierShape::from_points_stroke(
        [from, cp1, cp2, to],
        false,
        Color32::TRANSPARENT,
        Stroke::new(thickness, color),
    ));

    // Flecha direccional cerca de `to`
    let tangent = (to - cp2).normalized();
    if tangent.length_sq() > 0.1 {
        let perp = Vec2::new(-tangent.y, tangent.x);
        let tip = to - tangent * 4.0;
        let left = tip - tangent * 9.0 + perp * 4.5;
        let right = tip - tangent * 9.0 - perp * 4.5;
        painter.add(egui::Shape::convex_polygon(
            vec![tip, left, right],
            color,
            Stroke::NONE,
        ));
    }
}

pub struct GraphOutcome {
    pub dirty: bool,
    pub log_msg: Option<String>,
    pub run_requested: bool,
    pub snapshot_before: Option<SceneDocument>,
}

pub fn show_graph_canvas(
    ui: &mut egui::Ui,
    state: &mut GraphCanvasState,
    doc: &mut SceneDocument,
    selected_node: &mut usize,
    new_node_op: &mut String,
    new_node_val: &mut [f64; 3],
    preferred_target_idx: usize,
) -> GraphOutcome {
    let mut outcome = GraphOutcome {
        dirty: false,
        log_msg: None,
        run_requested: false,
        snapshot_before: None,
    };

    state.sync_positions(&doc.nodes);

    // Barra superior de creación rápida y acciones
    ui.horizontal_wrapped(|ui| {
        ui.selectable_value(new_node_op, "move".into(), "Mover");
        ui.selectable_value(new_node_op, "resize".into(), "Escala");
        ui.selectable_value(new_node_op, "rotate".into(), "Rotar");
        ui.separator();
        for v in new_node_val.iter_mut() {
            ui.add(egui::DragValue::new(v).speed(0.1).max_decimals(2));
        }
    });
    ui.horizontal_wrapped(|ui| {
        if ui.button("+ Nodo").clicked() {
            if let Some(obj) = doc.objects.get(preferred_target_idx).or_else(|| doc.objects.first())
            {
                outcome.snapshot_before = Some(doc.clone());
                let target = obj.name.clone();
                doc.nodes.push(ActionNode {
                    operation: new_node_op.clone(),
                    target,
                    value: *new_node_val,
                    next_node: None,
                });
                state.sync_positions(&doc.nodes);
                *selected_node = doc.nodes.len() - 1;
                outcome.dirty = true;
            }
        }
        if ui.button("Auto-organizar").clicked() {
            state.auto_layout(&doc.nodes);
            state.pan = Vec2::ZERO;
            state.zoom = 1.0;
        }
        if ui.button("Duplicar nodo").clicked() && *selected_node < doc.nodes.len() {
            outcome.snapshot_before = Some(doc.clone());
            let mut copy = doc.nodes[*selected_node].clone();
            copy.next_node = None;
            let pos = state
                .node_positions
                .get(*selected_node)
                .copied()
                .unwrap_or(Pos2::new(40.0, 40.0))
                + Vec2::new(28.0, 28.0);
            doc.nodes.push(copy);
            state.node_positions.push(pos);
            state.initialized_len = doc.nodes.len();
            *selected_node = doc.nodes.len() - 1;
            outcome.dirty = true;
        }
        if ui.button("Centrar").clicked() {
            state.pan = Vec2::ZERO;
            state.zoom = 1.0;
        }
        ui.label(
            RichText::new(format!("{:.0}%", state.zoom * 100.0))
                .monospace()
                .size(11.0)
                .color(theme::TEXT_MUTED),
        );
        if ui.button("▶ Ejecutar desde 0").clicked() {
            outcome.run_requested = true;
        }
        if ui.button("Limpiar").clicked() && !doc.nodes.is_empty() {
            outcome.snapshot_before = Some(doc.clone());
            doc.nodes.clear();
            state.node_positions.clear();
            state.initialized_len = 0;
            state.dragging_wire_from = None;
            state.dragging_node = None;
            *selected_node = 0;
            outcome.dirty = true;
        }
    });
    ui.separator();

    // Área interactiva del canvas
    let editor_height = 112.0;
    let avail_h = (ui.available_height() - editor_height).max(160.0);
    let canvas_size = Vec2::new(ui.available_width().max(180.0), avail_h);
    let (rect, response) = ui.allocate_exact_size(canvas_size, Sense::click_and_drag());
    let painter = ui.painter_at(rect);

    painter.rect_filled(rect, 4.0, theme::BG_DEEP);

    // Zoom suave con rueda del ratón dentro del canvas
    if response.hovered() {
        let scroll_y = ui.input(|i| i.smooth_scroll_delta.y);
        if scroll_y.abs() > 0.5 {
            state.zoom = (state.zoom * (1.0 + scroll_y * 0.0018)).clamp(0.6, 1.6);
        }
    }
    let zoom = state.zoom.clamp(0.6, 1.6);

    // Rejilla sutil con desplazamiento de paneo
    let step = (28.0 * zoom).max(12.0);
    let ox = state.pan.x.rem_euclid(step);
    let oy = state.pan.y.rem_euclid(step);
    let grid_col = Color32::from_rgba_unmultiplied(113, 113, 122, 28);
    let mut gx = rect.left() + ox;
    while gx < rect.right() {
        painter.line_segment([Pos2::new(gx, rect.top()), Pos2::new(gx, rect.bottom())], Stroke::new(1.0_f32, grid_col));
        gx += step;
    }
    let mut gy = rect.top() + oy;
    while gy < rect.bottom() {
        painter.line_segment([Pos2::new(rect.left(), gy), Pos2::new(rect.right(), gy)], Stroke::new(1.0_f32, grid_col));
        gy += step;
    }

    let origin = rect.left_top() + state.pan;
    let pointer_pos = ui.input(|i| i.pointer.hover_pos());
    let pointer_down = ui.input(|i| i.pointer.primary_down());
    let primary_pressed = ui.input(|i| i.pointer.primary_pressed());
    let primary_released = ui.input(|i| i.pointer.primary_released());
    let secondary_clicked = ui.input(|i| i.pointer.secondary_clicked());
    let drag_delta = ui.input(|i| i.pointer.delta());

    // Precalcular puertos y rectángulos escalados por zoom
    let card_w = CARD_W * zoom;
    let card_h = CARD_H * zoom;
    let mut card_rects = Vec::with_capacity(doc.nodes.len());
    let mut in_ports = Vec::with_capacity(doc.nodes.len());
    let mut out_ports = Vec::with_capacity(doc.nodes.len());
    for i in 0..doc.nodes.len() {
        let pos = origin + state.node_positions[i].to_vec2() * zoom;
        let r = Rect::from_min_size(pos, Vec2::new(card_w, card_h));
        card_rects.push(r);
        in_ports.push(Pos2::new(r.left(), r.center().y + 6.0 * zoom));
        out_ports.push(Pos2::new(r.right(), r.center().y + 6.0 * zoom));
    }

    // Paneo del lienzo con clic medio o derecho cuando no hay tarjeta bajo el cursor
    if response.dragged_by(egui::PointerButton::Middle)
        || (response.dragged_by(egui::PointerButton::Secondary) && state.dragging_node.is_none())
    {
        state.pan += drag_delta;
    }

    // Dibujar cables existentes primero
    for (i, node) in doc.nodes.iter().enumerate() {
        if let Some(next) = node.next_node {
            if next < in_ports.len() {
                let col = if *selected_node == i || *selected_node == next {
                    theme::ACCENT
                } else {
                    Color32::from_rgb(156, 163, 175)
                };
                draw_bezier_wire(&painter, out_ports[i], in_ports[next], col, 2.2);
            }
        }
    }

    // Interacción con puertos y cabeceras
    let in_canvas = pointer_pos.is_some_and(|p| rect.contains(p));
    if in_canvas {
        if let Some(mp) = pointer_pos {
            // Clic derecho en puerto de salida -> desconectar
            if secondary_clicked {
                for (i, &op) in out_ports.iter().enumerate() {
                    if mp.distance(op) <= PORT_RADIUS + 4.0 {
                        outcome.snapshot_before = Some(doc.clone());
                        if let Err(e) = doc.connect(i, None) {
                            outcome.log_msg = Some(format!("ERROR desconectando: {e}"));
                        } else {
                            outcome.dirty = true;
                            outcome.log_msg = Some(format!("Desconectado #{i}."));
                        }
                        break;
                    }
                }
            }

            // Inicio de arrastre de cable o tarjeta
            if primary_pressed {
                let mut hit_port = None;
                for (i, &op) in out_ports.iter().enumerate() {
                    if mp.distance(op) <= PORT_RADIUS + 5.0 {
                        hit_port = Some(i);
                        break;
                    }
                }
                if let Some(src) = hit_port {
                    state.dragging_wire_from = Some(src);
                    *selected_node = src;
                } else {
                    // Revisar tarjetas desde la última (encima) a la primera
                    for (i, r) in card_rects.iter().enumerate().rev() {
                        if r.contains(mp) {
                            *selected_node = i;
                            state.dragging_node = Some(i);
                            break;
                        }
                    }
                }
            }
        }
    }

    if let Some(ni) = state.dragging_node {
        if pointer_down && ni < state.node_positions.len() {
            state.node_positions[ni] += drag_delta / zoom;
        } else {
            state.dragging_node = None;
        }
    }

    if let Some(from) = state.dragging_wire_from {
        if let Some(mp) = pointer_pos {
            if from < out_ports.len() {
                draw_bezier_wire(
                    &painter,
                    out_ports[from],
                    mp,
                    theme::ACCENT_TEXT,
                    2.0,
                );
            }
            if primary_released {
                for (to, &ip) in in_ports.iter().enumerate() {
                    if mp.distance(ip) <= PORT_RADIUS + 8.0 && to != from {
                        let snap = doc.clone();
                        match doc.connect(from, Some(to)) {
                            Ok(()) => {
                                outcome.snapshot_before = Some(snap);
                                outcome.dirty = true;
                                outcome.log_msg = Some(format!("Conectado #{from} → #{to}."));
                            }
                            Err(e) => {
                                outcome.log_msg = Some(format!("ERROR conectando: {e}"));
                            }
                        }
                        break;
                    }
                }
                state.dragging_wire_from = None;
            }
        } else if primary_released {
            state.dragging_wire_from = None;
        }
    }

    // Dibujar tarjetas de nodos
    for (i, node) in doc.nodes.iter().enumerate() {
        let r = card_rects[i];
        let is_sel = *selected_node == i;
        let (hdr_col, op_tag) = op_color(&node.operation);
        let hdr_rect = Rect::from_min_size(r.left_top(), Vec2::new(card_w, 22.0 * zoom));

        painter.rect_filled(r, 4.0, theme::CARD);
        painter.rect_filled(
            hdr_rect,
            egui::CornerRadius {
                nw: 4,
                ne: 4,
                sw: 0,
                se: 0,
            },
            hdr_col,
        );
        let border = if is_sel {
            Stroke::new(1.8_f32, theme::ACCENT)
        } else {
            Stroke::new(1.0_f32, theme::BORDER)
        };
        painter.rect_stroke(r, 4.0, border, egui::StrokeKind::Outside);

        let title = if i == 0 {
            format!("INICIO · #{i} {op_tag}")
        } else {
            format!("#{i} · {op_tag}")
        };
        painter.text(
            hdr_rect.left_center() + Vec2::new(8.0, 0.0),
            egui::Align2::LEFT_CENTER,
            title,
            egui::FontId::proportional(11.0),
            Color32::WHITE,
        );

        painter.text(
            r.left_top() + Vec2::new(10.0, 36.0),
            egui::Align2::LEFT_CENTER,
            &node.target,
            egui::FontId::proportional(12.0),
            theme::TEXT_PRIMARY,
        );
        painter.text(
            r.left_top() + Vec2::new(10.0, 56.0),
            egui::Align2::LEFT_CENTER,
            format!("({:.1}, {:.1}, {:.1})", node.value[0], node.value[1], node.value[2]),
            egui::FontId::monospace(10.5),
            theme::TEXT_MUTED,
        );

        // Puertos circulares
        let in_p = in_ports[i];
        let out_p = out_ports[i];
        let in_hov = pointer_pos.is_some_and(|mp| mp.distance(in_p) <= PORT_RADIUS + 4.0);
        let out_hov = pointer_pos.is_some_and(|mp| mp.distance(out_p) <= PORT_RADIUS + 4.0);
        painter.circle_filled(
            in_p,
            if in_hov { PORT_RADIUS + 1.5 } else { PORT_RADIUS },
            if in_hov { theme::SUCCESS } else { theme::TEXT_DIM },
        );
        painter.circle_stroke(in_p, PORT_RADIUS, Stroke::new(1.0_f32, theme::BG_DEEP));

        painter.circle_filled(
            out_p,
            if out_hov { PORT_RADIUS + 1.5 } else { PORT_RADIUS },
            if out_hov {
                theme::ACCENT_TEXT
            } else {
                theme::ACCENT
            },
        );
        painter.circle_stroke(out_p, PORT_RADIUS, Stroke::new(1.0_f32, theme::BG_DEEP));
    }

    if doc.nodes.is_empty() {
        painter.text(
            rect.center(),
            egui::Align2::CENTER_CENTER,
            "Sin nodos.\nPulsa '+ Nodo' para añadir una acción.",
            egui::FontId::proportional(12.5),
            theme::TEXT_MUTED,
        );
    } else {
        painter.text(
            rect.left_bottom() + Vec2::new(8.0, -6.0),
            egui::Align2::LEFT_BOTTOM,
            "Arrastra tarjeta · Arrastra salida→entrada para conectar · Clic der. salida: desconectar",
            egui::FontId::proportional(10.0),
            theme::TEXT_DIM,
        );
    }

    painter.rect_stroke(
        rect,
        4.0,
        Stroke::new(1.0_f32, theme::BORDER),
        egui::StrokeKind::Inside,
    );

    // Editor compacto del nodo seleccionado
    ui.add_space(4.0);
    if !doc.nodes.is_empty() {
        let idx = (*selected_node).min(doc.nodes.len() - 1);
        *selected_node = idx;
        let mut node = doc.nodes[idx].clone();
        let mut changed = false;
        let mut snap = false;
        ui.horizontal(|ui| {
            ui.label(RichText::new(format!("Nodo #{idx}")).strong());
            if ui.selectable_value(&mut node.operation, "move".into(), "MOV").changed()
                || ui.selectable_value(&mut node.operation, "resize".into(), "ESC").changed()
                || ui.selectable_value(&mut node.operation, "rotate".into(), "ROT").changed()
            {
                snap = true;
                changed = true;
            }
            if ui.small_button("Borrar").clicked() {
                outcome.snapshot_before = Some(doc.clone());
                doc.nodes.remove(idx);
                for n in &mut doc.nodes {
                    n.next_node = match n.next_node {
                        Some(v) if v == idx => None,
                        Some(v) if v > idx => Some(v - 1),
                        other => other,
                    };
                }
                if idx < state.node_positions.len() {
                    state.node_positions.remove(idx);
                }
                state.initialized_len = doc.nodes.len();
                *selected_node = idx.min(doc.nodes.len().saturating_sub(1));
                outcome.dirty = true;
                return;
            }
        });
        ui.horizontal(|ui| {
            egui::ComboBox::from_id_salt("graph_target_cb")
                .width(120.0)
                .selected_text(&node.target)
                .show_ui(ui, |ui| {
                    for obj in &doc.objects {
                        if ui.selectable_value(&mut node.target, obj.name.clone(), &obj.name).changed() {
                            snap = true;
                            changed = true;
                        }
                    }
                });
            for v in &mut node.value {
                let r = ui.add(egui::DragValue::new(v).speed(0.1).max_decimals(2));
                snap |= r.drag_started();
                changed |= r.changed();
            }
        });
        if snap {
            outcome.snapshot_before = Some(doc.clone());
        }
        if changed {
            doc.nodes[idx] = node;
            outcome.dirty = true;
        }
    }

    outcome
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auto_layout_places_nodes_without_overlap() {
        let doc = SceneDocument::showcase();
        let mut state = GraphCanvasState::default();
        state.auto_layout(&doc.nodes);
        assert_eq!(state.node_positions.len(), doc.nodes.len());
        assert!((state.zoom - 1.0).abs() < 1e-5);
        for i in 0..state.node_positions.len() {
            let ri = Rect::from_min_size(state.node_positions[i], Vec2::new(CARD_W, CARD_H));
            for j in (i + 1)..state.node_positions.len() {
                let rj = Rect::from_min_size(state.node_positions[j], Vec2::new(CARD_W, CARD_H));
                assert!(!ri.intersects(rj));
            }
        }
    }
}
