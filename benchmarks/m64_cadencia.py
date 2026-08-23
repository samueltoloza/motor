"""M64 — U8 de la Fase 18: reducir el NÚMERO de llamadas del codificador.

El perfilado del §2 (`docs/fase17-expediente-u2.md`) midió que **el 69,6 % del
coste de la red no escala con los pares cliente-entidad: escala con el número de
llamadas**. Ese porcentaje no lo quita ningún rediseño del diff, y **agrupar**
llamadas ya se probó dos veces —Fases 14 y 15— y chocó con que los conjuntos
visibles de dos clientes son casi disjuntos (Jaccard medio 0,0204). Lo que no se
había probado es **reducirlas**.

La palanca es la cadencia por cliente: a cada cliente le toca 1 de cada `k`
ticks. La superficie en el motor son tres piezas —`DEFAULT_CADENCIA`, la ranura
de la sesión y una condición en `step_once`—, y este banco mide qué compra.

**Lo que arbitra son las LLAMADAS y los BYTES, no los milisegundos.** Los dos
primeros son deterministas —dos corridas dan el mismo entero— y el tercero se
mueve con la máquina. Publicar un ahorro de CPU como criterio en un portátil
pasivo con ×3,09 de sensibilidad a contención sería publicar la máquina.

El mundo, el esquema y el régimen se **cargan** de `m61_vale_el_delta.py`; no se
copian. Cuatro copias de un mundo normativo son cuatro sitios donde el régimen
puede divergir sin que nadie lo note.

    uv run python benchmarks/m64_cadencia.py [ticks]
"""

import importlib.util
import json
import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from engine.net import DeltaEncoder, visible  # noqa: E402
from engine.net.protocol import wire_bytes  # noqa: E402

#: Hercios del tick normativo. El caudal de C10 es bytes por tick × esto.
HZ = 20

#: La puerta de C10, en MB/s. No se re-deriva aquí: es la del subsistema 48.
C10_MB_S = 10.0

#: Cadencias barridas. `1` es el motor de hoy y es el denominador de todo lo
#: demás; `2` es el punto que el diseño v5 propone; `3` y más están para que la
#: frontera se vea, porque un banco que solo mide el punto que propone no puede
#: decir que sea el mejor.
CADENCIAS = (1, 2, 3, 4, 5)

#: Clientes del puente al motor. Múltiplo de todas las cadencias barridas para
#: que el reparto sea exacto y la comparación no necesite tolerancia.
m64_CLIENTES_DEL_PUENTE = 60

#: **La cadencia que el criterio aprueba.** Sale de esta misma medición: es la
#: mayor que parte las llamadas sin comprar un solo fallback.
CADENCIA_PROPUESTA = 2

#: **Los dos umbrales, como constantes.** No como literales dentro de `PUERTAS`:
#: la regla N1 de `test_publicabilidad` exige que la declaración y el código sean
#: el mismo objeto, y cazó la primera versión de este banco declarando una cosa y
#: comparando otra — que es el mutante que existe para atrapar.
UMBRAL_LLAMADAS = 1.0 / CADENCIA_PROPUESTA
UMBRAL_FALLBACKS = 0

#: Filas cuya contabilidad no cuadra, y sesiones que el motor reparte distinto
#: del arnés. Cero las dos: son identidades, no medidas.
UMBRAL_FILAS_INCOHERENTES = 0

ESTADO_APROBADO = "SUPERADO"
ESTADO_SUSPENDIDO = "NO SUPERADO"

PUERTAS = {
    "llamadas_a_la_mitad": {
        "magnitud": "cociente",
        "denominador": "las llamadas por tick con cadencia 1",
        "umbral": UMBRAL_LLAMADAS,
        "constante": "UMBRAL_LLAMADAS",
    },
    "sin_fallbacks": {
        "magnitud": "recuento",
        "denominador": "ninguno: es un entero",
        "umbral": UMBRAL_FALLBACKS,
        "constante": "UMBRAL_FALLBACKS",
    },
    #: **Tercera puerta, y no estaba.** La coherencia del acuse se calculaba, se
    #: imprimía y se publicaba en el JSON, pero `estado` no la miraba. La revisión
    #: adversarial metió el mutante del acuse global —el defecto que el docstring
    #: de `corrida` describe— y el banco firmó **SUPERADO con rc 0 y cuatro de
    #: cinco filas rotas**, con números que además parecían mejores: cero
    #: fallbacks en todas las cadencias y la frontera de k=3 evaporada, mientras
    #: los bytes de k=2 subían un 7,3 %. Un banco que comprueba y no exige firma
    #: la corrida en la que no midió lo que dice medir.
    "el_acuse_cuadra": {
        "magnitud": "identidad",
        "denominador": "ninguno: deltas + fallbacks + fotos = encodes",
        "umbral": UMBRAL_FILAS_INCOHERENTES,
        "constante": "UMBRAL_FILAS_INCOHERENTES",
    },
    #: **Cuarta puerta: que el MOTOR haga lo que este arnés simula.** El banco
    #: reimplementaba la cadencia (`(tick + i) % k`) y no tocaba `Server` en
    #: absoluto: la revisión lo corrió con `DEFAULT_CADENCE = 999` y con
    #: `step_once` reventando, y salió **SUPERADO, rc 0**. Un criterio que aprueba
    #: con el motor saboteado no mide el motor.
    "el_motor_reparte_igual": {
        "magnitud": "identidad",
        "denominador": "ninguno: llamadas del motor contra las del arnés",
        "umbral": UMBRAL_FILAS_INCOHERENTES,
        "constante": "UMBRAL_FILAS_INCOHERENTES",
    },
}


def _m61():
    ruta = RAIZ / "benchmarks" / "m61_vale_el_delta.py"
    spec = importlib.util.spec_from_file_location("m61_vale_el_delta", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def corrida(m61, k: int, ticks: int, semilla: int = 13) -> dict:
    """Un barrido con cadencia `k`, con el **acuse por cliente**.

    Ese detalle no es cosmético y costó una corrida descubrirlo: con el acuse
    global —el tick anterior para todos— un cliente que solo recibe cada `k`
    ticks pide un delta contra una base que nunca tuvo, el codificador manda
    foto completa, y `deltas` y `fallbacks` salen **los dos a cero** mientras los
    bytes suben un 7 %. El síntoma es que las cuentas no cuadran, y por eso el
    banco lo comprueba en vez de confiar.

    La cuenta que cuadra es `deltas + fallbacks + fotos_iniciales`, y sobre
    **todos** los encodes, rodaje incluido: el primer envío de cada cliente no
    tiene acuse contra el que emparejar y sale foto por construcción. La primera
    versión de esta comprobación olvidaba las dos cosas y marcaba «acuse roto» en
    4 de 5 filas de un motor que estaba bien. Un detector que grita con el sujeto
    sano es peor que no tenerlo.
    """
    rng, xz, grid, clientes, columnas, modified = m61._mundo(semilla)
    encs = [DeltaEncoder(m61.ESQUEMA) for _ in range(m61.CLIENTES)]
    ultimo: list[int | None] = [None] * m61.CLIENTES
    llamadas = 0
    encodes_totales = 0
    octetos: list[int] = []
    ms: list[float] = []

    for tick in range(4 + ticks):  # los cuatro primeros son rodaje
        m61._mover(rng, xz, grid, clientes, columnas, modified, tick)
        conjunto = visible(grid, clientes, xz, radius=m61.NORMATIVE_RADIUS)
        off = conjunto.offsets
        ids = (conjunto.members + 1).astype(np.uint32)
        val = {c: np.asarray(v)[conjunto.members] for c, v in columnas.items()}

        total = 0
        n = 0
        t0 = time.perf_counter()
        for i in range(m61.CLIENTES):
            if (tick + i) % k:
                continue
            tramo = slice(int(off[i]), int(off[i + 1]))
            datos = encs[i].encode(
                np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                {c: v[tramo] for c, v in val.items()},
                tick=tick,
                acked_tick=ultimo[i],
                modified=None,
                force_baseline=False,
            )
            ultimo[i] = tick
            total += wire_bytes(len(datos))
            encodes_totales += 1
            n += 1
        dt = (time.perf_counter() - t0) * 1000.0
        if tick >= 4:
            llamadas += n
            octetos.append(total)
            ms.append(dt)

    b = statistics.median(octetos)
    return {
        "k": k,
        "llamadas_por_tick": round(llamadas / ticks, 3),
        "ms_por_tick": round(statistics.median(ms), 4),
        "bytes_por_tick": int(b),
        "mb_s": round(b * HZ / 1e6, 3),
        "cabe_en_c10": bool(b * HZ / 1e6 <= C10_MB_S),
        "deltas": sum(e.stats.deltas for e in encs),
        "fallbacks": sum(e.stats.fallbacks for e in encs),
        "encodes_medidos": llamadas,
        "encodes_totales": encodes_totales,
        # El primer envío de cada cliente sale foto: no hay acuse contra el que
        # emparejar. Es la constante que cierra la cuenta.
        "fotos_iniciales": m61.CLIENTES,
    }


def _cuadra(f: dict) -> bool:
    """`deltas + fallbacks + fotos_iniciales == encodes`, sobre TODOS los encodes.

    Si no cuadra, el acuse está mal llevado: hay encodes que no son ni delta ni
    fallback, o sea fotos completas que nadie pidió, y entonces los bytes de esa
    fila miden otra cosa.
    """
    return f["deltas"] + f["fallbacks"] + f["fotos_iniciales"] == f["encodes_totales"]


def _el_motor_reparte_igual(ticks: int) -> int:
    """**Ejerce `Server(cadence=k)`** y compara con lo que este arnés simula.

    Devuelve cuántas cadencias reparten distinto. El arnés usa `(tick + i) % k`
    con `i` el índice del cliente y el motor usa `(tick + slot) % cadence` con la
    ranura asignada al confirmar: son la misma función solo si el reparto de
    ranuras es el que se espera, y eso solo se comprueba montando el motor.

    Se carga `entrar_en_sesion` de `tests/conftest.py` en vez de copiarlo: es la
    secuencia del protocolo, y una copia aquí sería un cuarto sitio donde el
    saludo del 58 puede divergir sin que nadie lo note.
    """
    ruta = RAIZ / "tests" / "conftest.py"
    spec = importlib.util.spec_from_file_location("conftest_del_banco", ruta)
    conftest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conftest)

    from engine.ecs import World
    from engine.net import LocalLink, Server
    from engine.net.protocol import Connection

    discrepan = 0
    for k in CADENCIAS:
        link = LocalLink()
        srv = Server(
            World(),
            step=lambda _dt: None,
            link=link,
            entities=list,
            cadence=k,
            state_for=lambda _s, _t: b"x" * 8,
        )
        for i in range(m64_CLIENTES_DEL_PUENTE):
            link.bind(f"p{i}", lambda _src, _d: None)
            conftest.entrar_en_sesion(link, srv, Connection(), f"p{i}", tick=srv.tick)

        atendidos = sum(srv.step_once().served for _ in range(ticks))
        esperados = m64_CLIENTES_DEL_PUENTE * ticks // k
        if atendidos != esperados:
            print(f"  el motor con cadencia {k}: {atendidos} llamadas, esperadas {esperados}")
            discrepan += 1
    return discrepan


def main(ticks: int = 40) -> int:
    m61 = _m61()
    filas = [corrida(m61, k, ticks) for k in CADENCIAS]
    base = next(f for f in filas if f["k"] == 1)
    propuesta = next(f for f in filas if f["k"] == CADENCIA_PROPUESTA)

    cociente = propuesta["llamadas_por_tick"] / max(base["llamadas_por_tick"], 1e-9)
    # **Sin holgura.** La primera versión comparaba contra `UMBRAL_LLAMADAS *
    # 1.01`, o sea una tolerancia metida dentro de una conjunción y un umbral
    # redondeado hacia arriba — las dos cosas que la regla 10 de esta misma fase
    # prohíbe, y que la revisión adversarial señaló. El reparto por cadencia es
    # exacto y sale 0,500 clavado con 49, 50 y 51 clientes: la holgura no
    # protegía de nada y aflojaba la puerta.
    parte = cociente <= UMBRAL_LLAMADAS
    sin_fallbacks = propuesta["fallbacks"] == UMBRAL_FALLBACKS
    incoherentes = sum(not _cuadra(f) for f in filas)
    discrepan = _el_motor_reparte_igual(ticks)
    estado = (
        ESTADO_APROBADO
        if (
            parte
            and sin_fallbacks
            and incoherentes == UMBRAL_FILAS_INCOHERENTES
            and discrepan == UMBRAL_FILAS_INCOHERENTES
        )
        else ESTADO_SUSPENDIDO
    )

    print(f"\n  {m61.CLIENTES} clientes · {ticks} ticks · base fresca por cliente\n")
    print(
        f"  {'k':>3} {'llam/tick':>10} {'ms/tick':>9} {'B/tick':>12} {'MB/s':>7} "
        f"{'C10':>6} {'deltas':>8} {'fallb':>7}"
    )
    for f in filas:
        casan = _cuadra(f)
        print(
            f"  {f['k']:>3} {f['llamadas_por_tick']:>10.1f} {f['ms_por_tick']:>9.3f} "
            f"{f['bytes_por_tick']:>12,} {f['mb_s']:>7.2f} "
            f"{'CABE' if f['cabe_en_c10'] else 'NO':>6} {f['deltas']:>8,} "
            f"{f['fallbacks']:>7,}{'' if casan else '  <- ACUSE ROTO'}"
        )

    print(
        f"\n  cadencia {CADENCIA_PROPUESTA}: llamadas ×{cociente:.3f} "
        f"(umbral ≤ {UMBRAL_LLAMADAS:.3f}) · "
        f"{propuesta['fallbacks']} fallbacks (umbral {UMBRAL_FALLBACKS})\n"
        f"  filas con el acuse incoherente: {incoherentes} · cadencias que el "
        f"motor reparte distinto: {discrepan}\n"
        f"  la frontera: a k=3 aparecen {filas[2]['fallbacks']} fallbacks y a k=4, "
        f"{filas[3]['fallbacks']} — la base envejece entre envíos y el delta deja\n"
        f"  de emparejar, o sea que se ahorran llamadas COMPRANDO BYTES.\n"
        f"\n  lo que cuesta y no es rendimiento: la latencia por cliente pasa de "
        f"1 a {CADENCIA_PROPUESTA} ticks,\n  de {1000 / HZ:.0f} a "
        f"{CADENCIA_PROPUESTA * 1000 / HZ:.0f} ms a {HZ} Hz. Es decisión de "
        f"producto, y por eso el motor\n  trae cadencia 1 por omisión.\n"
        f"\n  {estado}\n"
    )
    print(
        json.dumps(
            {
                "banco": "m64_cadencia",
                "estado": estado,
                "cadencia_propuesta": CADENCIA_PROPUESTA,
                "cociente_llamadas": round(cociente, 4),
                "fallbacks_en_la_propuesta": propuesta["fallbacks"],
                "acuse_coherente": all(_cuadra(f) for f in filas),
                "cadencias_que_el_motor_reparte_distinto": discrepan,
                "puertas": PUERTAS,
                "filas": filas,
            }
        )
    )
    return 0 if estado == ESTADO_APROBADO else 1


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 40))
