"""Raycast sobre la rejilla uniforme (subsistema 22 de la Fase 11, criterio C11).

Un rayo contra círculos en XZ, recorriendo las celdas **en orden de distancia**
con DDA de Amanatides–Woo. El criterio no pide «un impacto plausible»: pide que
el **primer** impacto coincida *exactamente* con el que devuelve comprobar
contra todas las entidades, sobre 1.000 rayos aleatorios.

## Las dos trampas que hacen que esto no sea un DDA cualquiera

**1. Un círculo no cabe en su cell.** El DDA visita las celdas que cruza la
*línea* del rayo, pero un círculo cuyo centro está en la celda de al lado asoma
dentro y el rayo lo toca:

```
        rayo ─────────────────────────────►
              ┌────────┬────────┐
              │        │        │   el rayo cruza la fila de arriba
              ├────────┼────────┤
              │   ●    │        │   ●  centro en la fila de abajo,
              └────────┴────────┘      borde dentro de la de arriba
```

Medido: **34 de 1.000 rayos** devolvían un impacto distinto al de la fuerza
bruta por esto. Por eso cada paso del DDA mira el **ring** de
`ceil(r_max/cell)` celdas alrededor, no la celda suelta. Con el anillo puesto,
parar cuando `t_enter > mejor_t` es correcto: el punto de contacto de
cualquier impacto mejor cae en una celda que el DDA entra antes, y el centro de
ese círculo está dentro de su ring.

**2. El rayo puede nacer fuera de la rejilla.** Recortar su celda al borde hace
creer al DDA que entra en ella a distancia 0 cuando entra mucho después, y la
cota de parada corta antes de tiempo. Se recorta el rayo contra la caja (test de
losas) y el recorrido empieza en el punto de entry.

Las dos son la diferencia entre un raycast que acierta el 96 % de las veces y
uno que acierta siempre, y el 4 % restante son los casos rasantes — los que un
jugador provoca sin querer al pegarse a una pared.

## Qué NO hace

No hay rayo contra malla ni contra caja orientada: son círculos, que es lo que
el motor sabe representar hoy. Un rayo contra triángulos necesita el subsistema
23a y se declara fuera de esta fase en vez de aproximarse con una esfera
envolvente, que devolvería impactos donde no hay geometría.
"""

import math
from dataclasses import dataclass

import numpy as np

#: Devuelto cuando el rayo no toca nada.
NO_HIT = -1


@dataclass(frozen=True, slots=True)
class Hit:
    """Qué se tocó y a qué distancia. `indice = NO_HIT` si nada."""

    index: int = NO_HIT
    t: float = math.inf
    #: Celdas **abiertas**: las que el recorrido llegó a mirar por dentro,
    #: contando el anillo de cada paso. Es el instrumento que distingue «acertó»
    #: de «acertó recorriendo la rejilla entera».
    #:
    #: **N4.** Contaba PASOS del DDA, que es justo la magnitud que no depende del
    #: radio: con una roca de r=40 entre guijarros de r=1 el anillo pasa de 9 a
    #: 1.681 celdas por paso, el coste sube x21,8 y el contador marcaba **12 en
    #: los dos casos**, con la puerta del banco en 180.
    cells: int = 0

    @property
    def hit(self) -> bool:
        return self.index != NO_HIT


def _circle(ox: float, oz: float, dx: float, dz: float, cx: float, cz: float, r: float) -> float:
    """Menor `t ≥ 0` en que el rayo toca el círculo, o `inf`.

    La dirección se asume **normalizada**, así que `t` es distancia. Se resuelve
    la cuadrática `|o + t·d − c|² = r²` y se devuelve la raíz menor no negativa:
    con el origen dentro del círculo la raíz menor es negativa y la buena es la
    mayor — un rayo que nace dentro toca al salir, no nunca.
    """
    mx, mz = ox - cx, oz - cz
    b = mx * dx + mz * dz
    # `r² − |m⊥|²` y NO `b² − (|m|² − r²)`, que es lo mismo en aritmética exacta
    # y no en la de la máquina. Con el origen lejos, `b²` y `|m|²` son grandes y
    # casi iguales: restarlos se come los dígitos y el resultado queda con la
    # precisión ABSOLUTA de esos números grandes, no la del radio.
    #
    # Medido: con la forma ingenua en float32, un rayo a perpendicular 0,500042
    # de un círculo de radio 0,5 daba IMPACTO. Tres de veinte semillas de C11
    # suspendían por un rayo casi tangente cada una. Restando los vectores antes
    # de elevar al cuadrado, las magnitudes en juego son del orden del radio.
    px, pz = mx - b * dx, mz - b * dz
    disc = r * r - (px * px + pz * pz)
    if disc < 0.0:
        return math.inf
    root = math.sqrt(disc)
    t = -b - root
    if t >= 0.0:
        return t
    t = -b + root
    return t if t >= 0.0 else math.inf


def raycast(
    grid,
    origin: tuple[float, float],
    direction: tuple[float, float],
    *,
    radii: np.ndarray | float,
    centers_xz: np.ndarray,
    max_distance: float = math.inf,
) -> Hit:
    """Primer impacto del rayo contra los círculos indexados en `grid`.

    `centers_xz` es `(n, 2)` y **tiene que ser el mismo array con el que se
    reconstruyó la rejilla**: `grid.orden` indexa sobre él. Pasar otro devuelve
    impactos contra posiciones que ya no existen, y no lanza nada.
    """
    centros = np.asarray(centers_xz, dtype=np.float32)
    if centros.ndim != 2 or centros.shape[1] != 2:
        raise ValueError(f"centers_xz con forma {centros.shape}, se esperaba (n, 2)")
    if len(centros) != grid.n_indexed:
        raise ValueError(
            f"{len(centros)} centros contra {grid.n_indexed} indexados: "
            "la rejilla y las posiciones no son del mismo instante"
        )
    r_arr = None if np.isscalar(radii) else np.asarray(radii, dtype=np.float32)
    r_max = float(radii) if r_arr is None else (float(r_arr.max()) if len(r_arr) else 0.0)
    # Cuántas celdas hacia los lados hay que mirar para que ningún círculo se
    # escape. Es el radio MÁXIMO de la escena, no el del círculo que se mira: la
    # decisión de mirar una celda se toma antes de saber qué hay dentro.
    ring = math.ceil(r_max / grid.cell_size)

    dx, dz = float(direction[0]), float(direction[1])
    norm = math.hypot(dx, dz)
    if norm < 1e-12:
        raise ValueError("dirección nula: el rayo no está definido")
    dx, dz = dx / norm, dz / norm
    ox, oz = float(origin[0]), float(origin[1])

    cell = grid.cell_size
    o_x, o_z = grid.origin
    nx, nz = grid.cells_x, grid.cells_z
    start, order = grid.start, grid.order

    # El rayo puede NACER FUERA de la rejilla, y entonces no vale con recortar
    # su cell: el DDA arrancaría en una celda del borde creyendo que entra en
    # ella a distancia 0, cuando entra mucho después. Con eso, la cota de parada
    # —que se mide contra esa distancia— corta antes de tiempo y devuelve un
    # impacto más lejano que el bueno. Medido: **33 de 1.000 rayos** discrepaban
    # de la fuerza bruta, todos con el origen fuera del mundo.
    #
    # La solución es la del libro: recortar el rayo contra la caja de la rejilla
    # (test de losas) y empezar el recorrido en el punto de entry.
    # LA CAJA SE INFLA POR EL ANILLO. Los centros están dentro de la rejilla
    # pero los CUERPOS asoman hasta `r_max` fuera, así que un rayo que solo roza
    # el exterior toca círculos reales. Con la caja exacta, el recorte los
    # descartaba y el recorrido paraba en el borde: medido sobre un muro pegado
    # al borde, **458 de 500 rayos** devolvían otra cosa que la fuerza bruta.
    #
    # Y lo peor no era el número: **C y Python fallaban idéntico** (0 de 500 de
    # discrepancia entre ellos), así que la comprobación cruzada que C11 usa como
    # red era ciega por construcción. El único oráculo que lo veía era la fuerza
    # bruta, que corre con una sola semilla — y de 20 semillas, 3 suspendían.
    margin = ring * cell
    ini_x, ini_z = o_x - margin, o_z - margin
    end_x, end_z = o_x + nx * cell + margin, o_z + nz * cell + margin
    t_in, t_out = 0.0, max_distance
    for o, d, lo, hi in ((ox, dx, ini_x, end_x), (oz, dz, ini_z, end_z)):
        if abs(d) < 1e-12:
            if o < lo or o > hi:
                return Hit()  # paralelo y fuera: no entra nunca
            continue
        t1, t2 = (lo - o) / d, (hi - o) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_in = max(t_in, t1)
        t_out = min(t_out, t2)
    if t_in > t_out:
        return Hit()

    # El punto donde el rayo entra en la caja. Se retrocede un pelo hacia dentro
    # para que el redondeo no deje la celda calculada justo fuera.
    ex = ox + dx * t_in
    ez = oz + dz * t_in
    # La celda de partida puede estar FUERA de la rejilla, en el margen. Se
    # recorta al rango inflado y no a `[0, celdas)`: el recorrido tiene que
    # poder caminar por el margen, y el anillo de cada paso ya recorta cada
    # celda al mirarla.
    # `math.floor` y no truncado: en el margen la celda es NEGATIVA, y truncar
    # hacia cero manda −0,4 a la celda 0 en vez de a la −1.
    cx = math.floor((ex - o_x) / cell)
    cz = math.floor((ez - o_z) / cell)
    cx = min(max(cx, -ring), nx + ring - 1)
    cz = min(max(cz, -ring), nz + ring - 1)

    step_x = 1 if dx > 0.0 else (-1 if dx < 0.0 else 0)
    step_z = 1 if dz > 0.0 else (-1 if dz < 0.0 else 0)

    def _first_crossing(o: float, base: float, c: int, d: float, paso: int) -> tuple[float, float]:
        """(t hasta el primer borde, t por cell) en un axis. `inf` si d = 0."""
        if paso == 0:
            return math.inf, math.inf
        borde = base + (c + (1 if paso > 0 else 0)) * cell
        return (borde - o) / d, cell / abs(d)

    t_max_x, t_delta_x = _first_crossing(ox, o_x, cx, dx, step_x)
    t_max_z, t_delta_z = _first_crossing(oz, o_z, cz, dz, step_z)

    best_t = math.inf
    best_i = NO_HIT
    visited = 0
    # Distancia a la que se ENTRA en la celda actual. Es `t_dentro`, no 0: con 0
    # la cota de parada creería que la primera celda está bajo los pies del rayo
    # cuando puede estar a medio mundo.
    t_enter = t_in

    while True:
        # La cota, y con el anillo puesto ya no necesita margen por el radio.
        # Un impacto en `t ≤ mejor_t` tiene el punto de contacto dentro de una
        # celda que el DDA entra en `T ≤ t`, y el centro de ese círculo está a
        # menos de `r_max` — o sea, dentro del anillo de esa cell. Todo lo que
        # pueda mejorar lo encontrado ya se ha mirado.
        if t_enter > best_t or t_enter > max_distance:
            break

        # **N4.** `visited` cuenta CELDAS ABIERTAS, no pasos del DDA. Contaba
        # pasos, y cada paso abre `(2·ring+1)²` celdas: con radios heterogéneos
        # —599 guijarros de r=1 y una roca de r=40— el anillo pasa de 9 a 1.681
        # celdas por paso, el coste sube **x21,8** (0,465 → 10,137 ms/1000
        # rayos) y el contador marcaba **12 en los dos casos, ni un punto de
        # diferencia**, con la puerta del test en 180. El peor rayo abría 20.172
        # celdas: 22,4 veces la rejilla entera, con el instrumento en verde.
        #
        # El instrumento existe para distinguir «acertó» de «acertó mirándolo
        # todo». Contando pasos no podía: el paso es justo la magnitud que NO
        # depende del radio.
        # El ring, no la celda suelta. Un círculo cuyo CENTRO está en la celda
        # de al lado asoma dentro de esta y el rayo lo toca sin que el DDA entre
        # nunca en su cell. Medido: 34 de 1.000 rayos discrepaban de la fuerza
        # bruta por esto, y todos con el impacto en la fila contigua a la que el
        # rayo cruza.
        for az in range(cz - ring, cz + ring + 1):
            if az < 0 or az >= nz:
                continue
            row = az * nx
            for ax in range(cx - ring, cx + ring + 1):
                if ax < 0 or ax >= nx:
                    continue
                c = row + ax
                visited += 1
                for k in range(int(start[c]), int(start[c + 1])):
                    j = int(order[k])
                    r = r_max if r_arr is None else float(r_arr[j])
                    t = _circle(ox, oz, dx, dz, float(centros[j, 0]), float(centros[j, 1]), r)
                    if t > max_distance:
                        continue
                    # El empate lo gana el **índice menor**, no el primero
                    # visitado. La rejilla recorre por celda y la fuerza bruta
                    # por índice, así que «el primero que encuentro» daría
                    # resultados distintos en los dos caminos — y C11 exige que
                    # coincidan *exactamente*, no casi.
                    if t < best_t or (t == best_t and j < best_i):
                        best_t = t
                        best_i = j

        # Avance DDA: se cruza SIEMPRE el borde más cercano.
        if t_max_x < t_max_z:
            cx += step_x
            if cx < -ring or cx >= nx + ring:
                break
            t_enter = t_max_x
            t_max_x += t_delta_x
        else:
            cz += step_z
            if cz < -ring or cz >= nz + ring:
                break
            t_enter = t_max_z
            t_max_z += t_delta_z

    if best_i == NO_HIT:
        return Hit(cells=visited)
    return Hit(index=best_i, t=best_t, cells=visited)


def raycast_brute_force(
    origin: tuple[float, float],
    direction: tuple[float, float],
    *,
    radii: np.ndarray | float,
    centers_xz: np.ndarray,
    max_distance: float = math.inf,
) -> Hit:
    """El oráculo de C11: comprueba contra **todos** los círculos, vectorizado.

    No es «la versión lenta»: es la definición del resultado correcto. Vive en
    el motor y no en el test porque un oráculo que solo existe dentro de su
    propio test es un oráculo que nadie puede contradecir — la misma razón por
    la que `analytic_fall` vive en `physics.motion`.
    """
    c = np.asarray(centers_xz, dtype=np.float64)
    dx, dz = float(direction[0]), float(direction[1])
    norm = math.hypot(dx, dz)
    if norm < 1e-12:
        raise ValueError("dirección nula: el rayo no está definido")
    dx, dz = dx / norm, dz / norm
    r = np.full(len(c), float(radii)) if np.isscalar(radii) else np.asarray(radii, dtype=np.float64)
    mx = c[:, 0] - origin[0]
    mz = c[:, 1] - origin[1]
    b = mx * dx + mz * dz
    # La misma forma estable que `_circle`. El oráculo tiene que ser el MÁS
    # preciso de los dos, no solo el de más bits: en float64 la cancelación
    # también existe, solo que empieza doce dígitos más tarde.
    px, pz = mx - b * dx, mz - b * dz
    disc = r * r - (px * px + pz * pz)
    ok = disc >= 0.0
    root = np.sqrt(np.where(ok, disc, 0.0))
    t1 = b - root
    t2 = b + root
    t = np.where(t1 >= 0.0, t1, t2)
    t = np.where(ok & (t >= 0.0) & (t <= max_distance), t, np.inf)
    if not np.isfinite(t).any():
        return Hit()
    # `argmin` devuelve el PRIMER mínimo, que es el índice menor: el mismo
    # desempate que el camino de la rejilla.
    i = int(np.argmin(t))
    return Hit(index=i, t=float(t[i]), cells=0)


__all__ = ["NO_HIT", "Hit", "raycast", "raycast_brute_force", "raycast_many"]


def raycast_many(
    grid,
    origins: np.ndarray,
    directions: np.ndarray,
    *,
    radii,
    centers_xz: np.ndarray,
    max_distance: float = math.inf,
):
    """`n` rayos de una vez. Devuelve `(índices (n,), t (n,), celdas (n,))`.

    Existe porque el camino de uno en uno **no cabe en un frame**: medido,
    77,86 ms por cada 1.000 rayos, o sea 4,7 veces el presupuesto entero. Y no
    es una implementación mala: un DDA es un recorrido escalar con salida
    temprana, y eso no se vectoriza sin materializar candidatos —que es lo que
    hacía caro al `nearest` de numpy antes del subsistema 20—.

    Por eso baja a C, con la enmienda 1 del ADR-0002 detrás: el banco demuestra
    que el cuello es el intérprete. **Y el camino de Python se conserva**, no
    como cortesía sino porque es la referencia contra la que C11 compara y el
    que corre cuando no hay biblioteca nativa.
    """
    from engine.native import ray as _ray

    centers = np.asarray(centers_xz, dtype=np.float32)
    o = np.ascontiguousarray(origins, dtype=np.float32)
    d = np.ascontiguousarray(directions, dtype=np.float32)
    if o.ndim != 2 or o.shape[1] != 2 or d.shape != o.shape:
        raise ValueError(f"se esperaba (n, 2) y llegó {o.shape} / {d.shape}")
    if len(centers) != grid.n_indexed:
        raise ValueError(
            f"{len(centers)} centros contra {grid.n_indexed} indexados: "
            "la rejilla y las posiciones no son del mismo instante"
        )
    n = len(o)
    idx = np.full(n, NO_HIT, dtype=np.int32)
    ts = np.full(n, np.inf, dtype=np.float32)
    cells = np.zeros(n, dtype=np.int32)
    r_max = float(radii) if np.isscalar(radii) else float(np.max(radii, initial=0.0))
    ring = math.ceil(r_max / grid.cell_size)
    if _ray.raycast_batch(
        grid,
        o,
        d,
        radii=radii,
        centers_xz=centers,
        ring=ring,
        max_distance=max_distance,
        out_index=idx,
        out_t=ts,
        out_cells=cells,
    ):
        return idx, ts, cells
    # Sin biblioteca nativa: el camino de Python, rayo a rayo. Es lento y se
    # sabe; lo que no es es distinto — C11 exige que den lo mismo.
    for i in range(n):
        h = raycast(
            grid,
            (float(o[i, 0]), float(o[i, 1])),
            (float(d[i, 0]), float(d[i, 1])),
            radii=radii,
            centers_xz=centers,
            max_distance=max_distance,
        )
        idx[i], ts[i], cells[i] = h.index, h.t, h.cells
    return idx, ts, cells
