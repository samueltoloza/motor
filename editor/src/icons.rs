//! Iconos vectoriales monocromos y botones de estudio dibujados con `egui::Painter`
//! para garantizar altura, bordes y contraste uniformes en `arco-editor` v0.6.

use crate::theme;
use egui::{
    Color32, CornerRadius, FontId, Painter, Pos2, Rect, Response, Sense, Stroke, StrokeKind, Ui,
    Vec2,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Icon {
    Undo,
    Redo,
    Save,
    Move,
    Rotate,
    Scale,
    Universal,
    Play,
    Pause,
    Eye,
    EyeOff,
    Lock,
    Unlock,
    Camera,
    Ruler,
    Map,
    Search,
    Command,
    Dice,
    ArrowDown,
    ChevronDown,
    ChevronRight,
    BoxPrim,
    ColumnPrim,
    RampPrim,
    ConePrim,
    SpherePrim,
    StairsPrim,
    ArchPrim,
    TorusPrim,
    Coin,
    Flag,
    Portal,
    Mover,
}

/// Dibuja un icono geométrico centrado dentro de `rect`.
pub fn paint_icon(painter: &Painter, rect: Rect, icon: Icon, color: Color32) {
    let r = rect.shrink((rect.width().min(rect.height()) * 0.14).max(1.0));
    let cx = r.center().x;
    let cy = r.center().y;
    let s = Stroke::new(1.45_f32, color);
    let p = |x: f32, y: f32| Pos2::new(r.left() + r.width() * x, r.top() + r.height() * y);

    match icon {
        Icon::Undo => {
            painter.line_segment([p(0.2, 0.42), p(0.42, 0.2)], s);
            painter.line_segment([p(0.2, 0.42), p(0.42, 0.64)], s);
            painter.line_segment([p(0.22, 0.42), p(0.7, 0.42)], s);
            painter.line_segment([p(0.7, 0.42), p(0.84, 0.56)], s);
            painter.line_segment([p(0.84, 0.56), p(0.84, 0.72)], s);
            painter.line_segment([p(0.84, 0.72), p(0.7, 0.84)], s);
            painter.line_segment([p(0.7, 0.84), p(0.48, 0.84)], s);
        }
        Icon::Redo => {
            painter.line_segment([p(0.8, 0.42), p(0.58, 0.2)], s);
            painter.line_segment([p(0.8, 0.42), p(0.58, 0.64)], s);
            painter.line_segment([p(0.78, 0.42), p(0.3, 0.42)], s);
            painter.line_segment([p(0.3, 0.42), p(0.16, 0.56)], s);
            painter.line_segment([p(0.16, 0.56), p(0.16, 0.72)], s);
            painter.line_segment([p(0.16, 0.72), p(0.3, 0.84)], s);
            painter.line_segment([p(0.3, 0.84), p(0.52, 0.84)], s);
        }
        Icon::Save => {
            painter.add(egui::Shape::closed_line(
                vec![
                    p(0.15, 0.15),
                    p(0.7, 0.15),
                    p(0.85, 0.3),
                    p(0.85, 0.85),
                    p(0.15, 0.85),
                ],
                s,
            ));
            painter.rect_stroke(
                Rect::from_min_max(p(0.3, 0.15), p(0.65, 0.38)),
                1.0,
                s,
                StrokeKind::Inside,
            );
            painter.rect_stroke(
                Rect::from_min_max(p(0.28, 0.56), p(0.72, 0.85)),
                1.0,
                s,
                StrokeKind::Inside,
            );
        }
        Icon::Move => {
            painter.line_segment([p(0.5, 0.12), p(0.5, 0.88)], s);
            painter.line_segment([p(0.12, 0.5), p(0.88, 0.5)], s);
            painter.line_segment([p(0.38, 0.24), p(0.5, 0.12)], s);
            painter.line_segment([p(0.62, 0.24), p(0.5, 0.12)], s);
            painter.line_segment([p(0.38, 0.76), p(0.5, 0.88)], s);
            painter.line_segment([p(0.62, 0.76), p(0.5, 0.88)], s);
            painter.line_segment([p(0.24, 0.38), p(0.12, 0.5)], s);
            painter.line_segment([p(0.24, 0.62), p(0.12, 0.5)], s);
            painter.line_segment([p(0.76, 0.38), p(0.88, 0.5)], s);
            painter.line_segment([p(0.76, 0.62), p(0.88, 0.5)], s);
        }
        Icon::Rotate => {
            let rad = r.width().min(r.height()) * 0.34;
            let pts: Vec<Pos2> = (0..18)
                .map(|i| {
                    let a = -0.35 + (i as f32 / 17.0) * (std::f32::consts::TAU * 0.78);
                    Pos2::new(cx + a.cos() * rad, cy + a.sin() * rad)
                })
                .collect();
            painter.add(egui::Shape::line(pts, s));
            painter.line_segment([p(0.82, 0.2), p(0.82, 0.44)], s);
            painter.line_segment([p(0.58, 0.44), p(0.82, 0.44)], s);
        }
        Icon::Scale => {
            painter.line_segment([p(0.16, 0.84), p(0.45, 0.55)], s);
            painter.line_segment([p(0.84, 0.16), p(0.55, 0.45)], s);
            painter.line_segment([p(0.58, 0.16), p(0.84, 0.16)], s);
            painter.line_segment([p(0.84, 0.16), p(0.84, 0.42)], s);
            painter.line_segment([p(0.16, 0.58), p(0.16, 0.84)], s);
            painter.line_segment([p(0.16, 0.84), p(0.42, 0.84)], s);
        }
        Icon::Universal => {
            painter.circle_stroke(Pos2::new(cx, cy), r.width().min(r.height()) * 0.26, s);
            painter.line_segment([p(0.5, 0.1), p(0.5, 0.28)], s);
            painter.line_segment([p(0.5, 0.72), p(0.5, 0.9)], s);
            painter.line_segment([p(0.1, 0.5), p(0.28, 0.5)], s);
            painter.line_segment([p(0.72, 0.5), p(0.9, 0.5)], s);
        }
        Icon::Play => {
            painter.add(egui::Shape::convex_polygon(
                vec![p(0.24, 0.16), p(0.84, 0.5), p(0.24, 0.84)],
                color,
                Stroke::NONE,
            ));
        }
        Icon::Pause => {
            painter.rect_filled(Rect::from_min_max(p(0.22, 0.18), p(0.42, 0.82)), 1.0, color);
            painter.rect_filled(Rect::from_min_max(p(0.58, 0.18), p(0.78, 0.82)), 1.0, color);
        }
        Icon::Eye => {
            let top = vec![p(0.1, 0.5), p(0.32, 0.24), p(0.68, 0.24), p(0.9, 0.5)];
            let bot = vec![p(0.1, 0.5), p(0.32, 0.76), p(0.68, 0.76), p(0.9, 0.5)];
            painter.add(egui::Shape::line(top, s));
            painter.add(egui::Shape::line(bot, s));
            painter.circle_filled(Pos2::new(cx, cy), r.width().min(r.height()) * 0.13, color);
        }
        Icon::EyeOff => {
            let mid = vec![p(0.1, 0.5), p(0.34, 0.68), p(0.66, 0.68), p(0.9, 0.5)];
            painter.add(egui::Shape::line(mid, s));
            painter.line_segment([p(0.18, 0.2), p(0.82, 0.8)], s);
        }
        Icon::Lock => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.22, 0.45), p(0.78, 0.86)),
                1.5,
                s,
                StrokeKind::Inside,
            );
            painter.line_segment([p(0.34, 0.45), p(0.34, 0.28)], s);
            painter.line_segment([p(0.34, 0.28), p(0.5, 0.16)], s);
            painter.line_segment([p(0.5, 0.16), p(0.66, 0.28)], s);
            painter.line_segment([p(0.66, 0.28), p(0.66, 0.45)], s);
        }
        Icon::Unlock => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.22, 0.48), p(0.78, 0.86)),
                1.5,
                s,
                StrokeKind::Inside,
            );
            painter.line_segment([p(0.34, 0.48), p(0.34, 0.28)], s);
            painter.line_segment([p(0.34, 0.28), p(0.5, 0.16)], s);
            painter.line_segment([p(0.5, 0.16), p(0.66, 0.26)], s);
        }
        Icon::Camera => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.1, 0.3), p(0.9, 0.84)),
                1.5,
                s,
                StrokeKind::Inside,
            );
            painter.line_segment([p(0.3, 0.3), p(0.38, 0.18)], s);
            painter.line_segment([p(0.38, 0.18), p(0.62, 0.18)], s);
            painter.line_segment([p(0.62, 0.18), p(0.7, 0.3)], s);
            painter.circle_stroke(p(0.5, 0.57), r.width().min(r.height()) * 0.16, s);
        }
        Icon::Ruler => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.1, 0.3), p(0.9, 0.7)),
                1.0,
                s,
                StrokeKind::Inside,
            );
            painter.line_segment([p(0.3, 0.3), p(0.3, 0.52)], s);
            painter.line_segment([p(0.5, 0.3), p(0.5, 0.46)], s);
            painter.line_segment([p(0.7, 0.3), p(0.7, 0.52)], s);
        }
        Icon::Map => {
            painter.add(egui::Shape::closed_line(
                vec![
                    p(0.12, 0.25),
                    p(0.37, 0.15),
                    p(0.63, 0.28),
                    p(0.88, 0.18),
                    p(0.88, 0.76),
                    p(0.63, 0.86),
                    p(0.37, 0.73),
                    p(0.12, 0.83),
                ],
                s,
            ));
            painter.line_segment([p(0.37, 0.15), p(0.37, 0.73)], s);
            painter.line_segment([p(0.63, 0.28), p(0.63, 0.86)], s);
        }
        Icon::Search => {
            let rad = r.width().min(r.height()) * 0.27;
            painter.circle_stroke(p(0.42, 0.42), rad, s);
            painter.line_segment([p(0.62, 0.62), p(0.86, 0.86)], s);
        }
        Icon::Command => {
            let rad = r.width().min(r.height()) * 0.14;
            painter.rect_stroke(
                Rect::from_min_max(p(0.34, 0.34), p(0.66, 0.66)),
                0.0,
                s,
                StrokeKind::Inside,
            );
            for (x, y) in [(0.24, 0.24), (0.76, 0.24), (0.24, 0.76), (0.76, 0.76)] {
                painter.circle_stroke(p(x, y), rad, s);
            }
        }
        Icon::Dice => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.16, 0.16), p(0.84, 0.84)),
                2.0,
                s,
                StrokeKind::Inside,
            );
            for (x, y) in [
                (0.34, 0.34),
                (0.66, 0.34),
                (0.5, 0.5),
                (0.34, 0.66),
                (0.66, 0.66),
            ] {
                painter.circle_filled(p(x, y), 1.35, color);
            }
        }
        Icon::ArrowDown => {
            painter.line_segment([p(0.5, 0.16), p(0.5, 0.78)], s);
            painter.line_segment([p(0.26, 0.54), p(0.5, 0.78)], s);
            painter.line_segment([p(0.74, 0.54), p(0.5, 0.78)], s);
            painter.line_segment([p(0.2, 0.88), p(0.8, 0.88)], s);
        }
        Icon::ChevronDown => {
            painter.add(egui::Shape::line(vec![p(0.22, 0.36), p(0.5, 0.66), p(0.78, 0.36)], s));
        }
        Icon::ChevronRight => {
            painter.add(egui::Shape::line(vec![p(0.36, 0.22), p(0.66, 0.5), p(0.36, 0.78)], s));
        }
        Icon::BoxPrim => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.2, 0.22), p(0.8, 0.82)),
                1.0,
                s,
                StrokeKind::Inside,
            );
        }
        Icon::ColumnPrim => {
            painter.rect_stroke(
                Rect::from_min_max(p(0.3, 0.16), p(0.7, 0.84)),
                2.0,
                s,
                StrokeKind::Inside,
            );
            painter.line_segment([p(0.3, 0.28), p(0.7, 0.28)], s);
        }
        Icon::RampPrim => {
            painter.add(egui::Shape::closed_line(
                vec![p(0.16, 0.82), p(0.84, 0.82), p(0.84, 0.24)],
                s,
            ));
        }
        Icon::ConePrim => {
            painter.add(egui::Shape::closed_line(
                vec![p(0.5, 0.16), p(0.82, 0.82), p(0.18, 0.82)],
                s,
            ));
        }
        Icon::SpherePrim => {
            painter.circle_stroke(Pos2::new(cx, cy), r.width().min(r.height()) * 0.34, s);
            painter.line_segment([p(0.18, 0.5), p(0.82, 0.5)], Stroke::new(1.0_f32, color));
        }
        Icon::StairsPrim => {
            painter.add(egui::Shape::line(
                vec![
                    p(0.14, 0.82),
                    p(0.36, 0.82),
                    p(0.36, 0.6),
                    p(0.6, 0.6),
                    p(0.6, 0.38),
                    p(0.84, 0.38),
                    p(0.84, 0.18),
                ],
                s,
            ));
        }
        Icon::ArchPrim => {
            painter.add(egui::Shape::line(
                vec![
                    p(0.18, 0.84),
                    p(0.18, 0.42),
                    p(0.34, 0.2),
                    p(0.66, 0.2),
                    p(0.82, 0.42),
                    p(0.82, 0.84),
                ],
                s,
            ));
            painter.add(egui::Shape::line(
                vec![
                    p(0.36, 0.84),
                    p(0.36, 0.5),
                    p(0.5, 0.38),
                    p(0.64, 0.5),
                    p(0.64, 0.84),
                ],
                s,
            ));
        }
        Icon::TorusPrim => {
            painter.circle_stroke(Pos2::new(cx, cy), r.width().min(r.height()) * 0.36, s);
            painter.circle_stroke(Pos2::new(cx, cy), r.width().min(r.height()) * 0.15, s);
        }
        Icon::Coin => {
            painter.circle_stroke(Pos2::new(cx, cy), r.width().min(r.height()) * 0.34, s);
            painter.circle_filled(Pos2::new(cx, cy), r.width().min(r.height()) * 0.12, color);
        }
        Icon::Flag => {
            painter.line_segment([p(0.28, 0.16), p(0.28, 0.86)], s);
            painter.add(egui::Shape::closed_line(
                vec![p(0.28, 0.18), p(0.8, 0.32), p(0.28, 0.48)],
                s,
            ));
        }
        Icon::Portal => {
            painter.add(egui::Shape::closed_line(
                vec![p(0.5, 0.14), p(0.84, 0.5), p(0.5, 0.86), p(0.16, 0.5)],
                s,
            ));
            painter.circle_filled(Pos2::new(cx, cy), 1.8, color);
        }
        Icon::Mover => {
            painter.line_segment([p(0.14, 0.5), p(0.86, 0.5)], s);
            painter.line_segment([p(0.28, 0.32), p(0.14, 0.5)], s);
            painter.line_segment([p(0.28, 0.68), p(0.14, 0.5)], s);
            painter.line_segment([p(0.72, 0.32), p(0.86, 0.5)], s);
            painter.line_segment([p(0.72, 0.68), p(0.86, 0.5)], s);
        }
    }
}

/// Botón cuadrado `24×24` independiente con icono vectorial centrado.
pub fn icon_button(
    ui: &mut Ui,
    icon: Icon,
    active: bool,
    enabled: bool,
    tooltip: &str,
) -> Response {
    let sense = if enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), sense);
    let bg = if !enabled {
        theme::CARD
    } else if active {
        theme::ACCENT_SOFT
    } else if resp.is_pointer_button_down_on() {
        theme::CONTROL_ACTIVE
    } else if resp.hovered() {
        theme::CONTROL_HOVER
    } else {
        theme::CONTROL
    };
    let border = if active && enabled {
        theme::ACCENT_BORDER
    } else if resp.hovered() && enabled {
        theme::BORDER_STRONG
    } else {
        theme::BORDER
    };
    let fg = if !enabled {
        theme::TEXT_DIM
    } else if active {
        theme::ACCENT_TEXT
    } else {
        theme::TEXT_PRIMARY
    };
    ui.painter().rect_filled(rect, CornerRadius::same(4), bg);
    ui.painter().rect_stroke(
        rect,
        CornerRadius::same(4),
        Stroke::new(1.0_f32, border),
        StrokeKind::Inside,
    );
    paint_icon(ui.painter(), rect.shrink(3.5), icon, fg);
    resp.on_hover_text(tooltip)
}

/// Botón compacto `22×22` diseñado para vivir dentro de `theme::segmented_frame`.
pub fn tray_icon_button(
    ui: &mut Ui,
    icon: Icon,
    active: bool,
    enabled: bool,
    tooltip: &str,
) -> Response {
    let sense = if enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(22.0), sense);
    let bg = if !enabled {
        Color32::TRANSPARENT
    } else if active {
        theme::ACCENT_SOFT
    } else if resp.is_pointer_button_down_on() {
        theme::CONTROL_ACTIVE
    } else if resp.hovered() {
        theme::CONTROL_HOVER
    } else {
        Color32::TRANSPARENT
    };
    let border = if active && enabled {
        theme::ACCENT_BORDER
    } else if resp.hovered() && enabled {
        theme::BORDER_STRONG
    } else {
        Color32::TRANSPARENT
    };
    let fg = if !enabled {
        theme::TEXT_DIM
    } else if active {
        theme::ACCENT_TEXT
    } else if resp.hovered() {
        theme::TEXT_PRIMARY
    } else {
        theme::TEXT_MUTED
    };
    if bg != Color32::TRANSPARENT {
        ui.painter().rect_filled(rect, CornerRadius::same(3), bg);
    }
    if border != Color32::TRANSPARENT {
        ui.painter().rect_stroke(
            rect,
            CornerRadius::same(3),
            Stroke::new(1.0_f32, border),
            StrokeKind::Inside,
        );
    }
    paint_icon(ui.painter(), rect.shrink(3.0), icon, fg);
    resp.on_hover_text(tooltip)
}

/// Botón compacto `18×18` para toggles de ojo/candado/chevron en Jerarquía.
pub fn tiny_icon_button(ui: &mut Ui, icon: Icon, color: Color32, tooltip: &str) -> Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(18.0), Sense::click());
    if resp.hovered() {
        ui.painter()
            .rect_filled(rect, CornerRadius::same(3), theme::CONTROL_HOVER);
    }
    paint_icon(ui.painter(), rect.shrink(1.5), icon, color);
    if tooltip.is_empty() {
        resp
    } else {
        resp.on_hover_text(tooltip)
    }
}

/// Pastilla compacta `24 px` con icono vectorial + etiqueta.
pub fn icon_chip(ui: &mut Ui, icon: Icon, text: &str, active: bool, tooltip: &str) -> Response {
    let font_id = FontId::proportional(12.0);
    let galley = ui
        .painter()
        .layout_no_wrap(text.to_string(), font_id.clone(), Color32::WHITE);
    let pad_x = 8.0;
    let icon_sz = 13.0;
    let gap = 5.0;
    let w = pad_x * 2.0 + icon_sz + gap + galley.size().x;
    let h = 24.0;
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(w, h), Sense::click());

    let bg = if active {
        theme::ACCENT_SOFT
    } else if resp.is_pointer_button_down_on() {
        theme::CONTROL_ACTIVE
    } else if resp.hovered() {
        theme::CONTROL_HOVER
    } else {
        theme::CONTROL
    };
    let border = if active {
        theme::ACCENT_BORDER
    } else if resp.hovered() {
        theme::BORDER_STRONG
    } else {
        theme::BORDER
    };
    let fg = theme::TEXT_PRIMARY;
    let icon_fg = if active { theme::ACCENT_TEXT } else { fg };

    ui.painter().rect_filled(rect, CornerRadius::same(4), bg);
    ui.painter().rect_stroke(
        rect,
        CornerRadius::same(4),
        Stroke::new(1.0_f32, border),
        StrokeKind::Inside,
    );
    let icon_rect = Rect::from_center_size(
        Pos2::new(rect.left() + pad_x + icon_sz * 0.5, rect.center().y),
        Vec2::splat(icon_sz),
    );
    paint_icon(ui.painter(), icon_rect, icon, icon_fg);
    ui.painter().text(
        Pos2::new(icon_rect.right() + gap, rect.center().y),
        egui::Align2::LEFT_CENTER,
        text,
        font_id,
        fg,
    );
    resp.on_hover_text(tooltip)
}

/// Botón de acción principal en sólido **Obsidian Amber** (`24 px`, texto oscuro de alto contraste).
pub fn primary_cta_button(ui: &mut Ui, icon: Icon, text: &str, tooltip: &str) -> Response {
    let font_id = FontId::proportional(12.0);
    let galley = ui
        .painter()
        .layout_no_wrap(text.to_string(), font_id.clone(), Color32::WHITE);
    let pad_x = 10.0;
    let icon_sz = 12.0;
    let gap = 5.0;
    let w = pad_x * 2.0 + icon_sz + gap + galley.size().x;
    let h = 24.0;
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(w, h), Sense::click());

    let bg = if resp.is_pointer_button_down_on() {
        theme::ACCENT_BORDER
    } else if resp.hovered() {
        theme::ACCENT_HOVER
    } else {
        theme::ACCENT
    };
    ui.painter().rect_filled(rect, CornerRadius::same(4), bg);
    let icon_rect = Rect::from_center_size(
        Pos2::new(rect.left() + pad_x + icon_sz * 0.5, rect.center().y),
        Vec2::splat(icon_sz),
    );
    paint_icon(ui.painter(), icon_rect, icon, theme::ON_ACCENT);
    ui.painter().text(
        Pos2::new(icon_rect.right() + gap, rect.center().y),
        egui::Align2::LEFT_CENTER,
        text,
        font_id,
        theme::ON_ACCENT,
    );
    resp.on_hover_text(tooltip)
}

pub fn primitive_icon(kind: &str) -> Icon {
    match kind {
        "column" => Icon::ColumnPrim,
        "ramp" => Icon::RampPrim,
        "cone" => Icon::ConePrim,
        "sphere" => Icon::SpherePrim,
        "stairs" => Icon::StairsPrim,
        "arch" => Icon::ArchPrim,
        "torus" => Icon::TorusPrim,
        _ => Icon::BoxPrim,
    }
}

pub fn entity_icon(kind: &str) -> Icon {
    match kind {
        "coin" => Icon::Coin,
        "checkpoint" => Icon::Flag,
        _ => Icon::Portal,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn primitive_and_entity_icon_mappings_cover_all_kinds() {
        let prims = [
            ("box", Icon::BoxPrim),
            ("column", Icon::ColumnPrim),
            ("ramp", Icon::RampPrim),
            ("cone", Icon::ConePrim),
            ("sphere", Icon::SpherePrim),
            ("stairs", Icon::StairsPrim),
            ("arch", Icon::ArchPrim),
            ("torus", Icon::TorusPrim),
        ];
        for (kind, expected) in prims {
            assert_eq!(primitive_icon(kind), expected);
        }
        assert_eq!(entity_icon("coin"), Icon::Coin);
        assert_eq!(entity_icon("checkpoint"), Icon::Flag);
        assert_eq!(entity_icon("teleporter"), Icon::Portal);
    }
}
