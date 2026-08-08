"""Campaña de mutación sobre `tests/test_shadow.py` (criterio C6).

Veinte defectos plausibles sobre `engine.render.shadow`: convenciones de signo,
sesgos, la matriz de la luz y el pase. Cada uno es el error que alguien cometería
tocando ese código, no ruido sintáctico.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.mutacion_shadow docs/salida.json`
"""

from pathlib import Path

from benchmarks.mutacion import Mutacion, campana

RAIZ = Path(__file__).resolve().parent.parent
SHADOW = RAIZ / "src" / "engine" / "render" / "shadow.py"

# (id, qué defecto modela, texto viejo, texto nuevo)
_CRUDAS = [
    (
        "S01-uv-v-invertida",
        "la V del mapa sin invertir (el clásico de todo espacio de textura)",
        "let uv = vec2f(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);",
        "let uv = vec2f(ndc.x * 0.5 + 0.5, ndc.y * 0.5 + 0.5);",
    ),
    (
        "S02-uv-u-espejada",
        "la U del mapa espejada",
        "let uv = vec2f(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);",
        "let uv = vec2f(0.5 - ndc.x * 0.5, 0.5 - ndc.y * 0.5);",
    ),
    (
        "S03-sesgo-de-profundidad-sumado",
        "el sesgo de profundidad con el signo cambiado (empeora el acné)",
        "return textureSampleCompare(shadow_map, shadow_cmp, uv, ndc.z - shadow.depth_bias);",
        "return textureSampleCompare(shadow_map, shadow_cmp, uv, ndc.z + shadow.depth_bias);",
    ),
    (
        "S04-sesgo-de-normal-restado",
        "el sesgo de normal hacia dentro de la superficie en vez de hacia fuera",
        "let p = world + normal * shadow.normal_bias;",
        "let p = world - normal * shadow.normal_bias;",
    ),
    (
        "S05-sin-sesgo-de-normal",
        "el sesgo de normal ignorado (solo se sesga la profundidad)",
        "let p = world + normal * shadow.normal_bias;",
        "let p = world;",
    ),
    (
        "S06-fuera-del-volumen-en-sombra",
        "lo que cae fuera del volumen de la luz devuelto como SOMBRA",
        "    if (ndc.z > 1.0 || ndc.z < 0.0) {",
        "    if (false) {",
    ),
    (
        "S07-fuera-del-mapa-en-sombra",
        "lo que cae fuera del mapa devuelto como sombra",
        # Las llaves van dobladas: el WGSL vive dentro de un f-string.
        "    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {{\n"
        "        return 1.0;\n    }}",
        "    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {{\n"
        "        return 0.0;\n    }}",
    ),
    (
        "S08-enabled-invertido",
        "la guarda de `enabled` al revés",
        "    if (shadow.enabled < 0.5) {",
        "    if (shadow.enabled > 0.5) {",
    ),
    (
        "S09-sin-division-perspectiva",
        "el clip sin dividir por w",
        "let ndc = clip.xyz / clip.w;",
        "let ndc = clip.xyz;",
    ),
    (
        "S10-normal-bias-cero",
        "el sesgo de normal por omisión a cero",
        "DEFAULT_NORMAL_BIAS = 0.004",
        "DEFAULT_NORMAL_BIAS = 0.0",
    ),
    (
        "S11-depth-bias-cero",
        "el sesgo de profundidad por omisión a cero (acné en el brazo sano)",
        "DEFAULT_DEPTH_BIAS = 0.0015",
        "DEFAULT_DEPTH_BIAS = 0.0",
    ),
    (
        "S12-normal-bias-diez-veces",
        "el sesgo de normal por omisión diez veces mayor",
        "DEFAULT_NORMAL_BIAS = 0.004",
        "DEFAULT_NORMAL_BIAS = 0.04",
    ),
    (
        "S13-pack-sesgos-cruzados",
        "`ShadowMap.pack()` con los dos sesgos intercambiados",
        "        self.params[16] = self.depth_bias\n        self.params[17] = self.normal_bias",
        "        self.params[16] = self.normal_bias\n        self.params[17] = self.depth_bias",
    ),
    (
        "S14-pack-enabled-clavado",
        "`pack()` que siempre escribe `enabled = 1`",
        "        self.params[18] = 1.0 if self.enabled else 0.0",
        "        self.params[18] = 1.0",
    ),
    (
        "S15-luz-desde-el-otro-lado",
        "la cámara de la luz colocada al otro lado del centro",
        "    ojo = centro - d * (depth * 0.5)",
        "    ojo = centro + d * (depth * 0.5)",
    ),
    (
        "S16-luz-sin-normalizar",
        "la dirección de la luz sin normalizar",
        "    d = d / norma",
        "    d = d * 1.0",
    ),
    (
        "S17-cull-front",
        "el pase de sombra con culling FRONT (la tentación que el módulo rechaza)",
        "                cull=CullMode.NONE,",
        "                cull=CullMode.FRONT,",
    ),
    (
        "S18-depth-compare-greater",
        "el test de profundidad del mapa invertido",
        "                depth=DepthState(compare=CompareFunction.LESS, write=True),",
        "                depth=DepthState(compare=CompareFunction.GREATER, write=True),",
    ),
    (
        "S19-destino-del-framebuffer",
        "el destino del pase dimensionado como el framebuffer y no como el mapa",
        "            width=self.map.size,\n            height=self.map.size,\n        )",
        "            width=width,\n            height=height,\n        )",
    ),
    (
        "S20-matriz-no-viaja",
        "`extract()` que no sube la matriz de la luz (queda la del frame anterior)",
        "        self._gfx.write_buffer(self._ub, self.map.view_proj.reshape(16))\n"
        "        return 64",
        "        return 64",
    ),
]

MUTACIONES = [Mutacion(*t) for t in _CRUDAS]


if __name__ == "__main__":
    raise SystemExit(campana(SHADOW, "tests/test_shadow.py", MUTACIONES))
