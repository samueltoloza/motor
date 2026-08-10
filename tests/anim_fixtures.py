"""Subsistema 40c de la Fase 12 — el banco de dos clips.

Existe porque **con un solo clip no se puede probar una mezcla**. Hasta la Fase
11 el motor tenía exactamente un clip de banco —un `saludo` con **un** canal de
rotación— y sobre él «transicionar de A a B» es transicionar de A a A: el
resultado correcto y el resultado roto son el mismo fotograma. El panel de
diseño lo contó y por eso 40c es una pieza y no un detalle del banco de 41.

Lo que hace falta que estos dos clips tengan, y cada cosa por una razón:

1. **Zancadas de duración distinta** (1,0 s andando y 0,6 s corriendo). Sin eso
   el *stride warping* del subsistema 41 no tiene nada que sincronizar: dos
   clips del mismo periodo se mezclan bien aunque el código que ajusta la fase
   no exista.
2. **Raíz que desplaza.** El criterio C8 mide el deslizamiento del pie de apoyo,
   y un pie solo desliza si el personaje avanza. Con la raíz quieta, el pie se
   queda donde está en los dos clips y en la mezcla también.
3. **Los mismos canales sobre los mismos nodos en los dos clips.** Si uno anima
   la rodilla y el otro no, mezclarlos compara un hueso animado con uno en
   reposo, y la diferencia que se mida será esa y no la de la mezcla.
4. **Varios canales y varios niveles de jerarquía**, para que un error de
   composición padre-hijo tenga dónde verse.

El esqueleto es un bípedo de diez nodos. No es un personaje de verdad y no
pretende serlo: es la estructura mínima donde «el pie de apoyo» significa algo.
"""

from __future__ import annotations

import math

import numpy as np

from engine.assets.skeleton import AnimationClip, Channel, SkeletonAsset

#: Nodos, en **orden topológico por profundidad**, que es lo que
#: `SkeletonAsset` exige: `parents[i] < i`, y los niveles contiguos.
NOMBRES = (
    "root",  # 0 — la que desplaza
    "hips",  # 1
    "muslo_izq",  # 2
    "muslo_der",  # 3
    "torso",  # 4
    "rodilla_izq",  # 5
    "rodilla_der",  # 6
    "cabeza",  # 7
    "pie_izq",  # 8
    "pie_der",  # 9
)
PADRES = (-1, 0, 1, 1, 1, 2, 3, 4, 5, 6)

#: Traslación local de reposo de cada nodo, en metros. Un bípedo de 1,80 m.
REPOSO_T = (
    (0.0, 0.0, 0.0),
    (0.0, 0.95, 0.0),
    (0.10, 0.0, 0.0),
    (-0.10, 0.0, 0.0),
    (0.0, 0.25, 0.0),
    (0.0, -0.45, 0.0),
    (0.0, -0.45, 0.0),
    (0.0, 0.45, 0.0),
    (0.0, -0.45, 0.0),
    (0.0, -0.45, 0.0),
)

#: Índice del nodo raíz y de los dos pies. Los usan los bancos de 40b y C8.
ROOT = 0
PIE_IZQ, PIE_DER = 8, 9
MUSLO_IZQ, MUSLO_DER = 2, 3
RODILLA_IZQ, RODILLA_DER = 5, 6

#: Llaves por ciclo. **49 y no 25**, y el número sale de una cuenta: la
#: interpolación es LINEAR sobre sinusoides, así que el propio muestreo mete un
#: error de `amplitud·(2π/N)²/8`. Con 25 llaves eso son **0,2118° medidos** sobre
#: el muslo, y ese error se sumaría al de la mezcla sin que nada lo distinguiera.
#: Con 49 baja a 0,05°, dos órdenes por debajo de lo que miden C7 y C8.
LLAVES = 49


def _quat_x(angulo: np.ndarray) -> np.ndarray:
    """Cuaterniones `(k,4)` xyzw de una rotación en torno a X.

    El convenio es el de `engine.render.transform` y el de glTF: `w` al final.
    Ponerlo delante no lanza — da un hueso girado a otro sitio.
    """
    mitad = angulo * 0.5
    q = np.zeros((len(angulo), 4), dtype=np.float32)
    q[:, 0] = np.sin(mitad)
    q[:, 3] = np.cos(mitad)
    return q


def esqueleto_bipedo() -> SkeletonAsset:
    """El esqueleto de los dos clips. Sin piel: los bancos de U2 no la usan."""
    n = len(NOMBRES)
    rest_t = np.asarray(REPOSO_T, dtype=np.float32)
    rest_r = np.zeros((n, 4), dtype=np.float32)
    rest_r[:, 3] = 1.0
    rest_s = np.ones((n, 3), dtype=np.float32)
    joints = np.arange(n, dtype=np.int32)
    return SkeletonAsset(
        names=NOMBRES,
        parents=np.asarray(PADRES, dtype=np.int32),
        rest_t=rest_t,
        rest_r=rest_r,
        rest_s=rest_s,
        joints=joints,
        inverse_bind=np.broadcast_to(np.eye(4, dtype=np.float32), (n, 4, 4)).copy(),
    )


def clip_de_marcha(
    nombre: str,
    *,
    periodo: float,
    avance: float,
    amplitud_muslo: float,
    amplitud_rodilla: float,
    balanceo: float = 0.03,
) -> AnimationClip:
    """Un ciclo de marcha parametrizado. Un periodo = **dos pasos**.

    Las dos piernas van en oposición de fase, que es lo que hace que en todo
    momento haya un pie adelantado y otro atrasado — sin eso no existe «el pie
    de apoyo» y el criterio C8 no tendría sujeto.

    La raíz avanza **linealmente** dentro del ciclo, no con la sinusoide de las
    piernas. Es deliberado: así el desplazamiento del personaje y el vaivén de
    sus pies son independientes, y un fallo de sincronía de fase se ve como
    deslizamiento en vez de compensarse solo.
    """
    tiempos = np.linspace(0.0, periodo, LLAVES, dtype=np.float32)
    fase = 2.0 * math.pi * tiempos / periodo

    muslo_izq = amplitud_muslo * np.sin(fase)
    muslo_der = amplitud_muslo * np.sin(fase + math.pi)
    # La rodilla solo flexiona en un sentido —no hay rodillas que se doblen
    # hacia delante— así que su curva es una sinusoide rectificada.
    rodilla_izq = amplitud_rodilla * np.maximum(0.0, -np.sin(fase))
    rodilla_der = amplitud_rodilla * np.maximum(0.0, -np.sin(fase + math.pi))

    raiz = np.zeros((LLAVES, 3), dtype=np.float32)
    raiz[:, 2] = -avance * (tiempos / periodo)  # avanza hacia −Z, que es delante
    raiz[:, 1] = balanceo * np.sin(2.0 * fase)  # el sube y baja va al doble

    return AnimationClip(
        name=nombre,
        channels=(
            Channel(node=ROOT, path="translation", times=tiempos, values=raiz),
            Channel(node=MUSLO_IZQ, path="rotation", times=tiempos, values=_quat_x(muslo_izq)),
            Channel(node=MUSLO_DER, path="rotation", times=tiempos, values=_quat_x(muslo_der)),
            Channel(node=RODILLA_IZQ, path="rotation", times=tiempos, values=_quat_x(-rodilla_izq)),
            Channel(node=RODILLA_DER, path="rotation", times=tiempos, values=_quat_x(-rodilla_der)),
        ),
    )


def clip_andar() -> AnimationClip:
    """Zancada larga y lenta: 1,0 s por ciclo, 1,4 m de avance."""
    return clip_de_marcha(
        "andar",
        periodo=1.0,
        avance=1.4,
        amplitud_muslo=math.radians(25.0),
        amplitud_rodilla=math.radians(40.0),
        balanceo=0.03,
    )


def clip_correr() -> AnimationClip:
    """Zancada corta y rápida: 0,6 s por ciclo, 3,0 m de avance.

    Periodo **y** avance distintos de `andar` a propósito: la velocidad pasa de
    1,4 m/s a 5,0 m/s, así que un `stride warping` que no ajuste la fase deja
    los pies patinando de forma medible en vez de por un pelo.
    """
    return clip_de_marcha(
        "correr",
        periodo=0.6,
        avance=3.0,
        amplitud_muslo=math.radians(45.0),
        amplitud_rodilla=math.radians(80.0),
        balanceo=0.06,
    )


def velocidad(clip: AnimationClip) -> float:
    """Metros por segundo que recorre la raíz en ese clip."""
    canal = next(c for c in clip.channels if c.node == ROOT and c.path == "translation")
    recorrido = float(np.linalg.norm(canal.values[-1] - canal.values[0]))
    return recorrido / clip.duration


def dos_clips() -> tuple[SkeletonAsset, AnimationClip, AnimationClip]:
    """Lo que piden los bancos de 40, 41 y 42: esqueleto y los dos clips."""
    return esqueleto_bipedo(), clip_andar(), clip_correr()
