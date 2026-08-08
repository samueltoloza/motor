"""Gargantua — el arnés: monta, dibuja, mide y publica.

    python -m games.gargantua                  # corre y publica el JSON
    python -m games.gargantua --sabotajes      # las tres corrupciones (criterio G)
    python -m games.gargantua --pasos 256 --fraccion 0.5

**Todo criterio de esta fase necesita ventana.** No existe `GraphicsContext` sin
superficie en esta RHI, y el diseño lo declara: se mide *offscreen con la ventana
abierta*, que no es lo mismo que headless. El JSON publica `frames_sin_present`
para que se vea que la corrida presentó de verdad.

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
from games.gargantua import gargantua as g
from games.gargantua import medir

# Tamaño de ventana por defecto. Se puede subir con --ancho/--alto; el coste de
# GPU crece con los píxeles RENDERIZADOS, que son ancho×alto×fracción².
ANCHO, ALTO = 1280, 720
FRAMES = 240
WARMUP = 40
DT = 1.0 / 60.0


def _arg(nombre: str, defecto):
    if nombre in sys.argv:
        return type(defecto)(sys.argv[sys.argv.index(nombre) + 1])
    return defecto


def _escena(world: World) -> None:
    """Vacía: Gargantua no consume el ECS. Es un pase de pantalla completa."""


def corrida(*, modo: int, pasos: int, phi_max: float, fraccion: float, frames: int) -> dict:
    from engine.platform import WindowConfig

    engine = Engine(
        EngineConfig(app_name="gargantua", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="Gargantua", width=ANCHO, height=ALTO),
        headless=False,
    )
    feature = g.armar(
        engine,
        ancho=ANCHO,
        alto=ALTO,
        fraccion=fraccion,
        pasos=pasos,
        phi_max=phi_max,
        modo=modo,
    )
    engine.start(scene=_escena)

    gpu_por_pase: dict[str, list[float]] = {}
    p2p: list[float] = []
    cpu: list[float] = []
    sin_present = 0
    marca = None
    presento = False
    img = None
    try:
        for i in range(frames + WARMUP):
            if engine.window is not None and engine.window.should_close:
                break
            feature.avanzar(DT)
            stats = engine.step(DT, tick=True)
            ahora = time.perf_counter()
            anterior, marca = marca, ahora
            presento_antes, presento = presento, stats.draws > 0
            lote = engine.gfx.drain_gpu_timings()
            if i < WARMUP:
                continue
            if not presento:
                sin_present += 1
                continue
            for muestra in lote:
                for etiqueta, ms in muestra.ms.items():
                    gpu_por_pase.setdefault(etiqueta, []).append(ms)
            if anterior is not None and presento_antes:
                p2p.append((ahora - anterior) * 1e3)
                cpu.append(stats.python_total_ms)
            if i == frames + WARMUP - 1:
                img = feature.target.read().copy()
        adaptador = engine.gfx.adapter.name
    finally:
        engine.close()

    return {
        "adaptador": adaptador,
        "modo": modo,
        "pasos": pasos,
        "phi_max_pi": round(phi_max / math.pi, 3),
        "fraccion": fraccion,
        "nativo": f"{feature.target.width}x{feature.target.height}",
        "frames_medidos": len(p2p),
        "frames_sin_present": sin_present,
        "gpu_ms": {k: round(float(np.median(v)), 4) for k, v in sorted(gpu_por_pase.items()) if v},
        "p2p_p50_ms": round(statistics.median(p2p), 4) if p2p else None,
        "p2p_p99_ms": round(float(np.percentile(p2p, 99)), 4) if p2p else None,
        "cpu_p50_ms": round(statistics.median(cpu), 4) if cpu else None,
        "_img": img,
    }


def _criterios(img: np.ndarray, fraccion: float) -> dict:
    """A, B1 y B2 sobre el fotograma nativo, antes del upscale."""
    salida: dict = {}
    try:
        med = medir.radio_sombra_rs(
            img,
            fov_escala=g.FOV_ESCALA,
            distancia=g.DISTANCIA_CAMARA,
            rs=g.RS,
        )
        salida["A_radio_rs"] = round(med["radio_rs"], 4)
        salida["A_teorico_rs"] = round(med["teorico_rs"], 4)
        salida["A_desviacion_pct"] = round(med["desviacion_pct"], 4)
        salida["A_medio_pixel_pct"] = round(med["medio_pixel_pct"], 4)
        salida["A_dispersion_px"] = round(med["dispersion_px"], 3)
        salida["A_azimutes_con_borde"] = med["azimutes_con_borde"]
        # GUARDIAN DE CUANTIZACION. El estimador no puede resolver mejor que
        # medio pixel, y a 720p ese medio pixel vale 0,476 % del criterio.
        # Medido: la desviacion cae de +0,669 % a +0,190 % al duplicar la
        # resolucion de medida y NO baja mas a 3x -- o sea que a resolucion de
        # entrega se estaba leyendo el aparato y no la fisica. Sin esta bandera,
        # ese 0,669 % se publica como error del shader.
        salida["A_limitado_por_cuantizacion"] = bool(
            abs(med["desviacion_pct"]) < med["medio_pixel_pct"] * 1.5
        )
        radio_px = med["radio_px"]
        radio_valido = True
    except medir.MedicionInvalida as exc:
        salida["A_radio_rs"] = None
        salida["A_error"] = str(exc)
        # El radio de respaldo existe para que el resto del codigo no reviente,
        # pero B1 y B2 se calculan SOBRE EL RADIO DE LA SOMBRA: con uno
        # inventado publican numeros que parecen medidas y no lo son. La
        # revision construyo dos imagenes que difieren en UN PIXEL y que con
        # este camino se declaraban «cazada» por separacion 4,848x.
        radio_px = min(img.shape[:2]) / 6.0
        radio_valido = False
    # El sesgo del propio aparato, medido sobre un disco de radio conocido con
    # oclusión. Va en su PROPIO try: si la calibración falla, lo que se pierde es
    # la corrección, no la medida — la primera versión metía las dos en el mismo
    # bloque y un fallo del control anulaba el número bueno.
    try:
        cal = medir.calibrar_estimador(radio_px, img.shape[0], img.shape[1])
        salida["A_sesgo_aparato_pct"] = cal["sesgo_pct"]
        salida["A_sesgo_por_percentil"] = cal["sesgo_por_percentil"]
        # Si el barrido de percentil es plano, el control no puede fallar y su
        # cero no significa nada. Se publica, no se esconde.
        salida["A_control_vivo"] = cal["vivo"]
        if salida.get("A_radio_rs") is not None:
            salida["A_desviacion_corregida_pct"] = round(
                salida["A_desviacion_pct"] - cal["sesgo_pct"], 4
            )
    except medir.MedicionInvalida as exc:
        salida["A_sesgo_aparato_pct"] = None
        salida["A_sesgo_error"] = str(exc)
    if not radio_valido:
        # Sin radio valido no hay B1 ni B2. `sep()` ya trata None como «no
        # obtenido», asi que el criterio G dira «no cazada» en vez de mentir.
        salida["B1_contraste"] = None
        salida["B2_lateralidad"] = None
        salida["B_error"] = "sin radio de sombra valido: B1 y B2 no son medibles"
        return salida
    salida["B1_contraste"] = round(medir.contraste_radial(img, radio_sombra_px=radio_px), 3)
    # B2 restringido a r < 4,5 r_s, y la conversion pasa por el radio de la
    # sombra medido (2,598 r_s), no por una fraccion inventada: sobre el disco
    # entero el margen del sabotaje cae a ~2,4x, a un pelo del umbral del 2x.
    r45 = radio_px * (4.5 / medir.SOMBRA_TEORICA_RS)
    salida["B2_lateralidad"] = round(medir.lateralidad(img, radio_interior_px=r45), 4)
    salida["B2_radio_px"] = round(r45, 1)
    return salida


def contencion(*, frames: int = 200) -> dict:
    """**Criterio E**: qué le hace a la CPU una GPU saturada, en una iGPU.

    Protocolo, escrito antes de medir y tal como §5.3 del diseño lo fija:

    (a) el estadístico es el **tiempo de CPU de la simulación** con
        `perf_counter` alrededor del sistema, NO el reloj de pared del frame,
        que está gobernado por vsync y no se movería;
    (b) la alternancia es **por bloques con barrera de GPU en medio** —cerrar el
        Engine vacía la cola—, y eso **rompe el «muestra a muestra» de
        Constitución §4.2**. Se hace igualmente porque la alternativa es peor: a
        3-13 ms de GPU, el trabajo del frame N sigue en vuelo durante el N+1, así
        que una rama contaminaría a la otra. **La magnitud de esa contaminación
        no está medida** y sigue siendo hipótesis;
    (c) «sin Gargantua» corre **con la ventana viva y presentando igual**:
        comparar contra headless mediría la ausencia de vsync, no la contención.
    """
    from benchmarks._escena_pared import Material, Pos, material_liso, poblar

    from engine.physics import CollisionWorld
    from engine.platform import WindowConfig
    from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh

    n = 1_000
    rng = np.random.default_rng(7)
    base = np.zeros((n, 3), dtype=np.float32)
    xy = rng.uniform(-110.0, 110.0, (n, 2))
    base[:, 0] = xy[:, 0]
    base[:, 2] = xy[:, 1]

    def rama(con_gargantua: bool) -> dict:
        engine = Engine(
            EngineConfig(app_name="garg-e", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="contencion", width=ANCHO, height=ALTO),
            headless=False,
        )
        if con_gargantua:
            g.armar(engine, ancho=ANCHO, alto=ALTO)
        # Las DOS ramas dibujan la misma escena base. No es decorativo: sin ella
        # la rama «sin Gargantua» no emite un solo draw, `stats.draws` vale 0 en
        # los 200 frames y el guardián de presentación la descarta entera. El
        # guardián confunde «no presentó» con «no dibujó nada», y con features
        # que siempre dibujan —todas las fases anteriores— esa diferencia no se
        # notaba.
        materiales = MaterialTable(engine.gfx)
        materiales.add(material_liso((180, 180, 190)))
        engine.add_feature(
            InstancedMeshFeature(
                engine.gfx,
                cube_mesh(),
                Pos,
                material_component=Material,
                materials=materiales,
            )
        )
        engine.start(scene=lambda w: poblar(w, 8, 20.0))
        mundo = CollisionWorld(
            origin=(-120.0, -120.0),
            extent=(240.0, 240.0),
            radio=0.5,
            capacidad=n,
            cota_pares=10**9,
        )
        pos = base.copy()
        for _ in range(5):
            mundo.step(pos)
        muestras, sin_present = [], 0
        try:
            for i in range(frames + WARMUP):
                stats = engine.step(DT, tick=True)
                pos[:] = base
                t0 = time.perf_counter()
                mundo.step(pos)
                cpu_ms = (time.perf_counter() - t0) * 1e3
                if i < WARMUP:
                    continue
                if stats.draws <= 0:
                    sin_present += 1
                    continue
                muestras.append(cpu_ms)
        finally:
            engine.close()  # la barrera: vacía la cola de GPU
        return {
            "cpu_sim_p50_ms": round(statistics.median(muestras), 4) if muestras else None,
            "cpu_sim_p90_ms": round(float(np.percentile(muestras, 90)), 4) if muestras else None,
            "frames": len(muestras),
            "frames_sin_present": sin_present,
        }

    # RONDAS CON INVERSION DE ORDEN INTRA-PAR. La primera version corria una
    # sola ronda en el orden fijo nulo/nulo/con/sin: sin dispersion y sin
    # inversion, o sea que el calentamiento y la deriva termica entraban
    # enteros en el cociente y siempre con el mismo signo. La revision
    # adversarial lo marco como «no obtenido con la resolucion declarada».
    # PAR, obligatoriamente. Con 7 rondas alternando, cuatro pares van (con, sin)
    # y tres (sin, con): la inversion NO compensa y queda sesgo posicional. Es el
    # mismo defecto que en el criterio C de la Fase 9, donde mover de 9 a 10
    # rondas llevo el nulo de 1,0659 a 0,9823.
    rondas = 8
    cocientes, nulos, con_ms, sin_ms = [], [], [], []
    for r in range(rondas):
        directo = r % 2 == 0
        if directo:
            a, b = rama(True), rama(False)
        else:
            b, a = rama(False), rama(True)
        na, nb = rama(False), rama(False)
        if None in (a["cpu_sim_p50_ms"], b["cpu_sim_p50_ms"]):
            continue
        cocientes.append(a["cpu_sim_p50_ms"] / max(b["cpu_sim_p50_ms"], 1e-9))
        con_ms.append(a["cpu_sim_p50_ms"])
        sin_ms.append(b["cpu_sim_p50_ms"])
        if None not in (na["cpu_sim_p50_ms"], nb["cpu_sim_p50_ms"]):
            # EL NULO TAMBIEN SE INVIERTE. Antes el cociente era siempre
            # posicion-1 / posicion-2, asi que media el sesgo posicional en vez
            # de cancelarlo: por eso salia 0,9682 en vez de ~1,00, y ese 3,2 %
            # sistematico es del mismo orden que la contencion que se busca.
            x, y = na["cpu_sim_p50_ms"], nb["cpu_sim_p50_ms"]
            nulos.append((x / max(y, 1e-9)) if directo else (y / max(x, 1e-9)))

    def resumen(xs):
        if not xs:
            return None
        a = np.asarray(xs, dtype=np.float64)
        return {
            "p10": round(float(np.percentile(a, 10)), 4),
            "p50": round(float(np.percentile(a, 50)), 4),
            "p90": round(float(np.percentile(a, 90)), 4),
            "n": len(xs),
        }

    cont = resumen(cocientes)
    nulo = resumen(nulos)
    # El criterio solo esta obtenido si el nulo aterriza cerca de 1 y el
    # cociente NO solapa con el: si solapan, lo medido es el ruido del banco.
    obtenido = bool(
        cont
        and nulo
        and abs(nulo["p50"] - 1.0) < 0.10
        and not (cont["p10"] <= nulo["p90"] and nulo["p10"] <= cont["p90"])
    )
    return {
        "criterio": "E",
        "protocolo": (
            "bloques con barrera de GPU (engine.close vacia la cola), "
            f"{rondas} rondas con inversion de orden intra-par; rompe el "
            "muestra-a-muestra de Constitucion 4.2 y se declara"
        ),
        "nulo_sin_vs_sin": nulo,
        "contencion_x": cont,
        # Los crudos. Sin ellos nadie puede recalcular el pareado ni ver el sesgo.
        "crudos_con_ms": [round(x, 5) for x in con_ms],
        "crudos_sin_ms": [round(x, 5) for x in sin_ms],
        "crudos_cocientes": [round(x, 5) for x in cocientes],
        "crudos_nulos": [round(x, 5) for x in nulos],
        "rondas": rondas,
        "cpu_con_gargantua_ms": resumen(con_ms),
        "cpu_sin_gargantua_ms": resumen(sin_ms),
        "obtenido": obtenido,
        "solapa_con_el_nulo": bool(
            cont and nulo and cont["p10"] <= nulo["p90"] and nulo["p10"] <= cont["p90"]
        ),
        "referencia_fase4_x": 4.0,
    }


def main() -> dict:
    global ANCHO, ALTO
    configure_logging()
    ANCHO = _arg("--ancho", ANCHO)
    ALTO = _arg("--alto", ALTO)
    pasos = _arg("--pasos", g.PASOS)
    phi_max = _arg("--phimax", g.PHI_MAX / math.pi) * math.pi
    fraccion = _arg("--fraccion", 1.0)
    frames = _arg("--frames", FRAMES)

    if "--cine" in sys.argv:
        from games.gargantua.cine import PRESETS, fotografia, tiempo_real

        if "--tiempo-real" in sys.argv:
            salida = tiempo_real(
                ancho=ANCHO,
                alto=ALTO,
                frames=frames,
                pasos=pasos,
                phi_max=phi_max,
                muestras_por_posicion=_arg("--muestras", 1),
            )
            print(json.dumps(salida, indent=2))
            return salida

        preset = "1440p"
        for candidato in PRESETS:
            if f"--{candidato}" in sys.argv:
                preset = candidato
        muestras = _arg("--muestras", 0) or None
        salida = fotografia(preset, muestras=muestras)
        print(json.dumps(salida, indent=2))
        return salida

    if "--completo" in sys.argv:
        # El slice con los once subsistemas encima. No mide criterios —cada uno
        # tiene el suyo— sino que demuestra que corren juntos y deja todos sus
        # contadores en un artefacto.
        from games.gargantua._completo_main import correr

        salida = correr(ancho=ANCHO, alto=ALTO, frames=frames, fraccion=fraccion)
        print(json.dumps(salida, indent=2))
        return salida

    modos = [g.SANO]
    if "--sabotajes" in sys.argv:
        modos += [g.SIN_CURVATURA, g.DOPPLER_INVERTIDO, g.SOMBRA_PINTADA]

    nombres = {
        g.SANO: "sana",
        g.SIN_CURVATURA: "sin_curvatura",
        g.DOPPLER_INVERTIDO: "doppler_invertido",
        g.SOMBRA_PINTADA: "sombra_pintada",
    }
    corridas = []
    for modo in modos:
        r = corrida(modo=modo, pasos=pasos, phi_max=phi_max, fraccion=fraccion, frames=frames)
        img = r.pop("_img")
        r["variante"] = nombres[modo]
        if img is not None:
            r.update(_criterios(img, fraccion))
        corridas.append(r)

    salida = {"demo": "gargantua", "corridas": corridas}
    if "--contencion" in sys.argv:
        salida["criterio_E"] = contencion()
    if len(corridas) > 1:
        sana = corridas[0]
        veredictos = []
        for c in corridas[1:]:
            # La regla de la Fase 7: una corrupción que no separa por 2× en el
            # estadístico que el criterio usa NO cuenta como cazada.
            def sep(clave, c=c, sana=sana):
                a, b = sana.get(clave), c.get(clave)
                if a is None or b is None or min(abs(a), abs(b)) < 1e-9:
                    return None
                return round(max(abs(a / b), abs(b / a)), 3)

            ra, rb = sana.get("A_radio_rs"), c.get("A_radio_rs")
            sep_a = None if (ra is None or rb is None) else round(max(ra / rb, rb / ra), 3)
            guardas = {
                "A_radio": bool(sep_a and sep_a >= 2.0),
                "B1_contraste": bool((s := sep("B1_contraste")) and s >= 2.0),
                "B2_lateralidad": bool((s2 := sep("B2_lateralidad")) and s2 >= 2.0),
            }
            veredictos.append(
                {
                    "variante": c["variante"],
                    "separacion_A": sep_a,
                    "separacion_B1": sep("B1_contraste"),
                    "separacion_B2": sep("B2_lateralidad"),
                    "guardas_que_la_cazan": [k for k, v in guardas.items() if v],
                    "cazada": any(guardas.values()),
                }
            )
        salida["criterio_G"] = {
            "veredictos": veredictos,
            "todas_cazadas": all(v["cazada"] for v in veredictos),
        }
    print(json.dumps(salida, indent=2))
    return salida


if __name__ == "__main__":
    main()
