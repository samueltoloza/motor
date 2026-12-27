"""Mezclador y anillo de bloques (L2) — subsistema 4 de la Fase 10.

La mezcla ocurre en un único productor, con numpy, y deja bloques en un
anillo preasignado. El callback del dispositivo solo copia. Esa separación es la
decisión central del ADR-0007 y sale de un número: un retenedor atómico del GIL
—`zlib.decompress` de 48 MiB— saca del plazo el **46,5 %** de los bloques, y
`json.loads` de 12,1 MB el **100 %**. Mezclar dentro del callback pondría cada
asignación de numpy y cada ciclo del GC en el camino de un chasquido.

El anillo **no bloquea nunca**. Cuando se vacía, el consumidor recibe silencio y
el contador sube. Repetir el último bloque sonaría mejor y haría el fallo
invisible; un fallo invisible no se arregla.
"""

import threading

import numpy as np

from engine.audio.panning import ganancias

#: Muestras por bloque. 256 a 48 kHz son 5,3333 ms de plazo (ADR-0007).
BLOQUE = 256
FRECUENCIA = 48000

#: Bloques del anillo. **Ocho, no cuatro, y el cambio lo trajo el slice.**
#:
#: El ADR-0007 fijó 4 razonando sobre el CONSUMIDOR: 21,3 ms contra un p99 de
#: despertar de ~1,0 ms son 13× de margen. El razonamiento estaba incompleto. Lo
#: que ataba el anillo era el **PRODUCTOR** original: el hilo del frame lo rellenaba una vez
#: por frame, así que la profundidad tiene que cubrir el **periodo del frame**
#: (16,7 ms a 60 Hz), no el plazo del bloque (5,3 ms). Con 21,3 ms quedan 4,6 ms
#: de holgura y cualquier frame largo —una lectura de textura, un pico de GC—
#: vacía el anillo.
#:
#: Medido sobre el slice completo de Gargantua, 60 frames con cinco pases
#: abiertos:
#:
#: | Profundidad | Duración | Underruns |
#: |---|---|---|
#: | 4 | 21,3 ms | **5,79 %** |
#: | 8 | 42,7 ms | **0,00 %** |
#: | 16 | 85,3 ms | 0,00 % |
#: | 32 | 170,7 ms | 0,00 % |
#:
#: Ocho es el primero que cierra, con 2,5× el periodo del frame. Sigue sin
#: cubrir un retenedor atómico del GIL —36 ms de p99 se comerían 7 bloques y
#: 1,7 s se comería el anillo 40 veces— y por eso **eso** es un invariante y no
#: un parámetro de sintonía.
PROFUNDIDAD = 8


class Voice:
    """Una fuente sonora: su onda, su azimut y si está viva.

    La onda es un array de mono; el azimut lo pone quien la coloca en el mundo.

    **Enmienda del subsistema 27 (Fase 11).** Aquí decía que no había curva de
    distancia «sin criterio que la mida». Ese criterio ya existe —C19: ley
    `1/d²` con `d₀ = 1,0`, error ≤ 1 % sobre una década, medido del búfer de
    salida— así que la curva entra, y entra con su medida detrás. La frase era
    condicional y la condición se cumplió.

    Una voz con `mundo` puesto calcula su ganancia de distancia contra el oyente
    del mezclador; una sin él conserva la `ganancia` que le pusieron, que es lo
    que hace que el criterio C4 de la Fase 10 —azimut y potencia constante— siga
    midiendo lo mismo que medía.
    """

    __slots__ = (
        "_block",
        "_stream",
        "azimut",
        "bucle",
        "ganancia",
        "onda",
        "posicion",
        "viva",
        "world_pos",
    )

    def __init__(
        self,
        onda: np.ndarray,
        *,
        azimut: float = 0.0,
        ganancia: float = 1.0,
        bucle: bool = True,
        world_pos: tuple[float, float, float] | None = None,
    ) -> None:
        onda = np.ascontiguousarray(onda, dtype=np.float32)
        if onda.ndim == 2 and onda.shape[1] == 1:
            onda = onda.reshape(-1)
        # Una voz es **mono por definición**: el mezclador panoramiza él contra
        # el oyente, así que dos canales aquí serían panoramizar dos veces.
        # Hasta la Fase 20 esto era un `.reshape(-1)` incondicional, y un
        # estéreo `(n, 2)` entraba **aplanado e intercalado** —al doble de
        # frecuencia y con los canales alternados— sin excepción y sin contador:
        # el módulo validaba NaN en azimut y ganancia, pero no la forma de la
        # onda. Lo levantó el panel de la Fase 20 leyendo este constructor.
        # Quien tenga varios canales los mezcla antes, con
        # `engine.audio.decode.to_mono`, que declara cómo.
        if onda.ndim != 1:
            raise ValueError(
                f"una voz es mono y esta onda tiene forma {onda.shape}: aplanarla "
                f"sonaría a canales alternados al doble de frecuencia. Pasa por "
                f"engine.audio.decode.to_mono, que declara la mezcla de canales"
            )
        self._stream = self._block = None
        self.onda = onda
        if self.onda.size == 0:
            raise ValueError("una voz sin muestras no es una voz")
        self._configure(azimut, ganancia, bucle, world_pos)

    @classmethod
    def from_stream(cls, stream, *, azimuth=0.0, gain=1.0, loop=False, world_pos=None):
        """La fuente pertenece al llamador. Una fuente por voz simultánea."""
        voice = cls.__new__(cls)
        voice.onda = None
        voice._stream = stream
        voice._block = np.empty(BLOQUE, dtype=np.float32)
        voice._configure(azimuth, gain, loop, world_pos)
        voice.posicion = stream.position
        return voice

    def _configure(self, azimuth, gain, loop, world_pos):
        # Finitud comprobada en la puerta: `np.clip` **no acota NaN**, así que
        # una sola voz con azimut NaN se llevaba la mezcla entera por delante
        # —medido: 512 de 512 muestras NaN con nueve voces buenas— con
        # `voces_activas=10`, `push=True`, `pop=True` y `underruns=0`. Silencio
        # absoluto sin que un solo contador lo delatara (hallazgo 19).
        self.azimut = float(azimuth)
        self.ganancia = float(gain)
        if not np.isfinite(self.azimut) or not np.isfinite(self.ganancia):
            raise ValueError(
                f"voz con azimut {azimuth} y ganancia {gain}: un no-finito "
                f"contamina la mezcla entera y ningún contador lo dice"
            )
        self.bucle = bool(loop)
        self.posicion = 0
        self.viva = True
        if world_pos is None:
            self.world_pos = None
        else:
            m = tuple(float(c) for c in world_pos)
            if len(m) != 3 or not all(np.isfinite(c) for c in m):
                raise ValueError(
                    f"posición de mundo {world_pos!r}: hacen falta tres coordenadas "
                    "finitas, y un no-finito contamina la mezcla entera"
                )
            self.world_pos = m

    def seek(self, frame):
        """Reposicionar la fuente y reactivar la voz si quedan muestras."""
        if self._stream is not None:
            self._stream.seek(frame)
            length = self._stream.frames
        else:
            length = self.onda.size
            if type(frame) is not int or not 0 <= frame <= length:
                raise ValueError("posición de voz inválida")
        self.posicion = frame
        self.viva = frame < length or self.bucle

    def leer(self, n: int) -> np.ndarray:
        """Muestras mono con ceros al terminar. En streaming se reutiliza el bloque."""
        if not self.viva:
            return np.zeros(n, dtype=np.float32)
        if self._stream is not None:
            if len(self._block) != n:
                self._block = np.empty(n, dtype=np.float32)
            self._stream.read_into(self._block, loop=self.bucle)
            self.posicion = self._stream.position
            self.viva = self.bucle or self.posicion < self._stream.frames
            return self._block
        salida = np.zeros(n, dtype=np.float32)
        escritas = 0
        while escritas < n and self.viva:
            resto = self.onda.size - self.posicion
            trozo = min(n - escritas, resto)
            salida[escritas : escritas + trozo] = self.onda[self.posicion : self.posicion + trozo]
            self.posicion += trozo
            escritas += trozo
            if self.posicion >= self.onda.size:
                if self.bucle:
                    self.posicion = 0
                else:
                    self.viva = False
        return salida


class AudioRing:
    """Anillo de bloques estéreo preasignados, sin bloqueo y con contadores.

    El productor es el hilo del frame; el consumidor, el callback del
    dispositivo. El candado protege dos enteros, no la mezcla: se toma y se
    suelta en microsegundos, y nunca envuelve trabajo de numpy.
    """

    __slots__ = ("_bloques", "_candado", "_escritos", "_leidos", "bloque", "underruns")

    def __init__(self, *, profundidad: int = PROFUNDIDAD, bloque: int = BLOQUE) -> None:
        if profundidad < 2:
            raise ValueError("un anillo de menos de dos bloques no amortigua nada")
        self.bloque = int(bloque)
        self._bloques = np.zeros((profundidad, self.bloque, 2), dtype=np.float32)
        self._escritos = 0
        self._leidos = 0
        self.underruns = 0
        self._candado = threading.Lock()

    @property
    def profundidad(self) -> int:
        return int(self._bloques.shape[0])

    @property
    def pendientes(self) -> int:
        with self._candado:
            return self._escritos - self._leidos

    def push(self, datos: np.ndarray) -> bool:
        """Escribe un bloque. `False` si el anillo está lleno (no se pisa nada).

        Lleno **no es un error**: significa que el consumidor va por detrás, y
        sobrescribir sonaría a chasquido igual que un hueco. El productor
        simplemente no adelanta trabajo que no cabe.
        """
        # La copia va **dentro** del candado. Fuera, el productor escribía la
        # ranura mientras el consumidor la leía tras dar la vuelta al anillo:
        # medido, 4 de 79.053 bloques (0,0051 %) con muestras de dos escrituras
        # distintas —un chasquido—, y hasta 0,27 % amplificando el régimen. En
        # el patrón real de la Fase 10 la tasa medida es cero, pero cero medido
        # no es cero garantizado, y el candado cuesta microsegundos en un hilo
        # que no es de tiempo real (hallazgo 10 de la revisión).
        with self._candado:
            if self._escritos - self._leidos >= self.profundidad:
                return False
            indice = self._escritos % self.profundidad
            self._bloques[indice] = datos
            self._escritos += 1
        return True

    def pop(self, salida: np.ndarray) -> bool:
        """Copia el bloque siguiente en `salida`. `False` y **silencio** si no hay.

        Esta es la ruta del callback: una copia y dos enteros. Ni asigna memoria
        ni toca el recolector.
        """
        with self._candado:
            if self._leidos >= self._escritos:
                self.underruns += 1
                salida[:] = 0.0
                return False
            indice = self._leidos % self.profundidad
            salida[:] = self._bloques[indice]
            self._leidos += 1
        return True


class Mixer:
    """Suma voces panoramizadas en bloques estéreo. Todo vectorizado.

    `voces_activas` es **observable publicado**, y no por completitud: el
    criterio C4 mide el azimut con **una sola voz**, porque dos voces de igual
    ganancia a ±45° decodifican −0,57° —error de 44,43°— y la mezcla no es
    invertible. Sin el contador, «midió mal» y «había dos voces» son la misma
    lectura.
    """

    __slots__ = ("_bloque", "_ley", "_salida", "bloques_mezclados", "listener", "voces")

    def __init__(self, *, bloque: int = BLOQUE, ley=ganancias, listener=None) -> None:
        self.voces: list[Voice] = []
        self._bloque = int(bloque)
        self._ley = ley
        #: Quién oye. Sin él, las voces con posición de mundo suenan como si no
        #: la tuvieran: es el estado en que el motor estuvo hasta la Fase 11, y
        #: por eso es el valor por omisión y no un error.
        self.listener = listener
        self._salida = np.zeros((self._bloque, 2), dtype=np.float32)
        self.bloques_mezclados = 0

    @property
    def voces_activas(self) -> int:
        return sum(1 for v in self.voces if v.viva)

    def add(self, voz: Voice) -> Voice:
        self.voces.append(voz)
        return voz

    def clear(self) -> None:
        self.voces.clear()

    def mezclar(self) -> np.ndarray:
        """Un bloque estéreo. Devuelve la **vista interna**, no una copia.

        Sin copia porque el destino inmediato es `AudioRing.push`, que sí copia:
        una copia intermedia por bloque serían 2 KiB de basura cada 5,3 ms, o sea
        trabajo para el recolector justo en el camino que no puede tenerlo.
        """
        self._salida[:] = 0.0
        for voz in self.voces:
            if not voz.viva:
                continue
            azimut = voz.azimut
            ganancia = voz.ganancia
            if voz.world_pos is not None and self.listener is not None:
                ganancia *= self.listener.gain_of(voz.world_pos)
                azimut = self.listener.azimuth_of(voz.world_pos)
            mono = voz.leer(self._bloque) * np.float32(ganancia)
            izquierda, right = self._ley(azimut)
            self._salida[:, 0] += mono * np.float32(izquierda)
            self._salida[:, 1] += mono * np.float32(right)
        self.bloques_mezclados += 1
        return self._salida


def tono(frecuencia: float, muestras: int, *, sr: int = FRECUENCIA) -> np.ndarray:
    """Seno de prueba. Periodo entero cuando se puede, para no medir el corte."""
    t = np.arange(muestras, dtype=np.float64) / sr
    return np.sin(2.0 * np.pi * frecuencia * t).astype(np.float32)


__all__ = [
    "BLOQUE",
    "FRECUENCIA",
    "PROFUNDIDAD",
    "AudioRing",
    "Mixer",
    "Voice",
    "tono",
]
