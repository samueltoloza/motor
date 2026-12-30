//! Evaluador de Calidad de Nivel (`analyzer`) para `arco-editor` v3.5:
//! calcula nota `S / A / B / C / D` en Jugabilidad, Ritmo, Variedad y Rendimiento,
//! ofreciendo consejos accionables en español.

use crate::scene::SceneDocument;
use crate::tools::validate_reachability;
use std::collections::HashSet;

#[derive(Clone, Debug)]
pub struct LevelScoreReport {
    pub total_score: u32,
    pub grade: &'static str,
    pub playability: u32,
    pub pacing: u32,
    pub variety: u32,
    pub performance: u32,
    pub tips: Vec<String>,
}

pub fn evaluate_level(doc: &SceneDocument, tri_count: usize, light_count: usize) -> LevelScoreReport {
    let mut tips = Vec::new();
    let rep = validate_reachability(doc);
    let total_col = rep.reachable_indices.len() + rep.unreachable_indices.len();
    let reach_ratio = if total_col > 0 {
        (rep.reachable_indices.len() as f32) / (total_col as f32)
    } else {
        0.0
    };

    let mut playability = (reach_ratio * 70.0).round() as u32;
    if rep.goal_reachable {
        playability += 30;
    } else {
        tips.push("La Meta no parece alcanzable por salto desde Inicio (usa 'Validar BFS' o añade puentes/trampolines).".into());
    }
    if !rep.unreachable_indices.is_empty() {
        tips.push(format!("Hay {} plataforma(s) inalcanzables por salto.", rep.unreachable_indices.len()));
    }
    playability = playability.min(100);

    let st = doc.stats();
    let movers = doc.mover_count();
    let mut pacing = 20u32;
    pacing += (st.coin_count.min(6) as u32) * 8;
    pacing += if st.checkpoint_count > 0 { 16 } else { 0 };
    pacing += if st.portal_count > 0 { 10 } else { 0 };
    pacing += if movers > 0 { 14 } else { 0 };
    pacing = pacing.min(100);
    if st.coin_count == 0 {
        tips.push("Añade monedas o coleccionables para guiar el recorrido visual.".into());
    }
    if st.checkpoint_count == 0 && st.spawn_goal_dist > 18.0 {
        tips.push("El nivel es largo y no tiene Checkpoints intermedios.".into());
    }

    let mut used_mats = HashSet::new();
    let mut used_kinds = HashSet::new();
    let mut used_surfs = HashSet::new();
    for o in &doc.objects {
        used_mats.insert(o.effective_material());
        used_kinds.insert(o.kind.as_str());
        if o.collider {
            used_surfs.insert(o.surface);
        }
    }
    let mut variety = 0u32;
    variety += (used_mats.len().min(6) as u32) * 8;
    variety += (used_kinds.len().min(5) as u32) * 7;
    variety += (used_surfs.len().min(3) as u32) * 6;
    variety = variety.min(100);
    if used_mats.len() < 3 {
        tips.push("Usa al menos 3 materiales distintos o aplica un tema en 'Materiales'.".into());
    }
    if used_kinds.len() < 3 {
        tips.push("Combina primitivas (arcos, columnas, rampas, escaleras) para enriquecer la silueta.".into());
    }

    let mut performance = 100u32;
    if tri_count > 25_000 {
        performance = performance.saturating_sub(20);
        tips.push("El conteo de triángulos es elevado; agrupa o simplifica mallas lejanas.".into());
    }
    if doc.objects.len() > 250 {
        performance = performance.saturating_sub(15);
    }
    if light_count > 8 {
        performance = performance.saturating_sub(10);
    }

    let total_score = (playability * 35 + pacing * 25 + variety * 20 + performance * 20) / 100;
    let grade = match total_score {
        90..=100 => "S",
        78..=89 => "A",
        64..=77 => "B",
        48..=63 => "C",
        _ => "D",
    };
    if tips.is_empty() {
        tips.push("¡Excelente balance de jugabilidad, ritmo y rendimiento!".into());
    }

    LevelScoreReport {
        total_score,
        grade,
        playability,
        pacing,
        variety,
        performance,
        tips,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn showcase_level_scores_cleanly() {
        let doc = SceneDocument::showcase();
        let rep = evaluate_level(&doc, 6000, 4);
        assert!(rep.total_score >= 50);
        assert!(!rep.tips.is_empty());
    }
}
