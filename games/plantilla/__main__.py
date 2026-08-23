"""Plantilla de juego: lo mínimo que arranca, y nada más.

**Cópiala y empieza.** Para añadir tu juego solo hay que tocar **este fichero**:
un componente, un sistema y una entrada en el menú. Eso es deliberado —el
criterio `P2` de la Fase 19 falla si hacen falta dos— porque el motor ya tiene
veinticuatro subsistemas y lo último que necesita quien empieza es decidir en
cuál vive su primera línea.

    uv run python -m games.plantilla                # ventana
    uv run python -m games.plantilla --headless     # sin GPU, para medir o CI
    uv run python -m games.plantilla --frames 120   # y se cierra sola

Lo que trae, y por qué solo esto:

- **Ventana y bucle**, con `dt` fijo. El reloj del motor ya resuelve el
  `catch-up`; no hay que escribir un bucle a mano.
- **Un mundo ECS con un componente y un sistema.** El sistema mueve, que es lo
  más corto que demuestra que el mundo avanza.
- **Guardado y carga**, porque es lo que más tarde se añade y peor sienta
  añadir tarde: `engine.save_game` guarda el mundo **y el contador de frames**,
  y ese contador no es telemetría —los sistemas trocean trabajo con él, así que
  una partida cargada que empieza en 0 ejecuta otra fase del troceado—.
- **Un menú**, para que el primer botón no haya que inventarlo.

Lo que NO trae, a propósito: cámara orbital, luces, física, red y assets. Todo
eso existe en el motor y se enciende cuando haga falta; una plantilla que lo
traiga todo encendido es un juego ajeno del que hay que borrar cosas, que es
justo lo que esta plantilla viene a evitar.
"""

import sys

# **Del paquete, no del submódulo.** `engine.core.config` existe y funciona, pero
# la frontera que el motor publica es `engine.core`; importar por dentro ata el
# juego a dónde vive hoy cada clase. Hay un test del repositorio que lo vigila
# —`test_slice.py::test_el_juego_no_rompe_la_frontera`— y cazó la primera versión
# de esta plantilla. Una plantilla que enseña a saltarse la frontera es peor que
# no tenerla.
from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import component, f32, system
from engine.platform import WindowConfig
from engine.runtime import Engine
from engine.ui import Ui, Widget

# La consola de Windows no es utf-8 por omisión y se come los acentos. Va después
# de los imports porque antes deja el fichero con código ejecutable por encima de
# ellos, y el linter lo rechaza con razón.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HEADLESS = "--headless" in sys.argv
FRAMES = None
if "--frames" in sys.argv:
    FRAMES = int(sys.argv[sys.argv.index("--frames") + 1])

#: Cuántas entidades crea la escena de ejemplo. Un número pequeño a propósito:
#: la plantilla tiene que arrancar al instante en cualquier máquina.
ENTIDADES = 64


@component
class Posicion:
    """Un componente de ejemplo. **Columnas, no objetos**: el ECS del motor
    guarda cada campo en su propio array de numpy, así que un sistema opera sobre
    todas las entidades a la vez y no en un bucle de Python."""

    x: f32
    y: f32
    vx: f32
    vy: f32


@system(
    queries=[dict(comps=(Posicion,), write=(Posicion,))],
    reads=(Posicion,),
    writes=(Posicion,),
)
def mover(ctx) -> None:
    """El sistema de ejemplo. **Vectorizado**, que es como el motor espera que se
    escriba: `p.x` es un array de `n` posiciones, no una posición.

    El decorador `@system` no es ceremonia: declara qué lee y qué escribe, y con
    eso el planificador decide qué puede correr en paralelo **sin preguntarte**.
    Un sistema sin declarar se rechaza al añadirlo, que es mejor que descubrirlo
    cuando dos sistemas se pisen.

    Rebota en una caja de 100×100 para que se vea que el mundo avanza sin
    necesitar cámara ni luces.
    """
    for (p,) in ctx.queries[0]:
        if len(p.x) == 0:
            continue
        p.x += p.vx * ctx.dt
        p.y += p.vy * ctx.dt
        fuera_x = (p.x < 0.0) | (p.x > 100.0)
        fuera_y = (p.y < 0.0) | (p.y > 100.0)
        p.vx[fuera_x] *= -1.0
        p.vy[fuera_y] *= -1.0


def poblar(engine: Engine) -> None:
    """La escena. Sin `numpy` a la vista: `spawn` acepta valores por entidad."""
    for i in range(ENTIDADES):
        engine.world.spawn(
            Posicion(
                x=float(i % 10) * 10.0,
                y=float(i // 10) * 10.0,
                vx=10.0 + (i % 7),
                vy=7.0 + (i % 5),
            )
        )


def menu(engine: Engine) -> Ui:
    """El menú, y su despacho. Un comando sin atender **lanza**: un botón que no
    hace nada es indistinguible de un botón mal colocado."""
    return Ui(
        [
            Widget(x=16.0, y=16.0, ancho=120.0, alto=32.0, comando="guardar", etiqueta="Guardar"),
            Widget(x=16.0, y=56.0, ancho=120.0, alto=32.0, comando="cargar", etiqueta="Cargar"),
            Widget(x=16.0, y=96.0, ancho=120.0, alto=32.0, comando="salir", etiqueta="Salir"),
        ]
    )


def despacho(engine: Engine) -> dict:
    return {
        "guardar": lambda: engine.save_game("partida.motor"),
        "cargar": lambda: engine.load_game("partida.motor"),
        "salir": engine.app.request_stop,
    }


def main() -> int:
    engine = Engine(
        EngineConfig(
            app_name="plantilla",
            # DEV valida el mundo en cada acceso y PERF no. Se arranca en DEV
            # porque quien copia esta plantilla está escribiendo su primer
            # sistema, y ahí un error del ECS vale más caro callado que dicho.
            mode=RunMode.DEV,
            gc_policy=GcPolicy.ENGINE,
        ),
        window_config=None if HEADLESS else WindowConfig(title="Plantilla", width=1280, height=720),
        headless=HEADLESS,
    )
    engine.add_system(mover)
    poblar(engine)

    ui = menu(engine)
    acciones = despacho(engine)

    engine.run(frames=FRAMES)

    # Se publica algo al cerrar. No es telemetría de adorno: es la forma más
    # barata de saber que el bucle corrió de verdad, y lo que un test o un banco
    # pueden leer sin abrir una ventana.
    print(
        f"plantilla · {ENTIDADES} entidades · {engine.app.clock.frame_index} frames · "
        f"{len(ui)} widgets ({', '.join(sorted(acciones))})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
