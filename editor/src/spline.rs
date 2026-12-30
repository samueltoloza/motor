//! Constructor de caminos y curvas 3D (Catmull-Rom) para `arco-editor` v0.7:
//! coloca puntos de control sobre el nivel y genera puentes, murallas, filas de
//! monedas o columnas alineadas a la tangente real de la curva.

use crate::scene::{GameplayEntity, SceneDocument, SceneObject};
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SplineBuildMode {
    Bridge,
    Wall,
    Coins,
    Pillars,
}

impl SplineBuildMode {
    pub const ALL: &'static [SplineBuildMode] = &[
        SplineBuildMode::Bridge,
        SplineBuildMode::Wall,
        SplineBuildMode::Coins,
        SplineBuildMode::Pillars,
    ];

    pub fn label(self) -> &'static str {
        match self {
            SplineBuildMode::Bridge => "Puente",
            SplineBuildMode::Wall => "Muralla",
            SplineBuildMode::Coins => "Monedas",
            SplineBuildMode::Pillars => "Pilares",
        }
    }
}

pub struct SplineState {
    pub active: bool,
    pub points: Vec<Vec3>,
    pub closed: bool,
    pub mode: SplineBuildMode,
    pub spacing: f32,
    pub width: f32,
    pub height: f32,
}

impl Default for SplineState {
    fn default() -> Self {
        Self {
            active: false,
            points: Vec::new(),
            closed: false,
            mode: SplineBuildMode::Bridge,
            spacing: 2.2,
            width: 2.4,
            height: 0.45,
        }
    }
}

fn catmull_rom(p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, t: f32) -> Vec3 {
    let t2 = t * t;
    let t3 = t2 * t;
    0.5 * ((2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
}

impl SplineState {
    pub fn add_point(&mut self, p: Vec3) {
        self.points.push(p);
    }

    pub fn undo_point(&mut self) {
        self.points.pop();
    }

    pub fn clear(&mut self) {
        self.points.clear();
    }

    /// Muestrea la curva Catmull-Rom suavizada a través de `self.points`.
    pub fn sample_curve(&self, subdivisions_per_seg: usize) -> Vec<Vec3> {
        let n = self.points.len();
        if n < 2 {
            return Vec::new();
        }
        let divs = subdivisions_per_seg.clamp(2, 32);
        let seg_count = if self.closed { n } else { n - 1 };
        let mut out = Vec::with_capacity(seg_count * divs + 1);

        let get_pt = |idx: isize| -> Vec3 {
            if self.closed {
                let m = idx.rem_euclid(n as isize) as usize;
                self.points[m]
            } else {
                let m = idx.clamp(0, (n - 1) as isize) as usize;
                self.points[m]
            }
        };

        for s in 0..seg_count {
            let si = s as isize;
            let p0 = get_pt(si - 1);
            let p1 = get_pt(si);
            let p2 = get_pt(si + 1);
            let p3 = get_pt(si + 2);
            for k in 0..divs {
                let t = (k as f32) / (divs as f32);
                out.push(catmull_rom(p0, p1, p2, p3, t));
            }
        }
        if self.closed {
            out.push(self.points[0]);
        } else {
            out.push(self.points[n - 1]);
        }
        out
    }

    /// Re-muestrea la curva a intervalos uniformes de longitud de arco, devolviendo `(pos, tangente)`.
    pub fn resample_uniform(&self, spacing: f32) -> Vec<(Vec3, Vec3)> {
        let dense = self.sample_curve(16);
        if dense.len() < 2 {
            return Vec::new();
        }
        let step = spacing.max(0.4);
        let mut cum = Vec::with_capacity(dense.len());
        cum.push(0.0_f32);
        for w in dense.windows(2) {
            let prev = *cum.last().unwrap_or(&0.0);
            cum.push(prev + w[0].distance(w[1]));
        }
        let total_len = *cum.last().unwrap_or(&0.0);
        if total_len < 1e-3 {
            return Vec::new();
        }

        let count = ((total_len / step).floor() as usize).max(1);
        let mut out = Vec::with_capacity(count + 1);
        let mut seg = 0usize;

        for k in 0..=count {
            let target_d = (k as f32 * step).min(total_len);
            while seg + 1 < cum.len() - 1 && cum[seg + 1] < target_d {
                seg += 1;
            }
            let d0 = cum[seg];
            let d1 = cum[seg + 1];
            let alpha = if (d1 - d0).abs() > 1e-5 {
                ((target_d - d0) / (d1 - d0)).clamp(0.0, 1.0)
            } else {
                0.0
            };
            let pos = dense[seg].lerp(dense[seg + 1], alpha);
            let tan = (dense[seg + 1] - dense[seg]).normalize_or_zero();
            let dir = if tan.length_squared() > 0.1 {
                tan
            } else {
                Vec3::NEG_Z
            };
            out.push((pos, dir));
            if target_d >= total_len - 1e-4 {
                break;
            }
        }
        out
    }

    /// Construye la geometría o entidades elegidas sobre `doc`. Devuelve la cantidad añadida.
    pub fn build_into_scene(&self, doc: &mut SceneDocument) -> usize {
        if self.points.len() < 2 {
            return 0;
        }
        let mat_len = doc.materials.len().max(1);
        let mut added = 0usize;

        match self.mode {
            SplineBuildMode::Bridge | SplineBuildMode::Wall => {
                let dense = self.sample_curve(6);
                let is_wall = self.mode == SplineBuildMode::Wall;
                let seg_w = if is_wall { 0.45 } else { self.width.max(0.8) as f64 };
                let seg_h = if is_wall {
                    (self.height.max(1.6)) as f64
                } else {
                    (self.height.max(0.25)) as f64
                };
                let mat_slot = if is_wall { 3 } else { 6 }.min(mat_len - 1);
                let group = if is_wall { "Muralla" } else { "Camino" };
                let prefix = if is_wall { "MuroCurva" } else { "TramoPuente" };

                let samples = self.resample_uniform(self.spacing.max(1.1));
                let pts: Vec<Vec3> = if samples.len() >= 2 {
                    samples.into_iter().map(|(p, _)| p).collect()
                } else {
                    dense
                };

                for w in pts.windows(2) {
                    let a = w[0];
                    let b = w[1];
                    let d = b - a;
                    let seg_len = d.length();
                    if seg_len < 0.25 {
                        continue;
                    }
                    let mid = (a + b) * 0.5;
                    let horiz = d.x.hypot(d.z);
                    let yaw_deg = (-d.x).atan2(-d.z).to_degrees() as f64;
                    let pitch_deg = if is_wall {
                        0.0
                    } else {
                        d.y.atan2(horiz.max(1e-4)).to_degrees() as f64
                    };
                    let cy = if is_wall {
                        mid.y as f64 + seg_h * 0.5
                    } else {
                        mid.y as f64 + seg_h * 0.5
                    };
                    let mut obj = SceneObject::new(
                        doc.unique_name(prefix),
                        "box",
                        [mid.x as f64, cy, mid.z as f64],
                        [seg_w, seg_h, (seg_len + 0.12) as f64],
                    );
                    obj.rotation = [pitch_deg, yaw_deg, 0.0];
                    obj.material = Some(mat_slot);
                    obj.collider = true;
                    obj.group = group.into();
                    doc.objects.push(obj);
                    added += 1;
                }

                if is_wall {
                    for pt in &self.points {
                        let post_h = seg_h + 0.4;
                        let mut post = SceneObject::new(
                            doc.unique_name("PosteMuralla"),
                            "column",
                            [pt.x as f64, pt.y as f64 + post_h * 0.5, pt.z as f64],
                            [0.85, post_h, 0.85],
                        );
                        post.material = Some(11.min(mat_len - 1));
                        post.collider = true;
                        post.group = group.into();
                        doc.objects.push(post);
                        added += 1;
                    }
                }
            }
            SplineBuildMode::Coins => {
                let samples = self.resample_uniform(self.spacing.max(1.2));
                for (pos, _) in samples {
                    let name = doc.unique_entity_name("MonedaRuta");
                    doc.entities.push(GameplayEntity {
                        name,
                        kind: "coin".into(),
                        position: [pos.x as f64, pos.y as f64 + 1.15, pos.z as f64],
                        radius: 0.85,
                        target: [pos.x as f64, pos.y as f64 + 1.15, pos.z as f64],
                    });
                    added += 1;
                }
            }
            SplineBuildMode::Pillars => {
                let samples = self.resample_uniform(self.spacing.max(1.5));
                let diam = (self.width.clamp(0.4, 1.4)) as f64;
                let h = (self.height.max(2.6)) as f64;
                for (pos, _) in samples {
                    let mut p = SceneObject::new(
                        doc.unique_name("PilarRuta"),
                        "column",
                        [pos.x as f64, pos.y as f64 + h * 0.5, pos.z as f64],
                        [diam, h, diam],
                    );
                    p.material = Some(11.min(mat_len - 1));
                    p.collider = true;
                    p.group = "Pilares".into();
                    doc.objects.push(p);
                    added += 1;
                }
            }
        }
        added
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spline_sampling_and_all_build_modes_validate() {
        let mut st = SplineState {
            active: true,
            points: vec![
                Vec3::new(0.0, 0.0, 0.0),
                Vec3::new(4.0, 0.5, -4.0),
                Vec3::new(8.0, 1.0, -2.0),
            ],
            closed: false,
            spacing: 2.2,
            width: 2.2,
            height: 0.5,
            mode: SplineBuildMode::Bridge,
        };
        let curve = st.sample_curve(8);
        assert!(curve.len() >= 17);
        let uniform = st.resample_uniform(2.0);
        assert!(uniform.len() >= 4);

        for &mode in SplineBuildMode::ALL {
            let mut doc = SceneDocument::example();
            st.mode = mode;
            assert!(st.build_into_scene(&mut doc) > 0);
            doc.validate().unwrap();
        }

        // Circuito cerrado también debe producir curva válida
        st.closed = true;
        st.mode = SplineBuildMode::Wall;
        let closed_curve = st.sample_curve(6);
        assert!(closed_curve.first().unwrap().distance(*closed_curve.last().unwrap()) < 1e-3);
        let mut doc = SceneDocument::example();
        assert!(st.build_into_scene(&mut doc) > 3);
        doc.validate().unwrap();
    }
}
