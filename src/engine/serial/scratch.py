"""Estado de módulo declarable (subsistema 31 de la Fase 11, criterio C23).

El hallazgo que este subsistema cierra es de la Fase 10, y es incómodo: **el
mundo no era la partida**. Guardar y cargar el `World` daba un checksum idéntico
—`07df05a86abe004f`— y aun así **21 de 400 agentes se comportaban distinto**.
El formato de guardado no tenía ningún defecto; lo que fallaba era la premisa.

Dos culpables, y ninguno estaba en el mundo. El primero, el contador de frame
del motor, se pagó con el formato W02 (21/400 → 15/400). El segundo es este: el
**estado de módulo** del gameplay — arrays y contadores que viven en variables
globales del juego y que sobreviven a cualquier `World`.

## Por qué una función `limpiar_scratch()` no era la respuesta

Hasta ahora, el banco de C5(d) enumeraba ese estado **a mano**:

```python
g._destinos[:] = 0.0
g._turnos.turn = 0
...
```

Y esa enumeración *era* el defecto: no hay forma de preguntarle a un módulo qué
estado tiene, así que cada pieza nueva hay que acordarse de añadirla y el día
que a alguien se le olvide la partida cargada se comporta distinto sin que nada
lo diga. Un registro que hay que mantener a mano en un sitio lejano es un
registro que se queda atrás.

Además, **reiniciarlo empeoraba las cosas diez veces** (216 de 400): ese estado
no es basura que convenga limpiar, es estado del que la simulación depende. Ni
conservarlo ni borrarlo reproduce el brazo vivo. La única salida es **guardarlo
y restaurarlo**, y para eso el módulo tiene que poder declararlo.

## El contrato

```python
SCRATCH = ModuleScratch("games.colonia.gameplay")
SCRATCH.array("destinos", _destinos)          # se copia entera
SCRATCH.field("turno", _turnos, "turn")       # un atributo suelto
```

Se declara **junto a la definición**, no en un fichero de guardado, que es lo
que hace que añadir una pieza y olvidarse sea difícil en vez de fácil.

**Al restaurar, una pieza que falta es un error.** No se rellena con ceros ni se
ignora: el sabotaje declarado de C23 es omitir una pieza, y si omitirla no
fallara, el criterio no verificaría nada.
"""

from dataclasses import dataclass, field

import numpy as np

#: Registro global, por nombre cualificado de módulo. Global porque el estado
#: que describe también lo es: un `ModuleScratch` por instancia no serviría de
#: nada cuando lo que se quiere capturar son variables de módulo.
_REGISTRY: dict[str, ModuleScratch] = {}


@dataclass(slots=True)
class _Piece:
    kind: str  # "array" | "field"
    array: np.ndarray | None = None
    owner: object | None = None
    attr: str = ""
    #: Dtype con el que se declaró el atributo (**F4**). `restore` reconstruye
    #: con este y no con el tipo del valor vivo: el estado presente no puede
    #: votar sobre el tipo que tenía el dato guardado.
    dtype: object = None


@dataclass(slots=True)
class ModuleScratch:
    """Lo que un módulo declara como suyo y quiere que viaje en la partida."""

    module: str
    pieces: dict[str, _Piece] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.module:
            raise ValueError("un scratch sin módulo no se puede casar al restaurar")
        # Se registra al construir. Redeclarar el mismo módulo SUSTITUYE, que es
        # lo que hace falta con recarga en caliente: el módulo se reimporta, sus
        # arrays son otros objetos, y un registro que conservara los viejos
        # restauraría sobre memoria que ya no lee nadie.
        _REGISTRY[self.module] = self

    def array(self, name: str, arr: np.ndarray) -> np.ndarray:
        """Declara un array. Se guarda y se restaura **en su sitio**.

        Devuelve el mismo array para poder encadenar en la línea de definición,
        que es donde tiene que estar la declaración.
        """
        self._check(name)
        if not isinstance(arr, np.ndarray):
            raise TypeError(f"{self.module}.{name}: se esperaba un ndarray")
        self.pieces[name] = _Piece("array", array=arr)
        return arr

    #: Tipos que `field` admite. **F4.** No los validaba, y un atributo `None` u
    #: otro objeto cualquiera daba `dtype=object`: `save()` devolvía éxito y
    #: escribía en la partida la **cola de un puntero del proceso**
    #: (`...400b7beff97f0000`). Al cargar, el `ValueError` de numpy se
    #: reetiquetaba en `formato.py` como «fichero W03 truncado en el scratch»,
    #: con el fichero intacto: el diagnóstico mandaba al sitio equivocado.
    #:
    #: `str` **sí** se admite: da `dtype='<U4'` y la ida y vuelta por fichero es
    #: correcta (medida: 'hola' → 'XXXX' → 'hola'). Una lista ya fallaba
    #: ruidosamente en `snapshot`.
    _TIPOS = (bool, int, float, str, np.bool_, np.integer, np.floating, np.str_)

    def field(self, name: str, owner: object, attr: str) -> None:
        """Declara un atributo suelto (un contador, una bandera)."""
        self._check(name)
        if not hasattr(owner, attr):
            raise AttributeError(f"{self.module}.{name}: {owner!r} no tiene {attr!r}")
        valor = getattr(owner, attr)
        if not isinstance(valor, self._TIPOS):
            raise TypeError(
                f"{self.module}.{name}: {attr!r} vale {valor!r} ({type(valor).__name__}), "
                f"y el scratch solo guarda escalares "
                f"({', '.join(x.__name__ for x in (bool, int, float, str))}). "
                "Un objeto se serializa como dtype `object`, que escribe un puntero "
                "del proceso en la partida y al cargar se diagnostica como fichero "
                "truncado"
            )
        self.pieces[name] = _Piece("field", owner=owner, attr=attr, dtype=np.asarray(valor).dtype)

    def _check(self, name: str) -> None:
        if not name:
            raise ValueError(f"{self.module}: una pieza sin nombre no se puede casar")
        if name in self.pieces:
            raise ValueError(
                f"{self.module}: la pieza {name!r} está declarada dos veces; la "
                "segunda pisaría a la primera al restaurar y nadie lo vería"
            )

    def snapshot(self) -> dict[str, np.ndarray]:
        """Copia de cada pieza. **Copia**, no vista: el mundo sigue simulando."""
        out: dict[str, np.ndarray] = {}
        for name, p in self.pieces.items():
            if p.kind == "array":
                out[name] = np.array(p.array, copy=True)
            else:
                # `reshape(1)` y no un 0-d: el formato guarda `ndim` y una
                # forma vacía es indistinguible de un array sin dimensiones al
                # releerlo. Un elemento con forma `(1,)` viaja igual y vuelve
                # sin ambigüedad.
                out[name] = np.asarray(getattr(p.owner, p.attr)).reshape(1)
        return out

    def restore(self, data: dict[str, np.ndarray]) -> None:
        """Devuelve cada pieza a su valor. Falta o sobra ⇒ **error**."""
        faltan = sorted(set(self.pieces) - set(data))
        sobran = sorted(set(data) - set(self.pieces))
        if faltan or sobran:
            raise ScratchMismatch(
                f"{self.module}: el scratch guardado no casa con el declarado "
                f"(faltan {faltan}, sobran {sobran}). Rellenar con ceros o "
                "ignorar la diferencia daría una partida que se comporta "
                "distinto sin que nada falle, que es el defecto que este "
                "subsistema existe para cerrar"
            )
        for name, p in self.pieces.items():
            valor = data[name]
            if p.kind == "array":
                if valor.shape != p.array.shape:
                    raise ScratchMismatch(
                        f"{self.module}.{name}: guardado {valor.shape} contra "
                        f"{p.array.shape} declarado"
                    )
                # `[...] =` y no reasignar: el módulo tiene referencias vivas a
                # ESE array —vistas, rebanadas— y sustituirlo dejaría a los
                # sistemas escribiendo en el objeto anterior.
                p.array[...] = valor
            else:
                # **F4.** Se reconstruye con el **dtype guardado** y no con
                # `type(actual)`, el tipo del valor VIVO. Con el vivo, un
                # `float64` de 2,5 restaurado sobre un atributo que ahora es
                # `int` daba **2** —truncado y sin avisar—, `True` daba 1 y un 3
                # entero daba 3.0. La partida decide qué tipo tenía el dato; el
                # estado presente no puede votar sobre su propio pasado.
                escalar = np.asarray(valor).reshape(-1)[0]
                if p.dtype is not None:
                    escalar = np.asarray(escalar).astype(p.dtype, copy=False)[()]
                setattr(p.owner, p.attr, escalar.item() if hasattr(escalar, "item") else escalar)


class ScratchMismatch(RuntimeError):
    """Lo guardado no casa con lo declarado."""


def snapshot_all() -> dict[str, dict[str, np.ndarray]]:
    """Foto de todo el scratch declarado, por módulo."""
    return {name_: s.snapshot() for name_, s in sorted(_REGISTRY.items())}


def restore_all(data: dict[str, dict[str, np.ndarray]]) -> None:
    """Restaura todo. **Los dos sentidos son error**, y esa simetría costó cara.

    Un módulo en la partida que ya no está declarado siempre fue error: la
    partida es de otra versión del juego. Lo que faltaba —y lo cazó la revisión
    adversarial— es el sentido contrario: un módulo **declarado y ausente de la
    partida** se saltaba en silencio y su estado vivo sobrevivía a la carga.

    Ese silencio es exactamente la divergencia de la Fase 10 reabierta a
    granularidad de módulo. Medido: cargar una partida sin scratch sobre el
    slice real deja **15 de 400 agentes divergiendo**, con checksum distinto, y
    `load()` no lanza. El asimétrico tenía cobertura cero: el parche no cambia
    ni un test de los 42 que tocan el scratch.
    """
    sobran = sorted(set(data) - set(_REGISTRY))
    if sobran:
        raise ScratchMismatch(
            f"la partida trae scratch de módulos que no están declarados: {sobran}"
        )
    faltan = sorted(set(_REGISTRY) - set(data))
    if faltan:
        raise ScratchMismatch(
            f"la partida no trae el scratch de {faltan}, que sí están declarados. "
            "Cargarla dejaría el estado vivo de esos módulos encima de la partida "
            "nueva: el mundo cuadraría y el juego se comportaría distinto, que es "
            "el defecto que este subsistema existe para cerrar. Si la partida es "
            "de una versión anterior del formato, es una migración, no una carga"
        )
    for name_, pieces_ in data.items():
        _REGISTRY[name_].restore(pieces_)


def registered() -> tuple[str, ...]:
    """Módulos con scratch declarado. Es el instrumento del criterio: sin él,
    «no se declaró nada» y «no había nada que declarar» son indistinguibles."""
    return tuple(sorted(_REGISTRY))


def clear_registry() -> None:
    """**Solo para tests.** Vacía el registro global."""
    _REGISTRY.clear()


__all__ = [
    "ModuleScratch",
    "ScratchMismatch",
    "clear_registry",
    "registered",
    "restore_all",
    "snapshot_all",
]
