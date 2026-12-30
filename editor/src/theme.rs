//! Sistema de diseño Obsidian Amber para `arco-editor` v0.6:
//! paleta grafito neutra en 4 niveles de superficie, acento ámbar único,
//! tipografía nativa (`Segoe UI` + `Cascadia Mono`), estilo `egui_dock`
//! y widgets DCC reutilizables (`section_card`, `vec3_rgb`, `segmented_frame`, `pill_toggle`).

use egui::{
    Color32, Context, CornerRadius, FontData, FontDefinitions, FontFamily, FontId, Frame, Margin,
    RichText, Sense, Stroke, StrokeKind, TextStyle, Ui, Vec2,
};
use std::fs;
use std::ops::RangeInclusive;
use std::sync::Arc;

// ── Paleta Obsidian Amber (Blender / Unreal) ───────────────────────────────────

pub const BG_DEEP: Color32 = Color32::from_rgb(17, 17, 19); // #111113
pub const PANEL: Color32 = Color32::from_rgb(24, 24, 28); // #18181C
pub const CARD: Color32 = Color32::from_rgb(32, 32, 38); // #202026
pub const CONTROL: Color32 = Color32::from_rgb(41, 41, 49); // #292931
pub const CONTROL_HOVER: Color32 = Color32::from_rgb(53, 53, 63); // #35353F
pub const CONTROL_ACTIVE: Color32 = Color32::from_rgb(66, 66, 78); // #42424E
pub const BORDER: Color32 = Color32::from_rgb(48, 48, 58); // #30303A
pub const BORDER_STRONG: Color32 = Color32::from_rgb(72, 72, 86); // #484856

pub const ACCENT: Color32 = Color32::from_rgb(229, 152, 36); // #E59824
pub const ACCENT_HOVER: Color32 = Color32::from_rgb(242, 169, 56); // #F2A938
pub const ACCENT_SOFT: Color32 = Color32::from_rgb(54, 41, 21); // #362915 (opaco, alto contraste)
pub const ACCENT_BORDER: Color32 = Color32::from_rgb(168, 112, 28); // #A8701C
pub const ACCENT_TEXT: Color32 = Color32::from_rgb(245, 184, 76); // #F5B84C
pub const ON_ACCENT: Color32 = Color32::from_rgb(17, 17, 19); // #111113

pub const TEXT_PRIMARY: Color32 = Color32::from_rgb(238, 238, 242); // #EEEEF2
pub const TEXT_MUTED: Color32 = Color32::from_rgb(156, 156, 168); // #9C9CA8
pub const TEXT_DIM: Color32 = Color32::from_rgb(108, 108, 120); // #6C6C78

pub const SUCCESS: Color32 = Color32::from_rgb(92, 196, 132);
pub const DANGER: Color32 = Color32::from_rgb(224, 96, 96);
pub const INFO: Color32 = Color32::from_rgb(112, 166, 224);
pub const PORTAL: Color32 = Color32::from_rgb(168, 132, 218);

pub const AXIS_X: Color32 = Color32::from_rgb(196, 76, 76);
pub const AXIS_Y: Color32 = Color32::from_rgb(72, 168, 104);
pub const AXIS_Z: Color32 = Color32::from_rgb(78, 134, 214);

fn install_studio_fonts(ctx: &Context) {
    let mut fonts = FontDefinitions::default();
    let mut loaded_any = false;

    if let Ok(bytes) = fs::read(r"C:\Windows\Fonts\segoeui.ttf") {
        fonts
            .font_data
            .insert("studio_sans".into(), Arc::new(FontData::from_owned(bytes)));
        fonts
            .families
            .entry(FontFamily::Proportional)
            .or_default()
            .insert(0, "studio_sans".into());
        loaded_any = true;
    }

    let mono_bytes = fs::read(r"C:\Windows\Fonts\CascadiaMono.ttf")
        .or_else(|_| fs::read(r"C:\Windows\Fonts\consola.ttf"));
    if let Ok(bytes) = mono_bytes {
        fonts
            .font_data
            .insert("studio_mono".into(), Arc::new(FontData::from_owned(bytes)));
        fonts
            .families
            .entry(FontFamily::Monospace)
            .or_default()
            .insert(0, "studio_mono".into());
        loaded_any = true;
    }

    if loaded_any {
        ctx.set_fonts(fonts);
    }
}

/// Aplica el tema global **Obsidian Amber** a `egui::Context`.
pub fn apply_obsidian_theme(ctx: &Context) {
    install_studio_fonts(ctx);

    let mut visuals = egui::Visuals::dark();
    visuals.window_fill = PANEL;
    visuals.panel_fill = PANEL;
    visuals.extreme_bg_color = BG_DEEP;
    visuals.faint_bg_color = CARD;
    visuals.code_bg_color = BG_DEEP;
    // Dejar `None` para que labels `weak()`, botones deshabilitados y selección conserven contraste natural.
    visuals.override_text_color = None;
    visuals.warn_fg_color = ACCENT_TEXT;
    visuals.error_fg_color = DANGER;
    visuals.hyperlink_color = ACCENT_TEXT;

    visuals.window_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
    visuals.window_corner_radius = 4.0.into();
    visuals.menu_corner_radius = 4.0.into();
    visuals.popup_shadow = egui::Shadow {
        offset: [0, 4],
        blur: 14,
        spread: 0,
        color: Color32::from_rgba_unmultiplied(0, 0, 0, 145),
    };

    visuals.widgets.noninteractive.bg_fill = CARD;
    visuals.widgets.noninteractive.weak_bg_fill = PANEL;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, BORDER);
    visuals.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    visuals.widgets.noninteractive.corner_radius = 4.0.into();

    visuals.widgets.inactive.bg_fill = CONTROL;
    visuals.widgets.inactive.weak_bg_fill = CONTROL;
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, BORDER);
    visuals.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    visuals.widgets.inactive.corner_radius = 4.0.into();

    visuals.widgets.hovered.bg_fill = CONTROL_HOVER;
    visuals.widgets.hovered.weak_bg_fill = CONTROL_HOVER;
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
    visuals.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, Color32::WHITE);
    visuals.widgets.hovered.corner_radius = 4.0.into();

    visuals.widgets.active.bg_fill = CONTROL_ACTIVE;
    visuals.widgets.active.weak_bg_fill = CONTROL_ACTIVE;
    visuals.widgets.active.bg_stroke = Stroke::new(1.0_f32, ACCENT);
    visuals.widgets.active.fg_stroke = Stroke::new(1.0_f32, Color32::WHITE);
    visuals.widgets.active.corner_radius = 4.0.into();

    visuals.widgets.open.bg_fill = CONTROL_HOVER;
    visuals.widgets.open.weak_bg_fill = CONTROL_HOVER;
    visuals.widgets.open.bg_stroke = Stroke::new(1.0_f32, ACCENT_BORDER);
    visuals.widgets.open.fg_stroke = Stroke::new(1.0_f32, Color32::WHITE);
    visuals.widgets.open.corner_radius = 4.0.into();

    // `selection.stroke.color` pinta el texto de `SelectableLabel`/`toggle_value` activos en egui 0.31.
    visuals.selection.bg_fill = ACCENT_SOFT;
    visuals.selection.stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    visuals.striped = false;

    // Forzar tema oscuro y aplicar Obsidian Amber tanto a `dark_style` como a `light_style`
    // para que Windows Light Mode no revierta botones, texto o líneas de `egui_dock`.
    ctx.set_theme(egui::Theme::Dark);
    ctx.all_styles_mut(|style| {
        style.visuals = visuals.clone();
        style.spacing.item_spacing = egui::vec2(6.0, 5.0);
        style.spacing.button_padding = egui::vec2(8.0, 4.0);
        style.spacing.indent = 14.0;
        style.spacing.interact_size.y = 24.0;
        style.spacing.window_margin = Margin::same(10);

        style
            .text_styles
            .insert(TextStyle::Heading, FontId::proportional(14.5));
        style
            .text_styles
            .insert(TextStyle::Body, FontId::proportional(12.5));
        style
            .text_styles
            .insert(TextStyle::Button, FontId::proportional(12.0));
        style
            .text_styles
            .insert(TextStyle::Monospace, FontId::monospace(11.5));
        style
            .text_styles
            .insert(TextStyle::Small, FontId::proportional(10.5));

        style.spacing.scroll = egui::style::ScrollStyle {
            floating: true,
            bar_width: 6.0,
            handle_min_length: 28.0,
            bar_inner_margin: 4.0,
            bar_outer_margin: 2.0,
            floating_width: 3.0,
            floating_allocated_width: 6.0,
            foreground_color: false,
            dormant_background_opacity: 0.0,
            active_background_opacity: 0.25,
            interact_background_opacity: 0.45,
            dormant_handle_opacity: 0.40,
            active_handle_opacity: 0.72,
            interact_handle_opacity: 1.0,
        };
    });
}

/// Estilo `egui_dock` coordinado con la paleta Obsidian Amber.
pub fn dock_style(egui_style: &egui::Style) -> egui_dock::Style {
    let mut style = egui_dock::Style::from_egui(egui_style);
    let top_round = CornerRadius {
        nw: 4,
        ne: 4,
        sw: 0,
        se: 0,
    };

    style.dock_area_padding = Some(Margin::same(3));
    style.main_surface_border_stroke = Stroke::new(1.0_f32, BORDER);
    style.main_surface_border_rounding = 4.0.into();

    style.separator.width = 2.0;
    style.separator.extra_interact_width = 5.0;
    style.separator.color_idle = BG_DEEP;
    style.separator.color_hovered = ACCENT_BORDER;
    style.separator.color_dragged = ACCENT;

    style.tab_bar.bg_fill = BG_DEEP;
    style.tab_bar.height = 26.0;
    style.tab_bar.hline_color = BORDER;
    style.tab_bar.corner_radius = 4.0.into();

    style.tab.tab_body.bg_fill = PANEL;
    style.tab.tab_body.stroke = Stroke::new(1.0_f32, BORDER);
    style.tab.tab_body.inner_margin = Margin::same(8);
    style.tab.tab_body.corner_radius = 4.0.into();
    style.tab.hline_below_active_tab_name = false;

    // Pestañas activas en paneles sin foco: borde neutro discreto (evita ruido visual).
    let active_tab = egui_dock::TabInteractionStyle {
        bg_fill: PANEL,
        outline_color: BORDER_STRONG,
        text_color: TEXT_PRIMARY,
        corner_radius: top_round,
    };
    // Solo el panel actualmente enfocado lleva borde y texto ámbar.
    let focused_tab = egui_dock::TabInteractionStyle {
        bg_fill: PANEL,
        outline_color: ACCENT_BORDER,
        text_color: ACCENT_TEXT,
        corner_radius: top_round,
    };
    style.tab.active = active_tab.clone();
    style.tab.active_with_kb_focus = active_tab;
    style.tab.focused = focused_tab.clone();
    style.tab.focused_with_kb_focus = focused_tab;

    let inactive_tab = egui_dock::TabInteractionStyle {
        bg_fill: BG_DEEP,
        outline_color: Color32::TRANSPARENT,
        text_color: TEXT_MUTED,
        corner_radius: top_round,
    };
    style.tab.inactive = inactive_tab.clone();
    style.tab.inactive_with_kb_focus = inactive_tab;

    style.tab.hovered = egui_dock::TabInteractionStyle {
        bg_fill: CARD,
        outline_color: BORDER,
        text_color: TEXT_PRIMARY,
        corner_radius: top_round,
    };

    style.overlay.selection_color = Color32::from_rgba_unmultiplied(229, 152, 36, 68);
    style.buttons.close_tab_color = TEXT_DIM;
    style.buttons.close_tab_active_color = ACCENT_TEXT;
    style.buttons.close_tab_bg_fill = CONTROL_HOVER;
    style.buttons.close_all_tabs_color = TEXT_DIM;
    style.buttons.close_all_tabs_active_color = ACCENT_TEXT;
    style.buttons.close_all_tabs_bg_fill = CONTROL_HOVER;
    style.buttons.close_all_tabs_border_color = BORDER;
    style.buttons.close_all_tabs_disabled_color = BORDER;
    style.buttons.collapse_tabs_color = TEXT_DIM;
    style.buttons.collapse_tabs_active_color = TEXT_PRIMARY;
    style.buttons.collapse_tabs_bg_fill = CONTROL_HOVER;
    style.buttons.collapse_tabs_border_color = BORDER;
    style.buttons.add_tab_color = TEXT_DIM;
    style.buttons.add_tab_active_color = TEXT_PRIMARY;
    style.buttons.add_tab_bg_fill = CONTROL_HOVER;
    style.buttons.add_tab_border_color = BORDER;
    style.buttons.minimize_window_color = TEXT_DIM;
    style.buttons.minimize_window_active_color = TEXT_PRIMARY;
    style.buttons.minimize_window_bg_fill = CONTROL_HOVER;
    style.buttons.minimize_window_border_color = BORDER;

    style
}

/// Contenedor segmentado compacto para agrupar botones relacionados (toolbar / shading).
pub fn segmented_frame(ui: &mut Ui, add_contents: impl FnOnce(&mut Ui)) {
    Frame::NONE
        .fill(BG_DEEP)
        .stroke(Stroke::new(1.0_f32, BORDER))
        .corner_radius(4.0)
        .inner_margin(Margin::same(2))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 2.0;
                add_contents(ui);
            });
        });
}

/// Botón toggle unificado de estudio (`22 px` o `24 px`, legible en reposo y activo).
pub fn pill_toggle(ui: &mut Ui, label: &str, active: bool, tooltip: &str) -> egui::Response {
    let font_id = FontId::proportional(11.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_string(), font_id.clone(), Color32::WHITE);
    let w = (galley.size().x + 14.0).max(32.0);
    let h = 22.0;
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(w, h), Sense::click());

    let bg = if active {
        ACCENT_SOFT
    } else if resp.is_pointer_button_down_on() {
        CONTROL_ACTIVE
    } else if resp.hovered() {
        CONTROL_HOVER
    } else {
        Color32::TRANSPARENT
    };
    let border = if active {
        ACCENT_BORDER
    } else if resp.hovered() {
        BORDER_STRONG
    } else {
        Color32::TRANSPARENT
    };
    let fg = if active {
        TEXT_PRIMARY
    } else if resp.hovered() {
        TEXT_PRIMARY
    } else {
        TEXT_MUTED
    };

    ui.painter().rect_filled(rect, CornerRadius::same(3), bg);
    if border != Color32::TRANSPARENT {
        ui.painter().rect_stroke(
            rect,
            CornerRadius::same(3),
            Stroke::new(1.0_f32, border),
            StrokeKind::Inside,
        );
    }
    ui.painter()
        .text(rect.center(), egui::Align2::CENTER_CENTER, label, font_id, fg);
    if tooltip.is_empty() {
        resp
    } else {
        resp.on_hover_text(tooltip)
    }
}

/// Tarjeta de sección reutilizable estilo Blender/Unreal (`#202026`, borde `1 px`).
pub fn section_card(ui: &mut Ui, title: &str, add_contents: impl FnOnce(&mut Ui)) {
    Frame::NONE
        .fill(CARD)
        .stroke(Stroke::new(1.0_f32, BORDER))
        .corner_radius(4.0)
        .inner_margin(Margin::same(8))
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.label(RichText::new(title).strong().size(11.5).color(TEXT_MUTED));
            ui.add_space(2.0);
            add_contents(ui);
        });
    ui.add_space(6.0);
}

/// Control `Vec3` estilo DCC con badges laterales **X (rojo) / Y (verde) / Z (azul)**.
/// Devuelve `(drag_started, first_changed_axis_index)`.
pub fn vec3_rgb(
    ui: &mut Ui,
    label: &str,
    val: &mut [f64; 3],
    speed: f64,
    range: RangeInclusive<f64>,
    suffix: &str,
) -> (bool, Option<usize>) {
    ui.label(RichText::new(label).size(11.5).color(TEXT_MUTED));
    let mut drag_started = false;
    let mut changed_axis = None;

    let axes = [("X", AXIS_X), ("Y", AXIS_Y), ("Z", AXIS_Z)];
    let col_w = ((ui.available_width() - 8.0) / 3.0).max(52.0);
    let badge_w = 13.0;
    let drag_w = (col_w - badge_w).max(38.0);

    ui.scope(|ui| {
        ui.spacing_mut().button_padding = egui::vec2(3.0, 2.0);
        ui.spacing_mut().item_spacing.x = 4.0;
        ui.horizontal(|ui| {
            for (i, (axis_lbl, axis_col)) in axes.iter().enumerate() {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 0.0;
                    let (badge_rect, _) =
                        ui.allocate_exact_size(egui::vec2(badge_w, 22.0), Sense::hover());
                    ui.painter().rect_filled(
                        badge_rect,
                        CornerRadius {
                            nw: 3,
                            sw: 3,
                            ne: 0,
                            se: 0,
                        },
                        *axis_col,
                    );
                    ui.painter().text(
                        badge_rect.center(),
                        egui::Align2::CENTER_CENTER,
                        *axis_lbl,
                        FontId::proportional(10.0),
                        Color32::WHITE,
                    );
                    let mut dv = egui::DragValue::new(&mut val[i])
                        .speed(speed)
                        .max_decimals(2)
                        .range(range.clone());
                    if !suffix.is_empty() {
                        dv = dv.suffix(suffix);
                    }
                    let resp = ui.add_sized(egui::vec2(drag_w, 22.0), dv);
                    if resp.drag_started() {
                        drag_started = true;
                    }
                    if resp.changed() && changed_axis.is_none() {
                        changed_axis = Some(i);
                    }
                });
            }
        });
    });

    (drag_started, changed_axis)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rel_luminance(c: Color32) -> f32 {
        let ch = |v: u8| {
            let s = (v as f32) / 255.0;
            if s <= 0.03928 {
                s / 12.92
            } else {
                ((s + 0.055) / 1.055).powf(2.4)
            }
        };
        0.2126 * ch(c.r()) + 0.7152 * ch(c.g()) + 0.0722 * ch(c.b())
    }

    fn contrast_ratio(a: Color32, b: Color32) -> f32 {
        let la = rel_luminance(a);
        let lb = rel_luminance(b);
        let (hi, lo) = if la >= lb { (la, lb) } else { (lb, la) };
        (hi + 0.05) / (lo + 0.05)
    }

    #[test]
    fn obsidian_amber_palette_meets_contrast_targets() {
        assert_eq!(BG_DEEP, Color32::from_rgb(17, 17, 19));
        assert_eq!(ACCENT, Color32::from_rgb(229, 152, 36));
        assert!(contrast_ratio(TEXT_PRIMARY, PANEL) >= 12.0);
        assert!(contrast_ratio(TEXT_PRIMARY, CARD) >= 10.0);
        assert!(contrast_ratio(TEXT_PRIMARY, ACCENT_SOFT) >= 8.0);
        assert!(contrast_ratio(TEXT_MUTED, PANEL) >= 5.5);
        assert!(contrast_ratio(ON_ACCENT, ACCENT) >= 7.0);
    }

    #[test]
    fn apply_obsidian_theme_overrides_both_dark_and_light_styles() {
        let ctx = Context::default();
        apply_obsidian_theme(&ctx);
        assert_eq!(ctx.theme(), egui::Theme::Dark);
        assert_eq!(ctx.style_of(egui::Theme::Dark).visuals.panel_fill, PANEL);
        assert_eq!(ctx.style_of(egui::Theme::Light).visuals.panel_fill, PANEL);
        let ds = dock_style(ctx.style().as_ref());
        assert_eq!(ds.buttons.collapse_tabs_border_color, BORDER);
        assert_eq!(ds.buttons.close_all_tabs_border_color, BORDER);
        assert!(!ctx.style().spacing.scroll.foreground_color);
        assert!(ctx.style().spacing.scroll.bar_width <= 6.0);
    }
}
