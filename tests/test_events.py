"""Tests del EventBus (L1)."""

from dataclasses import dataclass

from engine.core import EventBus


@dataclass(slots=True, frozen=True)
class Ping:
    value: int


@dataclass(slots=True, frozen=True)
class Pong:
    value: int


class TestEventBus:
    def test_publica_por_tipo_exacto_en_orden(self) -> None:
        bus = EventBus()
        seen: list[int] = []
        bus.subscribe(Ping, lambda e: seen.append(e.value))
        bus.subscribe(Ping, lambda e: seen.append(e.value * 10))
        bus.subscribe(Pong, lambda e: seen.append(-1))
        bus.publish(Ping(3))
        assert seen == [3, 30]

    def test_sin_suscriptores_no_falla(self) -> None:
        EventBus().publish(Ping(1))

    def test_desuscripcion(self) -> None:
        bus = EventBus()
        seen: list[int] = []
        unsub = bus.subscribe(Ping, lambda e: seen.append(e.value))
        bus.publish(Ping(1))
        unsub()
        bus.publish(Ping(2))
        assert seen == [1]
        assert bus.subscriber_count(Ping) == 0

    def test_desuscribir_dos_veces_es_inocuo(self) -> None:
        bus = EventBus()
        unsub = bus.subscribe(Ping, lambda e: None)
        unsub()
        unsub()

    def test_desuscribir_dos_veces_no_roba_la_suscripcion_gemela(self) -> None:
        """Mismo handler suscrito dos veces: cada token retira solo la suya."""
        bus = EventBus()
        seen: list[int] = []

        def handler(e: Ping) -> None:
            seen.append(e.value)

        unsub1 = bus.subscribe(Ping, handler)
        bus.subscribe(Ping, handler)
        unsub1()
        unsub1()  # segunda llamada: no-op, NO retira la suscripción gemela
        bus.publish(Ping(7))
        assert seen == [7]
        assert bus.subscriber_count(Ping) == 1

    def test_suscripcion_durante_publicacion_se_difiere(self) -> None:
        bus = EventBus()
        seen: list[str] = []

        def late(e: Ping) -> None:
            seen.append("late")

        def first(e: Ping) -> None:
            seen.append("first")
            bus.subscribe(Ping, late)

        bus.subscribe(Ping, first)
        bus.publish(Ping(1))
        assert seen == ["first"]  # late no ve la publicación en curso
        bus.publish(Ping(2))
        assert seen == ["first", "first", "late"]

    def test_desuscripcion_durante_publicacion_se_difiere(self) -> None:
        bus = EventBus()
        seen: list[int] = []
        unsubs: list = []

        def a(e: Ping) -> None:
            seen.append(1)
            unsubs[1]()  # desuscribe a b durante el despacho

        def b(e: Ping) -> None:
            seen.append(2)

        unsubs.append(bus.subscribe(Ping, a))
        unsubs.append(bus.subscribe(Ping, b))
        bus.publish(Ping(1))
        assert seen == [1, 2]  # b aún recibe la publicación en curso
        bus.publish(Ping(2))
        assert seen == [1, 2, 1]
