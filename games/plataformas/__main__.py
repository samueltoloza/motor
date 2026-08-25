"""El slice de la Fase 20 — subsistema 69, criterio `S10`.

    uv run python -m games.plataformas --headless
    uv run python -m games.plataformas --headless --frames 600

**Este es el criterio que manda sobre los demás.** El modo de fallo mejor
documentado de este proyecto es entregar un subsistema que ningún producto
ejercita: el subsistema 48 pasó **cuatro fases en verde emitiendo 0 deltas**, con
un criterio cuyo rango dinámico era del 0,14 %. Y el diseño v1 de esta fase pedía
para `S10` que «cada subsistema tenga un llamante en el ejecutable» — que es
justo lo que el 48 tenía.

Por eso aquí cada subsistema publica un **observable con suelo distinto de cero**
y su umbral está escrito abajo, antes de correr. No basta con que el código se
llame: tiene que producir algo.

## Lo que este slice NO hace, y por qué

**No dibuja.** La Fase 20 es superficies, no render: ninguno de sus seis
subsistemas es de dibujo, y montar mallas de render, materiales y pases para
enseñar el nivel sería trabajo de otra fase colado en ésta. El slice corre la
simulación completa —colisión, movimiento, plataformas, cámara y sonido— y
publica lo que cada pieza produjo. La cámara entrega `eye`/`target` de verdad;
lo que falta es alguien que los use para pintar.

**No usa `ScalarCollider`.** Es el camino de Python puro que salva el
presupuesto a M pequeña —×21,7 a M=1— y aquí no tiene llamante, porque
`DynamicWorld` no tiene variante escalar y el nivel tiene plataforma móvil. Es
deuda declarada de esta fase, no un olvido: el slice corre por el camino de numpy
con M=1, que es el régimen caro. Con `M_MOVE = 16` cabe igualmente, pero el
número que `S6` publique será el del camino equivocado para un jugador solo.
"""

import pathlib
import sys
import tempfile

import numpy as np

from engine.audio import FRECUENCIA, AudioRing, Mixer, NullDevice, Voice, load_wav, save_wav
from engine.camera import FollowCamera
from engine.collision import (
    BODY_RADIUS,
    DT,
    CollisionMesh,
    DynamicMesh,
    DynamicWorld,
    TriangleGrid,
    find_ceiling,
    find_floor,
    find_walls,
    rigid,
)
from games.plataformas.nivel import EXTENT, build_level, build_platform

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Umbrales de `S10`, **escritos antes de correr**. Cada uno es el suelo distinto
#: de cero de un subsistema: por debajo, esa pieza no produjo nada y la fase no
#: puede decir que la entregó.
UMBRALES = {
    "63_64_frames_con_suelo": 400,
    "64_pares_de_pared": 40,
    "64_frames_con_techo": 60,
    "65_contactos_resueltos": 1000,
    "66_metros_transportados": 1.0,
    "67_frames_camara_acortada": 20,
    "68_bloques_con_audio": 100,
}

#: **Tres de estos siete observables se reescribieron tras la revisión**, porque
#: medían lo que el guion escribía y no lo que el motor hacía. La demostración
#: fue constructiva y no admite discusión:
#:
#: - `66` acumulaba `abs(offset - previo)`, o sea **la traslación que el guion le
#:   da a la plataforma**. Con `transport()` sustituido por `return positions`
#:   —transporte completamente muerto— el observable salía **idéntico bit a bit**
#:   y `S10` pasaba en verde. Ahora lo publica el motor: metros que de verdad
#:   desplazó el transporte, y valen cero si no desplaza.
#: - `65` era `k × frames`, una constante. Con el bucle de subpasos reducido a
#:   una sola iteración seguía dando 2.400. Ahora cuenta **contactos resueltos**.
#: - `68` contaba empujes al anillo, o sea ocupación contra el reloj de pared: con
#:   el decodificador devolviendo **silencio** daba 845 y pasaba. Ahora cuenta
#:   bloques **con energía**, que es lo que el decodificador produce o no.

#: Lo que el criterio N1 exige a todo lo que publica un veredicto: **declarar sus
#: puertas**. Se derivan de `UMBRALES` a propósito y no se copian a mano —copiarlas
#: dejaría dos sitios que pueden separarse, que es justo el defecto que
#: `test_el_umbral_declarado_es_el_que_el_banco_usa` existe para cazar.
#:
#: **Ninguna es de tiempo, y eso es deliberado.** Un conteo de frames con suelo o
#: de metros transportados no depende de la máquina, así que no necesita
#: denominador ni sufre la deriva térmica que obliga a `S6` a esperar a tenerla
#: quieta. `S10` mide que el producto **produzca**, no que corra rápido.
PUERTAS = {
    clave: {
        "magnitud": "distancia" if clave.endswith("transportados") else "conteo",
        "denominador": None,
        "umbral": umbral,
    }
    for clave, umbral in UMBRALES.items()
}

GRAVEDAD = -18.0
VELOCIDAD = 6.0
SALTO = 8.0

#: Recorrido guionizado. No hay input en headless, y el guion es el que hace que
#: el criterio ejerza algo: si el cuerpo se queda quieto en mitad del nivel,
#: `S10` pasa en verde sin que ninguna pieza produzca nada.
RUTA = [
    (18.0, 10.0),  # sube la rampa
    (37.0, 10.0),  # choca con la pared este
    (11.0, 11.0),  # bajo el voladizo: techo encima
    (20.0, 30.0),  # hacia la plataforma móvil
]

#: Dónde vive la plataforma y cuánto recorre.
PLATAFORMA_CENTRO = np.array([20.0, 0.9, 30.0])
PLATAFORMA_RECORRIDO = 3.0

#: Frames como mucho por tramo de la ruta. El guion avanza **por llegada** y
#: no repartiendo los frames a partes iguales: con el reparto fijo, el último
#: tramo eran 23 metros en 180 frames a 6 m/s y el cuerpo no llegaba nunca a
#: la plataforma — el observable del subsistema 66 salía **0,0 m** y `S10`
#: suspendía por el guion, no por el motor.
FRAMES_POR_TRAMO = 220


def _frames() -> int:
    if "--frames" not in sys.argv:
        return 1200
    i = sys.argv.index("--frames") + 1
    if i >= len(sys.argv):
        raise SystemExit("--frames necesita un número: `--frames 600`")
    return int(sys.argv[i])


def _pista_de_audio(carpeta: pathlib.Path) -> np.ndarray:
    """Genera un WAV, lo escribe y **lo vuelve a leer**.

    Escribir y leer, y no sintetizar en memoria, es lo que hace que el
    subsistema 68 tenga llamante de verdad: un array de numpy pasado a `Voice`
    ejercita el mezclador de la Fase 10, no el decodificador de ésta.
    """
    n = FRECUENCIA  # un segundo, en bucle
    t = np.arange(n, dtype=np.float32) / FRECUENCIA
    onda = (0.25 * np.sin(2 * np.pi * 220.0 * t) * np.exp(-2.0 * (t % 0.5))).astype(np.float32)
    ruta = carpeta / "paso.wav"
    save_wav(ruta, onda)
    cargada, rate = load_wav(ruta)
    assert rate == FRECUENCIA
    return cargada


def correr(frames: int, *, verbose: bool = True) -> dict:
    """Ejecuta el slice y devuelve los observables de `S10`."""
    mundo_estatico = TriangleGrid(CollisionMesh(*build_level()), cell_size=1.5)
    plataforma_grid = TriangleGrid(CollisionMesh(*build_platform()), cell_size=1.25)
    plataforma = DynamicMesh(plataforma_grid, source_id=1, transform=rigid(None, PLATAFORMA_CENTRO))

    mundo = DynamicWorld(mundo_estatico)
    mundo.add(plataforma)

    camara = FollowCamera(distance=6.0)
    p = np.array([[6.0, 1.0, 10.0]], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    camara.reset(p[0])

    with tempfile.TemporaryDirectory() as tmp:
        onda = _pista_de_audio(pathlib.Path(tmp))
    anillo = AudioRing()
    dispositivo = NullDevice(anillo)
    mezclador = Mixer()
    voz = Voice(onda, azimut=0.0, bucle=True)
    mezclador.add(voz)

    obs = {k: 0 for k in UMBRALES}
    obs["66_metros_transportados"] = 0.0
    stats_mov: dict = {}
    tramo = 0
    frames_en_tramo = 0
    suelo_min, suelo_max = float("inf"), float("-inf")

    # Cebar el anillo antes de abrir el flujo: sin esto los primeros underruns
    # miden el arranque y no el motor. Medido en la Fase 10: 4 de 225 bloques.
    while anillo.push(mezclador.mezclar()):
        pass

    dispositivo.start()
    try:
        for frame in range(frames):
            t = frame * DT

            # --- guion de movimiento -------------------------------------
            # El último objetivo **persigue a la plataforma**: es una diana que
            # se mueve, y apuntar a donde estaba es no subirse nunca.
            if tramo >= len(RUTA):
                destino = (float(plataforma.transform[0, 3]), float(plataforma.transform[2, 3]))
            else:
                destino = RUTA[tramo]
            hacia = np.array([destino[0] - p[0, 0], 0.0, destino[1] - p[0, 2]])
            dist = float(np.linalg.norm(hacia))
            if dist > 0.3:
                hacia /= dist
                v[0, 0], v[0, 2] = hacia[0] * VELOCIDAD, hacia[2] * VELOCIDAD
            else:
                v[0, 0] = v[0, 2] = 0.0
            frames_en_tramo += 1
            if tramo < len(RUTA) and (dist < 1.2 or frames_en_tramo >= FRAMES_POR_TRAMO):
                tramo += 1
                frames_en_tramo = 0
            # Saltar: a intervalos, y **al pie de la plataforma**. Lo segundo no
            # es un truco del banco, es lo que haría un jugador: caminar hacia
            # una plataforma elevada choca con su canto, y el cuerpo se quedaba a
            # y=0,5 con el subsistema 66 publicando 0,0 m transportados. El motor
            # ya sostenía y transportaba bien —soltado encima, el cuerpo se apoya
            # a y=1,400 y viaja con ella—; lo que faltaba era subirse.
            apoyado = abs(float(v[0, 1])) < 0.6
            al_pie = tramo >= len(RUTA) and dist < 3.5 and float(p[0, 1]) < PLATAFORMA_CENTRO[1]
            if apoyado and (frame % 45 == 0 or al_pie):
                v[0, 1] = SALTO

            # --- la plataforma va y viene --------------------------------
            offset = PLATAFORMA_RECORRIDO * float(np.sin(t * 0.7))
            plataforma.set_transform(rigid(None, PLATAFORMA_CENTRO + np.array([offset, 0.0, 0.0])))

            p, v = mundo.step(p, v, dt=DT, gravity=GRAVEDAD, stats=stats_mov)
            obs["65_contactos_resueltos"] += stats_mov.get("contacts_resolved", 0)
            obs["66_metros_transportados"] += stats_mov.get("transported", 0.0)

            # --- consultas del cuerpo ------------------------------------
            altura, indice = find_floor(mundo_estatico, p, max_drop=4.0)
            if indice[0] >= 0:
                obs["63_64_frames_con_suelo"] += 1
                # El rango de alturas visitadas distingue «recorrió el nivel» de
                # «anduvo por un plano»: sin él, un guion que se quedara en la
                # zona llana produciría los mismos 1.191 frames con suelo sin
                # haber ejercido ni la rampa ni el voladizo.
                suelo_min = min(suelo_min, float(altura[0]))
                suelo_max = max(suelo_max, float(altura[0]))
            _techo, techo_i = find_ceiling(mundo_estatico, p, max_rise=6.0)
            if techo_i[0] >= 0:
                obs["64_frames_con_techo"] += 1
            pares, _ = find_walls(mundo_estatico, p, BODY_RADIUS)
            obs["64_pares_de_pared"] += len(pares)

            # --- cámara ---------------------------------------------------
            camara.update(p[0], yaw=t * 0.35, pitch=0.3, dt=DT, grid=mundo_estatico)

            # --- audio ----------------------------------------------------
            # **Energía, no empujes.** Contar `push` con hueco medía ocupación
            # del anillo contra el reloj de pared, y pasaba con el decodificador
            # devolviendo silencio.
            bloque = mezclador.mezclar()
            if float(np.abs(bloque).sum()) > 0.0:
                obs["68_bloques_con_audio"] += 1
            anillo.push(bloque)

            if not np.all(np.isfinite(p)):
                raise SystemExit(f"frame {frame}: la posición dejó de ser finita ({p})")
    finally:
        dispositivo.stop()

    obs["67_frames_camara_acortada"] = camara.shortened_frames
    obs["_frames"] = frames
    obs["_posicion_final"] = tuple(float(c) for c in p[0])
    obs["_bloques_consumidos"] = dispositivo.bloques_consumidos
    obs["_underruns"] = anillo.underruns
    obs["_camara_pegada"] = camara.close_frames
    obs["_relieve_recorrido"] = (suelo_max - suelo_min) if suelo_max > suelo_min else 0.0
    obs["_dentro_del_recinto"] = bool(
        -BODY_RADIUS <= p[0, 0] <= EXTENT + BODY_RADIUS
        and -BODY_RADIUS <= p[0, 2] <= EXTENT + BODY_RADIUS
    )

    if verbose:
        _publicar(obs)
    return obs


def _publicar(obs: dict) -> None:
    print(f"\nslice de plataformas · {obs['_frames']} frames")
    print(f"  posición final {obs['_posicion_final']} · dentro {obs['_dentro_del_recinto']}")
    print("  observables de S10 (valor / umbral):")
    ancho = max(len(k) for k in UMBRALES)
    for clave, umbral in UMBRALES.items():
        valor = obs[clave]
        marca = "OK " if valor >= umbral else "BAJO"
        print(f"    {marca} {clave:<{ancho}}  {valor!s:>10} / {umbral}")
    print(
        f"  informativos: bloques consumidos {obs['_bloques_consumidos']} · "
        f"underruns {obs['_underruns']} · cámara pegada {obs['_camara_pegada']} frames · "
        f"relieve recorrido {obs['_relieve_recorrido']:.2f} m"
    )


def main() -> int:
    obs = correr(_frames())
    faltan = [k for k, umbral in UMBRALES.items() if obs[k] < umbral]
    if faltan:
        print(f"\nS10 NO SUPERADO: {len(faltan)} observables por debajo de su umbral: {faltan}")
        return 1
    print("\nS10 superado: los seis subsistemas produjeron por encima de su suelo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
