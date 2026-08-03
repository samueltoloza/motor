"""Utility AI por lotes (L3).

El patrón que la Fase 6 entrega como pieza de primera clase del motor. La
decisión de un agente es aritmética sobre columnas, así que es exactamente el
caso que el Nivel B de la Constitución autoriza: numpy **vectorizado por lotes**,
jamás elemento a elemento.

**La formulación está fijada, no es libre** (enmienda E1 del panel de diseño).
Consideraciones apiladas en un buffer preasignado ``(n, M)``, un ``np.matmul``
contra la matriz de pesos ``(M, K)`` con ``out=``, ``np.argmax(..., out=)`` y
``np.take_along_axis``. Está fijada porque la alternativa natural —una pasada de
numpy por consideración, con su temporal ``(n, K)`` cada vez— **cuesta 3,1× a
K=4/M=3 y 7,0× a K=20/M=6**, medido pareado con BLAS a un hilo y salida
verificada idéntica antes de cronometrar.

El layout es ``(n, K)`` y **no** ``(K, n)``: el panel prescribió lo segundo, y
medido pareado en esta máquina (control nulo 1,027) sale **1,50–2,26× peor**,
porque el ``argmax`` sobre ``axis=0`` salta en memoria. Queda corregido con
número, que es como se corrige aquí.
"""

import enum
from dataclasses import dataclass

import numpy as np

# Penalización de una acción no disponible. No se usa -inf: un -inf que llegue a
# una resta o a un peso cero produce NaN, y un NaN gana cualquier comparación de
# `argmax` en silencio — el agente elegiría justo la acción prohibida.
_PENALIZACION = np.float32(-1e30)


class Curve(enum.Enum):
    """Curva de respuesta de una consideración.

    Sin curvas, la utility AI es una suma ponderada y todo agente con las mismas
    necesidades toma la misma decisión de forma lineal; con ellas se expresa
    «la sed importa poco hasta que importa muchísimo», que es de lo que va este
    tipo de IA. Cuestan **0,93×** de la suma ponderada con este layout, así que
    no hay que elegir entre semántica y velocidad.
    """

    LINEAR = "linear"
    QUADRATIC = "quadratic"
    INVERSE = "inverse"
    LOGISTIC = "logistic"


@dataclass(slots=True, frozen=True)
class Consideration:
    """Una entrada de la decisión: qué columna mira y con qué curva."""

    name: str
    curve: Curve = Curve.LINEAR


class UtilityPolicy:
    """K acciones × M consideraciones. Inmutable: se construye una vez.

    ``weights`` es ``(M, K)``: el peso de cada consideración para cada acción.
    """

    __slots__ = ("actions", "considerations", "weights")

    def __init__(
        self,
        actions: tuple[str, ...],
        considerations: tuple[Consideration, ...],
        weights: np.ndarray,
    ) -> None:
        if not actions or not considerations:
            raise ValueError("una política necesita al menos una acción y una consideración")
        w = np.ascontiguousarray(weights, dtype=np.float32)
        if w.shape != (len(considerations), len(actions)):
            raise ValueError(
                f"weights tiene forma {w.shape} y se esperaba "
                f"({len(considerations)}, {len(actions)}) = (consideraciones, acciones)"
            )
        self.actions = actions
        self.considerations = considerations
        self.weights = w

    @property
    def n_actions(self) -> int:
        return len(self.actions)

    @property
    def n_considerations(self) -> int:
        return len(self.considerations)


class UtilityBrain:
    """Buffers preasignados para decidir por lotes.

    Se construye **una vez** con la capacidad máxima y se reutiliza: la
    Constitución §5 prohíbe asignar por frame, y el kernel que esta clase
    sustituye asignaba un temporal por consideración y un ``arange`` por frame.
    """

    __slots__ = ("_elegidas", "_features", "_penal", "_scores", "capacity", "policy")

    def __init__(self, policy: UtilityPolicy, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError(f"capacidad {capacity}: debe ser positiva")
        self.policy = policy
        self.capacity = capacity
        m, k = policy.n_considerations, policy.n_actions
        self._features = np.empty((capacity, m), dtype=np.float32)
        self._scores = np.empty((capacity, k), dtype=np.float32)
        self._elegidas = np.empty(capacity, dtype=np.intp)
        self._penal = np.zeros((capacity, k), dtype=np.float32)

    def decide(
        self,
        features: tuple[np.ndarray, ...],
        actions_out: np.ndarray,
        scores_out: np.ndarray | None = None,
        *,
        unavailable: np.ndarray | None = None,
    ) -> None:
        """Decide para ``n = len(actions_out)`` agentes.

        ``features`` son las M columnas de consideraciones, en el orden de la
        política. ``unavailable`` es ``(n, K)`` o ``(K,)`` de booleanos: las
        acciones marcadas no se pueden elegir.

        La disponibilidad **no es opcional en la práctica**: sin ella la matriz
        elige acciones imposibles, y al 65 % de disponibilidad **el 35 % de los
        agentes cambia de acción** al aplicarla. Se implementa sumando una
        columna de penalización preasignada (1,16–1,37×); quedan descartadas por
        caras ``np.copyto(where=)`` (2,3–3,2×) y filtrar por acción (2,3–4,5×).
        """
        n = len(actions_out)
        if n > self.capacity:
            raise ValueError(f"{n} agentes sobre una capacidad de {self.capacity}")
        politica = self.policy
        m = politica.n_considerations
        if len(features) != m:
            raise ValueError(f"{len(features)} columnas para {m} consideraciones")
        # El dtype de salida tiene que poder representar la acción ganadora. Sin
        # esta comprobación, con K=300 y un `uint8` la acción 299 salía como 43
        # —truncada por `& 0xFF`— **sin excepción ni warning**. `decide` validaba
        # las dos cosas que habrían lanzado igual y no la única que corrompe.
        limite = np.iinfo(actions_out.dtype).max if actions_out.dtype.kind in "iu" else None
        if limite is not None and politica.n_actions - 1 > limite:
            raise ValueError(
                f"{politica.n_actions} acciones no caben en {actions_out.dtype}: el indice "
                f"maximo seria {politica.n_actions - 1} y el dtype llega a {limite}"
            )

        feats = self._features[:n]
        for j, (columna, consideracion) in enumerate(
            zip(features, politica.considerations, strict=True)
        ):
            # Una columna de longitud 1 se DIFUNDE en silencio y los n agentes
            # salen con la misma acción; una de longitud n+k lanza. Se exige la
            # longitud exacta para que los dos casos fallen igual de fuerte.
            if len(columna) != n:
                raise ValueError(
                    f"la columna {j} ({consideracion.name!r}) tiene {len(columna)} valores "
                    f"para {n} agentes"
                )
            _aplicar_curva(columna, consideracion.curve, feats[:, j])

        scores = self._scores[:n]
        np.matmul(feats, politica.weights, out=scores)

        # Un NaN en cualquier columna se propaga por el `matmul` a las K
        # puntuaciones, sobrevive a la penalización y hace que `argmax` devuelva
        # el índice 0 — o sea, el agente elige la acción 0 **aunque esté
        # prohibida**, sin excepción y sin warning. Sanearlo cuesta una pasada y
        # cierra el agujero: un NaN pasa a ser «la peor acción posible».
        np.nan_to_num(
            scores, copy=False, nan=float(_PENALIZACION), posinf=0.0, neginf=float(_PENALIZACION)
        )

        if unavailable is not None:
            penal = self._penal[:n]
            np.multiply(unavailable, _PENALIZACION, out=penal, dtype=np.float32)
            scores += penal

        elegidas = self._elegidas[:n]
        np.argmax(scores, axis=1, out=elegidas)
        actions_out[:] = elegidas
        if scores_out is not None:
            scores_out[:] = np.take_along_axis(scores, elegidas[:, None], axis=1)[:, 0]


def _aplicar_curva(columna: np.ndarray, curva: Curve, salida: np.ndarray) -> None:
    """Evalúa una curva de respuesta sobre una columna, escribiendo en ``salida``.

    Una pasada por consideración, sobre un destino que ya existe. Las curvas se
    quedan aquí y no en el llamante para que el patrón sea el mismo en todos los
    juegos y para que nadie las escriba con un temporal por frame.
    """
    match curva:
        case Curve.LINEAR:
            salida[:] = columna
        case Curve.QUADRATIC:
            np.multiply(columna, columna, out=salida)
        case Curve.INVERSE:
            np.subtract(np.float32(1.0), columna, out=salida)
        case Curve.LOGISTIC:
            # 1 / (1 + e^(-12(x-0.5))): el «no importa hasta que importa».
            np.subtract(columna, np.float32(0.5), out=salida)
            np.multiply(salida, np.float32(-12.0), out=salida)
            np.exp(salida, out=salida)
            np.add(salida, np.float32(1.0), out=salida)
            np.divide(np.float32(1.0), salida, out=salida)
        case _:
            raise ValueError(f"curva {curva} sin implementación")
