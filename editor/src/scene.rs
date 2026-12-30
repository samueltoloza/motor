//! Modelo de escena v0.3 compatible 1:1 con `engine.geometry.editor.SceneDocument`
//! e historial transaccional (*Undo / Redo*).

use crate::studio_ext::StudioExtension;
use glam::Vec3;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fs;
use std::path::Path;

const MAX_LIMIT: usize = 4096;
const MAX_MATERIALS: usize = 256;
const MAX_HISTORY: usize = 120;
const MAX_FILE_BYTES: u64 = 8 * 1024 * 1024;
const MAX_ROTATION: f64 = 36_000.0;

pub const PRIMITIVES: &[&str] = &[
    "box", "column", "ramp", "cone", "sphere", "stairs", "arch", "torus",
];
pub const OPERATIONS: &[&str] = &["move", "resize", "rotate"];
pub const ENTITY_KINDS: &[&str] = &["coin", "checkpoint", "teleporter"];

fn default_true() -> bool {
    true
}

fn default_target() -> [f64; 3] {
    [0.0, 1.5, -4.0]
}

fn default_radius() -> f64 {
    0.8
}

fn default_entity_kind() -> String {
    "coin".into()
}

pub fn surface_name(id: u8) -> &'static str {
    match id {
        0 => "Normal",
        1 => "Hierba",
        2 => "Resbaladizo (Hielo)",
        3 => "Lodo",
        4 => "Daño (Brasas)",
        5 => "Impulso (Trampolín)",
        _ => "Desconocida",
    }
}

pub fn surface_color(id: u8) -> [f32; 4] {
    match id {
        0 => [0.55, 0.62, 0.72, 1.0],
        1 => [0.28, 0.78, 0.30, 1.0],
        2 => [0.35, 0.88, 1.0, 1.0],
        3 => [0.62, 0.38, 0.20, 1.0],
        4 => [1.0, 0.22, 0.14, 1.0],
        5 => [1.0, 0.78, 0.12, 1.0],
        _ => [0.9, 0.2, 0.9, 1.0],
    }
}

pub fn primitive_label(kind: &str) -> &'static str {
    match kind {
        "box" => "Caja",
        "column" => "Cilindro",
        "ramp" => "Rampa",
        "cone" => "Cono",
        "sphere" => "Esfera",
        "stairs" => "Escalera",
        "arch" => "Arco",
        "torus" => "Toro (Anillo)",
        _ => "Sólido",
    }
}

pub fn entity_label(kind: &str) -> &'static str {
    match kind {
        "coin" => "Moneda",
        "checkpoint" => "Checkpoint",
        "teleporter" => "Portal",
        _ => "Entidad",
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SceneMaterial {
    pub name: String,
    pub color: [f32; 4],
    pub metallic: f32,
    pub roughness: f32,
}

impl SceneMaterial {
    pub fn validate(&self) -> Result<(), String> {
        if self.name.is_empty() || self.name.len() > 64 {
            return Err("nombre de material inválido".into());
        }
        if !self.color.iter().all(|c| c.is_finite() && (0.0..=1.0).contains(c)) {
            return Err(format!("color RGBA inválido en material '{}'", self.name));
        }
        if !self.metallic.is_finite() || !(0.0..=1.0).contains(&self.metallic) {
            return Err(format!("metallic inválido en material '{}'", self.name));
        }
        if !self.roughness.is_finite() || !(0.0..=1.0).contains(&self.roughness) {
            return Err(format!("roughness inválido en material '{}'", self.name));
        }
        Ok(())
    }
}

pub fn arco_palette() -> Vec<SceneMaterial> {
    let entries: &[(&str, [f32; 3], f32, f32)] = &[
        ("stone", [0.22, 0.58, 0.91], 0.0, 0.65),
        ("rust", [0.94, 0.36, 0.16], 0.0, 0.55),
        ("pradera", [0.32, 0.54, 0.17], 0.0, 0.85),
        ("granito", [0.38, 0.42, 0.52], 0.05, 0.78),
        ("terracota", [0.74, 0.15, 0.05], 0.0, 0.70),
        ("abeto", [0.035, 0.24, 0.14], 0.0, 0.90),
        ("roble", [0.32, 0.15, 0.06], 0.0, 0.82),
        ("escarcha", [0.43, 0.86, 0.96], 0.08, 0.15),
        ("arcilla", [0.46, 0.24, 0.12], 0.0, 0.92),
        ("latón", [1.0, 0.63, 0.065], 0.92, 0.24),
        ("brasas", [0.95, 0.12, 0.03], 0.0, 0.35),
        ("caliza", [0.86, 0.77, 0.56], 0.0, 0.76),
    ];
    entries
        .iter()
        .map(|&(name, rgb, metallic, roughness)| SceneMaterial {
            name: name.into(),
            color: [rgb[0], rgb[1], rgb[2], 1.0],
            metallic,
            roughness,
        })
        .collect()
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct MoverSpec {
    pub offset: [f64; 3],
    pub speed: f64,
}

impl Default for MoverSpec {
    fn default() -> Self {
        Self {
            offset: [3.0, 0.0, 0.0],
            speed: 1.6,
        }
    }
}

impl MoverSpec {
    pub fn validate(&self) -> Result<(), String> {
        validate_vec3(self.offset, 1e5)?;
        if !self.speed.is_finite() || !(0.0..=100.0).contains(&self.speed) {
            return Err("velocidad de movimiento debe estar entre 0 y 100".into());
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct GameplayEntity {
    pub name: String,
    #[serde(default = "default_entity_kind")]
    pub kind: String,
    pub position: [f64; 3],
    #[serde(default = "default_radius")]
    pub radius: f64,
    #[serde(default = "default_target")]
    pub target: [f64; 3],
}

impl GameplayEntity {
    pub fn validate(&self) -> Result<(), String> {
        if self.name.is_empty() || self.name.contains('/') || self.name.len() > 64 {
            return Err(format!("nombre de entidad inválido: '{}'", self.name));
        }
        if !ENTITY_KINDS.contains(&self.kind.as_str()) {
            return Err(format!("tipo de entidad desconocido: '{}'", self.kind));
        }
        validate_vec3(self.position, 1e5)?;
        validate_vec3(self.target, 1e5)?;
        if !self.radius.is_finite() || !(0.2..=20.0).contains(&self.radius) {
            return Err(format!("radio inválido en entidad '{}' (0.2..20)", self.name));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct EnvironmentConfig {
    pub sun_azimuth: f32,
    pub sun_elevation: f32,
    pub sun_intensity: f32,
    pub sky_color: [f32; 3],
    pub fog_density: f32,
}

impl Default for EnvironmentConfig {
    fn default() -> Self {
        Self::noon()
    }
}

impl EnvironmentConfig {
    pub fn noon() -> Self {
        Self {
            sun_azimuth: 47.0,
            sun_elevation: 52.0,
            sun_intensity: 2.4,
            sky_color: [0.16, 0.29, 0.50],
            fog_density: 0.35,
        }
    }

    pub fn sunset() -> Self {
        Self {
            sun_azimuth: -72.0,
            sun_elevation: 16.0,
            sun_intensity: 3.1,
            sky_color: [0.46, 0.22, 0.20],
            fog_density: 0.58,
        }
    }

    pub fn moonlight() -> Self {
        Self {
            sun_azimuth: 135.0,
            sun_elevation: 38.0,
            sun_intensity: 1.05,
            sky_color: [0.04, 0.07, 0.16],
            fog_density: 0.45,
        }
    }

    pub fn alpine_fog() -> Self {
        Self {
            sun_azimuth: 24.0,
            sun_elevation: 44.0,
            sun_intensity: 2.1,
            sky_color: [0.28, 0.36, 0.44],
            fog_density: 0.85,
        }
    }

    pub fn sun_direction(&self) -> Vec3 {
        let az = self.sun_azimuth.to_radians();
        let el = self.sun_elevation.clamp(5.0, 89.0).to_radians();
        let ce = el.cos();
        Vec3::new(ce * az.sin(), el.sin(), ce * az.cos()).normalize_or_zero()
    }

    pub fn validate(&self) -> Result<(), String> {
        if !self.sun_azimuth.is_finite() || !(-180.0..=180.0).contains(&self.sun_azimuth) {
            return Err("azimut solar inválido (-180..180)".into());
        }
        if !self.sun_elevation.is_finite() || !(5.0..=89.0).contains(&self.sun_elevation) {
            return Err("elevación solar inválida (5..89)".into());
        }
        if !self.sun_intensity.is_finite() || !(0.1..=10.0).contains(&self.sun_intensity) {
            return Err("intensidad solar inválida (0.1..10)".into());
        }
        if !self.sky_color.iter().all(|c| c.is_finite() && (0.0..=1.0).contains(c)) {
            return Err("color de cielo RGB inválido".into());
        }
        if !self.fog_density.is_finite() || !(0.0..=1.0).contains(&self.fog_density) {
            return Err("densidad de neblina inválida (0..1)".into());
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct GameplayConfig {
    pub spawn: [f64; 3],
    pub goal: [f64; 3],
    pub goal_radius: f64,
    pub gravity: f64,
    pub move_speed: f64,
    pub jump_speed: f64,
    #[serde(default)]
    pub require_all_coins: bool,
}

impl Default for GameplayConfig {
    fn default() -> Self {
        Self {
            spawn: [0.0, 1.5, 4.0],
            goal: [0.0, 1.0, -10.0],
            goal_radius: 2.0,
            gravity: -18.0,
            move_speed: 5.5,
            jump_speed: 7.5,
            require_all_coins: false,
        }
    }
}

impl GameplayConfig {
    pub fn validate(&self) -> Result<(), String> {
        validate_vec3(self.spawn, 1e5)?;
        validate_vec3(self.goal, 1e5)?;
        if !self.goal_radius.is_finite() || !(0.2..=100.0).contains(&self.goal_radius) {
            return Err("radio de meta inválido (0.2..100)".into());
        }
        if !self.gravity.is_finite() || !(-200.0..=-0.1).contains(&self.gravity) {
            return Err("gravedad inválida (-200..-0.1)".into());
        }
        if !self.move_speed.is_finite() || !(0.1..=100.0).contains(&self.move_speed) {
            return Err("velocidad de movimiento inválida (0.1..100)".into());
        }
        if !self.jump_speed.is_finite() || !(0.0..=100.0).contains(&self.jump_speed) {
            return Err("velocidad de salto inválida (0..100)".into());
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SceneObject {
    pub name: String,
    pub kind: String,
    pub center: [f64; 3],
    pub size: [f64; 3],
    #[serde(default)]
    pub rotation: [f64; 3],
    #[serde(default)]
    pub material: Option<usize>,
    #[serde(default = "default_true")]
    pub collider: bool,
    #[serde(default)]
    pub surface: u8,
    #[serde(default)]
    pub surface_param: u16,
    #[serde(default)]
    pub mover: Option<MoverSpec>,
    #[serde(default)]
    pub group: String,
}

impl SceneObject {
    pub fn new(
        name: impl Into<String>,
        kind: impl Into<String>,
        center: [f64; 3],
        size: [f64; 3],
    ) -> Self {
        let kind = kind.into();
        let material = if kind == "column" { Some(1) } else { Some(0) };
        Self {
            name: name.into(),
            kind,
            center,
            size,
            rotation: [0.0, 0.0, 0.0],
            material,
            collider: true,
            surface: 0,
            surface_param: 0,
            mover: None,
            group: String::new(),
        }
    }

    pub fn effective_material(&self) -> usize {
        self.material
            .unwrap_or_else(|| if self.kind == "column" { 1 } else { 0 })
    }

    pub fn validate(&self) -> Result<(), String> {
        if self.name.is_empty() || self.name.contains('/') || self.name.len() > 64 {
            return Err(format!("nombre de objeto inválido: '{}'", self.name));
        }
        if self.group.len() > 64 || self.group.contains('/') {
            return Err(format!("nombre de grupo inválido en '{}'", self.name));
        }
        if !PRIMITIVES.contains(&self.kind.as_str()) {
            return Err(format!("primitiva desconocida: '{}'", self.kind));
        }
        validate_vec3(self.center, 1e5)?;
        validate_vec3(self.size, 1e5)?;
        validate_vec3(self.rotation, MAX_ROTATION)?;
        if self.size.iter().any(|&v| v < 0.01) {
            return Err("dimensiones demasiado pequeñas (mínimo 0.01)".into());
        }
        if (self.kind == "column" || self.kind == "cone")
            && (self.size[0] - self.size[2]).abs() > 1e-6
        {
            return Err("una columna debe tener una base circular (X == Z)".into());
        }
        if self.surface > 5 {
            return Err(format!("superficie física inválida: {}", self.surface));
        }
        if let Some(mover) = &self.mover {
            mover.validate()?;
        }
        if !self.collider && (self.mover.is_some() || self.surface != 0 || self.surface_param != 0) {
            return Err(format!(
                "el adorno '{}' sin colisión no admite física ni movimiento",
                self.name
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ActionNode {
    pub operation: String,
    pub target: String,
    pub value: [f64; 3],
    #[serde(default)]
    pub next_node: Option<usize>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PrefabKind {
    MovingPlatform,
    Portico,
    Tower,
    BouncePad,
    EmberTrap,
    Ramp,
    Staircase,
    Bridge,
    CoinRow,
    Portal,
}

impl PrefabKind {
    pub const ALL: &'static [PrefabKind] = &[
        PrefabKind::MovingPlatform,
        PrefabKind::Portico,
        PrefabKind::Tower,
        PrefabKind::BouncePad,
        PrefabKind::EmberTrap,
        PrefabKind::Ramp,
        PrefabKind::Staircase,
        PrefabKind::Bridge,
        PrefabKind::CoinRow,
        PrefabKind::Portal,
    ];

    pub fn label(self) -> &'static str {
        match self {
            PrefabKind::MovingPlatform => "Plataforma móvil",
            PrefabKind::Portico => "Pórtico (Arco)",
            PrefabKind::Tower => "Torre",
            PrefabKind::BouncePad => "Trampolín",
            PrefabKind::EmberTrap => "Trampa de brasas",
            PrefabKind::Ramp => "Rampa",
            PrefabKind::Staircase => "Escalera con barandas",
            PrefabKind::Bridge => "Puente de piedra",
            PrefabKind::CoinRow => "Fila de 5 monedas",
            PrefabKind::Portal => "Portal de teletransporte",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SceneDocument {
    pub version: u32,
    pub objects: Vec<SceneObject>,
    pub nodes: Vec<ActionNode>,
    #[serde(default = "arco_palette")]
    pub materials: Vec<SceneMaterial>,
    #[serde(default)]
    pub gameplay: GameplayConfig,
    #[serde(default)]
    pub entities: Vec<GameplayEntity>,
    #[serde(default)]
    pub environment: EnvironmentConfig,
    #[serde(default, skip_serializing_if = "StudioExtension::is_empty")]
    pub studio: StudioExtension,
}

fn validate_vec3(v: [f64; 3], limit: f64) -> Result<(), String> {
    if v.iter().all(|&c| c.is_finite() && c.abs() <= limit) {
        Ok(())
    } else {
        Err(format!(
            "se requieren tres coordenadas finitas dentro de [-{limit}, {limit}]"
        ))
    }
}

impl SceneDocument {
    pub fn example() -> Self {
        Self {
            version: 1,
            objects: vec![
                SceneObject::new("Base", "box", [0.0, 0.0, 0.0], [6.0, 1.0, 5.0]),
                SceneObject::new("Pilar", "column", [1.0, 1.5, 0.0], [1.0, 2.0, 1.0]),
            ],
            nodes: vec![
                ActionNode {
                    operation: "move".into(),
                    target: "Pilar".into(),
                    value: [-1.0, 0.0, 0.0],
                    next_node: Some(1),
                },
                ActionNode {
                    operation: "resize".into(),
                    target: "Pilar".into(),
                    value: [1.0, 3.0, 1.0],
                    next_node: None,
                },
            ],
            materials: arco_palette(),
            gameplay: GameplayConfig {
                spawn: [0.0, 1.5, 1.5],
                goal: [0.0, 1.5, -1.8],
                goal_radius: 1.5,
                ..Default::default()
            },
            entities: Vec::new(),
            environment: EnvironmentConfig::default(),
            studio: StudioExtension::default(),
        }
    }

    /// Escena de estudio v0.3 con las 8 primitivas, grupos, monedas, checkpoint y portal.
    pub fn showcase() -> Self {
        #[allow(clippy::too_many_arguments)]
        let obj = |name: &str,
                   kind: &str,
                   center: [f64; 3],
                   size: [f64; 3],
                   rotation: [f64; 3],
                   mat: usize,
                   collider: bool,
                   surface: u8,
                   surface_param: u16,
                   mover: Option<MoverSpec>,
                   group: &str| SceneObject {
            name: name.into(),
            kind: kind.into(),
            center,
            size,
            rotation,
            material: Some(mat),
            collider,
            surface,
            surface_param,
            mover,
            group: group.into(),
        };

        Self {
            version: 1,
            objects: vec![
                // Terreno principal
                obj("PatioInicio", "box", [0.0, -0.5, 6.0], [10.0, 1.0, 8.0], [0.0, 0.0, 0.0], 2, true, 1, 0, None, "Terreno"),
                obj("PasarelaHielo", "box", [0.0, -0.5, -1.5], [4.5, 1.0, 7.0], [0.0, 0.0, 0.0], 7, true, 2, 0, None, "Terreno"),
                obj("RampaSubida", "ramp", [0.0, 0.75, -7.5], [4.5, 1.5, 5.0], [0.0, 180.0, 0.0], 11, true, 0, 0, None, "Terreno"),
                obj("TerrazaAlta", "box", [0.0, 1.0, -13.0], [9.0, 1.0, 6.0], [0.0, 0.0, 0.0], 3, true, 0, 0, None, "Terreno"),
                obj("PatioMeta", "box", [0.0, 1.0, -26.0], [9.0, 1.0, 7.0], [0.0, 0.0, 0.0], 11, true, 0, 0, None, "Terreno"),
                // Trampas y móviles
                obj("Trampolin", "box", [-3.0, 1.65, -13.0], [2.2, 0.3, 2.2], [0.0, 0.0, 0.0], 9, true, 5, 11, None, "Trampas y Móviles"),
                obj("TrampaBrasas", "box", [3.0, 1.55, -13.0], [2.2, 0.12, 2.2], [0.0, 0.0, 0.0], 10, true, 4, 25, None, "Trampas y Móviles"),
                obj(
                    "BalsaMovil",
                    "box",
                    [0.0, 1.1, -19.5],
                    [3.6, 0.5, 3.0],
                    [0.0, 0.0, 0.0],
                    6,
                    true,
                    0,
                    0,
                    Some(MoverSpec {
                        offset: [2.8, 0.0, 0.0],
                        speed: 1.5,
                    }),
                    "Trampas y Móviles",
                ),
                // Arquitectura (incluye Arco y Escalera)
                obj("ArcoEntrada", "arch", [0.0, 2.8, 2.5], [7.2, 5.6, 1.4], [0.0, 0.0, 0.0], 11, true, 0, 0, None, "Arquitectura"),
                obj("ClaveOro", "box", [0.0, 5.95, 2.5], [1.1, 0.7, 1.6], [0.0, 0.0, 0.0], 9, false, 0, 0, None, "Arquitectura"),
                obj("EscaleraAtalaya", "stairs", [6.6, 1.25, 6.0], [2.6, 2.5, 5.0], [0.0, 180.0, 0.0], 11, true, 0, 0, None, "Arquitectura"),
                obj("Atalaya", "box", [6.6, 2.0, 2.0], [3.2, 1.0, 3.2], [0.0, 0.0, 0.0], 3, true, 0, 0, None, "Arquitectura"),
                obj("TorreIzq", "column", [-4.0, 3.7, -27.2], [2.2, 5.4, 2.2], [0.0, 0.0, 0.0], 3, true, 0, 0, None, "Arquitectura"),
                obj("TechoIzq", "cone", [-4.0, 7.6, -27.2], [2.8, 2.6, 2.8], [0.0, 0.0, 0.0], 4, false, 0, 0, None, "Arquitectura"),
                obj("TorreDer", "column", [4.0, 3.7, -27.2], [2.2, 5.4, 2.2], [0.0, 0.0, 0.0], 3, true, 0, 0, None, "Arquitectura"),
                obj("TechoDer", "cone", [4.0, 7.6, -27.2], [2.8, 2.6, 2.8], [0.0, 0.0, 0.0], 4, false, 0, 0, None, "Arquitectura"),
                // Decoración (incluye Toro y Esfera)
                obj("CoronaMeta", "torus", [0.0, 5.2, -26.0], [2.6, 0.65, 2.6], [0.0, 0.0, 0.0], 9, false, 0, 0, None, "Decoración"),
                obj("OrbeMeta", "sphere", [0.0, 5.2, -26.0], [1.0, 1.0, 1.0], [0.0, 0.0, 0.0], 9, false, 0, 0, None, "Decoración"),
                obj("TroncoArbol", "column", [-4.2, 1.2, 7.8], [0.6, 2.4, 0.6], [0.0, 0.0, 0.0], 6, true, 0, 0, None, "Decoración"),
                obj("CopaArbol", "cone", [-4.2, 3.6, 7.8], [2.8, 3.2, 2.8], [0.0, 0.0, 0.0], 5, false, 0, 0, None, "Decoración"),
            ],
            nodes: vec![
                ActionNode {
                    operation: "rotate".into(),
                    target: "ClaveOro".into(),
                    value: [0.0, 15.0, 0.0],
                    next_node: Some(1),
                },
                ActionNode {
                    operation: "move".into(),
                    target: "OrbeMeta".into(),
                    value: [0.0, 0.25, 0.0],
                    next_node: None,
                },
            ],
            materials: arco_palette(),
            gameplay: GameplayConfig {
                spawn: [0.0, 1.4, 7.5],
                goal: [0.0, 2.4, -26.0],
                goal_radius: 2.2,
                gravity: -18.0,
                move_speed: 6.0,
                jump_speed: 7.8,
                require_all_coins: false,
            },
            entities: vec![
                GameplayEntity {
                    name: "Moneda1".into(),
                    kind: "coin".into(),
                    position: [0.0, 1.1, 1.2],
                    radius: 0.85,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "Moneda2".into(),
                    kind: "coin".into(),
                    position: [0.0, 1.1, -1.8],
                    radius: 0.85,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "Moneda3".into(),
                    kind: "coin".into(),
                    position: [0.0, 2.0, -7.8],
                    radius: 0.85,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "Moneda4".into(),
                    kind: "coin".into(),
                    position: [-3.0, 3.2, -13.0],
                    radius: 0.85,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "Moneda5".into(),
                    kind: "coin".into(),
                    position: [6.6, 3.6, 2.0],
                    radius: 0.85,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "CheckpointTerraza".into(),
                    kind: "checkpoint".into(),
                    position: [0.0, 2.3, -13.0],
                    radius: 1.4,
                    target: [0.0, 1.5, 0.0],
                },
                GameplayEntity {
                    name: "PortalAtalaya".into(),
                    kind: "teleporter".into(),
                    position: [6.6, 3.4, 2.0],
                    radius: 1.0,
                    target: [0.0, 2.6, -13.0],
                },
            ],
            environment: EnvironmentConfig::noon(),
            studio: StudioExtension::default(),
        }
    }

    pub fn validate(&self) -> Result<(), String> {
        if self.version != 1 && self.version != 2 {
            return Err(format!("versión de escena desconocida: {}", self.version));
        }
        if self.materials.is_empty() || self.materials.len() > MAX_MATERIALS {
            return Err("la paleta requiere entre 1 y 256 materiales".into());
        }
        for mat in &self.materials {
            mat.validate()?;
        }
        self.gameplay.validate()?;
        self.environment.validate()?;
        if self.entities.len() > MAX_LIMIT {
            return Err("demasiadas entidades de juego".into());
        }
        let mut ent_names = HashSet::new();
        for ent in &self.entities {
            ent.validate()?;
            if !ent_names.insert(ent.name.as_str()) {
                return Err(format!("entidad duplicada: '{}'", ent.name));
            }
        }
        if self.objects.is_empty() || self.objects.len() > MAX_LIMIT {
            return Err("se requiere entre 1 y 4096 objetos".into());
        }
        let mut names = HashSet::new();
        let mut static_colliders = 0usize;
        for obj in &self.objects {
            obj.validate()?;
            let mat = obj.effective_material();
            if mat >= self.materials.len() {
                return Err(format!(
                    "material fuera de rango en '{}': {mat} (máx {})",
                    obj.name,
                    self.materials.len() - 1
                ));
            }
            if obj.collider && obj.mover.is_none() {
                static_colliders += 1;
            }
            if !names.insert(obj.name.as_str()) {
                return Err(format!("objeto duplicado: '{}'", obj.name));
            }
        }
        if static_colliders == 0 {
            return Err("se requiere al menos un objeto estático con colisión".into());
        }
        self.validate_nodes(&self.nodes, &names)
    }

    fn validate_nodes(&self, nodes: &[ActionNode], names: &HashSet<&str>) -> Result<(), String> {
        if nodes.len() > MAX_LIMIT {
            return Err("demasiadas acciones en el grafo".into());
        }
        let mut done = HashSet::new();
        for start in 0..nodes.len() {
            let mut path = HashSet::new();
            let mut cur = Some(start);
            while let Some(idx) = cur {
                if done.contains(&idx) {
                    break;
                }
                if idx >= nodes.len() || !path.insert(idx) {
                    return Err("enlace inexistente o ciclo detectado en el grafo".into());
                }
                let node = &nodes[idx];
                if !OPERATIONS.contains(&node.operation.as_str()) {
                    return Err(format!("operación desconocida: '{}'", node.operation));
                }
                validate_vec3(node.value, 1e5)?;
                if !names.contains(node.target.as_str()) {
                    return Err(format!("objeto inexistente en nodo {idx}: '{}'", node.target));
                }
                cur = node.next_node;
            }
            done.extend(path);
        }
        Ok(())
    }

    pub fn load(path: &Path) -> Result<Self, String> {
        let meta = fs::metadata(path).map_err(|e| format!("no se pudo leer {path:?}: {e}"))?;
        if meta.len() > MAX_FILE_BYTES {
            return Err("documento de autoría demasiado grande (> 8 MiB)".into());
        }
        let raw = fs::read_to_string(path).map_err(|e| format!("error de lectura: {e}"))?;
        let doc: Self =
            serde_json::from_str(&raw).map_err(|e| format!("JSON de escena inválido: {e}"))?;
        doc.validate()?;
        Ok(doc)
    }

    pub fn save(&self, path: &Path) -> Result<(), String> {
        self.validate()?;
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)
                    .map_err(|e| format!("no se pudo crear carpeta: {e}"))?;
            }
        }
        let mut out = self.clone();
        out.version = 1;
        let text = serde_json::to_string_pretty(&out)
            .map_err(|e| format!("error serializando JSON: {e}"))?;
        fs::write(path, text).map_err(|e| format!("error guardando {path:?}: {e}"))
    }

    pub fn unique_name(&self, prefix: &str) -> String {
        let mut n = 1usize;
        loop {
            let candidate = format!("{prefix}{n}");
            if !self.objects.iter().any(|o| o.name == candidate) {
                return candidate;
            }
            n += 1;
        }
    }

    pub fn unique_entity_name(&self, prefix: &str) -> String {
        let mut n = 1usize;
        loop {
            let candidate = format!("{prefix}{n}");
            if !self.entities.iter().any(|e| e.name == candidate) {
                return candidate;
            }
            n += 1;
        }
    }

    pub fn rename_object(&mut self, index: usize, new_name: String) -> Result<(), String> {
        let new_name = new_name.trim().to_string();
        if new_name.is_empty() || new_name.contains('/') || new_name.len() > 64 {
            return Err("nombre inválido (1..64 caracteres, sin '/')".into());
        }
        if index >= self.objects.len() {
            return Err("índice de objeto fuera de rango".into());
        }
        let old_name = self.objects[index].name.clone();
        if old_name == new_name {
            return Ok(());
        }
        if self.objects.iter().any(|o| o.name == new_name) {
            return Err(format!("ya existe un objeto llamado '{new_name}'"));
        }
        self.objects[index].name = new_name.clone();
        for node in &mut self.nodes {
            if node.target == old_name {
                node.target = new_name.clone();
            }
        }
        Ok(())
    }

    /// Duplica los objetos seleccionados en serie `count` veces con desplazamiento `step`.
    pub fn linear_array(&mut self, indices: &[usize], count: usize, step: [f64; 3]) -> Vec<usize> {
        let mut created = Vec::new();
        let copies = count.clamp(1, 64);
        let bases: Vec<SceneObject> = indices
            .iter()
            .filter_map(|&i| self.objects.get(i).cloned())
            .collect();
        for k in 1..=copies {
            if self.objects.len() >= MAX_LIMIT {
                break;
            }
            for base in &bases {
                if self.objects.len() >= MAX_LIMIT {
                    break;
                }
                let mut o = base.clone();
                o.name = self.unique_name(&format!("{}_", base.name));
                o.center = [
                    base.center[0] + step[0] * k as f64,
                    base.center[1] + step[1] * k as f64,
                    base.center[2] + step[2] * k as f64,
                ];
                created.push(self.objects.len());
                self.objects.push(o);
            }
        }
        created
    }

    /// Crea `count` instancias distribuidas radialmente alrededor del eje Y.
    pub fn radial_array(&mut self, index: usize, count: usize, radius: f64) -> Vec<usize> {
        let Some(base) = self.objects.get(index).cloned() else {
            return Vec::new();
        };
        let n = count.clamp(2, 36);
        let mut created = Vec::new();
        for k in 0..n {
            if self.objects.len() >= MAX_LIMIT {
                break;
            }
            let ang = std::f64::consts::TAU * (k as f64) / (n as f64);
            let mut o = base.clone();
            o.name = self.unique_name(&format!("{}_r", base.name));
            o.center = [
                base.center[0] + radius * ang.cos(),
                base.center[1],
                base.center[2] + radius * ang.sin(),
            ];
            o.rotation = [
                base.rotation[0],
                base.rotation[1] - ang.to_degrees(),
                base.rotation[2],
            ];
            created.push(self.objects.len());
            self.objects.push(o);
        }
        created
    }

    /// Duplica objetos espejando su posición respecto al plano `X=0` (axis=0) o `Z=0` (axis=2).
    pub fn mirror_objects(&mut self, indices: &[usize], axis: usize) -> Vec<usize> {
        if axis != 0 && axis != 2 {
            return Vec::new();
        }
        let bases: Vec<SceneObject> = indices
            .iter()
            .filter_map(|&i| self.objects.get(i).cloned())
            .collect();
        let mut created = Vec::new();
        for base in bases {
            if self.objects.len() >= MAX_LIMIT {
                break;
            }
            let mut o = base.clone();
            o.name = self.unique_name(&format!("{}_m", base.name));
            o.center[axis] = -base.center[axis];
            o.rotation[1] = -base.rotation[1];
            if axis == 0 {
                o.rotation[2] = -base.rotation[2];
            } else {
                o.rotation[0] = -base.rotation[0];
            }
            created.push(self.objects.len());
            self.objects.push(o);
        }
        created
    }

    /// Clona un objeto pegado cara-a-cara sobre el eje local `axis` (`0=X,1=Y,2=Z`, `sign=±1`).
    pub fn extrude_adjacent(&mut self, index: usize, axis: usize, sign: f64) -> Option<usize> {
        if axis >= 3 || self.objects.len() >= MAX_LIMIT {
            return None;
        }
        let base = self.objects.get(index)?.clone();
        let mut local = glam::Vec3::ZERO;
        local[axis] = (base.size[axis] * sign) as f32;
        let rx = (base.rotation[0] as f32).to_radians();
        let ry = (base.rotation[1] as f32).to_radians();
        let rz = (base.rotation[2] as f32).to_radians();
        let rot = glam::Quat::from_euler(glam::EulerRot::ZYX, rz, ry, rx);
        let world_delta = rot * local;

        let mut o = base.clone();
        o.name = self.unique_name(&base.name);
        o.center = [
            base.center[0] + world_delta.x as f64,
            base.center[1] + world_delta.y as f64,
            base.center[2] + world_delta.z as f64,
        ];
        let new_idx = self.objects.len();
        self.objects.push(o);
        Some(new_idx)
    }

    /// Divide un objeto en dos mitades iguales a lo largo de su eje local `axis`.
    pub fn split_object(&mut self, index: usize, axis: usize) -> Option<usize> {
        if axis >= 3 || self.objects.len() >= MAX_LIMIT {
            return None;
        }
        let base = self.objects.get(index)?.clone();
        if base.size[axis] < 0.2 {
            return None;
        }
        let rx = (base.rotation[0] as f32).to_radians();
        let ry = (base.rotation[1] as f32).to_radians();
        let rz = (base.rotation[2] as f32).to_radians();
        let rot = glam::Quat::from_euler(glam::EulerRot::ZYX, rz, ry, rx);
        let mut local_step = glam::Vec3::ZERO;
        local_step[axis] = (base.size[axis] * 0.25) as f32;
        let world_step = rot * local_step;

        let mut half_a = base.clone();
        let mut half_b = base.clone();
        half_a.size[axis] *= 0.5;
        half_b.size[axis] *= 0.5;
        if (axis == 0 || axis == 2) && (base.kind == "column" || base.kind == "cone") {
            half_a.kind = "box".into();
            half_b.kind = "box".into();
        }
        half_a.center = [
            base.center[0] - world_step.x as f64,
            base.center[1] - world_step.y as f64,
            base.center[2] - world_step.z as f64,
        ];
        half_b.name = self.unique_name(&format!("{}_b", base.name));
        half_b.center = [
            base.center[0] + world_step.x as f64,
            base.center[1] + world_step.y as f64,
            base.center[2] + world_step.z as f64,
        ];

        self.objects[index] = half_a;
        let new_idx = self.objects.len();
        self.objects.push(half_b);
        Some(new_idx)
    }

    /// Distribuye los objetos seleccionados en un anillo circular alrededor de su centroide.
    pub fn arrange_circle(&mut self, indices: &[usize], radius: f64, face_center: bool) {
        let valid: Vec<usize> = indices
            .iter()
            .copied()
            .filter(|&i| i < self.objects.len())
            .collect();
        if valid.len() < 2 {
            return;
        }
        let n = valid.len() as f64;
        let cx = valid.iter().map(|&i| self.objects[i].center[0]).sum::<f64>() / n;
        let cz = valid.iter().map(|&i| self.objects[i].center[2]).sum::<f64>() / n;
        let r = radius.max(0.5);
        for (k, &idx) in valid.iter().enumerate() {
            let ang = std::f64::consts::TAU * (k as f64) / n;
            let o = &mut self.objects[idx];
            o.center[0] = cx + r * ang.cos();
            o.center[2] = cz + r * ang.sin();
            if face_center {
                o.rotation[1] = -ang.to_degrees() + 90.0;
            }
        }
    }

    /// Apila objetos consecutivamente sin solapamiento a lo largo del eje global (`0=X,1=Y,2=Z`).
    pub fn stack_along_axis(&mut self, indices: &[usize], axis: usize) {
        if axis >= 3 || indices.len() < 2 {
            return;
        }
        let mut sorted: Vec<usize> = indices
            .iter()
            .copied()
            .filter(|&i| i < self.objects.len())
            .collect();
        if sorted.len() < 2 {
            return;
        }
        sorted.sort_by(|&a, &b| {
            self.objects[a].center[axis]
                .partial_cmp(&self.objects[b].center[axis])
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        let mut cursor = self.objects[sorted[0]].center[axis] - self.objects[sorted[0]].size[axis] * 0.5;
        for &idx in &sorted {
            let o = &mut self.objects[idx];
            o.center[axis] = cursor + o.size[axis] * 0.5;
            cursor += o.size[axis];
        }
    }

    pub fn align_rotation_to_first(&mut self, indices: &[usize]) {
        let Some(&first) = indices.first() else { return };
        let Some(rot) = self.objects.get(first).map(|o| o.rotation) else { return };
        for &idx in indices.iter().skip(1) {
            if let Some(o) = self.objects.get_mut(idx) {
                o.rotation = rot;
            }
        }
    }

    pub fn match_size_to_first(&mut self, indices: &[usize]) {
        let Some(&first) = indices.first() else { return };
        let Some(sz) = self.objects.get(first).map(|o| o.size) else { return };
        for &idx in indices.iter().skip(1) {
            if let Some(o) = self.objects.get_mut(idx) {
                o.size = sz;
                if o.kind == "column" || o.kind == "cone" {
                    o.size[2] = o.size[0];
                }
            }
        }
    }

    /// Métricas cuantitativas rápidas para el panel de Auditoría.
    pub fn stats(&self) -> SceneStats {
        let mut walkable_area_m2 = 0.0;
        let mut min_y = f64::INFINITY;
        let mut max_y = f64::NEG_INFINITY;
        for o in &self.objects {
            if o.collider {
                walkable_area_m2 += (o.size[0] * o.size[2]).max(0.0);
            }
            min_y = min_y.min(o.center[1] - o.size[1] * 0.5);
            max_y = max_y.max(o.center[1] + o.size[1] * 0.5);
        }
        if !min_y.is_finite() {
            min_y = 0.0;
            max_y = 0.0;
        }
        let s = self.gameplay.spawn;
        let g = self.gameplay.goal;
        let dx = g[0] - s[0];
        let dy = g[1] - s[1];
        let dz = g[2] - s[2];
        let spawn_goal_dist = (dx * dx + dy * dy + dz * dz).sqrt();
        let coin_count = self.entities.iter().filter(|e| e.kind == "coin").count();
        let checkpoint_count = self.entities.iter().filter(|e| e.kind == "checkpoint").count();
        let portal_count = self.entities.iter().filter(|e| e.kind == "teleporter").count();
        SceneStats {
            walkable_area_m2,
            min_y,
            max_y,
            spawn_goal_dist,
            coin_count,
            checkpoint_count,
            portal_count,
        }
    }

    /// Corrige automáticamente problemas comunes (materiales fuera de rango,
    /// adornos con física residual y spawn flotando sin suelo debajo).
    pub fn auto_fix(&mut self) -> Vec<String> {
        let mut fixes = Vec::new();
        if self.materials.is_empty() {
            self.materials = arco_palette();
            fixes.push("Paleta de materiales vacía → restaurada paleta Arco.".into());
        }
        let max_mat = self.materials.len() - 1;
        let mut fixed_mats = 0usize;
        let mut fixed_decor = 0usize;
        for o in &mut self.objects {
            if let Some(m) = o.material {
                if m > max_mat {
                    o.material = Some(max_mat);
                    fixed_mats += 1;
                }
            }
            if !o.collider && (o.mover.is_some() || o.surface != 0 || o.surface_param != 0) {
                o.mover = None;
                o.surface = 0;
                o.surface_param = 0;
                fixed_decor += 1;
            }
        }
        if fixed_mats > 0 {
            fixes.push(format!("{fixed_mats} material(es) ajustado(s) al rango válido."));
        }
        if fixed_decor > 0 {
            fixes.push(format!("{fixed_decor} adorno(s) limpiado(s) de física/mover."));
        }

        let sp = self.gameplay.spawn;
        let has_floor = self.objects.iter().any(|o| {
            o.collider
                && (sp[0] - o.center[0]).abs() <= o.size[0] * 0.55
                && (sp[2] - o.center[2]).abs() <= o.size[2] * 0.55
                && (sp[1] - (o.center[1] + o.size[1] * 0.5)).abs() <= 10.0
        });
        if !has_floor {
            if let Some(base) = self.objects.iter().find(|o| o.collider && o.mover.is_none()) {
                self.gameplay.spawn = [
                    base.center[0],
                    base.center[1] + base.size[1] * 0.5 + 1.2,
                    base.center[2],
                ];
                fixes.push(format!("Spawn reubicado sobre '{}'.", base.name));
            }
        }
        if fixes.is_empty() {
            fixes.push("OK: no se encontraron problemas que corregir.".into());
        }
        fixes
    }

    /// Audita la escena y devuelve avisos de diseño/integridad para el panel Diagnóstico.
    pub fn diagnostics(&self) -> Vec<String> {
        let mut warnings = Vec::new();

        // 1. Spawn apoyado sobre algún colisionador
        let s = self.gameplay.spawn;
        let has_floor_under_spawn = self.objects.iter().any(|o| {
            o.collider
                && (s[0] - o.center[0]).abs() <= o.size[0] * 0.55
                && (s[2] - o.center[2]).abs() <= o.size[2] * 0.55
                && o.center[1] + o.size[1] * 0.5 <= s[1] + 0.5
        });
        if !has_floor_under_spawn {
            warnings.push("AVISO: El punto de Inicio (Spawn) no tiene ningún suelo con colisión debajo.".into());
        }

        // 2. Meta apoyada y distancia razonable
        let g = self.gameplay.goal;
        let has_floor_under_goal = self.objects.iter().any(|o| {
            o.collider
                && (g[0] - o.center[0]).abs() <= o.size[0] * 0.55 + self.gameplay.goal_radius * 0.5
                && (g[2] - o.center[2]).abs() <= o.size[2] * 0.55 + self.gameplay.goal_radius * 0.5
                && o.center[1] + o.size[1] * 0.5 <= g[1] + 1.0
        });
        if !has_floor_under_goal {
            warnings.push("AVISO: La Meta (Goal) parece estar flotando sin plataforma debajo.".into());
        }

        let dist = ((g[0] - s[0]).powi(2) + (g[1] - s[1]).powi(2) + (g[2] - s[2]).powi(2)).sqrt();
        if dist < self.gameplay.goal_radius + 0.5 {
            warnings.push("AVISO: Inicio y Meta están demasiado cerca; el jugador ganará al instante.".into());
        }

        // 3. Monedas obligatorias sin monedas en escena
        let coin_count = self.entities.iter().filter(|e| e.kind == "coin").count();
        if self.gameplay.require_all_coins && coin_count == 0 {
            warnings.push("AVISO: 'Exigir todas las monedas' está activo pero no hay monedas en la escena.".into());
        }

        // 4. Objetos solapados (mismo centro y misma primitiva)
        for i in 0..self.objects.len() {
            for j in (i + 1)..self.objects.len() {
                let a = &self.objects[i];
                let b = &self.objects[j];
                let d2 = (a.center[0] - b.center[0]).powi(2)
                    + (a.center[1] - b.center[1]).powi(2)
                    + (a.center[2] - b.center[2]).powi(2);
                if d2 < 1e-4 && a.kind == b.kind {
                    warnings.push(format!(
                        "AVISO: Posible solapamiento entre '{}' y '{}'.",
                        a.name, b.name
                    ));
                }
            }
        }

        // 5. Materiales sin usar
        let used_mats: HashSet<usize> = self.objects.iter().map(|o| o.effective_material()).collect();
        let unused = self.materials.len().saturating_sub(used_mats.len());
        if unused > 0 {
            warnings.push(format!(
                "INFO: Hay {unused} material(es) de la paleta sin asignar a ningún objeto."
            ));
        }

        if warnings.is_empty() {
            warnings.push("OK: Auditoría limpia. No se detectaron problemas en la escena.".into());
        }
        warnings
    }

    pub fn add_prefab(&mut self, kind: PrefabKind, origin: [f64; 3]) -> (Vec<usize>, Vec<usize>) {
        let mut to_add_obj = Vec::new();
        let mut to_add_ent = Vec::new();
        let mat_len = self.materials.len();
        let [ox, oy, oz] = origin;
        match kind {
            PrefabKind::MovingPlatform => {
                let mut o = SceneObject::new(
                    self.unique_name("Movil"),
                    "box",
                    [ox, oy + 0.5, oz],
                    [3.5, 0.5, 3.0],
                );
                o.material = Some(6.min(mat_len - 1));
                o.mover = Some(MoverSpec {
                    offset: [3.0, 0.0, 0.0],
                    speed: 1.6,
                });
                o.group = "Trampas y Móviles".into();
                to_add_obj.push(o);
            }
            PrefabKind::Portico => {
                let mat = 11.min(mat_len - 1);
                let gold = 9.min(mat_len - 1);
                let mut arch = SceneObject::new(
                    self.unique_name("Arco"),
                    "arch",
                    [ox, oy + 2.6, oz],
                    [6.8, 5.2, 1.3],
                );
                arch.material = Some(mat);
                arch.group = "Arquitectura".into();
                let mut key = SceneObject::new(
                    self.unique_name("Clave"),
                    "box",
                    [ox, oy + 5.5, oz],
                    [1.0, 0.7, 1.5],
                );
                key.material = Some(gold);
                key.collider = false;
                key.group = "Arquitectura".into();
                to_add_obj.extend([arch, key]);
            }
            PrefabKind::Tower => {
                let stone = 3.min(mat_len - 1);
                let roof_mat = 4.min(mat_len - 1);
                let mut base = SceneObject::new(
                    self.unique_name("Torre"),
                    "column",
                    [ox, oy + 2.8, oz],
                    [2.4, 5.6, 2.4],
                );
                base.material = Some(stone);
                base.group = "Arquitectura".into();
                let mut roof = SceneObject::new(
                    self.unique_name("Techo"),
                    "cone",
                    [ox, oy + 6.9, oz],
                    [3.0, 2.8, 3.0],
                );
                roof.material = Some(roof_mat);
                roof.collider = false;
                roof.group = "Arquitectura".into();
                to_add_obj.extend([base, roof]);
            }
            PrefabKind::BouncePad => {
                let mut o = SceneObject::new(
                    self.unique_name("Trampolin"),
                    "box",
                    [ox, oy + 0.2, oz],
                    [2.4, 0.4, 2.4],
                );
                o.material = Some(9.min(mat_len - 1));
                o.surface = 5;
                o.surface_param = 12;
                o.group = "Trampas y Móviles".into();
                to_add_obj.push(o);
            }
            PrefabKind::EmberTrap => {
                let mut o = SceneObject::new(
                    self.unique_name("Brasas"),
                    "box",
                    [ox, oy + 0.1, oz],
                    [2.4, 0.2, 2.4],
                );
                o.material = Some(10.min(mat_len - 1));
                o.surface = 4;
                o.surface_param = 25;
                o.group = "Trampas y Móviles".into();
                to_add_obj.push(o);
            }
            PrefabKind::Ramp => {
                let mut o = SceneObject::new(
                    self.unique_name("Rampa"),
                    "ramp",
                    [ox, oy + 0.75, oz],
                    [4.0, 1.5, 4.5],
                );
                o.material = Some(11.min(mat_len - 1));
                o.group = "Terreno".into();
                to_add_obj.push(o);
            }
            PrefabKind::Staircase => {
                let mat = 11.min(mat_len - 1);
                let mut s = SceneObject::new(
                    self.unique_name("Escalera"),
                    "stairs",
                    [ox, oy + 1.2, oz],
                    [3.2, 2.4, 4.8],
                );
                s.material = Some(mat);
                s.group = "Arquitectura".into();
                let mut rl = SceneObject::new(
                    self.unique_name("BarandaIzq"),
                    "box",
                    [ox - 1.5, oy + 1.8, oz],
                    [0.25, 1.0, 4.8],
                );
                rl.material = Some(3.min(mat_len - 1));
                rl.collider = false;
                rl.group = "Arquitectura".into();
                let mut rr = rl.clone();
                rr.name = self.unique_name("BarandaDer");
                rr.center[0] = ox + 1.5;
                to_add_obj.extend([s, rl, rr]);
            }
            PrefabKind::Bridge => {
                let stone = 3.min(mat_len - 1);
                let wood = 6.min(mat_len - 1);
                let mut deck = SceneObject::new(
                    self.unique_name("Puente"),
                    "box",
                    [ox, oy + 0.4, oz],
                    [3.4, 0.5, 9.0],
                );
                deck.material = Some(wood);
                deck.group = "Arquitectura".into();
                let mut p1 = SceneObject::new(
                    self.unique_name("PilarPuenteA"),
                    "column",
                    [ox, oy - 1.8, oz - 3.2],
                    [1.2, 4.0, 1.2],
                );
                p1.material = Some(stone);
                p1.group = "Arquitectura".into();
                let mut p2 = p1.clone();
                p2.name = self.unique_name("PilarPuenteB");
                p2.center[2] = oz + 3.2;
                to_add_obj.extend([deck, p1, p2]);
            }
            PrefabKind::CoinRow => {
                for k in 0..5usize {
                    let base_name = self.unique_entity_name("Moneda");
                    to_add_ent.push(GameplayEntity {
                        name: format!("{base_name}_{k}"),
                        kind: "coin".into(),
                        position: [ox, oy + 1.2, oz - (k as f64) * 1.8],
                        radius: 0.85,
                        target: [ox, oy + 1.2, oz],
                    });
                }
            }
            PrefabKind::Portal => {
                to_add_ent.push(GameplayEntity {
                    name: self.unique_entity_name("Portal"),
                    kind: "teleporter".into(),
                    position: [ox, oy + 1.2, oz],
                    radius: 1.0,
                    target: [ox, oy + 1.2, oz - 8.0],
                });
            }
        }
        let mut created_objs = Vec::with_capacity(to_add_obj.len());
        for obj in to_add_obj {
            created_objs.push(self.objects.len());
            self.objects.push(obj);
        }
        let mut created_ents = Vec::with_capacity(to_add_ent.len());
        for ent in to_add_ent {
            created_ents.push(self.entities.len());
            self.entities.push(ent);
        }
        (created_objs, created_ents)
    }

    pub fn mover_count(&self) -> usize {
        self.objects.iter().filter(|o| o.mover.is_some()).count()
    }

    pub fn collider_count(&self) -> usize {
        self.objects.iter().filter(|o| o.collider).count()
    }

    pub fn decoration_count(&self) -> usize {
        self.objects.iter().filter(|o| !o.collider).count()
    }

    pub fn is_referenced_by_graph(&self, name: &str) -> bool {
        self.nodes.iter().any(|n| n.target == name)
    }

    pub fn budget(&self) -> SceneBudget {
        use std::collections::BTreeMap;
        let mut kind_map: BTreeMap<String, usize> = BTreeMap::new();
        let mut group_map: BTreeMap<String, usize> = BTreeMap::new();
        for o in &self.objects {
            *kind_map.entry(primitive_label(&o.kind).to_string()).or_default() += 1;
            let g = if o.group.is_empty() {
                "Sin grupo".to_string()
            } else {
                o.group.clone()
            };
            *group_map.entry(g).or_default() += 1;
        }
        let mut by_kind: Vec<(String, usize)> = kind_map.into_iter().collect();
        by_kind.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
        let mut by_group: Vec<(String, usize)> = group_map.into_iter().collect();
        by_group.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
        SceneBudget { by_kind, by_group }
    }

    pub fn connect(&mut self, from: usize, to: Option<usize>) -> Result<(), String> {
        if from >= self.nodes.len() {
            return Err("nodo de origen inexistente".into());
        }
        let mut trial = self.nodes.clone();
        trial[from].next_node = to;
        let names: HashSet<&str> = self.objects.iter().map(|o| o.name.as_str()).collect();
        self.validate_nodes(&trial, &names)?;
        self.nodes = trial;
        Ok(())
    }

    pub fn run_from_zero(&mut self) -> Result<usize, String> {
        self.validate()?;
        if self.nodes.is_empty() {
            return Ok(0);
        }
        let mut next_objects = self.objects.clone();
        let mut executed = 0usize;
        let mut cur = Some(0);
        while let Some(idx) = cur {
            let node = &self.nodes[idx];
            if let Some(obj) = next_objects.iter_mut().find(|o| o.name == node.target) {
                match node.operation.as_str() {
                    "move" => {
                        obj.center = [
                            obj.center[0] + node.value[0],
                            obj.center[1] + node.value[1],
                            obj.center[2] + node.value[2],
                        ];
                    }
                    "rotate" => {
                        obj.rotation = [
                            obj.rotation[0] + node.value[0],
                            obj.rotation[1] + node.value[1],
                            obj.rotation[2] + node.value[2],
                        ];
                    }
                    _ => {
                        obj.size = node.value;
                        if obj.kind == "column" || obj.kind == "cone" {
                            obj.size[2] = obj.size[0];
                        }
                    }
                }
                obj.validate()?;
            }
            executed += 1;
            cur = node.next_node;
        }
        self.objects = next_objects;
        Ok(executed)
    }
}

#[derive(Clone, Debug)]
pub struct SceneBudget {
    pub by_kind: Vec<(String, usize)>,
    pub by_group: Vec<(String, usize)>,
}

#[derive(Clone, Debug, Default)]
pub struct SceneStats {
    pub walkable_area_m2: f64,
    pub min_y: f64,
    pub max_y: f64,
    pub spawn_goal_dist: f64,
    pub coin_count: usize,
    pub checkpoint_count: usize,
    pub portal_count: usize,
}

#[derive(Clone)]
pub struct HistoryEntry {
    pub label: String,
    pub doc: SceneDocument,
}

/// Pila transaccional de *Undo / Redo* con etiquetas navegables.
#[derive(Default)]
pub struct History {
    past: Vec<HistoryEntry>,
    future: Vec<HistoryEntry>,
}

impl History {
    pub fn snapshot(&mut self, label: impl Into<String>, doc: &SceneDocument) {
        if self.past.last().is_some_and(|last| last.doc == *doc) {
            return;
        }
        self.past.push(HistoryEntry {
            label: label.into(),
            doc: doc.clone(),
        });
        if self.past.len() > MAX_HISTORY {
            self.past.remove(0);
        }
        self.future.clear();
    }

    pub fn undo(&mut self, current: &SceneDocument) -> Option<SceneDocument> {
        let prev = self.past.pop()?;
        self.future.push(HistoryEntry {
            label: prev.label,
            doc: current.clone(),
        });
        Some(prev.doc)
    }

    pub fn redo(&mut self, current: &SceneDocument) -> Option<SceneDocument> {
        let next = self.future.pop()?;
        self.past.push(HistoryEntry {
            label: next.label,
            doc: current.clone(),
        });
        Some(next.doc)
    }

    pub fn past_labels(&self) -> Vec<&str> {
        self.past.iter().map(|e| e.label.as_str()).collect()
    }

    pub fn future_labels(&self) -> Vec<&str> {
        self.future.iter().map(|e| e.label.as_str()).collect()
    }

    pub fn jump_to_past(&mut self, idx: usize, current: &SceneDocument) -> Option<SceneDocument> {
        if idx >= self.past.len() {
            return None;
        }
        let mut doc = current.clone();
        while self.past.len() > idx {
            doc = self.undo(&doc)?;
        }
        Some(doc)
    }

    pub fn jump_to_future(&mut self, idx: usize, current: &SceneDocument) -> Option<SceneDocument> {
        if idx >= self.future.len() {
            return None;
        }
        let steps = self.future.len() - idx;
        let mut doc = current.clone();
        for _ in 0..steps {
            doc = self.redo(&doc)?;
        }
        Some(doc)
    }

    pub fn can_undo(&self) -> bool {
        !self.past.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.future.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn example_roundtrip_and_run() {
        let mut doc = SceneDocument::example();
        doc.validate().unwrap();
        let json = serde_json::to_string(&doc).unwrap();
        let back: SceneDocument = serde_json::from_str(&json).unwrap();
        assert_eq!(doc, back);
        let ran = doc.run_from_zero().unwrap();
        assert_eq!(ran, 2);
        let pillar = doc.objects.iter().find(|o| o.name == "Pilar").unwrap();
        assert_eq!(pillar.center, [0.0, 1.5, 0.0]);
        assert_eq!(pillar.size, [1.0, 3.0, 1.0]);
    }

    #[test]
    fn showcase_v3_has_new_primitives_entities_and_validates() {
        let mut doc = SceneDocument::showcase();
        doc.validate().unwrap();
        assert!(doc.objects.iter().any(|o| o.kind == "arch"));
        assert!(doc.objects.iter().any(|o| o.kind == "stairs"));
        assert!(doc.objects.iter().any(|o| o.kind == "torus"));
        assert!(doc.entities.len() >= 7);
        let json = serde_json::to_string(&doc).unwrap();
        let back: SceneDocument = serde_json::from_str(&json).unwrap();
        assert_eq!(doc, back);
        let ran = doc.run_from_zero().unwrap();
        assert_eq!(ran, 2);
    }

    #[test]
    fn v1_minimal_json_loads_with_defaults() {
        let raw = r#"{
            "version": 1,
            "objects": [{"name": "A", "kind": "box", "center": [0,0,0], "size": [2,1,2]}],
            "nodes": []
        }"#;
        let doc: SceneDocument = serde_json::from_str(raw).unwrap();
        doc.validate().unwrap();
        assert_eq!(doc.materials.len(), 12);
        assert!(doc.objects[0].collider);
        assert_eq!(doc.objects[0].group, "");
        assert!(doc.entities.is_empty());
        assert_eq!(doc.environment, EnvironmentConfig::default());
    }

    #[test]
    fn arrays_and_mirror_create_valid_copies() {
        let mut doc = SceneDocument::example();
        let lin = doc.linear_array(&[0], 2, [0.0, 0.0, -5.0]);
        assert_eq!(lin.len(), 2);
        let rad = doc.radial_array(1, 4, 3.0);
        assert_eq!(rad.len(), 4);
        let mir = doc.mirror_objects(&[1], 0);
        assert_eq!(mir.len(), 1);
        assert_eq!(doc.objects[mir[0]].center[0], -1.0);
        doc.validate().unwrap();
    }

    #[test]
    fn diagnostics_flags_missing_coins_and_floating_spawn() {
        let mut doc = SceneDocument::example();
        doc.gameplay.spawn = [50.0, 10.0, 50.0];
        doc.gameplay.require_all_coins = true;
        let report = doc.diagnostics();
        assert!(report.iter().any(|w| w.contains("Inicio")));
        assert!(report.iter().any(|w| w.contains("monedas")));
    }

    #[test]
    fn rename_updates_graph_target() {
        let mut doc = SceneDocument::example();
        doc.rename_object(1, "ColumnaCentral".into()).unwrap();
        assert_eq!(doc.objects[1].name, "ColumnaCentral");
        assert!(doc.nodes.iter().all(|n| n.target == "ColumnaCentral"));
    }

    #[test]
    fn graph_cycle_is_rejected() {
        let mut doc = SceneDocument::example();
        let err = doc.connect(1, Some(0)).unwrap_err();
        assert!(err.contains("ciclo"));
    }

    #[test]
    fn non_collider_cannot_have_mover_or_surface() {
        let mut doc = SceneDocument::example();
        doc.objects[0].collider = false;
        doc.objects[0].surface = 4;
        assert!(doc.validate().is_err());
    }

    #[test]
    fn undo_redo_restores_state() {
        let mut hist = History::default();
        let mut doc = SceneDocument::example();
        hist.snapshot("Mover Base", &doc);
        doc.objects[0].center[0] = 5.0;
        let undone = hist.undo(&doc).unwrap();
        assert_eq!(undone.objects[0].center[0], 0.0);
        let redone = hist.redo(&undone).unwrap();
        assert_eq!(redone.objects[0].center[0], 5.0);
    }

    #[test]
    fn history_jump_restores_arbitrary_entry() {
        let mut hist = History::default();
        let mut doc = SceneDocument::example();
        hist.snapshot("Estado 0", &doc);
        doc.objects[0].center[0] = 2.0;
        hist.snapshot("Estado 1", &doc);
        doc.objects[0].center[0] = 5.0;
        hist.snapshot("Estado 2", &doc);
        doc.objects[0].center[0] = 9.0;

        let jumped = hist.jump_to_past(0, &doc).unwrap();
        assert_eq!(jumped.objects[0].center[0], 0.0);
        assert_eq!(hist.past_labels().len(), 0);
        assert_eq!(hist.future_labels().len(), 3);

        let forward = hist.jump_to_future(0, &jumped).unwrap();
        assert_eq!(forward.objects[0].center[0], 9.0);
        let budget = doc.budget();
        assert!(!budget.by_kind.is_empty());
        assert!(!budget.by_group.is_empty());
    }

    #[test]
    fn extrude_split_stats_and_autofix_work() {
        let mut doc = SceneDocument::example();
        let orig_count = doc.objects.len();
        let ext = doc.extrude_adjacent(0, 0, 1.0).unwrap();
        assert_eq!(doc.objects.len(), orig_count + 1);
        assert!(doc.objects[ext].center[0] > doc.objects[0].center[0]);

        let orig_w = doc.objects[0].size[0];
        let half_idx = doc.split_object(0, 0).unwrap();
        assert!((doc.objects[0].size[0] - orig_w * 0.5).abs() < 1e-6);
        assert!((doc.objects[half_idx].size[0] - orig_w * 0.5).abs() < 1e-6);
        doc.validate().unwrap();

        let st = doc.stats();
        assert!(st.walkable_area_m2 > 0.0);
        assert!(st.spawn_goal_dist > 0.0);

        // Introducir problemas y comprobar auto_fix
        doc.objects[0].material = Some(999);
        doc.gameplay.spawn = [500.0, 50.0, 500.0];
        let fixes = doc.auto_fix();
        assert!(fixes.len() >= 2);
        doc.validate().unwrap();

        doc.objects[0].rotation = [0.0, 45.0, 0.0];
        doc.align_rotation_to_first(&[0, 1]);
        assert_eq!(doc.objects[1].rotation[1], 45.0);
        doc.stack_along_axis(&[0, 1], 0);
        doc.arrange_circle(&[0, 1], 6.0, true);
        doc.validate().unwrap();
    }
}
