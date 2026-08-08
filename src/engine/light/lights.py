"""Iluminación (L2) — subsistema 10 de la Fase 10.

Antes de este módulo, **la única luz del motor entero era una constante dentro
de un string WGSL** (`instanced.py`: `let light = normalize(vec3f(0.4, 0.85,
0.35))`): cero componentes, cero buffers, cero caída con la distancia. Un PBR
sobre eso no es PBR, y por eso el panel metió la iluminación en U1 con criterio
propio en vez de dejarla implícita.

Qué hay aquí y qué no. Aquí vive la **representación** —tipos de luz, empaquetado
a un buffer que la GPU pueda leer, y el WGSL que hace la cuenta—. No vive el
recurso de GPU: `engine.light` es L2 y no importa la RHI (lo verifica
`tests/test_layering.py`). Quien crea el buffer y lo bindea es la feature de L3.

**El WGSL se genera desde aquí**, y esa es una decisión, no una comodidad:
`MAX_LIGHTS` es a la vez el tamaño del array de numpy, el tamaño del buffer y el
límite del bucle del shader. Escrito dos veces, el día que suba una de las tres
no da error — da luces que no iluminan.
"""

import enum
from dataclasses import dataclass

import numpy as np

#: Luces simultáneas. El buffer son 32 B por luz, así que 16 son 512 B: cabe de
#: sobra en un uniform, pero va como storage read-only porque el bucle del
#: fragment indexa dinámicamente y eso en un uniform obliga a desenrollarlo.
MAX_LIGHTS = 16

#: Dos `vec4f` por luz. El empaquetado es el contrato con el WGSL de abajo.
VEC4_PER_LIGHT = 2
FLOATS_PER_LIGHT = VEC4_PER_LIGHT * 4


class LightKind(enum.IntEnum):
    """El tipo va **dentro** del dato, no en un buffer aparte.

    Con dos buffers, «cuántas luces hay activas» —el observable que exige el
    criterio C10— pasa a ser dos números que pueden discrepar.
    """

    POINT = 0
    DIRECTIONAL = 1


@dataclass(slots=True, frozen=True, kw_only=True)
class Light:
    """Una luz. `intensity` va en unidades distintas según el tipo, a propósito.

    - `POINT`: intensidad radiante por estereorradián. La irradiancia sobre una
      superficie perpendicular a distancia *d* es `intensity / d²`. Esa igualdad
      **es** el criterio C10, así que la unidad no puede ser «un número que
      queda bonito».
    - `DIRECTIONAL`: irradiancia directamente, sin distancia que valga: el sol
      no está a ninguna distancia útil.

    `direction` es hacia dónde **viaja** la luz (la convención del sol, no la del
    vector-hacia-la-luz). Las dos convenciones se ven idénticas en una escena
    simétrica, así que la elección va escrita y hay un test que la fija.
    """

    kind: LightKind = LightKind.POINT
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (0.0, -1.0, 0.0)
    color: tuple[float, float, float] = (1.0, 1.0, 1.0)  # lineal, no sRGB
    intensity: float = 1.0
    #: Distancia de corte, 0 = sin corte. **Una luz con corte NO sigue 1/d²**
    #: cerca del corte: la ventana existe para poder acotar el coste, y falsea
    #: la ley a propósito. El criterio C10 se mide con `range=0` y esta línea es
    #: la razón por la que eso no es hacer trampa.
    range: float = 0.0

    def __post_init__(self) -> None:
        if self.intensity < 0.0:
            raise ValueError(f"intensity negativa ({self.intensity}): no existe la luz que resta")
        if self.range < 0.0:
            raise ValueError(f"range negativo ({self.range})")
        if self.kind is LightKind.DIRECTIONAL and not any(self.direction):
            raise ValueError("una luz direccional con dirección nula no ilumina nada")


class LightSet:
    """Las luces activas, ya empaquetadas para la GPU.

    Es un array preasignado y un contador: `add` no reserva memoria y `clear` no
    la libera. El frame reconstruye el conjunto entero —son 16 luces, no 16.000—
    y así no hay identidades de luz que mantener sincronizadas con el ECS.

    **La cabecera va dentro del mismo buffer** (fila 0: ambiente y número de
    luces). Un contador en un uniform aparte se desincroniza del contenido, y el
    modo de fallo es de los caros: la luz 3 iluminando con los datos de la 2.
    """

    __slots__ = ("_count", "_data")

    def __init__(self, capacity: int = MAX_LIGHTS, *, ambient=(0.0, 0.0, 0.0)) -> None:
        # **Solo `MAX_LIGHTS`.** El WGSL emite un `array<vec4f, 34u>` de tamaño
        # fijo —544 B—, así que un conjunto de capacidad 1 respalda 64 B y deja
        # el **88,2 % del array del shader sin memoria detrás**. La guarda vieja
        # aceptaba [1, 16] y de ese rango solo el 16 servía: prometía un
        # parámetro que no existe (hallazgo 17 de la revisión). Ocurrencias en
        # el repo con capacidad distinta: cero, así que esto no rompe a nadie.
        if capacity != MAX_LIGHTS:
            raise ValueError(
                f"capacity {capacity}: el WGSL declara un array fijo de "
                f"{MAX_LIGHTS} luces y una capacidad menor lo deja sin respaldo"
            )
        self._data = np.zeros((capacity + 1, FLOATS_PER_LIGHT), dtype=np.float32)
        self._count = 0
        self.ambient = ambient

    @property
    def count(self) -> int:
        """Luces activas. **Observable publicado**: lo exige el criterio C10.

        Sin él, «la escena está iluminada» y «la escena tiene cero luces y el
        shader devuelve el término ambiente» son el mismo fotograma oscuro.
        """
        return self._count

    @property
    def ambient(self) -> tuple[float, float, float]:
        """Irradiancia constante. No es física: es el suelo mientras no hay IBL.

        Existe declarada en vez de escondida porque era el `0.25` del shader
        viejo, y un suelo invisible hace que un fotograma con **cero luces** se
        vea plausible.
        """
        return tuple(float(v) for v in self._data[0, 0:3])

    @ambient.setter
    def ambient(self, value) -> None:
        self._data[0, 0:3] = np.asarray(value, dtype=np.float32)

    @property
    def capacity(self) -> int:
        return int(self._data.shape[0]) - 1

    @property
    def data(self) -> np.ndarray:
        """La vista C-contigua que va directa a `write_buffer`. Sin copia."""
        return self._data

    @property
    def nbytes(self) -> int:
        return int(self._data.nbytes)

    def clear(self) -> None:
        self._count = 0
        self._data[0, 3] = 0.0

    def add(self, light: Light) -> int:
        """Añade una luz y devuelve su índice. Lanza al llenarse.

        Lanzar y no ignorar: una luz que se cae en silencio es un fotograma más
        oscuro que nadie relaciona con la luz número 17.
        """
        i = self._count
        if i >= self.capacity:
            raise ValueError(f"LightSet lleno: {self.capacity} luces")
        row = self._data[i + 1]  # la fila 0 es la cabecera
        if light.kind is LightKind.DIRECTIONAL:
            d = np.asarray(light.direction, dtype=np.float64)
            n = float(np.linalg.norm(d))
            row[0:3] = (d / n).astype(np.float32)
        else:
            row[0:3] = np.asarray(light.position, dtype=np.float32)
        row[3] = float(light.kind)
        # El color va YA multiplicado por la intensidad: el shader no tiene por
        # qué saber que eran dos campos, y así el bucle es una multiplicación
        # menos por luz y por píxel.
        row[4:7] = np.asarray(light.color, dtype=np.float64) * float(light.intensity)
        row[7] = float(light.range)
        self._count = i + 1
        self._data[0, 3] = float(self._count)
        return i

    def extend(self, lights) -> None:
        for light in lights:
            self.add(light)


def wgsl_lighting(*, group: int = 0, binding: int = 0) -> str:
    """El WGSL de la iluminación, generado desde las constantes de este módulo.

    Devuelve la declaración del buffer y tres funciones:

    - `light_count()` — las luces activas, leídas del propio buffer.
    - `light_irradiance(i, p, n)` — irradiancia de la luz `i` sobre el punto `p`
      con normal `n`, **ya con el coseno**. Es lo que un BRDF multiplica.
    - `lighting_sum(p, n)` — el ambiente más la suma sobre las luces activas.
    """
    total_vec4 = (MAX_LIGHTS + 1) * VEC4_PER_LIGHT
    return f"""
// --- engine.light (generado por wgsl_lighting) ---
// Fila 0 (cabecera): v0 = (ambiente.rgb, número de luces), v1 = reservado.
// Luz i, {VEC4_PER_LIGHT} vec4f:
//   v0 = (posición | dirección normalizada, kind)
//   v1 = (color * intensidad, range)
const MAX_LIGHTS: u32 = {MAX_LIGHTS}u;
const KIND_DIRECTIONAL: f32 = {float(LightKind.DIRECTIONAL)};

@group({group}) @binding({binding}) var<storage, read> lights: array<vec4f, {total_vec4}u>;

fn light_count() -> u32 {{
    return u32(lights[0].w);
}}

fn light_ambient() -> vec3f {{
    return lights[0].rgb;
}}

fn light_irradiance(i: u32, p: vec3f, n: vec3f) -> vec3f {{
    let base = (i + 1u) * {VEC4_PER_LIGHT}u;
    let v0 = lights[base];
    let v1 = lights[base + 1u];
    if (v0.w == KIND_DIRECTIONAL) {{
        // `v0.xyz` es hacia dónde VIAJA la luz: el vector hacia la luz es -d.
        return v1.rgb * max(dot(n, -v0.xyz), 0.0);
    }}
    let delta = v0.xyz - p;
    // Sin el suelo, un punto que caiga exactamente sobre la luz da inf y de ahí
    // NaN, y un NaN en el color no se ve como un error: se ve como un píxel.
    let dist2 = max(dot(delta, delta), 1e-8);
    let dir = delta * inverseSqrt(dist2);
    // LA LEY. Cambiar esta línea por 1/d es el sabotaje declarado del C10.
    var atten = 1.0 / dist2;
    if (v1.w > 0.0) {{
        // Ventana de corte: acota el coste y **deja de ser 1/d²** cerca del
        // borde, que es justo por lo que el criterio se mide con range=0.
        let t = clamp(1.0 - pow(dist2 / (v1.w * v1.w), 2.0), 0.0, 1.0);
        atten = atten * t * t;
    }}
    return v1.rgb * atten * max(dot(n, dir), 0.0);
}}

// Vector unitario HACIA la luz `i` desde el punto `p`. Lo necesita cualquier
// BRDF: `light_irradiance` ya devuelve la irradiancia con su coseno, pero un
// modelo especular necesita además la dirección.
fn light_direction_to(i: u32, p: vec3f) -> vec3f {{
    let base = (i + 1u) * {VEC4_PER_LIGHT}u;
    let v0 = lights[base];
    if (v0.w == KIND_DIRECTIONAL) {{
        return -v0.xyz;
    }}
    return normalize(v0.xyz - p);
}}

fn lighting_direct(p: vec3f, n: vec3f) -> vec3f {{
    var total = vec3f(0.0);
    let count = light_count();
    for (var i: u32 = 0u; i < count; i = i + 1u) {{
        total = total + light_irradiance(i, p, n);
    }}
    return total;
}}

fn lighting_sum(p: vec3f, n: vec3f) -> vec3f {{
    // Directa **más** ambiente. Están separadas porque la sombra multiplica
    // solo a la directa: multiplicar también el ambiente deja las zonas en
    // sombra en negro absoluto, que no es más correcto, es menos.
    return light_ambient() + lighting_direct(p, n);
}}
"""
