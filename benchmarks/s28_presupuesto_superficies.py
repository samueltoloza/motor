"""S28 — el presupuesto de las superficies. Criterio `S6` de la Fase 20.

    uv run python benchmarks/s28_presupuesto_superficies.py [rondas]

## Por qué esto es un banco y no un test

Porque mide tiempo, y en esta máquina un absoluto de tiempo mide la máquina. La
Fase 17 lo dejó con número: dispersión intrínseca del suelo **1,041**,
sensibilidad a contención ajena **×3,09**, y la conclusión de fondo —«a estas
escalas, la puerta del presupuesto no la decide el motor»—.

Por eso las puertas de aquí son **cocientes contra un suelo de trabajo fijo**, no
milisegundos sueltos. El suelo es el mismo bloque declarado que usa la colonia
desde la Fase 16: `SUELO_ITERACIONES × 2 × SUELO_MUESTRA` flops por muestra, con
la identidad comprobada en el arranque para que subir el trabajo sin declararlo
rompa el banco en vez de regalar presupuesto.

## Lo que `S6` mide, y lo que el diseño v1 medía mal

El v1 pedía «1.000 cuerpos consultando suelo y paredes en ≤ 1,0 ms»: **una ronda
de consulta por cuerpo y frame**. El panel levantó que el producto no hace eso —
`move_and_slide` con k subpasos hace k rondas *de otra cosa*, y una sola ronda
suya cuesta **5,63× una consulta**. El criterio certificaba un presupuesto que el
producto excede por un factor que nadie medía.

Aquí se mide `move_and_slide` completo, con el k de `S4`, incluyendo suelo y
paredes, y sobre `M_MOVE = 16`, que es la escala que el director declaró — un
plataformas mueve al jugador y un puñado de cuerpos contra malla, no mil.

## Y lo que este banco NO puede prometer

**Que la máquina esté quieta.** No hay forma de garantizarlo desde dentro, así
que en vez de suponerlo se **mide**: la dispersión del propio suelo es el
detector. Con la máquina sola, la Fase 17 midió 1,041 de dispersión intrínseca;
bajo contención, ×3,09. Si el suelo de esta corrida dispersa por encima de
`DISPERSION_LIMPIA`, el banco lo dice y sus absolutos quedan marcados como no
publicables — los cocientes pareados siguen valiendo, que es la lección de las
tres rondas del panel.
"""

import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from engine.collision import (
    BODY_RADIUS,
    DT,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    find_floor,
    find_walls,
    move_and_slide,
    substeps_for,
)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parent.parent

# --- el suelo, idéntico al de la colonia -----------------------------------
#: Mismo bloque declarado que `games/colonia`. **No se reinventa**: si cada banco
#: tuviera su unidad, dos cocientes de dos bancos no se podrían comparar y la
#: palabra «presupuesto» dejaría de significar lo mismo en dos sitios.
SUELO_ITERACIONES = 96
SUELO_MUESTRA = 30_000
SUELO_FLOPS = 5_760_000
SUELO_DTYPE = np.float32

# **La identidad, a nivel de módulo.** Vivía en `main()`, así que importar el
# banco y llamar `medir()`/`publicar()` no la disparaba: el mutante que la Fase 16
# mató —mover los factores del bloque dejando el producto igual— estaba vivo otra
# vez aquí. Subir el trabajo sin declararlo infla el denominador y con él el
# presupuesto efectivo de las dos puertas.
assert SUELO_ITERACIONES * 2 * SUELO_MUESTRA == SUELO_FLOPS, (
    "la identidad del suelo no cuadra: subir el trabajo sin declararlo inflaría "
    "el denominador y con él el presupuesto efectivo de las dos puertas"
)

#: **El de la colonia, no uno propio.** Este banco decía «no se reinventa la
#: unidad» y luego escribía 0,8817 donde `games/colonia` fija **0,9882** para el
#: mismo bloque declarado: 12,08 % de presupuesto regalado en las dos puertas.
#: El 0,8817 era el número de la Fase 17 para la *independencia de escala*, que
#: es otra medida — y el comentario de la colonia ya advierte que una referencia
#: tomada en un solo estado térmico «no es la referencia de la máquina, es la de
#: ese rato».
SUELO_DE_REFERENCIA_MS = 0.9882

#: Deriva máxima admitida entre el suelo medido y el de referencia. Por encima,
#: la máquina no es la que caracterizó los umbrales y el banco no publica
#: veredicto. Es la frontera que la colonia declara.
DERIVA_MAXIMA = 1.10

#: Por encima de esto, el suelo dispersa más de lo que dispersa solo y la máquina
#: no estaba quieta. La Fase 17 midió 1,041 de dispersión intrínseca y ×3,09 de
#: sensibilidad a contención; 1,30 deja sitio a la primera y caza la segunda.
DISPERSION_LIMPIA = 1.30

# --- los presupuestos, del §4 de la Constitución ----------------------------
#: Gameplay tiene 1,5 ms, y cada uno de estos dos cabe por separado dentro de él.
#:
#: **Lo que ya NO se puede decir es que se pide menos.** Ese era el argumento
#: mientras la consulta valía 0,3: 1,0 + 0,3 = 1,3 dejaba 0,2 ms de holgura para
#: todo lo demás que hace el gameplay. Con la consulta en 0,73 la suma es
#: **1,73 ms contra 1,5**, así que un frame que mueva 16 cuerpos y consulte 1.000
#: tiene permiso para pasarse del techo de gameplay sin que ninguna de las dos
#: puertas se ponga roja. Los dos brazos miden escalas distintas y este banco no
#: los suma, así que **no es una puerta que falte: es un hueco declarado**, y
#: quien lo cierre tendrá que decidir de dónde sale la diferencia.
MOVIMIENTO_MS = 1.0

#: **0,73, y el 0,3 está retirado por decisión de la dirección (2026-08-25).**
#:
#: El 0,3 lo escribí yo en el v2 de la Fase 20 **con la medida que lo contradecía
#: ya sobre la mesa**: el panel había medido 0,73 ms para esta misma consulta
#: —`find_floor` a M=1.000 sobre 50.000 triángulos— en la ventana limpia del
#: juez 1. Escribir un listón contra la única evidencia disponible es inventarlo,
#: y el informe de la Fase 20 ya lo dejó dicho sin tocarlo, para no arreglarlo
#: de tapadillo en la fase que lo descubría.
#:
#: **De dónde sale el 0,73, exactamente.** Es el ancla del juez 1, y las tres
#: ventanas del panel se anclaron entre sí con ella: el juez 2 dio 1,41 ms
#: (inflación ×1,93) y el juez 3 dio 0,80 (×1,14). O sea que 0,73 es el menos
#: contaminado de los tres, no uno cualquiera.
#:
#: **Y lo que el acta advierte de sí misma, que va junto al número y no aparte:**
#: «todo absoluto de este acta está inflado en un factor de 1,1 a 1,9 y hay que
#: remedirlo con la máquina quieta antes de convertirlo en puerta». El 0,73 entra
#: como **cota indicativa ascendida a listón por decisión**, no como número
#: caracterizado en este banco. Sustituye a un número peor —uno inventado— y no
#: pretende ser el número definitivo.
#:
#: **Y no indulta nada, que es la comprobación que hacía falta antes de subirlo.**
#: Ejecutado con la constante ya cambiada: `consulta_1000` da cociente **2,5549**
#: contra una puerta de 0,7387 — **roja por ×3,46**, donde contra 0,3036 fallaba
#: por ×8,4. Subir un listón que deja pasar lo que antes no pasaba es un
#: auto-indulto; éste no lo es, y se dice con el número medido. (El absoluto de
#: esa corrida —1,8416 ms contra 0,73— apunta a lo mismo, pero **no se publica
#: como evidencia**: la dispersión del suelo salió 1,696 y este banco declara sus
#: absolutos no publicables por encima de 1,30.)
#:
#: **Dónde cae el 0,73 respecto del juego, que es el dato que más dice.** El
#: brazo con puerta consulta sobre la malla grande de 51.200 triángulos. Sobre el
#: nivel del slice —680 triángulos— la misma consulta cuesta **0,7083 ms**, o sea
#: que el listón nuevo queda casi exactamente encima de lo que la consulta cuesta
#: de verdad en el producto. No es una puerta y no se usa como tal; es la razón
#: por la que 0,73 se parece a un presupuesto y 0,3 no se parecía a nada.
CONSULTA_MS = 0.73

#: Los mismos presupuestos **en unidades del suelo**, que es la forma que la
#: Constitución §4.2 admite para una puerta de tiempo. No se aflojan: es el mismo
#: número dividido por la unidad que sigue a la máquina.
MOVIMIENTO_SOBRE_SUELO = round(MOVIMIENTO_MS / SUELO_DE_REFERENCIA_MS, 4)
CONSULTA_SOBRE_SUELO = round(CONSULTA_MS / SUELO_DE_REFERENCIA_MS, 4)

PUERTAS = {
    "movimiento_16_cuerpos": {
        "magnitud": "tiempo",
        "denominador": f"el suelo fijo de {SUELO_FLOPS} flops, intercalado con la medida",
        "umbral": MOVIMIENTO_SOBRE_SUELO,
        "constante": "MOVIMIENTO_SOBRE_SUELO",
    },
    "consulta_1000_cuerpos": {
        "magnitud": "tiempo",
        "denominador": f"el suelo fijo de {SUELO_FLOPS} flops, intercalado con la medida",
        "umbral": CONSULTA_SOBRE_SUELO,
        "constante": "CONSULTA_SOBRE_SUELO",
    },
}

#: La escala declarada por el director al abrir la implementación.
M_MOVE = 16
#: El objetivo publicado, sin puerta.
M_OBJETIVO = 32


def _bloque_de_suelo(a, b) -> float:
    t0 = time.perf_counter()
    for _ in range(SUELO_ITERACIONES):
        np.multiply(a, SUELO_DTYPE(1.000001), out=b)
        np.add(b, SUELO_DTYPE(1.0), out=a)
    return (time.perf_counter() - t0) * 1e3


def _nivel():
    """El nivel del slice: la geometría que el producto visita de verdad."""
    sys.path.insert(0, str(RAIZ))
    from games.plataformas.nivel import build_level

    malla = CollisionMesh(*build_level())
    return TriangleGrid(malla, cell_size=1.5), malla


def _malla_grande(cells: int = 160, cell: float = 1.0):
    """Terreno teselado de ~50.000 triángulos.

    `S6` pide la consulta sobre **≥ 50.000 triángulos** y el nivel del slice
    tiene 680: medir solo sobre él certificaría una escala que el criterio no
    declaró. Se miden las dos — el nivel real, que es lo que el producto visita,
    y esta, que es lo que el criterio pide.
    """
    rng = np.random.default_rng(3)
    h = rng.uniform(0.0, 1.5, (cells + 1, cells + 1))
    v: list = []
    for i in range(cells):
        for j in range(cells):
            x0, x1 = i * cell, (i + 1) * cell
            z0, z1 = j * cell, (j + 1) * cell
            v += [
                [x0, h[i, j], z0],
                [x0, h[i, j + 1], z1],
                [x1, h[i + 1, j + 1], z1],
                [x0, h[i, j], z0],
                [x1, h[i + 1, j + 1], z1],
                [x1, h[i + 1, j], z0],
            ]
    malla = CollisionMesh(np.array(v, dtype=np.float32), np.arange(len(v), dtype=np.uint32))
    return TriangleGrid(malla, cell_size=2.0), malla


def _cuerpos(n: int, seed: int = 4) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    p = np.stack(
        (rng.uniform(3.0, 37.0, n), rng.uniform(1.0, 3.0, n), rng.uniform(3.0, 37.0, n)),
        axis=1,
    ).astype(np.float32)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1)[:, None]
    return p, (d * 6.0).astype(np.float32)


def medir(rondas: int = 41) -> dict:
    grid, malla = _nivel()
    k = substeps_for()

    a = np.ones(SUELO_MUESTRA, dtype=SUELO_DTYPE)
    b = np.empty_like(a)

    grande, malla_grande = _malla_grande()

    p16, v16 = _cuerpos(M_MOVE)
    p32, v32 = _cuerpos(M_OBJETIVO)
    p1k, _ = _cuerpos(1000, seed=9)
    p1, v1 = _cuerpos(1)
    escalar = ScalarCollider(grid)
    p16_lista = [tuple(map(float, r)) for r in p16]
    v16_lista = [tuple(map(float, r)) for r in v16]
    p1_lista = [tuple(map(float, p1[0]))]
    v1_lista = [tuple(map(float, v1[0]))]

    estado = {"p16": p16_lista, "v16": v16_lista}

    def ciclo_escalar(pl, vl):
        """El ciclo por el camino que el diseño manda para `M < M_CROSSOVER`.

        **Medir M=16 por el camino de numpy era medir el régimen equivocado.**
        El §3.3 declara camino doble con cruce en M≈64, así que a 16 cuerpos el
        producto usa el escalar; cronometrar el de numpy y llamarlo presupuesto
        es el defecto F14-N4 que el panel encontró en el `S6` del v1 — medir en
        el régimen donde la conclusión conviene.
        """
        arr = np.asarray(pl, dtype=np.float32)
        find_floor(grid, arr, max_drop=4.0)
        find_walls(grid, arr, BODY_RADIUS)
        # **El retorno se conserva.** Descartarlo dejaba el estado congelado, así
        # que las 41 rondas medían cuarenta y una veces la misma configuración
        # inicial: los cuerpos no se movían, no penetraban y el resolvedor no
        # trabajaba. Un banco que mide un frame que nunca avanza no mide el frame.
        estado["p16"], estado["v16"] = escalar.move_and_slide(
            pl, vl, dt=DT, substeps=k, gravity=-18.0
        )

    def ciclo_completo(p, v):
        """Lo que un cuerpo hace de verdad en un frame: moverse y preguntar.

        Las tres consultas van dentro **porque `S6` las pide**: el v1 medía solo
        la de suelo y el panel señaló que su 5,63× era cota inferior por eso.
        """
        find_floor(grid, p, max_drop=4.0)
        find_walls(grid, p, BODY_RADIUS)
        move_and_slide(grid, p, v, substeps=k, gravity=-18.0)

    variantes = {
        "suelo": lambda: _bloque_de_suelo(a, b),
        "movimiento_16": lambda: _cronometrar(lambda: ciclo_escalar(estado["p16"], estado["v16"])),
        "movimiento_16_numpy": lambda: _cronometrar(lambda: ciclo_completo(p16, v16)),
        "movimiento_32": lambda: _cronometrar(lambda: ciclo_completo(p32, v32)),
        "consulta_1000": lambda: _cronometrar(lambda: find_floor(grande, p1k, max_drop=4.0)),
        "consulta_1000_nivel": lambda: _cronometrar(lambda: find_floor(grid, p1k, max_drop=4.0)),
        "movimiento_1_numpy": lambda: _cronometrar(lambda: ciclo_completo(p1, v1)),
        "movimiento_1_escalar": lambda: _cronometrar(
            lambda: escalar.move_and_slide(p1_lista, v1_lista, dt=DT, substeps=k, gravity=-18.0)
        ),
    }

    # Rueda round-robin con rotación e inversión intra-ronda: la generalización
    # del pareado del §4.2 a más de dos variantes. Cualquier cociente entre dos
    # columnas de la misma tabla es un cociente pareado válido.
    muestras: dict[str, list[float]] = {nombre: [] for nombre in variantes}
    nombres = list(variantes)
    for ronda in range(rondas):
        orden = nombres[ronda % len(nombres) :] + nombres[: ronda % len(nombres)]
        if ronda % 2:
            orden = list(reversed(orden))
        for nombre in orden:
            muestras[nombre].append(variantes[nombre]())

    return {
        "rondas": rondas,
        "subpasos": k,
        "triangulos": malla.count,
        "triangulos_grande": malla_grande.count,
        "celda": grid.cell_size,
        "ocupacion_maxima": grid.max_occupancy,
        "muestras": muestras,
    }


def _cronometrar(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1e3


def _resumen(valores: list[float]) -> dict:
    orden = sorted(valores)
    return {
        "p50": statistics.median(orden),
        "p10": orden[max(0, int(0.10 * len(orden)) - 1)],
        "p90": orden[min(len(orden) - 1, int(0.90 * len(orden)))],
        "min": orden[0],
        "max": orden[-1],
    }


def publicar(datos: dict) -> int:
    res = {n: _resumen(v) for n, v in datos["muestras"].items()}
    suelo = res["suelo"]["p50"]
    dispersion = res["suelo"]["p90"] / max(res["suelo"]["p10"], 1e-9)
    limpia = dispersion <= DISPERSION_LIMPIA

    print(f"\nS28 — presupuesto de superficies · {datos['rondas']} rondas")
    print(
        f"  nivel: {datos['triangulos']} triángulos (malla grande: "
        f"{datos['triangulos_grande']}) · celda {datos['celda']:.2f} · "
        f"ocupación máxima {datos['ocupacion_maxima']} · k={datos['subpasos']}"
    )
    print(
        f"  suelo fijo ({SUELO_FLOPS} flops): p50 {suelo:.4f} ms · "
        f"referencia {SUELO_DE_REFERENCIA_MS:.4f} · dispersión p90/p10 {dispersion:.3f}"
    )
    if not limpia:
        print(
            f"  *** MÁQUINA NO QUIETA: la dispersión del suelo ({dispersion:.3f}) supera "
            f"{DISPERSION_LIMPIA}. Los absolutos de abajo NO son publicables; los "
            f"cocientes sí."
        )

    print("\n  medida                 p50 ms    [p10..p90]        × suelo")
    for nombre in (
        "movimiento_16",
        "movimiento_16_numpy",
        "movimiento_32",
        "consulta_1000",
        "consulta_1000_nivel",
        "movimiento_1_numpy",
        "movimiento_1_escalar",
    ):
        r = res[nombre]
        print(
            f"    {nombre:<20} {r['p50']:8.4f}  [{r['p10']:6.4f}..{r['p90']:6.4f}]  "
            f"{r['p50'] / suelo:8.4f}"
        )

    cruce = res["movimiento_1_numpy"]["p50"] / max(res["movimiento_1_escalar"]["p50"], 1e-9)
    print(
        f"\n  camino doble a M=1: numpy / escalar = {cruce:.2f}× "
        f"(el panel midió 21,7×; el slice usa el de numpy — deuda declarada del 69)"
    )

    veredicto = {
        "movimiento_16_cuerpos": res["movimiento_16"]["p50"] / suelo,
        "consulta_1000_cuerpos": res["consulta_1000"]["p50"] / suelo,
    }
    absolutos = {"movimiento_16_cuerpos": MOVIMIENTO_MS, "consulta_1000_cuerpos": CONSULTA_MS}
    deriva = suelo / SUELO_DE_REFERENCIA_MS
    arbitrable = limpia and deriva <= DERIVA_MAXIMA

    # **Conjuncion, porque el cociente solo no basta.** La puerta en milisegundos
    # es `umbral x suelo_medido`, asi que un suelo lento **regala presupuesto**:
    # con la maquina un 31 % mas lenta la de movimiento pasaba de 1,0 a 1,31 ms
    # sin que nadie lo dijera, y con el x3,09 de contencion que este modulo
    # declara llegaria a 3,09. El absoluto del §4 es el techo que impide que el
    # denominador siga a la maquina hasta regalar margen. Misma receta que la
    # colonia adopto en la Fase 16.
    print(f"{chr(10)}  puertas - conjuncion: cociente sobre el suelo Y absoluto del §4")
    fallos = []
    for nombre, valor in veredicto.items():
        umbral = PUERTAS[nombre]["umbral"]
        equivalente = valor * suelo
        pasa_cociente = valor <= umbral
        pasa_absoluto = equivalente <= absolutos[nombre]
        ok = pasa_cociente and pasa_absoluto
        marca = "S/V " if not arbitrable else ("OK  " if ok else "ROJO")
        print(
            f"    {marca} {nombre:<22} {valor:7.4f} / {umbral:.4f}"
            f"{'' if pasa_cociente else ' (cociente)'}  .  "
            f"{equivalente:.4f} ms / {absolutos[nombre]:.2f}"
            f"{'' if pasa_absoluto else ' (absoluto)'}"
        )
        if arbitrable and not ok:
            fallos.append(nombre)

    salida = RAIZ / "docs" / "fase20-s28.json"
    salida.write_text(
        json.dumps(
            {
                "rondas": datos["rondas"],
                "triangulos": datos["triangulos"],
                "subpasos": datos["subpasos"],
                "suelo_p50_ms": suelo,
                "suelo_referencia_ms": SUELO_DE_REFERENCIA_MS,
                "suelo_dispersion": dispersion,
                "maquina_quieta": limpia,
                "arbitrable": arbitrable,
                "deriva_del_suelo": deriva,
                "resumen": res,
                "cocientes": veredicto,
                "puertas": {n: p["umbral"] for n, p in PUERTAS.items()},
                "cruce_numpy_sobre_escalar": cruce,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n  JSON en {salida.relative_to(RAIZ)}")

    if not arbitrable:
        # **El aviso dejo de ser cosmetico.** Antes se imprimia «maquina no
        # quieta» y el veredicto se calculaba igual: el JSON que el commit
        # publico llevaba `maquina_quieta: false` con un veredicto dentro. Un
        # absoluto medido con la maquina sucia no es publicable (§4.1), asi que
        # no se publica.
        print(
            f"{chr(10)}S6 SIN VEREDICTO: dispersion {dispersion:.3f} (limite "
            f"{DISPERSION_LIMPIA}) . deriva del suelo {deriva:.3f} (limite "
            f"{DERIVA_MAXIMA}). Los cocientes de arriba valen; el veredicto no."
        )
        return 2
    if fallos:
        print(f"\nS6 NO SUPERADO: {fallos}")
        return 1
    print("\nS6 superado: el movimiento y la consulta caben en el presupuesto.")
    return 0


def main() -> int:
    rondas = int(sys.argv[1]) if len(sys.argv) > 1 else 41
    return publicar(medir(rondas))


if __name__ == "__main__":
    raise SystemExit(main())
