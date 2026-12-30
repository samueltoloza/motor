//! Modo de prueba jugable en vivo (`Playtest`) directamente dentro del viewport 3D
//! de `arco-editor` v0.7: gravedad, salto, plataformas móviles, superficies físicas
//! (Normal/Hierba/Hielo/Lodo/Daño/Impulso), monedas, checkpoints, portales y meta.

use crate::ai_nav::{step_enemy_ai, EnemyAiState, LiveEnemy, NavGrid};
use crate::game_entities::ExtendedEntityKind;
use crate::mesh::object_rotation;
use crate::scene::SceneDocument;
use crate::script_engine::{parse_level_script, EventTrigger, ScriptAction, ScriptRule};
use glam::Vec3;
use std::collections::HashSet;

const PLAYER_HALF: Vec3 = Vec3::new(0.4, 0.9, 0.4);

#[derive(Clone, Copy, Debug)]
pub struct ActionParticle {
    pub pos: Vec3,
    pub vel: Vec3,
    pub life: f32,
    pub color: [f32; 4],
}

#[derive(Clone, Copy, Debug)]
pub struct PlaytestInput {
    pub move_fwd: f32,
    pub move_right: f32,
    pub jump_pressed: bool,
    pub jump_held: bool,
    pub dash_pressed: bool,
    pub slam_pressed: bool,
    pub grapple_target: Option<Vec3>,
    pub attack_pressed: bool,
    pub interact_pressed: bool,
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
    pub gliding: bool,
    pub slow_mo: bool,
    pub grapple_anchor: Option<Vec3>,
    pub grapple_timer: f32,
    pub particles: Vec<ActionParticle>,
    pub medal: Option<&'static str>,
    pub coin_streak: usize,
    warp_cursor: usize,
    pub current_run_ghost: Vec<(f32, Vec3)>,
    pub best_ghost: Vec<(f32, Vec3)>,
    ghost_sample_timer: f32,
    pub best_time_sec: Option<f32>,
    pub status_msg: String,
    pub trail: Vec<Vec3>,
    pub score: i32,
    pub keys_collected: HashSet<String>,
    pub opened_doors: HashSet<String>,
    pub pressed_switches: HashSet<String>,
    pub collected_items: HashSet<usize>,
    pub active_dialogue: Option<(String, String, f32)>,
    pub enemies: Vec<LiveEnemy>,
    pub nav_grid: NavGrid,
    pub attack_cd: f32,
    pub attack_flash: f32,
    pub defeated: bool,
    pub pending_sfx: Vec<String>,
    fired_rules: HashSet<usize>,
    compiled_rules: Vec<ScriptRule>,
    inside_zones: HashSet<String>,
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
            gliding: false,
            slow_mo: false,
            grapple_anchor: None,
            grapple_timer: 0.0,
            particles: Vec::new(),
            medal: None,
            coin_streak: 0,
            warp_cursor: 0,
            current_run_ghost: Vec::new(),
            best_ghost: Vec::new(),
            ghost_sample_timer: 0.0,
            best_time_sec: None,
            status_msg: String::new(),
            trail: Vec::new(),
            score: 0,
            keys_collected: HashSet::new(),
            opened_doors: HashSet::new(),
            pressed_switches: HashSet::new(),
            collected_items: HashSet::new(),
            active_dialogue: None,
            enemies: Vec::new(),
            nav_grid: NavGrid::default(),
            attack_cd: 0.0,
            attack_flash: 0.0,
            defeated: false,
            pending_sfx: Vec::new(),
            fired_rules: HashSet::new(),
            compiled_rules: Vec::new(),
            inside_zones: HashSet::new(),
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
        self.gliding = false;
        self.grapple_anchor = None;
        self.grapple_timer = 0.0;
        self.particles.clear();
        self.medal = None;
        self.coin_streak = 0;
        self.warp_cursor = 0;
        self.current_run_ghost.clear();
        self.ghost_sample_timer = 0.0;
        self.active_surface = 0;
        self.trail.clear();
        self.score = 0;
        self.keys_collected.clear();
        self.opened_doors.clear();
        self.pressed_switches.clear();
        self.collected_items.clear();
        self.active_dialogue = None;
        self.attack_cd = 0.0;
        self.attack_flash = 0.0;
        self.defeated = false;
        self.pending_sfx.clear();
        self.fired_rules.clear();
        self.inside_zones.clear();

        self.nav_grid = NavGrid::build(doc);
        self.enemies.clear();
        for (i, ge) in doc.studio.game_entities.iter().enumerate() {
            if ge.enabled && ge.kind == ExtendedEntityKind::Enemy {
                let p = Vec3::new(ge.position[0] as f32, ge.position[1] as f32, ge.position[2] as f32);
                self.enemies.push(LiveEnemy {
                    entity_idx: i,
                    tag: ge.tag.clone(),
                    pos: p,
                    home: p,
                    yaw: 0.0,
                    hp: ge.hp.max(1),
                    max_hp: ge.hp.max(1),
                    speed: ge.speed.max(0.5),
                    detect_radius: ge.detect_radius.max(2.0),
                    damage: ge.damage.max(5),
                    state: EnemyAiState::Patrol,
                    anim_phase: (i as f32) * 1.1,
                    attack_cd: 0.0,
                    path: Vec::new(),
                    repath_timer: 0.0,
                    color: ge.color,
                });
            }
        }
        self.compiled_rules = doc.studio.script_rules.clone();
        if !doc.studio.level_script.trim().is_empty() {
            if let Ok(extra) = parse_level_script(&doc.studio.level_script) {
                self.compiled_rules.extend(extra);
            }
        }
        self.status_msg = "En juego".into();
        self.fire_event(&EventTrigger::OnLevelStart);
    }

    fn execute_action(&mut self, act: &ScriptAction) {
        match act {
            ScriptAction::OpenDoor(tag) => {
                self.opened_doors.insert(tag.clone());
                self.status_msg = format!("Puerta abierta: {tag}");
            }
            ScriptAction::CloseDoor(tag) => {
                self.opened_doors.remove(tag);
            }
            ScriptAction::ShowDialogue { speaker, text, duration } => {
                self.active_dialogue = Some((speaker.clone(), text.clone(), duration.max(1.0)));
            }
            ScriptAction::DamagePlayer(d) => {
                self.hp = (self.hp - *d).max(0);
                if self.hp <= 0 {
                    self.defeated = true;
                }
            }
            ScriptAction::HealPlayer(h) => {
                self.hp = (self.hp + *h).min(100);
            }
            ScriptAction::AddScore(p) => {
                self.score += *p;
            }
            ScriptAction::TeleportPlayer(pos) => {
                self.pos = Vec3::new(pos[0] as f32, pos[1] as f32, pos[2] as f32);
                self.vel = Vec3::ZERO;
            }
            ScriptAction::PlaySfx(s) => {
                self.pending_sfx.push(s.clone());
            }
            ScriptAction::WinLevel => {
                self.reached_goal = true;
                self.medal.get_or_insert("ORO");
            }
        }
    }

    fn fire_event(&mut self, ev: &EventTrigger) {
        let mut to_run = Vec::new();
        for (idx, rule) in self.compiled_rules.iter().enumerate() {
            if !rule.enabled {
                continue;
            }
            if rule.once && self.fired_rules.contains(&idx) {
                continue;
            }
            if &rule.trigger == ev {
                to_run.push(idx);
            }
        }
        for idx in to_run {
            self.fired_rules.insert(idx);
            let acts = self.compiled_rules[idx].actions.clone();
            for a in &acts {
                self.execute_action(a);
            }
        }
    }

    pub fn warp_next_checkpoint(&mut self, doc: &SceneDocument) -> bool {
        let mut pts: Vec<(String, Vec3)> = vec![(
            "Inicio".into(),
            Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32 + PLAYER_HALF.y, doc.gameplay.spawn[2] as f32),
        )];
        for e in &doc.entities {
            if e.kind == "checkpoint" {
                pts.push((
                    e.name.clone(),
                    Vec3::new(e.position[0] as f32, e.position[1] as f32 + PLAYER_HALF.y, e.position[2] as f32),
                ));
            }
        }
        pts.push((
            "Meta".into(),
            Vec3::new(doc.gameplay.goal[0] as f32, doc.gameplay.goal[1] as f32 + PLAYER_HALF.y, doc.gameplay.goal[2] as f32),
        ));
        self.warp_cursor = (self.warp_cursor + 1) % pts.len();
        let (lbl, p) = &pts[self.warp_cursor];
        self.pos = *p;
        self.vel = Vec3::ZERO;
        self.grounded = false;
        self.slamming = false;
        self.status_msg = format!("Salto → {lbl}");
        true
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

    fn spawn_burst(&mut self, origin: Vec3, color: [f32; 4], count: usize, speed: f32) {
        if self.particles.len() > 140 {
            return;
        }
        for i in 0..count {
            let a = std::f32::consts::TAU * (i as f32) / (count.max(1) as f32);
            self.particles.push(ActionParticle {
                pos: origin,
                vel: Vec3::new(a.cos() * speed, speed * 0.85, a.sin() * speed),
                life: 0.45,
                color,
            });
        }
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
        let raw_scaled = if self.slow_mo { raw_dt * 0.35 } else { raw_dt };
        let dt = raw_scaled.clamp(0.001, 0.033);
        let substeps = if dt > 0.017 { 2 } else { 1 };
        let h = dt / (substeps as f32);

        let total_coins = doc.entities.iter().filter(|e| e.kind == "coin").count();

        if input.jump_pressed {
            self.jump_buffer = 0.12;
        }
        if let Some(gt) = input.grapple_target {
            if self.pos.distance(gt) <= 45.0 {
                self.grapple_anchor = Some(gt);
                self.grapple_timer = 0.55;
                self.grounded = false;
                self.slamming = false;
                self.spawn_burst(gt, [0.22, 0.94, 1.0, 1.0], 8, 3.2);
                self.status_msg = "¡Gancho!".into();
            }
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
            if self.grapple_timer > 0.0 {
                self.grapple_timer = (self.grapple_timer - h).max(0.0);
                if let Some(anchor) = self.grapple_anchor {
                    let to_a = anchor - self.pos;
                    let d = to_a.length();
                    if d < 1.6 || self.grapple_timer <= 0.0 {
                        self.grapple_anchor = None;
                        self.grapple_timer = 0.0;
                    } else {
                        self.vel = (to_a / d) * 19.0 + Vec3::Y * 2.2;
                    }
                }
            }
            for pt in &mut self.particles {
                pt.pos += pt.vel * h;
                pt.vel.y -= 9.8 * h;
                pt.life -= h;
            }
            self.particles.retain(|p| p.life > 0.0);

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
                self.spawn_burst(self.pos, [0.25, 0.90, 1.0, 0.9], 6, 2.4);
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
                self.gliding = false;
            } else if input.jump_held && !self.grounded && !self.slamming && self.vel.y < -2.8 {
                self.vel.y = -2.8;
                self.gliding = true;
            } else {
                self.gliding = false;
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
                self.spawn_burst(self.pos - Vec3::Y * 0.85, [0.95, 0.92, 0.85, 0.95], 10, 4.0);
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
                                self.spawn_burst(ep, [1.0, 0.82, 0.16, 1.0], 10, 3.6);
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
                        let sp_v = Vec3::new(doc.gameplay.spawn[0] as f32, doc.gameplay.spawn[1] as f32, doc.gameplay.spawn[2] as f32);
                        let par_time = (sp_v.distance(goal) / (doc.gameplay.move_speed.max(1.0) as f32)) + (total_coins as f32) * 1.1 + 3.0;
                        let m = if t <= par_time * 0.95 {
                            "ORO"
                        } else if t <= par_time * 1.45 {
                            "PLATA"
                        } else {
                            "BRONCE"
                        };
                        self.medal = Some(m);
                        if self.best_time_sec.is_none_or(|b| t < b) {
                            self.best_time_sec = Some(t);
                            self.best_ghost = self.current_run_ghost.clone();
                        }
                        self.spawn_burst(goal, [1.0, 0.82, 0.18, 1.0], 16, 5.2);
                        self.status_msg = format!("¡META EN {t:.2}s! [{m}]");
                    }
                } else {
                    self.status_msg = format!(
                        "Faltan monedas ({}/{})",
                        self.collected_coins.len(),
                        total_coins
                    );
                }
            }

            // ── Entidades extendidas v7.0, Scripting y Enemigos IA ──
            self.attack_cd = (self.attack_cd - h).max(0.0);
            self.attack_flash = (self.attack_flash - h).max(0.0);
            if let Some((_, _, ref mut rem)) = self.active_dialogue {
                *rem -= h;
                if *rem <= 0.0 {
                    self.active_dialogue = None;
                }
            }
            if !self.collected_coins.is_empty() {
                let c_n = self.collected_coins.len();
                self.fire_event(&EventTrigger::OnCoinsReached(c_n));
            }

            let mut pending_events = Vec::new();
            for (gi, ge) in doc.studio.game_entities.iter().enumerate() {
                if !ge.enabled {
                    continue;
                }
                let gp = Vec3::new(ge.position[0] as f32, ge.position[1] as f32, ge.position[2] as f32);
                let dist = self.pos.distance(gp);
                match ge.kind {
                    ExtendedEntityKind::Door => {
                        if !self.opened_doors.contains(&ge.tag) {
                            let hs = Vec3::new(ge.size[0] as f32 * 0.5, ge.size[1] as f32 * 0.5, ge.size[2] as f32 * 0.5);
                            let dx = self.pos.x - gp.x;
                            let dy = (self.pos.y - gp.y).abs();
                            let dz = self.pos.z - gp.z;
                            if dx.abs() < hs.x + PLAYER_HALF.x && dz.abs() < hs.z + PLAYER_HALF.z && dy < hs.y + PLAYER_HALF.y {
                                if !ge.required_key.is_empty() && self.keys_collected.contains(&ge.required_key) {
                                    self.opened_doors.insert(ge.tag.clone());
                                    self.spawn_burst(gp, [1.0, 0.85, 0.25, 1.0], 10, 3.0);
                                    self.status_msg = format!("Puerta '{}' abierta con llave", ge.name);
                                } else {
                                    let pen_x = (hs.x + PLAYER_HALF.x) - dx.abs();
                                    let pen_z = (hs.z + PLAYER_HALF.z) - dz.abs();
                                    if pen_x < pen_z {
                                        self.pos.x += dx.signum() * pen_x;
                                        self.vel.x = 0.0;
                                    } else {
                                        self.pos.z += dz.signum() * pen_z;
                                        self.vel.z = 0.0;
                                    }
                                }
                            }
                        }
                    }
                    ExtendedEntityKind::Key => {
                        if !self.collected_items.contains(&gi) && dist <= ge.radius + 0.65 {
                            self.collected_items.insert(gi);
                            self.keys_collected.insert(ge.tag.clone());
                            self.score += 100;
                            self.spawn_burst(gp, [1.0, 0.84, 0.16, 1.0], 12, 4.0);
                            self.status_msg = format!("Llave obtenida: {}", ge.name);
                            pending_events.push(EventTrigger::OnKeyCollected(ge.tag.clone()));
                        }
                    }
                    ExtendedEntityKind::HealthPack => {
                        if !self.collected_items.contains(&gi) && dist <= ge.radius + 0.65 {
                            self.collected_items.insert(gi);
                            self.hp = (self.hp + ge.hp.max(20)).min(100);
                            self.spawn_burst(gp, [0.24, 0.96, 0.48, 1.0], 10, 3.2);
                            self.status_msg = format!("+{} HP ({})", ge.hp.max(20), ge.name);
                        }
                    }
                    ExtendedEntityKind::Powerup => {
                        if !self.collected_items.contains(&gi) && dist <= ge.radius + 0.65 {
                            self.collected_items.insert(gi);
                            self.score += 200;
                            self.air_jumps_left = 2;
                            self.spawn_burst(gp, [0.78, 0.36, 1.0, 1.0], 14, 4.2);
                            self.status_msg = format!("¡Power-Up! {}", ge.name);
                        }
                    }
                    ExtendedEntityKind::Switch => {
                        if !self.pressed_switches.contains(&ge.tag) && dist <= ge.radius + 0.9 && (input.interact_pressed || dist <= 1.25) {
                            self.pressed_switches.insert(ge.tag.clone());
                            if !ge.target_id.is_empty() {
                                self.opened_doors.insert(ge.target_id.clone());
                            }
                            self.spawn_burst(gp, [0.25, 0.95, 0.55, 1.0], 10, 3.0);
                            self.status_msg = format!("Interruptor activado: {}", ge.name);
                            pending_events.push(EventTrigger::OnSwitchPressed(ge.tag.clone()));
                        }
                    }
                    ExtendedEntityKind::TriggerZone => {
                        if dist <= ge.radius + 0.5 {
                            if self.inside_zones.insert(ge.tag.clone()) {
                                pending_events.push(EventTrigger::OnEnterZone(ge.tag.clone()));
                            }
                        } else {
                            self.inside_zones.remove(&ge.tag);
                        }
                    }
                    ExtendedEntityKind::NpcDialogue => {
                        if input.interact_pressed && dist <= ge.radius + 1.2 {
                            self.active_dialogue = Some((ge.name.clone(), ge.dialogue_text.clone(), 5.0));
                        }
                    }
                    ExtendedEntityKind::Enemy => {}
                }
            }

            if input.attack_pressed && self.attack_cd <= 0.0 {
                self.attack_cd = 0.38;
                self.attack_flash = 0.2;
                self.spawn_burst(self.pos + Vec3::Y * 0.2, [0.98, 0.86, 0.32, 1.0], 8, 4.2);
                for enemy in &mut self.enemies {
                    if enemy.state == EnemyAiState::Defeated { continue; }
                    if enemy.pos.distance(self.pos) <= 3.0 {
                        enemy.hp -= 2;
                        if enemy.hp <= 0 {
                            enemy.state = EnemyAiState::Defeated;
                            self.score += 100;
                            pending_events.push(EventTrigger::OnEnemyDefeated(enemy.tag.clone()));
                        }
                    }
                }
            }

            let mut stomp_bounce = false;
            let mut enemy_dmg = 0;
            let mut defeat_tags = Vec::new();
            let mut death_bursts = Vec::new();
            for enemy in &mut self.enemies {
                if enemy.state == EnemyAiState::Defeated { continue; }
                let d_xz = Vec3::new(self.pos.x - enemy.pos.x, 0.0, self.pos.z - enemy.pos.z).length();
                if self.vel.y < -1.0 && d_xz < 1.1 && self.pos.y > enemy.pos.y + 0.3 && self.pos.y < enemy.pos.y + 2.1 {
                    enemy.hp = 0;
                    enemy.state = EnemyAiState::Defeated;
                    stomp_bounce = true;
                    self.score += 100;
                    defeat_tags.push(enemy.tag.clone());
                    death_bursts.push(enemy.pos);
                    continue;
                }
                let dealt = step_enemy_ai(enemy, self.pos, &self.nav_grid, h);
                if dealt > 0 {
                    enemy_dmg += dealt;
                }
            }
            if stomp_bounce {
                self.vel.y = (doc.gameplay.jump_speed as f32).max(7.5) * 0.85;
                self.status_msg = "¡Pisotón! +100 pts".into();
            }
            for bp in death_bursts {
                self.spawn_burst(bp, [1.0, 0.36, 0.24, 1.0], 14, 4.4);
            }
            for dt_tag in defeat_tags {
                pending_events.push(EventTrigger::OnEnemyDefeated(dt_tag));
            }
            if enemy_dmg > 0 && self.damage_cd <= 0.0 {
                self.hp = (self.hp - enemy_dmg).max(0);
                self.damage_cd = 0.75;
                self.status_msg = format!("¡Golpe -{enemy_dmg} HP!");
                if self.hp <= 0 {
                    self.defeated = true;
                }
            }
            for ev in pending_events {
                self.fire_event(&ev);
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
            jump_held: false,
            dash_pressed: false,
            slam_pressed: false,
            grapple_target: None,
            attack_pressed: false,
            interact_pressed: false,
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

    #[test]
    fn playtest_glide_slowmo_and_checkpoint_warp_work() {
        let doc = SceneDocument::showcase();
        let mut pt = PlaytestState::default();
        pt.start(&doc);
        pt.pos = Vec3::new(0.0, 12.0, 0.0);
        pt.vel = Vec3::new(0.0, -8.0, 0.0);
        let mut inp = idle_input();
        inp.jump_held = true;
        pt.step(&doc, &HashSet::new(), inp, 1.0 / 60.0);
        assert!(pt.gliding);
        assert!(pt.vel.y >= -2.85);
        pt.slow_mo = true;
        let t0 = pt.sim_time;
        pt.step(&doc, &HashSet::new(), idle_input(), 1.0 / 60.0);
        assert!((pt.sim_time - t0) < 0.01);
        assert!(pt.warp_next_checkpoint(&doc));
        let mut grap = idle_input();
        grap.grapple_target = Some(pt.pos + Vec3::new(0.0, 4.0, -10.0));
        pt.step(&doc, &HashSet::new(), grap, 1.0 / 60.0);
        assert!(pt.grapple_anchor.is_some());
        assert!(grap.grapple_target.is_some());
        assert!(!pt.particles.is_empty());
    }

    #[test]
    fn playtest_v7_key_door_trigger_and_enemy_combat() {
        let mut doc = SceneDocument::example();
        doc.gameplay.spawn = [0.0, 1.4, 0.0];
        crate::game_entities::add_demo_adventure_kit(&mut doc, [0.0, 0.5, 0.0]);
        let mut pt = PlaytestState::default();
        pt.start(&doc);
        assert_eq!(pt.enemies.len(), 1);

        // Recoger la llave directamente y verificar que dispara regla -> abre puerta + suma puntos + diálogo
        let key_pos = doc.studio.game_entities[0].position;
        pt.pos = Vec3::new(key_pos[0] as f32, key_pos[1] as f32, key_pos[2] as f32);
        pt.step(&doc, &HashSet::new(), idle_input(), 1.0 / 60.0);
        assert!(pt.keys_collected.contains("llave_oro"));
        assert!(pt.opened_doors.contains("puerta_santuario"));
        assert!(pt.score >= 250);
        assert!(pt.active_dialogue.is_some());

        // Atacar al guardia cercano (J) hasta derrotarlo
        pt.pos = pt.enemies[0].pos + Vec3::new(0.8, 0.0, 0.0);
        let mut atk = idle_input();
        atk.attack_pressed = true;
        pt.step(&doc, &HashSet::new(), atk, 1.0 / 60.0);
        pt.attack_cd = 0.0;
        pt.step(&doc, &HashSet::new(), atk, 1.0 / 60.0);
        assert_eq!(pt.enemies[0].state, EnemyAiState::Defeated);
    }
}
