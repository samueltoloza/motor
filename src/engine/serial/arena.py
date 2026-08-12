"""Subsistema 45c de la Fase 13 — el scratch, ligado a su `World`.

El subsistema 31 de la Fase 11 cerró que **el mundo no era la partida**: el
estado de módulo del gameplay sobrevive a cualquier `World`, y guardar solo el
ECS dejaba 15 de 400 agentes divergiendo con el checksum idéntico. La solución
fue declararlo (`ModuleScratch`) para poder guardarlo y restaurarlo.

Quedó un supuesto sin nombrar: **que hay un solo `World` por proceso.** El panel
de la Fase 13 lo midió y no se sostiene.

## Los dos defectos que cierra, con su número

**Dos mundos en un proceso se pisan.** El scratch vive en variables de módulo,
así que dos `World` simulando en el mismo intérprete comparten `_destinos`,
`_elegidos` y el turno del `SliceScheduler`. Medido por el panel: el mismo mundo
A, con los mismos sistemas y el mismo `dt`, da posiciones distintas según corra
solo o junto a un segundo mundo — **10,849192 m** de máximo y solo 48 de 400
agentes intactos. No lanza nada.

Eso no es una curiosidad: el servidor de esta fase hostea mundos, y el streaming
de zona que se quedó fuera los necesita a pares.

**Y lo replicado no es la partida.** Con el ECS bit a bit igualado, un cliente
con scratch fresco diverge del servidor en 60 frames: **0,700023 m** de máximo,
112 de 400 agentes por encima de 1 cm. Restaurando el scratch la divergencia cae
a **0,000000 m exactos**, 400/400 idénticos — o sea que la pieza que falta es
exactamente esa y no ruido de coma flotante.

## Por qué se intercambia y no se reescribe

Hacer el scratch verdaderamente por-`World` obligaría a que cada módulo de
gameplay indexara sus arrays por mundo. Eso es reescribir código de juego, no de
motor, y multiplica por el número de mundos una memoria que hoy es global.

La arena hace lo otro: **guarda el estado de cada mundo aparte y lo intercambia
al entrar**. El módulo no cambia ni una línea — sigue escribiendo en sus
globales— y lo que cambia es qué contenido hay dentro cuando le toca a cada uno.

El coste es una copia por cambio de mundo. En la colonia el scratch declarado son
**786.444 B**, así que un `memcpy` de ese tamaño; el banco lo publica en vez de
suponerlo, porque un intercambio que costara más que el tick convertiría la
solución en el problema.

## Y lo que la arena NO arregla

El orden de fila. El panel midió que la simulación depende de él —**45,47 m**
permutando filas sobre la misma escena— y eso es del ECS y del desempate por
`np.unique`, no del scratch. Está declarado en el §9 del diseño de la fase como
prerrequisito de la predicción, y esta arena no lo toca.
"""

from __future__ import annotations

import numpy as np

from engine.serial.scratch import registered, restore_all, snapshot_all

#: Un bloque de scratch: módulo → pieza → array. Es lo que `snapshot_all`
#: devuelve y lo que el subsistema 48b pondrá en el cable.
type ScratchBlock = dict[str, dict[str, np.ndarray]]


def block_nbytes(block: ScratchBlock) -> int:
    """Bytes que ocupa un bloque. El instrumento del coste, no un adorno."""
    return sum(int(a.nbytes) for pieces in block.values() for a in pieces.values())


class ScratchArena:
    """Guarda un scratch por mundo y lo intercambia al entrar.

    Una arena por proceso. El mundo se identifica por el objeto que se pase
    —normalmente el `World`—, comparado **por identidad**: dos mundos distintos
    con el mismo contenido siguen siendo dos partidas.

    Uso:

    ```python
    arena = ScratchArena()
    with arena.bound(world_a):
        engine_a.tick()
    with arena.bound(world_b):     # world_b no ve nada de world_a
        engine_b.tick()
    ```
    """

    __slots__ = ("_active", "_blocks", "_keys", "_template", "swaps")

    def __init__(self) -> None:
        # La plantilla es el estado de los módulos **tal como están recién
        # importados**, y es lo que hereda un mundo nuevo. No se rellena con
        # ceros: el subsistema 31 midió que reiniciar el scratch empeora las
        # cosas diez veces (216 de 400 agentes divergiendo contra 21), porque
        # ese estado no es basura, es estado del que la simulación depende.
        self._template: ScratchBlock = snapshot_all()
        self._blocks: dict[int, ScratchBlock] = {}
        #: Referencias fuertes a las claves. Sin ellas, un mundo destruido
        #: liberaría su `id()` y el siguiente podría heredarlo — y con él, el
        #: scratch de un muerto.
        self._keys: dict[int, object] = {}
        self._active: int | None = None
        self.swaps = 0

    def __len__(self) -> int:
        return len(self._blocks)

    @property
    def active(self) -> object | None:
        """El mundo que tiene el scratch puesto ahora, o `None`."""
        return None if self._active is None else self._keys[self._active]

    def register(self, world: object) -> None:
        """Da de alta un mundo con una copia limpia de la plantilla.

        Idempotente: registrar dos veces **no** reinicia su estado. Si lo
        hiciera, un `register` de más borraría la partida en curso sin que nada
        fallara — que es la clase de defecto que este módulo existe para cerrar.
        """
        key = id(world)
        if key in self._blocks:
            return
        self._keys[key] = world
        self._blocks[key] = _copy_block(self._template)

    def bound(self, world: object) -> _Binding:
        """Contexto que pone el scratch de `world` mientras dure."""
        self.register(world)
        return _Binding(self, id(world))

    def capture(self, world: object) -> ScratchBlock:
        """El bloque de `world`, copiado. Es lo que va al cable (48b).

        Si es el mundo activo se lee de los módulos, que es donde está la verdad
        en ese momento; si no, del bloque guardado. Sin esa distinción, capturar
        el mundo que está simulando devolvería su estado del último cambio y no
        el de ahora.
        """
        key = id(world)
        if key not in self._blocks:
            raise KeyError(f"el mundo {world!r} no está registrado en esta arena")
        if key == self._active:
            return snapshot_all()
        return _copy_block(self._blocks[key])

    def apply(self, world: object, block: ScratchBlock) -> None:
        """Mete un bloque recibido en `world`. Es lo que hace el cliente.

        Los módulos declarados y los del bloque tienen que casar en los dos
        sentidos: `restore_all` ya lo exige, y aquí se comprueba antes de tocar
        nada para no dejar el mundo a medias.
        """
        key = id(world)
        self.register(world)
        declared, incoming = set(registered()), set(block)
        if declared != incoming:
            raise ScratchArenaMismatch(
                f"el bloque trae {sorted(incoming)} y este proceso declara "
                f"{sorted(declared)}: aplicarlo dejaría el estado vivo de la "
                f"diferencia encima del mundo replicado, y el mundo cuadraría "
                f"mientras el juego se comporta distinto"
            )
        self._blocks[key] = _copy_block(block)
        if key == self._active:
            restore_all(self._blocks[key])

    def forget(self, world: object) -> None:
        """Olvida un mundo. Su scratch se descarta con él."""
        key = id(world)
        if key == self._active:
            raise RuntimeError(
                "no se puede olvidar el mundo activo: sus módulos siguen puestos "
                "y el siguiente en entrar heredaría su estado"
            )
        self._blocks.pop(key, None)
        self._keys.pop(key, None)

    # -- interno -----------------------------------------------------------

    def _enter(self, key: int) -> None:
        # **Aquí NO se guarda el mundo saliente**, y la razón la encontró la
        # campaña de mutación: con la guarda de anidamiento puesta, `_enter`
        # solo se alcanza con `_active is None`, así que ese guardado era código
        # muerto — el mutante que lo borraba no tumbaba ni un test. Quien guarda
        # es `_exit`, que es donde el mundo termina su turno.
        if self._active == key:
            return
        restore_all(self._blocks[key])
        self._active = key
        self.swaps += 1

    def _exit(self, key: int) -> None:
        if self._active != key:
            return
        self._blocks[key] = snapshot_all()
        self._active = None


class ScratchArenaMismatch(RuntimeError):
    """El bloque recibido no casa con lo que este proceso declara."""


class _Binding:
    """El contexto que devuelve `bound`. No es reentrante a propósito: anidar
    dos mundos dejaría al de dentro escribiendo sobre el de fuera."""

    __slots__ = ("_arena", "_key")

    def __init__(self, arena: ScratchArena, key: int) -> None:
        self._arena = arena
        self._key = key

    def __enter__(self) -> ScratchArena:
        if self._arena._active is not None and self._arena._active != self._key:
            # Cambiar de mundo con otro dentro de su `with` es legal —el
            # servidor tickea uno tras otro— pero ANIDARLOS no: el de dentro
            # dejaría su scratch puesto al salir y el de fuera seguiría
            # simulando con él.
            raise RuntimeError(
                "hay otro mundo activo en esta arena: los mundos se turnan, no "
                "se anidan. Anidarlos dejaría al de fuera simulando con el "
                "scratch del de dentro"
            )
        self._arena._enter(self._key)
        return self._arena

    def __exit__(self, *_exc) -> None:
        self._arena._exit(self._key)


def _copy_block(block: ScratchBlock) -> ScratchBlock:
    return {
        mod: {name: np.array(a, copy=True) for name, a in pieces.items()}
        for mod, pieces in block.items()
    }
