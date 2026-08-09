"""Rotación y escala por instancia (subsistema 21 de la Fase 11).

Hasta esta fase **nada en este motor podía girar**: una instancia llevaba tres
floats —su posición— y el WGSL tenía la escala metida como constante:

```
fn instance_world(pos: vec3f, ipos: vec3f) -> vec3f { return pos * 0.5 + ipos; }
```

Sobre esa carencia se apilaban las demás: la animación no tiene dónde aplicarse,
las partículas no pueden orientarse y la física no puede tener normales de
contacto. Por eso el 21 es cuello de los subsistemas 22, 23b, 24, 25 y 27.

## Convenio, declarado

**Cuaterniones `(x, y, z, w)`**, con `w` la parte real y **al final**. Es el
orden que usan glTF y WebGPU, y como el motor importa glTF, elegir el otro
—`(w, x, y, z)`, el de la literatura de matemáticas— obligaría a permutar en
cada importación y a acordarse de hacerlo. Un convenio equivocado aquí no lanza:
gira los objetos a otro sitio y parece un error de escena.

**Mano derecha, Y arriba**, igual que `camera.look_to`. Rotar `(1,0,0)` **+90°
sobre +Y** da `(0,0,-1)`, y hay un test que lo fija con ese número.

## Escala y normales

Una escala **no uniforme** no se puede aplicar a la normal igual que al vértice:
hay que usar la inversa traspuesta, que para una escala diagonal es `1/s`.
Aplicar la misma escala a las dos deforma la iluminación sin deformar la
silueta, y eso se ve como «el PBR está mal» en vez de como «la normal está mal».
"""

import numpy as np

#: El cuaternión que no rota. `(x, y, z, w)` con w al final.
IDENTITY = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32)

#: La escala heredada del WGSL de la Fase 4, donde estaba escrita a mano como
#: `pos * 0.5`. Se conserva como valor por omisión para que las escenas que ya
#: existen se dibujen **exactamente igual** que antes de esta fase: cambiarla
#: sería mover cada objeto de cada demo sin que nadie lo pidiera.
DEFAULT_SCALE = 0.5


def identity(n: int) -> np.ndarray:
    """`n` cuaterniones identidad, `(n, 4)` float32."""
    q = np.zeros((n, 4), dtype=np.float32)
    q[:, 3] = 1.0
    return q


def from_axis_angle(axis, angle) -> np.ndarray:
    """Cuaternión desde eje y ángulo en radianes. Vectorizado.

    `eje` es `(3,)` o `(n, 3)`; `angulo` es escalar o `(n,)`. El eje se
    normaliza: pasarlo sin normalizar es el error más común y produce una
    rotación **y** una escala a la vez, que no se distingue de un bug de escena.
    """
    axis = np.atleast_2d(np.asarray(axis, dtype=np.float32))
    angle = np.atleast_1d(np.asarray(angle, dtype=np.float32))
    norm = np.linalg.norm(axis, axis=1, keepdims=True)
    if np.any(norm < 1e-8):
        raise ValueError("eje de rotación nulo: la rotación no está definida")
    unit = axis / norm
    half = angle * 0.5
    sine = np.sin(half)[:, None]
    q = np.empty((max(len(unit), len(angle)), 4), dtype=np.float32)
    q[:, :3] = unit * sine
    q[:, 3] = np.cos(half)
    return q


def normalize(q: np.ndarray) -> np.ndarray:
    """Renormaliza. Componer muchas rotaciones acumula deriva de módulo."""
    q = np.atleast_2d(np.asarray(q, dtype=np.float32))
    norm = np.linalg.norm(q, axis=1, keepdims=True)
    if np.any(norm < 1e-8):
        raise ValueError("cuaternión nulo")
    return (q / norm).astype(np.float32)


def multiply(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Composición `a ∘ b`: aplica **b primero** y luego **a**.

    El orden importa y no es conmutativo. Escrito aquí porque el error de
    invertirlo produce una rotación válida —solo que otra—, y ninguna aserción
    de «es un cuaternión unitario» lo caza.
    """
    a = np.atleast_2d(np.asarray(a, dtype=np.float32))
    b = np.atleast_2d(np.asarray(b, dtype=np.float32))
    ax, ay, az, aw = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    bx, by, bz, bw = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    out = np.empty((max(len(a), len(b)), 4), dtype=np.float32)
    out[:, 0] = aw * bx + ax * bw + ay * bz - az * by
    out[:, 1] = aw * by - ax * bz + ay * bw + az * bx
    out[:, 2] = aw * bz + ax * by - ay * bx + az * bw
    out[:, 3] = aw * bw - ax * bx - ay * by - az * bz
    return out


def rotate(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Aplica la rotación a vectores. `q` es `(4,)` o `(n,4)`; `v` es `(n,3)`.

    Usa la forma `v + 2·w·(u×v) + 2·(u×(u×v))`, que evita construir la matriz.
    Es la **misma** fórmula que emite el WGSL, y eso no es casualidad: el
    criterio C10 compara el fotograma contra esta función, así que dos fórmulas
    algebraicamente equivalentes pero con otro orden de operaciones darían
    diferencias de redondeo justo en el umbral de 1 px.
    """
    q = np.atleast_2d(np.asarray(q, dtype=np.float32))
    v = np.atleast_2d(np.asarray(v, dtype=np.float32))
    u = q[:, :3]
    w = q[:, 3:4]
    uv = np.cross(u, v)
    uuv = np.cross(u, uv)
    return (v + 2.0 * (w * uv + uuv)).astype(np.float32)


def to_matrix(q: np.ndarray) -> np.ndarray:
    """La matriz 3×3 de rotación. Para quien necesite componerla con otras."""
    q = normalize(q)[0]
    x, y, z, w = (float(c) for c in q)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ],
        dtype=np.float32,
    )


def apply_trs(
    vertices: np.ndarray, q: np.ndarray, scale: np.ndarray, position: np.ndarray
) -> np.ndarray:
    """`rotate(q, vertices * escala) + posicion`. **El orden es el contrato.**

    Escalar, luego rotar, luego trasladar. Cualquier otro orden produce una
    transformación válida y distinta: rotar antes de escalar deforma en el eje
    equivocado, y trasladar antes de rotar **gira el objeto alrededor del
    origen del mundo** en vez de alrededor de sí mismo — que es el sabotaje 2
    del criterio C10.
    """
    v = np.asarray(vertices, dtype=np.float32) * np.asarray(scale, dtype=np.float32)
    return rotate(q, v) + np.asarray(position, dtype=np.float32)


#: La misma matemática, en WGSL. Se emite desde aquí para que **no exista una
#: segunda copia**: el criterio C10 compara el fotograma contra `rotate()`, y dos
#: implementaciones de la misma fórmula divergen el día que alguien toque una.
WGSL_TRANSFORM = """
fn quat_rotate(q: vec4f, v: vec3f) -> vec3f {
    let u = q.xyz;
    let uv = cross(u, v);
    let uuv = cross(u, uv);
    return v + 2.0 * (q.w * uv + uuv);
}

fn instance_normal(n: vec3f, q: vec4f, escala: vec3f) -> vec3f {
    // Inversa traspuesta: para una escala diagonal es 1/s. Aplicar la MISMA
    // escala que al vértice deforma la iluminación sin deformar la silueta.
    //
    // NRM-1: el signo se conserva. La inversa traspuesta de diag(s) es diag(1/s)
    // y NO diag(1/|s|): con el abs() de por medio, un espejo en X devolvia la
    // normal +X donde toca -X — 180,00 grados — y una escala oblicua 73,74. El
    // max(abs(...), 1e-6) sigue estando para que una escala 0 no divida por
    // cero, pero se le devuelve el signo aparte.
    //
    // Esto NO hace que el motor soporte el espejo: con un numero impar de ejes
    // negativos el bobinado se voltea y el cull=BACK de instanced.py se come las
    // caras. Arreglar la normal es necesario y no suficiente, y lo suficiente
    // —voltear el front-face por instancia— no cabe en un WGSL.
    let safe = sign(escala + vec3f(1e-30)) * max(abs(escala), vec3f(1e-6));
    return normalize(quat_rotate(q, n / safe));
}
"""

__all__ = [
    "DEFAULT_SCALE",
    "IDENTITY",
    "WGSL_TRANSFORM",
    "apply_trs",
    "from_axis_angle",
    "identity",
    "multiply",
    "normalize",
    "rotate",
    "to_matrix",
]
