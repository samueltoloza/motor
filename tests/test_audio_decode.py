"""Criterio `S9` de la Fase 20: un WAV suena, con la referencia declarada.

El diseño v1 pedía «decodificado bit-idéntico contra una referencia» sin decir
cuál, y el panel señaló que la frase estaba vacía: de int16 a float32 la escala
es una elección —`/32768` contra `/32767`— y las dos son defendibles, así que sin
fijarla el criterio no tiene contenido. Aquí está fijada en
`engine.audio.decode.INT16_SCALE`.

Y el sabotaje del v1 atacaba **aguas abajo del decodificador**: desalineaba el
índice de lectura de `Voice`, que no cambia ni un bit de lo que el decodificador
produjo ni provoca underruns —los cuenta `AudioRing.pop` por hambre del anillo—.
El sabotaje correcto está en el decodificador, y es el orden de bytes.

**El número del criterio es de banco.** `S9` pide 600 frames, que a 60 Hz son
diez segundos de reloj; aquí se corre 1,2 s como el resto de la batería de audio,
que es lo que el CI puede pagar.
"""

import threading
import time

import numpy as np
import pytest

from engine.audio import BLOQUE, FRECUENCIA, AudioRing, Mixer, NullDevice, Voice
from engine.audio.decode import (
    INT16_SCALE,
    SampleRateMismatch,
    UnsupportedAudioFormat,
    load_wav,
    save_wav,
    to_mono,
)


def _senal(n: int = BLOQUE * 16, freq: float = 440.0) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / FRECUENCIA
    return (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


#: **La escala, escrita aquí como literal y no importada.** Compartir
#: `INT16_SCALE` con el módulo juzgado hacía que el criterio no midiera nada: el
#: escritor multiplica por ella y el lector divide por ella, así que el viaje la
#: cancela. La revisión lo demostró cambiando la constante a **1000,0** y viendo
#: los 19 tests pasar — con un WAV ajeno, el pico salía **×32,8**.
ESCALA_DECLARADA = 32768.0


def _referencia(x: np.ndarray) -> np.ndarray:
    """Lo que la escala declarada tiene que devolver, con el número escrito aquí."""
    return (np.clip(np.rint(x * ESCALA_DECLARADA), -32768, 32767) / ESCALA_DECLARADA).astype(
        np.float32
    )


class TestS9Decodificador:
    def test_un_wav_ajeno_se_decodifica_con_la_escala_declarada(self, tmp_path) -> None:
        """El brazo que hace falsable la escala: un fichero que no escribió el módulo.

        Se construye con `wave` a mano, con valores int16 **elegidos**, y se
        compara contra `valor / 32768` con el 32768 escrito en el test. Así el
        criterio mide la conversión y no que el escritor y el lector del propio
        módulo sean inversos — que es lo único que medía antes.
        """
        import struct
        import wave

        valores = [0, 16384, -16384, 32767, -32768, 1, -1]
        ruta = tmp_path / "ajeno.wav"
        with wave.open(str(ruta), "wb") as h:
            h.setnchannels(1)
            h.setsampwidth(2)
            h.setframerate(FRECUENCIA)
            h.writeframes(b"".join(struct.pack("<h", v) for v in valores))

        onda, _ = load_wav(ruta)
        esperado = np.array([v / ESCALA_DECLARADA for v in valores], dtype=np.float32)
        np.testing.assert_array_equal(onda, esperado)
        assert abs(float(onda[1]) - 0.5) < 1e-6, (
            f"16384/32768 tenía que dar 0,5 y dio {onda[1]}: la escala no es la declarada"
        )

    def test_identidad_bit_a_bit_contra_la_referencia(self, tmp_path) -> None:
        ruta = tmp_path / "tono.wav"
        original = _senal()
        save_wav(ruta, original)

        onda, rate = load_wav(ruta)

        assert rate == FRECUENCIA
        assert onda.dtype == np.float32
        np.testing.assert_array_equal(onda, _referencia(original))

    def test_el_sabotaje_del_orden_de_bytes_separa(self, tmp_path) -> None:
        """El sabotaje va **en el decodificador**, no aguas abajo de él.

        Leer las muestras en big-endian es el defecto que se comete de verdad al
        escribir un cargador —usar el dtype nativo en vez del declarado— y en
        esta máquina pasaría todos los tests hasta el día que el motor corriera
        en un equipo big-endian.
        """
        ruta = tmp_path / "tono.wav"
        original = _senal()
        save_wav(ruta, original)
        esperado = _referencia(original)

        import wave

        with wave.open(str(ruta), "rb") as fichero:
            crudo = fichero.readframes(fichero.getnframes())
        saboteado = np.frombuffer(crudo, dtype=">i2").astype(np.float32) / np.float32(INT16_SCALE)

        distintas = int((saboteado != esperado).sum())
        assert distintas > len(esperado) // 2, (
            f"el orden de bytes invertido solo cambió {distintas} de {len(esperado)} "
            "muestras: el sabotaje de S9 no estaría separando"
        )

    def test_un_estereo_sale_mono_por_media_de_canales(self, tmp_path) -> None:
        """Y sale **mono correcto**, no aplanado e intercalado."""
        izq = _senal(BLOQUE * 4, 220.0)
        der = _senal(BLOQUE * 4, 660.0)
        entrelazado = np.empty(izq.size * 2, dtype=np.float32)
        entrelazado[0::2] = izq
        entrelazado[1::2] = der

        ruta = tmp_path / "estereo.wav"
        save_wav(ruta, entrelazado, channels=2)
        onda, _ = load_wav(ruta)

        assert onda.size == izq.size, (
            f"el estéreo salió con {onda.size} muestras y el fichero tiene "
            f"{izq.size} por canal: está aplanado, no mezclado"
        )
        esperado = (_referencia(izq) + _referencia(der)) / 2.0
        np.testing.assert_allclose(onda, esperado, atol=1e-6)

    def test_una_voz_rechaza_una_onda_de_dos_canales(self) -> None:
        """El corruptor silencioso que el panel levantó, ya cerrado.

        Hasta la Fase 20, `Voice.__init__` hacía un `.reshape(-1)` incondicional:
        un `(n, 2)` entraba aplanado e intercalado —al doble de frecuencia y con
        los canales alternados— **sin excepción y sin contador**. El módulo
        validaba NaN en azimut y ganancia, pero no la forma de la onda.
        """
        estereo = np.zeros((BLOQUE, 2), dtype=np.float32)
        estereo[:, 0] = 0.5
        with pytest.raises(ValueError, match="mono"):
            Voice(estereo)

        # Y el brazo que evita que la guarda sea demasiado celosa: una columna
        # única sí es mono y tiene que seguir entrando.
        Voice(np.full((BLOQUE, 1), 0.25, dtype=np.float32))

    def test_una_frecuencia_distinta_lanza_en_vez_de_sonar_agudo(self, tmp_path) -> None:
        """44.100 a 48.000 sube el tono un 8,8 % y ningún contador lo dice."""
        ruta = tmp_path / "cuarenta_y_cuatro.wav"
        save_wav(ruta, _senal(BLOQUE * 2), rate=44100)

        with pytest.raises(SampleRateMismatch, match="44100"):
            load_wav(ruta)

        # Con la comprobación desactivada se puede leer, que es lo que un banco
        # necesita para medir el desajuste en vez de tropezarse con él.
        onda, rate = load_wav(ruta, expected_rate=None)
        assert rate == 44100
        assert onda.size == BLOQUE * 2

    def test_un_formato_desconocido_lanza_en_vez_de_aproximar(self) -> None:
        """Un decodificador que adivina la anchura produce ruido plausible."""
        from engine.audio.decode import _pcm_to_float32

        with pytest.raises(UnsupportedAudioFormat, match="24 bits"):
            _pcm_to_float32(b"\x00" * 12, 3)

        with pytest.raises(UnsupportedAudioFormat, match="canales"):
            to_mono(np.zeros(7, dtype=np.float32), 2)


class TestS9Reproduccion:
    def test_un_wav_suena_sin_underruns(self, tmp_path) -> None:
        """La otra mitad de `S9`, y **con el dispositivo montado de verdad**.

        El diseño v1 no decía que el slice montase un dispositivo, y sin él
        `AudioRing.pop` no se llama nunca: `underruns` se queda en 0 **por
        construcción** y esa mitad del criterio no arbitra. `NullDevice` es
        exactamente la geometría del callback real —mismo plazo, mismo
        consumidor— y corre en CI, donde no hay tarjeta.
        """
        ruta = tmp_path / "tono.wav"
        save_wav(ruta, _senal(BLOQUE * 32))
        onda, _ = load_wav(ruta)

        anillo = AudioRing()
        dispositivo = NullDevice(anillo)
        mezclador = Mixer()
        mezclador.add(Voice(onda, azimut=15.0))

        # Cebar antes de abrir el flujo: sin esto los primeros underruns miden
        # el arranque, no el motor.
        while anillo.push(mezclador.mezclar()):
            pass

        dispositivo.start()
        fin = time.perf_counter() + 1.2
        while time.perf_counter() < fin:
            if not anillo.push(mezclador.mezclar()):
                time.sleep(0.0005)
        dispositivo.stop()

        assert dispositivo.bloques_consumidos > 100, (
            f"solo se consumieron {dispositivo.bloques_consumidos} bloques: "
            "el criterio no tuvo ocasión de fallar"
        )
        assert anillo.underruns == 0, f"{anillo.underruns} underruns con el WAV sonando"

    def test_el_brazo_nulo_del_criterio_de_underruns(self) -> None:
        """Sin alimentar el anillo, los underruns tienen que aparecer.

        Es lo que distingue «no hubo underruns» de «nadie pidió bloques». Sin
        este brazo, un `pop` que no se llama nunca se lee igual que un motor que
        llega siempre a tiempo.
        """
        anillo = AudioRing()
        dispositivo = NullDevice(anillo)
        dispositivo.start()
        time.sleep(0.3)
        dispositivo.stop()

        assert anillo.underruns > 0, (
            "el anillo sin alimentar no acusó ni un underrun: el contador no mide nada"
        )
        assert threading.active_count() >= 1
