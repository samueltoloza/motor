//! Motor de scripting declarativo y reglas visuales (`EventTrigger -> ScriptAction`).
//! Incluye un parser de **ArcoScript** (sintaxis limpia tipo Python en español/inglés)
//! que se compila a `Vec<ScriptRule>` ejecutables en vivo dentro de `PlaytestState`.

use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum EventTrigger {
    OnLevelStart,
    OnEnterZone(String),
    OnSwitchPressed(String),
    OnKeyCollected(String),
    OnEnemyDefeated(String),
    OnCoinsReached(usize),
}

impl EventTrigger {
    pub fn summary(&self) -> String {
        match self {
            EventTrigger::OnLevelStart => "Al iniciar nivel".into(),
            EventTrigger::OnEnterZone(t) => format!("Al entrar en zona '{t}'"),
            EventTrigger::OnSwitchPressed(t) => format!("Al activar '{t}'"),
            EventTrigger::OnKeyCollected(t) => format!("Al recoger llave '{t}'"),
            EventTrigger::OnEnemyDefeated(t) => format!("Al derrotar '{t}'"),
            EventTrigger::OnCoinsReached(n) => format!("Al tener {n} moneda(s)"),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum ScriptAction {
    OpenDoor(String),
    CloseDoor(String),
    ShowDialogue {
        speaker: String,
        text: String,
        duration: f32,
    },
    DamagePlayer(i32),
    HealPlayer(i32),
    AddScore(i32),
    TeleportPlayer([f64; 3]),
    PlaySfx(String),
    WinLevel,
}

impl ScriptAction {
    pub fn summary(&self) -> String {
        match self {
            ScriptAction::OpenDoor(t) => format!("Abrir puerta '{t}'"),
            ScriptAction::CloseDoor(t) => format!("Cerrar puerta '{t}'"),
            ScriptAction::ShowDialogue { speaker, text, .. } => format!("Diálogo ({speaker}): {text}"),
            ScriptAction::DamagePlayer(d) => format!("Dañar jugador (-{d} HP)"),
            ScriptAction::HealPlayer(h) => format!("Curar jugador (+{h} HP)"),
            ScriptAction::AddScore(p) => format!("Sumar +{p} pts"),
            ScriptAction::TeleportPlayer(p) => format!("Teletransportar ({:.1}, {:.1}, {:.1})", p[0], p[1], p[2]),
            ScriptAction::PlaySfx(s) => format!("Sonido '{s}'"),
            ScriptAction::WinLevel => "Completar nivel (Victoria)".into(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct ScriptRule {
    pub name: String,
    pub trigger: EventTrigger,
    pub actions: Vec<ScriptAction>,
    pub once: bool,
    pub enabled: bool,
}

impl Default for ScriptRule {
    fn default() -> Self {
        Self {
            name: "Regla nueva".into(),
            trigger: EventTrigger::OnLevelStart,
            actions: vec![ScriptAction::ShowDialogue {
                speaker: "Guía".into(),
                text: "¡Buena suerte!".into(),
                duration: 4.0,
            }],
            once: true,
            enabled: true,
        }
    }
}

pub fn default_sample_script() -> String {
    r#"# ArcoScript v7.0 — Lógica de nivel tipo Python
# Eventos: on start: | on enter "tag": | on switch "tag": | on key "tag": | on defeat "tag": | on coins N:
# Acciones: abrir "tag" | cerrar "tag" | dialogo "Hablante" "Texto" | daño N | curar N | puntos N | teletransporte x y z | sonido "ruta" | ganar

on start:
  dialogo "Misión" "Explora el nivel, derrota enemigos (J) y llega a la meta."
  puntos 50

on coins 3:
  dialogo "Logro" "¡3 monedas recogidas! +100 puntos extra."
  puntos 100
"#
    .into()
}

fn extract_quoted(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut chars = s.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '"' {
            let mut buf = String::new();
            while let Some(&nc) = chars.peek() {
                chars.next();
                if nc == '"' {
                    break;
                }
                buf.push(nc);
            }
            out.push(buf);
        }
    }
    out
}

pub fn parse_level_script(src: &str) -> Result<Vec<ScriptRule>, String> {
    let mut rules: Vec<ScriptRule> = Vec::new();
    let mut current: Option<ScriptRule> = None;

    for (line_idx, raw) in src.lines().enumerate() {
        let lineno = line_idx + 1;
        let trimmed = raw.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let is_indented = raw.starts_with(' ') || raw.starts_with('\t');
        if !is_indented && trimmed.to_ascii_lowercase().starts_with("on ") && trimmed.ends_with(':') {
            if let Some(r) = current.take() {
                if !r.actions.is_empty() {
                    rules.push(r);
                }
            }
            let head = trimmed[3..trimmed.len() - 1].trim();
            let low = head.to_ascii_lowercase();
            let qs = extract_quoted(head);
            let trigger = if low == "start" {
                EventTrigger::OnLevelStart
            } else if low.starts_with("enter") {
                EventTrigger::OnEnterZone(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'on enter'"))?,
                )
            } else if low.starts_with("switch") {
                EventTrigger::OnSwitchPressed(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'on switch'"))?,
                )
            } else if low.starts_with("key") {
                EventTrigger::OnKeyCollected(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'on key'"))?,
                )
            } else if low.starts_with("defeat") {
                EventTrigger::OnEnemyDefeated(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'on defeat'"))?,
                )
            } else if low.starts_with("coins") {
                let n = head
                    .split_whitespace()
                    .nth(1)
                    .and_then(|v| v.parse::<usize>().ok())
                    .ok_or_else(|| format!("línea {lineno}: número inválido en 'on coins'"))?;
                EventTrigger::OnCoinsReached(n)
            } else {
                return Err(format!("línea {lineno}: evento desconocido '{head}'"));
            };
            current = Some(ScriptRule {
                name: format!("Script L{lineno}"),
                trigger,
                actions: Vec::new(),
                once: true,
                enabled: true,
            });
        } else {
            let Some(ref mut rule) = current else {
                return Err(format!("línea {lineno}: acción fuera de bloque 'on ...:'"));
            };
            let low = trimmed.to_ascii_lowercase();
            let qs = extract_quoted(trimmed);
            let act = if low.starts_with("abrir") || low.starts_with("open") {
                ScriptAction::OpenDoor(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'abrir'"))?,
                )
            } else if low.starts_with("cerrar") || low.starts_with("close") {
                ScriptAction::CloseDoor(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"tag\" en 'cerrar'"))?,
                )
            } else if low.starts_with("dialogo") || low.starts_with("dialogue") {
                let speaker = qs.first().cloned().unwrap_or_else(|| "Sistema".into());
                let text = qs
                    .get(1)
                    .cloned()
                    .ok_or_else(|| format!("línea {lineno}: uso: dialogo \"Hablante\" \"Texto\""))?;
                ScriptAction::ShowDialogue {
                    speaker,
                    text,
                    duration: 4.5,
                }
            } else if low.starts_with("daño") || low.starts_with("dano") || low.starts_with("damage") {
                let n = trimmed
                    .split_whitespace()
                    .nth(1)
                    .and_then(|v| v.parse::<i32>().ok())
                    .ok_or_else(|| format!("línea {lineno}: número inválido en 'daño'"))?;
                ScriptAction::DamagePlayer(n.max(0))
            } else if low.starts_with("curar") || low.starts_with("heal") {
                let n = trimmed
                    .split_whitespace()
                    .nth(1)
                    .and_then(|v| v.parse::<i32>().ok())
                    .ok_or_else(|| format!("línea {lineno}: número inválido en 'curar'"))?;
                ScriptAction::HealPlayer(n.max(0))
            } else if low.starts_with("puntos") || low.starts_with("score") {
                let n = trimmed
                    .split_whitespace()
                    .nth(1)
                    .and_then(|v| v.parse::<i32>().ok())
                    .ok_or_else(|| format!("línea {lineno}: número inválido en 'puntos'"))?;
                ScriptAction::AddScore(n)
            } else if low.starts_with("teletransporte") || low.starts_with("tp") {
                let nums: Vec<f64> = trimmed
                    .split_whitespace()
                    .skip(1)
                    .filter_map(|v| v.parse::<f64>().ok())
                    .collect();
                if nums.len() != 3 {
                    return Err(format!("línea {lineno}: uso: teletransporte x y z"));
                }
                ScriptAction::TeleportPlayer([nums[0], nums[1], nums[2]])
            } else if low.starts_with("sonido") || low.starts_with("sfx") {
                ScriptAction::PlaySfx(
                    qs.first()
                        .cloned()
                        .ok_or_else(|| format!("línea {lineno}: falta \"ruta\" en 'sonido'"))?,
                )
            } else if low == "ganar" || low == "win" {
                ScriptAction::WinLevel
            } else {
                return Err(format!("línea {lineno}: acción desconocida '{trimmed}'"));
            };
            rule.actions.push(act);
        }
    }
    if let Some(r) = current {
        if !r.actions.is_empty() {
            rules.push(r);
        }
    }
    Ok(rules)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_sample_script_and_complex_events() {
        let src = r#"
on start:
  dialogo "Guía" "Hola"
  puntos 25
on enter "trampa":
  daño 15
on key "oro":
  abrir "puerta_1"
  ganar
"#;
        let rules = parse_level_script(src).expect("parse ok");
        assert_eq!(rules.len(), 3);
        assert_eq!(rules[0].actions.len(), 2);
        assert_eq!(rules[1].trigger, EventTrigger::OnEnterZone("trampa".into()));
        assert_eq!(rules[2].actions[1], ScriptAction::WinLevel);
        assert!(parse_level_script("puntos 10").is_err());
        assert!(parse_level_script(&default_sample_script()).is_ok());
    }
}
