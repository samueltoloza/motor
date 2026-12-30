//! Sandbox de Física 3D en vivo (`physics_sim`) para `arco-editor` v3.0:
//! cuerpos dinámicos con gravedad, velocidad angular, rebotes contra `Y=0` y
//! colisionadores estáticos, separación entre cuerpos, explosiones radiales,
//! bola de demolición, torres/dominós y asentamiento instantáneo por gravedad.

use crate::scene::{SceneDocument, SceneObject};
use glam::Vec3;

#[derive(Clone, Debug)]
pub struct RigidBody {
    pub obj_idx: usize,
    pub vel: Vec3,
    pub ang_vel: Vec3,
    pub sleeping: bool,
}

#[derive(Clone, Debug)]
pub struct PhysicsSandbox {
    pub active: bool,
    pub paused: bool,
    pub gravity: f32,
    pub restitution: f32,
    pub friction: f32,
    pub bodies: Vec<RigidBody>,
    pub pre_sim_snapshot: Option<SceneDocument>,
}

impl Default for PhysicsSandbox {
    fn default() -> Self {
        Self {
            active: false,
            paused: false,
            gravity: -18.0,
            restitution: 0.36,
            friction: 0.86,
            bodies: Vec::new(),
            pre_sim_snapshot: None,
        }
    }
}

impl PhysicsSandbox {
    pub fn start_with_selection(&mut self, doc: &SceneDocument, indices: &[usize]) {
        if self.pre_sim_snapshot.is_none() {
            self.pre_sim_snapshot = Some(doc.clone());
        }
        self.bodies.clear();
        for &idx in indices {
            if idx < doc.objects.len() {
                self.bodies.push(RigidBody {
                    obj_idx: idx,
                    vel: Vec3::ZERO,
                    ang_vel: Vec3::ZERO,
                    sleeping: false,
                });
            }
        }
        self.active = !self.bodies.is_empty();
        self.paused = false;
    }

    pub fn start_dynamic_props(&mut self, doc: &SceneDocument) {
        if self.pre_sim_snapshot.is_none() {
            self.pre_sim_snapshot = Some(doc.clone());
        }
        self.bodies.clear();
        for (i, o) in doc.objects.iter().enumerate() {
            let vol = o.size[0] * o.size[1] * o.size[2];
            let is_phys_group = o.group == "Física" || o.group == "Fisica" || o.group == "Voxel";
            if is_phys_group || (vol <= 12.0 && o.size[0].max(o.size[2]) <= 3.5 && o.mover.is_none()) {
                self.bodies.push(RigidBody {
                    obj_idx: i,
                    vel: Vec3::ZERO,
                    ang_vel: Vec3::ZERO,
                    sleeping: false,
                });
            }
        }
        self.active = !self.bodies.is_empty();
        self.paused = false;
    }

    pub fn restore_snapshot(&mut self) -> Option<SceneDocument> {
        self.active = false;
        self.paused = false;
        self.bodies.clear();
        self.pre_sim_snapshot.take()
    }

    pub fn stop_keep_positions(&mut self) {
        self.active = false;
        self.paused = false;
        self.bodies.clear();
        self.pre_sim_snapshot = None;
    }

    pub fn wake_all(&mut self) {
        for b in &mut self.bodies {
            b.sleeping = false;
        }
    }

    pub fn apply_explosion(&mut self, doc: &SceneDocument, origin: Vec3, radius: f32, strength: f32) {
        let r = radius.max(1.0);
        for b in &mut self.bodies {
            let Some(o) = doc.objects.get(b.obj_idx) else { continue };
            let p = Vec3::new(o.center[0] as f32, o.center[1] as f32, o.center[2] as f32);
            let diff = p - origin;
            let dist = diff.length();
            if dist <= r {
                let fall = 1.0 - (dist / r);
                let dir = if dist > 0.05 { diff / dist } else { Vec3::Y };
                b.vel += (dir * 0.8 + Vec3::Y * 0.65).normalize_or_zero() * (strength * fall);
                b.ang_vel += Vec3::new(
                    (b.obj_idx as f32 * 1.7).sin() * 140.0 * fall,
                    (b.obj_idx as f32 * 2.3).cos() * 120.0 * fall,
                    (b.obj_idx as f32 * 3.1).sin() * 110.0 * fall,
                );
                b.sleeping = false;
            }
        }
    }

    pub fn spawn_wrecking_ball(&mut self, doc: &mut SceneDocument, origin: Vec3, dir: Vec3) -> usize {
        if self.pre_sim_snapshot.is_none() {
            self.pre_sim_snapshot = Some(doc.clone());
        }
        let name = doc.unique_name("Bola_");
        let mut ball = SceneObject::new(
            name,
            "sphere",
            [origin.x as f64, origin.y as f64, origin.z as f64],
            [1.6, 1.6, 1.6],
        );
        ball.material = Some(9.min(doc.materials.len().saturating_sub(1)));
        ball.group = "Física".into();
        let idx = doc.objects.len();
        doc.objects.push(ball);
        let d = dir.normalize_or(Vec3::NEG_Z);
        self.bodies.push(RigidBody {
            obj_idx: idx,
            vel: d * 20.0 + Vec3::Y * 3.5,
            ang_vel: Vec3::new(180.0, 40.0, 90.0),
            sleeping: false,
        });
        self.active = true;
        self.paused = false;
        idx
    }

    pub fn step(&mut self, doc: &mut SceneDocument, raw_dt: f32) {
        if !self.active || self.paused || self.bodies.is_empty() {
            return;
        }
        let dt = raw_dt.clamp(0.001, 0.033);
        let dyn_set: std::collections::HashSet<usize> = self.bodies.iter().map(|b| b.obj_idx).collect();

        // Guardar AABBs estáticas del entorno
        let statics: Vec<(Vec3, Vec3)> = doc
            .objects
            .iter()
            .enumerate()
            .filter(|(i, o)| o.collider && !dyn_set.contains(i))
            .map(|(_, o)| {
                (
                    Vec3::new(o.center[0] as f32, o.center[1] as f32, o.center[2] as f32),
                    Vec3::new(o.size[0] as f32 * 0.5, o.size[1] as f32 * 0.5, o.size[2] as f32 * 0.5),
                )
            })
            .collect();

        let rest = self.restitution.clamp(0.0, 0.92);
        let fric = self.friction.clamp(0.5, 0.99);

        for b in &mut self.bodies {
            if b.sleeping {
                continue;
            }
            let Some(o) = doc.objects.get_mut(b.obj_idx) else { continue };
            b.vel.y += self.gravity * dt;

            let mut pos = Vec3::new(o.center[0] as f32, o.center[1] as f32, o.center[2] as f32) + b.vel * dt;
            let half = Vec3::new(o.size[0] as f32 * 0.5, o.size[1] as f32 * 0.5, o.size[2] as f32 * 0.5);
            let mut grounded = false;

            // Suelo base Y = 0
            if pos.y - half.y < 0.0 {
                pos.y = half.y;
                if b.vel.y < -0.5 {
                    b.vel.y = -b.vel.y * rest;
                } else {
                    b.vel.y = 0.0;
                }
                b.vel.x *= fric;
                b.vel.z *= fric;
                b.ang_vel *= fric * 0.92;
                grounded = true;
            }

            // Colisión contra bloques estáticos
            for &(sc, sh) in &statics {
                let d = pos - sc;
                let comb = half + sh;
                let ox = comb.x - d.x.abs();
                let oy = comb.y - d.y.abs();
                let oz = comb.z - d.z.abs();
                if ox > 0.0 && oy > 0.0 && oz > 0.0 {
                    if oy <= ox && oy <= oz {
                        let s = if d.y >= 0.0 { 1.0 } else { -1.0 };
                        pos.y += s * oy;
                        if s > 0.0 {
                            grounded = true;
                            if b.vel.y < -0.6 {
                                b.vel.y = -b.vel.y * rest;
                            } else {
                                b.vel.y = 0.0;
                            }
                            b.vel.x *= fric;
                            b.vel.z *= fric;
                            b.ang_vel *= fric * 0.92;
                        } else if b.vel.y > 0.0 {
                            b.vel.y = -b.vel.y * rest;
                        }
                    } else if ox <= oz {
                        let s = if d.x >= 0.0 { 1.0 } else { -1.0 };
                        pos.x += s * ox;
                        b.vel.x = -b.vel.x * rest;
                    } else {
                        let s = if d.z >= 0.0 { 1.0 } else { -1.0 };
                        pos.z += s * oz;
                        b.vel.z = -b.vel.z * rest;
                    }
                }
            }

            o.center = [pos.x as f64, pos.y as f64, pos.z as f64];
            o.rotation = [
                (o.rotation[0] + (b.ang_vel.x * dt) as f64).rem_euclid(360.0),
                (o.rotation[1] + (b.ang_vel.y * dt) as f64).rem_euclid(360.0),
                (o.rotation[2] + (b.ang_vel.z * dt) as f64).rem_euclid(360.0),
            ];

            if grounded && b.vel.length_squared() < 0.08 && b.ang_vel.length_squared() < 8.0 {
                b.vel = Vec3::ZERO;
                b.ang_vel = Vec3::ZERO;
                b.sleeping = true;
            }
        }

        // Separación e impulso simple entre cuerpos dinámicos
        let n = self.bodies.len();
        for i in 0..n {
            for j in (i + 1)..n {
                let ia = self.bodies[i].obj_idx;
                let ib = self.bodies[j].obj_idx;
                if ia >= doc.objects.len() || ib >= doc.objects.len() {
                    continue;
                }
                if self.bodies[i].sleeping && self.bodies[j].sleeping {
                    continue;
                }
                let pa = Vec3::new(doc.objects[ia].center[0] as f32, doc.objects[ia].center[1] as f32, doc.objects[ia].center[2] as f32);
                let pb = Vec3::new(doc.objects[ib].center[0] as f32, doc.objects[ib].center[1] as f32, doc.objects[ib].center[2] as f32);
                let ha = Vec3::new(doc.objects[ia].size[0] as f32 * 0.5, doc.objects[ia].size[1] as f32 * 0.5, doc.objects[ia].size[2] as f32 * 0.5);
                let hb = Vec3::new(doc.objects[ib].size[0] as f32 * 0.5, doc.objects[ib].size[1] as f32 * 0.5, doc.objects[ib].size[2] as f32 * 0.5);
                let d = pb - pa;
                let comb = ha + hb;
                let ox = comb.x - d.x.abs();
                let oy = comb.y - d.y.abs();
                let oz = comb.z - d.z.abs();
                if ox > 0.0 && oy > 0.0 && oz > 0.0 {
                    let mut normal = Vec3::ZERO;
                    let pen;
                    if oy <= ox && oy <= oz {
                        normal.y = if d.y >= 0.0 { 1.0 } else { -1.0 };
                        pen = oy * 0.5;
                    } else if ox <= oz {
                        normal.x = if d.x >= 0.0 { 1.0 } else { -1.0 };
                        pen = ox * 0.5;
                    } else {
                        normal.z = if d.z >= 0.0 { 1.0 } else { -1.0 };
                        pen = oz * 0.5;
                    }
                    let pa_n = pa - normal * pen;
                    let pb_n = pb + normal * pen;
                    doc.objects[ia].center = [pa_n.x as f64, pa_n.y as f64, pa_n.z as f64];
                    doc.objects[ib].center = [pb_n.x as f64, pb_n.y as f64, pb_n.z as f64];

                    let rv = self.bodies[j].vel - self.bodies[i].vel;
                    let vn = rv.dot(normal);
                    if vn < 0.0 {
                        let imp = -(1.0 + rest) * vn * 0.5;
                        self.bodies[i].vel -= normal * imp;
                        self.bodies[j].vel += normal * imp;
                        self.bodies[i].sleeping = false;
                        self.bodies[j].sleeping = false;
                    }
                }
            }
        }
    }
}

/// Asienta instantáneamente los objetos seleccionados con 120 pasos de gravedad en CPU.
pub fn settle_selection_instant(doc: &mut SceneDocument, indices: &[usize]) -> usize {
    if indices.is_empty() {
        return 0;
    }
    let mut sb = PhysicsSandbox {
        restitution: 0.08,
        friction: 0.72,
        ..Default::default()
    };
    sb.start_with_selection(doc, indices);
    for _ in 0..120 {
        sb.step(doc, 1.0 / 60.0);
    }
    indices.len()
}

/// Genera una torre de cajas apilables o una fila de dominós listos para simular.
pub fn spawn_physics_stack(doc: &mut SceneDocument, origin: [f64; 3], dominoes: bool) -> Vec<usize> {
    let mut created = Vec::new();
    let mat_a = Some(1.min(doc.materials.len().saturating_sub(1)));
    let mat_b = Some(9.min(doc.materials.len().saturating_sub(1)));
    if dominoes {
        for i in 0..10 {
            let mut d = SceneObject::new(
                doc.unique_name("Domino_"),
                "box",
                [origin[0], origin[1] + 1.1, origin[2] - (i as f64) * 1.4],
                [1.4, 2.2, 0.36],
            );
            d.material = if i % 2 == 0 { mat_a } else { mat_b };
            d.group = "Física".into();
            created.push(doc.objects.len());
            doc.objects.push(d);
        }
    } else {
        for layer in 0..4 {
            let cols = 4 - layer;
            let y = origin[1] + 0.55 + (layer as f64) * 1.1;
            let start_x = origin[0] - ((cols - 1) as f64) * 0.62;
            for c in 0..cols {
                let mut b = SceneObject::new(
                    doc.unique_name("CajaFis_"),
                    "box",
                    [start_x + (c as f64) * 1.24, y, origin[2]],
                    [1.1, 1.1, 1.1],
                );
                b.material = if (layer + c) % 2 == 0 { mat_a } else { mat_b };
                b.group = "Física".into();
                created.push(doc.objects.len());
                doc.objects.push(b);
            }
        }
    }
    created
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn physics_drops_and_settles_box_on_floor() {
        let mut doc = SceneDocument::example();
        let idx = doc.objects.len();
        doc.objects.push(SceneObject::new("CajaCaida", "box", [12.0, 6.0, 0.0], [1.0, 1.0, 1.0]));
        settle_selection_instant(&mut doc, &[idx]);
        assert!((doc.objects[idx].center[1] - 0.5).abs() < 0.15);
    }

    #[test]
    fn explosion_and_stack_work_cleanly() {
        let mut doc = SceneDocument::example();
        let created = spawn_physics_stack(&mut doc, [0.0, 1.0, 0.0], false);
        assert_eq!(created.len(), 10);
        let mut sb = PhysicsSandbox::default();
        sb.start_with_selection(&doc, &created);
        sb.apply_explosion(&doc, Vec3::new(0.0, 1.0, 0.0), 12.0, 14.0);
        assert!(sb.bodies.iter().any(|b| b.vel.length() > 1.0));
        sb.step(&mut doc, 1.0 / 60.0);
        assert!(doc.validate().is_ok());
    }
}
