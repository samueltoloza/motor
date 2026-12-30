//! Modo de prueba jugable en vivo (`Playtest`) directamente dentro del viewport 3D
//! de `arco-editor` v0.7: gravedad, salto, plataformas móviles, superficies físicas
//! (Normal/Hierba/Hielo/Lodo/Daño/Impulso), monedas, checkpoints, portales y meta.

use crate::mesh::object_rotation;
use crate::scene::SceneDocument;
use glam::Vec3;
use std::collections::HashSet;

const PLAYER_HALF: Vec3 = Vec3::new(0.4, 0.9, 0.4);

#[derive(Clone, Copy, Debug)]
pub struct PlaytestInput {
    pub move_fwd: f32,
    pub move_right: f32,
    pub jump_pressed: bool,
    pub dash_pressed: bool,
    pub slam_pressed: bool,
    pub cam_forward_xz: Vec3,
    pub cam_right_xz: Vec3,
}

#[derive(Clone, Debug)]
pub struct PlaytestState {
    pub active: bool,
    pub pos: Vec3,
    pub vel: Vec3,
    pub yaw: f32,
    pub grounded: bool,
    pub sim_time: f32,
    pub collected_coins: HashSet<usize>,
    pub respawn_pos: Vec3,
    pub reached_goal: bool,
    pub hp: i32,
    pub damage_cd: f32,
    pub portal_cd: f32,
    pub coyote_timer: f32,
    pub jump_buffer: f32,
    pub allow_double_jump: bool,
    pub air_jumps_left: u8,
    pub dash_cd: f32,
    pub dash_timer: f32,
    pub first_person: bool,
    pub wall_sliding: bool,
    pub wall_normal: Vec3,
    pub slamming: bool,
    pub coin_streak: usize,
    pub current_run_ghost: Vec<(f32, Vec3)>,
    pub best_ghost: Vec<(f32, Vec3)>,
    ghost_sample_timer: f32,
    pub best_time_sec: Option<f32>,
    pub status_msg: String,
    pub trail: Vec<Vec3>,
    active_surface: u8,
}

impl Default for PlaytestState {
    fn default() -> Self {
        Self {
            active: false,
            pos: Vec3::new(0.0, 2.0, 0.0),
            vel: Vec3::ZERO,
            yaw: 0.0,
            grounded: false,
            sim_time: 0.0,
            collected_coins: HashSet::new(),
            respawn_pos: Vec3::new(0.0, 2.0, 0.0),
            reached_goal: false,
            hp: 100,
            damage_cd: 0.0,
            portal_cd: 0.0,
            coyote_timer: 0.0,
            jump_buffer: 0.0,
            allow_double_jump: true,
            air_jumps_left: 1,
            dash_cd: 0.0,
            dash_timer: 0.0,
            first_person: false,
            wall_sliding: false,
            wall_normal: Vec3::ZERO,
            slamming: false,
            coin_streak: 0,
            current_run_ghost: Vec::new(),
            best_ghost: Vec::new(),
            ghost_sample_timer: 0.0,
            best_time_sec: None,
            status_msg: String::new(),
            trail: Vec::new(),
            active_surface: 0,
        }
    }
}

impl PlaytestState {
    pub fn start(&mut self, doc: &SceneDocument) {
        let best = self.best_time_sec;
        let dbl = self.allow_double_jump;
        let fp = self.first_person;
        let bg = self.best_ghost.clone();
        self.restart(doc);
        self.best_time_sec = best;
        self.allow_double_jump = dbl;
        self.first_person = fp;
        self.best_ghost = bg;
    }

    pub fn restart(&mut self, doc: &SceneDocument) {
        let sp = Vec3::new(
            doc.gameplay.spawn[0] as f32,
            doc.gameplay.spawn[1] as f32 + PLAYER_HALF.y,
            doc.gameplay.spawn[2] as f32,
        );
        self.active = true;
        self.pos = sp;
        self.vel = Vec3::ZERO;
        self.yaw = 0.0;
        self.grounded = false;
        self.sim_time = 0.0;
        self.collected_coins.clear();
        self.respawn_pos = sp;
        self.reached_goal = false;
        self.hp = 100;
        self.damage_cd = 0.0;
        self.portal_cd = 0.0;
        self.coyote_timer = 0.0;
        self.jump_buffer = 0.0;
        self.air_jumps_left = if self.allow_double_jump { 1 } else { 0 };
        self.dash_cd = 0.0;
        self.dash_timer = 0.0;
        self.wall_sliding = false;
        self.wall_normal = Vec3::ZERO;
        self.slamming = false;
        self.coin_streak = 0;
        self.current_run_ghost.clear();
        self.ghost_sample_timer = 0.0;
        self.active_surface = 0;
        self.trail.clear();
        self.status_msg = "En juego".into();
    }

    pub fn sample_ghost(&self, t: f32) -> Option<Vec3> {
        if self.best_ghost.len() < 2 {
            return None;
        }
        if t <= self.best_ghost[0].0 {
            return Some(self.best_ghost[0].1);
        }
        let last = self.best_ghost.last()?;
        if t >= last.0 {
            return Some(last.1);
        }
        for w in self.best_ghost.windows(2) {
            if t >= w[0].0 && t <= w[1].0 {
                let dt = (w[1].0 - w[0].0).max(0.0001);
                let alpha = ((t - w[0].0) / dt).clamp(0.0, 1.0);
                return Some(w[0].1.lerp(w[1].1, alpha));
            }
        }
        Some(last.1)
    }

    pub fn stop(&mut self) {
        self.active = false;
        self.status_msg.clear();
    }

    pub fn clear_trail(&mut self) {
        self.trail.clear();
    }

    fn respawn(&mut self, msg: &str) {
        self.pos = self.respawn_pos;
        self.vel = Vec3::ZERO;
        self.grounded = false;
        self.hp = 100;
        self.damage_cd = 0.5;
        self.status_msg = msg.into();
    }

    pub fn step(
        &mut self,
        doc: &SceneDocument,
        hidden: &HashSet<String>,
        input: PlaytestInput,
        raw_dt: f32,
    ) {
        if !self.active {
            return;
        }
        let dt = raw_dt.clamp(0.001, 0.033);
        let substeps = if dt > 0.017 { 2 } else { 1 };
        let h = dt / (substeps as f32);

        let total_coins = doc.entities.iter().filter(|e| e.kind == "coin").count();

        if input.jump_pressed {
            self.jump_buffer = 0.12;
        }
        let mut dash_trigger = input.dash_pressed;

        for sub in 0..substeps {
            let _ = sub;
            self.sim_time += h;
            self.damage_cd = (self.damage_cd - h).max(0.0);
            self.portal_cd = (self.portal_cd - h).max(0.0);
            self.coyote_timer = (self.coyote_timer - h).max(0.0);
            self.jump_buffer = (self.jump_buffer - h).max(0.0);
            self.dash_cd = (self.dash_cd - h).max(0.0);
            self.dash_timer = (self.dash_timer - h).max(0.0);

            // Dirección deseada en plano XZ
            let fwd = Vec3::new(input.cam_forward_xz.x, 0.0, input.cam_forward_xz.z).normalize_or_zero();
            let right = Vec3::new(input.cam_right_xz.x, 0.0, input.cam_right_xz.z).normalize_or_zero();
            let mut wish = fwd * input.move_fwd + right * input.move_right;
            if wish.length_squared() > 1.0 {
                wish = wish.normalize();
            }

            if dash_trigger && self.dash_cd <= 0.0 {
                self.dash_timer = 0.16;
                self.dash_cd = 0.90;
                let dir = if wish.length_squared() > 0.04 {
                    wish
                } else {
                    Vec3::new(self.yaw.sin(), 0.0, self.yaw.cos()).normalize_or_zero()
                };
                let dash_spd = (doc.gameplay.move_speed.max(1.0) as f32) * 2.2;
                self.vel.x = dir.x * dash_spd;
                self.vel.z = dir.z * dash_spd;
                self.status_msg = "¡Dash!".into();
            }
            dash_trigger = false;

            let base_speed = doc.gameplay.move_speed.max(0.5) as f32;
            let dash_mult = if self.dash_timer > 0.0 { 2.2 } else { 1.0 };
            let speed_mult = if self.grounded && self.active_surface == 3 {
                0.55 // Lodo
            } else {
                1.0
            };
            let target_vx = wish.x * base_speed * speed_mult * dash_mult;
            let target_vz = wish.z * base_speed * speed_mult * dash_mult;

            // Respuesta horizontal: Hielo desliza suave; normal/hierba responde rápido
            let accel = if self.dash_timer > 0.0 {
                18.0
            } else if self.grounded && self.active_surface == 2 {
                2.2
            } else if self.grounded {
                16.0
            } else {
                6.5
            };
            let blend = (accel * h).clamp(0.0, 1.0);
            self.vel.x += (target_vx - self.vel.x) * blend;
            self.vel.z += (target_vz - self.vel.z) * blend;

            if wish.length_squared() > 0.04 {
                self.yaw = wish.x.atan2(wish.z);
            }

            if self.jump_buffer > 0.0 {
                if self.grounded || self.coyote_timer > 0.0 {
                    self.vel.y = doc.gameplay.jump_speed.max(0.0) as f32;
                    self.grounded = false;
                    self.coyote_timer = 0.0;
                    self.jump_buffer = 0.0;
                    self.slamming = false;
                } else if self.wall_sliding {
                    let jmp = doc.gameplay.jump_speed.max(0.0) as f32;
                    self.vel.y = jmp * 0.98;
                    self.vel.x += self.wall_normal.x * (base_speed * 1.45);
                    self.vel.z += self.wall_normal.z * (base_speed * 1.45);
                    self.wall_sliding = false;
                    self.jump_buffer = 0.0;
                    self.slamming = false;
                    self.status_msg = "¡Wall-Jump!".into();
                } else if self.allow_double_jump && self.air_jumps_left > 0 {
                    self.vel.y = (doc.gameplay.jump_speed.max(0.0) as f32) * 0.94;
                    self.air_jumps_left -= 1;
                    self.jump_buffer = 0.0;
                    self.slamming = false;
                    self.status_msg = "¡Doble salto!".into();
                }
            }

            if input.slam_pressed && !self.grounded && !self.slamming {
                self.slamming = true;
                self.vel.y = -24.0;
                self.status_msg = "¡Ground Pound!".into();
            }

            self.vel.y += (doc.gameplay.gravity as f32) * h;
            if self.wall_sliding && self.vel.y < -3.2 {
                self.vel.y = -3.2;
            }
            self.pos += self.vel * h;

            // Resolver colisiones contra OBB/AABB locales de cada colisionador visible
            let mut was_grounded = false;
            let mut stood_surface = 0u8;
            let mut stood_param = 0u16;
            let mut hit_wall_normal: Option<Vec3> = None;

            for obj in &doc.objects {
                if !obj.collider || hidden.contains(&obj.name) {
                    continue;
                }
                let mut obj_center = Vec3::new(
                    obj.center[0] as f32,
                    obj.center[1] as f32,
                    obj.center[2] as f32,
                );
                if let Some(m) = &obj.mover {
                    let s = (self.sim_time * m.speed as f32).sin();
                    obj_center += Vec3::new(
                        m.offset[0] as f32 * s,
                        m.offset[1] as f32 * s,
                        m.offset[2] as f32 * s,
                    );
                }
                let rot = object_rotation(obj.rotation);
                let inv_rot = rot.inverse();
                let obj_half = Vec3::new(
                    obj.size[0] as f32 * 0.5,
                    obj.size[1] as f32 * 0.5,
                    obj.size[2] as f32 * 0.5,
                );

                // Transformar jugador al espacio local del objeto
                let rel = inv_rot * (self.pos - obj_center);
                let combined = obj_half + PLAYER_HALF;
                let dx = combined.x - rel.x.abs();
                let dy = combined.y - rel.y.abs();
                let dz = combined.z - rel.z.abs();

                if dx > 0.0 && dy > 0.0 && dz > 0.0 {
                    let (push_local, is_floor) = if dy <= dx && dy <= dz {
                        let s = if rel.y >= 0.0 { 1.0 } else { -1.0 };
                        (Vec3::new(0.0, s * dy, 0.0), s > 0.0)
                    } else if dx <= dz {
                        let s = if rel.x >= 0.0 { 1.0 } else { -1.0 };
                        (Vec3::new(s * dx, 0.0, 0.0), false)
                    } else {
                        let s = if rel.z >= 0.0 { 1.0 } else { -1.0 };
                        (Vec3::new(0.0, 0.0, s * dz), false)
                    };

                    let push_world = rot * push_local;
                    self.pos += push_world;

                    let n = push_world.normalize_or_zero();
                    let vn = self.vel.dot(n);
                    if vn < 0.0 {
                        self.vel -= n * vn;
                    }
                    if is_floor && n.y > 0.55 {
                        was_grounded = true;
                        stood_surface = obj.surface;
                        stood_param = obj.surface_param;
                    } else if n.y.abs() < 0.35 {
                        hit_wall_normal = Some(n);
                    }
                }
            }

            if was_grounded && self.slamming {
                self.slamming = false;
                self.status_msg = "¡Impacto!".into();
            }
            self.grounded = was_grounded;
            self.wall_sliding = !self.grounded && hit_wall_normal.is_some();
            self.wall_normal = hit_wall_normal.unwrap_or(Vec3::ZERO);
            self.active_surface = stood_surface;
            if self.grounded {
                self.coyote_timer = 0.12;
                self.air_jumps_left = if self.allow_double_jump { 1 } else { 0 };
            }

            self.ghost_sample_timer += h;
            if self.ghost_sample_timer >= 0.08 && self.current_run_ghost.len() < 1200 {
                self.ghost_sample_timer = 0.0;
                self.current_run_ghost.push((self.sim_time, self.pos));
            }

            if self.grounded {
                match stood_surface {
                    4 => {
                        if self.damage_cd <= 0.0 {
                            let dmg = stood_param.max(10) as i32;
                            self.hp = (self.hp - dmg).max(0);
                            self.damage_cd = 0.8;
                            self.status_msg = format!("¡Daño -{dmg}!");
                            if self.hp <= 0 {
                                self.respawn("Reapareciste en checkpoint");
                            }
                        }
                    }
                    5 => {
                        let boost = (stood_param.max(10)) as f32;
                        self.vel.y = boost;
                        self.grounded = false;
                        self.status_msg = "¡Impulso!".into();
                    }
                    _ => {}
                }
            }

            if self.pos.y < -30.0 {
                self.respawn("Caída — reapareciste");
            }

            let foot_p = self.pos - Vec3::Y * 0.75;
            if self.trail.last().is_none_or(|last| last.distance(foot_p) >= 0.45) {
                self.trail.push(foot_p);
                if self.trail.len() > 400 {
                    self.trail.remove(0);
                }
            }

            // Revisar entidades interactivas
            for (ei, ent) in doc.entities.iter().enumerate() {
                let ep = Vec3::new(
                    ent.position[0] as f32,
                    ent.position[1] as f32,
                    ent.position[2] as f32,
                );
                let hit_r = (ent.radius as f32) + 0.65;
                if self.pos.distance(ep) <= hit_r {
                    match ent.kind.as_str() {
                        "coin" => {
                            if self.collected_coins.insert(ei) {
                                self.coin_streak += 1;
                                self.status_msg = format!(
                                    "Moneda {}/{} (racha ×{})",
                                    self.collected_coins.len(),
                                    total_coins,
                                    self.coin_streak
                                );
                            }
                        }
                        "checkpoint" => {
                            self.respawn_pos = ep + Vec3::Y * 0.4;
                            self.status_msg = format!("Checkpoint: {}", ent.name);
                        }
                        "teleporter" => {
                            if self.portal_cd <= 0.0 {
                                self.pos = Vec3::new(
                                    ent.target[0] as f32,
                                    ent.target[1] as f32 + PLAYER_HALF.y * 0.5,
                                    ent.target[2] as f32,
                                );
                                self.vel = Vec3::ZERO;
                                self.portal_cd = 1.0;
                                self.status_msg = format!("Teletransporte: {}", ent.name);
                            }
                        }
                        _ => {}
                    }
                }
            }

            // Revisar meta
            let goal = Vec3::new(
                doc.gameplay.goal[0] as f32,
                doc.gameplay.goal[1] as f32,
                doc.gameplay.goal[2] as f32,
            );
            if self.pos.distance(goal) <= (doc.gameplay.goal_radius as f32) + 0.5 {
                if !doc.gameplay.require_all_coins || self.collected_coins.len() >= total_coins {
                    if !self.reached_goal {
                        self.reached_goal = true;
                        let t = self.sim_time;
                        if self.best_time_sec.is_none_or(|b| t < b) {
                            self.best_time_sec = Some(t);
                            self.best_ghost = self.current_run_ghost.clone();
                        }
                        self.status_msg = format!("¡META EN {t:.2}s!");
                    }
                } else {
                    self.status_msg = format!(
                        "Faltan monedas ({}/{})",
                        self.collected_coins.len(),
                        total_coins
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::scene::{GameplayEntity, SceneObject};

    fn idle_input() -> PlaytestInput {
        PlaytestInput {
            move_fwd: 0.0,
            move_right: 0.0,
            jump_pressed: false,
            dash_pressed: false,
            slam_pressed: false,
            cam_forward_xz: Vec3::NEG_Z,
            cam_right_xz: Vec3::X,
        }
    }

    #[test]
    fn playtest_lands_jumps_and_bounces_on_impulse_pad() {
        let mut doc = SceneDocument::example();
        doc.gameplay.spawn = [0.0, 2.5, 0.0];
        let mut pt = PlaytestState::default();
        pt.start(&doc);
        let hidden = HashSet::new();

        for _ in 0..90 {
            pt.step(&doc, &hidden, idle_input(), 1.0 / 60.0);
        }
        assert!(pt.grounded);

        // Salto normal
        let mut jmp = idle_input();
        jmp.jump_pressed = true;
        pt.step(&doc, &hidden, jmp, 1.0 / 60.0);
        assert!(!pt.grounded);
        assert!(pt.vel.y > 0.0);

        // Trampolín (surface = 5, param = 14)
        let mut pad = SceneObject::new("Pad", "box", [10.0, 0.5, 0.0], [4.0, 1.0, 4.0]);
        pad.surface = 5;
        pad.surface_param = 14;
        doc.objects.push(pad);
        doc.gameplay.spawn = [10.0, 2.0, 0.0];
        pt.start(&doc);
        for _ in 0..45 {
            pt.step(&doc, &hidden, idle_input(), 1.0 / 60.0);
            if pt.vel.y > 10.0 {
                break;
            }
        }
        assert!(pt.vel.y >= 13.0);
    }

    #[test]
    fn playtest_collects_coin_and_reaches_goal() {
        let mut doc = SceneDocument::example();
        doc.gameplay.spawn = [0.0, 1.2, 0.0];
        doc.gameplay.goal = [0.0, 1.2, 0.0];
        doc.gameplay.require_all_coins = true;
        doc.entities.push(GameplayEntity {
            name: "Moneda1".into(),
            kind: "coin".into(),
            position: [0.0, 1.6, 0.0],
            radius: 1.0,
            target: [0.0, 1.6, 0.0],
        });
        let mut pt = PlaytestState::default();
        pt.start(&doc);
        pt.step(&doc, &HashSet::new(), idle_input(), 1.0 / 60.0);
        assert_eq!(pt.collected_coins.len(), 1);
        assert!(pt.reached_goal);
        assert!(pt.best_time_sec.is_some());
    }

    #[test]
    fn playtest_double_jump_and_dash_work() {
        let mut doc = SceneDocument::example();
        doc.gameplay.spawn = [0.0, 2.5, 0.0];
        let mut pt = PlaytestState::default();
        pt.allow_double_jump = true;
        pt.start(&doc);
        let hidden = HashSet::new();
        for _ in 0..90 {
            pt.step(&doc, &hidden, idle_input(), 1.0 / 60.0);
        }
        assert!(pt.grounded);
        let mut inp = idle_input();
        inp.jump_pressed = true;
        pt.step(&doc, &hidden, inp, 1.0 / 60.0);
        assert!(!pt.grounded);
        pt.step(&doc, &hidden, idle_input(), 1.0 / 60.0);
        // Doble salto en el aire
        let mut inp2 = idle_input();
        inp2.jump_pressed = true;
        inp2.dash_pressed = true;
        inp2.move_fwd = 1.0;
        pt.step(&doc, &hidden, inp2, 1.0 / 60.0);
        assert_eq!(pt.air_jumps_left, 0);
        assert!(pt.dash_cd > 0.0);
        assert!(pt.vel.length() > doc.gameplay.move_speed as f32);

        // Ascender unos fotogramas para probar Ground Pound lejos del suelo
        for _ in 0..12 {
            pt.step(&doc, &hidden, idle_input(), 1.0 / 60.0);
        }
        // Ground Pound en el aire
        let mut slam_in = idle_input();
        slam_in.slam_pressed = true;
        pt.step(&doc, &hidden, slam_in, 1.0 / 60.0);
        assert!(pt.slamming);
        assert!(pt.vel.y < -15.0);
    }

    #[test]
    fn playtest_ghost_samples_recorded_run() {
        let mut pt = PlaytestState::default();
        pt.best_ghost = vec![(0.0, Vec3::ZERO), (1.0, Vec3::new(10.0, 0.0, 0.0))];
        let mid = pt.sample_ghost(0.5).unwrap();
        assert!((mid.x - 5.0).abs() < 0.01);
    }
}
