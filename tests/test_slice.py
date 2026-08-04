"""Criterios de salida del vertical slice (docs/design/slice-v1.md §4).

Los instrumentos están aquí y no en el juego a propósito: un criterio que el
propio evaluado implementa es un oráculo movible, y el panel de diseño demostró
que **inyectar ocho nombres en `engine.__all__` bajaba de 23 violaciones a 0**.
"""

import ast
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parent.parent
JUEGO = RAIZ / "games"


# --------------------------------------------- criterio 4: separación


def _publicos_de(modulo: str) -> set[str]:
    """Los nombres que un subpaquete del motor exporta en su `__all__`."""
    fuente = RAIZ / "src" / Path(*modulo.split(".")) / "__init__.py"
    if not fuente.is_file():
        return set()
    arbol = ast.parse(fuente.read_text(encoding="utf-8"))
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__all__" for t in nodo.targets
        ):
            elementos = getattr(nodo.value, "elts", ())
            return {e.value for e in elementos if isinstance(e, ast.Constant)}
    return set()


def auditar(fuente: Path) -> list[str]:
    """Violaciones de la frontera motor/juego en un fichero.

    Dos mitades, y la segunda es la que el panel demostró imprescindible: sin
    mirar el **acceso a atributos privados en tiempo de ejecución** el auditor
    cazaba 4 de 8 roturas sembradas; con ella, 8 de 8 y cero falsos positivos
    sobre el juego real.
    """
    arbol = ast.parse(fuente.read_text(encoding="utf-8"))
    violaciones: list[str] = []
    for nodo in ast.walk(arbol):
        # (a) imports de módulos internos o de nombres no exportados
        if isinstance(nodo, ast.ImportFrom) and (nodo.module or "").startswith("engine"):
            modulo = nodo.module or ""
            partes = modulo.split(".")
            if any(p.startswith("_") for p in partes):
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: importa el módulo interno {modulo}"
                )
                continue
            publicos = _publicos_de(modulo)
            if publicos:
                violaciones.extend(
                    f"{fuente.name}:{nodo.lineno}: {modulo}.{a.name} no está en __all__"
                    for a in nodo.names
                    if a.name not in publicos
                )
            elif len(partes) > 2:
                # Submódulo sin `__all__` propio: `engine.render.instanced`.
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: importa el submódulo {modulo}, no el paquete"
                )
        elif isinstance(nodo, ast.Import):
            # `import X as Y` era el agujero grande: la MISMA violacion que el
            # test siembra (`from engine.render.instanced import MeshData`) se
            # volvia invisible escribiendola `import engine.render.instanced as
            # ri`, y el simbolo privado quedaba igual de accesible. Ahora se
            # marca todo submodulo de engine, con alias o sin el.
            for a in nodo.names:
                if not a.name.startswith("engine"):
                    continue
                partes = a.name.split(".")
                if any(p.startswith("_") for p in partes):
                    violaciones.append(f"{fuente.name}:{nodo.lineno}: importa {a.name}")
                elif len(partes) > 2:
                    violaciones.append(
                        f"{fuente.name}:{nodo.lineno}: importa el submodulo {a.name}, no el paquete"
                    )
        # (c) acceso privado por la puerta de atras: getattr/vars/__dict__ y
        # `importlib.import_module`. Sin esta rama, quien quisiera saltarse la
        # frontera solo tenia que escribirlo en una linea distinta.
        elif isinstance(nodo, ast.Call):
            fn = nodo.func
            nombre = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if nombre in ("getattr", "setattr", "hasattr", "delattr"):
                arg = nodo.args[1] if len(nodo.args) > 1 else None
                if isinstance(arg, ast.Constant) and str(arg.value).startswith("_"):
                    violaciones.append(
                        f"{fuente.name}:{nodo.lineno}: {nombre} sobre el privado {arg.value!r}"
                    )
            elif nombre in ("vars", "import_module"):
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: {nombre}() esquiva la frontera estatica"
                )
        elif isinstance(nodo, ast.Subscript):
            base = nodo.value
            if isinstance(base, ast.Attribute) and base.attr == "__dict__":
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: accede por __dict__, que esquiva la frontera"
                )
        # (b) acceso a atributos privados en tiempo de ejecución
        elif isinstance(nodo, ast.Attribute) and nodo.attr.startswith("_"):
            if not nodo.attr.startswith("__"):
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: toca el atributo privado .{nodo.attr}"
                )
    return violaciones


class TestSeparacionMotorJuego:
    """**Criterio 4.** El juego solo usa API pública."""

    def test_el_juego_no_rompe_la_frontera(self) -> None:
        violaciones: list[str] = []
        for fuente in JUEGO.rglob("*.py"):
            violaciones.extend(auditar(fuente))
        assert not violaciones, "el juego usa API privada del motor:\n" + "\n".join(violaciones)

    @pytest.mark.parametrize(
        "codigo",
        [
            "from engine.assets._nada import x",
            "from engine.ecs import ComponenteQueNoExiste",
            "from engine.render.instanced import MeshData",
            "import engine.rhi._wgpu",
            "def f(world):\n    return world._tables",
            "def f(e):\n    return e.app._clock",
            "def f(m):\n    return m._slots[0]",
            "def f(t):\n    return t._pendientes",
        ],
    )
    def test_el_auditor_caza_las_roturas_sembradas(self, codigo: str, tmp_path: Path) -> None:
        """El instrumento tiene que detectar lo que dice detectar. Ocho roturas
        sembradas, ocho detecciones: sin la mitad de atributos privados solo
        cazaba cuatro."""
        f = tmp_path / "roto.py"
        f.write_text(codigo, encoding="utf-8")
        assert auditar(f), f"el auditor no cazó: {codigo!r}"

    def test_el_auditor_no_da_falsos_positivos_sobre_el_motor_publico(self, tmp_path: Path) -> None:
        f = tmp_path / "bueno.py"
        f.write_text(
            "from engine.ai import UtilityBrain, UtilityPolicy\n"
            "from engine.ecs import World, component, f32\n"
            "from engine.runtime import Engine\n"
            "def f(w):\n    return w.query(component)\n",
            encoding="utf-8",
        )
        assert auditar(f) == []


# --------------------------------------------- criterio 3: progreso


@pytest.fixture(autouse=True)
def _turnos_limpios():
    """`_turnos` es un global de modulo y ningun test lo reseteaba: el segundo
    arrancaba con las filas ya marcadas por el primero, asi que `never_decided`
    salia 0 aunque el troceado no hubiera decidido a nadie. Un oraculo que
    depende del orden de ejecucion no es un oraculo."""
    from games.colonia import gameplay as g

    g.turnos().reset()
    yield
    g.turnos().reset()


class TestElMundoCambia:
    """**Criterio 3.** La IA cambia el mundo de forma observable.

    El invariante de conservación **no basta**: lo satisface por construcción una
    colonia congelada, y este proyecto ya se comió ese error una vez con
    `draws == 1`. Aquí se exige además progreso — y la primera política del
    juego, con los 3.000 agentes descansando para siempre, lo habría pasado con
    el invariante solo.
    """

    def _mundo(self, n_agentes: int = 400):
        from games.colonia import gameplay as g

        from engine.ecs import World

        rng = np.random.default_rng(5)
        world = World()
        n_rec = max(int(n_agentes * 0.4), 32)
        pos = rng.uniform(-60, 60, (n_agentes, 3)).astype(np.float32)
        pos[:, 1] = 0.0
        world.spawn_batch(
            n_agentes,
            g.Pos(xyz=pos),
            g.Agente(
                accion=np.zeros(n_agentes, dtype=np.uint8),
                fatiga=np.zeros(n_agentes, dtype=np.float32),
                carga=np.zeros(n_agentes, dtype=np.float32),
                objetivo=np.full(n_agentes, g.SIN_OBJETIVO, dtype=np.uint32),
                cerca=np.ones(n_agentes, dtype=np.float32),
            ),
            g.Material(slot=np.zeros(n_agentes, dtype=np.uint32)),
        )
        rpos = rng.uniform(-60, 60, (n_rec, 3)).astype(np.float32)
        rpos[:, 1] = 0.0
        world.spawn_batch(
            n_rec,
            g.Pos(xyz=rpos),
            g.Recurso(
                cantidad=np.full(n_rec, 12.0, dtype=np.float32),
                plazas=np.full(n_rec, 4, dtype=np.uint8),
            ),
        )
        world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))
        g.configurar_grid(n_rec, 60.0)
        return world, g

    def _correr(self, world, g, frames: int):
        from engine.ecs import bind_queries

        sistemas = [
            (s, bind_queries(world, s))
            for s in (g.necesidades, g.decidir, g.asignar_objetivos, g.mover, g.recolectar)
        ]

        class Ctx:
            pass

        for frame in range(1, frames + 1):
            for fn, queries in sistemas:
                ctx = Ctx()
                ctx.world, ctx.dt, ctx.frame, ctx.queries = world, 1 / 60, frame, queries
                fn(ctx)
            g.turnos().advance()

    def _totales(self, world, g):
        en_mundo = sum(float(r.cantidad.sum()) for (r,) in world.query(g.Recurso))
        cargando = sum(float(a.carga.sum()) for (a,) in world.query(g.Agente))
        almacenado, recolecciones = 0.0, 0
        for (c,) in world.query(g.Colonia):
            almacenado, recolecciones = float(c.almacenado[0]), int(c.recolecciones[0])
        return en_mundo, cargando, almacenado, recolecciones

    def test_conserva_los_recursos_y_ademas_progresa(self) -> None:
        world, g = self._mundo()
        inicial = self._totales(world, g)[0]
        self._correr(world, g, 400)
        en_mundo, cargando, almacenado, recolecciones = self._totales(world, g)

        assert abs((en_mundo + cargando + almacenado) - inicial) < 0.5, (
            f"conservación rota: {en_mundo} + {cargando} + {almacenado} != {inicial}"
        )
        # …y la mitad que una colonia congelada NO pasa:
        assert recolecciones > 0, "conservación perfecta y cero trabajo: colonia congelada"
        assert almacenado > 0, "recolecta pero no deposita"

    def test_una_colonia_congelada_pasaria_el_invariante_pero_no_el_progreso(self) -> None:
        """La demostración de por qué el criterio necesita las dos mitades."""
        world, g = self._mundo(n_agentes=40)
        inicial = self._totales(world, g)[0]
        # No se corre ni un frame: el mundo está perfectamente conservado.
        en_mundo, cargando, almacenado, recolecciones = self._totales(world, g)
        assert abs((en_mundo + cargando + almacenado) - inicial) < 0.5
        assert recolecciones == 0, "sin este segundo instrumento, lo de arriba bastaría"

    def test_sobrevive_a_una_recarga_en_caliente_en_medio(self, tmp_path) -> None:
        """**Criterio 3**, la mitad que el diseño exige y que no existía.

        `slice-v1.md:249` pide «≥1.000 frames con una recarga en caliente en
        medio», y la revisión adversarial encontró que ese test tenía cero
        coincidencias de `reload` en el fichero. Era el que habría cazado que
        `_destinos` y `_grid` son estado de módulo: `importlib.reload` los
        re-ejecuta mientras `ag.objetivo` sobrevive en el mundo, así que los
        agentes con reserva viva salían disparados al almacén con el destino a
        (0,0,0) — y el informe de recarga decía `ok=True`.
        """
        import importlib

        from games.colonia import gameplay as g

        world, _ = self._mundo(n_agentes=400)
        self._correr(world, g, 300)
        antes = self._totales(world, g)
        con_reserva_antes = sum(
            int(np.count_nonzero(ag.objetivo != g.SIN_OBJETIVO)) for (ag,) in world.query(g.Agente)
        )
        assert con_reserva_antes > 0, "sin reservas vivas el test no probaría nada"

        # La recarga real del módulo de gameplay, que es lo que hace el motor.
        importlib.reload(g)
        g.turnos().reset()

        self._correr(world, g, 700)
        despues = self._totales(world, g)
        en_mundo, cargando, almacenado, recolecciones = despues

        assert abs((en_mundo + cargando + almacenado) - antes[0] - antes[1] - antes[2]) < 0.5, (
            "la recarga rompió la conservación"
        )
        assert recolecciones > antes[3], (
            f"la colonia dejó de trabajar tras recargar: {antes[3]} → {recolecciones}"
        )
        # Y la cota de candidatos se recupera sola: la rejilla vuelve a nacer sin
        # construir y `asignar_objetivos` lo detecta por `generation == 0`.
        assert g.grid().generation > 0, "la rejilla no se reconstruyó tras la recarga"

    def test_ningun_agente_se_queda_sin_decidir(self) -> None:
        """**Criterio 2**, sobre el juego real y no sobre el programador aislado."""
        world, g = self._mundo(n_agentes=500)
        self._correr(world, g, 40)
        turnos = g.turnos()
        assert turnos.never_decided(500) == 0
        assert turnos.max_latency(40, 500) <= g.SLICES


# --------------------------------------------- el slice arranca de verdad


@pytest.mark.slow
def test_el_slice_corre_headless_y_cumple_sus_presupuestos() -> None:
    """Corrida de humo del criterio 1a, corta: que el arnés entero funcione."""
    salida = subprocess.run(
        [sys.executable, "-m", "games.colonia", "800", "--headless"],
        check=True,
        capture_output=True,
        text=True,
        # El hijo escribe UTF-8; sin decirlo aquí, `text=True` decodifica con la
        # página de códigos del sistema (cp1252 en Windows), el hilo lector muere
        # con UnicodeDecodeError en la primera tilde y `stdout` queda a None **con
        # código de salida 0**. El test fallaba por la codificación de los
        # mensajes del arnés, no por el arnés.
        encoding="utf-8",
        errors="replace",
        cwd=RAIZ,
        env={
            **dict(__import__("os").environ),
            "PYTHONPATH": str(RAIZ / "src"),
            "PYTHONIOENCODING": "utf-8",
        },
    )
    import json

    datos = json.loads(salida.stdout.strip().splitlines()[-1])
    assert datos["agentes_que_nunca_decidieron"] == 0
    assert datos["frames_con_conservacion_rota"] == 0
    # El warmup se publica: un p99 sobre una ventana no declarada no es un p99.
    assert datos["warmup_frames"] > 0
    assert datos["frames"] > 0
    assert datos["sim_p99_ms"] >= datos["sim_p50_ms"]
    # El suelo de la plataforma va en la misma corrida, o el p99 no es
    # interpretable (Constitución §4.1).
    assert datos["suelo_p50_ms"] > 0.0
    assert datos["recolecciones"] > 0
    assert datos["frame_index_final"] > 0, "el reloj de frames no avanzó"
