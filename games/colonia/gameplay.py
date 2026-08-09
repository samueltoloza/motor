"""Colonia — la lógica del vertical slice de la Fase 6.

**Este módulo es el juego, no el motor.** Solo usa API pública de `engine`, y un
test estático lo verifica (criterio 4 de la fase). Es también el módulo que se
recarga en caliente: por eso aquí solo hay componentes y sistemas, y el montaje
—ventana, materiales, cámara— vive en `__main__.py`, que no se recarga.

El agente decide con utility AI por lotes, elige el recurso libre más cercano con
la consulta espacial del motor, camina hasta él, lo recolecta y lo lleva al
almacén. Nada de esto es un truco del juego: los tres patrones son del motor
(`engine.ai`) y el juego los compone.

Dos decisiones que vienen medidas del panel de diseño y **no son negociables**:

- **El estado del agente es una columna `u8`, jamás un tag.** Un tag por estado
  es mudanza de arquetipo por cambio de decisión: 308–1.038× más caro.
- **La relación agente→objetivo es un índice denso en columna**, no `world.get()`
  por agente, que cuesta 54,4× más.
"""

import math
import time

import numpy as np

from engine.ai import (
    Consideration,
    Curve,
    SliceScheduler,
    UtilityBrain,
    UtilityPolicy,
)
from engine.ecs import component, f32, system, u8, u32
from engine.physics import CollisionWorld
from engine.serial import ModuleScratch
from engine.spatial import SpatialGrid

# --- parámetros de la colonia ------------------------------------------------

VELOCIDAD = 6.0
RADIO_LLEGADA = 1.5
CARGA_MAXIMA = 3
SIN_OBJETIVO = np.uint32(0xFFFFFFFF)

# Acciones. El índice de esta tupla ES el valor de la columna `Agente.accion`.
BUSCAR, RECOLECTAR, DEPOSITAR, DESCANSAR = range(4)
ACCIONES = ("buscar", "recolectar", "depositar", "descansar")

POLITICA = UtilityPolicy(
    actions=ACCIONES,
    considerations=(
        # Con curva logística: la fatiga no importa hasta que importa mucho,
        # que es de lo que va la utility AI. Sin curvas esto sería una suma
        # ponderada y todos los agentes se comportarían igual de linealmente.
        Consideration("fatiga", Curve.LOGISTIC),
        Consideration("carga", Curve.QUADRATIC),
        # Estas dos existen por un modo de fallo que costó una colonia entera:
        # con **todas** las consideraciones cerca de cero, todas las
        # puntuaciones valen casi lo mismo y `argmax` elige por el peso
        # residual. La primera política tenía tres consideraciones que valían 0
        # al arrancar (fatiga baja, carga vacía, objetivo lejano) y el peso más
        # alto de la fila viva era el de «descansar»: **los 3.000 agentes
        # descansaron para siempre**, con la conservación de recursos intacta y
        # cero recolecciones. Una política necesita una consideración que
        # **empuje al estado de arranque**, y el instrumento de progreso del
        # criterio 3 es lo que lo delató — el invariante solo, no.
        # «Tengo trabajo que hacer ahí fuera»: no tengo montón, **o lo tengo y
        # aún no he llegado**. La segunda mitad es la que faltaba, y su ausencia
        # mataba la colonia por un camino distinto del anterior: un agente con
        # reserva pero lejos no tenía NINGUNA acción que le empujara a caminar
        # —«buscar» solo puntuaba sin objetivo, «recolectar» solo estando
        # encima— así que ganaba «descansar», que lo deja quieto. Medido: última
        # recolección en el frame 53 de 2.500, con 1.165 montones vivos y 10.551
        # de comida intacta.
        Consideration("tengo_que_ir", Curve.LINEAR),
        Consideration("en_el_objetivo", Curve.LINEAR),
    ),
    weights=np.array(
        # buscar  recolectar  depositar  descansar
        [
            [0.05, 0.05, 0.10, 0.90],  # fatiga
            [0.05, 0.05, 0.95, 0.10],  # carga
            [0.85, 0.05, 0.10, 0.10],  # hay que ir a por comida
            [0.05, 0.95, 0.15, 0.05],  # ya está encima → recolectar
        ],
        dtype=np.float32,
    ),
)


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Agente:
    """Todo el estado de decisión de un agente, en columnas.

    `accion` es el estado, y es un `u8` por lo dicho arriba. `objetivo` es el
    índice DENSO del recurso, no una referencia a entidad.
    """

    accion: u8
    fatiga: f32
    carga: f32
    objetivo: u32
    cerca: f32


@component
class Recurso:
    """Un montón de comida y **cuántos recolectores más admite**.

    `plazas` es un conteo, no un booleano, y esa diferencia se pagó midiendo:
    con reserva exclusiva 1:1 y ~1 montón por agente, en régimen permanente casi
    todos los montones están tomados y **el 79–84 % de las consultas espaciales
    no encontraban candidato** — cada una gastando su anillo de celdas para
    nada. Con plazas múltiples la escasez deja de ser artificial. El panel de
    diseño listó la capacidad > 1 como no explorada; aquí está la razón de que
    haga falta.
    """

    cantidad: f32
    plazas: u8


@component
class Material:
    """Índice de material, que la feature de render lee. El color delata el
    estado del agente, que es como se observa el slice sin UI."""

    slot: u32


@component
class Colonia:
    """Estado global del juego, en una entidad singleton.

    Es la vía pública para el estado que no es por-entidad, y sobrevive al hot
    reload igual que cualquier otra columna.
    """

    almacenado: f32
    recolecciones: u32
    frame: u32


# --- estado del subsistema de IA (no es estado de juego) ---------------------
#
# Vive en el módulo porque es infraestructura reutilizable, no la partida: se
# reconstruye tras un reload sin perder nada.

CAPACITY = 32_768
SLICES = 8

_brain = UtilityBrain(POLITICA, capacity=CAPACITY)
_turnos = SliceScheduler(slices=SLICES, capacity=CAPACITY)
_features = tuple(np.empty(CAPACITY, dtype=np.float32) for _ in range(POLITICA.n_considerations))
_scratch_u8 = np.empty(CAPACITY, dtype=np.uint8)
_scratch_bool = np.empty(CAPACITY, dtype=bool)


def turnos() -> SliceScheduler:
    """El programador de rebanadas, para que el arnés lea sus instrumentos."""
    return _turnos


# --- sistemas ----------------------------------------------------------------


@system(
    queries=[dict(comps=(Agente,), write=(Agente,))],
    reads=(Agente,),
    writes=(Agente,),
)
def necesidades(ctx) -> None:
    """La fatiga sube con el tiempo. Vectorizado sobre la columna entera."""
    for (ag,) in ctx.queries[0]:
        np.add(ag.fatiga, np.float32(0.04 * ctx.dt), out=ag.fatiga)
        np.clip(ag.fatiga, 0.0, 1.0, out=ag.fatiga)


@system(
    queries=[dict(comps=(Agente,), write=(Agente,))],
    reads=(Agente,),
    writes=(Agente,),
)
def decidir(ctx) -> None:
    """Utility AI por lotes, **troceada**: solo decide 1/S de los agentes.

    El trabajo se reparte, no se concentra: concentrar cuesta 1,32× más de media
    y produce picos de 22–35× la mediana.
    """
    for (ag,) in ctx.queries[0]:
        n = len(ag.accion)
        if n == 0:
            continue
        seleccion = _turnos.current(n)
        fatiga = ag.fatiga[seleccion]
        k = len(fatiga)
        if k == 0:
            continue
        _features[0][:k] = fatiga
        np.divide(ag.carga[seleccion], np.float32(CARGA_MAXIMA), out=_features[1][:k])
        # Las dos consideraciones de situación se **derivan** de columnas que ya
        # existen: no hacen falta columnas nuevas para decir «no tengo destino»
        # y «ya estoy encima de él».
        sin_obj = ag.objetivo[seleccion] == SIN_OBJETIVO
        # `en_el_objetivo` y `tengo_que_ir` son complementarias a propósito:
        # entre las dos cubren TODO agente que no esté depositando, así que
        # siempre hay una acción de trabajo con puntuación alta y «descansar»
        # solo gana cuando la fatiga es de verdad alta.
        np.logical_and(~sin_obj, ag.cerca[seleccion] <= 0.05, out=_scratch_bool[:k])
        _features[3][:k] = _scratch_bool[:k]
        _features[2][:k] = ~_scratch_bool[:k]

        acciones = _scratch_u8[:k]
        _brain.decide(
            (_features[0][:k], _features[1][:k], _features[2][:k], _features[3][:k]),
            acciones,
        )
        ag.accion[seleccion] = acciones
        _turnos.mark(seleccion, int(ctx.frame))


@system(
    queries=[dict(comps=(Pos, Agente), write=(Pos, Agente))],
    reads=(Pos, Agente),
    writes=(Pos, Agente),
)
def mover(ctx) -> None:
    """Camina hacia el destino. Solo los agentes que tienen uno.

    El destino en sí lo fija `asignar_objetivos`, que corre en el arnés porque
    necesita las dos tablas (agentes y recursos) a la vez.
    """
    for pos, ag in ctx.queries[0]:
        # Se mueve **todo el que no descansa**, no solo el que tiene reserva.
        # Antes «tener destino» era tener objetivo o ir a depositar, y eso
        # dejaba clavados a los que no encontraban candidato: como no se movían,
        # no cambiaban de celda, y como no cambiaban de celda seguían sin
        # encontrar. Ese bucle es el que mataba la colonia. Ahora
        # `asignar_objetivos` les da un destino de vagabundeo y aquí se mueven.
        tiene = ag.accion != DESCANSAR
        if not tiene.any():
            continue
        destino = _destinos[: len(ag.objetivo)]
        d = destino - pos.xyz
        dist = np.sqrt(np.einsum("ij,ij->i", d, d))
        np.divide(dist, np.float32(40.0), out=ag.cerca)
        np.clip(ag.cerca, 0.0, 1.0, out=ag.cerca)
        avanza = tiene & (dist > RADIO_LLEGADA)
        if not avanza.any():
            continue
        paso = np.float32(VELOCIDAD * ctx.dt)
        escala = np.where(avanza, paso / np.maximum(dist, 1e-6), 0.0).astype(np.float32)
        pos.xyz += d * escala[:, None]


# Buffer de destinos por agente, que `asignar_objetivos` rellena y `mover` lee.
# Es del juego, preasignado una vez (Constitución §5).
_destinos = np.zeros((CAPACITY, 3), dtype=np.float32)


def destinos() -> np.ndarray:
    return _destinos


# --- objetivos: consulta espacial + reserva ---------------------------------

ALMACEN = np.array([0.0, 0.0, 0.0], dtype=np.float32)
# Radio al que se manda a vagar a quien no encuentra montón. El arnés lo ajusta
# a la escena con `configurar_grid`.
MUNDO_VAGAR = 110.0

# La **cota de candidatos** que el diseño obliga a declarar. El tamaño de celda
# NO puede ser una constante: la consulta mira (2r+1)² celdas, así que su coste
# es el número de candidatos por celda, y ese número crece con la densidad de
# recursos. Con celda fija de 12 el slice escalaba superlinealmente — 2,29 ms a
# 3.000 agentes, 6,31 a 10.000 y **36,2 a 20.000** — porque a 22.000 recursos
# había 55 por celda y cada agente comparaba contra ~1.375.
#
# Se dimensiona para ~4 candidatos por celda, que con rings=2 son ~100 por
# consulta: suficientes para que el más cercano esté dentro y pocos para que la
# consulta sea barata.
OBJETIVOS_POR_CELDA = 4.0
RINGS = 2
_RECONSTRUIR_CADA = 8  # amortizado: reconstruir cada frame domina el frame
_elegidos = np.empty(CAPACITY, dtype=np.int32)

# ── El scratch de este módulo, DECLARADO (subsistema 31 de la Fase 11) ──────
#
# Estas variables sobreviven a cualquier `World`, así que guardar el mundo NO
# guarda la partida: la Fase 10 lo midió en 15 de 400 agentes divergentes con un
# checksum de mundo IDÉNTICO. Antes se enumeraban a mano en el banco de C5(d), y
# esa enumeración lejana era el defecto — cada pieza nueva había que acordarse
# de añadirla allí. Aquí están al lado de su definición.
#
# `_features`, `_scratch_u8` y `_scratch_bool` NO se declaran, y es deliberado:
# son búferes de trabajo que cada sistema reescribe entero antes de leerlo, así
# que su contenido entre frames no lo observa nadie. Declararlos engordaría la
# partida sin cambiar una sola decisión del juego.
SCRATCH = ModuleScratch("games.colonia.gameplay")
SCRATCH.array("destinos", _destinos)
SCRATCH.array("elegidos", _elegidos)
SCRATCH.array("almacen", ALMACEN)
SCRATCH.field("turno", _turnos, "turn")
SCRATCH.array("turnos_ultimo", _turnos.last_seen)
_grid = SpatialGrid(origin=(-120.0, -120.0), extent=(240.0, 240.0), cell_size=12.0)


def configurar_grid(n_objetivos: int, lado: float) -> SpatialGrid:
    """Redimensiona la rejilla para la densidad real de la escena.

    Se llama una vez, al montar: el tamaño de celda es un parámetro **declarado**
    de la escena, no un número heredado.
    """
    global _grid, MUNDO_VAGAR
    MUNDO_VAGAR = float(lado)
    celdas_por_lado = max(math.sqrt(max(n_objetivos, 1) / OBJETIVOS_POR_CELDA), 1.0)
    _grid = SpatialGrid(
        origin=(-lado, -lado),
        extent=(2 * lado, 2 * lado),
        cell_size=(2 * lado) / celdas_por_lado,
    )
    return _grid


def grid() -> SpatialGrid:
    return _grid


# Instrumento del FALLBACK que el diseño obliga a declarar: cuántos agentes
# pidieron objetivo y se quedaron sin candidato. Sin contarlo, una celda mal
# dimensionada deja agentes parados en silencio — el panel midió un 16,16 %.
# --- Perfil interno de `asignar_objetivos` (subsistema 19 de la Fase 11) ------
#
# El sistema es el **56 % del presupuesto** y nadie sabía de qué estaba hecho: el
# panel de la fase lo midió por fuera (4,31 ms) y dejó explícitamente sin medir
# su reparto interno, que es justo lo que decide si se puede bajar.
#
# El instrumento vive DENTRO del sistema real y no en una réplica: una réplica
# mediría la réplica. Apagado por omisión cuesta una comparación booleana por
# marca —seis por frame—, y el banco publica ese sobrecoste en vez de suponerlo.
_PERFIL: dict[str, float] = {}
_PERFIL_ACTIVO = False
_PERFIL_ULTIMO = 0.0


def perfil_activar(activo: bool = True) -> None:
    """Enciende o apaga el perfil interno. **Solo para bancos.**"""
    global _PERFIL_ACTIVO, _PERFIL_ULTIMO
    _PERFIL_ACTIVO = bool(activo)
    _PERFIL.clear()
    _PERFIL_ULTIMO = time.perf_counter()


def perfil_leer() -> dict[str, float]:
    """Los segundos acumulados por partida desde el último `perfil_activar`."""
    return dict(_PERFIL)


def _marca_inicio() -> None:
    global _PERFIL_ULTIMO
    if _PERFIL_ACTIVO:
        _PERFIL_ULTIMO = time.perf_counter()


def _marca(nombre: str) -> None:
    """Anota el tiempo desde la marca anterior. No-op con el perfil apagado."""
    global _PERFIL_ULTIMO
    if not _PERFIL_ACTIVO:
        return
    ahora = time.perf_counter()
    _PERFIL[nombre] = _PERFIL.get(nombre, 0.0) + (ahora - _PERFIL_ULTIMO)
    _PERFIL_ULTIMO = ahora


_pedidos = 0
_sin_candidato = 0


def fallback() -> tuple[int, int]:
    """(pedidos, sin candidato) acumulados. Para el arnés."""
    return _pedidos, _sin_candidato


@system(
    queries=[
        dict(comps=(Pos, Agente), write=(Agente,)),
        dict(comps=(Pos, Recurso), write=(Recurso,)),
    ],
    reads=(Pos, Agente, Recurso),
    writes=(Agente, Recurso),
)
def asignar_objetivos(ctx) -> None:
    """Elige el recurso libre más cercano, con reserva exclusiva.

    Es **dirigido por evento**: solo eligen los agentes que no tienen destino.
    Recalcular por rebanada tiraría el trabajo de quien ya iba a algún sitio, y
    en régimen permanente solo reeligen el 5–8 % por frame.

    La reserva es la parte que no se puede vectorizar ingenuamente: dos agentes
    que eligen el mismo recurso en el mismo frame tienen que desempatar. Se
    resuelve con `np.unique`, que devuelve el primer índice de cada valor — o
    sea, un ganador por recurso, sin bucle por agente.
    """
    _marca_inicio()
    agentes = list(ctx.queries[0])
    recursos = list(ctx.queries[1])
    if not agentes or not recursos:
        return
    if len(agentes) > 1 or len(recursos) > 1:
        # Este sistema resuelve dos tablas a la vez y solo sabe leer la primera
        # de cada una. Con un segundo arquetipo, la mitad de la colonia no
        # decidía destino, no recolectaba y **ni siquiera se movía**, sin un
        # solo log. La deuda estaba declarada; el silencio no.
        raise RuntimeError(
            f"asignar_objetivos ve {len(agentes)} tablas de agentes y {len(recursos)} de "
            f"recursos, y solo sabe resolver una de cada. Un segundo arquetipo dejaría a "
            f"esas entidades inertes en silencio."
        )
    pos_ag, ag = agentes[0]
    pos_rec, rec = recursos[0]
    n = len(ag.accion)
    if n == 0:
        return
    _marca("preludio")

    # El índice se reconstruye amortizado, no cada frame: su coste es O(celdas)
    # y reconstruirlo entero cada frame domina el frame (66–83 %).
    #
    # `generation == 0` fuerza la primera: `Engine.step(tick=True)` avanza el
    # reloj **antes** de correr los sistemas, así que el primer frame que se ve
    # aquí es el 1 y el `% 8` no acertaba hasta el frame 8. Resultado medido:
    # los frames 1..7 fallaban el 100 % de las consultas contra una rejilla
    # vacía. También cubre el caso de después de un hot reload, donde el módulo
    # se re-ejecuta y la rejilla vuelve a nacer sin construir.
    if _grid.generation == 0 or int(ctx.frame) % _RECONSTRUIR_CADA == 0:
        _grid.rebuild(pos_rec.xyz[:, ::2])
    _marca("rejilla")

    # El destino se **re-deriva** de la reserva cada frame en vez de fiarse del
    # buffer. `_destinos` es estado de módulo y `importlib.reload` lo pone a
    # ceros mientras `ag.objetivo` sobrevive en el mundo: tras un hot reload,
    # los 256 agentes con reserva viva salían disparados al almacén con su
    # destino a (0,0,0), y el informe de recarga decía `ok=True`. Cuesta una
    # indexación vectorizada por frame y elimina la dependencia.
    con_objetivo = ag.objetivo != SIN_OBJETIVO
    if con_objetivo.any():
        _destinos[:n][con_objetivo] = pos_rec.xyz[ag.objetivo[con_objetivo].astype(np.int64)]
    _marca("rederivar_destinos")

    # **Solo la rebanada de este frame.** Sin esto, todos los agentes sin
    # destino consultan la rejilla en todos los frames: medido, 10,04 ms de sim
    # con 3.000 agentes, o sea 3,3× el presupuesto entero del ECS. El diseño lo
    # dice y el primer intento lo incumplió.
    quiere = np.zeros(n, dtype=bool)
    rebanada = _turnos.current(n)
    quiere[rebanada] = True
    quiere &= (ag.objetivo == SIN_OBJETIVO) & (ag.accion != DEPOSITAR) & (ag.accion != DESCANSAR)
    filas = np.flatnonzero(quiere)
    _marca("rebanada")
    if len(filas):
        libre = rec.plazas > 0
        elegidos = _grid.nearest(
            pos_ag.xyz[filas][:, ::2],
            pos_rec.xyz[:, ::2],
            free=libre,
            rings=RINGS,
            out=_elegidos[: len(filas)],
        )
        _marca("nearest")
        global _pedidos, _sin_candidato
        _pedidos += len(filas)
        encontrados = elegidos >= 0
        fallidos = filas[~encontrados]
        _sin_candidato += len(fallidos)
        if encontrados.any():
            cand_filas = filas[encontrados]
            cand_rec = elegidos[encontrados]
            # Un ganador por recurso: `unique` devuelve el primer índice de cada
            # valor, así que los perdedores simplemente no reservan y lo
            # reintentan el frame siguiente.
            _, primeros = np.unique(cand_rec, return_index=True)
            ganadores = cand_filas[primeros]
            premios = cand_rec[primeros]
            ag.objetivo[ganadores] = premios.astype(np.uint32)
            rec.plazas[premios] -= 1
            _destinos[ganadores] = pos_rec.xyz[premios]
        _marca("desempate")
        if len(fallidos):
            _vagar(pos_ag.xyz, fallidos, int(ctx.frame))
        _marca("vagar")

    # Los que van a depositar tienen el almacén por destino.
    depositando = ag.accion == DEPOSITAR
    if depositando.any():
        _destinos[: len(ag.accion)][depositando] = ALMACEN
        # La plaza se devuelve al soltar el montón. Sin esto, cada agente que
        # decidía depositar con una reserva viva se llevaba una plaza a la
        # tumba: 153 fugas naturales en 800 frames, y al final 166 montones con
        # comida y **cero plazas libres** — capacidad perdida en silencio.
        con_reserva = depositando & (ag.objetivo != SIN_OBJETIVO)
        if con_reserva.any():
            sueltan = ag.objetivo[con_reserva].astype(np.int64)
            np.add.at(rec.plazas, sueltan, 1)
        ag.objetivo[depositando] = SIN_OBJETIVO
    _marca("depositar")


def _vagar(pos: np.ndarray, filas: np.ndarray, frame: int) -> None:
    """Da destino a los agentes que no encontraron candidato. **Los desatasca.**

    Sin esto, el fallback es un estado ABSORBENTE y la colonia se muere: los
    agentes convergen al almacén, agotan los montones de su ventana de celdas,
    la consulta falla, **la celda no cambia**, y vuelve a fallar para siempre.
    Medido a 2.500 frames: última recolección en el 1213, el 36 % de la comida
    sin tocar, 561 montones con plaza libre y ninguno al alcance — y la
    conservación perfecta, así que el invariante daba verde sobre un cadáver.

    El paso es **local**: unas pocas celdas desde donde está, en una dirección
    determinista por (fila, frame). Mandarlo al borde del mundo también rompe el
    bloqueo, pero lo aleja de los montones y las recolecciones caen a la mitad
    (medido: 8.809 → 3.807 en la misma escena). Lo que hace falta es cambiar de
    celda, no cruzar el mapa.

    Determinista a propósito: sin `rng` dentro del frame y sin asignar nada que
    no sea el destino (Constitución §5).
    """
    angulo = ((filas * 2654435761 + frame * 40503) % 62831).astype(np.float32) * 1e-4
    salto = np.float32(_grid.cell_size * (2 * RINGS + 1))
    _destinos[filas, 0] = np.clip(pos[filas, 0] + np.cos(angulo) * salto, -MUNDO_VAGAR, MUNDO_VAGAR)
    _destinos[filas, 1] = 0.0
    _destinos[filas, 2] = np.clip(pos[filas, 2] + np.sin(angulo) * salto, -MUNDO_VAGAR, MUNDO_VAGAR)


@system(
    queries=[
        dict(comps=(Pos, Agente), write=(Agente,)),
        dict(comps=(Pos, Recurso), write=(Recurso,)),
        dict(comps=(Colonia,), write=(Colonia,)),
    ],
    reads=(Pos, Agente, Recurso, Colonia),
    writes=(Agente, Recurso, Colonia),
)
def recolectar(ctx) -> None:
    """Al llegar: coge del montón, o deja la carga en el almacén.

    Aquí está el invariante que el criterio 3 verifica: lo recolectado más lo
    que queda en el mundo es constante. Pero el criterio exige además
    **progreso**, porque una colonia congelada conserva perfectamente.
    """
    agentes = list(ctx.queries[0])
    recursos = list(ctx.queries[1])
    colonias = list(ctx.queries[2])
    if not agentes or not recursos or not colonias:
        return
    pos_ag, ag = agentes[0]
    _pos_rec, rec = recursos[0]
    (col,) = colonias[0]
    n = len(ag.accion)
    if n == 0:
        return

    d = _destinos[:n] - pos_ag.xyz
    dist2 = np.einsum("ij,ij->i", d, d)
    llego = dist2 <= (RADIO_LLEGADA * RADIO_LLEGADA)

    # **Soltar el montón agotado, ANTES de nada.** Este era el peor defecto de
    # la fase: los agentes cuyo objetivo se quedaba a cero se filtraban con un
    # `cantidad > 0` y **nunca llegaban a la rama que suelta el objetivo**. Con
    # la reserva puesta, `asignar_objetivos` no los miraba, `mover` no los movía
    # y `decidir` les daba RECOLECTAR eternamente: muertos para siempre, sin
    # excepción, sin log y con la conservación de comida intacta. Peor aún, el
    # instrumento del criterio 3 los contaba como «agentes con destino» — 603 de
    # ellos — y era lo único que hacía pasar el suelo del 80 %.
    reservado = ag.objetivo != SIN_OBJETIVO
    if reservado.any():
        filas_res = np.flatnonzero(reservado)
        obj_res = ag.objetivo[filas_res].astype(np.int64)
        agotado = rec.cantidad[obj_res] <= 0
        if agotado.any():
            muertos = filas_res[agotado]
            rec.plazas[obj_res[agotado]] = 0  # agotado no vuelve a repartir
            ag.objetivo[muertos] = SIN_OBJETIVO

    # Recolectar: llegó a su recurso reservado y le cabe más carga.
    cogiendo = llego & (ag.objetivo != SIN_OBJETIVO) & (ag.carga < CARGA_MAXIMA)
    if cogiendo.any():
        filas = np.flatnonzero(cogiendo)
        objetivos = ag.objetivo[filas].astype(np.int64)
        hay = rec.cantidad[objetivos] > 0
        filas, objetivos = filas[hay], objetivos[hay]
        if len(filas):
            # **Un recolector por montón y frame.** Con plazas múltiples, varios
            # agentes comparten objetivo, y `rec.cantidad[objetivos] -= 1.0` con
            # índices duplicados **resta una sola vez** mientras todas las cargas
            # suben: comida creada de la nada. El invariante de conservación del
            # criterio 3 lo cazó en los 600 frames — es justo para lo que está.
            #
            # Se resuelve como la reserva: `unique` deja un ganador por montón y
            # los demás recolectan en el frame siguiente.
            _, primeros = np.unique(objetivos, return_index=True)
            filas, objetivos = filas[primeros], objetivos[primeros]
            rec.cantidad[objetivos] -= 1.0
            ag.carga[filas] += 1.0
            col.recolecciones[0] += len(filas)
            # El objetivo se CONSERVA mientras quede montón y quepa carga:
            # soltarlo tras cada unidad forzaba una consulta espacial nueva por
            # unidad recolectada, que es el trabajo que el diseño quiere evitar.
            vacio = rec.cantidad[objetivos] <= 0
            lleno = ag.carga[filas] >= CARGA_MAXIMA
            suelta = vacio | lleno
            if suelta.any():
                # La plaza se devuelve salvo que el montón se haya agotado.
                rec.plazas[objetivos[suelta & ~vacio]] += 1
                rec.plazas[objetivos[vacio]] = 0
                ag.objetivo[filas[suelta]] = SIN_OBJETIVO

    # Depositar: llegó al almacén cargado.
    soltando = llego & (ag.accion == DEPOSITAR) & (ag.carga > 0)
    if soltando.any():
        col.almacenado[0] += float(ag.carga[soltando].sum())
        ag.carga[soltando] = 0.0
        ag.fatiga[soltando] = np.minimum(ag.fatiga[soltando] + 0.05, 1.0)

    # Descansar repone.
    descansando = ag.accion == DESCANSAR
    if descansando.any():
        ag.fatiga[descansando] = np.maximum(ag.fatiga[descansando] - 0.25 * ctx.dt, 0.0)

    col.frame[0] = int(ctx.frame)


# --- física (Fase 7) ---------------------------------------------------------

# El radio NO es un número elegido: es el semilado del cubo que el shader dibuja
# —`in.pos * 0.5` en `instanced.py:94` sobre un cubo de ±1— así que el agente
# ocupa exactamente lo que se ve. Un radio físico distinto del dibujado hace que
# el criterio H («el slice lo usa y se ve») mida dos cosas distintas.
RADIO_AGENTE = 0.5
# El montón se dibuja con **la misma malla y la misma escala** que el agente
# —los dos son entidades con `Pos` en la misma feature instanciada— así que su
# radio es el mismo. No es un número libre.
#
# Y hay una segunda razón, que costó una colonia: el radio del montón está
# **acoplado a `RADIO_LLEGADA`**. La física separa al agente a
# `RADIO_AGENTE + RADIO_MONTON` del centro, y `recolectar` exige estar dentro de
# `RADIO_LLEGADA`. Si la suma supera la llegada, recolectar es geométricamente
# imposible y la colonia se muere con la conservación intacta: medido con
# RADIO_MONTON=1,2 (suma 1,7 contra llegada 1,5), las recolecciones cayeron de
# **6.290 a 4**. El invariante de conservación no lo habría visto; lo vio el
# contador de progreso, que es justo para lo que existe.
RADIO_MONTON = 0.5
assert RADIO_AGENTE + RADIO_MONTON < RADIO_LLEGADA, (
    "la física separaría al agente más allá del radio de recolección: "
    "la colonia se moriría con la conservación intacta"
)
# Cota de pares: se dimensiona contra la carga p90 medida, no contra un número
# redondo. El arnés la ajusta con `configurar_fisica`; este valor es el de una
# escena de 2.000 agentes en régimen permanente y sirve de defecto declarado.
COTA_PARES = 65_536

_fisica: CollisionWorld | None = None
# Una muestra por frame. El arnés descarta el warmup y publica p50/p99: la
# mediana es lo que el presupuesto de la Constitución §4.1 evalúa, y la cola es
# lo que el apelotonamiento mueve.
_muestras_ms: list[float] = []
_stats_fisica = {
    "pares_candidatos_total": 0,
    "pares_resueltos_total": 0,
    "estaticos_resueltos_total": 0,
    "penetracion_max_frame": 0.0,
    "frames_con_cota_alcanzada": 0,
    "racha_max_frames": 0,
    "frames": 0,
}


def configurar_fisica(n_agentes: int, lado: float, *, cota: int = COTA_PARES) -> CollisionWorld:
    """Declara la física con la escena, igual que la rejilla de objetivos.

    Se reconstruye entera —incluidos los contadores— porque el arnés monta
    varias escenas en el mismo proceso y un contador que sobrevive convierte
    dos corridas en una sola con el doble de frames.
    """
    global _fisica
    _muestras_ms.clear()
    _fisica = CollisionWorld(
        origin=(-lado - 10.0, -lado - 10.0),
        extent=(2.0 * (lado + 10.0), 2.0 * (lado + 10.0)),
        radio=RADIO_AGENTE,
        capacidad=max(n_agentes, 1),
        cota_pares=cota,
        pasadas=3,
    )
    for k in _stats_fisica:
        _stats_fisica[k] = 0 if k != "penetracion_max_frame" else 0.0
    return _fisica


def stats_fisica(*, descartar: int = 0) -> dict:
    """Los contadores del criterio H. **Sin esto, una física no-op lo pasa.**

    `descartar` salta las primeras muestras de tiempo: el warmup incluye el
    crecimiento de los buffers, que ocurre una vez y no es coste de frame.
    """
    salida = dict(_stats_fisica)
    muestras = _muestras_ms[descartar:]
    if muestras:
        a = np.asarray(muestras, dtype=np.float64)
        salida["ms_p50"] = round(float(np.percentile(a, 50)), 4)
        salida["ms_p90"] = round(float(np.percentile(a, 90)), 4)
        salida["ms_p99"] = round(float(np.percentile(a, 99)), 4)
        salida["ms_max"] = round(float(a.max()), 4)
        salida["ms_muestras"] = len(muestras)
    return salida


@system(
    queries=[
        dict(comps=(Pos, Agente), write=(Pos,)),
        dict(comps=(Pos, Recurso), write=()),
    ],
    reads=(Pos, Agente, Recurso),
    writes=(Pos,),
)
def colisionar(ctx) -> None:
    """Los agentes dejan de atravesarse entre sí y de atravesar los montones.

    Corre **después de `mover`**: `mover` propone la trayectoria y esto la
    corrige. Al revés, la corrección se pisaría el mismo frame y el agente
    volvería a solaparse antes de que nadie lo viera.
    """
    if _fisica is None:
        # LANZA, no retorna. Retornar en silencio convertía una recarga en
        # caliente en una física apagada **para siempre**: `importlib.reload`
        # devuelve `_fisica` a None, `configurar_fisica` solo la llama el arnés
        # al arrancar, y la revisión adversarial midió 700 frames con
        # `pares_resueltos_total = 0` y los solapes agente-agente subiendo de
        # 158 a 6.149 — con los tres asertos del test de recarga pasando.
        #
        # Es el mismo criterio que `asignar_objetivos` aplica ante un segundo
        # arquetipo: si el sistema no puede hacer su trabajo, se rompe ruidoso.
        # Y no hay llamante que romper: `--sin-fisica` ni siquiera mete este
        # sistema en el schedule.
        raise RuntimeError(
            "colisionar corrio sin fisica configurada: llama a configurar_fisica() "
            "tras cada recarga en caliente, o el slice corre sin colisiones en silencio"
        )
    agentes = list(ctx.queries[0])
    if not agentes:
        return
    pos = agentes[0][0]
    recursos = list(ctx.queries[1])
    if recursos and not _fisica.tiene_estaticos:
        # Los montones no se mueven: el índice se declara UNA vez. Si algún día
        # el juego los mueve o los destruye, vuelve a llamar a `set_estaticos`;
        # detectarlo desde dentro no funciona (ver el docstring de ese método).
        _fisica.set_estaticos(recursos[0][0].xyz[:, ::2], RADIO_MONTON)
    # El coste de la física se mide DENTRO del frame real y en el mismo
    # proceso. Es una descomposición, no una diferencia entre dos corridas: dos
    # totales ruidosos restados dan un residuo que es casi todo ruido, y eso es
    # justo lo que le pasó a la tabla de la que salía «quedan 0,6–1,2 ms».
    _t0 = time.perf_counter()
    s = _fisica.step(pos.xyz, radio_estatico=RADIO_MONTON if recursos else None)
    _muestras_ms.append((time.perf_counter() - _t0) * 1e3)
    _stats_fisica["pares_candidatos_total"] += s.pares_candidatos
    _stats_fisica["pares_resueltos_total"] += s.pares_resueltos
    _stats_fisica["estaticos_resueltos_total"] += s.estaticos_resueltos
    _stats_fisica["penetracion_max_frame"] = max(
        _stats_fisica["penetracion_max_frame"], s.penetracion_max
    )
    _stats_fisica["frames_con_cota_alcanzada"] += int(s.cota_alcanzada)
    _stats_fisica["racha_max_frames"] = max(_stats_fisica["racha_max_frames"], s.racha_max)
    _stats_fisica["frames"] += 1


@system(
    queries=[dict(comps=(Agente, Material), write=(Material,))],
    reads=(Agente, Material),
    writes=(Material,),
)
def colorear(ctx) -> None:
    """El material delata el estado. Es la observabilidad del slice sin UI.

    Es también el último sistema del frame, así que aquí avanza el turno: si lo
    hiciera `decidir`, `asignar_objetivos` trabajaría sobre la rebanada del frame
    siguiente y las dos mitades del troceado se desincronizarían.
    """
    for ag, mat in ctx.queries[0]:
        mat.slot[:] = ag.accion
    _turnos.advance()
