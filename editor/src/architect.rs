//! Arquitecto Paramétrico v2.5 (`architect`): 4 generadores de grandes estructuras
//! con un clic (Acueducto con arcos, Cúpula/Domo, Túnel abovedado y Torre espiral).

use crate::scene::{SceneDocument, SceneObject};

pub fn generate_aqueduct_bridge(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    spans: usize,
    height: f64,
) -> usize {
    let n = spans.clamp(2, 8);
    let h = height.clamp(3.0, 14.0);
    let span_len = 5.4;
    let total_len = span_len * n as f64;
    let start_z = origin[2] + total_len * 0.5;
    let mut created = 0usize;
    let mat_stone = Some(11.min(doc.materials.len().saturating_sub(1)));
    let mat_gran = Some(3.min(doc.materials.len().saturating_sub(1)));

    for i in 0..n {
        let zc = start_z - (i as f64 + 0.5) * span_len;
        let mut arch = SceneObject::new(
            doc.unique_name("AcueArco_"),
            "arch",
            [origin[0], origin[1] + h * 0.5, zc],
            [span_len, h, 3.6],
        );
        arch.rotation[1] = 90.0;
        arch.material = mat_stone;
        arch.group = "Acueducto".into();
        doc.objects.push(arch);
        created += 1;
    }
    let mut deck = SceneObject::new(
        doc.unique_name("AcueTablero_"),
        "box",
        [origin[0], origin[1] + h + 0.35, origin[2]],
        [4.2, 0.7, total_len + 1.2],
    );
    deck.material = mat_gran;
    deck.group = "Acueducto".into();
    doc.objects.push(deck);
    created += 1;

    for sx in [-1.95, 1.95] {
        let mut rail = SceneObject::new(
            doc.unique_name("AcueParap_"),
            "box",
            [origin[0] + sx, origin[1] + h + 1.15, origin[2]],
            [0.32, 0.9, total_len + 1.2],
        );
        rail.material = mat_stone;
        rail.group = "Acueducto".into();
        doc.objects.push(rail);
        created += 1;
    }
    for end_s in [-1.0, 1.0] {
        let mut tower = SceneObject::new(
            doc.unique_name("AcueTorre_"),
            "box",
            [origin[0], origin[1] + h * 0.6 + 1.0, origin[2] + end_s * (total_len * 0.5 + 1.4)],
            [5.6, h * 1.2 + 2.0, 2.8],
        );
        tower.material = mat_gran;
        tower.group = "Acueducto".into();
        doc.objects.push(tower);
        created += 1;
    }
    created
}

pub fn generate_dome(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    radius: f64,
    rings: usize,
) -> usize {
    let r = radius.clamp(3.0, 14.0);
    let n_rings = rings.clamp(3, 6);
    let mat_light = Some(11.min(doc.materials.len().saturating_sub(1)));
    let mat_gold = Some(9.min(doc.materials.len().saturating_sub(1)));
    let mut created = 0usize;

    let mut base = SceneObject::new(
        doc.unique_name("DomoSuelo_"),
        "column",
        [origin[0], origin[1] - 0.3, origin[2]],
        [r * 2.2, 0.6, r * 2.2],
    );
    base.material = Some(3.min(doc.materials.len().saturating_sub(1)));
    base.group = "Domo".into();
    doc.objects.push(base);
    created += 1;

    for ring in 0..n_rings {
        let t = (ring as f64) / (n_rings as f64);
        let lat = t * std::f64::consts::FRAC_PI_2 * 0.85;
        let ring_r = r * lat.cos();
        let y = origin[1] + r * 0.85 * lat.sin() + 0.5;
        let segs = if ring == 0 { 10 } else { (12 - ring).max(6) };
        let seg_w = (std::f64::consts::TAU * ring_r / segs as f64) * 1.05;
        for s in 0..segs {
            // Dejar portal frontal abierto en el anillo inferior
            let ang = std::f64::consts::TAU * (s as f64) / (segs as f64);
            if ring == 0 && (ang - std::f64::consts::FRAC_PI_2).abs() < 0.45 {
                continue;
            }
            let x = origin[0] + ring_r * ang.cos();
            let z = origin[2] + ring_r * ang.sin();
            let mut b = SceneObject::new(
                doc.unique_name("DomoP_"),
                "box",
                [x, y, z],
                [seg_w.max(0.8), (r / n_rings as f64).max(0.65), 0.7],
            );
            b.rotation[1] = 90.0 - ang.to_degrees();
            b.material = if ring == n_rings - 1 { mat_gold } else { mat_light };
            b.group = "Domo".into();
            doc.objects.push(b);
            created += 1;
        }
    }
    let mut cap = SceneObject::new(
        doc.unique_name("DomoCupula_"),
        "sphere",
        [origin[0], origin[1] + r * 0.88, origin[2]],
        [2.2, 1.4, 2.2],
    );
    cap.material = mat_gold;
    cap.collider = false;
    cap.group = "Domo".into();
    doc.objects.push(cap);
    created + 1
}

pub fn generate_vaulted_tunnel(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    segments: usize,
    width: f64,
) -> usize {
    let n = segments.clamp(3, 12);
    let w = width.clamp(3.2, 8.0);
    let seg_len = 2.6;
    let total_len = seg_len * n as f64;
    let mut created = 0usize;

    let mut floor = SceneObject::new(
        doc.unique_name("TunelSuelo_"),
        "box",
        [origin[0], origin[1] - 0.3, origin[2]],
        [w + 0.8, 0.6, total_len],
    );
    floor.material = Some(3.min(doc.materials.len().saturating_sub(1)));
    floor.group = "Tunel".into();
    doc.objects.push(floor);
    created += 1;

    for i in 0..n {
        let z = origin[2] + total_len * 0.5 - (i as f64 + 0.5) * seg_len;
        let mut rib = SceneObject::new(
            doc.unique_name("TunelArco_"),
            "arch",
            [origin[0], origin[1] + w * 0.45, z],
            [w + 0.6, w * 0.9, seg_len * 0.85],
        );
        rib.material = Some(if i % 2 == 0 { 11 } else { 3 }.min(doc.materials.len().saturating_sub(1)));
        rib.group = "Tunel".into();
        doc.objects.push(rib);
        created += 1;
    }
    created
}

pub fn generate_spiral_tower(
    doc: &mut SceneDocument,
    origin: [f64; 3],
    floors: usize,
    radius: f64,
) -> usize {
    let n = floors.clamp(3, 10);
    let r = radius.clamp(2.8, 8.0);
    let h_floor = 2.6;
    let total_h = h_floor * n as f64;
    let mut created = 0usize;

    let mut core = SceneObject::new(
        doc.unique_name("TorreEje_"),
        "column",
        [origin[0], origin[1] + total_h * 0.5, origin[2]],
        [r * 0.9, total_h, r * 0.9],
    );
    core.material = Some(3.min(doc.materials.len().saturating_sub(1)));
    core.group = "TorreEspiral".into();
    doc.objects.push(core);
    created += 1;

    let steps = n * 5;
    for i in 0..steps {
        let t = (i as f64) / (steps as f64);
        let ang = t * std::f64::consts::TAU * (n as f64 * 0.45);
        let y = origin[1] + t * total_h + 0.3;
        let x = origin[0] + (r * 0.85) * ang.cos();
        let z = origin[2] + (r * 0.85) * ang.sin();
        let mut step = SceneObject::new(
            doc.unique_name("TorrePeld_"),
            "box",
            [x, y, z],
            [2.4, 0.36, 1.35],
        );
        step.rotation[1] = -ang.to_degrees();
        step.material = Some(11.min(doc.materials.len().saturating_sub(1)));
        step.group = "TorreEspiral".into();
        doc.objects.push(step);
        created += 1;

        if i % 5 == 4 {
            let mut balc = SceneObject::new(
                doc.unique_name("TorreBalcon_"),
                "box",
                [origin[0] + (r * 1.15) * ang.cos(), y + 0.05, origin[2] + (r * 1.15) * ang.sin()],
                [2.8, 0.42, 2.8],
            );
            balc.material = Some(9.min(doc.materials.len().saturating_sub(1)));
            balc.group = "TorreEspiral".into();
            doc.objects.push(balc);
            created += 1;
        }
    }

    let mut spire = SceneObject::new(
        doc.unique_name("TorreChapitel_"),
        "cone",
        [origin[0], origin[1] + total_h + 2.2, origin[2]],
        [r * 1.2, 4.4, r * 1.2],
    );
    spire.collider = false;
    spire.material = Some(4.min(doc.materials.len().saturating_sub(1)));
    spire.group = "TorreEspiral".into();
    doc.objects.push(spire);
    created + 1
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_four_architect_generators_validate() {
        let mut doc = SceneDocument::example();
        assert!(generate_aqueduct_bridge(&mut doc, [0.0, 0.0, 0.0], 4, 6.0) >= 6);
        assert!(generate_dome(&mut doc, [20.0, 0.0, 0.0], 6.0, 4) >= 12);
        assert!(generate_vaulted_tunnel(&mut doc, [-20.0, 0.0, 0.0], 5, 4.5) >= 6);
        assert!(generate_spiral_tower(&mut doc, [0.0, 0.0, -25.0], 4, 3.6) >= 18);
        assert!(doc.validate().is_ok());
    }
}
