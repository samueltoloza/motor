"""Subsistema 38 de la Fase 12 — cascadas de sombra, la parte que no toca GPU.

Un solo mapa de sombras tiene que elegir entre cubrir mucho con poca resolución
o poco con mucha. Las cascadas parten el tronco de la cámara en tramos y le dan
a cada uno su propio mapa, así que la resolución sigue al observador.

Tres decisiones, y las tres tienen su test:

1. **Los tramos se reparten con el esquema práctico**, mezcla de logarítmico y
   uniforme. El logarítmico puro da un primer tramo absurdamente fino con
   `near = 0,1`; el uniforme puro deja el tramo cercano —donde está el detalle
   que se mira— con la misma resolución que el lejano.
2. **La envolvente de cada tramo es una ESFERA, no una caja ajustada.** La caja
   mínima es más apretada y por tanto de más resolución, pero cambia de tamaño
   al girar la cámara, y con ella cambia el téxel: el borde de la sombra
   hierve mientras uno mira alrededor. La esfera es invariante a la rotación.
3. **Las cascadas van a un ATLAS**, no a capas de un array. Es lo que permite
   dibujarlas en un solo pase, sin abrir el orquestador de etapas a features con
   varios pases. El precio es el `set_scissor_rect` que la Fase 12 añadió a la
   RHI: sin recorte, la geometría que se sale del cuadrante de una cascada se
   dibuja **en el cuadrante de otra**.
"""

from __future__ import annotations

import numpy as np

#: Tope de cascadas. Cuatro caben en un atlas 2×2 y en un `vec4f` de cortes, que
#: es lo que el shader indexa sin arrays dinámicos. Más de cuatro es un coste de
#: pase por un detalle que ya no se ve.
MAX_CASCADES = 4

#: Cuánto pesa el reparto logarítmico frente al uniforme, en [0, 1].
DEFAULT_LAMBDA = 0.75

#: Ancho de la banda de mezcla entre cascadas, como fracción del corte. **Es el
#: parámetro del criterio C5**: a 0 hay costura, y el sabotaje declarado del
#: diseño es exactamente ponerlo a 0.
DEFAULT_BLEND = 0.10


def cascade_splits(
    near: float, far: float, count: int, *, lambda_: float = DEFAULT_LAMBDA
) -> np.ndarray:
    """Distancias donde acaba cada cascada. Devuelve `count` valores, el último `far`.

    `lambda_ = 0` es reparto uniforme y `1` logarítmico; en medio, la mezcla
    práctica de Zhang. Con `near = 0,1` y `far = 100`, el logarítmico puro pone
    el primer corte en **0,56** —un tramo que no cubre ni la primera habitación—
    y el uniforme lo pone en 25, que desperdicia el mapa cercano entero.
    """
    if count < 1 or count > MAX_CASCADES:
        raise ValueError(f"count={count}: entre 1 y {MAX_CASCADES} cascadas")
    if not 0.0 < near < far:
        raise ValueError(f"tronco inválido: near={near}, far={far}")
    lam = float(np.clip(lambda_, 0.0, 1.0))
    i = np.arange(1, count + 1, dtype=np.float64) / count
    logarithmic = near * (far / near) ** i
    uniform_split = near + (far - near) * i
    return (lam * logarithmic + (1.0 - lam) * uniform_split).astype(np.float32)


def frustum_corners(
    *,
    eye: np.ndarray,
    forward: np.ndarray,
    up: np.ndarray,
    fov_y: float,
    aspect: float,
    near: float,
    far: float,
) -> np.ndarray:
    """Las ocho esquinas del tronco entre `near` y `far`, en mundo. `(8, 3)`."""
    e = np.asarray(eye, dtype=np.float64).reshape(3)
    f = np.asarray(forward, dtype=np.float64).reshape(3)
    f = f / np.linalg.norm(f)
    u = np.asarray(up, dtype=np.float64).reshape(3)
    r = np.cross(f, u)
    nr = float(np.linalg.norm(r))
    if nr < 1e-9:
        raise ValueError("frustum_corners: `up` es paralelo a `forward`")
    r = r / nr
    u = np.cross(r, f)
    half_tan = np.tan(fov_y * 0.5)
    corners = []
    for d in (near, far):
        half_h = half_tan * d
        half_w = half_h * aspect
        center_ws = e + f * d
        corners.extend(
            center_ws + r * (sx * half_w) + u * (sy * half_h)
            for sy in (-1.0, 1.0)
            for sx in (-1.0, 1.0)
        )
    return np.asarray(corners, dtype=np.float64)


def bounding_sphere(corners: np.ndarray) -> tuple[np.ndarray, float]:
    """Centro y radio de la esfera que envuelve esas esquinas.

    El centro es la media y no el circuncentro: para las ocho esquinas de un
    tronco la diferencia es despreciable, y la media es **estable** — el
    circuncentro salta cuando cambia qué esquina manda, y ese salto es
    exactamente el hervor de borde que las cascadas deben evitar.
    """
    c = corners.mean(axis=0)
    return c, float(np.linalg.norm(corners - c, axis=1).max())


def atlas_grid(count: int) -> tuple[int, int]:
    """Columnas y filas del atlas para `count` cascadas: 1×1, 2×1, 2×2, 2×2."""
    if count < 1 or count > MAX_CASCADES:
        raise ValueError(f"count={count}: entre 1 y {MAX_CASCADES} cascadas")
    if count == 1:
        return 1, 1
    if count == 2:
        return 2, 1
    return 2, 2


def atlas_rects(count: int) -> np.ndarray:
    """Rectángulo `(u0, v0, u1, v1)` de cada cascada en el atlas. `(count, 4)`.

    Se publica en el uniforme porque el shader lo necesita para **recortar el
    muestreo**: sin él, un punto que cae fuera del cuadrante de su cascada lee
    el cuadrante vecino en vez de darse por iluminado, y aparece una sombra
    fantasma con la forma de otra cascada.
    """
    cols, rows = atlas_grid(count)
    out = np.zeros((count, 4), dtype=np.float32)
    for i in range(count):
        col, row = i % cols, i // cols
        out[i] = (col / cols, row / rows, (col + 1) / cols, (row + 1) / rows)
    return out


def atlas_viewports(count: int, size: int) -> np.ndarray:
    """Rectángulo en TÉXELES de cada cascada: `(x, y, w, h)`. Para el scissor."""
    cols, _rows = atlas_grid(count)
    out = np.zeros((count, 4), dtype=np.int32)
    for i in range(count):
        col, row = i % cols, i // cols
        out[i] = (col * size, row * size, size, size)
    return out


def atlas_offset_matrix(index: int, count: int) -> np.ndarray:
    """Lleva el NDC [−1, 1] de una cascada a su cuadrante del atlas.

    Y de la Y: el NDC crece hacia arriba y la V de textura hacia abajo, así que
    la fila `row` del atlas —contada como la cuenta `atlas_rects`, desde arriba—
    cae en la mitad **negativa** del NDC. Invertirlo no da error: da la cascada
    lejana leyendo el mapa de la cercana, que en una escena plana se ve como una
    sombra correcta con el borde en otro sitio.
    """
    cols, rows = atlas_grid(count)
    col, row = index % cols, index // cols
    sx, sy = 1.0 / cols, 1.0 / rows
    # Centro del cuadrante en NDC, con la fila contada desde arriba.
    tx = -1.0 + sx + 2.0 * sx * col
    ty = 1.0 - sy - 2.0 * sy * row
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = sx
    m[1, 1] = sy
    m[3, 0] = tx
    m[3, 1] = ty
    return m


def cascade_view_projs(
    direction,
    *,
    eye,
    forward,
    up,
    fov_y: float,
    aspect: float,
    near: float,
    far: float,
    count: int,
    lambda_: float = DEFAULT_LAMBDA,
    depth_margin: float = 4.0,
    depth_fixed: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Las matrices de las cascadas y sus cortes.

    Devuelve `(view_projs (count,4,4) con el offset de atlas ya dentro, splits
    (count,))`. La matriz lleva el offset porque es la que dibuja: colocar la
    cascada en su cuadrante es parte de proyectarla. El **recorte** no lo hace
    ella sino el scissor, que es lo que impide que lo que sobra pise al vecino.
    """
    from engine.render.shadow import light_view_proj

    splits = cascade_splits(near, far, count, lambda_=lambda_)
    mats = np.zeros((count, 4, 4), dtype=np.float32)
    start = near
    for i in range(count):
        end = float(splits[i])
        center_ws, radius = bounding_sphere(
            frustum_corners(
                eye=eye,
                forward=forward,
                up=up,
                fov_y=fov_y,
                aspect=aspect,
                near=start,
                far=end,
            )
        )
        # La caja de luz ha de ser más honda que la esfera: si un objeto está
        # entre la luz y el tramo, tiene que caber en el mapa o dejará de
        # proyectar sombra sobre él. `depth_margin` es cuántos radios se añaden
        # por detrás, y un margen corto se ve como sombras que aparecen al
        # acercarse — nunca como un error.
        #
        # **Y que la profundidad sea PROPORCIONAL al radio es lo que quita la
        # costura.** El error de profundidad de un téxel vale
        # `texel_mundo · tan(θ)`, y el sesgo se aplica en el espacio normalizado
        # de la caja, así que lo que importa es `texel_mundo / profundidad`. Con
        # `texel = 2·radio/size` y `profundidad = 2·radio·margen`, eso queda en
        # `1/(size·margen)`: **independiente del radio**, o sea el mismo sesgo
        # efectivo en todas las cascadas. Medido con cuatro cascadas y mapa de
        # 256: 9,766e-04 en las cuatro, idéntico; con profundidad fija, de
        # 2,767e-04 a 3,615e-03, que son 13× de variación y acné en la lejana
        # mientras la cercana está limpia — la costura de C5.
        #
        # `depth_fixed` existe **solo para el banco**: es esa profundidad
        # constante, o sea el sabotaje declarado del criterio.
        mats[i] = light_view_proj(
            direction,
            center=tuple(center_ws),
            extent=radius,
            depth=depth_fixed if depth_fixed is not None else radius * 2.0 * depth_margin,
        ) @ atlas_offset_matrix(i, count)
        # El siguiente tramo arranca donde acaba este. El SOLAPE no se mete
        # aquí: se mete en el shader, mezclando los dos factores en una banda.
        # Solaparlo en geometría agrandaría las cascadas sin quitar la costura,
        # porque la costura la produce el salto de mapa, no el hueco.
        start = end
    return mats, splits
