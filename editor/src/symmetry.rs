//! Sistema de Simetría en Vivo (`symmetry`) para `arco-editor` v3.5:
//! espejado en `X`, `Z`, `XZ` y simetría radial `4×` respecto al origen `(0,0)`,
//! más guías visuales translúcidas en el viewport 3D.

use crate::mesh::LineVertex;
use crate::scene::SceneDocument;
use glam::Vec3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SymmetryMode {
    Off,
    MirrorX,
    MirrorZ,
    MirrorXZ,
    Radial4,
}

impl SymmetryMode {
    pub const ALL: &'static [SymmetryMode] = &[
        SymmetryMode::Off,
        SymmetryMode::MirrorX,
        SymmetryMode::MirrorZ,
        SymmetryMode::MirrorXZ,
        SymmetryMode::Radial4,
    ];

    pub fn label(self) -> &'static str {
        match self {
            SymmetryMode::Off => "Off",
            SymmetryMode::MirrorX => "X",
            SymmetryMode::MirrorZ => "Z",
            SymmetryMode::MirrorXZ => "XZ",
            SymmetryMode::Radial4 => "4×",
        }
    }
}

fn push_sym_line(lines: &mut Vec<LineVertex>, a: Vec3, b: Vec3, color: [f32; 4]) {
    lines.push(LineVertex { pos: a.to_array(), color });
    lines.push(LineVertex { pos: b.to_array(), color });
}

/// Crea clones simétricos de `source_indices` evitando duplicar piezas ya sobre el eje.
pub fn expand_with_symmetry(
    doc: &mut SceneDocument,
    source_indices: &[usize],
    mode: SymmetryMode,
) -> Vec<usize> {
    if mode == SymmetryMode::Off {
        return Vec::new();
    }
    let bases: Vec<_> = source_indices
        .iter()
        .filter_map(|&i| doc.objects.get(i).cloned())
        .collect();
    let mut created = Vec::new();

    for base in bases {
        let transforms: Vec<([f64; 3], [f64; 3], &str)> = match mode {
            SymmetryMode::Off => Vec::new(),
            SymmetryMode::MirrorX => {
                if base.center[0].abs() < 0.08 {
                    Vec::new()
                } else {
                    vec![(
                        [-base.center[0], base.center[1], base.center[2]],
                        [base.rotation[0], -base.rotation[1], -base.rotation[2]],
                        "_mx",
                    )]
                }
            }
            SymmetryMode::MirrorZ => {
                if base.center[2].abs() < 0.08 {
                    Vec::new()
                } else {
                    vec![(
                        [base.center[0], base.center[1], -base.center[2]],
                        [-base.rotation[0], -base.rotation[1], base.rotation[2]],
                        "_mz",
                    )]
                }
            }
            SymmetryMode::MirrorXZ => {
                let mut v = Vec::new();
                if base.center[0].abs() >= 0.08 {
                    v.push((
                        [-base.center[0], base.center[1], base.center[2]],
                        [base.rotation[0], -base.rotation[1], -base.rotation[2]],
                        "_mx",
                    ));
                }
                if base.center[2].abs() >= 0.08 {
                    v.push((
                        [base.center[0], base.center[1], -base.center[2]],
                        [-base.rotation[0], -base.rotation[1], base.rotation[2]],
                        "_mz",
                    ));
                }
                if base.center[0].abs() >= 0.08 && base.center[2].abs() >= 0.08 {
                    v.push((
                        [-base.center[0], base.center[1], -base.center[2]],
                        [base.rotation[0], (base.rotation[1] + 180.0).rem_euclid(360.0), base.rotation[2]],
                        "_mxz",
                    ));
                }
                v
            }
            SymmetryMode::Radial4 => {
                if (base.center[0].powi(2) + base.center[2].powi(2)).sqrt() < 0.12 {
                    Vec::new()
                } else {
                    let (x, z) = (base.center[0], base.center[2]);
                    vec![
                        ([-z, base.center[1], x], [base.rotation[0], (base.rotation[1] + 90.0).rem_euclid(360.0), base.rotation[2]], "_r1"),
                        ([-x, base.center[1], -z], [base.rotation[0], (base.rotation[1] + 180.0).rem_euclid(360.0), base.rotation[2]], "_r2"),
                        ([z, base.center[1], -x], [base.rotation[0], (base.rotation[1] + 270.0).rem_euclid(360.0), base.rotation[2]], "_r3"),
                    ]
                }
            }
        };

        for (c, r, suffix) in transforms {
            if doc.objects.len() >= 4000 {
                break;
            }
            let mut o = base.clone();
            o.name = doc.unique_name(&format!("{}{suffix}_", base.name));
            o.center = c;
            o.rotation = r;
            created.push(doc.objects.len());
            doc.objects.push(o);
        }
    }
    created
}

/// Dibuja rejillas verticales guía en los planos de simetría `X=0` y/o `Z=0`.
pub fn append_symmetry_guides(lines: &mut Vec<LineVertex>, mode: SymmetryMode) {
    if mode == SymmetryMode::Off {
        return;
    }
    let show_x = matches!(mode, SymmetryMode::MirrorX | SymmetryMode::MirrorXZ | SymmetryMode::Radial4);
    let show_z = matches!(mode, SymmetryMode::MirrorZ | SymmetryMode::MirrorXZ | SymmetryMode::Radial4);
    let span = 22.0_f32;
    let h = 10.0_f32;
    if show_x {
        let col = [0.98, 0.34, 0.36, 0.42];
        for i in -4..=4 {
            let z = (i as f32) * 5.0;
            push_sym_line(lines, Vec3::new(0.0, 0.0, z), Vec3::new(0.0, h, z), col);
        }
        for y in [0.0, 2.5, 5.0, 7.5, h] {
            push_sym_line(lines, Vec3::new(0.0, y, -span), Vec3::new(0.0, y, span), col);
        }
    }
    if show_z {
        let col = [0.34, 0.62, 0.98, 0.42];
        for i in -4..=4 {
            let x = (i as f32) * 5.0;
            push_sym_line(lines, Vec3::new(x, 0.0, 0.0), Vec3::new(x, h, 0.0), col);
        }
        for y in [0.0, 2.5, 5.0, 7.5, h] {
            push_sym_line(lines, Vec3::new(-span, y, 0.0), Vec3::new(span, y, 0.0), col);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::scene::SceneObject;

    #[test]
    fn mirror_x_and_xz_create_expected_clones() {
        let mut doc = SceneDocument::example();
        let idx = doc.objects.len();
        doc.objects.push(SceneObject::new("P", "box", [4.0, 1.0, 3.0], [1.0, 1.0, 1.0]));
        assert_eq!(expand_with_symmetry(&mut doc, &[idx], SymmetryMode::MirrorX).len(), 1);
        assert_eq!(expand_with_symmetry(&mut doc, &[idx], SymmetryMode::MirrorXZ).len(), 3);
        assert!(doc.validate().is_ok());
    }

    #[test]
    fn radial4_rotates_around_origin_and_emits_guides() {
        let mut doc = SceneDocument::example();
        let idx = doc.objects.len();
        doc.objects.push(SceneObject::new("R", "box", [5.0, 1.0, 0.0], [1.0, 1.0, 1.0]));
        assert_eq!(expand_with_symmetry(&mut doc, &[idx], SymmetryMode::Radial4).len(), 3);
        let mut lines = Vec::new();
        append_symmetry_guides(&mut lines, SymmetryMode::Radial4);
        assert!(!lines.is_empty());
        assert!(doc.validate().is_ok());
    }
}
