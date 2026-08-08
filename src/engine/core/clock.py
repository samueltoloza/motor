"""Reloj de frame y estadísticas de tiempos (L1).

``FrameStats`` existe porque la Constitución §4 presupuesta en p99, no en
promedio: las pausas de GC solo se ven en el percentil.
"""

import time
from array import array


class FrameClock:
    """Mide el delta entre frames con clamp anti-espiral.

    El clamp evita la espiral de la muerte clásica: tras un stall (debugger,
    carga, pérdida de foco) un dt gigante haría que la simulación intentara
    ponerse al día con un paso enorme.
    """

    __slots__ = ("_last", "_max_dt", "frame_index", "last_raw_dt", "start_time")

    def __init__(self, max_dt: float = 0.25) -> None:
        if max_dt <= 0.0:
            raise ValueError("max_dt debe ser positivo")
        now = time.perf_counter()
        self._max_dt = max_dt
        self._last = now
        self.start_time = now
        self.frame_index = 0
        self.last_raw_dt = 0.0

    def tick(self) -> float:
        """Avanza un frame y devuelve el dt en segundos (clampeado).

        El valor devuelto (clampeado) es para la simulación; el dt real del
        frame queda en ``last_raw_dt`` para telemetría. El clamp jamás debe
        entrar en las métricas p99: saturaría justo los stalls que la
        Constitución §4 exige capturar.
        """
        now = time.perf_counter()
        dt = now - self._last
        self._last = now
        self.frame_index += 1
        self.last_raw_dt = dt
        return dt if dt < self._max_dt else self._max_dt

    def restore(self, frame_index: int) -> None:
        """Coloca el contador de frames sin tocar el tiempo.

        Existe para cargar una partida. El contador **no** es telemetría: los
        sistemas trocean trabajo por ``ctx.frame`` —``frame % N`` para
        reconstruir la rejilla, turnos marcados con ``int(ctx.frame)``—, así que
        un mundo cargado que empieza en 0 ejecuta otra fase del troceado aunque
        el estado ECS sea bit-idéntico. Medido en el subcriterio conductual de
        C5 (Fase 10): restaurarlo baja la divergencia de 21 agentes de 400 a 15.

        No se tocan ``_last`` ni ``start_time``: el tiempo transcurrido de esta
        ejecución es de esta ejecución, y falsearlo contaminaría el dt del
        siguiente frame y las métricas p99 con el rato que costó cargar.
        """
        if frame_index < 0:
            raise ValueError("frame_index no puede ser negativo")
        self.frame_index = int(frame_index)

    def resync(self) -> None:
        """Re-sincroniza el reloj sin contar frame.

        Para descartar tiempo muerto (arranque, cargas, pausas) que no debe
        contaminar el dt del primer frame siguiente.
        """
        self._last = time.perf_counter()

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.start_time


class FrameStats:
    """Anillo de tiempos de frame con percentiles.

    Buffer preasignado (``array('d')``): registrar un frame no asigna memoria
    (Constitución §5). Calcular percentiles sí (ordena una copia) — es una
    operación de inspección, no de hot path.
    """

    __slots__ = ("_buf", "_capacity", "_count", "_next")

    def __init__(self, capacity: int = 600) -> None:
        if capacity <= 0:
            raise ValueError("capacity debe ser positiva")
        self._capacity = capacity
        self._buf = array("d", [0.0] * capacity)
        self._count = 0
        self._next = 0

    def record(self, frame_seconds: float) -> None:
        self._buf[self._next] = frame_seconds
        self._next += 1
        if self._next == self._capacity:
            self._next = 0
        if self._count < self._capacity:
            self._count += 1

    def __len__(self) -> int:
        return self._count

    def percentile(self, q: float) -> float:
        """Percentil ``q`` (0–100) de los últimos frames, en segundos."""
        if not 0.0 <= q <= 100.0:
            raise ValueError("q debe estar en [0, 100]")
        if self._count == 0:
            return 0.0
        data = sorted(self._buf[: self._count])
        idx = round(q / 100.0 * (self._count - 1))
        return data[idx]

    @property
    def p50_ms(self) -> float:
        return self.percentile(50.0) * 1e3

    @property
    def p99_ms(self) -> float:
        return self.percentile(99.0) * 1e3

    @property
    def fps_median(self) -> float:
        p50 = self.percentile(50.0)
        return 1.0 / p50 if p50 > 0.0 else 0.0
