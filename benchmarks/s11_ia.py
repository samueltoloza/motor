"""Spike S11 — ¿cuántos agentes con decisiones caben? (previo al diseño de Fase 6).

La Constitución §4 fija un «techo de diseño de ~5.000 entidades activas» para la
lógica por-entidad en Python puro, y lo marca **pendiente de validación**. La
Fase 6 es el vertical slice que existe para tensionar justo eso, así que su
diseño no puede escribirse sobre una estimación.

Cuatro preguntas, las cuatro con reproductor:

1. **Utility AI vectorizada**: puntuar K acciones con M consideraciones sobre N
   agentes. ¿ns por agente y decisión?
2. **El mismo cálculo por-entidad en Python puro**, que es el techo que la
   Constitución teme. Medición **pareada** (§4.2): mismo proceso, alternando.
3. **Time-slicing**: decidir solo 1/S de los agentes por frame. ¿El reparto sale
   gratis o el troceado se come la ventaja?
4. **Ejecutar la decisión.** Puntuar es aritmética y se vectoriza; *actuar*
   implica que cada agente cambie de estado. El ECS declara que un tag es
   mudanza de arquetipo, «apta para estados de baja frecuencia, no para churn
   por frame» — esta es la pregunta que decide si el estado de IA puede ser un
   tag o tiene que ser una columna.

Constitución §4: mediana, dispersión publicada y estado térmico declarado.
JSON en la última línea.
"""

import gc
import json
import statistics
import time

import numpy as np

from engine.ecs import World, component, f32, system, u8, u32

# Escalas: la primera es el «techo de diseño» declarado, la última el orden que
# la Constitución concede a los sistemas vectorizados.
ESCALAS = (1_000, 5_000, 20_000, 100_000)
RONDAS = 7
ACCIONES = 4
CONSIDERACIONES = 3


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Necesidades:
    """Las M consideraciones de la utility AI, como columnas."""

    hambre: f32
    energia: f32
    social: f32


@component
class Decision:
    """Lo que la IA decidió: acción elegida y su puntuación."""

    accion: u8
    puntuacion: f32


@component
class Objetivo:
    entidad: u32


def _mundo(n: int) -> World:
    world = World()
    rng = np.random.default_rng(7)
    world.spawn_batch(
        n,
        Pos(xyz=rng.uniform(-50, 50, (n, 3)).astype(np.float32)),
        Necesidades(
            hambre=rng.random(n, dtype=np.float32),
            energia=rng.random(n, dtype=np.float32),
            social=rng.random(n, dtype=np.float32),
        ),
        Decision(accion=np.zeros(n, dtype=np.uint8), puntuacion=np.zeros(n, dtype=np.float32)),
        Objetivo(entidad=np.zeros(n, dtype=np.uint32)),
    )
    return world


# Pesos de la matriz de utilidad: (ACCIONES, CONSIDERACIONES). Fijos y
# preasignados, como exige §5 — nada de construirlos por frame.
_PESOS = np.array(
    [
        [0.9, 0.05, 0.05],  # comer
        [0.05, 0.9, 0.05],  # dormir
        [0.05, 0.05, 0.9],  # socializar
        [0.3, 0.3, 0.4],  # trabajar
    ],
    dtype=np.float32,
)

_scratch: dict[tuple[int, int], np.ndarray] = {}


def _buf(clave: tuple[int, int]) -> np.ndarray:
    buf = _scratch.get(clave)
    if buf is None:
        buf = _scratch[clave] = np.empty(clave, dtype=np.float32)
    return buf


@system(
    queries=[dict(comps=(Necesidades, Decision), write=(Decision,))],
    reads=(Necesidades, Decision),
    writes=(Decision,),
)
def ia_vectorizada(ctx) -> None:
    """Utility AI por lotes: una matriz de puntuaciones y un argmax.

    Todo el trabajo es aritmética sobre columnas, así que es exactamente el
    caso que el Nivel B de la Constitución autoriza: numpy **vectorizado por
    lotes**, jamás elemento a elemento.
    """
    for nec, dec in ctx.queries[0]:
        n = len(nec.hambre)
        puntos = _buf((n, ACCIONES))
        # score[a] = w[a,0]*hambre + w[a,1]*energia + w[a,2]*social
        np.multiply(nec.hambre[:, None], _PESOS[None, :, 0], out=puntos)
        puntos += nec.energia[:, None] * _PESOS[None, :, 1]
        puntos += nec.social[:, None] * _PESOS[None, :, 2]
        elegidas = np.argmax(puntos, axis=1)
        dec.accion[:] = elegidas
        dec.puntuacion[:] = puntos[np.arange(n), elegidas]


def ia_escalar(world: World) -> None:
    """El mismo cálculo, por-entidad en Python puro. **No es lo que el motor
    propone**: es el control contra el que se mide la ventaja de vectorizar, y
    el número que la Constitución quiere validar."""
    pesos = _PESOS.tolist()
    for nec, dec in world.query(Necesidades, Decision, write=(Decision,)):
        hambre = nec.hambre.tolist()
        energia = nec.energia.tolist()
        social = nec.social.tolist()
        acciones = dec.accion
        puntuaciones = dec.puntuacion
        for i in range(len(hambre)):
            h, e, s = hambre[i], energia[i], social[i]
            mejor = -1.0
            mejor_a = 0
            for a in range(ACCIONES):
                w = pesos[a]
                p = w[0] * h + w[1] * e + w[2] * s
                if p > mejor:
                    mejor = p
                    mejor_a = a
            acciones[i] = mejor_a
            puntuaciones[i] = mejor


def _perfil(fn, rondas: int = RONDAS) -> tuple[float, float, float]:
    """Devuelve (mediana, min, max) en ms. GC desactivado, como en el frame."""
    fn()
    muestras = []
    gc.disable()
    try:
        for _ in range(rondas):
            t0 = time.perf_counter()
            fn()
            muestras.append((time.perf_counter() - t0) * 1e3)
    finally:
        gc.enable()
    return statistics.median(muestras), min(muestras), max(muestras)


def _pareado(a, b, rondas: int = RONDAS) -> tuple[list[float], list[float]]:
    """Medición pareada (§4.2): mismo proceso, alternando muestra a muestra e
    invirtiendo el orden intra-par. Comparar dos lotes seguidos es inválido."""
    a()
    b()
    ma, mb = [], []
    gc.disable()
    try:
        for i in range(rondas):
            if i % 2 == 0:
                t0 = time.perf_counter()
                a()
                ma.append((time.perf_counter() - t0) * 1e3)
                t0 = time.perf_counter()
                b()
                mb.append((time.perf_counter() - t0) * 1e3)
            else:
                t0 = time.perf_counter()
                b()
                mb.append((time.perf_counter() - t0) * 1e3)
                t0 = time.perf_counter()
                a()
                ma.append((time.perf_counter() - t0) * 1e3)
    finally:
        gc.enable()
    return ma, mb


def medir_decision() -> list[dict]:
    """Preguntas 1 y 2: coste de decidir, vectorizado y escalar, pareado."""
    salida = []
    for n in ESCALAS:
        world = _mundo(n)
        q = world.query(Necesidades, Decision, write=(Decision,))

        def vect(world=world, q=q) -> None:
            for nec, dec in q:
                m = len(nec.hambre)
                puntos = _buf((m, ACCIONES))
                np.multiply(nec.hambre[:, None], _PESOS[None, :, 0], out=puntos)
                puntos += nec.energia[:, None] * _PESOS[None, :, 1]
                puntos += nec.social[:, None] * _PESOS[None, :, 2]
                elegidas = np.argmax(puntos, axis=1)
                dec.accion[:] = elegidas
                dec.puntuacion[:] = puntos[np.arange(m), elegidas]

        def esc(world=world) -> None:
            ia_escalar(world)

        # El escalar a 10⁵ tarda demasiado para 7 rondas pareadas: se acota.
        rondas = RONDAS if n <= 20_000 else 3
        mv, me = _pareado(vect, esc, rondas=rondas)
        salida.append(
            {
                "n": n,
                "vectorizado_ms": round(statistics.median(mv), 4),
                "vectorizado_ns_por_agente": round(statistics.median(mv) * 1e6 / n, 1),
                "escalar_ms": round(statistics.median(me), 3),
                "escalar_ns_por_agente": round(statistics.median(me) * 1e6 / n, 1),
                "factor": round(statistics.median(me) / statistics.median(mv), 1),
                "dispersion_vect": round(max(mv) / min(mv), 2),
                "dispersion_esc": round(max(me) / min(me), 2),
                "rondas": rondas,
            }
        )
    return salida


def medir_troceado() -> list[dict]:
    """Pregunta 3: time-slicing. ¿Decidir 1/S por frame sale a cuenta?

    El reparto no es gratis: rebanar una columna produce una vista con salto, y
    el diseño necesita saber si eso se come la ventaja del troceado.
    """
    n = 100_000
    world = _mundo(n)
    q = world.query(Necesidades, Decision, write=(Decision,))
    salida = []
    for s in (1, 4, 8, 16):

        def rebanada(s=s, q=q) -> None:
            for nec, dec in q:
                for turno in range(1):  # UN turno por frame, que es el patrón
                    h = nec.hambre[turno::s]
                    e = nec.energia[turno::s]
                    so = nec.social[turno::s]
                    k = len(h)
                    puntos = _buf((k, ACCIONES))
                    np.multiply(h[:, None], _PESOS[None, :, 0], out=puntos)
                    puntos += e[:, None] * _PESOS[None, :, 1]
                    puntos += so[:, None] * _PESOS[None, :, 2]
                    elegidas = np.argmax(puntos, axis=1)
                    dec.accion[turno::s] = elegidas
                    dec.puntuacion[turno::s] = puntos[np.arange(k), elegidas]

        p50, lo, hi = _perfil(rebanada)
        salida.append(
            {
                "slices": s,
                "agentes_por_frame": n // s,
                "ms": round(p50, 4),
                "ns_por_agente_decidido": round(p50 * 1e6 / (n / s), 1),
                "dispersion": round(hi / lo, 2),
            }
        )
    return salida


def medir_cambio_de_estado() -> list[dict]:
    """Pregunta 4, la que decide la arquitectura: **actuar** sobre la decisión.

    El ECS declara que añadir o quitar un tag ES una mudanza de arquetipo. Si el
    estado de IA fuera un tag, cada cambio de decisión movería la entidad de
    tabla. Aquí se mide qué cuesta eso frente a escribir una columna, que es la
    alternativa.
    """
    salida = []
    for n in (1_000, 5_000, 20_000):
        # Variante A: el estado es una COLUMNA (escribir un uint8).
        world = _mundo(n)
        q = world.query(Decision, write=(Decision,))

        def columna(q=q) -> None:
            for (dec,) in q:
                # El 20 % de los agentes cambia de acción este frame.
                cambia = dec.puntuacion < 0.2
                dec.accion[cambia] = (dec.accion[cambia] + 1) % ACCIONES

        p50_col, lo, hi = _perfil(columna)

        # Variante B: el estado es un TAG (mudanza de arquetipo por entidad).
        from engine.ecs import tag

        @tag
        class Comiendo: ...

        world_b = _mundo(n)
        # Con `entities=True` la primera vista de cada tupla son las entidades.
        entidades = [
            e for vistas in world_b.query(Decision, entities=True) for e in vistas[0].tolist()
        ]
        cuantas = max(n // 5, 1)  # el mismo 20 %

        def tags(world_b=world_b, entidades=entidades, cuantas=cuantas) -> None:
            cmd = world_b.commands()
            for e in entidades[:cuantas]:
                cmd.add(e, Comiendo())
            world_b.apply(cmd)
            cmd2 = world_b.commands()
            for e in entidades[:cuantas]:
                cmd2.remove(e, Comiendo)
            world_b.apply(cmd2)

        try:
            p50_tag, _lo, _hi = _perfil(tags, rondas=3)
            error = ""
        except Exception as exc:  # la API puede no ofrecerlo tal cual
            p50_tag = float("nan")
            error = f"{type(exc).__name__}: {exc}"

        salida.append(
            {
                "n": n,
                "columna_ms": round(p50_col, 4),
                "columna_ns_por_agente": round(p50_col * 1e6 / n, 1),
                "columna_dispersion": round(hi / lo, 2),
                "tags_ms": None if error else round(p50_tag, 3),
                "tags_ns_por_cambio": None if error else round(p50_tag * 1e6 / (cuantas * 2), 1),
                "factor_tag_sobre_columna": None if error else round(p50_tag / p50_col, 1),
                "error_tags": error,
            }
        )
    return salida


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    decision = medir_decision()
    troceado = medir_troceado()
    estado = medir_cambio_de_estado()

    # ¿Cuántos agentes caben en la partida de ECS (3 ms) decidiendo cada frame?
    ns_vect = decision[-1]["vectorizado_ns_por_agente"]
    ns_esc = decision[0]["escalar_ns_por_agente"]
    return {
        "spike": "S11",
        "acciones": ACCIONES,
        "consideraciones": CONSIDERACIONES,
        "decision": decision,
        "troceado": troceado,
        "cambio_de_estado": estado,
        "agentes_en_3ms_vectorizado": int(3e6 / ns_vect),
        "agentes_en_3ms_escalar": int(3e6 / ns_esc),
        "estado_termico": "no controlado; corridas seguidas en portatil pasivo",
    }


if __name__ == "__main__":
    r = main()
    print(f"S11 · utility AI: {r['acciones']} acciones × {r['consideraciones']} consideraciones")
    for d in r["decision"]:
        print(
            f"  n={d['n']:>7,} · vectorizado {d['vectorizado_ms']:>8.4f} ms "
            f"({d['vectorizado_ns_por_agente']:>6.1f} ns/agente) · "
            f"escalar {d['escalar_ms']:>9.3f} ms ({d['escalar_ns_por_agente']:>7.1f}) · "
            f"{d['factor']:>5.1f}× · dispersión {d['dispersion_vect']}/{d['dispersion_esc']}"
        )
    print("  time-slicing sobre 100.000 agentes:")
    for t in r["troceado"]:
        print(
            f"    1/{t['slices']:<2} → {t['agentes_por_frame']:>6,} por frame · "
            f"{t['ms']:>7.4f} ms · {t['ns_por_agente_decidido']:>6.1f} ns/agente decidido"
        )
    print("  actuar sobre la decisión (20 % de los agentes cambia):")
    for e in r["cambio_de_estado"]:
        if e["error_tags"]:
            print(
                f"    n={e['n']:>6,} · columna {e['columna_ms']:.4f} ms · tags: {e['error_tags']}"
            )
        else:
            print(
                f"    n={e['n']:>6,} · columna {e['columna_ms']:>8.4f} ms · "
                f"tags {e['tags_ms']:>9.3f} ms · {e['factor_tag_sobre_columna']:>7.1f}× peor"
            )
    print(
        f"  → caben {r['agentes_en_3ms_vectorizado']:,} agentes vectorizados en la partida de "
        f"3 ms del ECS, contra {r['agentes_en_3ms_escalar']:,} escalares"
    )
    print(json.dumps(r))
