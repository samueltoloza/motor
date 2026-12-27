"""Interfaz interactiva (L3) — subsistema 3 de la Fase 10.

**Los widgets se resuelven en CPU, contra su propia lista de regiones con z
declarado.** No por el buffer de identificadores del picking, y esa separación
es una enmienda del panel (E2) con dos números detrás:

- Un hit-test vectorizado sobre 200 widgets **con solapes** —el caso que el
  criterio C3 exige— cuesta **23,30 µs p50 / 70,80 p99** contra **1.695,6 µs**
  del readback: **73×**.
- Y el orden de solape, que es el corazón del criterio, en CPU lo decide el `z`
  **declarado**; en un búfer de identificadores lo decide la profundidad o el
  orden de emisión, que es otra cosa. Dos widgets superpuestos sin profundidad
  quedarían a merced de en qué orden se dibujaron.

El picking sirve para señalar **el mundo**. Esto sirve para señalar la interfaz.
Atarlos habría hecho que diferir el picking se llevara la UI por delante.

La resolución es `argmax` sobre el z de los que contienen el punto, con el
desempate declarado: **a igual z gana el registrado más tarde**, que es el
convenio de «lo último que se dibuja está encima».
"""

import math
from dataclasses import dataclass

import numpy as np

#: Ningún widget bajo el punto.
NADA = -1


@dataclass(slots=True, frozen=True, kw_only=True)
class Widget:
    """Una región rectangular con un comando y una profundidad declarada.

    `z` es **de la interfaz, no de la escena**: no se compara con nada del
    mundo 3D. Mayor z = más cerca del usuario.
    """

    x: float
    y: float
    ancho: float
    alto: float
    z: float = 0.0
    comando: str = ""
    activo: bool = True
    etiqueta: str = ""
    editable: bool = False
    max_length: int = 256

    @classmethod
    def create(
        cls,
        *,
        x,
        y,
        width,
        height,
        label="",
        command="",
        editable=False,
        max_length=256,
        z=0.0,
        active=True,
    ):
        """Constructor de controles en inglés compatible con el formato existente."""
        return cls(
            x=x,
            y=y,
            ancho=width,
            alto=height,
            etiqueta=label,
            comando=command,
            editable=editable,
            max_length=max_length,
            z=z,
            activo=active,
        )

    def __post_init__(self) -> None:
        if type(self.max_length) is not int or self.max_length < 0:
            raise ValueError("longitud máxima inválida")
        if self.ancho <= 0 or self.alto <= 0:
            raise ValueError(f"widget {self.comando!r} con tamaño {self.ancho}×{self.alto}")
        # Un `z` no finito se lleva TODOS los clics: `argmax` sobre `-inf`
        # rellenado da siempre el NaN, así que ni el z declarado ni el orden de
        # registro deciden nada —lo contrario de lo que promete `hit`—. Medido:
        # 2 de 2 órdenes de registro devuelven el widget NaN (hallazgo 18).
        if not math.isfinite(self.z):
            raise ValueError(f"widget {self.comando!r} con z {self.z}: el orden dejaría de existir")

    def contiene(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.ancho and self.y <= y < self.y + self.alto


class Ui:
    """La lista de widgets y su resolución. Sin GPU y sin ventana.

    Los rectángulos viven en arrays de numpy para que el hit-test sea una
    comparación vectorizada y no un bucle de Python: con 200 widgets, el bucle
    es lo que convierte 23 µs en milisegundos.
    """

    __slots__ = (
        "_activos",
        "_alto",
        "_ancho",
        "_cursor",
        "_dirty",
        "_fields",
        "_focus",
        "_order",
        "_x",
        "_y",
        "_z",
        "revision",
        "widgets",
    )

    def __init__(self, widgets=()) -> None:
        self.revision = 0
        self.widgets: list[Widget] = []
        self._focus = NADA
        self._cursor = 0
        self._fields: dict[int, str] = {}
        self._order = []
        self._x = np.zeros(0, dtype=np.float32)
        self._y = np.zeros(0, dtype=np.float32)
        self._ancho = np.zeros(0, dtype=np.float32)
        self._alto = np.zeros(0, dtype=np.float32)
        self._z = np.zeros(0, dtype=np.float32)
        self._activos = np.zeros(0, dtype=bool)
        self._dirty = False
        for w in widgets:
            self.add(w)

    def __len__(self) -> int:
        return len(self.widgets)

    def add(self, widget: Widget) -> int:
        """Añade un widget y devuelve su índice. El índice **es** el orden de
        registro, y con él se desempatan los z iguales."""
        if widget.editable:
            self._fields[len(self.widgets)] = widget.etiqueta[: widget.max_length]
        self.widgets.append(widget)
        self.revision += 1
        self._dirty = True
        return len(self.widgets) - 1

    def clear(self) -> None:
        self.widgets.clear()
        self._fields.clear()
        self._focus = NADA
        self._cursor = 0
        self.revision += 1
        self._dirty = True

    def _ensure_compiled(self) -> None:
        """Compila **si hace falta**, y lo hace justo antes de que alguien lea.

        `add` marcaba sucio y **recompilaba**, o sea que construir `n` widgets
        costaba `n` recompilaciones de `n` elementos: **n²**. Medido antes de
        arreglarlo, en esta máquina: 200 widgets **10,580 ms**, 400 **46,138**,
        1.000 **252,287** — un **23,75×** entre 200 y 1.000 donde lo lineal daría
        5,0 y el n² da 25.

        Compilar al leer y no al escribir deja la construcción en `O(n)` total, y
        no cambia nada de lo que se ve desde fuera: el estado compilado ya solo se
        refrescaba en `add` y en `clear`, así que un widget mutado después de
        añadirlo tampoco se veía antes. Esa limitación no es nueva y sigue igual.
        """
        if self._dirty:
            self._recompilar()
            self._dirty = False

    def _recompilar(self) -> None:
        n = len(self.widgets)
        self._x = np.array([w.x for w in self.widgets], dtype=np.float32).reshape(n)
        self._y = np.array([w.y for w in self.widgets], dtype=np.float32).reshape(n)
        self._ancho = np.array([w.ancho for w in self.widgets], dtype=np.float32).reshape(n)
        self._alto = np.array([w.alto for w in self.widgets], dtype=np.float32).reshape(n)
        self._z = np.array([w.z for w in self.widgets], dtype=np.float64).reshape(n)
        # Convertir el orden IEEE finito a claves enteras para radix sort estable.
        self._z[self._z == 0] = 0
        keys = self._z.view(np.uint64).copy()
        negative = self._z < 0
        keys[negative] = ~keys[negative]
        keys[~negative] ^= np.uint64(1 << 63)
        self._order = np.argsort(keys, kind="stable").tolist()
        self._activos = np.array([w.activo for w in self.widgets], dtype=bool).reshape(n)

    def hit(self, x: float, y: float) -> int:
        """Índice del widget bajo `(x, y)`, o `NADA`.

        **El de mayor z entre los que contienen el punto**, y a igual z el
        registrado más tarde. El desempate va escrito porque sin él la respuesta
        depende de cómo ordene `argmax`, que no es un contrato de nadie.
        """
        if not self.widgets:
            return NADA
        self._ensure_compiled()
        # El mismo float32 que usa `hit_many`. Sin esto, las dos rutas
        # discrepaban en el **59,77 %** de los puntos cuando las coordenadas
        # llegaban en `np.float64` —el borde x=0,1 redondea a un lado en 32 bits
        # y al otro en 64—, y el docstring vendía `hit_many` como la misma
        # resolución en lote. El banco pasaba `float` de Python, el único tipo
        # con el que las dos coincidían (hallazgo 11 de la revisión).
        x = float(np.float32(x))
        y = float(np.float32(y))
        dentro = (
            (self._x <= x)
            & (x < self._x + self._ancho)
            & (self._y <= y)
            & (y < self._y + self._alto)
            & self._activos
        )
        if not dentro.any():
            return NADA
        z = np.where(dentro, self._z, -np.inf)
        # `argmax` sobre el z **invertido** para que el empate lo gane el
        # ÚLTIMO: numpy devuelve el primer máximo, y el convenio de interfaz es
        # el contrario («lo último dibujado está encima»).
        return int(len(z) - 1 - np.argmax(z[::-1]))

    def click(self, x: float, y: float, despacho=None) -> str:
        """Resuelve y ejecuta. Devuelve el comando ejecutado, o `""`.

        `despacho` es un dict de `comando -> callable`. Un comando sin entrada
        **no es un error silencioso**: se lanza, porque un botón que no hace
        nada es indistinguible de un botón mal colocado.
        """
        indice = self.hit(x, y)
        self.set_focus(indice)
        if indice == NADA:
            return ""
        comando = self.widgets[indice].comando
        if despacho is not None:
            fn = despacho.get(comando)
            if fn is None:
                raise KeyError(
                    f"el widget {indice} pide el comando {comando!r} y no hay quién lo atienda"
                )
            fn()
        return comando

    @property
    def draw_order(self):
        self._ensure_compiled()
        return self._order

    @property
    def focus(self):
        return self._focus

    @property
    def cursor(self):
        return self._cursor

    def set_focus(self, index):
        if index != NADA and (not 0 <= index < len(self.widgets) or not self.widgets[index].activo):
            raise ValueError("el control no puede recibir el foco")
        self.revision += 1
        self._focus = index
        self._cursor = len(self._fields.get(index, ""))

    def move_focus(self, direction=1):
        size = len(self.widgets)
        index = self._focus
        if index == NADA and direction < 0:
            index = 0
        for _ in range(size):
            index = (index + (1 if direction > 0 else -1)) % size
            if self.widgets[index].activo:
                self.set_focus(index)
                return index
        return NADA

    def text(self, index):
        return self._fields[index]

    def insert(self, text):
        if self._focus not in self._fields:
            return
        value = self._fields[self._focus]
        limit = self.widgets[self._focus].max_length - len(value)
        fragment = "".join(char for char in text if char.isprintable())[:limit]
        self._fields[self._focus] = value[: self._cursor] + fragment + value[self._cursor :]
        self.revision += 1
        self._cursor += len(fragment)

    def _edit(self, key):
        from engine.platform import Key

        value = self._fields[self._focus]
        self.revision += 1
        index = self._cursor
        if key == Key.BACKSPACE and index > 0:
            self._fields[self._focus] = value[: index - 1] + value[index:]
            self._cursor -= 1
        elif key == Key.DELETE:
            self._fields[self._focus] = value[:index] + value[index + 1 :]
        elif key == Key.LEFT:
            self._cursor = max(0, index - 1)
        elif key == Key.RIGHT:
            self._cursor = min(len(value), index + 1)
        elif key == Key.HOME:
            self._cursor = 0
        elif key == Key.END:
            self._cursor = len(value)

    def update(self, state, pad=None):
        """Procesa una muestra consolidada y devuelve el comando activado, si lo hay."""
        from engine.platform import GamepadButton, Key

        if state.interrupted or not state.focused or state.iconified:
            return ""
        command = ""
        for index in range(state.edit_count):
            code = state.edit_events[index]
            if code > 0:
                self.insert(chr(code))
                continue
            if code == state.REVERSE_TAB:
                self.move_focus(-1)
                continue
            key = -code
            if key == Key.TAB:
                self.move_focus()
            elif key == Key.UP:
                self.move_focus(-1)
            elif key == Key.DOWN:
                self.move_focus()
            elif key == Key.ENTER and self._focus != NADA:
                command = self.widgets[self._focus].comando
            elif self._focus in self._fields:
                self._edit(key)
            elif key == Key.LEFT or key == Key.RIGHT:
                self.move_focus(-1 if key == Key.LEFT else 1)
        if pad is not None and pad.connected:
            press = pad.press
            if press[GamepadButton.DPAD_UP] or press[GamepadButton.DPAD_LEFT]:
                self.move_focus(-1)
            elif press[GamepadButton.DPAD_DOWN] or press[GamepadButton.DPAD_RIGHT]:
                self.move_focus()
            if press[GamepadButton.A] and self._focus != NADA:
                command = self.widgets[self._focus].comando
        return command

    def hit_many(self, puntos: np.ndarray) -> np.ndarray:
        """Hit-test de N puntos a la vez, `(n, 2)` → `(n,)` de índices.

        Es la ruta que hace el número del criterio: el bucle por punto en Python
        cuesta un orden de magnitud más, y con 200 widgets y 200 clics eso deja
        de ser ruido.
        """
        puntos = np.asarray(puntos, dtype=np.float32).reshape(-1, 2)
        if not self.widgets:
            return np.full(len(puntos), NADA, dtype=np.int64)
        self._ensure_compiled()
        px = puntos[:, 0][:, None]
        py = puntos[:, 1][:, None]
        dentro = (
            (self._x[None, :] <= px)
            & (px < (self._x + self._ancho)[None, :])
            & (self._y[None, :] <= py)
            & (py < (self._y + self._alto)[None, :])
            & self._activos[None, :]
        )
        z = np.where(dentro, self._z[None, :], -np.inf)
        n = z.shape[1]
        indices = n - 1 - np.argmax(z[:, ::-1], axis=1)
        return np.where(dentro.any(axis=1), indices, NADA).astype(np.int64)


__all__ = ["NADA", "Ui", "Widget"]
