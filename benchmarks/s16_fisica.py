"""s16 — la física contra sus criterios de salida (Fase 7, criterios B, D, E, F, G).

**El instrumento nace con su sabotaje.** No es una frase: las dos revisiones
adversariales anteriores encontraron 26 defectos y **ninguno en el motor** —
todos estaban en los aparatos de medir— y el panel de esta fase encontró el
tercero, que el criterio de corrección tal como estaba redactado lo pasaba una
física que teletransporta a los agentes fuera del mundo resolviendo cero pares.

Por eso este banco publica, en el mismo JSON:

- el **control nulo** de cada pareado, antes que el pareado;
- el **residuo** contra el número de pasadas, que es de donde sale el «3»;
- las **corrupciones sembradas** y si el criterio las caza — con la regla de que
  una corrupción que no separa por 2× **no cuenta como cazada**;
- los **saboteadores estructurales** (no-op, cero pares, teletransporte), que el
  criterio D tiene que suspender;
- la **asignación por frame**, medida con `reset_peak()` dentro del bucle, que
  es la única forma en que ese número significa algo.

Uso:

    python -m benchmarks.s16_fisica                 # todo
    python -m benchmarks.s16_fisica --solo coste
"""

import json
import statistics
import sys
import time
import tracemalloc

import numpy as np

from engine.physics import CollisionWorld

RADIO = 0.5  # semilado del cubo que dibuja el shader: `in.pos * 0.5` (instanced.py:94)
DIAMETRO = 2 * RADIO
MUNDO = 110.0
RONDAS = 31
FRAMES = 180
# El criterio D se evalua sobre los frames >= warmup: sin esto se mide el solape
# con que nace la escena, no el solver.
WARMUP_RESIDUO = 90


def _escena(n: int, regimen: str, semilla: int = 5) -> np.ndarray:
    """Posiciones (n,3). Dos regímenes, porque el coste depende del régimen."""
    rng = np.random.default_rng(semilla)
    pos = np.zeros((n, 3), dtype=np.float32)
    if regimen == "permanente":
        p = rng.uniform(-MUNDO, MUNDO, (n, 2))
    elif regimen == "apelotonado":
        # 8 cúmulos, 80 % de la población: la aproximación del panel al
        # comportamiento alrededor de los montones, que es donde el slice se
        # juega su conservación.
        centros = rng.uniform(-90, 90, (8, 2))
        k = rng.integers(0, 8, n)
        p = centros[k] + rng.normal(0.0, 2.4, (n, 2))
        libres = rng.random(n) > 0.8
        p[libres] = rng.uniform(-MUNDO, MUNDO, (int(libres.sum()), 2))
    else:
        raise ValueError(regimen)
    pos[:, 0] = p[:, 0]
    pos[:, 2] = p[:, 1]
    return pos


def _mundo(n: int, *, pasadas: int = 3, cota: int = 10**9, clase=CollisionWorld) -> CollisionWorld:
    return clase(
        origin=(-MUNDO - 10, -MUNDO - 10),
        extent=(2 * (MUNDO + 10), 2 * (MUNDO + 10)),
        radio=RADIO,
        capacidad=n,
        cota_pares=cota,
        pasadas=pasadas,
    )


def _pareado(arm_a, arm_b, rondas: int = RONDAS) -> dict:
    """Pareado intra-proceso con inversión de orden intra-par (Constitución §4.2).

    Comparar dos procesos, o dos lotes consecutivos, es **inválido** en esta
    máquina: en Fase 3 el mismo experimento arrojó entre 8 % y 25 % según el
    lote, y una comparación entre procesos llegó a mostrar el subsistema medido
    como más rápido que su propio control.
    """
    cocientes, abs_a, abs_b = [], [], []
    for r in range(rondas):
        if r % 2 == 0:
            ta, tb = arm_a(), arm_b()
        else:
            tb, ta = arm_b(), arm_a()
        cocientes.append(ta / tb if tb > 0 else float("inf"))
        abs_a.append(ta * 1e3)
        abs_b.append(tb * 1e3)
    q = np.percentile(cocientes, [10, 50, 90])
    return {
        "cociente_p10": round(float(q[0]), 4),
        "cociente_p50": round(float(q[1]), 4),
        "cociente_p90": round(float(q[2]), 4),
        "a_p50_ms": round(statistics.median(abs_a), 4),
        "b_p50_ms": round(statistics.median(abs_b), 4),
        "rondas": rondas,
    }


# --- criterio B: ¿cuánto cuesta, contra qué? --------------------------------


def coste() -> dict:
    """El coste de la física, pareado contra un `sim` real del motor.

    El ancla no es un número heredado de otro proceso: se mide el `sim` del
    motor **en el mismo proceso y en la misma ronda** que la física.
    """
    from benchmarks._escena_pared import poblar

    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.runtime import Engine

    filas = []
    for regimen in ("permanente", "apelotonado"):
        for n in (2_000, 3_000, 5_000, 20_000):
            engine = Engine(
                EngineConfig(app_name="s16", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
                headless=True,
            )
            from benchmarks._escena_pared import mover_recto

            engine.add_system(mover_recto)
            engine.start(scene=lambda w, n=n: poblar(w, n, MUNDO))
            base = _escena(n, regimen)
            w = _mundo(n)
            copia_a = base.copy()
            copia_b = base.copy()
            # Calentar: la primera llamada crece los buffers y compila caminos.
            for _ in range(3):
                w.step(copia_a.copy())
            cand = w.step(base.copy()).pares_candidatos

            def brazo_fisica(w=w, base=base, copia=copia_a):
                copia[:] = base
                t = time.perf_counter()
                w.step(copia)
                return time.perf_counter() - t

            def brazo_sim(engine=engine):
                t = time.perf_counter()
                engine.step(1 / 60, tick=True)
                return time.perf_counter() - t

            # CONTROL NULO PRIMERO. Si esto no aterriza cerca de 1,0, el banco
            # no mide nada y el pareado de abajo no significa nada.
            def brazo_fisica_b(w=w, base=base, copia=copia_b):
                copia[:] = base
                t = time.perf_counter()
                w.step(copia)
                return time.perf_counter() - t

            nulo = _pareado(brazo_fisica, brazo_fisica_b)
            contra_sim = _pareado(brazo_fisica, brazo_sim)
            engine.close()
            filas.append(
                {
                    "regimen": regimen,
                    "agentes": n,
                    "pares_candidatos": cand,
                    "nulo_fisica_vs_fisica": nulo,
                    "fisica_vs_sim": contra_sim,
                    "fisica_p50_ms": contra_sim["a_p50_ms"],
                    "sim_p50_ms": contra_sim["b_p50_ms"],
                }
            )
    return {"criterio": "B", "filas": filas}


# --- criterio D y §4.4: el residuo contra las pasadas -----------------------


def residuo() -> dict:
    """De aquí sale el «3 pasadas», y de aquí sale que no es universal."""
    filas = []
    for regimen in ("permanente", "apelotonado"):
        for n in (2_000, 5_000):
            for pasadas in (1, 2, 3, 5, 8):
                pos = _escena(n, regimen)
                w = _mundo(n, pasadas=pasadas)
                peor = 0.0
                sobre = 0
                inicial = 0.0
                # WARMUP. El criterio D se evalúa «sobre los frames ≥ warmup», y
                # la primera versión de este banco no lo implementaba: el peor
                # frame era **siempre el frame 0** —el solape con que nace la
                # escena— así que la curva mesetaba en 0,21 con 2, 3, 5 y 8
                # pasadas y parecía que la relajación no convergía. Medía la
                # condición inicial, no el solver.
                for f in range(WARMUP_RESIDUO + FRAMES):
                    w.step(pos)
                    # El BARATO por frame, que es lo que el criterio prescribe:
                    # el honesto es O(m²) y ponerlo en el bucle multiplica el
                    # banco por veinte. El honesto va al final, como contraste.
                    p, s = w.penetracion_residual(pos)
                    if f == 0:
                        inicial = p
                    if f < WARMUP_RESIDUO:
                        continue
                    peor = max(peor, p)
                    sobre = max(sobre, s)
                honesto, _ = w.penetracion_honesta(pos)
                filas.append(
                    {
                        "regimen": regimen,
                        "agentes": n,
                        "pasadas": pasadas,
                        # En fracción del diámetro: un umbral absoluto significa
                        # cosas distintas según el radio.
                        "peor_frame_frac_diametro": round(peor / DIAMETRO, 5),
                        "tras_frame_0_frac_diametro": round(inicial / DIAMETRO, 5),
                        "honesto_final_frac_diametro": round(honesto / DIAMETRO, 5),
                        "pares_sobre_tolerancia_max": sobre,
                    }
                )
    return {"criterio": "D/§4.4", "tolerancia_frac_diametro": 0.02, "filas": filas}


# --- criterio E: la cota y su fallback --------------------------------------


def cota() -> dict:
    """Absorbente contra rotatoria, con la cota dimensionada a la carga medida.

    La política «los primeros N» es la que sale sola y es la que mata: el
    fallback de la Fase 6 era absorbente y mató la colonia en el frame 1213 de
    2.500 con la conservación intacta.
    """
    filas = []
    for regimen in ("permanente", "apelotonado"):
        n = 5_000
        pos0 = _escena(n, regimen)
        # p90 de la carga candidata, medido y no elegido.
        sonda = _mundo(n)
        p = pos0.copy()
        cargas = [sonda.step(p).pares_candidatos for _ in range(30)]
        p90 = int(np.percentile(cargas, 90))
        for nombre, cota_valor in (("holgada_p90", p90), ("apretada_mitad", max(p90 // 2, 1))):
            for politica in ("rotatoria", "absorbente"):
                pos = pos0.copy()
                w = _mundo(n, cota=cota_valor)
                if politica == "absorbente":
                    # El saboteador: congelar la rotación reproduce «los
                    # primeros N» sin tocar el resto del camino.
                    w._rot = 0
                racha_max = 0
                alcanzada = 0
                for _ in range(FRAMES):
                    if politica == "absorbente":
                        w._rot = 0
                    s = w.step(pos)
                    racha_max = max(racha_max, s.racha_max)
                    alcanzada += int(s.cota_alcanzada)
                pen, sobre = w.penetracion_residual(pos)
                filas.append(
                    {
                        "regimen": regimen,
                        "agentes": n,
                        "cota": nombre,
                        "cota_pares": cota_valor,
                        "carga_p90": p90,
                        "politica": politica,
                        "frames_con_cota_alcanzada": alcanzada,
                        "racha_max_frames": racha_max,
                        "viola_E": racha_max >= 2,
                        "residuo_final_frac_diametro": round(pen / DIAMETRO, 5),
                        "pares_sobre_tolerancia": sobre,
                    }
                )
    return {"criterio": "E", "filas": filas}


# --- criterio F: asignación por frame ---------------------------------------


def asignacion() -> dict:
    """`reset_peak()` **dentro del bucle**, más el neto al lado.

    El crecimiento del pico sobre la corrida entera no es una medida válida: es
    invariante en el número de frames —48.552 B tanto para 1 frame como para
    10.000 que asignan 480 MB— así que un instrumento construido sobre él no
    puede distinguir una física limpia de una que asigna en cada paso.
    """
    filas = []
    for regimen in ("permanente", "apelotonado"):
        for n in (2_000, 5_000):
            pos = _escena(n, regimen)
            w = _mundo(n)
            for _ in range(5):  # calentar: los buffers crecen una vez
                w.step(pos)
            tracemalloc.start()
            base = tracemalloc.get_traced_memory()[0]
            picos = []
            for _ in range(200):
                tracemalloc.reset_peak()
                w.step(pos)
                picos.append(tracemalloc.get_traced_memory()[1])
            neto = tracemalloc.get_traced_memory()[0] - base
            tracemalloc.stop()
            # El control nulo del techo: un frame con la física en `pass`.
            tracemalloc.start()
            nulos = []
            nulos: list[int] = []
            nulos = [
                (tracemalloc.reset_peak(), tracemalloc.get_traced_memory()[1])[1] for _ in range(50)
            ]
            tracemalloc.stop()
            filas.append(
                {
                    "regimen": regimen,
                    "agentes": n,
                    "pico_por_frame_p50_B": int(statistics.median(picos)),
                    "pico_por_frame_p90_B": int(np.percentile(picos, 90)),
                    "pico_por_frame_max_B": int(max(picos)),
                    "neto_sobre_200_frames_B": int(neto),
                    "nulo_pico_p50_B": int(statistics.median(nulos)),
                }
            )
    return {"criterio": "F", "filas": filas}


# --- criterio G: el sabotaje ------------------------------------------------


def sabotaje() -> dict:
    """Corrupciones sembradas y saboteadores estructurales.

    Dos familias, y hacen falta las dos:

    - **Corrupciones sembradas**: la física sigue pareciendo física pero está
      mal. El criterio tiene que separarlas de la sana por **al menos 2×** en el
      estadístico que usa; si no, no cuenta como cazada. El factor 0,5 perdido
      —una de las dos que el diseño proponía— da 0,96× en el residuo, o sea
      ligeramente *mejor* que la sana, y solo se separa por el desplazamiento.
    - **Saboteadores estructurales**: no-op, cero pares, teletransporte. Son los
      que el criterio D suspendía por 0,0000 de penetración antes de las guardas.
    """
    n = 2_000
    sana = _corrida_base(n, lambda w, pos: w.step(pos))
    resultados = [{"variante": "sana", **sana}]
    variantes = {
        "corrupcion_permutacion": lambda: _corrida_permutada(n),
        "corrupcion_factor_doble": lambda: _corrida_factor(n),
        "estructural_noop": lambda: _corrida_noop(n),
        "estructural_cero_pares": lambda: _corrida_cero_pares(n),
        "estructural_teletransporte": lambda: _corrida_teletransporte(n),
    }
    for nombre, fn in variantes.items():
        resultados.append({"variante": nombre, **fn()})

    # El veredicto del criterio G, calculado y no narrado. Se publica la
    # separación en CADA estadístico, porque la lección de esta corrida es que
    # el residuo —que es el estadístico natural— no separa las corrupciones
    # sembradas: hay que decir cuál sí.
    ref_res = abs(sana["residuo_frac_diametro"])
    ref_pares = sana["pares_resueltos_total"]
    veredictos = []
    for r in resultados[1:]:
        sep_residuo = abs(r["residuo_frac_diametro"]) / ref_res if ref_res > 0 else float("inf")
        sep_pares = (
            max(ref_pares / r["pares_resueltos_total"], r["pares_resueltos_total"] / ref_pares)
            if r["pares_resueltos_total"] > 0 and ref_pares > 0
            else float("inf")
        )
        guardas = {
            "residuo_sobre_tolerancia": r["pares_sobre_tolerancia_honesto"]
            > sana["pares_sobre_tolerancia_honesto"],
            "pares_resueltos_separa_2x": sep_pares >= 2.0,
            "fuera_del_mundo": r["agentes_fuera_del_mundo"] > 0,
            "verificadores_divergen": not r["verificadores_coinciden"],
        }
        veredictos.append(
            {
                "variante": r["variante"],
                "separacion_en_residuo_x": (
                    round(sep_residuo, 3) if sep_residuo != float("inf") else None
                ),
                "separa_por_2x_en_residuo": sep_residuo >= 2.0,
                "separacion_en_pares_resueltos_x": round(sep_pares, 1)
                if sep_pares != float("inf")
                else None,
                "guardas_que_la_cazan": [k for k, v in guardas.items() if v],
                "cazada": any(guardas.values()),
            }
        )
    return {
        "criterio": "G",
        "corridas": resultados,
        "veredictos": veredictos,
        "todas_cazadas": all(v["cazada"] for v in veredictos),
    }


def _corrida_base(n, paso, *, clase=None):
    pos = _escena(n, "permanente")
    w = _mundo(n) if clase is None else _mundo(n, clase=clase)
    resueltos = 0
    desp = 0.0
    for _ in range(60):
        s = paso(w, pos)
        if s is not None:
            resueltos += s.pares_resueltos
            desp = max(desp, s.desplazamiento_max)
    pen, sobre = w.penetracion_residual(pos)
    # El honesto AL LADO del barato, siempre. Su divergencia es el instrumento
    # que caza una broad phase corrompida, que es ciega para el barato.
    pen_h, sobre_h = w.penetracion_honesta(pos)
    return {
        "residuo_frac_diametro": round(pen / DIAMETRO, 5),
        "pares_sobre_tolerancia": sobre,
        "residuo_honesto_frac_diametro": round(pen_h / DIAMETRO, 5),
        "pares_sobre_tolerancia_honesto": sobre_h,
        "verificadores_coinciden": abs(pen - pen_h) <= 1e-4,
        "pares_resueltos_total": resueltos,
        "desplazamiento_max": round(desp, 5),
        "agentes_fuera_del_mundo": int(np.count_nonzero(np.abs(pos[:, [0, 2]]) > MUNDO + 10)),
    }


class _MundoPermutado(CollisionWorld):
    """Corrupción (i): la lista de pares sale permutada.

    Sigue pareciendo física —el mismo número de pares, el mismo coste, el mismo
    perfil— pero separa a los agentes equivocados. Es la corrupción que el
    diseño propone sembrar en primer lugar, y la razón es que ningún contador
    agregado la ve: solo la ve un criterio que mire la penetración residual.
    """

    _rng_perm = np.random.default_rng(0)

    def _expandir(self, n, cuantos):
        i, j = super()._expandir(n, cuantos)
        return (i, self._rng_perm.permutation(j)) if len(i) else (i, j)


class _MundoSinPares(CollisionWorld):
    """Saboteador estructural: la broad phase no devuelve nada."""

    def _expandir(self, n, cuantos):
        vacio = np.empty(0, dtype=np.int32)
        return vacio, vacio


def _corrida_permutada(n):
    return _corrida_base(n, lambda w, pos: w.step(pos), clase=_MundoPermutado)


def _corrida_factor(n):
    """El factor 0,5 perdido: cada lado se mueve el solape entero, no la mitad.

    Se siembra duplicando el desplazamiento del paso en vez de editar el solver:
    es equivalente y no exige tocar el módulo bajo prueba, que es justo lo que
    un sabotaje debe evitar para no acabar probándose a sí mismo.
    """

    def paso(w, pos):
        antes = pos.copy()
        s = w.step(pos)
        pos += pos - antes
        return s

    return _corrida_base(n, paso)


def _corrida_noop(n):
    return _corrida_base(n, lambda w, pos: None)


def _corrida_cero_pares(n):
    return _corrida_base(n, lambda w, pos: w.step(pos), clase=_MundoSinPares)


def _corrida_teletransporte(n):
    def paso(w, pos):
        pos[:, 0] = 620.0
        pos[:, 2] = 620.0
        return None

    return _corrida_base(n, paso)


def main() -> dict:
    solo = sys.argv[sys.argv.index("--solo") + 1] if "--solo" in sys.argv else None
    bloques = {
        "coste": coste,
        "residuo": residuo,
        "cota": cota,
        "asignacion": asignacion,
        "sabotaje": sabotaje,
    }
    salida = {"banco": "s16_fisica", "radio": RADIO, "diametro": DIAMETRO}
    for nombre, fn in bloques.items():
        if solo and nombre != solo:
            continue
        salida[nombre] = fn()
    print(json.dumps(salida, indent=2))
    return salida


if __name__ == "__main__":
    main()
