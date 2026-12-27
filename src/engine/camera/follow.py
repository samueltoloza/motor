"""Cámara de seguimiento con colisión (L3) — subsistema 67, criterio `S8`.

Hasta la Fase 20 el motor solo tenía `FlyCamera`, que es una cámara de
depuración: lee WASD y el botón derecho del ratón y vuela. No tiene objetivo, ni
brazo, ni amortiguación, ni colisión. El panel lo comprobó leyendo el código —lo
aprovechable son `look_to` y `perspective`, unas 35 líneas—, así que esto se
escribe entero.

## Por qué vive aquí y no en `engine.render`

Porque `import engine.render` mete `engine.rhi` en `sys.modules`, y una cámara
alojada allí arrastraría **L0** a cualquier criterio que la tocara. Los
subsistemas de esta fase se miden headless a propósito: con la iGPU dibujando, la
contención de bus multiplica la simulación por ~4 y se mediría la plataforma en
vez del motor.

Por eso `FollowCamera` **devuelve puntos, no matrices**: `eye`, `target` y `up`.
Quien quiera una matriz llama a `engine.render.camera.look_to` desde donde ya
tenga permitido importar render. La cámara se prueba sin adaptador gráfico.

## El brazo se acorta; el criterio mira el segmento

El acortado es la respuesta obvia y es correcta, pero **hace que el criterio
obvio no pueda fallar**: una cámara que retrae el brazo hasta el punto de impacto
no puede estar dentro de un sólido nunca, por construcción. El diseño v1 pedía
exactamente eso —«el punto de vista no está dentro de un sólido»— y encima exigía
un test de interioridad que solo está definido sobre malla estanca, cosa que un
nivel con rampas y voladizos no es.

Lo comprobable es otra cosa: que **el segmento entre el ojo y el objetivo no
corta ningún triángulo**. Está bien definido sin estanqueidad, y falla de verdad
si el acortado se desactiva.

## Y el número que el criterio tapa

«No atraviesa» no distingue una cámara buena de una que vive pegada a la nuca.
Por eso se publica `close_frames`: en cuántos frames el brazo quedó por debajo de
la mitad de su longitud nominal. Es la lección del *foot locking* de la Fase 12,
que pasaba su criterio con 2,068 % de deslizamiento mientras **tapaba un
33,178 %** — sin publicar lo que el arreglo esconde, el criterio no distingue
«no patina» de «alguien lo corrige cada frame».
"""

import math

import numpy as np

from engine.collision.grid import TriangleGrid
from engine.collision.queries import raycast
from engine.collision.resolve import ScalarCollider

#: Longitud del brazo cuando nada estorba.
DEFAULT_DISTANCE = 6.0

#: Altura del punto mirado sobre el origen del cuerpo. La cámara no mira a los
#: pies: mira al pecho, o el horizonte queda siempre alto.
DEFAULT_FOCUS_HEIGHT = 1.6

#: Constante de tiempo de la amortiguación, en segundos. Es el retraso con que
#: la cámara alcanza al objetivo, y se declara porque decide el tacto: por
#: debajo de ~0,05 s la cámara copia el temblor del cuerpo, y por encima de
#: ~0,3 s el jugador siente que arrastra la vista.
DEFAULT_TAU = 0.12

#: Mínimo rígido por defecto. Evita acercar el ojo al cuerpo, pero puede
#: dejarlo detrás de una pared que esté aún más cerca del foco.
MIN_DISTANCE = 0.8

#: Cuánto se retira el ojo del punto de impacto. Sin margen, el ojo queda
#: exactamente sobre el plano y el plano de recorte cercano lo atraviesa.
CONTACT_SKIN = 0.15

#: Fracción de la longitud nominal por debajo de la cual el brazo se cuenta como
#: «acortado de más». Es la puerta del segundo brazo de `S8`.
CLOSE_FRACTION = 0.5


class FollowCamera:
    """Órbita amortiguada alrededor de un objetivo, con el brazo acortado.

    El estado que conserva entre frames es el **punto focal suavizado**, no la
    posición del ojo: suavizar el ojo directamente acopla la amortiguación al
    acortado, y entonces una pared que aparece un frame deja la cámara volviendo
    despacio desde donde la empujó.

    Un `min_distance` numérico tiene prioridad sobre la pared. Con
    `min_distance=None` manda el primer impacto. El ojo se retira del impacto
    hasta `skin`, con un tope de la mitad del espacio disponible. Si la cara
    pasa por el foco, el brazo puede medir cero. Usar `forward` para la vista
    incluso cuando el ojo coincide con el foco.

    `probe_margin` prolonga la detección más allá del brazo. Permite
    anticipar paredes sin adelantar la respuesta física de la cámara.
    """

    __slots__ = (
        "_angles",
        "_close_frames",
        "_distance",
        "_focus",
        "_focus_height",
        "_frames",
        "_min_distance",
        "_obstacle_distance",
        "_offset",
        "_probe_limit",
        "_shortened",
        "_shortened_frames",
        "_skin",
        "_tau",
        "eye",
        "forward",
        "target",
        "up",
    )

    def __init__(
        self,
        *,
        distance: float = DEFAULT_DISTANCE,
        focus_height: float = DEFAULT_FOCUS_HEIGHT,
        tau: float = DEFAULT_TAU,
        min_distance: float | None = MIN_DISTANCE,
        skin: float = CONTACT_SKIN,
        probe_margin: float = 0.0,
    ) -> None:
        if min_distance is None:
            if not 0.0 < distance < math.inf:
                raise ValueError("distance debe ser positiva y finita sin mínimo rígido")
            if not 0.0 < skin < math.inf:
                raise ValueError("skin debe ser positivo y finito sin mínimo rígido")
        elif not (distance > min_distance > 0.0):
            raise ValueError(
                f"distance={distance} y min_distance={min_distance}: el brazo tiene que "
                "poder acortarse y su cota tiene que ser positiva, o una pared pegada al "
                "cuerpo mete la cámara dentro de él"
            )
        self._distance = float(distance)
        self._probe_limit = self._distance + float(probe_margin)
        if not 0 <= probe_margin < math.inf or (
            probe_margin and not math.isfinite(self._probe_limit)
        ):
            raise ValueError("probe_margin debe definir un alcance finito y no negativo")
        self._obstacle_distance = math.inf
        self._angles = None
        self._focus_height = float(focus_height)
        self._tau = float(tau)
        self._min_distance = None if min_distance is None else float(min_distance)
        self._skin = float(skin)
        self._focus: np.ndarray | None = None
        self._shortened = float(distance)
        self._frames = 0
        self._shortened_frames = 0
        self._close_frames = 0
        self.eye = np.zeros(3, dtype=np.float32)
        self.target = np.zeros(3, dtype=np.float32)
        self.up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        #: La direccion de vista **exacta y ya normalizada**, del ojo al foco.
        #: Se publica para que quien componga la matriz no tenga que sacarla
        #: restando `target - eye`, que es la cancelacion que `look_to`
        #: documenta. Medido: a escala de nivel (1e3-1e4 unidades) reconstruirla
        #: cuesta **0,02 grados**, o sea nada; a 1e6 son 0,86 y a 1e7 son 9,52.
        #: Asi que esto no arregla un fallo del regimen de juego -- evita una
        #: resta que no hace falta hacer, igual que `FlyCamera` ya hace.
        self.forward = np.array([0.0, 0.0, -1.0], dtype=np.float32)

    @property
    def focus(self) -> tuple[float, float, float] | None:
        """Foco amortiguado a precisión de simulación, sin exponer la vista mutable."""
        if self._focus is None:
            return None
        x, y, z = self._focus
        return float(x), float(y), float(z)

    @property
    def nominal_distance(self) -> float:
        """Longitud del brazo cuando nada estorba."""
        return self._distance

    @property
    def distance(self) -> float:
        """Longitud efectiva del brazo en el último frame."""
        return self._shortened

    @property
    def obstacle_distance(self) -> float:
        """Distancia al primer impacto del último rayo, o infinito sin detección."""
        return self._obstacle_distance

    @property
    def frames(self) -> int:
        """Frames actualizados. Es el denominador de los dos observables."""
        return self._frames

    @property
    def shortened_frames(self) -> int:
        """Frames en los que la geometría obligó a acortar el brazo."""
        return self._shortened_frames

    @property
    def close_frames(self) -> int:
        """Frames con el brazo por debajo de `CLOSE_FRACTION` del nominal.

        **Es lo que el criterio de «no atraviesa» tapa.** Una cámara que resuelve
        cada obstáculo pegándose a la nuca cumple el primer brazo de `S8` y es
        mala; sin este número las dos se leen igual.
        """
        return self._close_frames

    def reset(self, target) -> None:
        """Coloca el foco sin amortiguar. Para teletransportes y cambios de nivel.

        Sin esto, entrar en una sala nueva hace que la cámara recorra el nivel
        entero desde donde estaba, atravesando todo lo que haya en medio.
        """
        self._focus = np.asarray(target, dtype=np.float64).copy()
        self._focus[1] += self._focus_height
        self._obstacle_distance = math.inf

    def update(
        self,
        target,
        yaw: float,
        pitch: float,
        *,
        dt: float,
        grid: TriangleGrid | ScalarCollider | None,
    ) -> None:
        """Un frame de cámara. `yaw` y `pitch` en radianes.

        `grid=None` desactiva el acortado, y es **el sabotaje declarado de
        `S8`**: existe para que el criterio pueda medir cuántos frames quedarían
        bloqueados sin él, no como modo de uso.

        **Por eso no tiene valor por omisión.** Lo tuvo, y la revisión lo levantó:
        el sabotaje de un criterio no puede ser lo que sale por defecto, porque
        entonces quien olvide pasar la rejilla obtiene la cámara saboteada en
        silencio. Ahora hay que escribir `grid=None` para desactivarlo, que es un
        acto deliberado y se ve en el diff.
        """
        yaw, pitch = float(yaw), float(pitch)
        if not (math.isfinite(yaw) and math.isfinite(pitch)):
            raise ValueError(
                f"yaw={yaw} pitch={pitch}: un no-finito no lanzaba, hacía que la "
                f"normalización del brazo cayera al fallback y la cámara mirase al +Z "
                f"sin que nada lo dijera"
            )
        goal = np.asarray(target, dtype=np.float64).copy()
        goal[1] += self._focus_height
        if self._focus is None:
            self._focus = goal
        else:
            # Amortiguación exponencial, independiente del paso: con un factor
            # fijo por frame, el tacto de la cámara cambiaría con la tasa de
            # refresco y el mismo juego se sentiría distinto a 30 y a 60 Hz.
            alpha = 1.0 - math.exp(-dt / self._tau) if self._tau > 0.0 else 1.0
            self._focus += (goal - self._focus) * alpha

        if self._angles != (yaw, pitch):
            cp = math.cos(pitch)
            offset = np.array(
                [cp * math.sin(yaw), math.sin(pitch), cp * math.cos(yaw)], dtype=np.float64
            )
            norm = float(np.linalg.norm(offset))
            self._offset = offset / norm if norm > 0.0 else np.array([0.0, 0.0, 1.0])
            self._angles = (yaw, pitch)
        offset = self._offset

        hit = math.inf
        if isinstance(grid, ScalarCollider):
            hit = grid.ray_distance(self._focus, offset, self._probe_limit)
            self._obstacle_distance = hit
            if hit > self._distance:
                hit = math.inf
        elif grid is not None:
            hit = self._grid_hit(grid, self._probe_limit)
            self._obstacle_distance = hit
            if self._probe_limit > self._distance and math.isfinite(hit):
                # El lote devuelve float32 incluso en modo preciso. Si el
                # resultado redondea justo al extremo, decidir el contacto
                # con el límite original antes de retirar el ojo.
                if hit == float(np.float32(self._distance)):
                    hit = self._grid_hit(grid, self._distance)
                elif hit > self._distance:
                    hit = math.inf
        else:
            self._obstacle_distance = math.inf

        length = self._distance
        if math.isfinite(hit):
            if self._min_distance is None:
                length = hit - min(self._skin, hit * 0.5)
            else:
                length = max(self._min_distance, hit - self._skin)

        self._shortened = length
        self._frames += 1
        if length < self._distance - 1e-6:
            self._shortened_frames += 1
        if length < self._distance * CLOSE_FRACTION:
            self._close_frames += 1

        self.target = np.ascontiguousarray(self._focus, dtype=np.float32)
        self.eye = np.ascontiguousarray(self._focus + offset * length, dtype=np.float32)
        # `-offset` porque `offset` va del foco al ojo y la vista va al reves.
        # Ya esta normalizado arriba, asi que aqui no se vuelve a normalizar:
        # normalizar dos veces no mejora nada y esconde de donde sale el vector.
        self.forward = np.ascontiguousarray(-offset, dtype=np.float32)

    def _grid_hit(self, grid: TriangleGrid, limit: float) -> float:
        distances, _ = raycast(
            grid,
            self._focus[None, :],
            self._offset[None, :],
            limit,
            precise=self._min_distance is None,
        )
        return float(distances[0])
