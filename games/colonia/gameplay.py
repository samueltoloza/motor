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

import numpy as np

from engine.ai import (
    Consideration,
    Curve,
    SliceScheduler,
    SpatialGrid,
    UtilityBrain,
    UtilityPolicy,
)
from engine.ecs import component, f32, system, u8, u32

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
        Consideration("sin_objetivo", Curve.LINEAR),
        Consideration("en_el_objetivo", Curve.LINEAR),
    ),
    weights=np.array(
        # buscar  recolectar  depositar  descansar
        [
            [0.05, 0.05, 0.10, 0.90],  # fatiga
            [0.05, 0.05, 0.95, 0.10],  # carga
            [0.85, 0.05, 0.10, 0.10],  # sin objetivo → hay que buscar uno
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

CAPACIDAD = 32_768
SLICES = 8

_brain = UtilityBrain(POLITICA, capacity=CAPACIDAD)
_turnos = SliceScheduler(slices=SLICES, capacity=CAPACIDAD)
_features = tuple(np.empty(CAPACIDAD, dtype=np.float32) for _ in range(POLITICA.n_considerations))
_scratch_u8 = np.empty(CAPACIDAD, dtype=np.uint8)
_scratch_bool = np.empty(CAPACIDAD, dtype=bool)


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
        _features[2][:k] = sin_obj
        np.logical_and(~sin_obj, ag.cerca[seleccion] <= 0.05, out=_scratch_bool[:k])
        _features[3][:k] = _scratch_bool[:k]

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
        # «Tener destino» incluye ir al almacén, que **no** es un recurso
        # reservado y por tanto no tiene índice de objetivo. Sin esta segunda
        # mitad, los agentes que decidían depositar se quedaban clavados con la
        # carga puesta: 278 recolecciones y 0 depósitos, medido.
        tiene = (ag.objetivo != SIN_OBJETIVO) | (ag.accion == DEPOSITAR)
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
_destinos = np.zeros((CAPACIDAD, 3), dtype=np.float32)


def destinos() -> np.ndarray:
    return _destinos


# --- objetivos: consulta espacial + reserva ---------------------------------

ALMACEN = np.array([0.0, 0.0, 0.0], dtype=np.float32)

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
_elegidos = np.empty(CAPACIDAD, dtype=np.int32)
_grid = SpatialGrid(origin=(-120.0, -120.0), extent=(240.0, 240.0), cell_size=12.0)


def configurar_grid(n_objetivos: int, lado: float) -> SpatialGrid:
    """Redimensiona la rejilla para la densidad real de la escena.

    Se llama una vez, al montar: el tamaño de celda es un parámetro **declarado**
    de la escena, no un número heredado.
    """
    global _grid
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
    agentes = list(ctx.queries[0])
    recursos = list(ctx.queries[1])
    if not agentes or not recursos:
        return
    pos_ag, ag = agentes[0]
    pos_rec, rec = recursos[0]
    n = len(ag.accion)
    if n == 0:
        return

    # El índice se reconstruye amortizado, no cada frame: su coste es O(celdas)
    # y reconstruirlo entero cada frame domina el frame (66–83 %).
    if int(ctx.frame) % _RECONSTRUIR_CADA == 0:
        _grid.rebuild(pos_rec.xyz[:, ::2])

    # **Solo la rebanada de este frame.** Sin esto, todos los agentes sin
    # destino consultan la rejilla en todos los frames: medido, 10,04 ms de sim
    # con 3.000 agentes, o sea 3,3× el presupuesto entero del ECS. El diseño lo
    # dice y el primer intento lo incumplió.
    quiere = np.zeros(n, dtype=bool)
    rebanada = _turnos.current(n)
    quiere[rebanada] = True
    quiere &= (ag.objetivo == SIN_OBJETIVO) & (ag.accion != DEPOSITAR) & (ag.accion != DESCANSAR)
    filas = np.flatnonzero(quiere)
    if len(filas):
        libre = rec.plazas > 0
        elegidos = _grid.nearest(
            pos_ag.xyz[filas][:, ::2],
            pos_rec.xyz[:, ::2],
            libre=libre,
            rings=RINGS,
            out=_elegidos[: len(filas)],
        )
        global _pedidos, _sin_candidato
        _pedidos += len(filas)
        encontrados = elegidos >= 0
        _sin_candidato += len(filas) - int(np.count_nonzero(encontrados))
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

    # Los que van a depositar tienen el almacén por destino.
    depositando = ag.accion == DEPOSITAR
    if depositando.any():
        _destinos[: len(ag.accion)][depositando] = ALMACEN
        ag.objetivo[depositando] = SIN_OBJETIVO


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
