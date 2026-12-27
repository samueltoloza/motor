"""Guardado y carga del mundo (L2) — subsistema 5 de la Fase 10.

Dos operaciones y una medida:

- `save(world, ruta)` / `load(world, ruta)` — vuelcan y reconstruyen el estado
  del ECS.
- `checksum(world)` — **se calcula desde el MUNDO, no desde lo volcado.** Esa
  frase es la corrección de un error real: en la Fase 6b el checksum salía del
  volcado, así que **omitir un componente era invisible** —no estaba en el
  volcado, luego no estaba en el checksum, luego los dos coincidían—. Calcularlo
  desde el mundo hace que lo omitido siga contando.

Lo que el formato **no** guarda, dicho antes de que alguien lo descubra: el
estado que vive fuera del `World`. El scratch de módulo del gameplay
—`_destinos`, `_elegidos`, `SliceScheduler._ultimo` (262.144 B medidos)—
sobrevive al mundo, y el panel reprodujo dos cargas con estado ECS **idéntico**,
mismo checksum (`4037c03a13511509`) y comportamiento divergente a los 60 frames:
88 agentes de 400. Por eso el criterio C5 tiene un cuarto subcriterio
**conductual**: cargar y simular N frames tiene que dar el mismo checksum que
simular N frames. Un mundo bit-idéntico puede comportarse distinto, y el
checksum solo no lo ve.
"""

import hashlib
import operator
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from engine.ecs import World
from engine.serial.scratch import restore_all, snapshot_all

#: Cabecera que se **escribe**. La versión sube cuando el formato deja de ser
#: legible, no cuando se añade un componente: los componentes viajan por nombre.
#:
#: W02 añade el índice de frame al final del fichero (§ `SaveInfo`). Un W01 se
#: sigue leyendo —el bloque nuevo es un sufijo— y se monta con frame 0, que es
#: exactamente lo que esos ficheros significaban cuando se escribieron.
MAGIC = b"MOTORW03"

#: Versiones que este motor sabe montar, de la más vieja a la actual.
#: W03 añade el SCRATCH DE MÓDULO (subsistema 31). Las tres versiones se leen:
#: una partida vieja simplemente no trae scratch, y eso es exactamente lo que
#: era antes — no un error, sino el estado que C5(d) medía en 15/400.
MAGICS_LEGIBLES = (b"MOTORW01", b"MOTORW02", b"MOTORW03")


@dataclass(frozen=True, slots=True)
class SaveInfo:
    """Lo que la partida trae **fuera del `World`**. Hoy: el índice de frame.

    No va en el `World` porque no es del mundo: es del reloj de la ejecución.
    Y no va en el `checksum` por lo mismo —la huella se calcula desde el mundo y
    solo del mundo—, así que los tres primeros subcriterios de C5 siguen
    midiendo lo que medían.

    Que exista este canal es el hallazgo del subcriterio conductual: dos mundos
    con el mismo checksum se comportan distinto si el contador de frames no
    viaja, porque los sistemas trocean trabajo por ``ctx.frame``.
    """

    frame_index: int = 0
    #: Módulos cuyo scratch traía la partida (subsistema 31). Vacío en W01/W02.
    #: Se publica porque «la partida no traía scratch» y «el juego no declaró
    #: ninguno» son estados distintos con el mismo síntoma.
    scratch_modules: tuple[str, ...] = ()


def checksum(world: World) -> str:
    """Huella hexadecimal del estado del mundo. **Desde el mundo.**

    Contenido enumerado (enmienda E5 del panel, punto por punto):

    1. Firma del arquetipo, por nombres cualificados y **ordenada**: dos mundos
       con los mismos datos y los arquetipos creados en otro orden dan la misma
       huella. Sin esto, el tercer subcriterio de C5 —«el formato sobrevive a un
       cambio de orden de arquetipos»— sería infalsable.
    2. Entidades de cada fila.
    3. Columnas **recortadas a `count`**. El 51,9 % de los bytes por encima de
       `count` es basura de swap-remove: incluirla hace que el checksum no
       converja jamás, porque un mundo reconstruido compacta.
    4. Versiones de change-detection, por componente.
    5. Generaciones del asignador.
    6. Free-list **en orden**: es una pila, y reordenarla cambia qué índice se
       recicla.
    """
    foto = world.snapshot()
    h = hashlib.blake2b(digest_size=8)
    for tabla in foto.tables:
        for name_ in tabla.signature:
            h.update(name_.encode("utf-8"))
            h.update(b"\x1f")
        h.update(b"\x1e")
        h.update(np.ascontiguousarray(tabla.entities, dtype=np.int64).tobytes())
        for clave, col in sorted(tabla.columns.items()):
            h.update(clave.encode("utf-8"))
            h.update(str(col.dtype).encode("ascii"))
            h.update(np.ascontiguousarray(col).tobytes())
        for clave, version in sorted(tabla.versions.items()):
            h.update(clave.encode("utf-8"))
            h.update(struct.pack("<q", int(version)))
        h.update(b"\x1d")
    h.update(np.ascontiguousarray(foto.generations, dtype=np.int64).tobytes())
    h.update(b"\x1c")
    h.update(np.ascontiguousarray(foto.free_list, dtype=np.int64).tobytes())
    h.update(struct.pack("<q", int(foto.retired)))
    return h.hexdigest()


def _escribir_bloque(salida, datos: bytes) -> None:
    salida.write(struct.pack("<Q", len(datos)))
    salida.write(datos)


def _leer_bloque(entrada) -> bytes:
    (n,) = struct.unpack("<Q", entrada.read(8))
    return entrada.read(n)


def _escribir_texto(salida, texto: str) -> None:
    _escribir_bloque(salida, texto.encode("utf-8"))


def _leer_texto(entrada) -> str:
    return _leer_bloque(entrada).decode("utf-8")


def save(world: World, ruta, *, frame_index: int = 0) -> int:
    """Vuelca el mundo. Devuelve los bytes escritos.

    El volcado sale de `snapshot()`, así que hereda su canonicidad: el orden de
    tablas y de columnas no depende de en qué orden se crearon los arquetipos.

    ``frame_index`` es el contador del reloj de la ejecución. Va aquí y no en el
    `World` porque no es del mundo, y es parámetro y no lectura de un `Engine`
    porque este módulo es **L2**: guardar no puede exigir un runtime, igual que
    no puede exigir un adaptador gráfico. Quien tenga el motor delante usa
    `Engine.save_game()`, que lo rellena solo.
    """
    if isinstance(frame_index, bool):
        raise ValueError("frame_index debe ser entero")
    try:
        frame_index = operator.index(frame_index)
    except TypeError as error:
        raise ValueError("frame_index debe ser entero") from error
    if not 0 <= frame_index < 1 << 63:
        raise ValueError("frame_index debe ser un entero no negativo de 63 bits")
    foto = world.snapshot()
    ruta = Path(ruta)
    with ruta.open("wb") as salida:
        salida.write(MAGIC)
        salida.write(struct.pack("<I", len(foto.tables)))
        for tabla in foto.tables:
            salida.write(struct.pack("<I", len(tabla.signature)))
            for name_ in tabla.signature:
                _escribir_texto(salida, name_)
            salida.write(struct.pack("<Q", len(tabla.entities)))
            _escribir_bloque(salida, np.ascontiguousarray(tabla.entities).tobytes())
            salida.write(struct.pack("<I", len(tabla.columns)))
            for clave, col in sorted(tabla.columns.items()):
                _escribir_texto(salida, clave)
                _escribir_texto(salida, str(col.dtype))
                salida.write(struct.pack("<I", col.ndim))
                for dim in col.shape:
                    salida.write(struct.pack("<Q", dim))
                _escribir_bloque(salida, np.ascontiguousarray(col).tobytes())
            salida.write(struct.pack("<I", len(tabla.versions)))
            for clave, version in sorted(tabla.versions.items()):
                _escribir_texto(salida, clave)
                salida.write(struct.pack("<q", int(version)))
        _escribir_bloque(salida, np.ascontiguousarray(foto.generations).tobytes())
        _escribir_bloque(salida, np.ascontiguousarray(foto.free_list).tobytes())
        salida.write(struct.pack("<q", int(foto.retired)))
        salida.write(struct.pack("<q", int(frame_index)))
        # W03: el estado de módulo declarado. Va al FINAL para que un lector de
        # W02 que se encuentre un W03 no se descoloque leyendo el mundo.
        pieces_ = snapshot_all()
        salida.write(struct.pack("<I", len(pieces_)))
        for module_, fields in pieces_.items():
            _escribir_texto(salida, module_)
            salida.write(struct.pack("<I", len(fields)))
            for name_, valor in sorted(fields.items()):
                _escribir_texto(salida, name_)
                arr = np.ascontiguousarray(valor)
                _escribir_texto(salida, arr.dtype.str)
                salida.write(struct.pack("<I", arr.ndim))
                for d in arr.shape:
                    salida.write(struct.pack("<Q", int(d)))
                _escribir_bloque(salida, arr.tobytes())
    return ruta.stat().st_size


class SaveError(RuntimeError):
    """El fichero no se puede montar sobre este motor."""


def load(world: World, ruta) -> SaveInfo:
    """Reconstruye el mundo desde el fichero. **El mundo debe estar vacío.**

    Cargar sobre un mundo poblado mezclaría dos partidas sin decirlo: se exige
    vacío y se comprueba, en vez de vaciarlo por dentro y que el llamante crea
    que conservó algo.

    Devuelve lo que viaja fuera del mundo (`SaveInfo`). El valor de retorno se
    puede ignorar y el mundo queda igual de bien montado — y esa comodidad es
    justo el modo de fallo que `Engine.load_game()` cierra: quien ignore el
    índice de frame no verá nada roto, solo una partida que se comporta distinto.
    """
    if any(t.count for t in world._tables.values()):
        raise SaveError("load() exige un mundo vacío: hay entidades vivas")
    ruta = Path(ruta)
    with ruta.open("rb") as entrada:
        cabecera = entrada.read(len(MAGIC))
        if cabecera not in MAGICS_LEGIBLES:
            raise SaveError(f"{ruta}: no es un mundo de este motor")
        (n_tablas,) = struct.unpack("<I", entrada.read(4))
        tablas = []
        for _ in range(n_tablas):
            (n_firma,) = struct.unpack("<I", entrada.read(4))
            firma = tuple(_leer_texto(entrada) for _ in range(n_firma))
            (n_filas,) = struct.unpack("<Q", entrada.read(8))
            entidades = np.frombuffer(_leer_bloque(entrada), dtype=np.int64)
            (n_cols,) = struct.unpack("<I", entrada.read(4))
            columnas = {}
            for _ in range(n_cols):
                clave = _leer_texto(entrada)
                dtype = np.dtype(_leer_texto(entrada))
                (ndim,) = struct.unpack("<I", entrada.read(4))
                forma = tuple(struct.unpack("<Q", entrada.read(8))[0] for _ in range(ndim))
                columnas[clave] = np.frombuffer(_leer_bloque(entrada), dtype=dtype).reshape(forma)
            (n_ver,) = struct.unpack("<I", entrada.read(4))
            versiones = {}
            for _ in range(n_ver):
                clave = _leer_texto(entrada)
                (version,) = struct.unpack("<q", entrada.read(8))
                versiones[clave] = version
            tablas.append((firma, n_filas, entidades, columnas, versiones))
        generaciones = np.frombuffer(_leer_bloque(entrada), dtype=np.int64)
        libres = np.frombuffer(_leer_bloque(entrada), dtype=np.int64)
        (retirados,) = struct.unpack("<q", entrada.read(8))
        cola = entrada.read(8)
        if cabecera == b"MOTORW01":
            frame_index = 0
        elif len(cola) != 8:
            raise SaveError(f"{ruta}: fichero W02 truncado, falta el índice de frame")
        else:
            (frame_index,) = struct.unpack("<q", cola)
            if frame_index < 0:
                raise SaveError("el índice de simulación guardado es negativo")
        # W03: el scratch de módulo. Un W01/W02 no lo trae, y eso NO es un
        # error: es exactamente el estado que C5(d) medía en 15 de 400.
        pieces_: dict[str, dict[str, np.ndarray]] = {}
        if cabecera == b"MOTORW03":
            try:
                (n_modulos,) = struct.unpack("<I", entrada.read(4))
                for _ in range(n_modulos):
                    module_ = _leer_texto(entrada)
                    (n_fields,) = struct.unpack("<I", entrada.read(4))
                    fields: dict[str, np.ndarray] = {}
                    for _ in range(n_fields):
                        name_ = _leer_texto(entrada)
                        dtype = np.dtype(_leer_texto(entrada))
                        (ndim,) = struct.unpack("<I", entrada.read(4))
                        forma = tuple(struct.unpack("<Q", entrada.read(8))[0] for _ in range(ndim))
                        fields[name_] = np.frombuffer(_leer_bloque(entrada), dtype=dtype).reshape(
                            forma
                        )
                    pieces_[module_] = fields
            except (struct.error, ValueError) as exc:
                # Un W03 truncado tiene que decirlo. Sin esto, numpy lanza «buffer
                # size must be a multiple of element size» —cierto y opaco— y quien
                # lo lea buscará el fallo en el scratch en vez de en el fichero.
                raise SaveError(f"{ruta}: fichero W03 truncado en el scratch") from exc

    _montar(world, tablas, generaciones, libres, retirados)
    # SIEMPRE, aunque el fichero no traiga scratch. El `if pieces_:` que había
    # aquí era la otra mitad de la asimetría: con un W01 o un W02 —que por
    # definición no lo traen— `restore_all` NI SE LLAMABA, así que un juego con
    # scratch declarado cargaba una partida vieja y se quedaba con su estado
    # vivo encima. Medido sobre el slice: 15 de 400 agentes divergiendo, sin que
    # `load()` lanzara. Ahora esa partida falla y dice por qué.
    #
    # Va DESPUÉS de montar el mundo a propósito: si el scratch no casa, el mundo
    # ya está bien y el error señala al scratch, que es donde está el problema.
    restore_all(pieces_)
    return SaveInfo(frame_index=frame_index, scratch_modules=tuple(sorted(pieces_)))


def _montar(world: World, tablas, generaciones, libres, retirados) -> None:
    """Reconstruye las tablas del mundo desde los datos leídos.

    Se toca el estado interno del `World` a propósito y con la puerta abierta:
    montar una partida por la API pública —`spawn` entidad a entidad— no puede
    reproducir ni las generaciones, ni la free-list, ni las versiones, que son
    tres de las seis cosas que el checksum cuenta.
    """
    from engine.ecs.components import _registry_by_name as por_nombre

    for firma, n_filas, entidades, columnas, versiones in tablas:
        metas = []
        for name_ in firma:
            meta = por_nombre.get(name_)
            if meta is None:
                raise SaveError(
                    f"el fichero trae el componente {name_!r} y este motor no lo conoce: "
                    f"impórtalo antes de cargar"
                )
            metas.append(meta)
        signature = frozenset(m.id for m in metas)
        tabla = world._table_for(signature)
        n_filas = int(n_filas)
        if n_filas > tabla.capacity:
            tabla._grow_to(n_filas)
        tabla.entities[:n_filas] = entidades
        for clave, col in columnas.items():
            nombre_comp, campo = clave.rsplit(".", 1)
            meta = por_nombre[nombre_comp]
            tabla.columns[meta.id][campo][:n_filas] = col
        tabla.count = n_filas
        for clave, version in versiones.items():
            meta = por_nombre[clave]
            tabla.versions[meta.id] = int(version)
        for fila in range(n_filas):
            indice = _indice_de(int(tabla.entities[fila]))
            world._ensure_index(indice)
            world._entity_table[indice] = tabla
            world._entity_row[indice] = fila
    world._allocator.restore(generaciones, libres, retirados)
    world._archetype_epoch += 1
    world._match_cache.clear()


def _indice_de(entidad: int) -> int:
    from engine.ecs.entity import unpack

    return unpack(entidad)[0]


__all__ = ["MAGIC", "MAGICS_LEGIBLES", "SaveError", "SaveInfo", "checksum", "load", "save"]
