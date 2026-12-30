//! Exportadores profesionales nativos en Rust (`export_pro`) para `arco-editor` v3.0:
//! - STL ASCII (impresión 3D / Blender / CAD)
//! - Plano arquitectónico vectorial `.svg`
//! - Ficha técnica autocontenida `.html` con SVG embebido, métricas y paleta.

use crate::mesh::SceneMeshData;
use crate::scene::SceneDocument;
use std::fmt::Write as _;
use std::fs;
use std::path::Path;

/// Exporta la malla sólida actual a formato STL ASCII estándar.
pub fn export_stl_ascii(path: &Path, mesh: &SceneMeshData, solid_name: &str) -> Result<usize, String> {
    let mut out = String::with_capacity(mesh.solid_indices.len() * 64);
    let safe_name: String = solid_name.chars().filter(|c| c.is_alphanumeric() || *c == '_').collect();
    let _ = writeln!(out, "solid {}", if safe_name.is_empty() { "arco_scene" } else { &safe_name });

    let mut tris = 0usize;
    for tri in mesh.solid_indices.chunks_exact(3) {
        let v0 = &mesh.solid_vertices[tri[0] as usize];
        let v1 = &mesh.solid_vertices[tri[1] as usize];
        let v2 = &mesh.solid_vertices[tri[2] as usize];
        let n = v0.normal;
        let _ = writeln!(out, "  facet normal {:.5} {:.5} {:.5}", n[0], n[1], n[2]);
        let _ = writeln!(out, "    outer loop");
        for v in [v0, v1, v2] {
            let _ = writeln!(out, "      vertex {:.5} {:.5} {:.5}", v.pos[0], v.pos[1], v.pos[2]);
        }
        let _ = writeln!(out, "    endloop");
        let _ = writeln!(out, "  endfacet");
        tris += 1;
    }
    let _ = writeln!(out, "endsolid {}", if safe_name.is_empty() { "arco_scene" } else { &safe_name });

    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            let _ = fs::create_dir_all(parent);
        }
    }
    fs::write(path, out).map_err(|e| format!("error escribiendo STL: {e}"))?;
    Ok(tris)
}

/// Genera un plano arquitectónico vectorial en SVG (planta XZ).
pub fn render_svg_blueprint(doc: &SceneDocument) -> String {
    let (mut min_x, mut max_x, mut min_z, mut max_z) = (-10.0_f64, 10.0, -10.0, 10.0);
    if !doc.objects.is_empty() {
        min_x = f64::MAX;
        max_x = f64::MIN;
        min_z = f64::MAX;
        max_z = f64::MIN;
        for o in &doc.objects {
            min_x = min_x.min(o.center[0] - o.size[0] * 0.5);
            max_x = max_x.max(o.center[0] + o.size[0] * 0.5);
            min_z = min_z.min(o.center[2] - o.size[2] * 0.5);
            max_z = max_z.max(o.center[2] + o.size[2] * 0.5);
        }
    }
    let pad = 4.0;
    min_x -= pad;
    max_x += pad;
    min_z -= pad;
    max_z += pad;
    let w_world = (max_x - min_x).max(4.0);
    let h_world = (max_z - min_z).max(4.0);
    let svg_w = 960.0_f64;
    let svg_h = 640.0_f64;
    let scale = (svg_w / w_world).min(svg_h / h_world) * 0.90;
    let off_x = (svg_w - w_world * scale) * 0.5;
    let off_z = (svg_h - h_world * scale) * 0.5;

    let to_svg = |x: f64, z: f64| -> (f64, f64) {
        (off_x + (x - min_x) * scale, off_z + (z - min_z) * scale)
    };

    let mut s = String::with_capacity(8192);
    let _ = writeln!(s, r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 640" width="960" height="640">"##);
    let _ = writeln!(s, r##"  <rect width="960" height="640" fill="#101218"/>"##);

    // Ejes 0,0
    let (zx, _) = to_svg(0.0, 0.0);
    let (_, zz) = to_svg(0.0, 0.0);
    let _ = writeln!(s, r##"  <line x1="{zx:.1}" y1="0" x2="{zx:.1}" y2="640" stroke="#2c3a58" stroke-width="1" stroke-dasharray="4 4"/>"##);
    let _ = writeln!(s, r##"  <line x1="0" y1="{zz:.1}" x2="960" y2="{zz:.1}" stroke="#583038" stroke-width="1" stroke-dasharray="4 4"/>"##);

    let mut order: Vec<usize> = (0..doc.objects.len()).collect();
    order.sort_by(|&a, &b| doc.objects[a].center[1].total_cmp(&doc.objects[b].center[1]));
    for i in order {
        let o = &doc.objects[i];
        let mc = doc.materials.get(o.effective_material()).map(|m| m.color).unwrap_or([0.45, 0.55, 0.72, 1.0]);
        let r = (mc[0].clamp(0.0, 1.0) * 255.0) as u8;
        let g = (mc[1].clamp(0.0, 1.0) * 255.0) as u8;
        let b = (mc[2].clamp(0.0, 1.0) * 255.0) as u8;
        let ry = o.rotation[1].to_radians();
        let (sy, cy) = ry.sin_cos();
        let hx = o.size[0] * 0.5;
        let hz = o.size[2] * 0.5;
        let pts: Vec<String> = [[-hx, -hz], [hx, -hz], [hx, hz], [-hx, hz]]
            .iter()
            .map(|&[lx, lz]| {
                let wx = o.center[0] + lx * cy + lz * sy;
                let wz = o.center[2] - lx * sy + lz * cy;
                let (px, pz) = to_svg(wx, wz);
                format!("{px:.1},{pz:.1}")
            })
            .collect();
        let opacity = if o.collider { "0.68" } else { "0.32" };
        let _ = writeln!(
            s,
            r##"  <polygon points="{}" fill="rgb({r},{g},{b})" fill-opacity="{opacity}" stroke="#d6dbe8" stroke-opacity="0.45" stroke-width="1"/>"##,
            pts.join(" ")
        );
    }

    for e in &doc.entities {
        let (px, pz) = to_svg(e.position[0], e.position[2]);
        let col = match e.kind.as_str() {
            "coin" => "#f5c832",
            "checkpoint" => "#38c8ff",
            _ => "#c068ff",
        };
        let _ = writeln!(s, r##"  <circle cx="{px:.1}" cy="{pz:.1}" r="4.5" fill="{col}"/>"##);
    }
    let (spx, spz) = to_svg(doc.gameplay.spawn[0], doc.gameplay.spawn[2]);
    let (gpx, gpz) = to_svg(doc.gameplay.goal[0], doc.gameplay.goal[2]);
    let _ = writeln!(s, r##"  <circle cx="{spx:.1}" cy="{spz:.1}" r="7" fill="#22d672" stroke="#0c1512" stroke-width="2"/>"##);
    let _ = writeln!(s, r##"  <text x="{:.1}" y="{:.1}" fill="#90f0b8" font-family="monospace" font-size="11">INICIO</text>"##, spx + 9.0, spz + 4.0);
    let _ = writeln!(s, r##"  <circle cx="{gpx:.1}" cy="{gpz:.1}" r="7.5" fill="#e59824" stroke="#18120c" stroke-width="2"/>"##);
    let _ = writeln!(s, r##"  <text x="{:.1}" y="{:.1}" fill="#ffd282" font-family="monospace" font-size="11">META</text>"##, gpx + 10.0, gpz + 4.0);
    let _ = writeln!(s, r##"</svg>"##);
    s
}

pub fn export_svg_blueprint(path: &Path, doc: &SceneDocument) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            let _ = fs::create_dir_all(parent);
        }
    }
    fs::write(path, render_svg_blueprint(doc)).map_err(|e| format!("error escribiendo SVG: {e}"))
}

pub fn export_html_level_sheet(
    path: &Path,
    doc: &SceneDocument,
    title: &str,
    reach_summary: &str,
) -> Result<(), String> {
    let st = doc.stats();
    let svg = render_svg_blueprint(doc);
    let mut swatches = String::new();
    for (i, m) in doc.materials.iter().enumerate() {
        let r = (m.color[0].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8;
        let g = (m.color[1].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8;
        let b = (m.color[2].powf(1.0 / 2.2) * 255.0).clamp(0.0, 255.0) as u8;
        let _ = writeln!(
            swatches,
            r#"<div class="sw"><span style="background:rgb({r},{g},{b})"></span>{i}: {} (M:{:.2} R:{:.2})</div>"#,
            m.name, m.metallic, m.roughness
        );
    }
    let html = format!(
        r#"<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Ficha — {title}</title>
<style>body{{background:#111113;color:#e6e6eb;font-family:system-ui,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px}}
h1{{color:#e59824;margin-bottom:4px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:16px 0}}
.card{{background:#1b1c22;border:1px solid #2e303a;border-radius:6px;padding:12px}}
.swlist{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:6px}}
.sw{{display:flex;align-items:center;gap:8px;font-size:13px}}.sw span{{width:16px;height:16px;border-radius:3px;display:inline-block}}</style></head>
<body><h1>{title}</h1><p style="color:#9a9ca8">Ficha técnica generada por Arco Editor v3.0</p>
<div class="grid">
<div class="card"><b>Objetos</b><br>{} ({} col · {} mov)</div>
<div class="card"><b>Entidades</b><br>{} ({} monedas · {} check · {} port)</div>
<div class="card"><b>Área caminable</b><br>{:.1} m²</div>
<div class="card"><b>Rango Y</b><br>{:.1} .. {:.1} m</div>
</div>
<div class="card"><b>Diagnóstico BFS:</b> {reach_summary}</div>
<h2>Plano Arquitectónico (Planta XZ)</h2>{svg}
<h2>Paleta de Materiales ({})</h2><div class="swlist">{swatches}</div></body></html>"#,
        doc.objects.len(),
        doc.collider_count(),
        doc.mover_count(),
        doc.entities.len(),
        st.coin_count,
        st.checkpoint_count,
        st.portal_count,
        st.walkable_area_m2,
        st.min_y,
        st.max_y,
        doc.materials.len(),
    );
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            let _ = fs::create_dir_all(parent);
        }
    }
    fs::write(path, html).map_err(|e| format!("error escribiendo HTML: {e}"))
}

/// Exporta un pack completo de producción (`.json`, `.obj`, `.stl`, `.svg`, `.html`, `.md` y `.bmp`).
pub fn export_full_level_pack(
    dir: &Path,
    stem: &str,
    doc: &SceneDocument,
    mesh: &SceneMeshData,
    reach_summary: &str,
    bmp_rgba: Option<(u32, u32, &[u8])>,
) -> Result<usize, String> {
    fs::create_dir_all(dir).map_err(|e| format!("error creando carpeta pack: {e}"))?;
    let mut count = 0usize;
    doc.save(&dir.join(format!("{stem}.json")))?;
    count += 1;
    let obj_n = crate::generators::export_wavefront_obj(&dir.join(format!("{stem}.obj")), mesh)?;
    if obj_n > 0 {
        count += 1;
    }
    let stl_n = export_stl_ascii(&dir.join(format!("{stem}.stl")), mesh, stem)?;
    if stl_n > 0 {
        count += 1;
    }
    export_svg_blueprint(&dir.join(format!("{stem}_plano.svg")), doc)?;
    count += 1;
    export_html_level_sheet(&dir.join(format!("{stem}_ficha.html")), doc, stem, reach_summary)?;
    count += 1;
    let st = doc.stats();
    let md = format!(
        "# Pack Completo — {stem}\n\n- Objetos: {}\n- Entidades: {}\n- Área caminable: {:.1} m²\n- BFS: {reach_summary}\n",
        doc.objects.len(), doc.entities.len(), st.walkable_area_m2
    );
    fs::write(dir.join(format!("{stem}_informe.md")), md).map_err(|e| e.to_string())?;
    count += 1;
    if let Some((w, h, rgba)) = bmp_rgba {
        crate::generators::write_bmp_rgba(&dir.join(format!("{stem}_captura.bmp")), w, h, rgba)?;
        count += 1;
    }
    Ok(count)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mesh::{build_scene_mesh, BuildOptions};
    use glam::Vec3;
    use std::collections::HashSet;

    #[test]
    fn exports_stl_svg_and_html_cleanly() {
        let doc = SceneDocument::showcase();
        let mesh = build_scene_mesh(
            &doc,
            None,
            &HashSet::new(),
            BuildOptions {
                show_grid: false,
                show_colliders: false,
                show_markers: false,
                wireframe_overlay: false,
                sim_time: None,
                selected_objects: &HashSet::new(),
                measure_points: None,
                spline_preview: None,
                playtest_player: None,
                playtest_trail: &[],
                show_jump_rings: false,
                show_scale_ref: false,
                scale_ref_pos: Vec3::ZERO,
                brush_reticle: None,
                camera_rail: None,
                ghost_pos: None,
                voxel_preview: None,
                studio_lights: &[],
                player_gliding: false,
                symmetry_mode: crate::symmetry::SymmetryMode::Off,
                grapple_line: None,
                playtest_particles: &[],
                imported_meshes: None,
                tex_slots: None,
                audio_emitters: &[],
                show_audio_gizmos: false,
                mesh_edit: None,
                particle_runtime: None,
                terrain_reticle: None,
                show_navmesh: false,
                nav_grid: None,
                live_enemies: &[],
                opened_doors: None,
                pressed_switches: None,
                collected_items: None,
                playtest_active: false,
            },
        );
        let dir = std::env::temp_dir().join("arco_v3_export_pro_test");
        let _ = fs::remove_dir_all(&dir);
        let tris = export_stl_ascii(&dir.join("level.stl"), &mesh, "test_lvl").unwrap();
        assert!(tris > 100);
        export_svg_blueprint(&dir.join("plan.svg"), &doc).unwrap();
        export_html_level_sheet(&dir.join("sheet.html"), &doc, "Demo", "OK").unwrap();
        assert!(dir.join("plan.svg").exists());
        assert!(dir.join("sheet.html").exists());
        let _ = fs::remove_dir_all(&dir);
    }
}
