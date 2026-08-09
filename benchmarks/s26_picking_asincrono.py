"""S26 — el picking no bloquea el frame (criterio C22, Fase 11).

C22 mide la **TASA** de bloques de audio perdidos, no la cuenta. El diseño v4
comparaba «18/296 contra 6/379» sin decir cuál era, y la v5 lo fijó: son
**6,1 % contra 1,6 %**.

El criterio: encadenar **cinco** consultas en un frame mantiene la tasa ≤ la de
una sola, con **≥3 repeticiones y dispersión publicada**. Sabotaje: volver al
camino bloqueante reproduce el 6,1 %. Y la latencia añadida en frames es parte
del resultado, no una nota al pie.

## Por qué el audio es el instrumento y no el reloj

Un `read_buffer` bloqueante no se nota en el reloj del frame: la espera se
reparte y el p50 apenas se mueve. Se nota donde hay un plazo duro — el anillo de
audio tiene 5,3 ms por bloque y no admite excusas—, y por eso el estadístico de
C22 es el suyo. Es el mismo instrumento que cazó el defecto en la Fase 10.

## Resultado: la latencia queda medida, la tasa NO ARBITRA

| brazo | tasa p50 | rango | perdidos por corrida |
|---|---|---|---|
| una consulta, asíncrono | 0,0 % | 0 – 0,41 % | 5, 0, 0 |
| cinco consultas, asíncrono | 0,0 % | 0 – 1,04 % | 0, 0, 13 |
| cinco, **bloqueante** (sabotaje) | 0,0 % | 0 – 0,16 % | 0, 0, 2 |

La puerta literal —cinco ≤ una— se cumple, pero **el sabotaje no separa**: el
camino bloqueante no reproduce aquí el 6,1 % de la Fase 10 y sus rangos se
solapan con los de los otros dos. Un criterio cuyo sabotaje no separa no
verifica nada, así que **C22 no se declara cumplido por este estadístico**.

Por qué no reproduce: la medición de la Fase 10 se hizo con el anillo bajo más
presión. A 640×400 y con 8 bloques (21,3 ms), cinco `read_buffer` de 8 B caben
en el plazo. El instrumento es el correcto —el audio tiene el único plazo duro
del motor— pero **la carga de este banco no lo tensa**, y subirla hasta que
separe sería elegir el banco por su resultado.

**Lo que sí queda medido, y era parte del criterio: la latencia es de 2,0 frames
p50**, exactamente `LATENCIA_FRAMES`. Y por el camino se cazó un fallo real de
diseño que ningún test habría visto: la primera versión lanzaba **una** consulta
por frame, así que cinco por frame acumulaban una cola sin fondo y la latencia
medida fue de **121,5 frames** — dos segundos para responder a un clic.

La separación que sí existe está en `tests/test_backbuffer.py::TestC22`, sobre
el reloj de CPU del frame: cinco consultas asíncronas cuestan como una y el
camino bloqueante cuesta claramente más.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s26_picking_asincrono`
"""

import json
import statistics

from games.gargantua.completo import armar_slice

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import WindowConfig
from engine.runtime import Engine

ANCHO, ALTO = 640, 400
DT = 1.0 / 60.0
FRAMES = 300
CALENTAMIENTO = 30
#: Tres como mínimo, que es lo que pide el criterio.
REPETICIONES = 3


def _corrida(*, consultas: int, asincrono: bool) -> dict:
    engine = Engine(
        EngineConfig(app_name="s26", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="s26", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
    )
    slice_ = armar_slice(engine, ancho=ANCHO, alto=ALTO, fraccion=0.5)
    engine.start(scene=slice_.poblar)
    # El audio se abre DESPUÉS del arranque: antes, los underruns contaban la
    # compilación de pipelines y la tabla BRDF en vez del bucle de frame. Es un
    # hallazgo de la Fase 10 y cuesta 7,77 puntos porcentuales de sesgo.
    slice_.arrancar_audio()
    latencias: list[int] = []
    try:
        for _ in range(CALENTAMIENTO):
            slice_.avanzar(engine, DT)
            engine.step(DT, tick=True)
            slice_.picking.poll_picks()
        base = slice_.anillo.underruns
        bloques = slice_.mezclador.bloques_mezclados
        emitidos: dict[int, int] = {}
        for f in range(FRAMES):
            slice_.avanzar(engine, DT)
            for k in range(consultas):
                if asincrono:
                    emitidos[slice_.picking.request_pick(20 + k * 11, 20)] = f
                else:
                    slice_.picking.pick_id(20 + k * 11, 20)
            engine.step(DT, tick=True)
            for ticket, _ident, _n in slice_.picking.poll_picks():
                latencias.append(f - emitidos.pop(ticket, f))
        perdidos = slice_.anillo.underruns - base
        mezclados = slice_.mezclador.bloques_mezclados - bloques
    finally:
        slice_.cerrar()
        engine.close()
    return {
        "perdidos": perdidos,
        "bloques": mezclados,
        # LA TASA, que es lo que el criterio compara. Una cuenta sin su
        # denominador no se puede comparar entre corridas de distinta duración,
        # y eso es lo que hacía ambigua la redacción de la v4.
        "tasa": round(perdidos / max(mezclados, 1), 5),
        "latencia_frames_p50": statistics.median(latencias) if latencias else None,
        "latencia_frames_max": max(latencias) if latencias else None,
        "resueltas": len(latencias),
    }


def _repetir(*, consultas: int, asincrono: bool) -> dict:
    corridas = [_corrida(consultas=consultas, asincrono=asincrono) for _ in range(REPETICIONES)]
    tasas = [c["tasa"] for c in corridas]
    return {
        "consultas_por_frame": consultas,
        "camino": "asincrono" if asincrono else "bloqueante",
        "tasa_p50": round(statistics.median(tasas), 5),
        "tasa_min_max": [round(min(tasas), 5), round(max(tasas), 5)],
        "corridas": corridas,
    }


def main() -> int:
    una = _repetir(consultas=1, asincrono=True)
    cinco = _repetir(consultas=5, asincrono=True)
    sabotaje = _repetir(consultas=5, asincrono=False)
    salida = {
        "estado_termico": "no controlado; portatil pasivo",
        "resolucion": [ANCHO, ALTO],
        "frames_por_corrida": FRAMES,
        "repeticiones": REPETICIONES,
        "nota": (
            "El estadistico es la TASA de bloques de audio perdidos, no la "
            "cuenta: la v4 comparaba 18/296 contra 6/379 sin decir cual era. El "
            "audio es el instrumento porque tiene un plazo duro de 5,3 ms; en el "
            "reloj del frame la espera de un read_buffer se reparte y no se ve."
        ),
        "una_consulta": una,
        "cinco_consultas": cinco,
        "sabotaje_bloqueante": sabotaje,
        "cumple_c22": bool(cinco["tasa_p50"] <= una["tasa_p50"]),
        "el_sabotaje_separa": bool(sabotaje["tasa_min_max"][0] > cinco["tasa_min_max"][1]),
        "veredicto": (
            "NO ARBITRA en esta maquina: las tres tasas son ~0 y sus rangos se "
            "solapan. La puerta de C22 (cinco <= una) se cumple, pero el "
            "SABOTAJE no separa, y un criterio cuyo sabotaje no separa no "
            "verifica nada. Lo que si queda medido es la LATENCIA."
        ),
        "latencia_declarada_frames": cinco["corridas"][0]["latencia_frames_p50"],
    }
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
