"""Subsistema 40 de la Fase 12 — mezcla de clips por peso.

Mezclar dos poses no es interpolar veinte números: las traslaciones y las
escalas sí son lineales, pero las **rotaciones viven en una esfera**, y ahí la
media aritmética se sale de ella. Ese es todo el contenido de este módulo y todo
lo que mide el criterio C7.

## Lo que el panel de diseño corrigió, y por qué importa

El enunciado original de C7 pedía que `blend(A, A, w)` diera A **bit a bit**. El
panel lo midió y salió al revés de lo esperado:

- el **sabotaje** —interpolar por componente sin renormalizar— daba A bit
  idéntico **200 de 200 veces**, porque con `a = b` el lerp es exacto;
- el **slerp correcto** fallaba **3 de 200**, porque renormalizar en float32
  mueve el último bit;
- y sobre la pose de reposo del banco el criterio pasaba igual, tapando el
  problema entero.

O sea que el criterio, tal como estaba, **premiaba al roto y suspendía al
bueno**. Lo que de verdad distingue lerp de slerp es la **norma del resultado**:
a 90° y peso ½ el lerp sin renormalizar da **0,7071**, y un cuaternión de norma
0,7071 no es una rotación — es una rotación más un encogimiento del 30 % que se
propaga a todos los huesos hijos.

De ahí las dos partes del criterio: identidad dentro de **4 ULP** (no bit a
bit, que es inalcanzable) y norma **≥ 1 − 1e−6** (que es lo que separa).

## Por qué la mezcla va por fase y no por tiempo

Dos clips de periodos distintos —1,0 s y 0,6 s— avanzan su ciclo a ritmos
distintos. Mezclarlos por tiempo absoluto junta el pie que apoya con el que está
en el aire, y el personaje patina; eso es exactamente lo que mide C8. Por eso
`sample_blended` toma una **fase** común y cada clip la convierte a su propio
tiempo.
"""

from __future__ import annotations

import numpy as np

#: Por encima de este coseno, dos cuaterniones están tan cerca que el slerp
#: degenera: `sin(θ)` tiende a cero y la división lo amplifica. Es el mismo
#: umbral que usa `engine.assets.skeleton._slerp`, y compartirlo importa —dos
#: umbrales distintos darían dos mezclas distintas para la misma pose.
SLERP_LINEAR_THRESHOLD = 0.9995


def slerp_many(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Slerp de dos juegos de cuaterniones `(n, 4)` xyzw. Vectorizado.

    Vectorizado y no en bucle porque esto corre **por frame y por hueso**: un
    bucle de Python sobre 60 huesos a 60 Hz son 3.600 llamadas por segundo que
    numpy hace de una vez.

    Dos cuidados que no se ven pero se notan:

    1. **`q` y `−q` son la misma rotación.** Sin voltear el signo cuando el
       producto escalar es negativo, la interpolación se va por el camino largo:
       el hueso da la vuelta entera para llegar a un sitio que tenía al lado.
    2. **Cerca de la coincidencia el slerp degenera** y hay que caer al camino
       lineal, o `sin(θ)` divide por casi cero.
    """
    a = np.asarray(a, dtype=np.float64).reshape(-1, 4)
    b = np.asarray(b, dtype=np.float64).reshape(-1, 4)
    if a.shape != b.shape:
        raise ValueError(f"formas distintas: {a.shape} y {b.shape}")
    w = float(w)
    cos = np.sum(a * b, axis=1)
    flip = np.where(cos < 0.0, -1.0, 1.0)[:, None]
    b = b * flip
    cos = np.abs(cos)

    theta = np.arccos(np.clip(cos, -1.0, 1.0))
    sin = np.sin(theta)
    # `np.where` evalúa las DOS ramas, así que el divisor se sanea antes: sin
    # esto, la rama que no se usa emite un aviso de división por cero y —peor—
    # mete NaN que luego `where` descarta pero que ensucian cualquier
    # comprobación intermedia.
    safe_sin = np.where(sin < 1e-12, 1.0, sin)
    weight_a = np.where(cos > SLERP_LINEAR_THRESHOLD, 1.0 - w, np.sin((1.0 - w) * theta) / safe_sin)
    weight_b = np.where(cos > SLERP_LINEAR_THRESHOLD, w, np.sin(w * theta) / safe_sin)
    out = weight_a[:, None] * a + weight_b[:, None] * b
    return _normalize(out).astype(np.float32)


def _normalize(q: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(q, axis=1, keepdims=True)
    # Un cuaternión de norma cero no tiene dirección que conservar. Devolver la
    # identidad es lo único definido; dividir daría NaN y el NaN viaja hasta la
    # matriz de hueso sin que nada lo pare.
    return np.where(norm < 1e-12, np.array([0.0, 0.0, 0.0, 1.0]), q / np.maximum(norm, 1e-12))


def lerp_many(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Interpolación lineal para traslaciones y escalas, que sí son lineales."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"formas distintas: {a.shape} y {b.shape}")
    return (a * (1.0 - float(w)) + b * float(w)).astype(np.float32)


def blend_poses(pose_a, pose_b, w: float, *, per_component: bool = False):
    """Mezcla dos poses locales `(t, r, s)` con peso `w` ∈ [0, 1].

    `w = 0` devuelve A y `w = 1` devuelve B — exactamente, no aproximadamente:
    una transición que no cierre en sus extremos da un salto justo al terminar,
    que es cuando nadie lo está mirando ya.

    `per_component=True` es el **sabotaje declarado de C7**: interpola los
    cuaterniones por componente y no renormaliza. Con poses separadas 90° y peso
    ½ eso da norma **0,7071**, o sea una rotación con un encogimiento del 30 %
    metido dentro que se propaga a todos los huesos hijos.
    """
    if not 0.0 <= w <= 1.0:
        raise ValueError(f"w={w}: el peso va en [0, 1]")
    ta, ra, sa = pose_a
    tb, rb, sb = pose_b
    if per_component:
        rot = lerp_many(ra, rb, w)
    else:
        rot = slerp_many(ra, rb, w)
    return lerp_many(ta, tb, w), rot, lerp_many(sa, sb, w)


def sample_blended(
    clip_a,
    clip_b,
    skel,
    *,
    phase: float,
    w: float,
    phase_offset: float = 0.0,
    per_component: bool = False,
):
    """Muestrea los dos clips a la MISMA fase y mezcla el resultado.

    `phase` es la posición en el ciclo, [0, 1). Cada clip la convierte a su
    propio tiempo, que es lo que mantiene sincronizados dos clips de periodos
    distintos: a fase 0,25 los dos van por el mismo punto de su zancada aunque
    uno tarde 1,0 s y el otro 0,6 s.

    `phase_offset` se suma a la fase de B, y es lo que el subsistema 41 usará
    para alinear los contactos cuando los dos clips no compartan
    parametrización (`ClipContacts.phase_offset_to`).
    """
    from engine.assets.skeleton import sample_clip

    p = float(phase) % 1.0
    pose_a = sample_clip(clip_a, skel, p * clip_a.duration)
    pose_b = sample_clip(clip_b, skel, ((p + float(phase_offset)) % 1.0) * clip_b.duration)
    return blend_poses(pose_a, pose_b, w, per_component=per_component)


def quat_angle_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Ángulo entre dos juegos de cuaterniones, en radianes. `(n,)`.

    Con el valor absoluto del producto escalar, porque `q` y `−q` son la misma
    rotación: sin él, dos rotaciones idénticas con el signo cambiado saldrían
    separadas 180° y el banco de C7 mediría lo contrario de lo que cree.

    **No sirve para comprobar que dos cuaterniones son EL MISMO.** `arccos`
    tiene derivada infinita en 1, así que amplifica el ruido justo donde se
    querría precisión: con el epsilon de float32 (1,19e−7) el ángulo de dos
    cuaterniones idénticos ya sale **9,77e−4 rad, o sea 0,056°**. Un umbral por
    debajo de eso es inalcanzable por construcción, no por culpa de la mezcla.
    Para identidad se comparan **componentes en ULP**; esto es para separaciones
    de verdad.
    """
    a = np.asarray(a, dtype=np.float64).reshape(-1, 4)
    b = np.asarray(b, dtype=np.float64).reshape(-1, 4)
    cos = np.abs(np.sum(a * b, axis=1))
    return 2.0 * np.arccos(np.clip(cos, -1.0, 1.0))
