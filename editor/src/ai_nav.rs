//! NavMesh por rejilla (`NavGrid`), búsqueda de caminos **A\*** en 8 direcciones,
//! máquina de estados de IA enemiga (`Idle / Patrol / Chase / Attack / Defeated`)
//! y poses de **animación esquelética procedural** para enemigos articulados.

use crate::mesh::LineVertex;
use crate::scene::SceneDocument;
use glam::Vec3;
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};

#[derive(Clone, Debug, Default)]
pub struct NavGrid {
    pub cell_size: f32,
    pub cols: usize,
    pub rows: usize,
    pub origin_x: f32,
    pub origin_z: f32,
    /// `Some(y_top)` si la celda es caminable; `None` si está bloqueada o vacía.
    pub walkable_y: Vec<Option<f32>>,
}

impl NavGrid {
    pub fn build(doc: &SceneDocument) -> Self {
        let mut min_x = -18.0_f32;
        let mut max_x = 18.0_f32;
        let mut min_z = -24.0_f32;
        let mut max_z = 16.0_f32;
        for o in &doc.objects {
            if !o.collider {
                continue;
            }
            let hx = o.size[0] as f32 * 0.5 + 2.0;
            let hz = o.size[2] as f32 * 0.5 + 2.0;
            min_x = min_x.min(o.center[0] as f32 - hx);
            max_x = max_x.max(o.center[0] as f32 + hx);
            min_z = min_z.min(o.center[2] as f32 - hz);
            max_z = max_z.max(o.center[2] as f32 + hz);
        }
        let cell_size = 1.5_f32;
        let cols = (((max_x - min_x) / cell_size).ceil() as usize).clamp(8, 64);
        let rows = (((max_z - min_z) / cell_size).ceil() as usize).clamp(8, 64);
        let mut walkable_y = vec![None; cols * rows];

        for rz in 0..rows {
            for cx in 0..cols {
                let wx = min_x + (cx as f32 + 0.5) * cell_size;
                let wz = min_z + (rz as f32 + 0.5) * cell_size;
                let mut best_y: Option<f32> = None;
                for o in &doc.objects {
                    if !o.collider || o.mover.is_some() || o.surface == 4 {
                        continue;
                    }
                    let ox = o.center[0] as f32;
                    let oy = o.center[1] as f32;
                    let oz = o.center[2] as f32;
                    let hx = o.size[0] as f32 * 0.5;
                    let hy = o.size[1] as f32 * 0.5;
                    let hz = o.size[2] as f32 * 0.5;
                    if (wx - ox).abs() <= hx && (wz - oz).abs() <= hz {
                        let top = oy + hy;
                        if best_y.is_none_or(|by| top > by) {
                            best_y = Some(top);
                        }
                    }
                }
                if let Some(ty) = best_y {
                    // Verificar que no haya un muro encima bloqueando el paso
                    let blocked = doc.objects.iter().any(|o| {
                        if !o.collider { return false; }
                        let ox = o.center[0] as f32;
                        let oy = o.center[1] as f32;
                        let oz = o.center[2] as f32;
                        let hx = o.size[0] as f32 * 0.5;
                        let hy = o.size[1] as f32 * 0.5;
                        let hz = o.size[2] as f32 * 0.5;
                        (wx - ox).abs() < hx * 0.88
                            && (wz - oz).abs() < hz * 0.88
                            && oy - hy < ty + 1.4
                            && oy + hy > ty + 1.2
                    });
                    if !blocked {
                        walkable_y[rz * cols + cx] = Some(ty);
                    }
                }
            }
        }
        Self {
            cell_size,
            cols,
            rows,
            origin_x: min_x,
            origin_z: min_z,
            walkable_y,
        }
    }

    fn world_to_cell(&self, p: Vec3) -> (i32, i32) {
        let cx = ((p.x - self.origin_x) / self.cell_size).floor() as i32;
        let rz = ((p.z - self.origin_z) / self.cell_size).floor() as i32;
        (cx, rz)
    }

    fn cell_to_world(&self, cx: usize, rz: usize) -> Vec3 {
        let y = self.walkable_y[rz * self.cols + cx].unwrap_or(0.0);
        Vec3::new(
            self.origin_x + (cx as f32 + 0.5) * self.cell_size,
            y,
            self.origin_z + (rz as f32 + 0.5) * self.cell_size,
        )
    }

    pub fn walkable_count(&self) -> usize {
        self.walkable_y.iter().filter(|y| y.is_some()).count()
    }

    pub fn find_path(&self, start: Vec3, goal: Vec3) -> Vec<Vec3> {
        if self.cols == 0 || self.rows == 0 {
            return vec![goal];
        }
        let clamp_cell = |(cx, rz): (i32, i32)| -> (usize, usize) {
            (
                cx.clamp(0, self.cols as i32 - 1) as usize,
                rz.clamp(0, self.rows as i32 - 1) as usize,
            )
        };
        let s = clamp_cell(self.world_to_cell(start));
        let g = clamp_cell(self.world_to_cell(goal));
        if s == g {
            return vec![goal];
        }

        #[derive(Copy, Clone)]
        struct Node {
            f: f32,
            pos: (usize, usize),
        }
        impl PartialEq for Node {
            fn eq(&self, other: &Self) -> bool { self.f == other.f }
        }
        impl Eq for Node {}
        impl Ord for Node {
            fn cmp(&self, other: &Self) -> Ordering {
                other.f.partial_cmp(&self.f).unwrap_or(Ordering::Equal)
            }
        }
        impl PartialOrd for Node {
            fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) }
        }

        let heur = |a: (usize, usize), b: (usize, usize)| -> f32 {
            let dx = a.0 as f32 - b.0 as f32;
            let dz = a.1 as f32 - b.1 as f32;
            (dx * dx + dz * dz).sqrt()
        };

        let mut open = BinaryHeap::new();
        let mut g_score: HashMap<(usize, usize), f32> = HashMap::new();
        let mut came_from: HashMap<(usize, usize), (usize, usize)> = HashMap::new();
        open.push(Node { f: heur(s, g), pos: s });
        g_score.insert(s, 0.0);

        let mut steps = 0usize;
        while let Some(cur) = open.pop() {
            steps += 1;
            if cur.pos == g {
                let mut path = Vec::new();
                let mut k = g;
                path.push(goal);
                while let Some(&prev) = came_from.get(&k) {
                    if prev == s { break; }
                    path.push(self.cell_to_world(prev.0, prev.1));
                    k = prev;
                }
                path.reverse();
                return path;
            }
            if steps > 320 {
                break;
            }
            let cur_y = self.walkable_y[cur.pos.1 * self.cols + cur.pos.0].unwrap_or(start.y);
            let cur_g = *g_score.get(&cur.pos).unwrap_or(&f32::INFINITY);
            for (dx, dz) in [
                (1i32, 0i32), (-1, 0), (0, 1), (0, -1),
                (1, 1), (-1, 1), (1, -1), (-1, -1),
            ] {
                let nx = cur.pos.0 as i32 + dx;
                let nz = cur.pos.1 as i32 + dz;
                if nx < 0 || nz < 0 || nx >= self.cols as i32 || nz >= self.rows as i32 {
                    continue;
                }
                let npos = (nx as usize, nz as usize);
                let Some(ny) = self.walkable_y[npos.1 * self.cols + npos.0] else {
                    continue;
                };
                if (ny - cur_y).abs() > 1.35 {
                    continue;
                }
                let move_c = if dx != 0 && dz != 0 { 1.414 } else { 1.0 };
                let ng = cur_g + move_c;
                if ng < *g_score.get(&npos).unwrap_or(&f32::INFINITY) {
                    came_from.insert(npos, cur.pos);
                    g_score.insert(npos, ng);
                    open.push(Node { f: ng + heur(npos, g), pos: npos });
                }
            }
        }
        vec![goal]
    }

    pub fn append_debug_lines(&self, lines: &mut Vec<LineVertex>) {
        let hs = self.cell_size * 0.42;
        let col = [0.18, 0.92, 0.56, 0.55];
        for rz in 0..self.rows {
            for cx in 0..self.cols {
                let Some(y) = self.walkable_y[rz * self.cols + cx] else {
                    continue;
                };
                let wx = self.origin_x + (cx as f32 + 0.5) * self.cell_size;
                let wz = self.origin_z + (rz as f32 + 0.5) * self.cell_size;
                let yy = y + 0.08;
                let a = [wx - hs, yy, wz - hs];
                let b = [wx + hs, yy, wz - hs];
                let c = [wx + hs, yy, wz + hs];
                let d = [wx - hs, yy, wz + hs];
                for (p0, p1) in [(a, b), (b, c), (c, d), (d, a)] {
                    lines.push(LineVertex { pos: p0, color: col });
                    lines.push(LineVertex { pos: p1, color: col });
                }
            }
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EnemyAiState {
    Idle,
    Patrol,
    Chase,
    Attack,
    Defeated,
}

#[derive(Clone, Debug)]
pub struct LiveEnemy {
    #[allow(dead_code)]
    pub entity_idx: usize,
    pub tag: String,
    pub pos: Vec3,
    pub home: Vec3,
    pub yaw: f32,
    pub hp: i32,
    #[allow(dead_code)]
    pub max_hp: i32,
    pub speed: f32,
    pub detect_radius: f32,
    pub damage: i32,
    pub state: EnemyAiState,
    pub anim_phase: f32,
    pub attack_cd: f32,
    pub path: Vec<Vec3>,
    pub repath_timer: f32,
    pub color: [f32; 3],
}

pub fn step_enemy_ai(enemy: &mut LiveEnemy, player_pos: Vec3, nav: &NavGrid, dt: f32) -> i32 {
    if enemy.state == EnemyAiState::Defeated {
        return 0;
    }
    enemy.attack_cd = (enemy.attack_cd - dt).max(0.0);
    enemy.repath_timer = (enemy.repath_timer - dt).max(0.0);

    let to_player = Vec3::new(player_pos.x - enemy.pos.x, 0.0, player_pos.z - enemy.pos.z);
    let dist = to_player.length();
    let attack_range = 1.65;

    let mut dealt = 0;
    if dist <= attack_range && (player_pos.y - enemy.pos.y).abs() < 2.2 {
        enemy.state = EnemyAiState::Attack;
        enemy.anim_phase += dt * 10.0;
        enemy.yaw = to_player.x.atan2(to_player.z);
        if enemy.attack_cd <= 0.0 {
            dealt = enemy.damage.max(1);
            enemy.attack_cd = 1.15;
        }
    } else if dist <= enemy.detect_radius {
        enemy.state = EnemyAiState::Chase;
        enemy.anim_phase += dt * 8.5;
        if enemy.repath_timer <= 0.0 || enemy.path.is_empty() {
            enemy.path = nav.find_path(enemy.pos, player_pos);
            enemy.repath_timer = 0.45;
        }
        let target = enemy.path.first().copied().unwrap_or(player_pos);
        let dir = Vec3::new(target.x - enemy.pos.x, 0.0, target.z - enemy.pos.z);
        if dir.length() < 0.4 && enemy.path.len() > 1 {
            enemy.path.remove(0);
        } else if dir.length() > 0.05 {
            let step_dir = dir.normalize();
            enemy.pos.x += step_dir.x * enemy.speed * dt;
            enemy.pos.z += step_dir.z * enemy.speed * dt;
            enemy.yaw = step_dir.x.atan2(step_dir.z);
        }
    } else {
        enemy.state = EnemyAiState::Patrol;
        enemy.anim_phase += dt * 4.2;
        let patrol_off = (enemy.anim_phase * 0.28).sin() * 2.4;
        let tgt = Vec3::new(enemy.home.x + patrol_off, enemy.home.y, enemy.home.z);
        let d = tgt - enemy.pos;
        if d.length() > 0.1 {
            let n = Vec3::new(d.x, 0.0, d.z).normalize_or_zero();
            enemy.pos.x += n.x * enemy.speed * 0.45 * dt;
            enemy.yaw = n.x.atan2(n.z.max(1e-4));
        }
    }
    dealt
}

/// Pose articular procedural para renderizar personajes y enemigos animados.
#[derive(Clone, Copy, Debug)]
pub struct SkeletonPose {
    pub bob_y: f32,
    pub arm_l_pitch: f32,
    pub arm_r_pitch: f32,
    pub leg_l_pitch: f32,
    pub leg_r_pitch: f32,
    pub head_nod: f32,
}

pub fn compute_skeleton_pose(state: EnemyAiState, phase: f32) -> SkeletonPose {
    match state {
        EnemyAiState::Chase => SkeletonPose {
            bob_y: (phase * 2.0).sin().abs() * 0.10,
            arm_l_pitch: phase.sin() * 0.85,
            arm_r_pitch: -phase.sin() * 0.85,
            leg_l_pitch: -phase.sin() * 0.8,
            leg_r_pitch: phase.sin() * 0.8,
            head_nod: (phase * 2.0).cos() * 0.08,
        },
        EnemyAiState::Attack => SkeletonPose {
            bob_y: 0.04,
            arm_l_pitch: -1.1,
            arm_r_pitch: -1.3 + phase.sin() * 0.8,
            leg_l_pitch: -0.35,
            leg_r_pitch: 0.35,
            head_nod: 0.22,
        },
        EnemyAiState::Patrol => SkeletonPose {
            bob_y: (phase * 2.0).sin().abs() * 0.04,
            arm_l_pitch: phase.sin() * 0.4,
            arm_r_pitch: -phase.sin() * 0.4,
            leg_l_pitch: -phase.sin() * 0.45,
            leg_r_pitch: phase.sin() * 0.45,
            head_nod: 0.0,
        },
        _ => SkeletonPose {
            bob_y: phase.sin() * 0.03,
            arm_l_pitch: 0.0,
            arm_r_pitch: 0.0,
            leg_l_pitch: 0.0,
            leg_r_pitch: 0.0,
            head_nod: phase.sin() * 0.05,
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn navgrid_builds_and_finds_path() {
        let doc = SceneDocument::showcase();
        let nav = NavGrid::build(&doc);
        assert!(nav.walkable_count() > 10);
        let p = nav.find_path(Vec3::new(0.0, 1.0, 2.0), Vec3::new(0.0, 1.0, -4.0));
        assert!(!p.is_empty());
    }

    #[test]
    fn enemy_ai_chases_and_attacks_player() {
        let doc = SceneDocument::example();
        let nav = NavGrid::build(&doc);
        let mut e = LiveEnemy {
            entity_idx: 0,
            tag: "guard".into(),
            pos: Vec3::new(0.0, 1.0, 0.0),
            home: Vec3::new(0.0, 1.0, 0.0),
            yaw: 0.0,
            hp: 3,
            max_hp: 3,
            speed: 4.0,
            detect_radius: 10.0,
            damage: 20,
            state: EnemyAiState::Patrol,
            anim_phase: 0.0,
            attack_cd: 0.0,
            path: Vec::new(),
            repath_timer: 0.0,
            color: [1.0, 0.2, 0.2],
        };
        let _ = step_enemy_ai(&mut e, Vec3::new(5.0, 1.0, 0.0), &nav, 0.1);
        assert_eq!(e.state, EnemyAiState::Chase);
        assert!(e.pos.x > 0.0);

        let close_p = Vec3::new(e.pos.x + 0.5, 1.0, e.pos.z);
        let dmg = step_enemy_ai(&mut e, close_p, &nav, 0.1);
        assert_eq!(e.state, EnemyAiState::Attack);
        assert_eq!(dmg, 20);
        let pose = compute_skeleton_pose(e.state, 1.2);
        assert!(pose.arm_r_pitch < 0.0);
    }
}
