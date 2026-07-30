"""Handles: referencias a assets, no los datos (L2).

Correcciones normativas del panel (docs/design/assets-v1.md §3):

- ``CANCELLED`` y ``REJECTED`` existen. Sin ``CANCELLED``, una carga abortada
  dejaba el handle en ``LOADING`` **para siempre** (reproducido: un solo
  fichero corrupto colgaba 5 de 5 handles, incluidas las 4 cargas sanas).
- ``data`` y ``version`` se publican **juntos**. Publicarlos por separado
  permitía que un consumidor leyera la versión nueva con el dato viejo,
  registrara que ya la subió, y se quedara con la malla vieja para siempre.
- El IOThread **jamás** muta un handle: construye datos nuevos y los encola.
"""

import enum


class AssetState(enum.Enum):
    NOT_LOADED = "not_loaded"
    LOADING = "loading"
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"  # la cola estaba llena: reintenta el frame siguiente


class Handle[T]:
    """Resguardo de guardarropa: lo recibes al instante, el dato llega luego."""

    __slots__ = ("_data", "_error", "_state", "_version", "asset_id", "source")

    def __init__(self, asset_id: str, source: str) -> None:
        self.asset_id = asset_id
        self.source = source
        self._state = AssetState.NOT_LOADED
        self._data: T | None = None
        self._version = 0
        self._error: str = ""

    @property
    def state(self) -> AssetState:
        return self._state

    @property
    def version(self) -> int:
        """Sube en cada recarga. El consumidor compara para saber si re-subir."""
        return self._version

    @property
    def error(self) -> str:
        return self._error

    @property
    def ready(self) -> bool:
        return self._state is AssetState.READY

    def get(self) -> T | None:
        """El dato, o ``None`` si aún no está."""
        return self._data

    def snapshot(self) -> tuple[T | None, int]:
        """Dato y versión **en una sola lectura**.

        Es la forma correcta de consumirlo: leer ``get()`` y ``version`` por
        separado abre la ventana en la que se mezclan de dos publicaciones
        distintas.
        """
        return self._data, self._version

    # -- solo el hilo principal, vía AssetServer.poll() --------------------

    def _publish(self, data: T) -> int:
        self._data = data
        self._version += 1
        self._state = AssetState.READY
        self._error = ""
        return self._version

    def _mark(self, state: AssetState, error: str = "") -> None:
        self._state = state
        self._error = error

    def __repr__(self) -> str:
        return f"<Handle {self.source!r} {self._state.value} v{self._version}>"
