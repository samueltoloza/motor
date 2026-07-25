"""Bus de eventos tipado por clase (L1).

Diseño para hot path (Constitución §5): publicar no asigna memoria ni copia
listas. El precio es que suscribir/desuscribir durante una publicación se
difiere hasta que termina la publicación en curso (semántica documentada:
los cambios estructurales no afectan al despacho ya iniciado).
"""

from collections.abc import Callable

type Handler[T] = Callable[[T], None]


class EventBus:
    """Publica instancias de eventos a manejadores suscritos por tipo exacto.

    No hay jerarquía de tipos en el despacho: ``publish(e)`` notifica a los
    suscriptores de ``type(e)`` únicamente. La resolución por herencia
    costaría un walk del MRO por publicación — si algún día hace falta, será
    una decisión medida, no un default.
    """

    __slots__ = ("_depth", "_handlers", "_pending")

    def __init__(self) -> None:
        self._handlers: dict[type, list[Callable[[object], None]]] = {}
        # Operaciones estructurales diferidas: ("add"|"remove", tipo, handler).
        self._pending: list[tuple[str, type, Callable[[object], None]]] = []
        self._depth = 0

    def subscribe[T](self, event_type: type[T], handler: Handler[T]) -> Callable[[], None]:
        """Suscribe y devuelve un callable de desuscripción.

        La desuscripción es idempotente por token: llamarla dos veces es un
        no-op incluso si el mismo handler está suscrito varias veces (cada
        suscripción posee exactamente una retirada).
        """
        h = handler  # type: ignore[assignment]
        if self._depth:
            self._pending.append(("add", event_type, h))
        else:
            self._handlers.setdefault(event_type, []).append(h)
        consumed = False

        def unsubscribe() -> None:
            nonlocal consumed
            if consumed:
                return
            consumed = True
            self._unsubscribe(event_type, h)

        return unsubscribe

    def _unsubscribe(self, event_type: type, handler: Callable[[object], None]) -> None:
        if self._depth:
            self._pending.append(("remove", event_type, handler))
            return
        handlers = self._handlers.get(event_type)
        if handlers is None:
            return
        try:
            handlers.remove(handler)
        except ValueError:
            return
        if not handlers:
            del self._handlers[event_type]

    def publish(self, event: object) -> None:
        """Despacha ``event`` a los suscriptores de su tipo exacto."""
        handlers = self._handlers.get(type(event))
        if handlers is None:
            return
        self._depth += 1
        try:
            for handler in handlers:
                handler(event)
        finally:
            self._depth -= 1
            if not self._depth and self._pending:
                self._apply_pending()

    def _apply_pending(self) -> None:
        pending, self._pending = self._pending, []
        for op, event_type, handler in pending:
            if op == "add":
                self._handlers.setdefault(event_type, []).append(handler)
            else:
                self._unsubscribe(event_type, handler)

    def subscriber_count(self, event_type: type) -> int:
        return len(self._handlers.get(event_type, ()))
