"""Decodificar audio desde fichero (L2) — subsistema 68, criterio `S9`.

El mezclador de la Fase 10 es bueno —anillo de ocho bloques, mezcla fuera del
callback, panoramización medida contra la ley analítica— y hasta hoy **no tenía
de qué comer**: se alimentaba de arrays de numpy sintetizados. En todo el árbol
del motor no había ni un `.wav`.

Esto lo arregla, sobre el módulo `wave` de la biblioteca estándar. **Cero
dependencias nuevas, y eso no es elegancia sino norma**: la lista blanca del
Nivel A de la Constitución §2 es cerrada, y ampliarla exige enmienda. Por eso
aquí hay WAV y no OGG — Vorbis pediría una dependencia, es decisión del director,
y queda declarado como fuera de alcance en el §1 del diseño en vez de omitido.

## Las dos cosas que hay que declarar, y por qué

El panel encontró que `Voice.__init__` hace `np.ascontiguousarray(onda).reshape(-1)`.
Un estéreo `(n, 2)` entra **aplanado e intercalado**: suena al doble de
frecuencia y con los canales alternados, **sin excepción y sin contador**. El
módulo valida NaN en azimut y ganancia pero no la forma de la onda. Así que:

- **Escala**: PCM de 16 bits a float32 dividiendo por **32768**, no por 32767.
  Las dos son defendibles y el criterio `S9` dice «bit-idéntico contra una
  referencia», así que sin fijarla la frase no tiene contenido. Se elige 32768
  porque hace que el rango del entero con signo caiga exactamente en [−1, 1) sin
  que ningún valor se salga.
- **Downmix**: estéreo a mono por **media de canales**. El mezclador es mono por
  voz y panoramiza él; conservar dos canales aquí sería mezclar dos veces.

Y la forma se **valida**: un fichero cuyo formato no se sabe decodificar lanza en
vez de producir ruido plausible.

## La frecuencia no se remuestrea: se exige

`Voice` no sabe a qué frecuencia se grabó su onda; el anillo y el dispositivo
corren a 48 kHz. Un WAV a 44,1 kHz reproducido a 48 suena un **8,8 % agudo** y no
hay contador que lo diga — es exactamente la clase de fallo mudo que este
proyecto lleva veinte fases persiguiendo. `load_wav` lo comprueba y lanza.

Remuestrear sería la otra respuesta y es trabajo de otra fase: pide un filtro y
su criterio de calidad, no un `np.interp` escondido en un cargador.
"""

import wave

import numpy as np

from engine.audio.mixer import FRECUENCIA

#: Divisor de la conversión de PCM de 16 bits a float32. **Declarado**: con
#: 32767 el criterio de identidad de `S9` cambia de veredicto.
INT16_SCALE = 32768.0

#: Divisor y desplazamiento del PCM de 8 bits, que en WAV es **sin signo**.
INT8_OFFSET = 128.0
INT8_SCALE = 128.0


class UnsupportedAudioFormat(ValueError):
    """El fichero tiene un formato que este decodificador no sabe leer.

    Lanza en vez de aproximar. Un decodificador que interpreta mal la anchura de
    muestra no produce silencio: produce **ruido plausible**, que es lo que
    consigue que nadie mire el cargador durante meses.
    """


class SampleRateMismatch(ValueError):
    """La frecuencia del fichero no es la del mezclador.

    Reproducir 44.100 muestras por segundo a 48.000 sube el tono un 8,8 % y
    ningún contador del anillo se entera.
    """


def _pcm_to_float32(raw: bytes, sample_width: int) -> np.ndarray:
    """Bytes crudos a float32 en [−1, 1), según la anchura de muestra.

    El orden de bytes es **little-endian explícito** (`<i2`, `<f4`) y no el
    nativo. En esta máquina coinciden, así que usar el nativo pasaría todos los
    tests y rompería el día que el motor corriera en un equipo big-endian. Es
    además el sabotaje que `S9` declara, y solo separa si aquí hay una decisión
    que sabotear.
    """
    if sample_width == 2:
        return np.frombuffer(raw, dtype="<i2").astype(np.float32) / np.float32(INT16_SCALE)
    if sample_width == 1:
        values = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
        return (values - np.float32(INT8_OFFSET)) / np.float32(INT8_SCALE)
    if sample_width == 4:
        return np.frombuffer(raw, dtype="<f4").astype(np.float32)
    raise UnsupportedAudioFormat(
        f"anchura de muestra de {sample_width} bytes: este decodificador lee PCM de "
        f"1 y 2 bytes y float de 4. Los 3 bytes (24 bits) quedan fuera a propósito, "
        f"porque numpy no tiene un dtype para ellos y desempaquetarlos a mano sin "
        f"criterio de prueba sería adivinar"
    )


def to_mono(samples: np.ndarray, channels: int) -> np.ndarray:
    """Mezcla los canales a uno solo por media. Contrato del mezclador.

    Se hace aquí y no en `Voice` porque el mezclador **panoramiza él**: una voz
    es mono por definición y su posición en el estéreo la decide la ley de
    panorama contra el oyente. Conservar los canales del fichero sería mezclar
    dos veces y perder la posición.
    """
    if channels < 1:
        raise UnsupportedAudioFormat(f"un fichero con {channels} canales no es audio")
    if channels == 1:
        return np.ascontiguousarray(samples, dtype=np.float32)
    if samples.size % channels:
        raise UnsupportedAudioFormat(
            f"{samples.size} muestras no son múltiplo de {channels} canales: "
            f"el fichero está truncado y aplanarlo sonaría a canales alternados"
        )
    return np.ascontiguousarray(samples.reshape(-1, channels).mean(axis=1), dtype=np.float32)


def load_wav(path, *, expected_rate: int | None = FRECUENCIA) -> tuple[np.ndarray, int]:
    """Lee un WAV y devuelve `(onda mono float32, frecuencia)`.

    `expected_rate=None` desactiva la comprobación de frecuencia, que es lo que
    necesita un banco que quiera medir el desajuste; el valor por omisión es la
    frecuencia del mezclador, porque el modo de fallo que se evita es silencioso.
    """
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())

    if expected_rate is not None and rate != expected_rate:
        raise SampleRateMismatch(
            f"el fichero va a {rate} Hz y el mezclador a {expected_rate}: "
            f"reproducirlo sin remuestrear lo subiría un "
            f"{100.0 * (expected_rate / rate - 1.0):.1f} % de tono sin que ningún "
            f"contador lo dijera"
        )

    mono = to_mono(_pcm_to_float32(raw, sample_width), channels)
    if mono.size == 0:
        raise UnsupportedAudioFormat("el fichero no tiene ni una muestra")
    return mono, rate


def save_wav(path, samples: np.ndarray, *, rate: int = FRECUENCIA, channels: int = 1) -> None:
    """Escribe un WAV de 16 bits. Existe para los bancos, y se declara.

    Sin un escritor, el criterio `S9` necesitaría un fichero binario versionado
    en el repositorio, y entonces la referencia contra la que se compara sería
    **el propio fichero** en vez de una señal conocida: el criterio pasaría a
    medir que el decodificador no ha cambiado, no que decodifica bien.
    """
    data = np.asarray(samples, dtype=np.float32)
    if channels > 1:
        data = data.reshape(-1, channels)
    pcm = np.clip(np.rint(data.reshape(-1) * INT16_SCALE), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
