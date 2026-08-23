"""Colonia — el arnés del vertical slice: monta, corre y mide.

Este módulo **no se recarga en caliente**: monta la ventana, los materiales y la
cámara, y esos recursos no sobreviven a un `importlib.reload`. La lógica está en
`gameplay.py`, que sí se recarga.

Corridas (Constitución §4.4 y criterio 1 del diseño, partido en dos):

    python -m games.colonia --headless      # 1a: CPU sin GPU compitiendo
    python -m games.colonia                 # 1b: el conjunto, con GPU

`dt` va **fijo** en las dos: con el reloj libre, el `dt` mediano fue 1,813 ms
headless contra 16,631 con vsync (9,2×), y el movimiento depende de `dt` — sin
fijarlo, las dos corridas simulan mundos distintos y no son comparables.

JSON en la última línea.
"""

import json
import math
import statistics
import sys
import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World
from engine.runtime import Engine
from engine.text import Fuente
from games.colonia import gameplay as g

AGENTES = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 20_000
# Un montón por agente, aproximadamente. Con reserva EXCLUSIVA la fracción de
# agentes con destino no puede pasar de recursos/agentes: con 1 recurso por cada
# 20 agentes, el 95 % de la colonia estaba condenada a no tener destino nunca y
# el criterio 3 no podía cumplirse por construcción. La capacidad múltiple por
# montón es la otra salida, y queda declarada como no explorada.
RECURSOS = max(int(AGENTES * 0.4), 32)
PLAZAS_POR_MONTON = 4
HEADLESS = "--headless" in sys.argv

#: Frames medidos durante los que el bloque del suelo se ajusta **estando ya
#: intercalado**. Ver el bucle: calibrarlo aislado y usarlo entre frames da otro
#: coste, y el suelo publicado salía 1,1–2,1× el del frame en 8 de 8 corridas.
AJUSTE_INTERCALADO = 120

#: **El trabajo del bloque de suelo, fijo y declarado** (Fase 16, U3).
#:
#: Doce vueltas de dos `ufunc` sobre 30.000 `float32` = **720.000 operaciones de
#: coma flotante por muestra**, siempre las mismas. Su coste es una propiedad de
#: esta máquina, no del frame que acompaña, y por eso se puede dividir por él.
#:
#: Antes se recalibraba contra `median(total)` hasta caer en [0,95..1,05]: el
#: suelo valía lo que el frame **por construcción**, así que `sim/suelo` daba
#: ~1,0 midiera lo que midiera el motor y la regla de publicabilidad —que pide
#: ≥ 1,5— no podía cumplirse nunca. Es un suelo que se ajusta a lo que mide, o
#: sea un espejo.
SUELO_ITERACIONES = 96

#: **El trabajo declarado, como identidad y no como prosa** (Fase 16, tras la
#: campaña de mutantes). Los «720.000 flops» vivían en tres comentarios y en dos
#: entradas de `PUERTAS`, y **nada los ataba al código**: el mutante
#: `u3-suelo-no-gobierna` subió `SUELO_ITERACIONES` de 12 a 50 —cuadruplicando el
#: denominador y, con él, el presupuesto efectivo de las dos puertas— y pasó la
#: batería entera con **0 fallos**. Los dos tests de P7 comprobaban que el suelo
#: es un entero fijo y que no persigue al frame; ninguno miraba su valor.
#:
#: Con la identidad, subir las iteraciones sin tocar el trabajo declarado rompe
#: el CI, y tocar ambos es un diff que se ve.
SUELO_MUESTRA = 30_000
SUELO_FLOPS = 5_760_000

#: **Las dos puertas de la colonia, convertidas a cociente** (Fase 16, P8).
#:
#: Eran absolutos de tiempo —3,0 y 6,0 ms— y llevaban tres fases declarados como
#: deuda porque no había suelo contra el que dividir: el del 55 se recalibraba
#: al frame y daba ~1,0 por construcción. Con el suelo fijo de
#: `SUELO_ITERACIONES` ya se puede.
#:
#: Los umbrales salen de traducir los presupuestos de la Constitución §4 a la
#: unidad del suelo medido en esta máquina: 3,0 / 0,1925 = 15,6 y 6,0 / 0,1925 =
#: 31,2. **No se han aflojado**: es el mismo presupuesto en otra unidad, y esa
#: unidad sigue a la máquina en vez de suponerla.
#: Los absolutos de la Constitucion §4, que **siguen siendo el techo**. El
#: cociente deja que el denominador siga a la maquina; esto impide que la siga
#: hasta regalar margen.
PARTIDA_ECS_MS = 3.0
PYTHON_TOTAL_MS = 6.0
#: **Rederivados en la Fase 17 (subsistema 62)**, con la misma receta de siempre
#: --`absoluto / suelo_de_referencia`-- sobre el suelo NUEVO: 3,0 / 0,8853 = 3,39
#: y 6,0 / 0,8853 = 6,78. Los de antes (15,6 y 31,2) salian de un suelo de 0,1925
#: ms que ya no existe: el bloque hace hoy ocho veces mas trabajo, a proposito.
#: **Redondeados hacia ABAJO, y no es cosmetico**: `3,0/0,9882 = 3,0358` y
#: `6,0/0,9882 = 6,0716`. Redondear hacia arriba hace que `K x referencia` pase
#: del absoluto --3,0041 contra 3,0-- o sea que el umbral derivado afloja el
#: presupuesto del §4 por el propio redondeo. Lo cazo el test de la guarda.
PARTIDA_ECS_SOBRE_SUELO = 3.03
PYTHON_TOTAL_SOBRE_SUELO = 6.07

#: **El suelo del que salen esos dos cocientes, como CONSTANTE y no como prosa**
#: (Fase 17, P2). La receta vivía en un comentario, igual que los flops vivían en
#: tres hasta que la Fase 16 los ató; hay un test que la comprueba contra estas
#: constantes, así que cambiar un umbral sin cambiar el otro rompe el CI.
#:
#: **Medido in situ** (Fase 17, subsistema 62), que es como el panel exigió
#: calibrarlo: mediana de **22 corridas** headless de la colonia a 2.000, 3.000 y
#: 20.000 agentes, rango **0,8490..1,3534**.
#:
#: Y el número que este subsistema no esperaba encontrar: **el suelo de esta
#: máquina se mueve 1,23× solo por el estado térmico**. En frío, 15 corridas dan
#: p50 = 0,9194; bajo carga sostenida —ocho corridas seguidas del banco S17—, 7
#: corridas dan p50 = 1,1293 y una llega a 1,3534. La primera versión de esta
#: constante se midió solo en frío (0,8853) y una hora después la deriva rozaba
#: la tolerancia: **un suelo de referencia medido en un solo estado térmico no es
#: la referencia de la máquina, es la de ese rato**.
#:
#: Y el número que justifica dividir por él: **el suelo no depende de la escala
#: del frame que acompaña** --0,8817 ms a 2.000 contra 0,8888 a 20.000, un 0,8 %
#: de diferencia--, así que es propiedad de esta máquina y no del motor que mide.
SUELO_DE_REFERENCIA_MS = 0.9882

#: **Cuándo el suelo ha derivado tanto que la puerta no puede decidir.** No es
#: una tolerancia que ensanche el techo --eso era el defecto REG-01 de la
#: revisión-- sino una **guarda de validez**: por encima de esto, `SIN VEREDICTO`.
#:
#: El número sale de separar dos cosas que la primera versión mezclaba, y que un
#: refutador midió por separado:
#:
#: - **dispersión intrínseca de la máquina: 1,041** (el suelo consigo mismo, sin
#:   carga ajena);
#: - **sensibilidad a contención: ×3,09** (con cinco lazos de CPU encima, el suelo
#:   pasa de 0,8438 a 2,6058 ms).
#:
#: 1,10 deja pasar el ruido propio y manda a SIN VEREDICTO cualquier corrida con
#: contención. Los tres números que circularon antes --1,370 declarado por mí,
#: 1,824 y 2,500 medidos por dos revisores-- eran todos **carga**, no máquina.
SUELO_DERIVA_MAXIMA = 1.10

#: **Lo que ata el suelo de referencia al trabajo que el bloque hace, y por qué
#: son TRES constantes y no un producto.**
#:
#: La primera versión ataba `SUELO_FLOPS`, que es un producto —iteraciones ×
#: muestra × 2— o sea una **hipérbola**: la revisión movió 96→960 iteraciones y
#: 30.000→3.000 de muestra dejando el producto, el ms/Mflop, el suelo de
#: referencia y los dos umbrales **intactos**, y el suelo real se fue **×3,538**
#: con la batería en verde. Un trinquete que ata un producto no ata nada.
#:
#: Atando los factores, cada mutante muere por su propio aserto y sin cronómetro:
#: el número de llamadas a `ufunc`, los bytes que se mueven, y el tipo. Los tres
#: los verificó un refutador ejecutando los mutantes uno a uno.
SUELO_LLAMADAS = 192
SUELO_BYTES_MOVIDOS = 23_040_000
SUELO_DTYPE = np.float32

#: `0,9882 ms / 5,76 Mflop = 0,1716 ms por Mflop`, medido in situ. Se conserva
#: como dato publicado, **no como trinquete**: ver arriba por qué no ataba.
SUELO_MS_POR_MFLOP = 0.1716


def puerta_sobre_suelo(medida_p50_ms, suelo_p50_ms, umbral_sobre_suelo, absoluto_ms):
    """La conjunción de las dos puertas del juego, **en un solo sitio**.

    Estaba escrita dos veces dentro del diccionario del JSON, y el test que la
    verificaba lo hacía **buscando cadenas en el texto fuente** — que es la regla
    20 del Estado del motor: un test que lee el fuente no detecta ningún fallo de
    comportamiento. Aquí se puede ejercer.

    Dos brazos, y el segundo no es un presupuesto: es que **el suelo medido no se
    haya ido del de referencia**. Escrito como `umbral × suelo ≤ absoluto` era lo
    mismo algebraicamente, pero se leía como otra cosa y escondía que, con la
    referencia en la mediana, suspendía la mitad de las corridas sobre código
    idéntico.

    Devuelve `(veredicto, cociente, deriva)`; `veredicto` es `None` si no hay
    suelo, porque una puerta sin denominador no decide.
    """
    if not suelo_p50_ms:
        return None, None, None
    cociente = medida_p50_ms / max(suelo_p50_ms, 1e-9)
    deriva = suelo_p50_ms / SUELO_DE_REFERENCIA_MS
    # **La guarda de validez va PRIMERO, y devuelve SIN VEREDICTO.**
    #
    # La version anterior de esta fase metia la deriva DENTRO de la conjuncion
    # --«cociente <= K y deriva <= 1,40»-- afirmando por escrito que era lo mismo
    # algebraicamente que `K x suelo <= absoluto`. No lo era: subia el techo real
    # del §4 a `absoluto x 1,40`. Medido por la revision sobre 40 corridas: la
    # regla nueva aprobaba **16 de 40** y la vieja **0 de 40**, y las dieciseis
    # eran volteos False->True.
    #
    # La respuesta correcta a «el suelo se ha ido» no es ensanchar el techo: es
    # decir que **no se puede medir**. Con esta forma, la revision midio 24 SIN
    # VEREDICTO, 16 NO CUMPLE y **0 falsos CUMPLE** sobre las mismas corridas.
    if deriva > SUELO_DERIVA_MAXIMA:
        return None, round(cociente, 3), round(deriva, 3)
    # Y los dos brazos de la Fase 16 vuelven intactos: el cociente Y que el
    # presupuesto efectivo no supere el absoluto de la Constitucion §4.
    veredicto = cociente <= umbral_sobre_suelo and umbral_sobre_suelo * suelo_p50_ms <= absoluto_ms
    return veredicto, round(cociente, 3), round(deriva, 3)


#: **Lo que este juego compara, declarado** (N1, subsistema 55).
#:
#: Las dos primeras son las puertas por absoluto de tiempo que la Fase 15 **no**
#: arregla, y aquí es donde dejan de estar sin nombre: `partida_ecs_3ms` da hoy
#: False con la simulación en 30,2264 ms, 10,1× su umbral. Están en
#: `ABSOLUTOS_HEREDADOS` del banco de N1, que es lo que permite que el criterio
#: las vea sin suspender por deuda ya declarada.
PUERTAS = {
    "partida_ecs_3ms": {
        "magnitud": "tiempo",
        "denominador": "el suelo fijo de 5.760.000 flops, intercalado con el frame",
        "umbral": 3.03,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "PARTIDA_ECS_SOBRE_SUELO",
    },
    "python_total_6ms": {
        "magnitud": "tiempo",
        "denominador": "el suelo fijo de 5.760.000 flops, intercalado con el frame",
        "umbral": 6.07,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "PYTHON_TOTAL_SOBRE_SUELO",
    },
    "p99_publicable": {
        "magnitud": "tiempo",
        "denominador": "el suelo calibrado del mismo frame, intercalado",
        "umbral": None,
    },
}
DEV = "--dev" in sys.argv
# El brazo OFF del pareado del criterio B. No es un interruptor de comodidad: el
# sobrecoste de la física se mide física-ON contra física-OFF, y sin este brazo
# habría que restarlo de una tabla de otra fase, que es justo lo que el panel
# prohibió.
SIN_FISICA = "--sin-fisica" in sys.argv
# El brazo OFF del pareado del criterio C de la Fase 9, por la misma razon.
SIN_HUD = "--sin-hud" in sys.argv
#: **El brazo pareado de P6** (Fase 17, subsistema 62): el bloque de suelo se
#: intercala solo en los frames PARES, y el JSON publica los `sim` de los frames
#: con bloque y sin el, por separado.
#:
#: El diseno v2 pedia parear CORRIDAS --160 rondas, ~320 procesos, 45 min-- y eso
#: mide dos ventanas termicas distintas ademas de costar una tarde. Pareado por
#: frames adyacentes salen 300 pares en UNA corrida y dentro de la misma ventana,
#: que es lo que la pregunta pide: si el bloque encarece al frame que acompana.
#: **Con periodo 2 el experimento media un ALIASING, no el bloque.** `gameplay`
#: reconstruye la rejilla cada 8 frames con un pico de +33 %, y como el periodo
#: del etiquetado dividia a 8, la revision midio que **75 de 76 rebuilds caian
#: en el brazo «tras el bloque»** y ninguno en el limpio. De ahi salia una
#: «contaminacion» de 1,0599 que no era del bloque; con el aliasing roto, la
#: contaminacion real medida es **0,9999 [0,9858..1,0163]**, o sea cero.
#:
#: Periodo 3, coprimo con 8: cada brazo recibe su parte de los rebuilds.
SUELO_ALTERNO_PERIODO = 3
SUELO_ALTERNO = "--suelo-alterno" in sys.argv
#: **El control nulo de P6.** Etiqueta igual --pares contra impares-- pero corre
#: el bloque en TODOS los frames, asi que los dos brazos son el mismo tratamiento
#: y el cociente tiene que dar 1,0. Sin el, cualquier alternancia del motor --un
#: GC cada dos frames, por ejemplo-- se leeria como contaminacion del bloque.
SUELO_ALTERNO_NULO = "--suelo-alterno-nulo" in sys.argv
# Modo instrumento del criterio G: relee el HUD de un destino fuera de pantalla
# y DECODIFICA el valor de la imagen. Cuesta un frame extra por iteracion, asi
# que no va encendido en una corrida de medida de coste.
CAPTURAR = "--capturar" in sys.argv
HUD_PX_EM = 24
# 24 y no 16: a 16 px/em el decodificador del criterio G falla 6 digitos de 30
# --la rejilla 3x3 cae sobre una caja de 10,5 px y se aliasa--, y a 24 y 32
# acierta 60 de 60. El suelo se publica en vez de esconderse.
FRAMES = 600
WARMUP = 30
DT = 1.0 / 60.0  # FIJO: ver el docstring
MUNDO = 110.0


def escena(world: World) -> None:
    rng = np.random.default_rng(3)
    pos = rng.uniform(-MUNDO, MUNDO, (AGENTES, 3)).astype(np.float32)
    pos[:, 1] = 0.0
    world.spawn_batch(
        AGENTES,
        g.Pos(xyz=pos),
        g.Agente(
            accion=np.zeros(AGENTES, dtype=np.uint8),
            fatiga=rng.random(AGENTES, dtype=np.float32) * 0.3,
            carga=np.zeros(AGENTES, dtype=np.float32),
            objetivo=np.full(AGENTES, g.SIN_OBJETIVO, dtype=np.uint32),
            cerca=np.ones(AGENTES, dtype=np.float32),
        ),
        g.Material(slot=np.zeros(AGENTES, dtype=np.uint32)),
    )
    rpos = rng.uniform(-MUNDO, MUNDO, (RECURSOS, 3)).astype(np.float32)
    rpos[:, 1] = 0.0
    world.spawn_batch(
        RECURSOS,
        g.Pos(xyz=rpos),
        g.Recurso(
            cantidad=np.full(RECURSOS, 12.0, dtype=np.float32),
            plazas=np.full(RECURSOS, PLAZAS_POR_MONTON, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))


def _nativo_disponible() -> bool:
    """¿Está la biblioteca nativa? Envuelto para que el juego no importe `ctypes`."""
    from engine.native import available

    return bool(available())


def _nativo_motivo() -> str:
    from engine.native import reason

    return str(reason())


def _colonia(world: World) -> tuple[float, int]:
    """Lee el singleton. Fuera del frame: es para las métricas."""
    for (col,) in world.query(g.Colonia):
        return float(col.almacenado[0]), int(col.recolecciones[0])
    return 0.0, 0


def _en_el_mundo(world: World) -> float:
    total = 0.0
    for (rec,) in world.query(g.Recurso):
        total += float(rec.cantidad.sum())
    return total


def _con_destino(world: World) -> float:
    """Fracción de agentes **que quieren destino** y lo tienen.

    Los que descansan no quieren ninguno, así que contarlos como fallo mediría
    otra cosa. Lo que sí se cuenta aparte es el fallback: los que pidieron y no
    encontraron candidato.
    """
    con, quieren = 0, 0
    for (ag,) in world.query(g.Agente):
        activo = ag.accion != g.DESCANSAR
        quieren += int(np.count_nonzero(activo))
        tiene = (ag.objetivo != g.SIN_OBJETIVO) | (ag.accion == g.DEPOSITAR)
        con += int(np.count_nonzero(tiene & activo))
    return con / max(quieren, 1)


def _activos(world: World) -> int:
    """El denominador de `fraccion_con_destino`. Publicarlo importa: con un solo
    agente activo, la fracción vale 1,000 y el criterio pasa."""
    return sum(int(np.count_nonzero(ag.accion != g.DESCANSAR)) for (ag,) in world.query(g.Agente))


def _cargando(world: World) -> float:
    llevado = 0.0
    for (ag,) in world.query(g.Agente):
        llevado += float(ag.carga.sum())
    return llevado


def _pct(muestras, q: float) -> float:
    return float(np.percentile(np.asarray(muestras, dtype=np.float64), q))


def publicabilidad(
    razon: float, cola_p10: float, cola_p90: float, convergio: bool, *, pareado: bool = True
) -> dict:
    """¿Se puede publicar el p99 del motor? **Función pura, para poder probarla.**

    ## Por qué el argumento es una RAZÓN y ya no un margen

    La versión anterior recibía `margen_ms = motor_p99 − suelo_p99`, **la resta de
    dos p99 absolutos**, que es justo lo que la Constitución §4.1 prohíbe. El
    panel del diseño de la Fase 15 midió lo que costaba:

    - veredicto **True en 2 de 8** y **3 de 9** corridas sobre **código
      idéntico**,
    - con motivo «estable» en **8 de 8**: el guardián que existe para no emitir
      veredictos inestables **no disparó ni una sola vez**,
    - y el margen barriendo **132,54 ms** —de −65,97 a +66,57— sobre el mismo
      commit.

    Es la reincidencia literal del fallo que este mismo docstring decía haber
    arreglado en la Fase 6b: entonces el listón dispersaba más que la señal;
    ahora dispersaban los dos y su resta más todavía.

    **La causa no era la fórmula, era el emparejamiento.** El suelo se medía
    *después* de la corrida, en otra ventana térmica, así que motor y suelo no
    compartían condiciones y su diferencia era ruido común sin cancelar. Y
    normalizar no arregla eso: dividir los dos lados de `A > B` por una misma
    escala no cambia el veredicto ni un punto.

    Ahora el suelo se mide **intercalado con los frames** (ver
    `_suelo_de_plataforma`), y lo que llega aquí es un **cociente pareado**:

        razon = mediana_i( motor_i / suelo_i )

    tomada muestra a muestra dentro de la misma corrida. El listón sigue siendo
    la cola del propio suelo, expresada también en cociente.

    `pareado=False` conserva el camino viejo **para poder medir la diferencia**:
    es el brazo A del banco del subsistema 55, no un modo de uso.
    """
    con_p10 = razon > cola_p10
    con_p90 = razon > cola_p90
    estable = bool(con_p10 == con_p90 and convergio)
    if not convergio:
        motivo = "la calibración del suelo no convergió"
    elif not estable:
        motivo = f"el veredicto cambia entre cola p10 ({cola_p10}) y p90 ({cola_p90}) del suelo"
    else:
        motivo = "estable"
    return {
        "p99_publicable": bool(con_p90) if estable else None,
        "p99_publicable_estable": estable,
        "p99_publicable_motivo": motivo,
        "p99_publicable_pareado": bool(pareado),
    }


def calibrar_bloque(objetivo_ms: float):
    """Un bloque de coste constante calibrado al `objetivo_ms`, y si convergió.

    Se saca a función propia porque el bucle de la colonia necesita **el mismo
    bloque** para intercalarlo con los frames: si el suelo se mide después, está
    en otra ventana térmica que el motor y su comparación no está pareada — el
    defecto que el panel del diseño de la Fase 15 midió en 2 de 8 veredictos
    sobre código idéntico.

    BIDIRECCIONAL. La versión anterior solo sabía SUBIR —cortaba en
    `coste >= objetivo*0,9` y el paso era siempre creciente— así que un sobrepaso
    no tenía vuelta: apuntando a 4,02 ms consiguió 6,81 y se quedó ahí.
    """
    a = np.ones(SUELO_MUESTRA, dtype=SUELO_DTYPE)
    b = np.empty_like(a)

    def bloque(iters: int) -> float:
        t0 = time.perf_counter()
        for _ in range(iters):
            np.multiply(a, SUELO_DTYPE(1.000001), out=b)
            np.add(b, SUELO_DTYPE(1.0), out=a)
        return (time.perf_counter() - t0) * 1e3

    iters = 12
    convergio = objetivo_ms <= 0.0
    if objetivo_ms > 0.0:
        for _ in range(10):
            coste = statistics.median([bloque(iters) for _ in range(15)])
            razon = coste / max(objetivo_ms, 1e-9)
            if 0.9 <= razon <= 1.1:
                convergio = True
                break
            siguiente = min(max(round(iters / max(razon, 1e-9)), 1), 8192)
            if siguiente == iters:
                break
            iters = siguiente
    return bloque, iters, convergio


def _suelo_de_plataforma(
    n: int,
    objetivo_ms: float,
    *,
    bloques: int = 6,
    intercaladas: list[float] | None = None,
) -> dict:
    """Cola de la plataforma con carga de coste CONSTANTE y sin motor.

    Existe porque el panel de la Fase 6b midió que **el p99 absoluto de esta
    máquina no mide el motor**: con carga nula el p50 es 0,71 ms y el p99 sube
    a 4,49; con un solo agente el p99 ya vale 1,75–2,15 ms, el 58–72 % del
    presupuesto de 3,0. Sin este número al lado, un p99 del motor es
    indistinguible del ruido del sistema operativo (Constitución §4.1).

    El bloque hace siempre exactamente el mismo trabajo, así que toda su
    dispersión es plataforma: planificador, interrupciones, térmica.

    **`objetivo_ms` no es un adorno: sin él este número miente.** La primera
    versión usaba 12 iteraciones fijas, un bloque de ~0,26 ms contra frames de
    3–8, o sea 19–39× más corto. Y la cola **no es una constante de la
    plataforma, es función de la ventana de exposición**: medido con el mismo
    código y los mismos arrays, cambiando solo las iteraciones, el exceso
    p99−p50 crece de forma monótona — 0,96 → 1,80 → 2,81 → 5,08 → 4,77 ms para
    12/24/48/96/184 iteraciones, con los rangos de los extremos disjuntos.
    Factor 4,96× de subestimación. Un bloque de 0,26 ms informaba «suelo de
    0,1–0,3 ms» donde el control honesto informa 9–21, y con eso la regla de
    publicabilidad del diseño [E7] no podía disparar jamás.

    Se calibran las iteraciones contra la mediana real del frame de ESTA
    corrida, y se publican **objetivo y conseguido**: la calibración misma es
    ruidosa bajo deriva térmica (medido, apuntando a 4,02 consiguió 6,81), así
    que sin las dos cifras el emparejamiento no es auditable.
    """
    bloque, _iters_de_la_sonda, convergio = calibrar_bloque(objetivo_ms)
    # **Se publica desde la CONSTANTE, no desde el retorno de la sonda.**
    # La revision adversarial lo midio: con `intercaladas` presente el JSON tomaba
    # `iters` del local de `calibrar_bloque(0.0)`, que vale 12 por inicializacion.
    # Un mutante de una linea --12 a 50-- inflaba `suelo_p50` de 0,2433 a 1,4889
    # ms (x6,12), daba la vuelta a `partida_ecs_3ms` de False a True certificando
    # un `sim_p50` de 3,43x el presupuesto, y el JSON seguia diciendo
    # `suelo_iteraciones: 12`. EXIT = 0.
    iters = SUELO_ITERACIONES

    # El suelo se mide en BLOQUES, no de una vez. El veredicto lo decidía una
    # sola calibración, y el `cola_suelo` que sirve de listón dispersa 5,39x
    # contra 1,50x del motor: 3,6 veces más que la señal que arbitra. Con
    # bloques se puede publicar la dispersión del propio listón y exigir que el
    # veredicto no dependa de qué bloque tocó.
    #
    # **Y si el llamante le pasa muestras intercaladas, se usan ésas.** Es la
    # corrección del subsistema 55: medir el suelo DESPUÉS de la corrida lo pone
    # en otra ventana térmica que el motor, así que su resta es ruido común sin
    # cancelar — el veredicto salía True en 2 de 8 corridas del mismo commit.
    por_bloque = []
    muestras: list[float] = []
    tam = max(n // bloques, 8)
    if intercaladas:
        muestras = list(intercaladas)
        corte = max(len(muestras) // bloques, 1)
        for i in range(0, len(muestras), corte):
            trozo = muestras[i : i + corte]
            if trozo:
                por_bloque.append((statistics.median(trozo), _pct(trozo, 99)))
    else:
        for _ in range(bloques):
            m = [bloque(iters) for _ in range(tam)]
            muestras += m
            por_bloque.append((statistics.median(m), _pct(m, 99)))
    p50 = statistics.median(muestras)
    p99s = [x[1] for x in por_bloque]
    colas = [x[1] - x[0] for x in por_bloque]
    return {
        "suelo_p50_ms": round(p50, 4),
        "suelo_p99_ms": round(_pct(muestras, 99), 4),
        "suelo_p99_sobre_p50": round(_pct(muestras, 99) / max(p50, 1e-9), 2),
        "suelo_frames": len(muestras),
        "suelo_bloques": bloques,
        # **El trabajo del suelo, declarado en operaciones y no en milisegundos.**
        # Es lo que lo hace un suelo: su coste es una propiedad de esta máquina,
        # no del frame que acompaña.
        "suelo_iteraciones": iters,
        "suelo_flops_por_muestra": iters * 2 * 30_000,
        # `suelo_ajuste` y `suelo_calibracion_convergio` **se retiran** (Fase 16,
        # U3). Medían si el suelo se había conseguido parecer al frame, que era
        # justo el defecto: con `objetivo = median(total)` el cociente `sim/suelo`
        # valía ~1,0 por construcción y la regla de publicabilidad —que pide
        # ≥ 1,5— no podía cumplirse midiera lo que midiera el motor.
        # `suelo_iteraciones` iba de 12 a 753..1594 entre corridas del mismo
        # commit. Hoy es la constante `SUELO_ITERACIONES` y no se mueve.
        "suelo_sonda_convergio": convergio,
        # La dispersión DEL LISTÓN. Sin esto, el booleano de publicabilidad es
        # una moneda y nadie puede verlo.
        "suelo_cola_p10_p50_p90_ms": [round(_pct(colas, q), 4) for q in (10, 50, 90)],
        "suelo_p99_por_bloque_ms": [round(x, 4) for x in p99s],
        "suelo_cola_dispersion": round(max(colas) / max(min(colas), 1e-9), 2),
    }


def main() -> dict:
    configure_logging()
    if not HEADLESS:
        from engine.platform import WindowConfig

    engine = Engine(
        EngineConfig(
            app_name=f"colonia-{AGENTES}",
            mode=RunMode.DEV if DEV else RunMode.PERF,
            gc_policy=GcPolicy.ENGINE,
        ),
        window_config=None
        if HEADLESS
        else WindowConfig(title=f"Colonia — {AGENTES:,} agentes", width=1280, height=720),
        headless=HEADLESS,
    )
    sistemas = [
        g.necesidades,
        g.decidir,
        g.asignar_objetivos,
        g.mover,
        g.recolectar,
        g.colorear,
    ]
    if not SIN_FISICA:
        # Después de `mover`: `mover` propone y la física corrige. Al revés, la
        # corrección se pisa el mismo frame.
        sistemas.insert(sistemas.index(g.mover) + 1, g.colisionar)
    for sistema in sistemas:
        engine.add_system(sistema)

    feature = None
    if not HEADLESS:
        from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh

        materiales = MaterialTable(engine.gfx)
        for color in ((90, 160, 230), (110, 210, 120), (235, 180, 70), (170, 120, 220)):
            materiales.add(_material_liso(color))
        feature = InstancedMeshFeature(
            engine.gfx,
            cube_mesh(),
            g.Pos,
            material_component=g.Material,
            materials=materiales,
        )
        engine.add_feature(feature)

    hud = None
    if not HEADLESS and not SIN_HUD:
        from engine.render import TextOverlayFeature

        hud = TextOverlayFeature(engine.gfx, ancho=1280, alto=720, px_em=HUD_PX_EM)
        engine.add_feature(hud)

    # La cota de candidatos se declara con la escena, no se hereda.
    g.configurar_grid(RECURSOS, MUNDO)
    if not SIN_FISICA:
        g.configurar_fisica(AGENTES, MUNDO)
    engine.start(scene=escena)
    inicial = _en_el_mundo(engine.world)

    captura = _CapturaHud(engine) if (CAPTURAR and hud is not None) else None
    sim, total, extract, render, gc = [], [], [], [], []
    # El suelo de plataforma, muestreado UNA VEZ POR FRAME junto al motor.
    calentamiento: list[float] = []
    suelo_intercalado: list[float] = []
    sim_limpio: list[float] = []
    sim_tras_bloque: list[float] = []
    bloque_suelo = None
    iters_suelo = 0
    draws_total = instancias_total = 0
    picos = []
    conservacion_rota = 0
    # -- instrumento de GPU (§2 del diseño de Fase 6b) ----------------------
    # Se DRENA, no se lee la foto. `gpu_timings` es una sola ranura que puede
    # sobrescribirse varias veces dentro de una misma llamada; medido offscreen
    # y sin vsync —el caso más favorable— la foto pierde el 9,2 % de las
    # muestras, y el máximo publicado salía 7,82× corto en el panel.
    gpu_por_label: dict[str, list[float]] = {}
    gpu_vistos: set[int] = set()
    gpu_duplicadas = 0
    gpu_captura = 0
    ts_overflow = 0
    # El criterio 2 se mide SOBRE LA CORRIDA, no al final. `_ultimo` solo guarda
    # la última marca por fila, así que una hambruna transitoria se borra en
    # cuanto el troceado se recupera: medido, una corrida sana y otra con 570 de
    # 630 frames congelados publicaban los MISMOS números.
    peor_latencia = 0
    peor_sin_decidir = 0
    peor_destino = 1.0
    try:
        for i in range(FRAMES + WARMUP):
            if engine.window is not None and engine.window.should_close:
                break
            if feature is not None:
                _camara(engine, feature, i * DT)
            # El HUD se compone ANTES del step, asi que sus numeros son los del
            # frame N-1. No es un defecto: es lo unico que se puede hacer sin
            # retrasar el present un frame, y el criterio G lo compara contra el
            # contador leido EN ESE MISMO instante, no contra el actual.
            rec_esperada = -1
            if hud is not None:
                _, rec_esperada = _colonia(engine.world)
                rec_esperada = int(rec_esperada) % 1_000_000
                _componer_hud(hud, rec_esperada, sim[-1] if sim else 0.0, AGENTES)
            stats = engine.step(DT, tick=True)
            if captura is not None and i >= WARMUP:
                captura.leer(engine, hud, rec_esperada)
            # Se drena SIEMPRE, también en el warmup: si no, las muestras del
            # arranque se quedan en la cola y contaminan la primera medida.
            if not HEADLESS:
                lote = engine.gfx.drain_gpu_timings()
                ts_overflow = max(ts_overflow, engine.gfx.last_frame_stats.timestamp_overflow)
                if i >= WARMUP:
                    for muestra in lote:
                        # El frame del instrumento del criterio G no cuenta
                        # como frame del motor: si entra en `gpu_vistos`, la
                        # cobertura publica 199,83 % y el guardián «sin muestras
                        # no hay veredicto» queda sobre la variable equivocada.
                        if all(e.startswith("hud-captura") for e in muestra.ms):
                            gpu_captura += 1
                            continue
                        if muestra.frame_index in gpu_vistos:
                            gpu_duplicadas += 1
                            continue
                        gpu_vistos.add(muestra.frame_index)
                        for etiqueta, ms in muestra.ms.items():
                            # El pase de captura del criterio G es del
                            # INSTRUMENTO, no del motor. Contarlo inflaba
                            # `gpu_total_p50_ms` un 29,5 % y dejaba
                            # `gpu_cobertura` en 1,98 (198 %), o sea que el
                            # veredicto «manda la CPU» lo decidia el aparato de
                            # medir. Se excluye y se cuenta aparte.
                            if etiqueta.startswith("hud-captura"):
                                gpu_captura += 1
                                continue
                            gpu_por_label.setdefault(etiqueta, []).append(ms)
            if i < WARMUP:
                calentamiento.append(stats.python_total_ms)
                continue
            sim.append(stats.sim_ms)
            # **Los dos brazos de P6, y el etiquetado importa.** El bloque corre
            # al FINAL del frame, asi que quien lo sufre --cache, termica-- es el
            # frame SIGUIENTE. Con `--suelo-alterno` el bloque va en los pares,
            # luego el impar es el que viene detras del bloque y el par es el que
            # viene detras de un frame limpio. Etiquetarlo al reves invierte el
            # signo: medido, daba 0,8789 y parecia que el bloque abarataba.
            # El frame `i % P == 2` no entra en ninguno: esta a dos del bloque
            # y su sitio no esta arbitrado.
            resto = i % SUELO_ALTERNO_PERIODO
            if SUELO_ALTERNO and resto == 1:
                sim_tras_bloque.append(stats.sim_ms)
            elif not SUELO_ALTERNO or resto == 2:
                sim_limpio.append(stats.sim_ms)
            draws_total += stats.draws
            instancias_total += stats.instances
            extract.append(stats.extract_ms)
            render.append(stats.render_cpu_ms)
            total.append(stats.python_total_ms)
            gc.append(stats.gc_ms)
            picos.append(stats.python_total_ms)
            if bloque_suelo is None:
                # **El suelo se INTERCALA con los frames**, que es lo que la Fase
                # 15 arregló: medirlo después de la corrida lo deja en otra
                # ventana térmica que el motor, y comparar sus p99 es restar dos
                # absolutos que derivan por separado.
                #
                # **Y su trabajo es FIJO y declarado** (Fase 16, U3). Se
                # recalibraba contra `median(total)` hasta caer en [0,95..1,05],
                # o sea que **el suelo valía lo que el frame por construcción** y
                # el cociente `sim/suelo` daba ~1,0 midiera lo que midiera el
                # motor. El panel lo cazó: `suelo_iteraciones` iba de 12 a
                # **753..1594** entre corridas (2,1×), y con suelo libre el mismo
                # cociente vale **2746,7×** contra motor vacío y **80,89×**
                # contra este bloque. Un suelo que se ajusta a lo que mide no es
                # un suelo: es un espejo.
                bloque_suelo = calibrar_bloque(0.0)[0]
                iters_suelo = SUELO_ITERACIONES
            if not SUELO_ALTERNO or SUELO_ALTERNO_NULO or i % SUELO_ALTERNO_PERIODO == 0:
                coste_suelo = bloque_suelo(iters_suelo)
                suelo_intercalado.append(coste_suelo)
            almacenado, _ = _colonia(engine.world)
            total_ahora = _en_el_mundo(engine.world) + almacenado + _cargando(engine.world)
            if abs(total_ahora - inicial) > 0.5:
                conservacion_rota += 1
            frame_actual = engine.app.clock.frame_index
            peor_latencia = max(peor_latencia, g.turnos().max_latency(frame_actual, AGENTES))
            peor_sin_decidir = max(peor_sin_decidir, g.turnos().never_decided(AGENTES))
            peor_destino = min(peor_destino, _con_destino(engine.world))

        almacenado, recolecciones = _colonia(engine.world)
        turnos = g.turnos()
        n_ag = AGENTES
        frame_final = engine.app.clock.frame_index
        gpu = _resumen_gpu(engine, gpu_por_label, gpu_vistos, gpu_duplicadas, ts_overflow, total)
        resultado = {
            "demo": "colonia",
            "modo": "headless" if HEADLESS else "gpu",
            "agentes": AGENTES,
            "recursos": RECURSOS,
            "plazas_por_monton": PLAZAS_POR_MONTON,
            "slices": g.SLICES,
            "acciones": len(g.ACCIONES),
            "consideraciones": len(g.POLITICA.considerations),
            "kernel": "gemm (n,M)x(M,K)",
            "grupos_de_malla": 1,
            "cell_size": round(g.grid().cell_size, 2),
            "celdas": g.grid().n_cells,
            "rings": g.RINGS,
            # --- criterio H de la Fase 7 -------------------------------------
            # Sin estos números, una física que se llama y no hace nada pasa el
            # criterio H y el criterio B a la vez. Son el `draws_total` de esta
            # fase, y el propio `__main__.py` ya lleva escrito más abajo el
            # precedente: el ataque 5 de la instalación pasaba 3 de 3 con
            # `render` convertido en no-op porque no existía ese número.
            "fisica": "off" if SIN_FISICA else "on",
            # **Si el kernel nativo está o no.** Se publica porque su ausencia no
            # revienta: el motor degrada al camino de numpy y sigue. A 2.000
            # agentes eso es solo ×1,36 en física y ×1,66 en el frame, o sea que
            # **no se distingue mirando el tiempo** — un informe de un jugador con
            # el juego lento sería indistinguible de uno con la máquina ocupada.
            # Medido en la Fase 19 al empaquetar el ejecutable: la primera versión
            # del test de degradación intentaba inferirlo del cronómetro y no
            # cazaba nada.
            "nativo": _nativo_disponible(),
            "nativo_motivo": _nativo_motivo(),
            "fisica_radio_agente": None if SIN_FISICA else g.RADIO_AGENTE,
            **(
                {}
                if SIN_FISICA
                else {f"fisica_{k}": v for k, v in g.stats_fisica(descartar=WARMUP).items()}
            ),
            "arquetipos": engine.world.stats()["archetypes"],
            # --- criterio G de la Fase 9 -------------------------------------
            # Hacen falta LOS DOS numeros. Con solo la tasa de desajuste pasa un
            # HUD congelado (0 desajustes contra si mismo si el contador no se
            # mueve); con solo los valores distintos pasa uno desfasado. El
            # observable separa los cuatro sistemas que el panel probo.
            "hud": "off" if (HEADLESS or SIN_HUD) else "on",
            "hud_px_em": None if (HEADLESS or SIN_HUD) else HUD_PX_EM,
            **(
                {}
                if captura is None
                else {
                    "hud_frames_leidos": captura.leidos,
                    "hud_valores_distintos": len(captura.valores),
                    "hud_desajustes": captura.desajustes,
                    "hud_tasa_desajuste": round(captura.desajustes / max(captura.leidos, 1), 4),
                    "hud_ejemplos_fallo": captura.fallos,
                    "hud_muestras_gpu_excluidas": gpu_captura,
                }
            ),
            "frames": len(sim),
            # El warmup se PUBLICA. Antes decía `frames: 600` y callaba que
            # hubo 630: descartar el arranque es legítimo, descartarlo sin
            # decirlo convierte un p99 en otra cosa, porque los frames caros del
            # arranque son justo la cola.
            "warmup_frames": WARMUP,
            "dt_fijo_ms": DT * 1e3,
            "adaptador": "headless" if HEADLESS else engine.gfx.adapter.name,
            # -- criterio 1: los presupuestos ABSOLUTOS se evalúan sobre la
            # MEDIANA (Constitución §4.1). El p99 va al lado como dispersión,
            # nunca como umbral: el panel de Fase 6b midió 0 de 77 corridas
            # cumpliendo p99 <= 3,0 ms a ninguna escala, incluida carga nula.
            "sim_p50_ms": round(statistics.median(sim), 4),
            "extract_p50_ms": round(statistics.median(extract), 4),
            "render_cpu_p50_ms": round(statistics.median(render), 4),
            "python_total_p50_ms": round(statistics.median(total), 4),
            "sim_p99_ms": round(_pct(sim, 99), 4),
            "extract_p99_ms": round(_pct(extract, 99), 4),
            "render_cpu_p99_ms": round(_pct(render, 99), 4),
            "python_total_p99_ms": round(_pct(total, 99), 4),
            "python_total_max_ms": round(max(picos), 4),
            "pico_sobre_mediana": round(max(picos) / max(statistics.median(total), 1e-9), 2),
            "dispersion_total": round(max(total) / max(min(total), 1e-9), 2),
            # **Las dos puertas, ya por cociente contra el suelo** (Fase 16, P8).
            # El absoluto se sigue publicando al lado como dispersión: retirarlo
            # perdería la comparación con quince fases de informes.
            # **El presupuesto EFECTIVO se publica y decide** (Fase 16, tras la
            # revision). Los umbrales por cociente salieron de dividir 3,0 y 6,0
            # ms por un suelo de 0,1925 ms que **no tenia corrida publicada**; el
            # suelo real mide 0,33-0,40 ms en cuatro mediciones independientes, o
            # sea que el presupuesto efectivo era 6,21 ms donde la Constitucion
            # §4 dice 3,0. La frase «es el mismo presupuesto en otra unidad» era
            # falsa: **aflojaba 1,7-2,1x**.
            #
            # La puerta es ahora la conjuncion: el cociente Y que el presupuesto
            # efectivo no supere el absoluto de la Constitucion. Asi el
            # denominador puede seguir a la maquina sin poder regalar margen.
            # **El segundo brazo dice lo que de verdad vigila** (Fase 17, 62): que
            # el suelo medido no se haya ido del de referencia. Escrito como
            # `K x suelo <= absoluto` era algebraicamente lo mismo, pero se leia
            # como un presupuesto y por eso nadie vio que, con la referencia en la
            # MEDIANA, suspendia la mitad de las corridas sobre codigo identico.
            "partida_ecs_3ms": puerta_sobre_suelo(
                statistics.median(sim),
                statistics.median(suelo_intercalado) if suelo_intercalado else None,
                PARTIDA_ECS_SOBRE_SUELO,
                PARTIDA_ECS_MS,
            )[0],
            "partida_ecs_presupuesto_efectivo_ms": round(
                PARTIDA_ECS_SOBRE_SUELO * statistics.median(suelo_intercalado), 4
            )
            if suelo_intercalado
            else None,
            "suelo_deriva": round(statistics.median(suelo_intercalado) / SUELO_DE_REFERENCIA_MS, 3)
            if suelo_intercalado
            else None,
            "partida_ecs_sobre_suelo": round(
                statistics.median(sim) / max(statistics.median(suelo_intercalado), 1e-9), 3
            )
            if suelo_intercalado
            else None,
            "partida_ecs_ms_informativo": round(statistics.median(sim), 4),
            # **Los dos brazos de P6**, crudos, para que el banco pueda parearlos
            # y hacer su bootstrap. Solo salen con `--suelo-alterno`: en la
            # corrida normal el bloque va en TODOS los frames y no hay brazo sin.
            "sim_limpio": [round(x, 4) for x in sim_limpio] if SUELO_ALTERNO else None,
            "sim_tras_bloque": [round(x, 4) for x in sim_tras_bloque] if SUELO_ALTERNO else None,
            "suelo_alterno_nulo": SUELO_ALTERNO_NULO,
            "partida_render_1_5ms": None
            if HEADLESS
            else (statistics.median(extract) + statistics.median(render)) <= 1.5,
            "python_total_6ms": puerta_sobre_suelo(
                statistics.median(total),
                statistics.median(suelo_intercalado) if suelo_intercalado else None,
                PYTHON_TOTAL_SOBRE_SUELO,
                PYTHON_TOTAL_MS,
            )[0],
            "python_total_presupuesto_efectivo_ms": round(
                PYTHON_TOTAL_SOBRE_SUELO * statistics.median(suelo_intercalado), 4
            )
            if suelo_intercalado
            else None,
            "python_total_sobre_suelo": round(
                statistics.median(total) / max(statistics.median(suelo_intercalado), 1e-9), 3
            )
            if suelo_intercalado
            else None,
            # -- el GC: el p99 es donde se ve (Constitución §6), y una escalera
            # bien afinada puede estar simplemente no habiendo disparado en esta
            # corrida. Sin el contador, un p99 bueno es indistinguible de uno con
            # suerte.
            "gc_p50_ms": round(statistics.median(gc), 4),
            "gc_p99_ms": round(_pct(gc, 99), 4),
            "gc_max_ms": round(max(gc), 4),
            "frames_con_gc": int(sum(1 for x in gc if x > 0.0)),
            # -- suelo de ruido de la plataforma, misma sesión, sin motor
            # El suelo se empareja con la MEDIANA DEL FRAME de esta misma
            # corrida: la cola crece con la ventana de exposición, así que un
            # suelo más corto que el frame subestima 4,96×.
            **_suelo_de_plataforma(len(sim), 0.0, intercaladas=suelo_intercalado),
            # -- criterios A/B/C: el instrumento de GPU y el veredicto
            **gpu,
            # -- criterio 2
            "latencia_max_decision": peor_latencia,
            "agentes_que_nunca_decidieron": peor_sin_decidir,
            "latencia_final": turnos.max_latency(frame_final, n_ag),
            "sin_decidir_final": turnos.never_decided(n_ag),
            "frame_index_final": frame_final,
            # -- criterio 3
            "recolecciones": recolecciones,
            "almacenado": round(almacenado, 1),
            "fraccion_con_destino": round(peor_destino, 3),
            "fraccion_con_destino_final": round(_con_destino(engine.world), 3),
            "agentes_activos_final": _activos(engine.world),
            "consultas_de_objetivo": g.fallback()[0],
            "sin_candidato": g.fallback()[1],
            "tasa_de_fallback": round(g.fallback()[1] / max(g.fallback()[0], 1), 4),
            "frames_con_conservacion_rota": conservacion_rota,
            "recursos_iniciales": round(inicial, 1),
            # Lo ÚNICO que distingue «dibujó» de «abrió el pass y no emitió
            # nada». El ataque 5 de la instalación pasaba 3 de 3 con
            # `render` convertido en no-op porque no existía este número.
            "draws_total": draws_total,
            "instancias_total": instancias_total,
            "estado_termico": "no controlado; portatil pasivo",
        }
        # La regla de publicabilidad del diseño [E7], aplicada de verdad. Con el
        # suelo de 12 iteraciones no podía disparar nunca (informaba 0,1–0,3 ms
        # donde el control honesto informa 9–21), así que existía sin morder.
        # El listón es la anchura de la cola de la PROPIA plataforma: si el p99
        # del motor no se separa del suelo más de lo que el suelo se separa de
        # sí mismo, ese p99 no está midiendo el motor.
        # **Cociente PAREADO, muestra a muestra.** Antes era
        # `motor_p99 − suelo_p99`, la resta de dos p99 absolutos medidos en
        # ventanas térmicas distintas: barría 132,54 ms sobre código idéntico y
        # el veredicto salía True 2 de 8 veces. Ahora cada frame tiene su bloque
        # de suelo al lado y lo que se compara es el cociente de cada par.
        pares = [m / s for m, s in zip(total, suelo_intercalado, strict=False) if s > 0.0]
        razon = statistics.median(pares) if pares else 0.0
        cola_suelo = resultado["suelo_p99_ms"] - resultado["suelo_p50_ms"]
        resultado["motor_sobre_suelo_pareado"] = round(razon, 4)
        resultado["motor_sobre_suelo_pares"] = len(pares)
        # El booleano NO se emite si depende de qué bloque del suelo tocó. La
        # revisión adversarial de la 6b midió el veredicto anterior en 2 de 21
        # corridas contra el «0 de 6» publicado: no era un resultado, era la
        # dispersión del listón. Ahora se evalúa con la cola p10 y con la p90 y
        # solo se publica si las dos coinciden; si no, `None` y el motivo.
        # El listón también en cociente: la cola del propio suelo, relativa a su
        # mediana. Comparar un cociente contra una diferencia era el otro medio
        # del defecto — las unidades ni siquiera casaban.
        p10, _, p90 = resultado["suelo_cola_p10_p50_p90_ms"]
        suelo_p50 = max(resultado["suelo_p50_ms"], 1e-9)
        resultado.update(
            publicabilidad(
                razon,
                round(1.0 + p10 / suelo_p50, 4),
                round(1.0 + p90 / suelo_p50, 4),
                # **El suelo ya no converge a nada: hace un trabajo fijo.** Lo
                # que se certifica ahora es que la sonda arrancó, no que el
                # suelo consiguiera parecerse al frame — que era el defecto.
                resultado["suelo_sonda_convergio"],
            )
        )
        resultado["cola_suelo_ms"] = round(cola_suelo, 4)
    finally:
        engine.close()
    return resultado


HUD_ORIGEN = (16.0, 12.0)
HUD_INTERLINEA = 1.15
# "REC " son cuatro celdas; la pluma avanza tambien por el espacio aunque no se
# emita quad, asi que el primer digito cae en la celda 4.
HUD_CELDA_DIGITOS = 4
HUD_DIGITOS = 6
# Avance de la fuente, en em. Se lee de la tabla de metricas, no se copia.
HUD_AVANCE = Fuente().avance


def _componer_hud(hud, recolecciones: int, sim_ms: float, agentes: int) -> None:
    """Encola el HUD. **Solo encola**: el unico flush es el `extract` del motor."""
    x, y = HUD_ORIGEN
    paso = hud.px_em * HUD_INTERLINEA
    lineas = (
        f"REC {recolecciones:06d}",
        f"SIM {sim_ms:5.2f} MS",
        f"AGENTES {agentes}",
    )
    hud.limpiar()
    # El ancho sale de la linea MAS LARGA, no de un 11 fijo. Con el 11 y la
    # configuracion por defecto del slice --20.000 agentes, o sea 13 celdas-- el
    # texto se salia +12,32 px del panel, y ahi fuera lo que se pinta es TINTA
    # sobre la escena: la RHI no mezcla alfa, asi que «el panel contiene al
    # texto» es invariante de CORRECCION, no de estetica. El banco usaba
    # 'AGENTES 1000' en sus tres funciones y nunca piso el caso por defecto.
    celdas = max(len(t) for t in lineas)
    hud.panel_rect(x - 8.0, y - 8.0, hud.px_em * HUD_AVANCE * celdas + 16.0, paso * 3.0 + 16.0)
    # Ancho fijo y con ceros: el criterio G decodifica esta linea de la imagen y
    # necesita saber en que celda empieza cada digito sin medir la cadena.
    for k, linea in enumerate(lineas):
        hud.label(x, y + k * paso, linea)


class _CapturaHud:
    """Instrumento del criterio G. Relee el HUD y decodifica el valor.

    El fotograma que se lee es un SEGUNDO pase con el mismo buffer de instancias
    y el mismo pipeline que el del motor: el backbuffer de la ventana no es
    legible. Lo que no se ejerce, por tanto, es el present, no la composicion.
    """

    def __init__(self, engine) -> None:
        from engine.render import OffscreenTarget
        from engine.rhi import TextureFormat, TextureUsage
        from engine.text import Fuente

        self.fuente = Fuente()
        self.destino = OffscreenTarget(
            engine.gfx, width=1280, height=720, format=engine.gfx.surface_format, label="hud"
        )
        self.prof = engine.gfx.create_texture(
            width=1280,
            height=720,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="hud-prof",
        )
        self.desajustes = 0
        self.leidos = 0
        self.valores: set[str] = set()
        self.fallos: list[tuple[str, str]] = []

    def leer(self, engine, hud, esperada: int) -> None:
        from benchmarks._verificar_texto import decodificar

        from engine.rhi import DepthAttachment

        frame = engine.gfx.begin_frame()
        if frame is None:
            return
        hud.extract(frame)
        paso = frame.render_pass(
            colors=(self.destino.attachment(),),
            depth=DepthAttachment(texture=self.prof),
            label="hud-captura",
        )
        hud.render(paso)
        paso.end()
        frame.finish()
        ox, oy = HUD_ORIGEN
        leido = decodificar(
            self.destino.read(),
            HUD_DIGITOS,
            self.fuente,
            origen_px=(ox + HUD_CELDA_DIGITOS * self.fuente.avance * hud.px_em, oy),
            px_em=hud.px_em,
        )
        self.leidos += 1
        self.valores.add(leido)
        # El referente es el CONTADOR del ECS, no la cadena que se pinto:
        # comparar contra la cadena da 0,0000 de desajuste tambien en un sistema
        # congelado y en uno desfasado.
        if leido != f"{esperada:06d}":
            self.desajustes += 1
            if len(self.fallos) < 8:
                self.fallos.append((f"{esperada:06d}", leido))


def _resumen_gpu(engine, por_label, vistos, duplicadas, overflow, total_cpu) -> dict:
    """Tiempo de GPU por label, y el veredicto de quién manda.

    La cobertura se publica como **diagnóstico, no como umbral**: el panel de
    Fase 6b midió cobertura del 87–98 % —que aprueba cualquier umbral
    razonable— mientras el máximo publicado salía 7,82× corto. Lo que sí es
    criterio es `descartadas == 0`: muestras que la RHI resolvió y nadie vio.
    """
    if HEADLESS:
        return {"gpu": "no medida (headless)", "manda": None}
    resumen: dict = {
        "gpu_muestras": len(vistos),
        "gpu_duplicadas": duplicadas,
        "gpu_descartadas": engine.gfx.gpu_timings_dropped,
        "gpu_timestamp_overflow": overflow,
        "gpu_periodo_ns": round(engine.gfx.gpu_timestamp_period_ns, 6),
    }
    # SIN MUESTRAS NO HAY VEREDICTO. La revisión adversarial midió que con un
    # adaptador sin TIMESTAMP_QUERY esta función publicaba `manda="cpu"` y
    # `cociente_p99=0.0` en 4 de 4 corridas: un veredicto de cero muestras es
    # indistinguible de uno medido para cualquiera que lea el JSON, y era el
    # veredicto estructural de la fase entera. `gpu_descartadas` tampoco lo
    # caza: sin query set, nada llega siquiera a la cola.
    if not vistos:
        resumen["gpu"] = "NO MEDIDA (0 muestras)"
        resumen["gpu_cobertura"] = 0.0
        resumen["manda"] = None
        return resumen
    suma_p50 = 0.0
    suma_p99 = 0.0
    etiquetas = {}
    for etiqueta, ms in sorted(por_label.items()):
        p50, p99 = statistics.median(ms), _pct(ms, 99)
        etiquetas[etiqueta] = {
            "p50_ms": round(p50, 4),
            "p99_ms": round(p99, 4),
            "max_ms": round(max(ms), 4),
            "min_ms": round(min(ms), 4),
            "n": len(ms),
        }
        suma_p50 += p50
        suma_p99 += p99
    resumen["gpu_por_pass"] = etiquetas
    resumen["gpu_total_p50_ms"] = round(suma_p50, 4)
    resumen["gpu_total_p99_ms"] = round(suma_p99, 4)
    # Cota de cordura (a): un cero exacto delata un periodo perdido. La cota
    # per-frame contra la pared de CPU NO se evalúa: la GPU es asíncrona y
    # encolada, y un pass puede abarcar más pared que el frame que lo encoló.
    resumen["gpu_ceros_exactos"] = sum(1 for ms in por_label.values() for x in ms if x <= 0.0)
    resumen["gpu_cobertura"] = round(len(vistos) / max(FRAMES, 1), 4)
    if total_cpu:
        cpu_p50 = statistics.median(total_cpu)
        cpu_p99 = _pct(total_cpu, 99)
        resumen["cociente_gpu_cpu_p50"] = round(suma_p50 / max(cpu_p50, 1e-9), 4)
        resumen["cociente_gpu_cpu_p99"] = round(suma_p99 / max(cpu_p99, 1e-9), 4)
        # EL VEREDICTO SE DECIDE SOBRE LA MEDIANA, no sobre el p99. La revisión
        # midió el cociente de p99 en 13 corridas: 0,0060–0,0550, rango 9,17×,
        # y **ninguna** cayó en la banda que el informe publicó. El cociente de
        # medianas, en las mismas corridas: rango 2,03×. Decidir con dos p99
        # absolutos es decidir con el ruido de la plataforma, que es justo lo
        # que la Constitución §4.1 prohíbe y lo que este mismo arnés declara
        # dos líneas más abajo al publicar el suelo.
        resumen["manda"] = "gpu" if suma_p50 > cpu_p50 else "cpu"
        resumen["manda_criterio"] = "cociente de medianas (Constitución §4.1)"
        resumen["manda_por_p99"] = "gpu" if suma_p99 > cpu_p99 else "cpu"
    else:
        resumen["manda"] = None
    return resumen


def _material_liso(color):
    from engine.assets import COOKED_RGBA8, TextureAsset

    return TextureAsset(
        width=1,
        height=1,
        format=COOKED_RGBA8,
        levels=(np.array([*color, 255], dtype=np.uint8),),
    )


def _camara(engine, feature, t: float) -> None:
    from engine.render import look_at, perspective

    w, h = engine.window.framebuffer_size
    radio = MUNDO * 1.6
    ojo = np.array(
        [radio * math.cos(t * 0.15), radio * 0.55, radio * math.sin(t * 0.15)], dtype=np.float32
    )
    vista = look_at(ojo, np.zeros(3, dtype=np.float32), np.array([0, 1, 0], dtype=np.float32))
    proj = perspective(math.radians(55.0), max(w, 1) / max(h, 1), 1.0, radio * 4)
    feature.set_camera(vista @ proj)


if __name__ == "__main__":
    r = main()
    print(
        f"colonia · {r['agentes']:,} agentes · {r['modo']} · "
        f"{r['frames']} frames (+{r['warmup_frames']} de warmup)"
    )
    print(
        f"  p50  sim {r['sim_p50_ms']} + extract {r['extract_p50_ms']} + "
        f"render {r['render_cpu_p50_ms']} = {r['python_total_p50_ms']} ms   "
        f"<- el presupuesto se evalúa AQUÍ (Constitución §4.1)"
    )
    print(
        f"  p99  sim {r['sim_p99_ms']} + extract {r['extract_p99_ms']} + "
        f"render {r['render_cpu_p99_ms']} = {r['python_total_p99_ms']} ms   "
        f"<- dispersión, NO umbral"
    )
    print(
        f"  suelo de plataforma (sin motor, {r['suelo_iteraciones']} iters fijas = "
        f"{r['suelo_flops_por_muestra']:,} flops): p50 {r['suelo_p50_ms']} · "
        f"p99 {r['suelo_p99_ms']} ({r['suelo_p99_sobre_p50']}× la mediana) · "
        f"GC en {r['frames_con_gc']} frames, p99 {r['gc_p99_ms']} ms"
    )
    if r["modo"] != "headless":
        if r.get("manda") is None:
            print(
                f"  GPU: {r['gpu_muestras']} muestras — **NO MEDIDA**. Sin veredicto: "
                f"un «manda la X» de cero muestras no es una medición "
                f"(periodo {r['gpu_periodo_ns']} ns)"
            )
        else:
            print(
                f"  GPU: {r['gpu_muestras']} muestras · descartadas {r['gpu_descartadas']} · "
                f"cobertura {r['gpu_cobertura']:.3f} · "
                f"total p50 {r['gpu_total_p50_ms']} / p99 {r['gpu_total_p99_ms']} ms · "
                f"MANDA LA {r['manda'].upper()} "
                f"(cociente p50 {r['cociente_gpu_cpu_p50']}, p99 {r['cociente_gpu_cpu_p99']})"
            )
    if r["p99_publicable"] is None:
        veredicto = f"SIN VEREDICTO: {r['p99_publicable_motivo']}"
    elif r["p99_publicable"]:
        veredicto = "PUBLICABLE"
    else:
        veredicto = "NO PUBLICABLE: el motor no se separa del suelo"
    print(
        f"  motor/suelo pareado: {r['motor_sobre_suelo_pareado']:.4f}x sobre "
        f"{r['motor_sobre_suelo_pares']} pares · {veredicto}"
    )
    print(
        f"  criterio 2: latencia max {r['latencia_max_decision']} frames (S={r['slices']}) · "
        f"nunca decidieron: {r['agentes_que_nunca_decidieron']} · "
        f"frame final {r['frame_index_final']}"
    )
    print(
        f"  criterio 3: {r['recolecciones']} recolecciones · {r['almacenado']} almacenado · "
        f"{r['fraccion_con_destino'] * 100:.1f} % con destino · "
        f"conservación rota en {r['frames_con_conservacion_rota']} frames"
    )
    print(json.dumps(r))
