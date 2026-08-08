"""Campaña de mutación sobre `tests/test_pbr.py`.

Cada mutación es un defecto **plausible**: el error que alguien cometería
tocando ese código, no ruido sintáctico. Se aplica al fuente, se corre el banco
del criterio C7 y se anota qué test la caza. Un banco vale lo que caza.

Restaura siempre el fuente, incluso si el banco revienta.
"""

from pathlib import Path

from benchmarks.mutacion import Mutacion, campana

RAIZ = Path(__file__).resolve().parent.parent
PBR = RAIZ / "src" / "engine" / "render" / "pbr.py"

# (id, qué defecto modela, texto viejo, texto nuevo)
_CRUDAS = [
    (
        "M01-ndf-sin-cuadrado",
        "la NDF con el denominador sin elevar al cuadrado",
        "return a2 / max(3.141592653589793 * d * d, 1e-8);",
        "return a2 / max(3.141592653589793 * d, 1e-8);",
    ),
    (
        "M02-vis-doble",
        "la visibilidad de Smith sin el 1/2 (el clásico dividir dos veces)",
        "return 0.5 / max(lv + ll, 1e-8);",
        "return 1.0 / max(lv + ll, 1e-8);",
    ),
    (
        "M03-vis-transpuesta",
        "Smith con NdotV y NdotL intercambiados en un término",
        "let lv = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);",
        "let lv = n_dot_v * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);",
    ),
    (
        "M04-fresnel-pow4",
        "Schlick con exponente 4 en vez de 5",
        "let f = pow(clamp(1.0 - v_dot_h, 0.0, 1.0), 5.0);",
        "let f = pow(clamp(1.0 - v_dot_h, 0.0, 1.0), 4.0);",
    ),
    (
        "M05-alpha-lineal",
        "alpha = rugosidad en vez de rugosidad² (convención glTF perdida)",
        "    let alpha = max(roughness * roughness, 1e-3);\n    let h = normalize(v + l);",
        "    let alpha = max(roughness, 1e-3);\n    let h = normalize(v + l);",
    ),
    (
        "M06-lut-sin-cuatro",
        "el peso de importancia de la tabla sin el factor 4",
        "let g_vis = 4.0 * vis * n_dot_l * v_dot_h / max(n_dot_h, 1e-8);",
        "let g_vis = vis * n_dot_l * v_dot_h / max(n_dot_h, 1e-8);",
    ),
    (
        "M07-lut-split-sin-fresnel",
        "el reparto A/B de la split-sum sin el término de Fresnel",
        "        let fc = pow(1.0 - v_dot_h, 5.0);",
        "        let fc = 0.0;",
    ),
    (
        "M08-lut-v-invertida",
        "la V del muestreo de la tabla invertida (el defecto real de la fase)",
        "let uv = vec2f(clamp(n_dot_v, 0.0, 1.0), clamp(roughness, 0.0, 1.0));",
        "let uv = vec2f(clamp(n_dot_v, 0.0, 1.0), 1.0 - clamp(roughness, 0.0, 1.0));",
    ),
    (
        "M09-sin-compensacion",
        "la compensación multi-rebote devuelta como identidad",
        "    return vec3f(1.0) + f0 * (1.0 / e_ss - 1.0);",
        "    return vec3f(1.0);",
    ),
    (
        "M10-coseno-cuadrado",
        "el coseno aplicado dos veces en el sombreado",
        "    return (difuso + espec) * irradiance;",
        "    return (difuso + espec) * irradiance * n_dot_l;",
    ),
    (
        "M11-f0-mix-invertido",
        "el mix de F0 con los argumentos cambiados (metal ↔ dieléctrico)",
        "let f0 = mix(vec3f(0.04), albedo, metallic);",
        "let f0 = mix(albedo, vec3f(0.04), metallic);",
    ),
    (
        "M12-kd-sin-metal",
        "difuso que no se apaga en un metal",
        "let kd = (vec3f(1.0) - f0) * (1.0 - metallic);",
        "let kd = (vec3f(1.0) - f0);",
    ),
    (
        "M13-lut-64",
        "la tabla a 64² (el tamaño que el barrido descartó por 2,83 %)",
        "LUT_SIZE = 256",
        "LUT_SIZE = 64",
    ),
    (
        "M14-lut-muestras-256",
        "la tabla con 256 muestras por téxel en vez de 2.048",
        "LUT_SAMPLES = 2048",
        "LUT_SAMPLES = 256",
    ),
    (
        "M15-sampler-nearest",
        "la tabla muestreada sin filtrado bilineal",
        "                filter=FilterMode.LINEAR,",
        "                filter=FilterMode.NEAREST,",
    ),
    (
        "M16-sampler-repeat",
        "los bordes de la tabla repitiendo en vez de fijar",
        "                address_u=AddressMode.CLAMP_TO_EDGE,\n"
        "                address_v=AddressMode.CLAMP_TO_EDGE,",
        "                address_u=AddressMode.REPEAT,\n"
        "                address_v=AddressMode.REPEAT,",
    ),
    (
        "M17-importancia-sin-invertir",
        "el muestreo por importancia con xi.y sin invertir",
        "let cos_theta = sqrt((1.0 - xi.y) / (1.0 + (alpha * alpha - 1.0) * xi.y));",
        "let cos_theta = sqrt(xi.y / (1.0 + (alpha * alpha - 1.0) * xi.y));",
    ),
    (
        "M18-sin-guarda-del-polo",
        "la base ortonormal sin la guarda del polo (NaN a incidencia normal)",
        "    if (abs(n.z) > 0.999) {\n        up = vec3f(1.0, 0.0, 0.0);\n    }",
        "    if (abs(n.z) > 2.0) {\n        up = vec3f(1.0, 0.0, 0.0);\n    }",
    ),
    (
        "M19-pack-invertido",
        "`PbrParams.pack()` con metalicidad y rugosidad cambiadas",
        "return np.array([self.metallic, self.roughness, 0.0, 0.0], dtype=np.float32)",
        "return np.array([self.roughness, self.metallic, 0.0, 0.0], dtype=np.float32)",
    ),
    (
        "M20-params-sin-rango",
        "`PbrParams` sin validar el rango [0, 1]",
        "        if not 0.0 <= roughness <= 1.0:\n"
        '            raise ValueError(f"roughness {roughness} fuera de [0, 1]")',
        "        pass",
    ),
]

MUTACIONES = [Mutacion(*t) for t in _CRUDAS]


if __name__ == "__main__":
    raise SystemExit(campana(PBR, "tests/test_pbr.py", MUTACIONES))
