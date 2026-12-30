//! Generadores procedimentales, prefabs personalizados del usuario y codificador
//! BMP 24-bit sin dependencias externas para capturas reales de `wgpu`.

use crate::scene::{GameplayEntity, MoverSpec, SceneDocument, SceneObject};
use crate::tools::analyze_jump;
use glam::Vec3;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Self {
        Self(seed.max(1))
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }

    fn next_f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) / ((1u64 << 53) as f64)
    }

    fn range_usize(&mut self, max_excl: usize) -> usize {
        if max_excl == 0 {
            0
        } else {
            (self.next_u64() as usize) % max_excl
        }
    }
}

/// Genera una isla/colina escalonada con bloques estáticos agrupados en `"TerrenoGen"`.
pub fn generate_terraced_terrain(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    cols: usize,
    rows: usize,
    cell_size: f64,
    height_scale: f64,
    seed: u64,
) -> usize {
    let cols = cols.clamp(3, 24);
    let rows = rows.clamp(3, 24);
    let cs = cell_size.clamp(1.0, 12.0);
    let hs = height_scale.clamp(0.5, 16.0);
    let mat_len = doc.materials.len().max(1);
    let phase = (seed as f64) * 0.37;
    let cx = (cols as f64 - 1.0) * 0.5;
    let cz = (rows as f64 - 1.0) * 0.5;
    let mut added = 0usize;

    for r in 0..rows {
        for c in 0..cols {
            let fx = c as f64 - cx;
            let fz = r as f64 - cz;
            let nx = fx / cx.max(1.0);
            let nz = fz / cz.max(1.0);
            let falloff = (1.0 - (nx * nx + nz * nz) * 0.72).clamp(0.05, 1.0);
            let wave = 0.5
                + 0.30 * (fx * 0.55 + phase).sin() * (fz * 0.52 - phase * 0.7).cos()
                + 0.20 * (fx * 0.35 - fz * 0.4 + phase * 1.3).cos();
            let raw_h = (wave * falloff * hs).max(0.5);
            // Cuantizar en terrazas de 0.6 m
            let h = ((raw_h / 0.6).round() * 0.6).max(0.6);

            let (mat, surface) = if h > hs * 0.68 {
                (7.min(mat_len - 1), 2u8) // escarcha / hielo en cimas altas
            } else if h > hs * 0.46 {
                (3.min(mat_len - 1), 0u8) // granito en zona media
            } else {
                (2.min(mat_len - 1), 1u8) // pradera en base
            };

            let mut obj = SceneObject::new(
                doc.unique_name("Terreno"),
                "box",
                [origin[0] + fx * cs, origin[1] + h * 0.5, origin[2] + fz * cs],
                [cs, h, cs],
            );
            obj.material = Some(mat);
            obj.surface = surface;
            obj.group = "TerrenoGen".into();
            doc.objects.push(obj);
            added += 1;
        }
    }
    added
}

/// Genera un circuito jugable de parkour verificando cada brecha con `analyze_jump`.
pub fn generate_parkour_course(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    count: usize,
    difficulty: f64,
    seed: u64,
) -> usize {
    let count = count.clamp(3, 24);
    let diff = difficulty.clamp(0.1, 1.0);
    let mut rng = Rng::new(seed);
    let mat_len = doc.materials.len().max(1);
    let mut added = 0usize;

    // Plataforma inicial
    let start_pos = [origin[0], origin[1], origin[2]];
    let mut start_pad = SceneObject::new(
        doc.unique_name("ParkourInicio"),
        "box",
        start_pos,
        [5.5, 1.0, 5.5],
    );
    start_pad.material = Some(2.min(mat_len - 1));
    start_pad.surface = 1;
    start_pad.group = "Parkour".into();
    doc.objects.push(start_pad);
    added += 1;
    doc.gameplay.spawn = [start_pos[0], start_pos[1] + 1.5, start_pos[2]];

    let mut cur = Vec3::new(start_pos[0] as f32, start_pos[1] as f32, start_pos[2] as f32);
    let mut cur_half_z = 2.75_f32;

    for i in 0..count {
        let is_last = i + 1 == count;
        let is_mid = i == count / 2;
        let dy = ((rng.next_f64() * 2.0 - 0.7) * 0.9 * diff) as f32;
        let probe = analyze_jump(cur, cur + Vec3::new(0.0, dy, -2.0), &doc.gameplay);
        let safe_reach = if probe.reachable {
            probe.max_horiz_reach
        } else {
            3.2
        };
        let gap = (1.1 + rng.next_f64() as f32 * 1.6 * diff as f32).min((safe_reach - 1.4).max(1.2));
        let size_x = if is_last { 6.0 } else { (3.2 - diff * 0.9 + rng.next_f64() * 0.8).max(2.0) };
        let size_z = if is_last { 6.0 } else { (3.2 - diff * 0.8 + rng.next_f64() * 1.0).max(2.2) };
        let next_half_z = size_z as f32 * 0.5;
        let dx = if is_last {
            0.0
        } else {
            ((rng.next_f64() * 2.0 - 1.0) * 2.8 * diff) as f32
        };

        let next_center = Vec3::new(
            cur.x + dx,
            (cur.y + dy).clamp(-4.0, 22.0),
            cur.z - cur_half_z - gap - next_half_z,
        );

        let roll = rng.next_f64();
        let mut obj = SceneObject::new(
            doc.unique_name(if is_last { "ParkourMeta" } else { "ParkourPlat" }),
            "box",
            [next_center.x as f64, next_center.y as f64, next_center.z as f64],
            [size_x, 0.7, size_z],
        );
        obj.group = "Parkour".into();

        if is_last {
            obj.material = Some(11.min(mat_len - 1));
            doc.gameplay.goal = [next_center.x as f64, next_center.y as f64 + 1.4, next_center.z as f64];
            doc.gameplay.goal_radius = 2.2;
        } else if roll < 0.22 {
            // Plataforma móvil horizontal
            obj.material = Some(6.min(mat_len - 1));
            obj.mover = Some(MoverSpec {
                offset: [2.2 * (0.5 + diff * 0.5), 0.0, 0.0],
                speed: 1.4 + diff * 0.6,
            });
        } else if roll < 0.42 {
            // Trampolín
            obj.material = Some(9.min(mat_len - 1));
            obj.surface = 5;
            obj.surface_param = 11;
        } else if roll < 0.60 {
            // Hielo
            obj.material = Some(7.min(mat_len - 1));
            obj.surface = 2;
        } else {
            obj.material = Some(3.min(mat_len - 1));
        }
        doc.objects.push(obj);
        added += 1;

        if is_mid && !is_last {
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("CP_Parkour"),
                kind: "checkpoint".into(),
                position: [next_center.x as f64, next_center.y as f64 + 1.35, next_center.z as f64],
                radius: 1.4,
                target: [next_center.x as f64, next_center.y as f64 + 1.35, next_center.z as f64],
            });
            added += 1;
        } else if !is_last && i % 2 == 0 {
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("MonedaPK"),
                kind: "coin".into(),
                position: [next_center.x as f64, next_center.y as f64 + 1.4, next_center.z as f64],
                radius: 0.85,
                target: [next_center.x as f64, next_center.y as f64 + 1.4, next_center.z as f64],
            });
            added += 1;
        }

        cur = next_center;
        cur_half_z = next_half_z;
    }

    added
}

/// Genera un laberinto/patio murado mediante DFS con arco de entrada y monedas.
pub fn generate_maze_courtyard(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    cols: usize,
    rows: usize,
    cell_size: f64,
    seed: u64,
) -> usize {
    let cols = cols.clamp(3, 9);
    let rows = rows.clamp(3, 9);
    let cs = cell_size.clamp(2.4, 8.0);
    let wall_h = 3.2;
    let wall_t = 0.45;
    let mat_len = doc.materials.len().max(1);
    let mut rng = Rng::new(seed);
    let mut added = 0usize;

    let total_w = cols as f64 * cs;
    let total_d = rows as f64 * cs;
    let x0 = origin[0] - total_w * 0.5;
    let z0 = origin[2] - total_d * 0.5;

    // Suelo único del patio
    let mut floor = SceneObject::new(
        doc.unique_name("SueloLab"),
        "box",
        [origin[0], origin[1] - 0.5, origin[2]],
        [total_w + 1.0, 1.0, total_d + 1.0],
    );
    floor.material = Some(11.min(mat_len - 1));
    floor.group = "Laberinto".into();
    doc.objects.push(floor);
    added += 1;

    // DFS para abrir pasillos: `wall_e[r][c]` = muro este, `wall_s[r][c]` = muro sur
    let mut visited = vec![vec![false; cols]; rows];
    let mut wall_e = vec![vec![true; cols]; rows];
    let mut wall_s = vec![vec![true; cols]; rows];
    let mut stack = vec![(0usize, 0usize)];
    visited[0][0] = true;

    while let Some(&(r, c)) = stack.last() {
        let mut neighbors = Vec::new();
        if r > 0 && !visited[r - 1][c] { neighbors.push((r - 1, c, 0)); }
        if r + 1 < rows && !visited[r + 1][c] { neighbors.push((r + 1, c, 1)); }
        if c > 0 && !visited[r][c - 1] { neighbors.push((r, c - 1, 2)); }
        if c + 1 < cols && !visited[r][c + 1] { neighbors.push((r, c + 1, 3)); }
        if neighbors.is_empty() {
            stack.pop();
        } else {
            let (nr, nc, dir) = neighbors[rng.range_usize(neighbors.len())];
            match dir {
                0 => wall_s[nr][nc] = false,
                1 => wall_s[r][c] = false,
                2 => wall_e[nr][nc] = false,
                _ => wall_e[r][c] = false,
            }
            visited[nr][nc] = true;
            stack.push((nr, nc));
        }
    }

    let mut add_wall = |cx: f64, cz: f64, sx: f64, sz: f64| {
        let mut w = SceneObject::new(
            doc.unique_name("Muro"),
            "box",
            [cx, origin[1] + wall_h * 0.5, cz],
            [sx, wall_h, sz],
        );
        w.material = Some(3.min(mat_len - 1));
        w.group = "Laberinto".into();
        doc.objects.push(w);
        added += 1;
    };

    // Perímetro norte y oeste
    for c in 0..cols {
        if c != 0 {
            add_wall(x0 + (c as f64 + 0.5) * cs, z0, cs + wall_t, wall_t);
        }
    }
    for r in 0..rows {
        add_wall(x0, z0 + (r as f64 + 0.5) * cs, wall_t, cs + wall_t);
    }

    // Muros internos este y sur
    for r in 0..rows {
        for c in 0..cols {
            if wall_e[r][c] {
                add_wall(x0 + (c as f64 + 1.0) * cs, z0 + (r as f64 + 0.5) * cs, wall_t, cs + wall_t);
            }
            if wall_s[r][c] && !(r + 1 == rows && c + 1 == cols) {
                add_wall(x0 + (c as f64 + 0.5) * cs, z0 + (r as f64 + 1.0) * cs, cs + wall_t, wall_t);
            }
        }
    }

    // Arco de entrada y monedas
    let mut entry = SceneObject::new(
        doc.unique_name("ArcoLab"),
        "arch",
        [x0 + 0.5 * cs, origin[1] + 2.1, z0],
        [cs.min(5.0), 4.2, 0.9],
    );
    entry.material = Some(11.min(mat_len - 1));
    entry.group = "Laberinto".into();
    doc.objects.push(entry);
    added += 1;

    doc.gameplay.spawn = [x0 + 0.5 * cs, origin[1] + 1.4, z0 + 0.5 * cs];
    doc.gameplay.goal = [
        x0 + (cols as f64 - 0.5) * cs,
        origin[1] + 1.2,
        z0 + (rows as f64 - 0.5) * cs,
    ];
    for (r, c) in [(0, cols - 1), (rows - 1, 0), (rows / 2, cols / 2)] {
        doc.entities.push(GameplayEntity {
            name: doc.unique_entity_name("MonedaLab"),
            kind: "coin".into(),
            position: [x0 + (c as f64 + 0.5) * cs, origin[1] + 1.2, z0 + (r as f64 + 0.5) * cs],
            radius: 0.85,
            target: [origin[0], origin[1] + 1.2, origin[2]],
        });
        added += 1;
    }

    added
}

/// Genera una escalera de caracol con columna central y peldaños rotados alrededor de Y.
pub fn generate_spiral_staircase(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    steps: usize,
    radius: f64,
    total_height: f64,
) -> usize {
    let steps = steps.clamp(4, 48);
    let r = radius.clamp(1.2, 12.0);
    let h = total_height.clamp(1.5, 40.0);
    let mat_len = doc.materials.len().max(1);
    let mut added = 0usize;

    let mut core = SceneObject::new(
        doc.unique_name("NucleoCaracol"),
        "column",
        [origin[0], origin[1] + h * 0.5, origin[2]],
        [(r * 0.42).max(0.7), h + 0.6, (r * 0.42).max(0.7)],
    );
    core.material = Some(3.min(mat_len - 1));
    core.group = "Caracol".into();
    doc.objects.push(core);
    added += 1;

    let step_h = (h / steps as f64).max(0.22);
    let step_w = r * 0.82;
    let step_d = (std::f64::consts::TAU * r / steps as f64 * 1.35).clamp(0.75, 2.8);

    for k in 0..steps {
        let t = k as f64 / steps as f64;
        let ang = t * std::f64::consts::TAU * 1.25;
        let px = origin[0] + r * 0.72 * ang.cos();
        let pz = origin[2] + r * 0.72 * ang.sin();
        let py = origin[1] + (k as f64 + 0.5) * step_h;
        let mut s = SceneObject::new(
            doc.unique_name("Peldano"),
            "box",
            [px, py, pz],
            [step_w, 0.34, step_d],
        );
        s.rotation = [0.0, -ang.to_degrees(), 0.0];
        s.material = Some(if k % 2 == 0 { 11 } else { 6 }.min(mat_len - 1));
        s.group = "Caracol".into();
        doc.objects.push(s);
        added += 1;
    }

    added
}

/// Genera una ciudadela fortificada con murallas, 4 torres de esquina, puerta en arco,
/// torreón central escalonado, monedas y meta.
pub fn generate_castle_citadel(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    seed: u64,
) -> usize {
    let [ox, oy, oz] = origin;
    let mat_len = doc.materials.len().max(1);
    let _rng = Rng::new(seed);
    let mut added = 0usize;

    let mut add = |prefix: &str, kind: &str, pos: [f64; 3], size: [f64; 3], mat: usize, col: bool| {
        let mut o = SceneObject::new(doc.unique_name(prefix), kind, pos, size);
        o.material = Some(mat.min(mat_len - 1));
        o.collider = col;
        o.group = "Ciudadela".into();
        doc.objects.push(o);
        added += 1;
    };

    // Patio empedrado
    add("PatioCast", "box", [ox, oy - 0.5, oz], [28.0, 1.0, 28.0], 3, true);

    // 4 torres de esquina con tejado cónico
    for (sx, sz) in [(-12.5, -12.5), (12.5, -12.5), (-12.5, 12.5), (12.5, 12.5)] {
        add("TorreEsq", "column", [ox + sx, oy + 4.5, oz + sz], [4.2, 9.0, 4.2], 11, true);
        add("Almena", "box", [ox + sx, oy + 9.4, oz + sz], [4.8, 0.8, 4.8], 3, true);
        add("TejadoTorre", "cone", [ox + sx, oy + 11.4, oz + sz], [4.8, 3.6, 4.8], 4, false);
    }

    // Murallas laterales y trasera
    add("MurallaN", "box", [ox, oy + 2.8, oz - 12.5], [22.0, 5.6, 1.4], 3, true);
    add("MurallaO", "box", [ox - 12.5, oy + 2.8, oz], [1.4, 5.6, 22.0], 3, true);
    add("MurallaE", "box", [ox + 12.5, oy + 2.8, oz], [1.4, 5.6, 22.0], 3, true);
    // Frente con abertura + arco de entrada
    add("MurallaSI", "box", [ox - 7.5, oy + 2.8, oz + 12.5], [7.8, 5.6, 1.4], 3, true);
    add("MurallaSD", "box", [ox + 7.5, oy + 2.8, oz + 12.5], [7.8, 5.6, 1.4], 3, true);
    add("PuertaArco", "arch", [ox, oy + 3.2, oz + 12.5], [7.4, 6.4, 1.8], 11, true);

    // Torreón interior escalonado
    add("TorreonBase", "box", [ox, oy + 1.8, oz - 4.0], [10.0, 3.6, 9.0], 11, true);
    add("TorreonAlto", "box", [ox, oy + 5.6, oz - 5.2], [6.4, 4.0, 6.0], 11, true);
    add("EscaleraTorreon", "stairs", [ox, oy + 1.8, oz + 2.8], [4.2, 3.6, 4.8], 6, true);
    add("ToroReal", "torus", [ox, oy + 9.2, oz - 5.2], [2.6, 0.75, 2.6], 4, false);

    doc.gameplay.spawn = [ox, oy + 1.4, oz + 16.5];
    doc.gameplay.goal = [ox, oy + 8.8, oz - 5.2];
    for (cx, cy, cz) in [
        (ox, oy + 1.4, oz + 8.5),
        (ox - 7.5, oy + 1.4, oz),
        (ox + 7.5, oy + 1.4, oz),
        (ox, oy + 4.8, oz - 1.5),
    ] {
        doc.entities.push(GameplayEntity {
            name: doc.unique_entity_name("MonedaCit"),
            kind: "coin".into(),
            position: [cx, cy, cz],
            radius: 0.85,
            target: [cx, cy, cz],
        });
        added += 1;
    }
    added
}

/// Genera un archipiélago de islas flotantes a distintas alturas con puentes, árboles y trampolines.
pub fn generate_sky_archipelago(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    islands: usize,
    seed: u64,
) -> usize {
    let count = islands.clamp(4, 14);
    let mut rng = Rng::new(seed);
    let mat_len = doc.materials.len().max(1);
    let mut added = 0usize;
    let mut centers = Vec::with_capacity(count);

    for k in 0..count {
        let ang = (k as f64) * 1.15 + rng.next_f64() * 0.35;
        let dist = if k == 0 { 0.0 } else { 8.0 + (k as f64) * 4.2 + rng.next_f64() * 3.0 };
        let px = origin[0] + ang.cos() * dist;
        let pz = origin[2] + ang.sin() * dist;
        let py = origin[1] + (k as f64) * 1.4 + (rng.next_f64() - 0.3) * 1.8;
        let sz = 5.5 + rng.next_f64() * 4.5;
        let (mat, surf) = match k % 4 {
            1 => (7, 2u8), // hielo
            2 => (9, 5u8), // impulso
            3 => (3, 0u8), // piedra
            _ => (2, 1u8), // hierba
        };

        let mut isl = SceneObject::new(
            doc.unique_name("IslaArch"),
            "box",
            [px, py, pz],
            [sz, 1.3, sz],
        );
        isl.material = Some(mat.min(mat_len - 1));
        isl.surface = surf;
        if surf == 5 {
            isl.surface_param = 13;
        }
        isl.group = "Archipielago".into();
        doc.objects.push(isl);
        added += 1;

        // Quilla inferior decorativa tipo cono invertido
        let mut keel = SceneObject::new(
            doc.unique_name("Quilla"),
            "cone",
            [px, py - 2.0, pz],
            [sz * 0.72, 3.0, sz * 0.72],
        );
        keel.rotation = [180.0, 0.0, 0.0];
        keel.material = Some(3.min(mat_len - 1));
        keel.collider = false;
        keel.group = "Archipielago".into();
        doc.objects.push(keel);
        added += 1;

        if k % 2 == 0 {
            let mut tr = SceneObject::new(
                doc.unique_name("TroncoIsl"),
                "column",
                [px + sz * 0.25, py + 1.8, pz - sz * 0.2],
                [0.5, 2.2, 0.5],
            );
            tr.material = Some(6.min(mat_len - 1));
            tr.group = "Archipielago".into();
            doc.objects.push(tr);
            let mut cr = SceneObject::new(
                doc.unique_name("CopaIsl"),
                "cone",
                [px + sz * 0.25, py + 3.6, pz - sz * 0.2],
                [2.4, 2.8, 2.4],
            );
            cr.material = Some(5.min(mat_len - 1));
            cr.collider = false;
            cr.group = "Archipielago".into();
            doc.objects.push(cr);
            added += 2;
        }

        doc.entities.push(GameplayEntity {
            name: doc.unique_entity_name(if k == count / 2 { "CP_Isla" } else { "MonedaIsl" }),
            kind: if k == count / 2 { "checkpoint" } else { "coin" }.into(),
            position: [px, py + 1.9, pz],
            radius: if k == count / 2 { 1.4 } else { 0.85 },
            target: [px, py + 1.9, pz],
        });
        added += 1;
        centers.push([px, py, pz]);
    }

    if let (Some(first), Some(last)) = (centers.first(), centers.last()) {
        doc.gameplay.spawn = [first[0], first[1] + 2.0, first[2]];
        doc.gameplay.goal = [last[0], last[1] + 2.1, last[2]];
    }
    added
}

/// Genera un cañón con acantilados escalonados, lecho de río y 2 puentes en arco.
pub fn generate_canyon_valley(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    length: usize,
    seed: u64,
) -> usize {
    let segs = length.clamp(4, 16);
    let mut rng = Rng::new(seed);
    let mat_len = doc.materials.len().max(1);
    let mut added = 0usize;
    let step_z = 5.0;

    for i in 0..segs {
        let z = origin[2] - (i as f64) * step_z;
        let bed_y = origin[1] - 0.8;
        let mut bed = SceneObject::new(
            doc.unique_name("LechoRio"),
            "box",
            [origin[0], bed_y, z],
            [11.0, 0.8, step_z + 0.2],
        );
        bed.material = Some(8.min(mat_len - 1));
        bed.surface = 3; // lodo
        bed.group = "Canon".into();
        doc.objects.push(bed);
        added += 1;

        for side in [-1.0_f64, 1.0_f64] {
            let h1 = 3.2 + rng.next_f64() * 2.5;
            let h2 = h1 + 2.8 + rng.next_f64() * 2.0;
            let mut ledge = SceneObject::new(
                doc.unique_name("RiscoBajo"),
                "box",
                [origin[0] + side * 7.5, origin[1] + h1 * 0.5 - 0.6, z],
                [5.0, h1, step_z + 0.1],
            );
            ledge.material = Some(3.min(mat_len - 1));
            ledge.group = "Canon".into();
            doc.objects.push(ledge);

            let mut upper = SceneObject::new(
                doc.unique_name("RiscoAlto"),
                "box",
                [origin[0] + side * 12.2, origin[1] + h2 * 0.5 - 0.6, z],
                [4.6, h2, step_z + 0.1],
            );
            upper.material = Some(6.min(mat_len - 1));
            upper.group = "Canon".into();
            doc.objects.push(upper);
            added += 2;
        }

        if i == segs / 3 || i == (segs * 2) / 3 {
            let mut bridge = SceneObject::new(
                doc.unique_name("PuenteCanon"),
                "box",
                [origin[0], origin[1] + 2.8, z],
                [12.0, 0.65, 3.0],
            );
            bridge.material = Some(6.min(mat_len - 1));
            bridge.group = "Canon".into();
            doc.objects.push(bridge);
            doc.entities.push(GameplayEntity {
                name: doc.unique_entity_name("MonedaCanon"),
                kind: "coin".into(),
                position: [origin[0], origin[1] + 4.3, z],
                radius: 0.85,
                target: [origin[0], origin[1] + 4.3, z],
            });
            added += 2;
        }
    }

    doc.gameplay.spawn = [origin[0], origin[1] + 1.0, origin[2]];
    doc.gameplay.goal = [origin[0], origin[1] + 1.0, origin[2] - ((segs - 1) as f64) * step_z];
    added
}

/// Exporta la malla sólida actual directamente desde Rust a formato Wavefront `.obj`.
pub fn export_wavefront_obj(path: &Path, mesh: &crate::mesh::SceneMeshData) -> Result<usize, String> {
    if mesh.solid_vertices.is_empty() || mesh.solid_indices.is_empty() {
        return Err("no hay geometría sólida para exportar".into());
    }
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| format!("no se pudo crear carpeta: {e}"))?;
        }
    }
    let mut out = String::with_capacity(mesh.solid_vertices.len() * 64 + mesh.solid_indices.len() * 16);
    out.push_str("# Exportado por arco-editor v1.0\n");
    for v in &mesh.solid_vertices {
        out.push_str(&format!("v {:.5} {:.5} {:.5}\n", v.pos[0], v.pos[1], v.pos[2]));
    }
    for v in &mesh.solid_vertices {
        out.push_str(&format!("vn {:.4} {:.4} {:.4}\n", v.normal[0], v.normal[1], v.normal[2]));
    }
    let mut tris = 0usize;
    for t in mesh.solid_indices.chunks_exact(3) {
        let a = t[0] + 1;
        let b = t[1] + 1;
        let c = t[2] + 1;
        out.push_str(&format!("f {a}//{a} {b}//{b} {c}//{c}\n"));
        tris += 1;
    }
    fs::write(path, out).map_err(|e| format!("error escribiendo OBJ {path:?}: {e}"))?;
    Ok(tris)
}

// ── Prefabs personalizados del usuario ─────────────────────────────────────────

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CustomPrefab {
    pub name: String,
    pub objects: Vec<SceneObject>,
}

fn prefabs_dir(engine_root: &Path) -> PathBuf {
    engine_root.join("build").join("prefabs")
}

pub fn save_custom_prefab(
    engine_root: &Path,
    name: &str,
    objects: &[SceneObject],
) -> Result<PathBuf, String> {
    let clean: String = name
        .trim()
        .chars()
        .filter(|c| c.is_alphanumeric() || *c == '_' || *c == '-' || *c == ' ')
        .collect();
    if clean.is_empty() || objects.is_empty() {
        return Err("se requiere un nombre válido y al menos un objeto seleccionado".into());
    }
    let count = objects.len() as f64;
    let cx = objects.iter().map(|o| o.center[0]).sum::<f64>() / count;
    let min_y = objects
        .iter()
        .map(|o| o.center[1] - o.size[1] * 0.5)
        .fold(f64::INFINITY, f64::min);
    let cz = objects.iter().map(|o| o.center[2]).sum::<f64>() / count;

    let rel_objs: Vec<SceneObject> = objects
        .iter()
        .map(|o| {
            let mut copy = o.clone();
            copy.center = [o.center[0] - cx, o.center[1] - min_y, o.center[2] - cz];
            copy
        })
        .collect();

    let dir = prefabs_dir(engine_root);
    fs::create_dir_all(&dir).map_err(|e| format!("no se pudo crear carpeta de prefabs: {e}"))?;
    let slug = clean.replace(' ', "_").to_lowercase();
    let path = dir.join(format!("{slug}.prefab.json"));
    let pf = CustomPrefab {
        name: clean,
        objects: rel_objs,
    };
    let text = serde_json::to_string_pretty(&pf)
        .map_err(|e| format!("error serializando prefab: {e}"))?;
    fs::write(&path, text).map_err(|e| format!("error escribiendo prefab: {e}"))?;
    Ok(path)
}

pub fn list_custom_prefabs(engine_root: &Path) -> Vec<CustomPrefab> {
    let dir = prefabs_dir(engine_root);
    let mut out = Vec::new();
    let Ok(entries) = fs::read_dir(dir) else {
        return out;
    };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.file_name()
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.ends_with(".prefab.json"))
        {
            if let Ok(raw) = fs::read_to_string(&p) {
                if let Ok(pf) = serde_json::from_str::<CustomPrefab>(&raw) {
                    if !pf.objects.is_empty() {
                        out.push(pf);
                    }
                }
            }
        }
    }
    out.sort_by(|a, b| a.name.cmp(&b.name));
    out
}

pub fn instantiate_custom_prefab(
    doc: &mut SceneDocument,
    prefab: &CustomPrefab,
    origin: [f64; 3],
) -> Vec<usize> {
    let mut created = Vec::with_capacity(prefab.objects.len());
    let mat_len = doc.materials.len().max(1);
    for orig in &prefab.objects {
        let mut o = orig.clone();
        o.name = doc.unique_name(&orig.name);
        o.center = [
            orig.center[0] + origin[0],
            orig.center[1] + origin[1],
            orig.center[2] + origin[2],
        ];
        if let Some(m) = o.material {
            o.material = Some(m.min(mat_len - 1));
        }
        created.push(doc.objects.len());
        doc.objects.push(o);
    }
    created
}

// ── Codificador BMP 24-bit sin crates externos ────────────────────────────────

pub fn write_bmp_rgba(path: &Path, width: u32, height: u32, rgba: &[u8]) -> Result<(), String> {
    if rgba.len() < (width as usize) * (height as usize) * 4 {
        return Err("buffer RGBA más pequeño que width*height*4".into());
    }
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| format!("no se pudo crear carpeta: {e}"))?;
        }
    }
    let row_stride = ((width * 3 + 3) / 4) * 4;
    let pixel_bytes = row_stride * height;
    let file_size = 54 + pixel_bytes;

    let mut out = Vec::with_capacity(file_size as usize);
    // BITMAPFILEHEADER (14 bytes)
    out.extend_from_slice(b"BM");
    out.extend_from_slice(&file_size.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&54u32.to_le_bytes());
    // BITMAPINFOHEADER (40 bytes)
    out.extend_from_slice(&40u32.to_le_bytes());
    out.extend_from_slice(&(width as i32).to_le_bytes());
    out.extend_from_slice(&(height as i32).to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes());
    out.extend_from_slice(&24u16.to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes());
    out.extend_from_slice(&pixel_bytes.to_le_bytes());
    out.extend_from_slice(&2835i32.to_le_bytes());
    out.extend_from_slice(&2835i32.to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes());

    let pad = (row_stride - width * 3) as usize;
    for y in (0..height).rev() {
        let row_start = (y as usize) * (width as usize) * 4;
        for x in 0..(width as usize) {
            let p = row_start + x * 4;
            out.push(rgba[p + 2]); // B
            out.push(rgba[p + 1]); // G
            out.push(rgba[p]);     // R
        }
        for _ in 0..pad {
            out.push(0);
        }
    }
    fs::write(path, out).map_err(|e| format!("error guardando BMP {path:?}: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_four_generators_produce_valid_scenes() {
        let mut d1 = SceneDocument::example();
        assert!(generate_terraced_terrain(&mut d1, [0.0, 0.0, 0.0], 5, 5, 2.5, 4.0, 7) == 25);
        d1.validate().unwrap();

        let mut d2 = SceneDocument::example();
        assert!(generate_parkour_course(&mut d2, [0.0, 0.0, -8.0], 6, 0.6, 11) > 6);
        d2.validate().unwrap();

        let mut d3 = SceneDocument::example();
        assert!(generate_maze_courtyard(&mut d3, [20.0, 0.0, 0.0], 4, 4, 3.2, 19) > 10);
        d3.validate().unwrap();

        let mut d4 = SceneDocument::example();
        assert!(generate_spiral_staircase(&mut d4, [-12.0, 0.0, 0.0], 10, 3.0, 6.0) == 11);
        d4.validate().unwrap();

        let mut d5 = SceneDocument::example();
        assert!(generate_castle_citadel(&mut d5, [0.0, 0.0, 0.0], 3) > 15);
        d5.validate().unwrap();

        let mut d6 = SceneDocument::example();
        assert!(generate_sky_archipelago(&mut d6, [0.0, 0.0, 0.0], 6, 5) > 12);
        d6.validate().unwrap();

        let mut d7 = SceneDocument::example();
        assert!(generate_canyon_valley(&mut d7, [0.0, 0.0, 0.0], 6, 9) > 15);
        d7.validate().unwrap();

        let mesh = crate::mesh::build_scene_mesh(
            &d5,
            None,
            &std::collections::HashSet::new(),
            crate::mesh::BuildOptions {
                show_grid: false,
                show_colliders: false,
                show_markers: false,
                wireframe_overlay: false,
                sim_time: None,
                selected_objects: &std::collections::HashSet::new(),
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
        let obj_path = std::env::temp_dir().join("arco_v10_export_test.obj");
        let tris = export_wavefront_obj(&obj_path, &mesh).unwrap();
        assert!(tris > 100);
        let content = fs::read_to_string(&obj_path).unwrap();
        assert!(content.contains("\nv ") && content.contains("\nvn ") && content.contains("\nf "));
        let _ = fs::remove_file(&obj_path);
    }

    #[test]
    fn custom_prefab_roundtrip_and_bmp_writer_work() {
        let tmp = std::env::temp_dir().join("arco_editor_v5_test");
        let _ = fs::remove_dir_all(&tmp);

        let base = SceneDocument::example();
        save_custom_prefab(&tmp, "Mi Bloque", &base.objects).unwrap();
        let list = list_custom_prefabs(&tmp);
        assert_eq!(list.len(), 1);
        assert_eq!(list[0].name, "Mi Bloque");

        let mut target = SceneDocument::example();
        let created = instantiate_custom_prefab(&mut target, &list[0], [10.0, 0.0, -5.0]);
        assert_eq!(created.len(), 2);
        target.validate().unwrap();

        let bmp = tmp.join("shot.bmp");
        let rgba = [255u8, 128, 64, 255].repeat(3 * 2);
        write_bmp_rgba(&bmp, 3, 2, &rgba).unwrap();
        let bytes = fs::read(&bmp).unwrap();
        assert_eq!(&bytes[0..2], b"BM");
        // row_stride = ((3*3+3)/4)*4 = 12, 2 rows = 24, total = 54 + 24 = 78 bytes
        assert_eq!(bytes.len(), 78);

        let _ = fs::remove_dir_all(&tmp);
    }
}
