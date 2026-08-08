"""Criterio C4 de la Fase 10 — audio espacial.

El criterio falla si (a) el azimut recuperado del búfer de salida se desvía más
de **1°** del real **sobre el arco frontal `[−90°, +90°]`**; (b) no se publican
los *underruns*; o (c) el hilo de audio bloquea la simulación de forma medible.
El sabotaje declarado es **invertir el panorama**: un instrumento que mide
magnitud y no signo no lo caza.

Las cuatro cosas que la enmienda E6 del panel exige, y dónde están:

- **Dominio declarado** `[−90°, +90°]` — con dos canales hay un grado de
  libertad y el azimut tiene dos. Medido por el panel: error de 90,00° a azimut
  135 y **180,00°** a 180. No hay umbral que haga cumplible el círculo completo.
- **Decodificador de teoría cerrada, con test de que las dos convenciones NO
  coinciden** — `test_una_ley_rota_leida_con_su_propio_decodificador_miente`.
- **Una sola voz para el azimut**, y subcriterio de mezcla aparte con el
  contador publicado.
- **Brazo nulo obligatorio para los *underruns***, porque el suelo de esta
  máquina no es estacionario.

Todo corre **sin tarjeta de sonido**: `NullDevice` reproduce la geometría del
callback real —mismo plazo, mismo consumidor— y `engine.audio` no importa
`sounddevice` hasta abrir el flujo.

Números medidos en esta máquina (bloque de 256 a 48 kHz = plazo de 5,3333 ms):

| Medida | Valor |
|---|---|
| Azimut **por el búfer**, peor error sobre 37 puntos de `[−90°, +90°]` | **4,06 × 10⁻⁶°** |
| Azimut por el camino analítico (no es lo que mide el criterio) | 1,42 × 10⁻¹⁴° |
| Potencia total de la ley sana | **0,000000 dB** de variación |
| Agujero de potencia de la ley lineal (sabotaje) | **3,0103 dB** |
| *Underruns* con el motor alimentando | **0 de 226 bloques** (3 corridas) |
| *Underruns* del **brazo nulo** (nadie alimenta) | **100 %** |
| Retraso del despertar, p50 / p99 | 0,48 / **1,03–1,29 ms** |
| Coste del hilo de audio sobre la simulación (mediana) | **+0,5 % a +5,4 %** |

El coste sobre la simulación se publica con su matiz: en la **mediana** es del
orden de la dispersión de la máquina, pero el **p90 sí se ensancha** (1,56–1,73
ms con audio contra 1,19–1,35 sin él). El GIL se cruza 225 veces por segundo
para copiar 2 KiB y eso se ve en la cola, no en el centro.
"""

import threading
import time

import numpy as np
import pytest

from engine.audio import (
    BLOQUE,
    FRECUENCIA,
    AudioRing,
    Mixer,
    NullDevice,
    Voice,
    azimut_de_bloque,
    azimut_de_ganancias,
    ganancias,
    ganancias_lineales,
    potencia_db,
    tono,
)

#: El dominio declarado, **como literales y no importado del módulo**. Con las
#: constantes importadas, cambiar `AZIMUT_MAX` de 90 a 60 dejaba los quince
#: tests en verde pese a que la ley pasa de L=0,2588/R=0,9659 a L=0/R=1 en el
#: extremo: el banco verificaba el dominio contra sí mismo (hallazgo 13 de la
#: revisión). El ADR-0007 declara ±90°, así que ±90° es lo que se escribe aquí.
ARCO_DECLARADO = (-90.0, 90.0)

AZIMUTES = np.linspace(*ARCO_DECLARADO, 37)  # cada 5°
PUERTA_GRADOS = 1.0
PUERTA_POTENCIA_DB = 0.5


def _bloque_de(azimut: float, *, ley=ganancias, ganancia: float = 1.0) -> np.ndarray:
    """Un bloque con **una sola voz**. La mezcla tiene su propio subcriterio."""
    mezclador = Mixer(ley=ley)
    mezclador.add(Voice(tono(440.0, BLOQUE * 4), azimut=azimut, ganancia=ganancia))
    assert mezclador.voces_activas == 1
    return mezclador.mezclar().copy()


class TestCriterioC4Azimut:
    def test_a_el_azimut_se_recupera_del_buffer_dentro_de_un_grado(self) -> None:
        """Cláusula (a) sobre el arco frontal, leyendo **la salida**."""
        errores = []
        for az in AZIMUTES:
            leido = azimut_de_bloque(_bloque_de(float(az)))
            errores.append(abs(leido - float(az)))
        peor = max(errores)
        assert peor <= PUERTA_GRADOS, f"peor error {peor:.4f}° (puerta {PUERTA_GRADOS}°)"

    def test_la_potencia_total_es_constante(self) -> None:
        """El subcriterio que separa la ley sana de la rota.

        Sin él, una ley lineal leída con su propio decodificador da 0° de error
        y pasaría el criterio del azimut entero.
        """
        izquierda, derecha = ganancias(AZIMUTES)
        db = potencia_db(izquierda, derecha)
        assert float(np.max(db) - np.min(db)) <= PUERTA_POTENCIA_DB

    def test_la_ley_lineal_tiene_su_agujero_de_potencia(self) -> None:
        """Y se publica el número: es la razón de que la ley sea seno-coseno."""
        izquierda, derecha = ganancias_lineales(AZIMUTES)
        db = potencia_db(izquierda, derecha)
        caida = float(np.max(db) - np.min(db))
        assert caida > PUERTA_POTENCIA_DB * 4, f"la ley lineal solo cae {caida:.4f} dB"

    def test_una_ley_rota_leida_con_su_propio_decodificador_miente(self) -> None:
        """**El test que exige que las dos convenciones NO coincidan.**

        Una ley lineal leída con *su* decodificador da 0,000° de error sobre todo
        el barrido: sería un criterio de azimut aprobado por un sistema que
        suena mal. Leída con el decodificador del motor —derivado de la ley de
        potencia constante— se desvía, y esa desviación es lo que hace del
        criterio una prueba y no un espejo.
        """

        def decodificador_lineal(izquierda, derecha):
            total = np.asarray(izquierda) + np.asarray(derecha)
            t = np.asarray(derecha) / np.maximum(total, 1e-12)
            return ARCO_DECLARADO[0] + t * (ARCO_DECLARADO[1] - ARCO_DECLARADO[0])

        izquierda, derecha = ganancias_lineales(AZIMUTES)
        propio = decodificador_lineal(izquierda, derecha)
        del_motor = azimut_de_ganancias(izquierda, derecha)

        error_propio = float(np.max(np.abs(propio - AZIMUTES)))
        error_cruzado = float(np.max(np.abs(del_motor - AZIMUTES)))
        assert error_propio < 1e-9, (
            f"ni siquiera el espejo cierra ({error_propio:.2e}°): el test no demuestra nada"
        )
        assert error_cruzado > PUERTA_GRADOS * 4, (
            f"las dos convenciones coinciden dentro de {error_cruzado:.4f}°: el "
            f"decodificador está ajustado a la ley en vez de derivado de ella"
        )

    def test_sabotaje_panorama_invertido(self) -> None:
        """**El sabotaje declarado.** Un instrumento de magnitud no lo caza.

        Se comprueban las dos cosas: que el error **con signo** lo delata, y que
        el valor absoluto de la ganancia —lo que mediría un instrumento
        descuidado— es idéntico en el sano y en el saboteado.
        """

        def ley_invertida(azimut):
            izquierda, derecha = ganancias(azimut)
            return derecha, izquierda

        for az in (-60.0, -30.0, 30.0, 60.0):
            sano = azimut_de_bloque(_bloque_de(az))
            roto = azimut_de_bloque(_bloque_de(az, ley=ley_invertida))
            assert abs(sano - az) <= PUERTA_GRADOS
            assert abs(roto - az) > PUERTA_GRADOS * 4, (
                f"a {az}° el panorama invertido lee {roto:.4f}° y no se distingue"
            )
            # Lo que un instrumento sin signo vería: exactamente lo mismo.
            l_s, r_s = ganancias(az)
            l_r, r_r = ley_invertida(az)
            assert sorted([abs(l_s), abs(r_s)]) == pytest.approx(sorted([abs(l_r), abs(r_r)]))

    def test_fuera_del_arco_frontal_no_se_promete_nada(self) -> None:
        """El dominio está declarado y el código lo respeta: 135° y 180° se
        recortan al extremo en vez de devolver un número inventado.

        El panel midió 90,00° y 180,00° de error si se intentara: con dos
        canales y una diferencia de amplitud, delante y detrás son el mismo
        sonido.
        """
        # Literales: un azimut fuera del arco se acota **al arco declarado**,
        # y el arco declarado es ±90° por ADR-0007, no lo que diga el módulo.
        assert azimut_de_bloque(_bloque_de(135.0)) == pytest.approx(90.0, abs=1e-3)
        assert azimut_de_bloque(_bloque_de(-135.0)) == pytest.approx(-90.0, abs=1e-3)


class TestMezcla:
    """El subcriterio aparte, con el contador de voces publicado."""

    def test_una_voz_no_finita_se_rechaza_al_crearla(self) -> None:
        """`np.clip` **no acota NaN**, así que una sola voz mala se llevaba la
        mezcla entera: 512 de 512 muestras NaN con nueve voces buenas, y
        `voces_activas=10`, `push=True`, `pop=True`, `underruns=0`. Silencio
        absoluto sin que un contador lo dijera (hallazgo 19 de la revisión).

        Se rechaza en la puerta y no se sanea por dentro: un azimut NaN es un
        error de quien coloca la voz, y taparlo lo deja vivo.
        """
        onda = tono(440.0, BLOQUE)
        for malo in (float("nan"), float("inf"), float("-inf")):
            with pytest.raises(ValueError, match="no-finito"):
                Voice(onda, azimut=malo)
            with pytest.raises(ValueError, match="no-finito"):
                Voice(onda, ganancia=malo)

        # Control: nueve voces buenas y una mala ya no pueden convivir, pero las
        # nueve buenas solas mezclan sin un solo NaN.
        mezclador = Mixer()
        for i in range(9):
            mezclador.add(Voice(onda, azimut=float(i * 10 - 40), ganancia=0.1))
        assert np.all(np.isfinite(mezclador.mezclar()))

    def test_dos_voces_no_se_pueden_desmezclar(self) -> None:
        """Y por eso el azimut se mide con una sola.

        Dos voces de igual ganancia a ±45° decodifican cerca del centro: el
        panel midió −0,57°, error de 44,43°. **Esto no es un defecto**: es que la
        mezcla no es invertible, y el criterio lo reconoce en vez de fingir.
        """
        mezclador = Mixer()
        mezclador.add(Voice(tono(440.0, BLOQUE * 4), azimut=-45.0))
        mezclador.add(Voice(tono(440.0, BLOQUE * 4), azimut=45.0))
        assert mezclador.voces_activas == 2
        leido = azimut_de_bloque(mezclador.mezclar())
        assert abs(leido) < 5.0, f"la mezcla simétrica debería leerse centrada y lee {leido:.2f}°"

    def test_el_contador_de_voces_distingue_silencio_de_ausencia(self) -> None:
        """Sin el contador, «no suena» y «no hay voces» son el mismo bloque."""
        mezclador = Mixer()
        assert mezclador.voces_activas == 0
        assert not mezclador.mezclar().any()

        voz = Voice(tono(440.0, BLOQUE), azimut=0.0, bucle=False)
        mezclador.add(voz)
        assert mezclador.voces_activas == 1
        mezclador.mezclar()
        mezclador.mezclar()  # la onda se agota: la voz muere
        assert mezclador.voces_activas == 0


class TestAnillo:
    def test_el_anillo_no_se_pisa_a_si_mismo(self) -> None:
        anillo = AudioRing(profundidad=4, bloque=BLOQUE)
        datos = np.ones((BLOQUE, 2), dtype=np.float32)
        assert all(anillo.push(datos) for _ in range(4))
        assert not anillo.push(datos), "el quinto push debería rebotar, no sobrescribir"
        assert anillo.pendientes == 4

    def test_vaciarlo_da_silencio_y_cuenta_el_fallo(self) -> None:
        """**No repite el último bloque.** Repetirlo sonaría mejor y haría el
        *underrun* invisible; un fallo invisible no se arregla."""
        anillo = AudioRing(profundidad=2, bloque=BLOQUE)
        anillo.push(np.full((BLOQUE, 2), 0.5, dtype=np.float32))
        salida = np.zeros((BLOQUE, 2), dtype=np.float32)
        assert anillo.pop(salida)
        assert salida.mean() == pytest.approx(0.5)
        assert not anillo.pop(salida)
        assert not salida.any(), "el anillo vacío repitió el bloque anterior"
        assert anillo.underruns == 1

    def test_un_anillo_de_un_bloque_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="amortigua"):
            AudioRing(profundidad=1)


DURACION_S = 1.2


def _corrida(alimentar: bool, *, carga=None) -> dict:
    """Una corrida del dispositivo nulo. `alimentar=False` es el brazo nulo."""
    anillo = AudioRing()
    dispositivo = NullDevice(anillo)
    mezclador = Mixer()
    if alimentar:
        mezclador.add(Voice(tono(440.0, BLOQUE * 8), azimut=20.0))

    parar = threading.Event()
    hilo_carga = None
    if carga is not None:
        hilo_carga = threading.Thread(
            target=lambda: [carga() for _ in iter(lambda: not parar.is_set(), False)], daemon=True
        )
        hilo_carga.start()

    if alimentar:
        # **Cebar el anillo antes de abrir el flujo.** Sin esto, el dispositivo
        # empieza a pedir bloques mientras el productor todavía mezcla el
        # primero, y los primeros `underruns` no miden el motor: miden el
        # arranque. Medido: 4 de 225 bloques (1,7778 %) se iban en eso.
        while anillo.push(mezclador.mezclar()):
            pass
    dispositivo.start()
    fin = time.perf_counter() + DURACION_S
    productor = 0
    while time.perf_counter() < fin:
        if alimentar and anillo.push(mezclador.mezclar()):
            productor += 1
        else:
            time.sleep(0.0005)
    dispositivo.stop()
    parar.set()
    if hilo_carga is not None:
        hilo_carga.join(timeout=2.0)

    retrasos = dispositivo.retrasos_ms
    return {
        "consumidos": dispositivo.bloques_consumidos,
        "producidos": productor,
        "underruns": dispositivo.underruns,
        "pct_underrun": 100.0 * dispositivo.underruns / max(dispositivo.bloques_consumidos, 1),
        "retraso_p50": float(np.median(retrasos)) if len(retrasos) else float("nan"),
        "retraso_p99": float(np.percentile(retrasos, 99)) if len(retrasos) else float("nan"),
    }


class TestCriterioC4Underruns:
    """Cláusula (b), con el brazo nulo que exige la enmienda E6."""

    def test_b_underruns_publicados_contra_su_brazo_nulo(self) -> None:
        """El suelo de esta máquina **no es estacionario**: el panel midió
        6,0230 % de bloques perdidos en un proceso ocioso y 0,0000 % en la
        repetición inmediata. Por eso el brazo nulo es de **esta** corrida.
        """
        nulo = _corrida(alimentar=False)
        motor = _corrida(alimentar=True)
        print(
            f"\nbrazo nulo (nadie alimenta): {nulo['underruns']}/{nulo['consumidos']} bloques "
            f"= {nulo['pct_underrun']:.4f} % · retraso p50 {nulo['retraso_p50']:.4f} ms "
            f"p99 {nulo['retraso_p99']:.4f} ms\n"
            f"con el motor mezclando:      {motor['underruns']}/{motor['consumidos']} bloques "
            f"= {motor['pct_underrun']:.4f} % · retraso p50 {motor['retraso_p50']:.4f} ms "
            f"p99 {motor['retraso_p99']:.4f} ms · producidos {motor['producidos']}"
        )
        assert nulo["pct_underrun"] > 99.0, (
            "el brazo nulo debería fallar CASI todos los bloques: si no, no está "
            "midiendo lo que se cree"
        )
        assert motor["producidos"] > 0
        # El motor alimentando tiene que quedar MUY por debajo del brazo sin
        # alimentar. El umbral absoluto no se fija aquí: el suelo se mueve entre
        # corridas y fijarlo sería la trampa que el panel documentó.
        assert motor["pct_underrun"] < nulo["pct_underrun"] / 10.0

    def test_c_el_hilo_de_audio_no_bloquea_la_simulacion(self) -> None:
        """Cláusula (c), pareada, con **número par** de rondas y control nulo.

        El brazo «sin audio» **también arranca y para un hilo**, uno que no hace
        nada. Sin ese control, lo que se compara no es el coste del audio sino el
        de crear un hilo: la primera versión medía cocientes de 0,7138 / 0,9753 /
        0,7152 en tres corridas —**siempre por debajo de 1**, o sea el audio
        «acelerando» la simulación, que es imposible— porque el arranque del hilo
        dominaba la medida en un solo brazo.
        """
        # 40 y no 20: con 20 el cociente salía 1,2283 / 1,0263 / 1,1971 en tres
        # corridas, un rango del 22 % que es ruido de muestra pequeña. Con 40 se
        # cierra a 1,0539 / 1,0048 / 1,0483.
        rondas = 40  # PAR (regla 1 de §5 del diseño)

        def trabajo() -> float:
            datos = np.zeros(200_000, dtype=np.float32)
            t0 = time.perf_counter()
            for _ in range(20):
                datos += 1.0
                datos *= 0.999
            return (time.perf_counter() - t0) * 1e3

        anillo = AudioRing()
        dispositivo = NullDevice(anillo)
        mezclador = Mixer()
        mezclador.add(Voice(tono(440.0, BLOQUE * 8), azimut=0.0))

        con: list[float] = []
        sin: list[float] = []
        for ronda in range(rondas):
            for encendido in (True, False) if ronda % 2 == 0 else (False, True):
                parar = threading.Event()
                if encendido:
                    while anillo.push(mezclador.mezclar()):
                        pass
                    dispositivo.start()
                else:
                    # El control: mismo ciclo de vida de hilo, cero trabajo de
                    # audio. Lo único que difiere entre brazos es el audio.
                    inerte = threading.Thread(target=parar.wait, daemon=True)
                    inerte.start()
                ms = trabajo()
                (con if encendido else sin).append(ms)
                if encendido:
                    dispositivo.stop()
                else:
                    parar.set()
                    inerte.join(timeout=2.0)

        p50_con, p50_sin = float(np.median(con)), float(np.median(sin))
        print(
            "\nsimulación con audio sonando p50 "
            f"{p50_con:.4f} ms · "
            f"hilo inerte p50 {p50_sin:.4f} ms · cociente {p50_con / p50_sin:.4f} · "
            f"{rondas} rondas (par, con inversión de orden y control de hilo)"
        )
        assert len(con) == len(sin) == rondas
        assert p50_con / p50_sin < 1.25, (
            f"el hilo de audio encarece la simulación un {(p50_con / p50_sin - 1) * 100:.1f} %"
        )


class TestFrontera:
    def test_importar_engine_audio_no_importa_sounddevice(self) -> None:
        """La condición para que este criterio corra en CI: el backend entra al
        abrir el flujo, no al importar el paquete."""
        import subprocess
        import sys

        codigo = "import sys, engine.audio; sys.exit(1 if 'sounddevice' in sys.modules else 0)"
        assert subprocess.run([sys.executable, "-c", codigo], check=False).returncode == 0

    def test_el_dispositivo_real_esta_detras_de_la_interfaz(self) -> None:
        from engine.audio import AudioDevice, NullDevice, SounddeviceDevice

        assert issubclass(NullDevice, AudioDevice)
        assert issubclass(SounddeviceDevice, AudioDevice)
        assert FRECUENCIA == 48000
        assert pytest.approx(0.0053333, abs=1e-6) == BLOQUE / FRECUENCIA
