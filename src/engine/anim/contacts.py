"""Subsistema 40b de la Fase 12 — contacto y fase de un clip.

Sin esto, el criterio C8 **no se puede ejecutar**. C8 mide cuánto desliza el pie
de apoyo durante una transición, y para eso hacen falta dos cosas que hasta
ahora nadie decía: **cuál** es el pie de apoyo en cada instante, y **en qué
punto de su ciclo** va cada clip. El panel de diseño lo separó como pieza propia
justo por eso.

## Qué es la fase, y por qué no es el tiempo

La fase es la posición dentro del ciclo, normalizada a [0, 1). Dos clips de
periodos distintos —andar a 1,0 s y correr a 0,6 s— avanzan su fase a ritmos
distintos, y mezclarlos por tiempo absoluto los desincroniza: a los 0,3 s uno va
por el 30 % de su zancada y el otro por el 50 %. Mezclar así junta el pie que
apoya con el que está en el aire, y el personaje patina.

Por eso el subsistema 41 sincroniza **fases** y no tiempos, y por eso lo que
aquí se anota va en fase.

## Anotar es lo normal; detectar es el respaldo

Un clip debería traer sus contactos marcados por quien lo animó, que es quien
sabe cuándo pisa. `ClipContacts` es esa anotación, y el banco de 40c la
**declara** porque genera los clips y conoce su parametrización.

`detect_contacts` existe para los que llegan sin ella, y su criterio es «bajo
**y quieto**», no solo bajo. La diferencia no es teórica: sobre el banco de 40c
el mínimo global de altura del pie cae **en el vuelo** (0,0175) y no en el apoyo
(0,0500 exacto), porque al despegar el talón la punta baja un instante por
debajo. Un detector que mirara solo la altura acertaba el tramo **contrario** —
medido: centros en 0,929 y 0,429 en vez de 0,25 y 0,75, o sea el otro pie.
Añadiendo la condición de velocidad, `duty` sube de 0,484 a **1,000** y el pie
detectado coincide con el declarado.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Umbral de **velocidad** vertical, en amplitudes por ciclo. Un pie apoyado no
#: sube ni baja; uno en vuelo sí, aunque pase cerca del suelo. Es la condición
#: que distingue el apoyo del roce, y sin ella la detección acierta el tramo
#: contrario — medido sobre el banco de 40c.
DEFAULT_CONTACT_MARGIN = 0.15

#: Franja baja, como fracción de la amplitud vertical del nodo. Separada del
#: umbral de velocidad porque miden cosas distintas: esta dice «cerca del
#: suelo» y aquella «quieto».
DEFAULT_HEIGHT_MARGIN = 0.30

#: Muestras por ciclo al detectar. Independiente de las llaves del clip: la
#: detección interpola, y con pocas muestras el borde del intervalo se redondea
#: al muestreo en vez de a la curva.
DEFAULT_SAMPLES = 120


@dataclass(frozen=True, slots=True)
class ContactInterval:
    """Un tramo del ciclo en que un nodo apoya. En **fase**, no en segundos.

    `start > end` significa que el intervalo **cruza el final del ciclo**, que
    es el caso normal del pie que pisa antes de que el ciclo acabe y sigue
    apoyado después de que empiece. Partirlo en dos sería perder que es un solo
    apoyo, y `support_at` tendría que volver a unirlos.
    """

    node: int
    start: float
    end: float

    def __post_init__(self) -> None:
        for field, v in (("start", self.start), ("end", self.end)):
            if not 0.0 <= v < 1.0:
                raise ValueError(f"{field}={v}: la fase va en [0, 1)")

    @property
    def wraps(self) -> bool:
        """Si el intervalo cruza el final del ciclo."""
        return self.start > self.end

    @property
    def length(self) -> float:
        """Duración en fracción de ciclo, contando la vuelta si la da."""
        return (self.end - self.start) % 1.0 if self.wraps else self.end - self.start

    def contains(self, phase: float) -> bool:
        p = phase % 1.0
        return (p >= self.start or p < self.end) if self.wraps else self.start <= p < self.end

    @property
    def center(self) -> float:
        """Fase del centro del apoyo. Es el punto de anclaje que usa 41."""
        return (self.start + self.length * 0.5) % 1.0


@dataclass(frozen=True, slots=True)
class ClipContacts:
    """La anotación completa de un clip: qué nodos apoyan y en qué fases."""

    intervals: tuple[ContactInterval, ...] = ()

    def support_at(self, phase: float) -> int | None:
        """El nodo que apoya en esa fase, o `None` si ninguno.

        Con dos apoyos simultáneos —el doble apoyo de la marcha— gana el que
        lleva **más tiempo** apoyado, que es el que de verdad soporta el peso y
        el que C8 tiene que seguir sin que salte de pie a mitad de la medición.
        """
        p = phase % 1.0
        best, best_elapsed = None, -1.0
        for iv in self.intervals:
            if not iv.contains(p):
                continue
            elapsed = (p - iv.start) % 1.0
            if elapsed > best_elapsed:
                best, best_elapsed = iv.node, elapsed
        return best

    def interval_at(self, phase: float, node: int) -> ContactInterval | None:
        p = phase % 1.0
        return next((iv for iv in self.intervals if iv.node == node and iv.contains(p)), None)

    def nodes(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys(iv.node for iv in self.intervals))

    @property
    def duty(self) -> float:
        """Fracción del ciclo cubierta por algún apoyo, contando solapes una vez.

        Es la guarda de que la anotación sirva: por debajo de 1,0 hay fases en
        que el personaje no pisa nada, y ahí `support_at` devuelve `None` justo
        cuando C8 necesita un pie.
        """
        if not self.intervals:
            return 0.0
        probes = np.linspace(0.0, 1.0, 512, endpoint=False)
        covered = [any(iv.contains(float(p)) for iv in self.intervals) for p in probes]
        return float(np.mean(covered))

    def phase_offset_to(self, other: ClipContacts, node: int) -> float:
        """Cuánta fase hay que sumar a `other` para que su apoyo case con el mío.

        Es lo que el subsistema 41 necesita para sincronizar dos clips de
        periodos distintos: no basta con normalizar el tiempo, hay que alinear
        el **evento**. Sin esto, mezclar andar y correr junta el pie que apoya
        con el que está en el aire — y eso es el patinaje que mide C8.
        """
        mine = next((iv for iv in self.intervals if iv.node == node), None)
        theirs = next((iv for iv in other.intervals if iv.node == node), None)
        if mine is None or theirs is None:
            raise ValueError(f"el nodo {node} no está anotado en los dos clips")
        return (mine.center - theirs.center) % 1.0


def phase_of(clip, tiempo: float) -> float:
    """Fase normalizada [0, 1) del clip en ese tiempo. Cicla."""
    length_s = clip.duration
    if length_s <= 0.0:
        raise ValueError(f"clip {clip.name!r} de duración {length_s}: no tiene ciclo")
    return (tiempo % length_s) / length_s


def node_heights(clip, skel, node: int, *, samples: int = DEFAULT_SAMPLES) -> np.ndarray:
    """Altura global de un nodo a lo largo del ciclo. `(samples,)`.

    **Sin el desplazamiento de la raíz**: la altura se mide como sale de la
    jerarquía, y la traslación de la raíz solo aporta el balanceo vertical, que
    sí forma parte del gesto. Restarlo entero borraría ese balanceo y aplanaría
    justo la curva que distingue apoyo de vuelo.
    """
    from engine.assets.skeleton import global_poses, sample_clip

    phases = np.linspace(0.0, 1.0, samples, endpoint=False)
    heights = np.empty(samples, dtype=np.float64)
    for i, f in enumerate(phases):
        t, r, s = sample_clip(clip, skel, float(f) * clip.duration)
        heights[i] = float(global_poses(skel, t=t, r=r, s=s)[node][3, 1])
    return heights


def detect_contacts(
    clip,
    skel,
    nodes,
    *,
    margin: float = DEFAULT_CONTACT_MARGIN,
    height_margin: float = DEFAULT_HEIGHT_MARGIN,
    samples: int = DEFAULT_SAMPLES,
) -> ClipContacts:
    """Anota el contacto de cada nodo, sobre un ciclo del clip.

    Un nodo está en contacto donde su altura está en la franja baja **y** apenas
    cambia. Los dos umbrales son **relativos a la amplitud del propio nodo** y
    no absolutos: un personaje pequeño y uno grande dan el mismo intervalo, y no
    hace falta declarar en qué unidades está el mundo.

    Esto es la utilidad para clips que llegan **sin** anotación. Un clip cocinado
    a mano debería traerla del animador, que es quien sabe cuándo pisa: aquí se
    infiere, y una inferencia es siempre peor que un dato.
    """
    if not 0.0 < margin < 1.0:
        raise ValueError(f"margin={margin}: fracción de la amplitud, en (0, 1)")
    spans: list[ContactInterval] = []
    for node in nodes:
        heights = node_heights(clip, skel, node, samples=samples)
        lo, hi = float(heights.min()), float(heights.max())
        span = hi - lo
        if span < 1e-9:
            # Un nodo que no sube ni baja no distingue apoyo de vuelo. Anotarlo
            # como «siempre en contacto» sería inventarse el dato.
            continue
        # **Bajo Y quieto, no solo bajo.** Un pie apoyado tiene altura
        # constante; uno en vuelo puede rozar más abajo todavía al pasar por su
        # punto más bajo, y de hecho lo hace: sobre el banco de 40c el mínimo
        # global de altura cae **en el vuelo** (0,0175) y no en el apoyo
        # (0,0500 exacto). Detectar solo por altura acertaba el tramo
        # equivocado — los centros salían en 0,929 y 0,429 en vez de 0,25 y
        # 0,75, o sea el pie contrario.
        speed = np.abs(heights - np.roll(heights, 1)) * samples / span
        touching = (heights <= lo + height_margin * span) & (speed <= margin * samples)
        spans.extend(_runs_to_intervals(touching, node, samples))
    return ClipContacts(tuple(spans))


def _runs_to_intervals(mask: np.ndarray, node: int, samples: int) -> list[ContactInterval]:
    """Tramos contiguos de `True` → intervalos de fase, uniendo el que da la vuelta."""
    if not mask.any():
        return []
    if mask.all():
        return [ContactInterval(node=node, start=0.0, end=0.0)]  # ciclo entero
    starts = np.flatnonzero(mask & ~np.roll(mask, 1))
    ends = np.flatnonzero(mask & ~np.roll(mask, -1))
    out = []
    for start in starts:
        end = ends[ends >= start]
        # El tramo que empieza al final del array y acaba al principio: su
        # cierre es el primer final del array, no ninguno posterior.
        end = int(end[0]) if len(end) else int(ends[0])
        out.append(
            ContactInterval(
                node=node,
                start=float(start) / samples,
                end=float((end + 1) % samples) / samples,
            )
        )
    return out
