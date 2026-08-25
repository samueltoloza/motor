"""`R6` — el render del nivel cabe en el presupuesto. Fase 21, subsistema 72.

## La regla del SIN VEREDICTO, escrita ANTES de medir

En la Fase 20 el banco `S6` salió **SIN VEREDICTO** y la fase se cerró igual. Eso
convirtió la puerta en un adorno: una puerta que no bloquea nada no es una puerta,
es un informe. Así que aquí queda fijado, y queda fijado antes de ver un número
para que no lo decida el número:

> **SIN VEREDICTO bloquea el cierre de la fase.** Si este banco sale con código 2,
> el informe **no puede afirmar** que el render del nivel cabe en el presupuesto.
> El remedio es repetir la medida con la máquina quieta, **no aflojar la puerta**.
> Cerrar la fase con la puerta sin arbitrar es una decisión del director, se toma
> explícitamente y se escribe en el informe como deuda, no como resultado.

## Los cuatro arreglos sobre el banco de `S6`

El panel de esta fase midió los cuatro como rotos en el banco heredado:

1. **La deriva se acota por los dos lados.** `S6` solo tiene techo
   (`deriva <= 1,10`), y con techo solo una máquina **más rápida** que la de
   referencia pasa el filtro y **regala presupuesto**: la puerta en milisegundos
   es `umbral × suelo_medido`, así que un suelo de 0,70 contra una referencia de
   0,9882 deja pasar 0,90 ms donde el presupuesto son 1,0. Aquí es
   `0,90 - deriva - 1,10`.
2. **El suelo se caracteriza en el régimen de `R6`, con la GPU dibujando.** El
   0,9882 de la colonia está medido **headless**, y este módulo declara ×3,09 de
   sensibilidad a contención: con la iGPU dibujando el mismo bloque de trabajo
   fijo cuesta otra cosa. Comparar una medida en un régimen contra un suelo de
   otro no mide el motor, mide la diferencia de régimen. Por eso `SUELO_R6_MS`
   es **propio** y se caracteriza con `--caracterizar`.
3. **`CONSULTA_MS` no se hereda.** Vale 0,3 en `S6` mientras el panel midió
   **0,73 ms** para esa misma consulta, y esa contradicción sigue esperando
   decisión del director. Este banco **no importa nada de `s28`**: heredar una
   constante que se sabe rota es propagarla, y arreglarla aquí de tapadillo sería
   tomar la decisión sin decirlo.
4. **El número de llamadas RHI lleva su puerta, y no basta.** Con K=64 son 462
   llamadas —«centenares», que cumple el ADR-0003— y **6 ms**. Un contador de
   llamadas detecta el patrón por-objeto y no detecta el coste, así que aquí van
   las dos puertas y **la que arbitra es la de tiempo**. Se publican
   milisegundos **por pasada de geometría** y **número de pasadas**, porque
   medir una sola pasada esconde el multiplicador de las cascadas.

## Qué juzga `R6`: el coste INCREMENTAL del nivel

No el coste del frame. **Lo que el nivel añade**, contra el mismo bucle sin
dibujarlo, y medido en unidades de **su propio suelo del régimen con GPU** — no
del suelo headless de la colonia, que es otro régimen.

Los dos bloqueos de la primera versión salían de no hacer esto:

- El ruido del régimen —vsync, apertura de pasadas, bucle de frames— vale
  **2,823 de dispersión con nada dibujado**. Está en los dos brazos, así que al
  restar **se cancela**; juzgar el total obligaba a que ese ruido cupiera dentro
  de una puerta, y no cabe ni puede caber.
- La dispersión límite de `s28` (1,30) está caracterizada headless, donde la
  intrínseca es 1,041. Heredarla aquí es poner la puerta **por debajo del suelo
  de ruido del régimen**. Ya no se hereda: la fiabilidad la decide un **control
  nulo** medido en la misma corrida.

### El control nulo

Cada ronda corre **tres brazos intercalados**: `vacío A`, `nivel`, `vacío B`. La
señal es `nivel - vacío A`; el **nulo** es `vacío B - vacío A`, que mide cero por
construcción. Si el nulo no es pequeño al lado de la señal, la corrida no
distingue nada y no hay veredicto — y eso lo dice la corrida, no una constante
traída de otra fase.

## Qué se mide, exactamente

El coste **de CPU** de emitir el nivel: `extract` más `PASADAS_DE_GEOMETRIA`
pases de geometría, cada uno con su pipeline, su grupo de enlace y sus K draws
por rango. Es lo que la escena y las cuatro cascadas le cuestan al hilo
principal.

No se mide el tiempo de GPU: el presupuesto del §4 es de CPU de Python. Pero la
GPU **está dibujando** mientras se mide —el frame se envía de verdad— porque ése
es el régimen de `R6`, y es también la razón del arreglo 2.
"""

import json
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from engine.assets.formats import MeshAsset
from engine.platform import Window, WindowConfig
from engine.render import LevelFeature, MaterialTable, RenderDestination
from engine.render.pbr import PbrParams
from engine.rhi import (
    ColorAttachment,
    DepthAttachment,
    LoadOp,
    TextureFormat,
    TextureUsage,
    create_graphics_context,
)

RAIZ = Path(__file__).resolve().parent.parent

# --- el suelo de trabajo fijo ----------------------------------------------
#: El **mismo bloque declarado** que la colonia y `s28`: `96 × 2 × 30.000` flops.
#: La unidad se comparte aunque el valor de referencia no, que es justo lo que
#: permite comparar dos regímenes en vez de confundirlos.
SUELO_ITERACIONES = 96
SUELO_MUESTRA = 30_000
SUELO_FLOPS = 5_760_000
SUELO_DTYPE = np.float32

assert SUELO_ITERACIONES * 2 * SUELO_MUESTRA == SUELO_FLOPS

#: **El suelo de `R6`, caracterizado con la GPU dibujando.** `None` mientras no
#: se haya caracterizado: en ese estado el banco corre pero **no arbitra**, que
#: es lo correcto — un suelo sin caracterizar no es una referencia, es un número.
#:
#: Se obtiene con `python benchmarks/r6_presupuesto_nivel.py --caracterizar`.
#: Caracterizado el 2026-08-25 sobre 57 rondas con el control nulo en verde
#: (7,4 % de la senal). **Estado termico no controlado, portatil pasivo**: la
#: banda de deriva comprueba coherencia contra ESTE estado, no contra una
#: maquina fria. Vale 2,03x el suelo headless de la colonia (0,9882), que es
#: lo que costaba de esperar con el x3,09 de sensibilidad a contencion.
SUELO_R6_MS: float | None = 2.0025

#: Deriva admitida entre el suelo medido y el de referencia, **por los dos
#: lados**. Ver el arreglo 1 de la cabecera: con techo solo, una máquina rápida
#: regala presupuesto sin que nadie lo diga.
DERIVA_MINIMA = 0.90
DERIVA_MAXIMA = 1.10

#: Dispersión admitida, **caracterizada en el régimen de `R6`** y no heredada.
#:
#: El 1,30 de `s28` sale de una dispersión intrínseca de **1,041** medida
#: headless. Aquí no vale, y está medido: con el control `--solo-suelo` —el mismo
#: bucle de frames, con las cinco pasadas abiertas y **sin dibujar el nivel**— el
#: bloque de trabajo fijo dispersa **2,823**. O sea que 1,30 queda **por debajo
#: del suelo de ruido del propio régimen** y la puerta no puede arbitrar jamás:
#: es el defecto de «poner la puerta en el suelo de ruido», cometido aquí mismo y
#: cazado por el control, no por el razonamiento.
#:
#: **Retirada.** La sustituye el control nulo: ver la cabecera. Una dispersión
#: absoluta no puede decidir si una corrida arbitra en un régimen cuyo ruido
#: propio la supera por construcción; lo que sí puede es un brazo que mida cero.
#:
#: Fracción de la señal que el nulo puede llegar a valer sin invalidar la
#: corrida. **0,10 no está elegido para que pase**: es el punto donde el nulo
#: deja de poder explicar la señal por sí solo, con un orden de magnitud de
#: margen. Se publica siempre, con su dispersión, y quien lea juzga.
NULO_MAXIMO_SOBRE_SENAL = 0.10

# --- lo que el diseño declara en su §2 --------------------------------------
#: Donde el camino viejo cruza el presupuesto (1,421 ms de 1,5). El banco mide
#: ahí a propósito: es el punto en el que la decisión importaba.
SUBMALLAS_DEL_BANCO = 16

#: **Emisiones** de geometría: la escena más las cuatro cascadas.
#: `draw_geometry` se llama una vez por cascada, así que medir una sola esconde
#: un multiplicador de cinco.
PASADAS_DE_GEOMETRIA = 5

#: **Pasadas de render abiertas: DOS, no cinco.** La distinción no es cosmética y
#: la primera versión de este banco la tuvo mal.
#:
#: `ShadowMapFeature.render` abre **una** pasada y recorre las cuatro cascadas
#: dentro, con `set_scissor_rect` por cascada sobre el atlas. Así que el motor
#: abre la de escena y la de sombras, y emite geometría cinco veces.
#:
#: Importa porque abrir una pasada cuesta **113 µs** —medido, y el perfil lo
#: sitúa dentro de `begin_render_pass` de wgpu-py construyendo structs de cffi,
#: no en código nuestro— contra **2,5 µs** que cuesta un draw. Modelar cinco
#: pasadas donde hay dos **inventa 0,34 ms**, que sobre un presupuesto de 1,5 es
#: el 23 %: el banco daba ROJO por su propia forma, no por el motor.
PASES_ABIERTOS = 2

#: Constitución §4. **No se rederiva ni se afloja aquí.**
RENDER_CPU_MS = 1.5

#: Triángulos del nivel del banco. Es el tamaño con el que el panel midió los
#: 253,10 µs contra 35,05 del camino nuevo.
TRIANGULOS_DEL_NIVEL = 131_072

#: Puerta de llamadas nativas. Sale de la **estructura**, no de una medida: por
#: pasada van pipeline, grupo de enlace, tres streams de vértice, el índice y K
#: draws. El margen de ×1,5 cubre la instrumentación de la propia RHI, que su
#: docstring declara variable en ±4 por frame.
#:
#: **No arbitra sola.** Un contador de llamadas detecta el patrón por-objeto y no
#: detecta el coste: con K=64 son 462 llamadas, que «cumple centenares» del
#: ADR-0003, y son 6 ms.
LLAMADAS_POR_PASADA = 6 + SUBMALLAS_DEL_BANCO
LLAMADAS_MAXIMAS = int(PASADAS_DE_GEOMETRIA * LLAMADAS_POR_PASADA * 1.5)

#: El presupuesto del §4 **en unidades del suelo del regimen**, que es la forma
#: que la Constitucion §4.2 admite para una puerta de tiempo.
UMBRAL_EN_SUELOS = RENDER_CPU_MS / SUELO_R6_MS if SUELO_R6_MS else 0.0

#: Lo que N1 exige a todo banco que publica veredicto: **declarar sus puertas**.
#:
#: Son DOS, y antes fueron tres. La tercera era el absoluto en milisegundos, y
#: declararlo aparte lo dejaba siendo justo lo que N1 persigue: un tiempo
#: comparado contra una constante sin denominador. La salida no fue apuntarlo en
#: `ABSOLUTOS_HEREDADOS` -ese registro esta congelado a las cuatro de la Fase 15,
#: y su test dice literalmente que una puerta nueva por absoluto **se arregla, no
#: se apunta**- sino **colapsar los dos brazos en uno**.
#:
#: La conjuncion `delta_ms <= 1,5` Y `delta/suelo <= 1,5/referencia` es
#: identica a un solo cociente contra `min(1,5/referencia, 1,5/suelo_medido)`. El
#: segundo termino es el techo que impide que un suelo lento regale presupuesto
#: -- expresado como cociente, o sea con denominador. Mismo veredicto, una
#: puerta, y nada escondido: `publicar()` imprime cual de los dos terminos manda.
PUERTAS = {
    "incremental_sobre_el_suelo": {
        "magnitud": "tiempo",
        "denominador": (
            "el suelo fijo de 5.760.000 flops medido EN EL REGIMEN -con la GPU "
            "dibujando- y pareado por ronda con la medida"
        ),
        "umbral": UMBRAL_EN_SUELOS,
        "constante": "UMBRAL_EN_SUELOS",
    },
    "llamadas_nativas": {
        "magnitud": "conteo",
        "denominador": None,
        "umbral": LLAMADAS_MAXIMAS,
        "constante": "LLAMADAS_MAXIMAS",
    },
}

TAM = int(os.environ.get("R6_TAM", "512"))


def _bloque_de_suelo(a, b) -> float:
    """El trabajo fijo. Idéntico al de la colonia y al de `s28`, a propósito."""
    inicio = time.perf_counter_ns()
    for _ in range(SUELO_ITERACIONES):
        np.multiply(a, SUELO_DTYPE(1.000001), out=b)
        np.add(b, SUELO_DTYPE(1.0), out=a)
    return (time.perf_counter_ns() - inicio) / 1e6


def _nivel(submallas: int = SUBMALLAS_DEL_BANCO, triangulos: int = TRIANGULOS_DEL_NIVEL):
    """Un nivel sintético de `triangulos` triángulos repartido en `submallas`.

    Sintético y no importado a propósito: `R6` mide **la emisión de dibujo**, y
    meter el importador dentro haría que un `.glb` lento moviera el número sin
    que el subsistema hubiera cambiado.
    """
    quads = triangulos // 2
    por_submalla = quads // submallas
    lado = int(np.ceil(np.sqrt(quads)))

    ix = np.arange(quads) % lado
    iz = np.arange(quads) // lado
    esquinas = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)

    vertices = np.zeros((quads * 4, 8), dtype=np.float32)
    vertices[:, 0] = (ix[:, None] + esquinas[None, :, 0]).reshape(-1)
    vertices[:, 2] = (iz[:, None] + esquinas[None, :, 1]).reshape(-1)
    vertices[:, 4] = 1.0  # normal +Y
    vertices[:, 6:8] = np.tile(esquinas, (quads, 1))

    base = (np.arange(quads) * 4)[:, None]
    caras = base + np.array([0, 1, 2, 0, 2, 3], dtype=np.int64)[None, :]
    indices = caras.reshape(-1).astype(np.uint32)

    submeshes = []
    for k in range(submallas):
        primero = k * por_submalla * 6
        cuantos = por_submalla * 6
        if k == submallas - 1:
            cuantos = len(indices) - primero
        submeshes.append((primero, cuantos, k))
    return MeshAsset(vertices=vertices, indices=indices, submeshes=tuple(submeshes))


def _resumen(valores: list[float]) -> dict:
    valores = sorted(valores)
    n = len(valores)
    return {
        "p50": statistics.median(valores),
        "p10": valores[max(0, int(n * 0.10) - 1)],
        "p90": valores[min(n - 1, int(n * 0.90))],
        "n": n,
    }


def medir(rondas: int = 41) -> dict:
    """Mide, pareado y en el mismo proceso, el suelo y la emisión del nivel."""
    mesh = _nivel()
    suelos: list[float] = []
    encodes: list[float] = []
    vacios: list[float] = []
    deltas: list[float] = []
    nulos: list[float] = []
    en_suelos: list[float] = []
    llamadas: list[int] = []
    draws: list[int] = []
    pases: list[int] = []
    escrituras: list[int] = []
    bytes_por_frame: list[int] = []
    a = np.ones(SUELO_MUESTRA, dtype=SUELO_DTYPE)
    b = np.empty_like(a)

    with (
        Window(WindowConfig(title="r6-nivel", width=TAM, height=TAM)) as ventana,
        create_graphics_context(ventana) as gfx,
    ):
        color = gfx.create_texture(
            width=TAM,
            height=TAM,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
            label="r6-color",
        )
        depth = gfx.create_texture(
            width=TAM,
            height=TAM,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="r6-depth",
        )
        tabla = MaterialTable(gfx)
        slots = []
        for k in range(SUBMALLAS_DEL_BANCO):
            slot = tabla.add()
            tabla.set_base_color(slot, (0.2 + 0.05 * k, 0.4, 0.8 - 0.04 * k, 1.0))
            tabla.set_pbr(slot, PbrParams(metallic=0.0, roughness=0.8))
            slots.append(slot)
        tabla.sync()

        feature = LevelFeature(gfx, mesh, tabla, tuple(slots))
        feature.build(None, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
        # Una cámara que deja el nivel delante. No importa que se vea bonito:
        # importa que la GPU tenga trabajo, que es el régimen del arreglo 2.
        vista = np.eye(4, dtype=np.float32)
        vista[0, 0] = vista[1, 1] = 0.004
        vista[3, 2] = 0.5
        feature.set_camera(vista)

        def _un_frame(dibujar: bool) -> tuple[float, object]:
            """Un frame con la forma real del motor. Devuelve (ms de CPU, stats).

            `dibujar=False` es el brazo vacío: **mismo bucle, mismas dos pasadas
            abiertas, misma espera de presentación**, sin emitir el nivel. Todo
            lo que no es el nivel está en los dos brazos y se cancela al restar.
            """
            frame = gfx.begin_frame()
            if frame is None:
                return -1.0, None
            inicio = time.perf_counter_ns()
            if dibujar:
                feature.extract(frame)
            rp = frame.render_pass(
                colors=(ColorAttachment(target=color, load=LoadOp.CLEAR),),
                depth=DepthAttachment(texture=depth, load=LoadOp.CLEAR),
                label="r6-escena",
            )
            if dibujar:
                feature.render(rp)
            rp.end()
            # **La forma real del motor: dos pasadas, cinco emisiones.** El pase
            # de sombras abre UNA y recorre las cuatro cascadas dentro con su
            # scissor, como hace `ShadowMapFeature.render`.
            rp = frame.render_pass(
                colors=(ColorAttachment(target=color, load=LoadOp.LOAD),),
                depth=DepthAttachment(texture=depth, load=LoadOp.LOAD),
                label="r6-sombras",
            )
            if dibujar:
                lado = TAM // 2
                for c in range(PASADAS_DE_GEOMETRIA - 1):
                    rp.set_scissor_rect((c % 2) * lado, (c // 2) * lado, lado, lado)
                    feature.render(rp)
            rp.end()
            ms = (time.perf_counter_ns() - inicio) / 1e6
            return ms, frame.finish()

        for ronda in range(rondas):
            # **Tres brazos, y su posición ROTA cada ronda.**
            #
            # Con el orden fijo `vacío A, nivel, vacío B` el control nulo salió
            # **-0,1265 ms, el 28,2 % de la señal**: el brazo que va tercero es
            # sistemáticamente más rápido que el que va primero. O sea que la
            # posición dentro de la ronda sesga, y con orden fijo ese sesgo entra
            # entero en la señal.
            #
            # Rotando en tres, cada brazo ocupa cada posición un tercio de las
            # veces y el efecto de posición se cancela en las medianas. El nulo
            # sigue publicándose: es lo que dice si ha quedado cancelado o no.
            orden = [(False, 0), (True, 1), (False, 2)]
            giro = ronda % 3
            orden = orden[giro:] + orden[:giro]

            medidas: dict[int, float] = {}
            stats = None
            suelo = -1.0
            for dibujar, quien in orden:
                ms, st = _un_frame(dibujar)
                medidas[quien] = ms
                if dibujar:
                    stats = st
                    # El suelo va pegado al brazo del nivel, que es contra quien
                    # se normaliza. Pegarlo a otro sitio mediría otro instante.
                    suelo = _bloque_de_suelo(a, b)
            vacio_a, con_nivel, vacio_b = medidas[0], medidas[1], medidas[2]

            if ronda < 3 or stats is None or min(vacio_a, con_nivel, vacio_b) < 0:
                continue  # las tres primeras calientan y completan un giro
            suelos.append(suelo)
            encodes.append(con_nivel)
            vacios.append(vacio_a)
            deltas.append(con_nivel - vacio_a)
            nulos.append(vacio_b - vacio_a)
            en_suelos.append((con_nivel - vacio_a) / max(suelo, 1e-9))
            llamadas.append(int(stats.calls))
            draws.append(int(stats.draws))
            pases.append(int(stats.passes))
            escrituras.append(int(stats.buffer_writes))
            bytes_por_frame.append(int(stats.bytes_written))

        feature.close()
        tabla.close()

    return {
        "rondas": len(encodes),
        "triangulos": mesh.triangle_count,
        "submallas": len(mesh.submeshes),
        "suelo": suelos,
        "encode": encodes,
        "vacio": vacios,
        "delta": deltas,
        "nulo": nulos,
        "en_suelos": en_suelos,
        "llamadas": llamadas,
        "draws": draws,
        "pases": pases,
        "escrituras": escrituras,
        "bytes": bytes_por_frame,
    }


def publicar(datos: dict, *, caracterizar: bool = False) -> int:
    suelo = _resumen(datos["suelo"])
    encode = _resumen(datos["encode"])
    vacio = _resumen(datos["vacio"])
    delta = _resumen(datos["delta"])
    nulo = _resumen(datos["nulo"])
    en_suelos = _resumen(datos["en_suelos"])

    llamadas = int(statistics.median(datos["llamadas"]))
    draws = int(statistics.median(datos["draws"]))
    pases = int(statistics.median(datos["pases"]))
    escrituras = int(statistics.median(datos["escrituras"]))
    bytes_frame = int(statistics.median(datos["bytes"]))
    ms_por_emision = delta["p50"] / PASADAS_DE_GEOMETRIA

    print(f"{chr(10)}R6 — coste incremental del nivel · {datos['rondas']} rondas")
    print(
        f"  nivel: {datos['triangulos']} triángulos en {datos['submallas']} submallas · "
        f"{PASADAS_DE_GEOMETRIA} emisiones en {pases} pasadas abiertas"
    )
    print(
        f"  suelo del RÉGIMEN ({SUELO_FLOPS} flops, con la GPU dibujando): "
        f"p50 {suelo['p50']:.4f} ms"
    )
    print(f"  brazo vacío (mismo bucle, sin nivel):  p50 {vacio['p50']:.4f} ms")
    print(f"  brazo con nivel:                       p50 {encode['p50']:.4f} ms")
    print(
        f"  **incremental = con - vacío: p50 {delta['p50']:.4f} ms** "
        f"[{delta['p10']:.4f}..{delta['p90']:.4f}]"
    )
    print(
        f"  en unidades del suelo del régimen (pareado por ronda): "
        f"p50 {en_suelos['p50']:.4f} [{en_suelos['p10']:.4f}..{en_suelos['p90']:.4f}]"
    )
    print(f"  {ms_por_emision:.4f} ms por emisión de geometría × {PASADAS_DE_GEOMETRIA}")
    print(
        f"  llamadas nativas {llamadas} (puerta {LLAMADAS_MAXIMAS}) · draws {draws} · "
        f"write_buffer {escrituras} · {bytes_frame} B por frame"
    )
    print("  estado térmico: no controlado, portátil pasivo")

    # --- el control nulo decide si la corrida arbitra ----------------------
    fraccion = abs(nulo["p50"]) / max(abs(delta["p50"]), 1e-9)
    nulo_ok = fraccion <= NULO_MAXIMO_SOBRE_SENAL
    print(
        f"{chr(10)}  CONTROL NULO (vacío B - vacío A, mide cero): "
        f"p50 {nulo['p50']:+.4f} ms [{nulo['p10']:+.4f}..{nulo['p90']:+.4f}]"
    )
    print(
        f"    el nulo vale el {fraccion * 100:.1f} % de la señal "
        f"(límite {NULO_MAXIMO_SOBRE_SENAL * 100:.0f} %) "
        f"{'OK' if nulo_ok else '<- la corrida NO distingue'}"
    )

    if caracterizar:
        print(
            f"{chr(10)}R6 CARACTERIZACIÓN: escribe en el módulo{chr(10)}"
            f"    SUELO_R6_MS = {suelo['p50']:.4f}"
        )
        return 0 if nulo_ok else 2

    if SUELO_R6_MS is None:
        print(
            f"{chr(10)}R6 SIN VEREDICTO: `SUELO_R6_MS` está sin caracterizar. "
            f"Corre --caracterizar y escribe el valor."
        )
        return 2

    deriva = suelo["p50"] / SUELO_R6_MS
    deriva_ok = DERIVA_MINIMA <= deriva <= DERIVA_MAXIMA
    arbitrable = nulo_ok and deriva_ok
    umbral_en_suelos = RENDER_CPU_MS / SUELO_R6_MS

    print(
        f"  deriva del suelo {deriva:.4f} "
        f"(banda {DERIVA_MINIMA:.2f}..{DERIVA_MAXIMA:.2f}, referencia {SUELO_R6_MS:.4f} ms)"
    )

    # Conjunción. El cociente es la magnitud robusta —pareado por ronda, así que
    # la deriva térmica se cancela— y el absoluto es el techo que impide que un
    # suelo lento regale presupuesto: la puerta en ms es `umbral × suelo_medido`.
    # El techo, en unidades del suelo MEDIDO: es el termino que impide que un
    # suelo lento regale presupuesto, y expresado asi tiene denominador.
    techo_medido = RENDER_CPU_MS / max(suelo["p50"], 1e-9)
    umbral_efectivo = min(umbral_en_suelos, techo_medido)
    manda = "la referencia" if umbral_en_suelos <= techo_medido else "el suelo medido"
    pasa_cociente = en_suelos["p50"] <= umbral_efectivo
    pasa_llamadas = llamadas <= LLAMADAS_MAXIMAS
    ok = pasa_cociente and pasa_llamadas

    print(f"{chr(10)}  puertas - las dos, sobre el INCREMENTAL:")
    print(
        f"    {'OK  ' if pasa_cociente else 'ROJO'} cociente sobre el suelo   "
        f"{en_suelos['p50']:.4f} / {umbral_efectivo:.4f}   (manda {manda}: "
        f"referencia {umbral_en_suelos:.4f} - suelo medido {techo_medido:.4f})"
    )
    print(f"         equivale a {delta['p50']:.4f} ms de {RENDER_CPU_MS:.2f} del -4")
    print(
        f"    {'OK  ' if pasa_llamadas else 'ROJO'} llamadas nativas          "
        f"{llamadas} / {LLAMADAS_MAXIMAS}  (necesaria, NO suficiente)"
    )

    salida = RAIZ / "docs" / "fase21-r6.json"
    salida.write_text(
        json.dumps(
            {
                "rondas": datos["rondas"],
                "triangulos": datos["triangulos"],
                "submallas": datos["submallas"],
                "emisiones_de_geometria": PASADAS_DE_GEOMETRIA,
                "pasadas_abiertas": pases,
                "suelo_del_regimen": suelo,
                "suelo_referencia_ms": SUELO_R6_MS,
                "deriva_del_suelo": deriva,
                "brazo_vacio": vacio,
                "brazo_con_nivel": encode,
                "incremental_ms": delta,
                "incremental_en_suelos": en_suelos,
                "control_nulo_ms": nulo,
                "nulo_sobre_senal": fraccion,
                "arbitrable": arbitrable,
                "ms_por_emision": ms_por_emision,
                "llamadas_nativas": llamadas,
                "llamadas_puerta": LLAMADAS_MAXIMAS,
                "draws": draws,
                "write_buffer_por_frame": escrituras,
                "bytes_por_frame": bytes_frame,
                "umbral_en_suelos": umbral_en_suelos,
                "absoluto_ms": RENDER_CPU_MS,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{chr(10)}  JSON en {salida.relative_to(RAIZ)}")

    if not arbitrable:
        motivo = []
        if not nulo_ok:
            motivo.append(f"el nulo vale el {fraccion * 100:.1f} % de la señal")
        if not deriva_ok:
            motivo.append(f"deriva {deriva:.4f} fuera de la banda")
        print(
            f"{chr(10)}R6 SIN VEREDICTO: {' · '.join(motivo)}."
            f"{chr(10)}  **Esto BLOQUEA el cierre de la fase** (ver la cabecera del "
            f"módulo). Repite con la máquina quieta; no aflojes la puerta."
        )
        return 2
    if not ok:
        print(f"{chr(10)}R6 NO SUPERADO.")
        return 1
    print(f"{chr(10)}R6 superado: el coste incremental del nivel cabe en el presupuesto.")
    return 0


def main() -> int:
    caracterizar = "--caracterizar" in sys.argv
    resto = [a for a in sys.argv[1:] if not a.startswith("--")]
    rondas = int(resto[0]) if resto else 41
    return publicar(medir(rondas), caracterizar=caracterizar)


if __name__ == "__main__":
    raise SystemExit(main())
