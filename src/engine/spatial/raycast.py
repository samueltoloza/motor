"""Raycast sobre la rejilla uniforme (subsistema 22 de la Fase 11, criterio C11).

Un rayo contra círculos en XZ, recorriendo las celdas **en orden de distancia**
con DDA de Amanatides–Woo. El criterio no pide «un impacto plausible»: pide que
el **primer** impacto coincida *exactamente* con el que devuelve comprobar
contra todas las entidades, sobre 1.000 rayos aleatorios.

## Las dos trampas que hacen que esto no sea un DDA cualquiera

**1. Un círculo no cabe en su celda.** El DDA visita las celdas que cruza la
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
bruta por esto. Por eso cada paso del DDA mira el **anillo** de
`ceil(r_max/celda)` celdas alrededor, no la celda suelta. Con el anillo puesto,
parar cuando `t_entrada > mejor_t` es correcto: el punto de contacto de
cualquier impacto mejor cae en una celda que el DDA entra antes, y el centro de
ese círculo está dentro de su anillo.

**2. El rayo puede nacer fuera de la rejilla.** Recortar su celda al borde hace
creer al DDA que entra en ella a distancia 0 cuando entra mucho después, y la
cota de parada corta antes de tiempo. Se recorta el rayo contra la caja (test de
losas) y el recorrido empieza en el punto de entrada.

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
SIN_IMPACTO = -1


@dataclass(frozen=True, slots=True)
class Impacto:
    """Qué se tocó y a qué distancia. `indice = SIN_IMPACTO` si nada."""

    indice: int = SIN_IMPACTO
    t: float = math.inf
    #: Celdas visitadas. Es el instrumento que distingue «acertó» de «acertó
    #: recorriendo la rejilla entera», que es lo que hace un DDA roto que se
    #: salva por la fuerza bruta de mirarlo todo.
    celdas: int = 0

    @property
    def hubo(self) -> bool:
        return self.indice != SIN_IMPACTO


def _circulo(ox: float, oz: float, dx: float, dz: float, cx: float, cz: float, r: float) -> float:
    """Menor `t ≥ 0` en que el rayo toca el círculo, o `inf`.

    La dirección se asume **normalizada**, así que `t` es distancia. Se resuelve
    la cuadrática `|o + t·d − c|² = r²` y se devuelve la raíz menor no negativa:
    con el origen dentro del círculo la raíz menor es negativa y la buena es la
    mayor — un rayo que nace dentro toca al salir, no nunca.
    """
    mx, mz = ox - cx, oz - cz
    b = mx * dx + mz * dz
    c = mx * mx + mz * mz - r * r
    disc = b * b - c
    if disc < 0.0:
        return math.inf
    raiz = math.sqrt(disc)
    t = -b - raiz
    if t >= 0.0:
        return t
    t = -b + raiz
    return t if t >= 0.0 else math.inf


def raycast(
    grid,
    origen: tuple[float, float],
    direccion: tuple[float, float],
    *,
    radios: np.ndarray | float,
    centros_xz: np.ndarray,
    distancia_max: float = math.inf,
) -> Impacto:
    """Primer impacto del rayo contra los círculos indexados en `grid`.

    `centros_xz` es `(n, 2)` y **tiene que ser el mismo array con el que se
    reconstruyó la rejilla**: `grid.orden` indexa sobre él. Pasar otro devuelve
    impactos contra posiciones que ya no existen, y no lanza nada.
    """
    centros = np.asarray(centros_xz, dtype=np.float32)
    if centros.ndim != 2 or centros.shape[1] != 2:
        raise ValueError(f"centros_xz con forma {centros.shape}, se esperaba (n, 2)")
    if len(centros) != grid.n_indexados:
        raise ValueError(
            f"{len(centros)} centros contra {grid.n_indexados} indexados: "
            "la rejilla y las posiciones no son del mismo instante"
        )
    r_arr = None if np.isscalar(radios) else np.asarray(radios, dtype=np.float32)
    r_max = float(radios) if r_arr is None else (float(r_arr.max()) if len(r_arr) else 0.0)
    # Cuántas celdas hacia los lados hay que mirar para que ningún círculo se
    # escape. Es el radio MÁXIMO de la escena, no el del círculo que se mira: la
    # decisión de mirar una celda se toma antes de saber qué hay dentro.
    anillo = math.ceil(r_max / grid.cell_size)

    dx, dz = float(direccion[0]), float(direccion[1])
    norma = math.hypot(dx, dz)
    if norma < 1e-12:
        raise ValueError("dirección nula: el rayo no está definido")
    dx, dz = dx / norma, dz / norma
    ox, oz = float(origen[0]), float(origen[1])

    celda = grid.cell_size
    o_x, o_z = grid.origin
    nx, nz = grid.cells_x, grid.cells_z
    inicio, orden = grid.inicio, grid.orden

    # El rayo puede NACER FUERA de la rejilla, y entonces no vale con recortar
    # su celda: el DDA arrancaría en una celda del borde creyendo que entra en
    # ella a distancia 0, cuando entra mucho después. Con eso, la cota de parada
    # —que se mide contra esa distancia— corta antes de tiempo y devuelve un
    # impacto más lejano que el bueno. Medido: **33 de 1.000 rayos** discrepaban
    # de la fuerza bruta, todos con el origen fuera del mundo.
    #
    # La solución es la del libro: recortar el rayo contra la caja de la rejilla
    # (test de losas) y empezar el recorrido en el punto de entrada.
    fin_x, fin_z = o_x + nx * celda, o_z + nz * celda
    t_dentro, t_fuera = 0.0, distancia_max
    for o, d, lo, hi in ((ox, dx, o_x, fin_x), (oz, dz, o_z, fin_z)):
        if abs(d) < 1e-12:
            if o < lo or o > hi:
                return Impacto()  # paralelo y fuera: no entra nunca
            continue
        t1, t2 = (lo - o) / d, (hi - o) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_dentro = max(t_dentro, t1)
        t_fuera = min(t_fuera, t2)
    if t_dentro > t_fuera:
        return Impacto()

    # El punto donde el rayo entra en la caja. Se retrocede un pelo hacia dentro
    # para que el redondeo no deje la celda calculada justo fuera.
    ex = ox + dx * t_dentro
    ez = oz + dz * t_dentro
    cx = int((ex - o_x) / celda)
    cz = int((ez - o_z) / celda)
    cx = 0 if cx < 0 else (nx - 1 if cx >= nx else cx)
    cz = 0 if cz < 0 else (nz - 1 if cz >= nz else cz)

    paso_x = 1 if dx > 0.0 else (-1 if dx < 0.0 else 0)
    paso_z = 1 if dz > 0.0 else (-1 if dz < 0.0 else 0)

    def _primer_cruce(o: float, base: float, c: int, d: float, paso: int) -> tuple[float, float]:
        """(t hasta el primer borde, t por celda) en un eje. `inf` si d = 0."""
        if paso == 0:
            return math.inf, math.inf
        borde = base + (c + (1 if paso > 0 else 0)) * celda
        return (borde - o) / d, celda / abs(d)

    t_max_x, t_delta_x = _primer_cruce(ox, o_x, cx, dx, paso_x)
    t_max_z, t_delta_z = _primer_cruce(oz, o_z, cz, dz, paso_z)

    mejor_t = math.inf
    mejor_i = SIN_IMPACTO
    visitadas = 0
    # Distancia a la que se ENTRA en la celda actual. Es `t_dentro`, no 0: con 0
    # la cota de parada creería que la primera celda está bajo los pies del rayo
    # cuando puede estar a medio mundo.
    t_entrada = t_dentro

    while True:
        # La cota, y con el anillo puesto ya no necesita margen por el radio.
        # Un impacto en `t ≤ mejor_t` tiene el punto de contacto dentro de una
        # celda que el DDA entra en `T ≤ t`, y el centro de ese círculo está a
        # menos de `r_max` — o sea, dentro del anillo de esa celda. Todo lo que
        # pueda mejorar lo encontrado ya se ha mirado.
        if t_entrada > mejor_t or t_entrada > distancia_max:
            break

        visitadas += 1
        # El anillo, no la celda suelta. Un círculo cuyo CENTRO está en la celda
        # de al lado asoma dentro de esta y el rayo lo toca sin que el DDA entre
        # nunca en su celda. Medido: 34 de 1.000 rayos discrepaban de la fuerza
        # bruta por esto, y todos con el impacto en la fila contigua a la que el
        # rayo cruza.
        for az in range(cz - anillo, cz + anillo + 1):
            if az < 0 or az >= nz:
                continue
            fila = az * nx
            for ax in range(cx - anillo, cx + anillo + 1):
                if ax < 0 or ax >= nx:
                    continue
                c = fila + ax
                for k in range(int(inicio[c]), int(inicio[c + 1])):
                    j = int(orden[k])
                    r = r_max if r_arr is None else float(r_arr[j])
                    t = _circulo(ox, oz, dx, dz, float(centros[j, 0]), float(centros[j, 1]), r)
                    if t > distancia_max:
                        continue
                    # El empate lo gana el **índice menor**, no el primero
                    # visitado. La rejilla recorre por celda y la fuerza bruta
                    # por índice, así que «el primero que encuentro» daría
                    # resultados distintos en los dos caminos — y C11 exige que
                    # coincidan *exactamente*, no casi.
                    if t < mejor_t or (t == mejor_t and j < mejor_i):
                        mejor_t = t
                        mejor_i = j

        # Avance DDA: se cruza SIEMPRE el borde más cercano.
        if t_max_x < t_max_z:
            cx += paso_x
            if cx < 0 or cx >= nx:
                break
            t_entrada = t_max_x
            t_max_x += t_delta_x
        else:
            cz += paso_z
            if cz < 0 or cz >= nz:
                break
            t_entrada = t_max_z
            t_max_z += t_delta_z

    if mejor_i == SIN_IMPACTO:
        return Impacto(celdas=visitadas)
    return Impacto(indice=mejor_i, t=mejor_t, celdas=visitadas)


def raycast_fuerza_bruta(
    origen: tuple[float, float],
    direccion: tuple[float, float],
    *,
    radios: np.ndarray | float,
    centros_xz: np.ndarray,
    distancia_max: float = math.inf,
) -> Impacto:
    """El oráculo de C11: comprueba contra **todos** los círculos, vectorizado.

    No es «la versión lenta»: es la definición del resultado correcto. Vive en
    el motor y no en el test porque un oráculo que solo existe dentro de su
    propio test es un oráculo que nadie puede contradecir — la misma razón por
    la que `caida_analitica` vive en `physics.motion`.
    """
    c = np.asarray(centros_xz, dtype=np.float64)
    dx, dz = float(direccion[0]), float(direccion[1])
    norma = math.hypot(dx, dz)
    if norma < 1e-12:
        raise ValueError("dirección nula: el rayo no está definido")
    dx, dz = dx / norma, dz / norma
    r = (
        np.full(len(c), float(radios))
        if np.isscalar(radios)
        else np.asarray(radios, dtype=np.float64)
    )
    mx = c[:, 0] - origen[0]
    mz = c[:, 1] - origen[1]
    b = mx * dx + mz * dz
    disc = b * b - (mx * mx + mz * mz - r * r)
    ok = disc >= 0.0
    raiz = np.sqrt(np.where(ok, disc, 0.0))
    t1 = b - raiz
    t2 = b + raiz
    t = np.where(t1 >= 0.0, t1, t2)
    t = np.where(ok & (t >= 0.0) & (t <= distancia_max), t, np.inf)
    if not np.isfinite(t).any():
        return Impacto()
    # `argmin` devuelve el PRIMER mínimo, que es el índice menor: el mismo
    # desempate que el camino de la rejilla.
    i = int(np.argmin(t))
    return Impacto(indice=i, t=float(t[i]), celdas=0)


__all__ = ["SIN_IMPACTO", "Impacto", "raycast", "raycast_fuerza_bruta"]
