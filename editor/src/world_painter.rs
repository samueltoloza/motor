//! Director de Atmósfera (6 Studio Moods en 1 clic), estampas de relieve/heightmap,
//! pintor automático de biomas por altura y poblador de ecosistemas para `arco-editor` v2.0.

use crate::gpu_viewport::{PostFxConfig, ShadingMode};
use crate::scene::{EnvironmentConfig, SceneDocument, SceneObject};
use crate::weather::{WeatherKind, WeatherState};

#[derive(Clone, Copy, Debug)]
pub struct StudioMood {
    pub id: &'static str,
    pub name: &'static str,
    pub summary: &'static str,
    pub accent: [u8; 3],
}

pub const STUDIO_MOODS: &[StudioMood] = &[
    StudioMood {
        id: "valley",
        name: "Mañana en el Valle",
        summary: "Luz solar clara, nubes y paleta Arco",
        accent: [110, 185, 95],
    },
    StudioMood {
        id: "storm",
        name: "Tormenta Nocturna",
        summary: "Noche lunar, lluvia intensa, viento, agua y estrellas",
        accent: [95, 150, 235],
    },
    StudioMood {
        id: "volcano",
        name: "Infierno Volcánico",
        summary: "Atardecer ardiente, brasas, basalto y magma",
        accent: [240, 105, 45],
    },
    StudioMood {
        id: "arctic",
        name: "Reino Ártico",
        summary: "Neblina alpina, nieve, agua helada y aurora boreal",
        accent: [130, 215, 245],
    },
    StudioMood {
        id: "cyber",
        name: "Metrópolis Ciberneón",
        summary: "Noche neón, luciérnagas y saturación vibrante",
        accent: [220, 75, 215],
    },
    StudioMood {
        id: "anime",
        name: "Anime Cel-Shaded",
        summary: "Sombreado Toon con tinta oscura y color vivo",
        accent: [245, 185, 55],
    },
];

pub struct MoodApplyResult {
    pub env: EnvironmentConfig,
    pub weather: WeatherState,
    pub show_water: bool,
    pub water_level: f32,
    pub show_clouds: bool,
    pub shading: ShadingMode,
    pub post_fx: PostFxConfig,
    pub time_of_day: f32,
    pub material_pack: &'static str,
}

pub fn mood_config(id: &str) -> Option<MoodApplyResult> {
    match id {
        "valley" => Some(MoodApplyResult {
            env: EnvironmentConfig::noon(),
            weather: WeatherState {
                kind: WeatherKind::Clear,
                intensity: 0.65,
                wind_x: 0.6,
                wind_z: 0.2,
            },
            show_water: false,
            water_level: -0.35,
            show_clouds: true,
            shading: ShadingMode::Pbr,
            post_fx: PostFxConfig {
                exposure: 1.0,
                saturation: 1.08,
                vignette: 0.14,
                ..Default::default()
            },
            time_of_day: 13.0,
            material_pack: "arco",
        }),
        "storm" => Some(MoodApplyResult {
            env: EnvironmentConfig {
                sun_azimuth: 145.0,
                sun_elevation: 11.0,
                sun_intensity: 0.95,
                sky_color: [0.05, 0.09, 0.19],
                fog_density: 0.62,
            },
            weather: WeatherState {
                kind: WeatherKind::Rain,
                intensity: 0.95,
                wind_x: 3.4,
                wind_z: 1.6,
            },
            show_water: true,
            water_level: -0.25,
            show_clouds: true,
            shading: ShadingMode::Pbr,
            post_fx: PostFxConfig {
                exposure: 1.12,
                saturation: 0.94,
                vignette: 0.34,
                ..Default::default()
            },
            time_of_day: 21.5,
            material_pack: "frozen",
        }),
        "volcano" => Some(MoodApplyResult {
            env: EnvironmentConfig {
                sun_azimuth: -68.0,
                sun_elevation: 15.0,
                sun_intensity: 3.2,
                sky_color: [0.36, 0.13, 0.08],
                fog_density: 0.56,
            },
            weather: WeatherState {
                kind: WeatherKind::Embers,
                intensity: 0.92,
                wind_x: 1.8,
                wind_z: -1.1,
            },
            show_water: false,
            water_level: -0.8,
            show_clouds: true,
            shading: ShadingMode::Pbr,
            post_fx: PostFxConfig {
                exposure: 1.08,
                saturation: 1.24,
                vignette: 0.38,
                ..Default::default()
            },
            time_of_day: 18.2,
            material_pack: "volcano",
        }),
        "arctic" => Some(MoodApplyResult {
            env: EnvironmentConfig {
                sun_azimuth: 120.0,
                sun_elevation: 9.0,
                sun_intensity: 1.4,
                sky_color: [0.07, 0.15, 0.25],
                fog_density: 0.66,
            },
            weather: WeatherState {
                kind: WeatherKind::Snow,
                intensity: 0.85,
                wind_x: 1.4,
                wind_z: 0.7,
            },
            show_water: true,
            water_level: -0.30,
            show_clouds: true,
            shading: ShadingMode::Pbr,
            post_fx: PostFxConfig {
                exposure: 1.14,
                saturation: 1.04,
                vignette: 0.20,
                ..Default::default()
            },
            time_of_day: 20.5,
            material_pack: "frozen",
        }),
        "cyber" => Some(MoodApplyResult {
            env: EnvironmentConfig {
                sun_azimuth: 155.0,
                sun_elevation: 8.0,
                sun_intensity: 0.88,
                sky_color: [0.04, 0.05, 0.13],
                fog_density: 0.52,
            },
            weather: WeatherState {
                kind: WeatherKind::Fireflies,
                intensity: 0.82,
                wind_x: 0.4,
                wind_z: -0.3,
            },
            show_water: true,
            water_level: -0.60,
            show_clouds: false,
            shading: ShadingMode::Pbr,
            post_fx: PostFxConfig {
                exposure: 1.16,
                saturation: 1.35,
                vignette: 0.32,
                ..Default::default()
            },
            time_of_day: 22.0,
            material_pack: "cyber",
        }),
        "anime" => Some(MoodApplyResult {
            env: EnvironmentConfig {
                sun_azimuth: 42.0,
                sun_elevation: 48.0,
                sun_intensity: 2.7,
                sky_color: [0.22, 0.48, 0.82],
                fog_density: 0.22,
            },
            weather: WeatherState {
                kind: WeatherKind::Clear,
                intensity: 0.5,
                wind_x: 0.6,
                wind_z: 0.2,
            },
            show_water: false,
            water_level: -0.35,
            show_clouds: true,
            shading: ShadingMode::Toon,
            post_fx: PostFxConfig {
                exposure: 1.05,
                saturation: 1.28,
                vignette: 0.12,
                ..Default::default()
            },
            time_of_day: 11.5,
            material_pack: "arco",
        }),
        _ => None,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StampShape {
    Volcano,
    Crater,
    Plateau,
    Hill,
    Canyon,
    Dunes,
}

impl StampShape {
    pub const ALL: &'static [StampShape] = &[
        StampShape::Volcano,
        StampShape::Crater,
        StampShape::Plateau,
        StampShape::Hill,
        StampShape::Canyon,
        StampShape::Dunes,
    ];

    pub fn label(self) -> &'static str {
        match self {
            StampShape::Volcano => "Volcán",
            StampShape::Crater => "Cráter",
            StampShape::Plateau => "Meseta",
            StampShape::Hill => "Colina",
            StampShape::Canyon => "Cañón",
            StampShape::Dunes => "Dunas",
        }
    }
}

/// Aplica una estampa paramétrica de altura sobre todos los objetos dentro de `radius` en XZ.
pub fn apply_heightmap_stamp(
    doc: &mut SceneDocument,
    shape: StampShape,
    origin: [f64; 3],
    radius: f64,
    amplitude: f64,
) -> usize {
    let r = radius.clamp(2.0, 80.0);
    let amp = amplitude.clamp(0.5, 25.0);
    let mut touched = 0usize;

    for obj in &mut doc.objects {
        if !obj.collider {
            continue;
        }
        let dx = obj.center[0] - origin[0];
        let dz = obj.center[2] - origin[2];
        let d = (dx * dx + dz * dz).sqrt();
        if d > r {
            continue;
        }
        let u = (d / r).clamp(0.0, 1.0);
        let delta = match shape {
            StampShape::Hill => {
                let fall = (1.0 - u * u).max(0.0);
                amp * fall * fall
            }
            StampShape::Plateau => {
                if u < 0.55 {
                    amp
                } else {
                    let t = (u - 0.55) / 0.45;
                    amp * (1.0 - t * t * (3.0 - 2.0 * t))
                }
            }
            StampShape::Crater => {
                let rim = (-(u - 0.72).powi(2) / 0.04).exp() * amp * 0.45;
                let pit = (1.0 - (u / 0.65).min(1.0).powi(2)) * amp * 0.85;
                rim - pit
            }
            StampShape::Volcano => {
                let cone = (1.0 - u).max(0.0).powf(1.25) * amp;
                let vent = if u < 0.25 {
                    -(1.0 - u / 0.25) * amp * 0.55
                } else {
                    0.0
                };
                cone + vent
            }
            StampShape::Canyon => {
                let trench = (-(dx / (r * 0.35)).powi(2)).exp();
                let z_fade = (1.0 - (dz.abs() / r).powi(2)).max(0.0);
                -amp * trench * z_fade
            }
            StampShape::Dunes => {
                let fade = (1.0 - u * u).max(0.0);
                amp * 0.55 * fade * (0.5 + 0.5 * (dx * 0.55 + dz * 0.22).sin())
            }
        };
        if delta.abs() > 0.02 {
            let bottom_y = obj.center[1] - obj.size[1] * 0.5;
            let new_h = (obj.size[1] + delta).clamp(0.4, 60.0);
            obj.size[1] = new_h;
            obj.center[1] = bottom_y + new_h * 0.5;
            touched += 1;
        }
    }
    touched
}

/// Pinta automáticamente material y superficie física según elevación y proporción vertical.
pub fn auto_paint_biomes(doc: &mut SceneDocument, water_level: f64) -> usize {
    let mut min_y = f64::MAX;
    let mut max_y = f64::MIN;
    for o in &doc.objects {
        let top = o.center[1] + o.size[1] * 0.5;
        min_y = min_y.min(top);
        max_y = max_y.max(top);
    }
    if !min_y.is_finite() || !max_y.is_finite() {
        return 0;
    }
    let span = (max_y - min_y).max(1.0);
    let mat_len = doc.materials.len();
    let pick_mat = |slot: usize| slot.min(mat_len.saturating_sub(1));
    let mut changed = 0usize;

    for obj in &mut doc.objects {
        if !obj.collider {
            continue;
        }
        let top_y = obj.center[1] + obj.size[1] * 0.5;
        let norm_h = ((top_y - min_y) / span).clamp(0.0, 1.0);
        let is_tall_wall = obj.size[1] > obj.size[0].max(obj.size[2]) * 1.1;

        let (mat, surf) = if is_tall_wall {
            (pick_mat(3), 0u8) // Granito / roca
        } else if top_y <= water_level + 0.55 {
            (pick_mat(8), 3u8) // Arcilla / lodo húmedo
        } else if norm_h >= 0.78 {
            (pick_mat(7), 2u8) // Escarcha / hielo
        } else if norm_h >= 0.52 {
            (pick_mat(3), 0u8) // Granito de montaña
        } else {
            (pick_mat(2), 1u8) // Pradera / hierba
        };

        if obj.effective_material() != mat || obj.surface != surf {
            obj.material = Some(mat);
            obj.surface = surf;
            changed += 1;
        }
    }
    changed
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EcosystemKind {
    AlpineForest,
    DesertOasis,
    AncientRuins,
    CyberProps,
    VolcanicSpikes,
}

impl EcosystemKind {
    pub const ALL: &'static [EcosystemKind] = &[
        EcosystemKind::AlpineForest,
        EcosystemKind::DesertOasis,
        EcosystemKind::AncientRuins,
        EcosystemKind::CyberProps,
        EcosystemKind::VolcanicSpikes,
    ];

    pub fn label(self) -> &'static str {
        match self {
            EcosystemKind::AlpineForest => "Bosque Alpino",
            EcosystemKind::DesertOasis => "Oasis Desértico",
            EcosystemKind::AncientRuins => "Ruinas Antiguas",
            EcosystemKind::CyberProps => "Farolas Neón",
            EcosystemKind::VolcanicSpikes => "Picos Volcánicos",
        }
    }
}

struct Lcg(u64);
impl Lcg {
    fn next_f64(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 33) as f64) / ((1u64 << 31) as f64)
    }
    fn range(&mut self, a: f64, b: f64) -> f64 {
        a + (b - a) * self.next_f64()
    }
}

/// Puebla props multipieza sobre plataformas colisionadoras caminables alejando de spawn/meta.
pub fn populate_ecosystem(
    doc: &mut SceneDocument,
    kind: EcosystemKind,
    count: usize,
    seed: u64,
) -> usize {
    let hosts: Vec<([f64; 3], [f64; 3])> = doc
        .objects
        .iter()
        .filter(|o| o.collider && o.size[0] >= 2.2 && o.size[2] >= 2.2 && o.size[1] <= 8.0)
        .map(|o| (o.center, o.size))
        .collect();
    if hosts.is_empty() {
        return 0;
    }
    let mut rng = Lcg(seed ^ 0x9E37_79B9_7F4A_7C15);
    let mat_len = doc.materials.len();
    let pick_mat = |slot: usize| Some(slot.min(mat_len.saturating_sub(1)));
    let sp = doc.gameplay.spawn;
    let gp = doc.gameplay.goal;
    let target = count.clamp(1, 60);
    let mut placed = 0usize;

    for _ in 0..(target * 3) {
        if placed >= target || doc.objects.len() >= 4000 {
            break;
        }
        let h_idx = (rng.next_f64() * hosts.len() as f64) as usize % hosts.len();
        let (c, s) = hosts[h_idx];
        let px = c[0] + rng.range(-s[0] * 0.40, s[0] * 0.40);
        let pz = c[2] + rng.range(-s[2] * 0.40, s[2] * 0.40);
        let py = c[1] + s[1] * 0.5;

        let d_sp = ((px - sp[0]).powi(2) + (pz - sp[2]).powi(2)).sqrt();
        let d_gp = ((px - gp[0]).powi(2) + (pz - gp[2]).powi(2)).sqrt();
        if d_sp < 2.2 || d_gp < 2.4 {
            continue;
        }

        let sc = rng.range(0.75, 1.35);
        match kind {
            EcosystemKind::AlpineForest => {
                let mut trunk = SceneObject::new(doc.unique_name("PinoT_"), "column", [px, py + 0.9 * sc, pz], [0.38 * sc, 1.8 * sc, 0.38 * sc]);
                trunk.collider = false;
                trunk.material = pick_mat(6);
                trunk.group = "Ecosistema".into();
                let mut crown = SceneObject::new(doc.unique_name("PinoC_"), "cone", [px, py + 2.5 * sc, pz], [1.6 * sc, 2.2 * sc, 1.6 * sc]);
                crown.collider = false;
                crown.material = pick_mat(5);
                crown.group = "Ecosistema".into();
                doc.objects.push(trunk);
                doc.objects.push(crown);
            }
            EcosystemKind::DesertOasis => {
                let mut trunk = SceneObject::new(doc.unique_name("PalmT_"), "column", [px, py + 1.4 * sc, pz], [0.34 * sc, 2.8 * sc, 0.34 * sc]);
                trunk.collider = false;
                trunk.material = pick_mat(6);
                trunk.group = "Ecosistema".into();
                let mut top = SceneObject::new(doc.unique_name("PalmC_"), "sphere", [px, py + 2.9 * sc, pz], [1.9 * sc, 0.75 * sc, 1.9 * sc]);
                top.collider = false;
                top.material = pick_mat(5);
                top.group = "Ecosistema".into();
                doc.objects.push(trunk);
                doc.objects.push(top);
            }
            EcosystemKind::AncientRuins => {
                let h = rng.range(1.2, 3.6) * sc;
                let mut col = SceneObject::new(doc.unique_name("Ruina_"), "column", [px, py + h * 0.5, pz], [0.68 * sc, h, 0.68 * sc]);
                col.collider = true;
                col.material = pick_mat(11);
                col.group = "Ecosistema".into();
                doc.objects.push(col);
            }
            EcosystemKind::CyberProps => {
                let mut pole = SceneObject::new(doc.unique_name("Poste_"), "column", [px, py + 1.6 * sc, pz], [0.22 * sc, 3.2 * sc, 0.22 * sc]);
                pole.collider = false;
                pole.material = pick_mat(3);
                pole.group = "Ecosistema".into();
                let mut lamp = SceneObject::new(doc.unique_name("Neon_"), "sphere", [px, py + 3.25 * sc, pz], [0.58 * sc, 0.58 * sc, 0.58 * sc]);
                lamp.collider = false;
                lamp.material = pick_mat(if placed % 2 == 0 { 1 } else { 4 });
                lamp.group = "Ecosistema".into();
                doc.objects.push(pole);
                doc.objects.push(lamp);
            }
            EcosystemKind::VolcanicSpikes => {
                let h = rng.range(1.5, 4.0) * sc;
                let mut spike = SceneObject::new(doc.unique_name("Pico_"), "cone", [px, py + h * 0.5, pz], [0.95 * sc, h, 0.95 * sc]);
                spike.collider = false;
                spike.material = pick_mat(if placed % 3 == 0 { 10 } else { 3 });
                spike.rotation = [rng.range(-12.0, 12.0), rng.range(0.0, 360.0), rng.range(-12.0, 12.0)];
                spike.group = "Ecosistema".into();
                doc.objects.push(spike);
            }
        }
        placed += 1;
    }
    placed
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_six_moods_return_valid_configs() {
        assert_eq!(STUDIO_MOODS.len(), 6);
        for m in STUDIO_MOODS {
            let cfg = mood_config(m.id).expect("mood must exist");
            assert!(cfg.env.validate().is_ok());
            assert!(cfg.post_fx.exposure > 0.4);
        }
    }

    #[test]
    fn stamps_biomes_and_ecosystems_produce_valid_scene() {
        let mut doc = SceneDocument::showcase();
        let _ = apply_heightmap_stamp(&mut doc, StampShape::Volcano, [0.0, 0.0, -8.0], 18.0, 3.5);
        let _ = auto_paint_biomes(&mut doc, -0.5);
        let placed = populate_ecosystem(&mut doc, EcosystemKind::AlpineForest, 6, 77);
        assert!(placed > 0);
        assert!(doc.validate().is_ok());
    }
}
