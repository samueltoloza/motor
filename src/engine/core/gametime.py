"""Tiempo de juego: pausa y escala (subsistema 28, criterio C20).

Separa **el tiempo del mundo** del tiempo de pared. El reloj de pared sigue
corriendo siempre —la interfaz se anima, la cámara se mueve, el audio suena— y
el del juego se puede detener y escalar.

## La pausa NO es `dt = 0`

Está medido por el panel y es el hallazgo que obliga a partir el `Schedule`: con
`dt = 0` los sistemas **sí se ejecutan**, los datos no se mueven ni un bit, y el
checksum del mundo **cambia igualmente** —versiones 2 → 62 en 60 frames—, porque
declarar `write=` incrementa la versión de la tabla al entregarla y las
versiones viajan en el checksum. O sea: `dt = 0` parece una pausa, no lo es, y
el criterio C20 lo caza.

La pausa de verdad es **no ejecutar los sistemas de simulación**, que es lo que
permite `SystemPhase` (`engine.ecs.systems`) y el parámetro `phases` de
`Schedule.run`.

## Paso fijo acumulado, y por qué la escala así es bit-idéntica

`advance()` acumula `dt_de_pared × escala` y devuelve **cuántos pasos completos**
de `fixed_dt` caben. Cada paso vale exactamente `fixed_dt`, siempre el mismo
float, así que 120 frames a escala 0,5 producen los mismos 60 pasos que 60
frames a escala 1 — **bit a bit**, no «dentro de 10⁻⁶».

Esa distinción la dejó el panel por escrito: una tolerancia de 10⁻⁶ no
corresponde a ninguna implementación posible, porque o los pasos son el mismo
número o son números distintos. Con paso variable escalado (`dt × 0,5` entregado
tal cual) los pasos serían distintos y la identidad se perdería; de ahí que el
paso sea **fijo** y la escala actúe sobre el acumulador y no sobre el paso.

## El contador de frame que se guarda es el de SIMULACIÓN

Decisión que el panel dejó abierta y que aquí se toma: en pausa, `sim_frame` se
congela y `wall_frame` no. `save_game` guarda el de simulación, que es el que la
Fase 10 demostró que hace falta para reproducir el comportamiento —restaurarlo
bajó C5(d) de 21/400 a 15/400 y las acciones distintas de 2 a 0—. Guardar el de
pared reintroduciría esa divergencia con otro nombre.
"""

import math
import operator
from dataclasses import dataclass, field
from numbers import Real

#: Paso de simulación por omisión. El mismo que fija el criterio C12 para la
#: caída libre: dos pasos fijos distintos en el mismo motor serían dos físicas.
FIXED_DT = 1.0 / 60.0

#: Cota de pasos por llamada. Sin ella, un parón de la aplicación —minimizar la
#: ventana, un `breakpoint`, una carga larga— acumula segundos y el frame
#: siguiente intenta ponerse al día con cientos de pasos, que tarda más todavía
#: y realimenta el problema. Es la «espiral de la muerte» clásica, y la salida
#: es admitir que el tiempo se perdió en vez de fingir que se recupera.
MAX_STEPS = 8


def _interval(value) -> float:
    if type(value) is float:
        return value
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("el intervalo debe ser numérico")
    try:
        return float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError("intervalo fuera de rango") from error


def _counter(value) -> int:
    try:
        index = operator.index(value)
    except TypeError as error:
        raise ValueError("se esperaba un índice entero") from error
    if isinstance(value, bool) or index < 0:
        raise ValueError("el índice debe ser un entero no negativo")
    return index


@dataclass(slots=True)
class GameClock:
    """El reloj del mundo. Pausa, escala y paso fijo acumulado."""

    fixed_dt: float = FIXED_DT
    #: Multiplicador del tiempo de juego. 0 no es pausa: es escala cero, y la
    #: diferencia importa porque con escala cero los sistemas de simulación
    #: **no corren** por falta de pasos, pero `paused` sigue siendo `False` y
    #: la interfaz puede distinguir «a cámara lenta parada» de «en pausa».
    scale: float = 1.0
    paused: bool = False
    #: Frames de SIMULACIÓN ejecutados. Se congela en pausa. Es el que viaja en
    #: la partida.
    sim_frame: int = 0
    #: Frames de pared. No se congela nunca.
    wall_frame: int = 0
    #: Pasos que la cota descartó. **Publicado**: un frame que pierde tiempo sin
    #: decirlo se diagnostica como «la física va lenta», que es el sitio
    #: equivocado donde mirar.
    dropped_steps: int = 0
    #: Cada llamada a resume descarta la fracción. Permite a una vista
    #: detectar una pausa completa aunque no se dibujara durante ella.
    resume_count: int = field(default=0, init=False, repr=False, compare=False)
    _acc: float = field(default=0.0, repr=False)
    _pending_step: bool = field(default=False, init=False, repr=False)
    _managed: bool = field(default=False, init=False, repr=False, compare=False)
    _remaining: int = field(default=-1, init=False, repr=False)

    def __post_init__(self) -> None:
        self.sim_frame = _counter(self.sim_frame)
        self.wall_frame = _counter(self.wall_frame)
        self.dropped_steps = _counter(self.dropped_steps)
        self.fixed_dt = _interval(self.fixed_dt)
        if not math.isfinite(self.fixed_dt) or self.fixed_dt <= 0.0:
            raise ValueError(f"fixed_dt={self.fixed_dt}: el paso debe ser positivo y finito")

    @property
    def interpolation_fraction(self) -> float:
        """Peso del paso actual al dibujar entre los dos últimos pasos completos.

        Leerlo no consume tiempo. En pausa se conserva el resto hasta reanudar.
        Si se redujo el paso después de avanzar, se limita el peso a uno.
        """
        fixed_dt = float(self.fixed_dt)
        if not math.isfinite(fixed_dt) or fixed_dt <= 0.0:
            raise ValueError(f"fixed_dt={self.fixed_dt}: el paso debe ser positivo y finito")
        return min(1.0, self._acc / fixed_dt)

    def advance(self, wall_dt: float) -> int:
        """Consume `wall_dt` de pared. Devuelve **cuántos pasos fijos** correr.

        El acumulador NO se toca en pausa. Acumular durante la pausa y soltarlo
        de golpe al reanudar es el otro fallo clásico: el juego da un salto
        proporcional a lo que duró el menú.
        """
        if self._managed:
            raise RuntimeError("el motor conduce este reloj, usa request_step() durante la pausa")
        steps = self._plan(wall_dt)
        self.sim_frame += steps
        return steps

    @property
    def in_frame(self) -> bool:
        return self._remaining >= 0

    @property
    def remaining_steps(self) -> int:
        """Pasos por confirmar de esta tanda, incluido el que se está ejecutando."""
        return max(0, self._remaining)

    def request_step(self) -> None:
        """Solicitar exactamente un paso para la próxima iteración en pausa."""
        if not self.paused or self._pending_step:
            raise ValueError("se requiere una pausa sin otro paso pendiente")
        self._pending_step = True

    def acquire(self) -> _ClockDriver:
        """Reservar la conducción hasta el cierre. Pausa y escala siguen disponibles."""
        return _ClockDriver(self)

    @staticmethod
    def wall_interval(value: float) -> float:
        """Validar el intervalo antes de sondear la ventana o despachar controles."""
        interval = _interval(value)
        if not math.isfinite(interval) or interval < 0.0:
            raise ValueError("el intervalo de pared debe ser finito y no negativo")
        return interval

    def _plan(self, wall_dt: float) -> int:
        if self.in_frame:
            raise RuntimeError("ya hay una iteración de simulación en curso")
        # Los escalares de NumPy pueden reducir la precisión del acumulador
        # completo incluso al multiplicar por una escala de 1.
        wall_dt = self.wall_interval(wall_dt)
        scale = _interval(self.scale)
        fixed_dt = _interval(self.fixed_dt)
        if not math.isfinite(fixed_dt) or fixed_dt <= 0.0:
            raise ValueError(f"fixed_dt={self.fixed_dt}: el paso debe ser positivo y finito")
        if not math.isfinite(scale):
            raise ValueError("la escala de tiempo debe ser finita")
        # **F3.** La misma guarda que la de arriba, que faltaba. Con `scale < 0`
        # el acumulador se hace negativo, `int()` trunca hacia cero y `advance`
        # devuelve pasos **negativos**: medido con escala −1 y 120 frames, pasos
        # min/max −1/−1, suma −120 y `sim_frame = −90`, con `dropped_steps` a 0 y
        # **cero pasos realmente corridos**. O sea una congelación silenciosa con
        # el contador de simulación retrocediendo.
        #
        # Se rechaza en vez de saturarse a 0 porque «tiempo hacia atrás» no es un
        # modo del motor: `pause()` y `scale = 0` ya expresan «no avanzar», y una
        # escala negativa solo puede venir de un cálculo equivocado.
        if scale < 0.0:
            raise ValueError(
                f"scale={self.scale}: la escala de tiempo no puede ser negativa. "
                "Para detener la simulación, usa `pause()` o `scale = 0`"
            )
        if self._pending_step:
            if not self.paused:
                raise ValueError("hay un paso pendiente fuera de pausa")
            self._pending_step = False
            self.wall_frame += 1
            return 1
        if self.paused or scale == 0.0:
            self.wall_frame += 1
            return 0

        accumulated = self._acc + wall_dt * scale
        ticks = accumulated / fixed_dt
        if not math.isfinite(ticks):
            raise ValueError("el intervalo escalado desborda el reloj")
        # A 144 Hz la suma puede quedar a unas ULP del entero y retrasar
        # un paso completo. El margen se expresa en pasos, no en segundos.
        steps = int(ticks + 1e-12)
        self.wall_frame += 1
        if steps > MAX_STEPS:
            self.dropped_steps += steps - MAX_STEPS
            steps = MAX_STEPS
            # El acumulador se VACÍA, no se deja con el resto: dejarlo mantiene
            # la deuda y el frame siguiente vuelve a topar con la cota, para
            # siempre. Se admite que ese tiempo se perdió.
            self._acc = 0.0
        else:
            self._acc = max(0.0, accumulated - steps * fixed_dt)
        return steps

    def step_once(self) -> int:
        """Autoriza un paso fijo explícito manteniendo la pausa y la escala.

        Consume un ciclo de pared sin incorporar la demora de la inspección.
        Como en cualquier pausa, la reanudación descarta la fracción anterior.
        """
        if not self.paused:
            raise ValueError("sólo se permite un paso suelto con el reloj en pausa")
        if self._pending_step:
            raise ValueError("ya hay un paso pendiente")
        self.advance(0.0)
        self.sim_frame += 1
        return 1

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        """Reanuda **sin deuda**: lo que pasó durante la pausa no se recupera."""
        self.paused = False
        self._pending_step = False
        self._acc = 0.0
        self.resume_count += 1

    def restore(self, sim_frame: int, *, reset_pending: bool = False) -> None:
        """Restaura el contador de simulación de una partida cargada.

        Conserva el índice de pared. Al cargar una partida, `reset_pending`
        descarta la fracción y las solicitudes de la sesión anterior.
        """
        if self.in_frame:
            raise RuntimeError("no se puede restaurar durante la simulación")
        self.sim_frame = _counter(sim_frame)
        if reset_pending:
            self._acc = 0.0
            self._pending_step = False


class _ClockDriver:
    """Reserva exclusiva del reloj durante la sesión del motor."""

    __slots__ = ("_clock", "_hold", "_resume_count")

    def __init__(self, clock: GameClock) -> None:
        if clock._managed:
            raise RuntimeError("el reloj ya tiene un conductor")
        clock._managed = True
        self._clock = clock
        self._hold = clock.paused or clock.scale == 0
        self._resume_count = clock.resume_count

    def begin_frame(self, wall_dt: float) -> int:
        """Calcular cuántos pasos admite la iteración sin acreditarlos."""
        clock = self._clock
        if clock is None:
            raise RuntimeError("el conductor ya se cerró")
        clock._remaining = clock._plan(wall_dt)
        if self._resume_count != clock.resume_count:
            self._hold = True
            self._resume_count = clock.resume_count
        return clock._remaining

    def commit_step(self) -> None:
        """Solo el conductor confirma la barrera de cada paso completado."""
        clock = self._clock
        if clock is None or clock._remaining <= 0:
            raise RuntimeError("no quedan pasos de simulación por confirmar")
        clock._remaining -= 1
        clock.sim_frame += 1
        self._hold = False

    @property
    def presentation_fraction(self) -> float:
        """Mantener la muestra actual al salir de pausa hasta tener otra nueva."""
        clock = self._clock
        if clock.paused or clock.scale == 0:
            self._hold = True
        return 1.0 if self._hold else clock.interpolation_fraction

    def finish_batch(self) -> None:
        """El juego terminó. El resto de la tanda ya no corresponde a esta partida."""
        clock = self._clock
        if clock is None or not clock.in_frame:
            raise RuntimeError("no hay una tanda abierta")
        clock._remaining = 0

    def end_frame(self) -> None:
        clock = self._clock
        if clock is None or not clock.in_frame:
            raise RuntimeError("no hay una iteración de simulación abierta")
        clock.dropped_steps += clock._remaining
        clock._remaining = -1

    def close(self) -> None:
        if self._clock is not None:
            if self._clock.in_frame:
                self.end_frame()
            self._clock._managed = False
            self._clock = None


__all__ = ["FIXED_DT", "MAX_STEPS", "GameClock"]
