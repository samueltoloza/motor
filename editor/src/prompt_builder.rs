//! Asistente Local por Comandos / Recetas (`prompt_builder`) para `arco-editor` v3.5.
//! Interpreta órdenes en español natural (sin internet ni APIs externas) para
//! construir estructuras, cambiar atmósferas/shaders, iluminar y ejecutar scripts.

#[derive(Clone, Debug, PartialEq)]
pub enum PromptCommand {
    CreateTower(usize),
    CreateBridge(f64),
    CreateCoinRow(usize),
    CreateForest(usize),
    SetMood(&'static str),
    SetShading(u8),
    SetWeather(u8),
    SetWater(Option<f32>),
    GenerateWorld(&'static str),
    AutoLight,
    AutoBiomes,
    SpawnPhysics(bool),
    Explode,
    AutoFix,
    OrbitCamera,
    ClearLogs,
    Help,
    Unknown(String),
}

pub const QUICK_RECIPES: &[(&str, &str)] = &[
    ("Isla + Puente + Monedas", "puente 12\n5 monedas\nbosque 10\niluminar"),
    ("Noche de Lluvia + Luces", "tormenta\niluminar\nagua -0.2"),
    ("Escena Synthwave 80s", "ciudad\nsynthwave\niluminar"),
    ("Estación Espacial", "espacio\nluces\norbita"),
    ("Bahía Pirata con Agua", "pirata\nagua 0.2\natardecer"),
    ("Arena Física + Dominós", "dominos\ncajas"),
];

fn normalize_es(s: &str) -> String {
    s.trim()
        .to_lowercase()
        .replace('á', "a")
        .replace('é', "e")
        .replace('í', "i")
        .replace('ó', "o")
        .replace('ú', "u")
        .replace('ñ', "n")
}

fn first_number(s: &str) -> Option<f64> {
    s.split(|c: char| !c.is_ascii_digit() && c != '.' && c != '-')
        .find(|tok| !tok.is_empty() && *tok != "-" && *tok != ".")
        .and_then(|tok| tok.parse::<f64>().ok())
}

pub fn parse_prompt_line(raw: &str) -> PromptCommand {
    let s = normalize_es(raw);
    if s.is_empty() {
        return PromptCommand::Help;
    }
    if s.contains("ayuda") || s == "help" {
        return PromptCommand::Help;
    }
    if s.contains("limpiar") && s.contains("consola") {
        return PromptCommand::ClearLogs;
    }
    if s.contains("torre") {
        return PromptCommand::CreateTower(first_number(&s).unwrap_or(5.0).round().clamp(2.0, 12.0) as usize);
    }
    if s.contains("puente") {
        return PromptCommand::CreateBridge(first_number(&s).unwrap_or(10.0).clamp(4.0, 28.0));
    }
    if s.contains("moneda") {
        return PromptCommand::CreateCoinRow(first_number(&s).unwrap_or(5.0).round().clamp(1.0, 20.0) as usize);
    }
    if s.contains("bosque") || s.contains("arbol") {
        return PromptCommand::CreateForest(first_number(&s).unwrap_or(12.0).round().clamp(2.0, 40.0) as usize);
    }
    if s.contains("pirata") || s.contains("barco") {
        return PromptCommand::GenerateWorld("pirate_cove");
    }
    if s.contains("espacio") || s.contains("estacion") || s.contains("orbital") {
        return PromptCommand::GenerateWorld("space_station");
    }
    if s.contains("piramide") || s.contains("egipto") {
        return PromptCommand::GenerateWorld("pyramid");
    }
    if s.contains("ciudad") {
        return PromptCommand::GenerateWorld("cyber_city");
    }
    if s.contains("mazmorra") || s.contains("calabozo") {
        return PromptCommand::GenerateWorld("dungeon");
    }
    if s.contains("pagoda") {
        return PromptCommand::GenerateWorld("pagoda");
    }
    if s.contains("fortaleza") {
        return PromptCommand::GenerateWorld("volcano_fort");
    }
    if s.contains("helada") || s.contains("glaciar") {
        return PromptCommand::GenerateWorld("ice_citadel");
    }
    if s.contains("circuito") || s.contains("pista") {
        return PromptCommand::GenerateWorld("racing_circuit");
    }
    if s.contains("tormenta") {
        return PromptCommand::SetMood("storm");
    }
    if s.contains("volcan") || s.contains("infierno") {
        return PromptCommand::SetMood("volcano");
    }
    if s.contains("artico") {
        return PromptCommand::SetMood("arctic");
    }
    if s.contains("anime") {
        return PromptCommand::SetMood("anime");
    }
    if s.contains("valle") || s.contains("dia") || s.contains("atardecer") {
        return PromptCommand::SetMood("valley");
    }
    if s.contains("ciber") || s.contains("noche") {
        return PromptCommand::SetMood("cyber");
    }
    if s.contains("synth") {
        return PromptCommand::SetShading(12);
    }
    if s.contains("nocturna") || s.contains("nvg") {
        return PromptCommand::SetShading(13);
    }
    if s.contains("toon") || s.contains("cel") {
        return PromptCommand::SetShading(5);
    }
    if s.contains("arcilla") {
        return PromptCommand::SetShading(6);
    }
    if s.contains("holo") {
        return PromptCommand::SetShading(7);
    }
    if s.contains("cad") {
        return PromptCommand::SetShading(8);
    }
    if s.contains("calor") {
        return PromptCommand::SetShading(9);
    }
    if s.contains("plano") {
        return PromptCommand::SetShading(10);
    }
    if s.contains("cromo") || s.contains("oro") {
        return PromptCommand::SetShading(11);
    }
    if s.contains("pbr") {
        return PromptCommand::SetShading(0);
    }
    if s.contains("lluvia") {
        return PromptCommand::SetWeather(1);
    }
    if s.contains("nieve") {
        return PromptCommand::SetWeather(2);
    }
    if s.contains("brasa") {
        return PromptCommand::SetWeather(3);
    }
    if s.contains("luciernaga") {
        return PromptCommand::SetWeather(4);
    }
    if s.contains("despejado") {
        return PromptCommand::SetWeather(0);
    }
    if s.contains("sin agua") {
        return PromptCommand::SetWater(None);
    }
    if s.contains("agua") {
        return PromptCommand::SetWater(Some(first_number(&s).unwrap_or(-0.2) as f32));
    }
    if s.contains("ilumin") || s.contains("luz") || s.contains("luces") {
        return PromptCommand::AutoLight;
    }
    if s.contains("bioma") {
        return PromptCommand::AutoBiomes;
    }
    if s.contains("domino") {
        return PromptCommand::SpawnPhysics(true);
    }
    if s.contains("caja") || s.contains("fisica") {
        return PromptCommand::SpawnPhysics(false);
    }
    if s.contains("explo") || s.contains("boom") {
        return PromptCommand::Explode;
    }
    if s.contains("arregl") || s.contains("correg") || s.contains("fix") {
        return PromptCommand::AutoFix;
    }
    if s.contains("orbita") || s.contains("cine") {
        return PromptCommand::OrbitCamera;
    }
    PromptCommand::Unknown(raw.trim().to_string())
}

pub fn parse_prompt_script(script: &str) -> Vec<PromptCommand> {
    script
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(parse_prompt_line)
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_spanish_natural_commands() {
        assert_eq!(parse_prompt_line("crear torre 6"), PromptCommand::CreateTower(6));
        assert_eq!(parse_prompt_line("puente de 14 m"), PromptCommand::CreateBridge(14.0));
        assert_eq!(parse_prompt_line("poner 8 monedas"), PromptCommand::CreateCoinRow(8));
        assert_eq!(parse_prompt_line("lluvia"), PromptCommand::SetWeather(1));
        assert_eq!(parse_prompt_line("pirámide"), PromptCommand::GenerateWorld("pyramid"));
        assert_eq!(parse_prompt_line("synthwave"), PromptCommand::SetShading(12));
    }

    #[test]
    fn parses_multiline_script_ignoring_comments() {
        let cmds = parse_prompt_script("# comentario\nciudad\n\nauto iluminar\norbita");
        assert_eq!(cmds.len(), 3);
        assert_eq!(cmds[0], PromptCommand::GenerateWorld("cyber_city"));
        assert_eq!(cmds[1], PromptCommand::AutoLight);
        assert_eq!(cmds[2], PromptCommand::OrbitCamera);
    }
}
