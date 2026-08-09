"""Criterios C18, C19 y C20 de la Fase 11 — la unidad de jugabilidad.

- **C18**: la misma acción desde teclado y desde mando produce el mismo evento,
  para pulsaciones que abarcan **≥1 frame** —dominio declarado, porque en glfw
  el mando es sondeo obligatorio y el caso sub-frame no es cumplible—.
  Sabotaje: leer la tecla directamente hace que el remapeo no tenga efecto.
- **C19**: ley `1/d²` con `d₀ = 1,0`, error ≤ 1 % sobre una década, medido **del
  búfer de salida**. Sabotaje: `1/d`. Y la reconciliación obligatoria con el C4
  de la Fase 10, que exige potencia total constante.
- **C20**: con pausa, el checksum del mundo tras 60 frames es **bit-idéntico**.
  Sabotaje: un sistema de simulación que lea el reloj de pared.

**Limitación publicada de C18**: con el doble de mando **no se ejerce código de
glfw**. Lo que se verifica es el mapeo y los flancos, no el driver; este
proyecto no tiene un mando en CI y fingir lo contrario sería peor que decirlo.
"""

import numpy as np
import pytest

from engine.audio import Listener, gain_by_distance
from engine.audio.mixer import Mixer, Voice, tono
from engine.core import GameClock
from engine.ecs import SystemPhase, World, component, f32, system
from engine.jobs import Schedule
from engine.platform import (
    ActionMap,
    Binding,
    FakeGamepadSource,
    Gamepad,
    GamepadAxis,
    GamepadButton,
    InputState,
    Key,
)
from engine.serial import checksum

# ══════════════════════════════════════════════════════════════════════════
#  C18 — la misma acción desde teclado y desde mando
# ══════════════════════════════════════════════════════════════════════════


def _mapa() -> ActionMap:
    m = ActionMap()
    m.bind("saltar", Binding(key=Key.SPACE), Binding(pad_button=GamepadButton.A))
    m.bind("derecha", Binding(key=Key.D), Binding(pad_axis=GamepadAxis.LEFT_X))
    return m


def _teclado(state: InputState, *teclas) -> InputState:
    state._keys[:] = False
    for t in teclas:
        state._keys[int(t)] = True
    return state


class TestC18:
    def test_teclado_y_mando_dan_la_misma_secuencia_de_eventos(self) -> None:
        """El criterio: pulsar, mantener y soltar da lo mismo por los dos lados.

        Se compara la SECUENCIA de tres frames y no un instante suelto: un
        mapeo que confundiera `pressed` con `just_pressed` acierta el primer
        frame y falla el segundo, que es donde vive el defecto.
        """

        def secuencia(fuente: str) -> list[tuple[bool, bool, bool]]:
            m = _mapa()
            s = InputState()
            fake = FakeGamepadSource()
            pad = Gamepad(fake)
            fuera = []
            for activo in (False, True, True, False):
                if fuente == "teclado":
                    _teclado(s, Key.SPACE) if activo else _teclado(s)
                else:
                    fake.press(GamepadButton.A) if activo else fake.press()
                pad.update()
                m.update(s, pad)
                fuera.append(
                    (m.pressed("saltar"), m.just_pressed("saltar"), m.just_released("saltar"))
                )
            return fuera

        teclado = secuencia("teclado")
        mando = secuencia("mando")
        assert teclado == mando, f"{teclado} != {mando}"
        # Y que la secuencia sea la correcta, no solo que coincidan: dos
        # implementaciones igual de rotas también coincidirían.
        assert teclado == [
            (False, False, False),
            (True, True, False),
            (True, False, False),
            (False, False, True),
        ]

    def test_sabotaje_leer_la_tecla_directamente_ignora_el_remapeo(self) -> None:
        """El sabotaje declarado. Remapear tiene que cambiar el comportamiento.

        El «gameplay» saboteado mira `state.pressed(Key.SPACE)`; el sano
        pregunta por la acción. Tras remapear a `Key.Q`, solo uno de los dos
        cambia — y ese es el valor entero del subsistema.
        """
        m = _mapa()
        s = InputState()
        m.bind("saltar", Binding(key=Key.Q))  # remapeo en caliente
        _teclado(s, Key.Q)
        m.update(s, None)
        assert m.pressed("saltar"), "el remapeo no surtió efecto"
        # El sabotaje sigue mirando la tecla de antes y no se entera.
        assert not s.pressed(Key.SPACE)
        _teclado(s, Key.SPACE)
        m.update(s, None)
        assert s.pressed(Key.SPACE), "el sabotaje ve la tecla vieja..."
        assert not m.pressed("saltar"), "...y la acción, correctamente, no"

    def test_dos_fuentes_a_la_vez_dan_UN_solo_flanco(self) -> None:
        """Sumar flancos por fuente daría dos `just_pressed` de un botonazo, y
        un menú que avanza dos casillas es el fallo."""
        m = _mapa()
        s = InputState()
        fake = FakeGamepadSource()
        pad = Gamepad(fake)
        _teclado(s, Key.SPACE)
        fake.press(GamepadButton.A)
        pad.update()
        m.update(s, pad)
        assert m.just_pressed("saltar")
        m.update(s, pad)
        assert not m.just_pressed("saltar")

    def test_el_eje_del_mando_alimenta_la_misma_accion_que_la_tecla(self) -> None:
        m = _mapa()
        s = InputState()
        fake = FakeGamepadSource()
        pad = Gamepad(fake)
        fake.set_axis(GamepadAxis.LEFT_X, 0.9)
        pad.update()
        m.update(s, pad)
        assert m.pressed("derecha")
        assert m.value("derecha") == pytest.approx(0.878, abs=0.01)  # tras zona muerta
        _teclado(s, Key.D)
        fake.set_axis(GamepadAxis.LEFT_X, 0.0)
        pad.update()
        m.update(s, pad)
        assert m.pressed("derecha") and m.value("derecha") == 1.0

    def test_la_zona_muerta_es_radial_y_no_por_eje(self) -> None:
        """Por eje, la diagonal se recorta en cuadrado y el movimiento se
        engancha a los ejes cerca del centro."""
        fake = FakeGamepadSource()
        pad = Gamepad(fake)
        fake.set_axis(GamepadAxis.LEFT_X, 0.1)
        fake.set_axis(GamepadAxis.LEFT_Y, 0.1)
        pad.update()
        assert pad.stick(GamepadAxis.LEFT_X, GamepadAxis.LEFT_Y) == (0.0, 0.0)
        # 0,15 en cada eje da magnitud 0,212 > 0,18: pasa, aunque cada eje por
        # separado esté por debajo del umbral. Es justo lo que la zona muerta
        # por eje se comería.
        fake.set_axis(GamepadAxis.LEFT_X, 0.15)
        fake.set_axis(GamepadAxis.LEFT_Y, 0.15)
        pad.update()
        x, y = pad.stick(GamepadAxis.LEFT_X, GamepadAxis.LEFT_Y)
        assert x > 0.0 and y > 0.0

    def test_desconectar_el_mando_suelta_lo_que_estaba_pulsado(self) -> None:
        """Si no, el personaje corre solo para siempre."""
        fake = FakeGamepadSource()
        pad = Gamepad(fake)
        fake.press(GamepadButton.A)
        pad.update()
        assert pad.buttons[int(GamepadButton.A)]
        fake.connected = False
        pad.update()
        assert not pad.connected
        assert not pad.buttons[int(GamepadButton.A)]
        assert pad.release[int(GamepadButton.A)], "no se emitió el flanco de soltar"

    def test_una_accion_no_declarada_lanza_en_vez_de_devolver_falso(self) -> None:
        """Devolver falso para siempre es el fallo más caro de diagnosticar."""
        with pytest.raises(KeyError, match="no declarada"):
            _mapa().pressed("agacharse")

    def test_un_binding_con_dos_fuentes_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="exactamente una fuente"):
            Binding(key=Key.SPACE, pad_button=GamepadButton.A)

    def test_una_accion_sin_bindings_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="sin bindings"):
            ActionMap().bind("nada")


# ══════════════════════════════════════════════════════════════════════════
#  C19 — atenuación por distancia
# ══════════════════════════════════════════════════════════════════════════


def _rms(bloque: np.ndarray) -> float:
    return float(np.sqrt((bloque.astype(np.float64) ** 2).mean()))


def _rms_a(distancia: float) -> float:
    """RMS del BÚFER DE SALIDA con la voz a esa distancia.

    Del búfer y no de la ley: el criterio dice «medido del búfer de salida»
    porque entre la ley y el búfer hay una panorámica, y una ley de distancia
    metida dentro de la panorámica pasaría un test de la ley y rompería C4.
    """
    listener = Listener()
    mezclador = Mixer(listener=listener)
    mezclador.add(Voice(tono(220.0, 2048), world_pos=(0.0, 0.0, -distancia)))
    return _rms(mezclador.mezclar())


class TestC19:
    def test_la_ley_es_1_sobre_d2_dentro_del_1_por_ciento(self) -> None:
        """El criterio, sobre una década desde `d₀`, medido del búfer.

        **El oráculo es la fórmula escrita a mano aquí, no
        `gain_by_distance`.** La primera versión de este test comparaba el
        búfer contra esa función y era una TAUTOLOGÍA: al mutar el motor a `1/d`
        —el sabotaje declarado de C19— los 27 tests seguían en verde, porque el
        oráculo se mutaba con él. Lo cazó la campaña de mutación, no la lectura.
        """
        d0 = 1.0
        base = _rms_a(d0)
        peor = 0.0
        for d in (1.0, 1.5, 2.0, 3.0, 5.0, 7.0, 10.0):
            medido = _rms_a(d) / base
            esperado = (d0 / d) ** 2  # ← a mano, no del motor
            error = abs(medido - esperado) / esperado
            peor = max(peor, error)
        assert peor <= 0.01, f"error máximo {peor * 100:.4f} % sobre la década"

    def test_sabotaje_1_sobre_d_se_desvia_de_forma_medible(self) -> None:
        """`1/d` en vez de `1/d²`, contra el BÚFER. A una década, 10×.

        Se mide contra el búfer y no contra la función por lo mismo que el test
        de arriba: comparar dos funciones del motor entre sí no dice si el
        motor acierta. Aquí la referencia es la salida real y la fórmula a mano.
        """
        d0 = 1.0
        base = _rms_a(d0)
        peor = 0.0
        for d in (1.5, 3.0, 10.0):
            medido = _rms_a(d) / base
            saboteado = d0 / d  # la ley equivocada, a mano
            peor = max(peor, abs(medido - saboteado) / saboteado)
        assert peor > 0.5, (
            f"el sabotaje solo se desvía {peor * 100:.1f} % del búfer medido: "
            "a una década 1/d y 1/d² difieren 10×, así que esto no separa"
        )

    def test_dentro_de_d0_la_ganancia_no_crece(self) -> None:
        """Sin la cota, `d → 0` tiende a infinito y la mezcla satura la primera
        vez que el jugador se pone encima de una fuente."""
        assert gain_by_distance(0.0) == 1.0
        assert gain_by_distance(0.001) == 1.0
        assert gain_by_distance(1.0) == 1.0
        assert _rms_a(0.25) == pytest.approx(_rms_a(1.0), rel=1e-6)

    def test_reconciliacion_con_el_c4_de_la_fase_10(self) -> None:
        """**A distancia fija, barrer el azimut conserva la potencia.**

        Es el subcriterio de la Fase 10 reenunciado: la atenuación escala la
        mezcla ENTERA, no reparte entre canales. Medir uno sin el otro deja
        pasar justo el error que los une — una ley de distancia metida dentro
        de la panorámica escalaría un canal y no el otro, y eso pasa C19 y
        rompe C4.
        """
        potencias = []
        for grados in range(-90, 91, 15):
            rad = np.radians(grados)
            listener = Listener()
            mezclador = Mixer(listener=listener)
            # Distancia fija 3,0 en todos: solo cambia el azimut.
            mezclador.add(
                Voice(
                    tono(220.0, 2048),
                    world_pos=(3.0 * np.sin(rad), 0.0, -3.0 * np.cos(rad)),
                )
            )
            bloque = mezclador.mezclar().astype(np.float64)
            potencias.append(float((bloque**2).sum()))
        db = 10.0 * np.log10(max(potencias) / min(potencias))
        assert db <= 0.5, f"la potencia total varía {db:.4f} dB al barrer el azimut"

    def test_una_voz_sin_posicion_suena_como_antes_de_la_fase_11(self) -> None:
        """La compatibilidad que hace que el C4 de la Fase 10 siga midiendo lo
        mismo: sin `mundo`, la voz conserva su ganancia y su azimut."""
        listener = Listener(position=(0.0, 0.0, 100.0))
        con = Mixer(listener=listener)
        sin = Mixer()
        for m in (con, sin):
            m.add(Voice(tono(220.0, 2048), azimut=30.0, ganancia=0.5))
        assert np.array_equal(con.mezclar(), sin.mezclar())

    def test_el_azimut_sale_de_los_ejes_del_oyente(self) -> None:
        listener = Listener(position=(0.0, 0.0, 0.0))
        assert listener.azimuth_of((0.0, 0.0, -5.0)) == pytest.approx(0.0, abs=1e-9)
        assert listener.azimuth_of((5.0, 0.0, 0.0)) == pytest.approx(90.0, abs=1e-9)
        assert listener.azimuth_of((-5.0, 0.0, 0.0)) == pytest.approx(-90.0, abs=1e-9)
        # Detrás se espeja en vez de saltar a ±180°, que el dominio recortaría.
        assert listener.azimuth_of((3.0, 0.0, 4.0)) == pytest.approx(
            listener.azimuth_of((3.0, 0.0, -4.0)), abs=1e-9
        )

    def test_una_fuente_en_la_cabeza_no_viene_de_ningun_lado(self) -> None:
        """El `atan2` de dos ceros da un número; devolverlo haría que una fuente
        pegada al oyente saltase de canal por ruido."""
        assert Listener().azimuth_of((0.0, 0.0, 0.0)) == 0.0

    def test_un_eje_nulo_del_oyente_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="nulo o no finito"):
            Listener(forward=(0.0, 0.0, 0.0))

    def test_una_posicion_de_mundo_no_finita_se_rechaza(self) -> None:
        """Un NaN contamina la mezcla entera y ningún contador lo dice: es el
        hallazgo 19 de la revisión de la Fase 10, aplicado al campo nuevo."""
        with pytest.raises(ValueError, match="tres coordenadas finitas"):
            Voice(tono(220.0, 64), world_pos=(0.0, float("nan"), 0.0))


# ══════════════════════════════════════════════════════════════════════════
#  C20 — el tiempo de juego se detiene y se escala
# ══════════════════════════════════════════════════════════════════════════


@component
class Cuerpo:
    xyz: tuple[f32, 3]


@system(queries=[dict(comps=(Cuerpo,), write=(Cuerpo,))], reads=(Cuerpo,), writes=(Cuerpo,))
def mover(ctx) -> None:
    for vistas in ctx.queries[0]:
        vistas[0].xyz[:, 0] += np.float32(ctx.dt)


@system(queries=[dict(comps=(Cuerpo,))], reads=(Cuerpo,), phase=SystemPhase.PRESENTATION)
def mirar(ctx) -> None:
    """Presentación: lee y no escribe. Corre también en pausa."""
    for vistas in ctx.queries[0]:
        _ = float(vistas[0].xyz[0, 0])


def _mundo_y_schedule() -> tuple[World, Schedule]:
    world = World()
    world.spawn_batch(16, Cuerpo(xyz=np.zeros((16, 3), dtype=np.float32)))
    sched = Schedule()
    sched.add(mover)
    sched.add(mirar)
    sched.build(world)
    return world, sched


class TestC20:
    def test_en_pausa_el_checksum_es_bit_identico_tras_60_frames(self) -> None:
        """El criterio. La pausa es NO EJECUTAR la simulación."""
        world, sched = _mundo_y_schedule()
        reloj = GameClock()
        reloj.pause()
        antes = checksum(world)
        for _ in range(60):
            pasos = reloj.advance(1 / 60)
            assert pasos == 0
            sched.run(world, 0.0, reloj.sim_frame, phases={SystemPhase.PRESENTATION})
        assert checksum(world) == antes

    def test_sabotaje_dt_cero_cambia_el_checksum_sin_mover_un_bit(self) -> None:
        """El hallazgo del panel, reproducido: `dt = 0` NO es una pausa.

        Los datos quedan idénticos —se comprueba— y el checksum cambia igual,
        porque declarar `write=` incrementa la versión de la tabla al
        entregarla y las versiones viajan en el checksum.
        """
        world, sched = _mundo_y_schedule()
        antes = checksum(world)
        datos = [v[0].xyz.copy() for v in world.query(Cuerpo)]
        for f in range(60):
            sched.run(world, 0.0, f)  # la pausa falsa: todos los sistemas, dt=0
        despues = [v[0].xyz.copy() for v in world.query(Cuerpo)]
        assert all(np.array_equal(a, b) for a, b in zip(datos, despues, strict=True)), (
            "con dt=0 los datos SÍ se movieron; el banco no reproduce el hallazgo"
        )
        assert checksum(world) != antes, "el sabotaje no separa: C20 no diría nada"

    def test_la_escala_da_pasos_bit_identicos(self) -> None:
        """120 frames a 0,5 producen los MISMOS 60 pasos que 60 a 1,0.

        Bit a bit, no «dentro de 10⁻⁶»: cada paso vale exactamente `fixed_dt`,
        siempre el mismo float. Con paso variable escalado los pasos serían
        distintos y la identidad se perdería — de ahí que la escala actúe sobre
        el acumulador y no sobre el paso.
        """
        rapido, s1 = _mundo_y_schedule()
        lento, s2 = _mundo_y_schedule()
        r1, r2 = GameClock(), GameClock(scale=0.5)
        for _ in range(60):
            for _ in range(r1.advance(1 / 60)):
                s1.run(rapido, r1.fixed_dt, r1.sim_frame)
        for _ in range(120):
            for _ in range(r2.advance(1 / 60)):
                s2.run(lento, r2.fixed_dt, r2.sim_frame)
        assert r1.sim_frame == r2.sim_frame == 60
        assert checksum(rapido) == checksum(lento)

    def test_el_contador_de_simulacion_se_congela_y_el_de_pared_no(self) -> None:
        """La decisión que el panel dejó abierta y que aquí se toma."""
        reloj = GameClock()
        for _ in range(30):
            reloj.advance(1 / 60)
        assert reloj.sim_frame == 30 and reloj.wall_frame == 30
        reloj.pause()
        for _ in range(30):
            reloj.advance(1 / 60)
        assert reloj.sim_frame == 30, "el contador de simulación avanzó en pausa"
        assert reloj.wall_frame == 60, "el de pared se congeló y no debía"

    def test_reanudar_no_suelta_de_golpe_lo_acumulado(self) -> None:
        """El otro fallo clásico: el juego da un salto proporcional al menú."""
        reloj = GameClock()
        reloj.pause()
        for _ in range(600):  # diez segundos de menú
            reloj.advance(1 / 60)
        reloj.resume()
        assert reloj.advance(1 / 60) == 1, "soltó la deuda de la pausa de golpe"

    def test_un_paron_largo_pierde_tiempo_y_lo_publica(self) -> None:
        """La espiral de la muerte: ponerse al día cuesta más y realimenta.

        La salida es admitir que el tiempo se perdió, y **decirlo** en un
        contador: un frame que pierde tiempo en silencio se diagnostica como
        «la física va lenta», que es el sitio equivocado donde mirar.
        """
        reloj = GameClock()
        pasos = reloj.advance(2.0)  # dos segundos de parón
        assert pasos == 8
        assert reloj.dropped_steps == 112
        # Y el acumulador queda VACÍO: dejarlo con el resto mantiene la deuda y
        # el frame siguiente vuelve a topar con la cota, para siempre.
        assert reloj.advance(1 / 60) == 1

    def test_la_presentacion_corre_en_pausa_y_la_simulacion_no(self) -> None:
        world, sched = _mundo_y_schedule()
        stats = sched.run(world, 1 / 60, 0, phases={SystemPhase.PRESENTATION})
        assert stats is not None
        antes = [v[0].xyz.copy() for v in world.query(Cuerpo)]
        sched.run(world, 1 / 60, 1, phases={SystemPhase.PRESENTATION})
        despues = [v[0].xyz.copy() for v in world.query(Cuerpo)]
        assert all(np.array_equal(a, b) for a, b in zip(antes, despues, strict=True))
        # Y con la fase de simulación sí se mueve.
        sched.run(world, 1 / 60, 2, phases={SystemPhase.SIMULATION})
        movido = [v[0].xyz.copy() for v in world.query(Cuerpo)]
        assert not all(np.array_equal(a, b) for a, b in zip(antes, movido, strict=True))

    def test_un_sistema_sin_clasificar_es_de_simulacion(self) -> None:
        """El valor conservador: al revés, la pausa no pararía nada y el fallo
        sería que el juego sigue corriendo con el menú abierto."""
        assert mover.__ecs_system__.phase is SystemPhase.SIMULATION
        assert mirar.__ecs_system__.phase is SystemPhase.PRESENTATION

    def test_restore_solo_toca_el_contador_de_simulacion(self) -> None:
        """`save_game` guarda el de simulación: es el que la Fase 10 demostró
        que hace falta para el comportamiento (15/400 → 0/400)."""
        reloj = GameClock()
        for _ in range(10):
            reloj.advance(1 / 60)
        reloj.restore(777)
        assert reloj.sim_frame == 777
        assert reloj.wall_frame == 10


# ── F1: qué garantiza exactamente la pausa ────────────────────────────────


@system(
    queries=[dict(comps=(Cuerpo,), write=(Cuerpo,))],
    reads=(Cuerpo,),
    writes=(Cuerpo,),
    phase=SystemPhase.PRESENTATION,
)
def camara_que_escribe(ctx) -> None:
    """Presentación que ITERA una vista de escritura y no cambia ningún dato.

    Es el rompedor más canónico de C20: los datos quedan idénticos y el checksum
    no, porque entregar una vista con `write=` incrementa la versión de la tabla
    y las versiones viajan en el checksum. Exactamente el mecanismo del sabotaje
    `dt = 0`, esta vez desde un sistema que sí debía correr en pausa.
    """
    for vistas in ctx.queries[0]:
        _ = vistas[0].xyz


@system(reads=(), writes=(), phase=SystemPhase.PRESENTATION)
def presentacion_muda(ctx) -> None:
    """Declara `write=` vacío y no itera nada. No debe notarse."""
    return


@system(records_commands=True, phase=SystemPhase.PRESENTATION)
def presentacion_que_graba_nada(ctx) -> None:
    """Pide un `CommandBuffer` y no graba. Tampoco debe notarse."""
    _ = ctx.commands


@system(records_commands=True, phase=SystemPhase.PRESENTATION)
def presentacion_con_saldo_cero(ctx) -> None:
    """Crea y destruye una entidad en el mismo frame: saldo neto **cero**.

    Y aun así se nota, porque las generaciones avanzan y la free-list cambia.
    Es el caso que rompe la bit-identidad sin cambiar un solo dato visible.
    """
    cb = ctx.commands
    e = cb.spawn(Cuerpo(xyz=(0.0, 0.0, 0.0)))
    cb.despawn(e)


def _pausa(sistema, frames: int = 60):
    """60 frames de pausa con ese sistema de presentación. Devuelve si cuadra."""
    world = World()
    world.spawn_batch(16, Cuerpo(xyz=np.zeros((16, 3), dtype=np.float32)))
    sched = Schedule()
    sched.add(mover)
    sched.add(sistema)
    sched.build(world)
    reloj = GameClock()
    reloj.pause()
    antes = checksum(world)
    datos_antes = [np.array(v[0].xyz, copy=True) for v in world.query(Cuerpo)]
    for _ in range(frames):
        assert reloj.advance(1 / 60) == 0
        sched.run(world, 0.0, reloj.sim_frame, phases={SystemPhase.PRESENTATION})
    datos = [np.array(v[0].xyz, copy=True) for v in world.query(Cuerpo)]
    mismos_datos = all(np.array_equal(a, b) for a, b in zip(datos_antes, datos, strict=True))
    return checksum(world) == antes, mismos_datos


class TestF1:
    """**F1.** C20 decía «bit-idéntico» a secas y su banco eligió el caso fácil.

    El defecto es del aparato de medir, no del motor: `systems.py` ya declaraba
    por escrito que un sistema de presentación que escribe «es correcto que se
    note». Lo que no tenía condiciones era el **enunciado del criterio**.

    Aquí están los cuatro casos medidos, incluidos los dos que NO cuadran. Que
    un test afirme un límite en vez de esconderlo es la diferencia entre un
    criterio y una preferencia.

    Latente al 100 %: **0 apariciones de `SystemPhase.PRESENTATION` y 0 de
    `records_commands=True`** en `src/`, `games/` y `benchmarks/`.
    """

    def test_una_presentacion_que_no_toca_el_mundo_deja_la_pausa_intacta(self) -> None:
        """Los tres casos que sí cuadran, y que es lo que C20 garantiza."""
        for sistema in (mirar, presentacion_muda, presentacion_que_graba_nada):
            cuadra, _datos = _pausa(sistema)
            assert cuadra, f"{sistema.spec.name}: la pausa deja de ser bit-idéntica"

    def test_una_presentacion_que_itera_una_vista_de_escritura_si_se_nota(self) -> None:
        """El límite, con su mecanismo: **datos idénticos, checksum distinto**.

        Si esto empezara a cuadrar sería mala señal, no buena: significaría que
        el checksum dejó de ver las versiones de tabla, y con ello el sabotaje
        `dt = 0` de C20 dejaría de detectarse.
        """
        cuadra, mismos_datos = _pausa(camara_que_escribe)
        assert mismos_datos, "el sistema cambió datos: entonces no es este el caso"
        assert not cuadra, (
            "la pausa salió bit-idéntica con una vista de escritura entregada: "
            "el checksum ya no ve las versiones de tabla, y con eso el sabotaje "
            "dt=0 de C20 deja de ser detectable"
        )

    def test_una_presentacion_con_saldo_cero_tambien_se_nota(self) -> None:
        """Spawn + despawn en el mismo frame: nada vivo cambia y el mundo sí.

        Medido: generaciones 0 → 60 y free-list 0 → 1 en 60 frames de pausa.
        """
        cuadra, mismos_datos = _pausa(presentacion_con_saldo_cero)
        assert mismos_datos
        assert not cuadra, "60 spawn/despawn en pausa y el checksum no se enteró"
