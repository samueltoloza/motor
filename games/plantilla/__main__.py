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

import os
import pathlib
import sys

# **Del paquete, no del submódulo.** `engine.core.config` existe y funciona, pero
# la frontera que el motor publica es `engine.core`; importar por dentro ata el
# juego a dónde vive hoy cada clase. Hay un test del repositorio que lo vigila
# —`test_slice.py::test_el_juego_no_rompe_la_frontera`— y cazó la primera versión
# de esta plantilla. Una plantilla que enseña a saltarse la frontera es peor que
# no tenerla.
import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import component, f32, system
from engine.native import available as native_available
from engine.platform import WindowConfig
from engine.runtime import Engine
from engine.ui import Ui, Widget

# La consola de Windows no es utf-8 por omisión y se come los acentos. Va después
# de los imports porque antes deja el fichero con código ejecutable por encima de
# ellos, y el linter lo rechaza con razón.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _frames() -> int | None:
    """`--frames N`, y **con guarda**: `--frames` sin valor reventaba con un
    `IndexError` crudo, que en la plantilla de la que todo el mundo copia es la
    peor primera impresión posible."""
    if "--frames" not in sys.argv:
        return None
    i = sys.argv.index("--frames") + 1
    if i >= len(sys.argv):
        raise SystemExit("--frames necesita un número: `--frames 120`")
    return int(sys.argv[i])


HEADLESS = "--headless" in sys.argv
FRAMES = _frames()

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


def _posiciones(engine: Engine) -> np.ndarray:
    """Copia de las posiciones vivas, para poder decir cuánto se movió el mundo."""
    for (p,) in engine.world.query(Posicion):
        return np.stack([np.asarray(p.x), np.asarray(p.y)], axis=1).copy()
    return np.zeros((0, 2), dtype=np.float32)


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


#: Estado del ratón entre el sistema de interfaz y el bucle. Un módulo, no una
#: clase: la plantilla enseña lo mínimo, y una clase de estado para tres campos
#: es ceremonia que el copiador tendría que deshacer.
_UI: dict = {"ui": None, "acciones": {}, "clicks": 0, "salir": False}


def atender_menu(engine: Engine) -> None:
    """**El menú, conectado.** Lee el flanco de botón y resuelve el clic.

    El menú se construía y **no se cableaba**: la ventana salía vacía y el
    docstring prometía una garantía —«un comando sin atender lanza»— que ninguna
    línea ejercía. Lo encontró la revisión adversarial de la Fase 19.

    **No es un `@system`**, y eso también se aprende aquí: `SystemContext` da
    mundo, `dt`, `frame` y consultas, pero **no la entrada** —la extracción y la
    entrada son fases del `Engine`, no sistemas—. Por eso el bucle de un juego
    con interfaz se escribe con `engine.step(dt)` y no con `engine.run()`.

    `button_just_pressed` y no `button`: sondear el estado hace que un botón
    mantenido dispare el comando en todos los frames, y el flanco **es
    inimplementable sondeando** —lo explica la cabecera de `engine.platform`—.
    """
    # `engine.input` es el **lector** de la plataforma; el estado consolidado
    # del frame vive en `.state`. La primera versión llamaba al lector y reventaba
    # con ventana abierta y no en `--headless`, donde `input` es `None`: el modo
    # en que se prueba no ejercía el camino que se usa.
    entrada = None if engine.input is None else engine.input.state
    ui = _UI["ui"]
    if entrada is None or ui is None:
        return
    if not entrada.button_just_pressed(0):
        return
    x, y = entrada.mouse
    if ui.click(float(x), float(y), _UI["acciones"]):
        _UI["clicks"] += 1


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


def ruta_de_partida() -> pathlib.Path:
    """Dónde se guarda. **No en el directorio actual**: un `.exe` instalado en
    `C:\\Program Files` no puede escribir ahí, y la plantilla es de la que se
    copia. Medido por la revisión: `save_game("partida.motor")` con ese `cwd`
    lanza `PermissionError`."""
    base = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "plantilla"
    base.mkdir(parents=True, exist_ok=True)
    return base / "partida.motor"


def cargar(engine: Engine) -> None:
    """**El mundo se vacía antes.** `load()` exige mundo vacío, así que el botón
    tal como estaba lanzaba `SaveError` **siempre**: la plantilla enseñaba un
    ciclo de guardado y carga que no cargaba. Lo midió la revisión adversarial."""
    engine.world.clear()
    engine.load_game(ruta_de_partida())


def despacho(engine: Engine) -> dict:
    return {
        "guardar": lambda: engine.save_game(ruta_de_partida()),
        "cargar": lambda: cargar(engine),
        # La bandera es de la plantilla y no del motor: con bucle explícito,
        # quien decide cuándo parar es el bucle. `app.request_stop()` es lo que
        # se llama cuando el bucle lo lleva `engine.run()`, que es el otro
        # camino y el que la plantilla no toma por lo del menú.
        "salir": lambda: _UI.__setitem__("salir", True),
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

    _UI["ui"] = menu(engine)
    _UI["acciones"] = despacho(engine)

    inicio = _posiciones(engine)

    # **El bucle, a la vista.** `engine.run()` es más corto pero no deja sitio
    # para atender la interfaz, porque la entrada no llega a los sistemas. Un
    # juego con menú se escribe así, y la plantilla enseña la forma que sirve.
    engine.start()
    dt = 1.0 / 60.0
    # Una bandera propia, y no el estado de la aplicación: tras `start()` queda
    # en STARTED, y a RUNNING solo la lleva `app.run()` —que es justo lo que este
    # bucle sustituye—. Preguntar por el estado dejaba el bucle sin dar un solo
    # frame: **0 frames y recorrido 0,0**, y lo destapó el número nuevo, que es
    # exactamente para lo que se añadió.
    while not _UI["salir"]:
        if engine.window is not None and engine.window.should_close:
            break
        if FRAMES is not None and engine.app.clock.frame_index >= FRAMES:
            break
        engine.step(dt, tick=True)
        atender_menu(engine)
    engine.close()

    recorrido = float(np.abs(_posiciones(engine) - inicio).sum())

    # Se publica algo al cerrar. No es telemetría de adorno: es la forma más
    # barata de saber que el bucle corrió de verdad, y lo que un test o un banco
    # pueden leer sin abrir una ventana.
    # **`recorrido` y `nativo` no son adorno.** Un bucle que no mueve nada
    # arranca igual que uno que sí, y un motor degradado al camino de numpy
    # arranca igual que uno con su kernel: los dos son fallos que solo se ven si
    # alguien publica el número. Con `recorrido` el test puede exigir que el
    # mundo AVANCE en vez de que el proceso termine.
    print(
        f"plantilla · {ENTIDADES} entidades · {engine.app.clock.frame_index} frames · "
        f"recorrido {recorrido:.1f} · nativo {native_available()} · "
        f"{len(_UI['ui'])} widgets ({', '.join(sorted(_UI['acciones']))})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
