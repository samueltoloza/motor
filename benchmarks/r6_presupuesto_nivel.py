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

1. **La deriva del suelo, y su historia completa.** `S6` solo tiene techo
   (`deriva <= 1,10`), y con techo solo una máquina **más rápida** regala
   presupuesto. Aquí entró una banda por los dos lados (0,90–1,10)… y **acabó
   retirada**: medida en frío, con las puertas en verde, la corrida salió SIN
   VEREDICTO por deriva 1,1653, porque bajo GPU sostenida esta máquina se
   calienta de forma monótona y una referencia tomada antes deriva hacia arriba
   siempre. Hoy la corrida juzga contra **su propio suelo**. Ver `PUERTAS` y el
   bloque que sustituye a `SUELO_R6_MS`.
2. **El suelo se mide en el régimen de `R6`, con la GPU dibujando.** El 0,9882
   de la colonia está medido **headless**, y este módulo declara ×3,09 de
   sensibilidad a contención: con la iGPU dibujando, el mismo bloque de trabajo
   fijo cuesta otra cosa. Comparar una medida de un régimen contra un suelo de
   otro no mide el motor, mide la diferencia de régimen. El suelo sale de las
   mismas rondas que la medida y pareado con ellas.
3. **`CONSULTA_MS` no se hereda.** Valía 0,3 en `S6` mientras el panel había
   medido **0,73 ms** para esa misma consulta. La dirección **retiró el 0,3 el
   2026-08-25** y `s28` usa hoy el 0,73 medido. Este banco sigue **sin importar
   nada de `s28`**, y la razón no cambia con la constante arreglada: heredar un
   número caracterizado en otro régimen es propagar el error de régimen, no
   ahorrarse una medida.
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
  de ruido del régimen**. No se hereda.

### Qué decide si una corrida arbitra: el IC95 de su propia señal

Cada ronda corre **tres brazos intercalados** —`vacío A`, `nivel`, `vacío B`—
con su **posición rotada** cada tres rondas, y un bloque de suelo detrás de cada
brazo. La señal es `nivel - vacío A`, normalizada por la mediana de los tres
suelos de esa ronda.

Que la corrida arbitre lo decide **el IC95 de la señal**, remuestreando las
rondas completas. La versión anterior lo decidía un control nulo
—`vacío B - vacío A`, que mide cero por construcción— y la revisión adversarial
midió que **no ordena las corridas por precisión**: una corrida pasaba el nulo al
3,0 % con un IC95 del 55 %, y otra lo fallaba al 30,2 % con el mejor IC95 de
todas. El nulo se sigue publicando como **diagnóstico** del sesgo de posición,
que es otra pregunta y también importa.

### Lo que esta versión arregla, y por qué hizo falta

La revisión adversarial encontró que el instrumento no era correcto, contra lo
que su commit afirmaba. Los cuatro que se arreglan aquí:

1. **La puerta declarada no participaba en el veredicto**: `PUERTAS` decía
   `UMBRAL_EN_SUELOS` y `publicar()` lo recalculaba a mano. El test de N1 que
   existe para impedir declaraciones decorativas no lo veía, porque comparaba la
   constante consigo misma. Ahora se lee de `PUERTAS`.
2. **El absoluto del §4 se retiró con una identidad falsa.** Ver `PUERTAS`.
3. **El denominador se medía en el instante más caro** —justo tras el `finish()`
   del frame del nivel—, inflado ×1,30 y siempre a favor de aprobar. Ahora hay un
   bloque de suelo por brazo y se toma la mediana.
4. **`PASES_ABIERTOS` era constante muerta.** Ahora el veredicto la comprueba.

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

#: **No hay suelo de referencia guardado, y no lo hay a proposito.**
#:
#: Hubo uno -`SUELO_R6_MS`- con una banda de deriva de 0,90 a 1,10, y el
#: protocolo era de dos corridas: una caracterizaba y otra juzgaba. Medido en
#: frio, con el instrumento ya arreglado y las tres puertas en verde, la corrida
#: salio **SIN VEREDICTO por deriva 1,1653**: la referencia se tomo a 1,4558 ms
#: al principio de la caracterizacion y el veredicto midio ~1,70 diez minutos
#: despues.
#:
#: No era mala suerte. Bajo trabajo sostenido de GPU esta maquina **se calienta
#: de forma monotona**, asi que una referencia tomada en el momento mas frio y un
#: veredicto tomado despues derivan hacia arriba SIEMPRE. El protocolo de dos
#: corridas pedia una estabilidad que la plataforma no tiene, y ninguna
#: recaracterizacion lo arregla: es una carrera contra el calentamiento.
#:
#: Asi que la corrida **caracteriza y juzga con su propio suelo**, medido en sus
#: mismas rondas y pareado con la medida. La decision es del director, tomada
#: despues de ver el numero y sabiendolo.
#:
#: ## Lo que se pierde al retirar la banda, dicho
#:
#: La banda detectaba «esta maquina no es la que calibro los umbrales». Sin
#: referencia esa pregunta no existe, pero tampoco existe su proteccion:
#:
#: - Un escalado UNIFORME esta cubierto. Si motor y suelo se ralentizan por igual,
#:   el cociente no cambia y el umbral `1,5 / suelo_medido` se ESTRECHA, o sea que
#:   la puerta se vuelve mas estricta en una maquina lenta. Es la direccion buena.
#: - Lo que **no** se cubre es un escalado DESIGUAL: si la contencion de GPU
#:   afecta a la emision del nivel mas que a los flops de numpy, el cociente sube
#:   sin que el suelo lo compense y el banco lo lee como coste del motor. Queda
#:   declarado; el sintoma seria un cociente que empeora con la maquina caliente,
#:   y por eso el suelo medido se publica siempre al lado del veredicto.
#:
#: Y lo que la banda hacia de verdad -decir si la corrida vale- lo hace mejor
#: `ANCHURA_IC95_MAXIMA`: una maquina que se atraganta ensancha el intervalo y la
#: corrida no arbitra, sin necesidad de compararse con otro dia.

#: Referencia del control nulo, que hoy es **diagnóstico y no puerta**.
#:
#: Se conserva el número para poder decir si el sesgo de posición quedó
#: cancelado: por debajo del 10 % lo está, y por encima la rotación no está
#: bastando. Lo que decide si la corrida arbitra es `ANCHURA_IC95_MAXIMA`.
NULO_MAXIMO_SOBRE_SENAL = 0.10

#: Anchura máxima del IC95 de la señal, como fracción de la señal. **Es lo que
#: decide si la corrida arbitra**, en lugar del control nulo.
#:
#: El nulo no ordenaba las corridas por precisión, y está medido: `crudo1` lo
#: pasaba al 3,0 % con un IC95 del **55 %**, y `suelo3` lo fallaba al 30,2 % con
#: el mejor IC95 de las cinco (**51 %**). Peor: la propia fracción del nulo venía
#: con IC95 [0,2..16,7] %, que se come una puerta puesta en el 10 %.
#:
#: Lo que el nulo intentaba aproximar —«¿se conoce la señal con precisión
#: suficiente?»— se mide directamente remuestreando las rondas.
#:
#: **0,40 no está elegido para que pase.** Es el punto en el que el estimador
#: puntual y los extremos del intervalo caen del mismo lado de una puerta con el
#: margen que este banco tiene: con la señal a ~0,25 suelos y la puerta a ~0,75,
#: un IC95 del 40 % deja el extremo alto en 0,30, muy por debajo. Las corridas
#: medidas por la revisión daban 51-78 %, así que **ninguna de ellas pasaría**, y
#: eso es exactamente lo que se le pide: que diga que no cuando no sabe.
ANCHURA_IC95_MAXIMA = 0.40

#: Semilla del remuestreo. Fija para que dos lecturas del mismo JSON den el mismo
#: intervalo: un veredicto que cambie al recalcularlo no es un veredicto.
SEMILLA_BOOTSTRAP = 20260825

#: Cómo se llaman los tres brazos, en el orden en que la ronda los mide.
NOMBRES_BRAZO = ("vacío A", "nivel", "vacío B")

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


#: Lo que N1 exige a todo banco que publica veredicto: **declarar sus puertas**.
#:
#: ## El absoluto del §4 está RETIRADO, y aquí se dice por qué
#:
#: La versión anterior afirmaba que la conjunción `delta_ms <= 1,5` **Y**
#: `delta/suelo <= 1,5/referencia` era *idéntica* a un solo cociente contra
#: `min(1,5/referencia, 1,5/suelo_medido)`, y con esa «identidad» justificaba no
#: apuntar el absoluto en `ABSOLUTOS_HEREDADOS`.
#:
#: **La identidad es falsa.** El segundo término compara
#: `mediana(d-/s-) × mediana(s-)` contra 1,5; el absoluto comparaba
#: `mediana(d-)`. Mediana de cocientes - cociente de medianas. Contraejemplo
#: aritmético ejecutado, con `d=[5,2,3]` y `s=[10,1,1]`: el absoluto da **3,0** y
#: el término nuevo **2,0**, o sea **un 33 % más laxo**. Sobre los datos reales
#: del banco la desviación llegó a ±46 % y en una corrida la probabilidad de ser
#: más laxo era del **57 %**.
#:
#: O sea que retiré una puerta del §4 apelando a una equivalencia que no se
#: sostiene: el mismo indulto de autoservicio que aquel registro existe para
#: impedir, entrando por otra puerta. Se retira **explícitamente**, no por
#: derivación:
#:
#: - un absoluto en milisegundos es lo que N1 prohíbe, y con razón: en una
#:   máquina que deriva ×2,44 en una sesión mide la máquina;
#: - lo que el absoluto protegía —que un suelo lento regale presupuesto— lo cubre
#:   el segundo cociente, contra el suelo **medido en esta corrida**;
#: - y `delta` en milisegundos se sigue **publicando como informativo**, con esa
#:   palabra, para que nadie lo lea como veredicto.
#:
#: Las dos puertas de tiempo son cocientes y las dos llevan denominador.
PUERTAS = {
    "incremental_sobre_el_suelo_medido": {
        "magnitud": "tiempo",
        "denominador": (
            "el suelo fijo de 5.760.000 flops medido EN ESTA MISMA CORRIDA, con "
            "la GPU dibujando y pareado ronda a ronda con la medida"
        ),
        # El umbral depende de la corrida, asi que la constante declarada es el
        # presupuesto del §4 y `publicar()` lo divide por el suelo medido.
        #
        # **No es el absoluto disfrazado**, y conviene no repetir el error de la
        # version anterior: `mediana(d/s) <= 1,5/mediana(s)` NO es
        # `mediana(d) <= 1,5`, porque mediana de cocientes no es cociente de
        # medianas. Es el presupuesto expresado en unidades del suelo de esta
        # corrida, que es una puerta legitima con denominador -- y se dice asi en
        # vez de reclamar una equivalencia que no existe.
        "umbral": RENDER_CPU_MS,
        "constante": "RENDER_CPU_MS",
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


def _ic95_bootstrap(valores: list[float], muestras: int = 4000) -> tuple[float, float]:
    """IC95 de la **mediana**, remuestreando las rondas completas.

    Remuestrea rondas y no valores sueltos porque la ronda es la unidad pareada:
    dentro de ella, el suelo y los dos brazos comparten estado térmico. Romper
    ese emparejamiento daría un intervalo más estrecho de lo que la medida
    justifica, que es el error contrario al que este banco quiere evitar.
    """
    if len(valores) < 4:
        return (float("-inf"), float("inf"))
    rng = np.random.default_rng(SEMILLA_BOOTSTRAP)
    datos = np.asarray(valores, dtype=np.float64)
    idx = rng.integers(0, len(datos), size=(muestras, len(datos)))
    medianas = np.median(datos[idx], axis=1)
    return (float(np.percentile(medianas, 2.5)), float(np.percentile(medianas, 97.5)))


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
    #: El giro de cada ronda y los tres suelos de esa ronda. Se guardan para
    #: poder publicar el efecto de posicion en vez de suponer que se cancela.
    giros: list[int] = []
    suelo_por_brazo: list[list[float]] = []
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
            # **Un bloque de suelo detrás de CADA brazo, y se toma la mediana.**
            #
            # Antes iba solo detrás del brazo del nivel, «pegado a quien se
            # normaliza». Medido: ese instante es el que sigue al `finish()` del
            # frame más pesado de la ronda, con la GPU procesando 80 draws, y el
            # denominador salía inflado **×1,30 [1,073..1,478]** — siempre en
            # dirección de aprobar, porque un denominador grande hace pequeño al
            # cociente.
            #
            # Con uno por brazo, la mediana de los tres cae en un instante
            # representativo de la ronda en vez de en el más caro de ella.
            tres_suelos: list[float] = []
            for dibujar, quien in orden:
                ms, st = _un_frame(dibujar)
                medidas[quien] = ms
                if dibujar:
                    stats = st
                tres_suelos.append(_bloque_de_suelo(a, b))
            suelo = statistics.median(tres_suelos)
            vacio_a, con_nivel, vacio_b = medidas[0], medidas[1], medidas[2]

            if ronda < 3 or stats is None or min(vacio_a, con_nivel, vacio_b) < 0:
                continue  # las tres primeras calientan y completan un giro
            giros.append(giro)
            suelo_por_brazo.append(tres_suelos)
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
        "giro": giros,
        "suelo_por_brazo": suelo_por_brazo,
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


def publicar(datos: dict) -> int:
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

    # Mediana POR GIRO. El docstring de la rotación decía que el efecto de
    # posición «se cancela en las medianas», y no es cierto: cancela en la
    # media. `delta` es una mezcla de tres subpoblaciones, una por giro, cada una
    # con su desplazamiento, y la mediana de la mezcla no es el centro de nada.
    # Medido por la revisión: los tres giros diferían hasta un 121 % de la señal.
    # Publicarlo es lo que permite ver si la rotación está bastando.
    por_giro: dict[int, float] = {}
    for g in sorted(set(datos["giro"])):
        v = [x for x, gg in zip(datos["en_suelos"], datos["giro"], strict=True) if gg == g]
        if v:
            por_giro[g] = statistics.median(v)
    dispersion_giros = (
        (max(por_giro.values()) - min(por_giro.values())) / max(abs(en_suelos["p50"]), 1e-12)
        if len(por_giro) > 1
        else 0.0
    )
    # Y el suelo medido detrás de cada brazo, para ver si el sesgo de posición del
    # DENOMINADOR sigue ahí.
    suelo_brazos = [
        statistics.median([fila[i] for fila in datos["suelo_por_brazo"]]) for i in range(3)
    ]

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

    # --- ¿arbitra esta corrida? El IC95 de la PROPIA señal ------------------
    #
    # Antes lo decidía el control nulo, y la revisión adversarial midió que **no
    # ordena las corridas por precisión**: `crudo1` pasaba el nulo al 3,0 % con
    # un IC95 del 55 %, y `suelo3` lo fallaba al 30,2 % con el mejor IC95 de
    # todas (51 %). La fracción del nulo tiene además su propia incertidumbre —
    # 3,0 % venía con IC95 [0,2..16,7] %— que se come la puerta entera.
    #
    # Lo que el nulo intentaba aproximar es «¿se conoce la señal con precisión
    # suficiente?», y eso se mide directamente remuestreando las rondas. El nulo
    # se sigue publicando como diagnóstico: dice si el sesgo de posición quedó
    # cancelado, que es otra pregunta y también importa.
    ic = _ic95_bootstrap(datos["en_suelos"])
    anchura = (ic[1] - ic[0]) / max(abs(en_suelos["p50"]), 1e-12)
    precisa = anchura <= ANCHURA_IC95_MAXIMA
    fraccion = abs(nulo["p50"]) / max(abs(delta["p50"]), 1e-9)

    print(
        f"{chr(10)}  IC95 de la señal (bootstrap sobre las {datos['rondas']} rondas): "
        f"[{ic[0]:.4f}..{ic[1]:.4f}] suelos"
    )
    print(
        f"    anchura {anchura * 100:.1f} % de la señal (límite "
        f"{ANCHURA_IC95_MAXIMA * 100:.0f} %) "
        f"{'OK' if precisa else '<- la corrida NO conoce su propio numero'}"
    )
    print(
        f"  diagnóstico · control nulo (vacío B - vacío A, mide cero): "
        f"p50 {nulo['p50']:+.4f} ms = {fraccion * 100:.1f} % de la señal"
    )
    print(
        "  diagnóstico · mediana por giro: "
        + " · ".join(f"g{g} {v:.4f}" for g, v in sorted(por_giro.items()))
        + f"  (dispersión {dispersion_giros * 100:.1f} % de la señal)"
    )
    print(
        "  diagnóstico · suelo por brazo: "
        + " · ".join(f"{n} {v:.4f}" for n, v in zip(NOMBRES_BRAZO, suelo_brazos, strict=True))
        + " ms"
    )

    # **`PASES_ABIERTOS` deja de ser constante muerta.** Dieciocho líneas de
    # docstring justifican el arreglo más caro del commit —modelar dos pasadas y
    # no cinco rescató el 23 % del presupuesto— y nada comprobaba que el banco
    # abriera dos. Si el bucle cambia de forma, el número deja de significar lo
    # que dice y ahora se entera.
    forma_ok = pases == PASES_ABIERTOS
    arbitrable = precisa and forma_ok

    if not forma_ok:
        print(
            f"  *** el banco abrió {pases} pasadas y `PASES_ABIERTOS` declara "
            f"{PASES_ABIERTOS}: la forma medida no es la del motor"
        )

    # **Una puerta de tiempo, y es un cociente con denominador.** El absoluto en
    # milisegundos está retirado —ver `PUERTAS`— y la referencia guardada
    # también: la corrida juzga contra el suelo que ella misma midió.
    presupuesto = PUERTAS["incremental_sobre_el_suelo_medido"]["umbral"]
    umbral_medido = presupuesto / max(suelo["p50"], 1e-9)

    pasa_medido = en_suelos["p50"] <= umbral_medido
    pasa_llamadas = llamadas <= PUERTAS["llamadas_nativas"]["umbral"]
    ok = pasa_medido and pasa_llamadas

    print(f"{chr(10)}  puertas — conjunción de las dos, sobre el INCREMENTAL:")
    print(
        f"    {'OK  ' if pasa_medido else 'ROJO'} cociente / suelo de ESTA corrida "
        f"{en_suelos['p50']:.4f} / {umbral_medido:.4f}   "
        f"(suelo medido {suelo['p50']:.4f} ms)"
    )
    print(
        f"    {'OK  ' if pasa_llamadas else 'ROJO'} llamadas nativas                "
        f"{llamadas} / {PUERTAS['llamadas_nativas']['umbral']}  (necesaria, NO suficiente)"
    )
    print(
        f"         informativo, NO es puerta: {delta['p50']:.4f} ms de incremental "
        f"({RENDER_CPU_MS:.2f} ms es el presupuesto del §4)"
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
                "umbral_sobre_suelo_medido": umbral_medido,
                "ic95_de_la_senal": list(ic),
                "ic95_anchura_sobre_senal": anchura,
                "mediana_por_giro": por_giro,
                "dispersion_entre_giros": dispersion_giros,
                "suelo_por_brazo": suelo_brazos,
                "pases_abiertos_declarados": PASES_ABIERTOS,
                # Informativo, **no es puerta**: el absoluto del §4 está retirado.
                "incremental_ms_informativo": delta["p50"],
                "presupuesto_ms_del_4": RENDER_CPU_MS,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{chr(10)}  JSON en {salida.relative_to(RAIZ)}")

    if not arbitrable:
        motivo = []
        if not precisa:
            motivo.append(f"el IC95 de la señal vale el {anchura * 100:.1f} % de la señal")
        if not forma_ok:
            motivo.append(f"{pases} pasadas abiertas contra las {PASES_ABIERTOS} declaradas")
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

    resto = [a for a in sys.argv[1:] if not a.startswith("--")]
    rondas = int(resto[0]) if resto else 41
    return publicar(medir(rondas))


if __name__ == "__main__":
    raise SystemExit(main())
