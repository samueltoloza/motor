"""Criterios de salida del vertical slice (docs/design/slice-v1.md §4).

Los instrumentos están aquí y no en el juego a propósito: un criterio que el
propio evaluado implementa es un oráculo movible, y el panel de diseño demostró
que **inyectar ocho nombres en `engine.__all__` bajaba de 23 violaciones a 0**.
"""

import ast
import subprocess
import sys
from pathlib import Path
from typing import ClassVar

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


def _privados_propios(clase: ast.ClassDef) -> set[str]:
    """Los `self._x` que la clase **asigna**: su estado propio, no el heredado."""
    nombres: set[str] = set()
    for nodo in ast.walk(clase):
        objetivos: tuple = ()
        if isinstance(nodo, ast.Assign):
            objetivos = tuple(nodo.targets)
        elif isinstance(nodo, ast.AugAssign | ast.AnnAssign):
            objetivos = (nodo.target,)
        for t in objetivos:
            if (
                isinstance(t, ast.Attribute)
                and isinstance(t.value, ast.Name)
                and t.value.id in ("self", "cls")
                and t.attr.startswith("_")
            ):
                nombres.add(t.attr)
    for nodo in clase.body:
        if isinstance(nodo, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__slots__" for t in nodo.targets
        ):
            for e in getattr(nodo.value, "elts", ()):
                if isinstance(e, ast.Constant) and str(e.value).startswith("_"):
                    nombres.add(str(e.value))
    return nombres


def _privados_en_ejecucion(arbol: ast.AST, fuente: Path) -> list[str]:
    """Regla (b), con conciencia de clase.

    La exención de `self`/`cls` era **léxica**, y así se colaban cuatro roturas
    que la revisión adversarial sembró y midió: un parámetro cualquiera renombrado
    a `self`, un local rebindeado a `self`, una clase de juego que hereda del
    motor tocando estado heredado, y `cls` sobre una clase del motor.

    La regla estrecha: `self._x` se exime **solo si la clase asigna `_x`** —o lo
    declara en `__slots__`— y solo dentro de un método cuyo primer parámetro se
    llama `self`/`cls`. Eso es estado propio; lo demás es alcanzar dentro de otro.
    """
    violaciones: list[str] = []

    def visitar(nodo, clase=None, propios=frozenset(), en_metodo=False) -> None:
        if isinstance(nodo, ast.ClassDef):
            propios_hijo = _privados_propios(nodo)
            for h in nodo.body:
                visitar(h, nodo, propios_hijo, False)
            return
        if isinstance(nodo, ast.FunctionDef | ast.AsyncFunctionDef):
            args = nodo.args.args
            primero = args[0].arg if args else None
            metodo = clase is not None and primero in ("self", "cls")
            for h in ast.iter_child_nodes(nodo):
                visitar(h, clase, propios, metodo)
            return
        if (
            isinstance(nodo, ast.Attribute)
            and nodo.attr.startswith("_")
            and not nodo.attr.startswith("__")
        ):
            base = nodo.value
            propio = (
                en_metodo
                and isinstance(base, ast.Name)
                and base.id in ("self", "cls")
                and nodo.attr in propios
            )
            if not propio:
                violaciones.append(
                    f"{fuente.name}:{nodo.lineno}: toca el atributo privado .{nodo.attr}"
                )
        for h in ast.iter_child_nodes(nodo):
            visitar(h, clase, propios, en_metodo)

    for h in getattr(arbol, "body", ()):
        visitar(h)
    return violaciones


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
        elif isinstance(nodo, ast.Attribute) and nodo.attr == "__dict__":
            # `__dict__` empieza por `__`, así que la regla (b) lo salta. Sin
            # esta línea, `obj.__dict__.get("_x")` esquivaba la frontera entera.
            violaciones.append(
                f"{fuente.name}:{nodo.lineno}: accede a __dict__, que esquiva la frontera"
            )
    # (b) acceso a atributos privados, con conciencia de CLASE. Va aparte porque
    # necesita contexto y `ast.walk` no lo tiene.
    violaciones.extend(_privados_en_ejecucion(arbol, fuente))
    return violaciones


class TestElAuditorCazaLoQueSeLeColaba:
    """C6 de la revision adversarial. La exencion de `self`/`cls` era lexica, y
    con ella el auditor perdio **cuatro** roturas que antes cazaba. Aqui estan
    sembradas: si alguien vuelve a aflojar la regla, esto se pone rojo.

    El control negativo importa tanto como el resto: sin el, un auditor que
    marcase absolutamente todo tambien pasaria los tests de arriba.
    """

    SEMBRADAS: ClassVar[dict[str, list[str]]] = {
        "parametro cualquiera renombrado a self": [
            "def f(self):",
            "    return self._interno",
        ],
        "local rebindeado a self": [
            "def f(motor):",
            "    self = motor",
            "    return self._interno",
        ],
        "clase de juego que hereda del motor y toca estado heredado": [
            "class Mia(RenderFeature):",
            "    def usar(self):",
            "        return self._gfx_del_motor",
        ],
        "cls sobre una clase del motor": [
            "class Mia:",
            "    def usar(cls):",
            "        return cls._registro_del_motor",
        ],
        "__dict__ sin subscript": [
            "def f(motor):",
            "    return motor.__dict__.get('_interno')",
        ],
    }

    LEGITIMAS: ClassVar[dict[str, list[str]]] = {
        "estado propio asignado en __init__": [
            "class Mia:",
            "    def __init__(self):",
            "        self._mio = 1",
            "    def usar(self):",
            "        return self._mio",
        ],
        "estado propio declarado en __slots__": [
            "class Mia:",
            "    __slots__ = ('_mio',)",
            "    def usar(self):",
            "        return self._mio",
        ],
    }

    @pytest.mark.parametrize("nombre", list(SEMBRADAS))
    def test_la_rotura_sembrada_se_caza(self, nombre: str, tmp_path: Path) -> None:
        fuente = tmp_path / "sembrado.py"
        fuente.write_text(chr(10).join(self.SEMBRADAS[nombre]), encoding="utf-8")
        assert auditar(fuente), f"no cazo: {nombre}"

    @pytest.mark.parametrize("nombre", list(LEGITIMAS))
    def test_el_estado_propio_no_es_violacion(self, nombre: str, tmp_path: Path) -> None:
        """El control negativo: exige que el auditor NO grite en el caso
        legitimo, que es lo que hace que un auditor se quede encendido."""
        fuente = tmp_path / "legitimo.py"
        fuente.write_text(chr(10).join(self.LEGITIMAS[nombre]), encoding="utf-8")
        assert not auditar(fuente), f"falso positivo: {nombre}"


class TestRecargaConFisica:
    """C2 de la revision adversarial: `importlib.reload` devolvia `_fisica` a
    None y `colisionar` retornaba en silencio, asi que la fisica quedaba
    apagada **para siempre**. Medido: 700 frames con `pares_resueltos_total = 0`
    y los solapes agente-agente subiendo de 158 a 6.149, con los tres asertos
    del test de recarga pasando.

    El sistema ahora lanza, y este test comprueba que lanza."""

    def test_colisionar_sin_configurar_no_calla(self) -> None:
        import importlib

        from games.colonia import gameplay as g

        importlib.reload(g)
        assert g._fisica is None, "la recarga deberia dejar la fisica sin configurar"

        class _Ctx:
            dt = 1.0 / 60.0
            frame = 0
            queries = ((), ())

        with pytest.raises(RuntimeError, match="sin fisica configurada"):
            g.colisionar.fn(_Ctx()) if hasattr(g.colisionar, "fn") else g.colisionar(_Ctx())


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


# --------------------------------- el veredicto del criterio A (S14), sin GPU


def _ronda(cociente: float, *, k_p50=0.03, k_max=0.05, ceros=0, perdidas=0, overflow=0) -> dict:
    """Una ronda de S14 con los campos que el veredicto mira."""
    return {
        "cociente": cociente,
        "ceros_exactos": ceros,
        "perdidas": perdidas,
        "overflow": overflow,
        "K_p50": k_p50,
        "K_max_diagnostico": k_max,
    }


class TestVeredictoDeS14:
    """El criterio A tenía LOS DOS DEFECTOS OPUESTOS y nada podía cazarlo.

    La lógica vivía enterrada en un script que exige ventana y GPU, así que no
    había forma de comprobarla en CI. Ahora es una función pura y estos tests
    le dan **números medidos de verdad** —los sanos y los de las dos
    corrupciones ejecutadas— para fijar que discrimina.
    """

    def _v(self, escala, nulo, periodo=52.08333206176758):
        sys.path.insert(0, str(RAIZ / "benchmarks"))
        try:
            import s14_gpu
        finally:
            sys.path.pop(0)
        return s14_gpu.criterios(s14_gpu.veredicto(escala, nulo, periodo))

    def test_pasa_con_datos_sanos(self) -> None:
        """Medido: escala 3,278/3,428 · nulo 0,989/0,985 · K_p50 0,029."""
        a, b = self._v(
            [_ronda(3.278, k_p50=0.0288), _ronda(3.4283, k_p50=0.0259)],
            [_ronda(0.9891, k_p50=0.0125), _ronda(0.9845, k_p50=0.0124)],
        )
        assert a and b

    def test_caza_la_atribucion_desplazada(self) -> None:
        """El off-by-one que deja al instrumento con el 12 % de la señal.

        Medido moviendo la atribución antes de `frame.finish()`: el cociente
        se derrumba a 1,082–1,526 mientras el control nulo sigue sano —es
        ciego a esto por construcción, con `a == b` atribuir mal es inocuo— y
        los rangos siguen disjuntos. **Con la versión anterior del criterio
        esto imprimía PASA.**
        """
        a, _ = self._v(
            [_ronda(1.5259, k_p50=0.0172), _ronda(1.0824, k_p50=0.0235)],
            [_ronda(0.932, k_p50=0.0052), _ronda(0.9002, k_p50=0.005)],
        )
        assert not a, "el criterio A pasa con el instrumento perdiendo el 88 % de la señal"

    def test_caza_el_control_nulo_con_carga_inyectada(self) -> None:
        """Un control que fabrica señal donde no hay carga.

        Medido con +50 % de instancias en la rama b del nulo: 1,289–1,436.
        La rama de escala sigue sana y los rangos disjuntos, así que la
        versión anterior también pasaba.
        """
        a, _ = self._v(
            [_ronda(3.4, k_p50=0.0293), _ronda(3.5072, k_p50=0.0282)],
            [_ronda(1.4364, k_p50=0.0065), _ronda(1.2888, k_p50=0.0064)],
        )
        assert not a, "el criterio A pasa con un control nulo que mide 1,44"

    def test_caza_el_periodo_del_fallback(self) -> None:
        """`_timestamp_period` devuelve 1,0 ns cuando no puede leer el reloj.

        Con él los `ms` salen 52× pequeños y **ninguna cota superior lo nota**:
        medido, cocientes y nulo salen sanos y solo el periodo delata.
        """
        sanas_e = [_ronda(3.5595, k_p50=0.0134), _ronda(3.4018, k_p50=0.0142)]
        sanas_n = [_ronda(1.066, k_p50=0.0049), _ronda(0.9226, k_p50=0.0048)]
        assert self._v(sanas_e, sanas_n)[0], "estos números son sanos con el periodo bueno"
        a, _ = self._v(sanas_e, sanas_n, periodo=1.0)
        assert not a, "el criterio A pasa con el periodo del fallback"

    def test_el_maximo_extremo_ya_no_tumba_una_corrida_sana(self) -> None:
        """La cota iba contra el máximo y fallaba en la MITAD de las corridas.

        Medido en 18 corridas del script intacto: el máximo cruzaba el techo
        de 4,0 en 9 de ellas, y en 3 de cada 4 fallos el máximo salía **del
        propio control nulo** (115,7 ms contra su mediana de 1,75). Esa cola
        es espera del swapchain, no el reloj.
        """
        a, _ = self._v(
            [_ronda(3.278, k_p50=0.0288, k_max=7.181), _ronda(3.4283, k_p50=0.0259, k_max=5.808)],
            [_ronda(0.9891, k_p50=0.0125, k_max=5.626), _ronda(0.9845, k_p50=0.0124, k_max=5.44)],
        )
        assert a, "un máximo de 7,18 tumba una corrida cuyas medianas son sanas"

    def test_sigue_cazando_lo_que_ya_cazaba(self) -> None:
        """Las cotas viejas no se han aflojado al añadir las nuevas."""
        sano_n = [_ronda(0.9891), _ronda(0.9845)]
        # rangos solapados: el instrumento no discrimina
        assert not self._v([_ronda(1.02), _ronda(0.99)], sano_n)[0]
        # un cero exacto
        assert not self._v([_ronda(3.3, ceros=1), _ronda(3.4)], sano_n)[0]
        # K_p50 por las nubes: un periodo mal aplicado sí mueve la mediana
        assert not self._v([_ronda(3.3, k_p50=9.0), _ronda(3.4)], sano_n)[0]
        # criterio B: muestras perdidas y overflow
        assert not self._v([_ronda(3.3, perdidas=1), _ronda(3.4)], sano_n)[1]
        assert not self._v([_ronda(3.3, overflow=2), _ronda(3.4)], sano_n)[1]


# ------------------------------- el veredicto del barrido (S13), sin correrlo


#: El suelo con el que se derivó el umbral por cociente (`3,0 / 0,9882 = 3,04`),
#: medido in situ en el subsistema 62. Los puntos sintéticos lo usan para que la
#: conjunción se pueda ejercer aquí con el mismo denominador que en la máquina.
_SUELO = 0.9882


def _punto(p50: float, *, ancho=0.2, suelo=_SUELO) -> dict:
    """Un punto del barrido, con la decisión **tomada por el banco**.

    Aquí vivía `(p50 <= 3.0)`, o sea la regla de la puerta **reimplementada en el
    test con su propio literal**. El panel de la Fase 17 lo midió como parte del
    hallazgo P1: la regla estaba en tres sitios y ninguno era el que el sabotaje
    del suelo podía tocar. Hoy la decide `s13_cierre.cumple()`, la misma función
    que usa `veredicto()` y la misma que usa `main()`.
    """
    punto = {
        "n": 3,
        "p50_mediana": p50,
        "p50_min": round(p50 - ancho / 2, 4),
        "p50_max": round(p50 + ancho / 2, 4),
        "p99_mediana": p50 * 2.5,
        "suelo_p50_mediana": suelo,
    }
    punto.update(_s13().cumple(p50, suelo))
    return punto


def _s13():
    sys.path.insert(0, str(RAIZ / "benchmarks"))
    try:
        import s13_cierre

        return s13_cierre
    finally:
        sys.path.pop(0)


class TestVeredictoDeS13:
    """Los dos hallazgos CRÍTICOS que la revisión dejó sin refutar.

    Los refuté ejecutando y los dos eran ciertos, así que aquí quedan fijados:
    el rango se calcula y el instrumento tiene que demostrar que oye.
    """

    def _v(self, resumen):
        sys.path.insert(0, str(RAIZ / "benchmarks"))
        try:
            import s13_cierre
        finally:
            sys.path.pop(0)
        return s13_cierre.veredicto(resumen)

    def _base(self, **cambios):
        r = {
            "2000": _punto(2.0),
            "3000": _punto(2.3),
            "4000": _punto(2.7),
            "5000": _punto(3.4),
            "nulo": _punto(2.0),
            "positivo": _punto(9.0),
        }
        r.update(cambios)
        return r

    def test_publica_el_numero_cuando_el_barrido_resuelve(self) -> None:
        v = self._v(self._base())
        assert v["positivo_discrimina"] and v["nulo_sano"]
        assert "4000 agentes" in v["veredicto"], v["veredicto"]

    def test_el_SABOTAJE_DEL_SUELO_cambia_el_veredicto(self) -> None:
        """**El detector de `p1-suelo-no-leido`** (Fase 17, P1).

        El sabotaje declarado en el diseño era «multiplicar el suelo por 4», y el
        panel midió que no podía matar nada: `veredicto()` leía el suelo **0
        veces** y devolvía lo mismo con cualquier denominador. Si esto vuelve a
        pasar, este test lo caza.

        Con el suelo ×4 el presupuesto efectivo se va de 2,96 a 11,86 ms contra
        los 3,0 del §4, así que **ninguna escala puede cumplir** — y el motivo que
        se publica es ése, no la escala.
        """
        sano = self._v(self._base())
        assert sano["escalas_que_cumplen"], "el caso sano tiene que cumplir algo"

        saboteado = self._v(
            {
                nombre: _punto(p["p50_mediana"], suelo=_SUELO * 4)
                for nombre, p in self._base().items()
            }
        )
        assert saboteado["escalas_que_cumplen"] == [], (
            "con el suelo x4 el presupuesto efectivo es "
            f"{saboteado['presupuesto_efectivo_ms']} ms contra 3,0: no puede cumplir nadie"
        )
        # **Y el veredicto que sale es SIN VEREDICTO, no un suspenso.** Un suelo
        # ×4 no dice que el motor sea lento: dice que esa corrida no mide el
        # motor. Meter la deriva DENTRO de la conjunción --como hizo la primera
        # versión de esta fase-- convertía eso en un aprobado más ancho, y la
        # revisión lo midió: 16 de 40 corridas aprobaban con la regla nueva y 0
        # de 40 con la de antes.
        assert saboteado["estado"] == _s13().ESTADO_INDECISO, saboteado["estado"]
        assert "SUELO" in saboteado["veredicto"], saboteado["veredicto"]
        assert saboteado["estado"] != sano["estado"], (
            "el sabotaje del suelo tiene que CAMBIAR el veredicto; si no, no está "
            "ejerciendo el camino que dice ejercer"
        )

    def test_el_banco_sale_ROJO_si_no_es_SUPERADO(self, monkeypatch, capsys) -> None:
        """**El detector de `p3-rc-cero-siempre`** (Fase 17, P3).

        La regla --todo banco sale con `rc != 0` si no aprueba, incluido el caso
        indeciso-- la declaró normativa la Fase 16, y el panel de la 17 midió que
        este banco **no tenía ni una rama con `rc != 0`**: imprimía «el barrido NO
        RESUELVE» y salía con 0.

        Se ejerce `main()` entero con las corridas sustituidas, que es la única
        forma de comprobar el código de salida sin gastar los siete minutos del
        barrido real.
        """
        s13 = _s13()
        monkeypatch.setattr(s13, "RONDAS", 2)
        monkeypatch.setattr(s13, "PAUSA", 0.0)

        def corridas(por_agente):
            def _corre(agentes: int) -> dict:
                return {
                    "sim_p50_ms": por_agente(agentes),
                    "sim_p99_ms": por_agente(agentes) * 2.5,
                    "suelo_p50_ms": _SUELO,
                    "frames_con_gc": 0,
                }

            return _corre

        # Caso SUPERADO: serie monótona, control nulo idéntico a su gemela y el
        # positivo separando. Sale con 0.
        monkeypatch.setattr(s13, "_corre", corridas(lambda n: n / 1000 * 0.3))
        with pytest.raises(SystemExit) as salida:
            s13.main()
        assert salida.value.code == 0, "un barrido que resuelve tiene que salir con 0"

        # Caso NO SUPERADO: todas las escalas por encima del cociente. Sale con 1.
        monkeypatch.setattr(s13, "_corre", corridas(lambda n: 10.0 + n / 100000))
        with pytest.raises(SystemExit) as salida:
            s13.main()
        assert salida.value.code == 1, (
            "el banco salió con 0 sin aprobar: es el defecto que la Fase 16 "
            "declaró normativo y la 17 midió que este banco cometía"
        )

    def test_el_rango_son_las_escalas_que_cumplen_no_los_extremos(self) -> None:
        """El «RANGO 2.000–5.000» era `min(ESCALAS)`–`max(ESCALAS)`.

        O sea, la constante del módulo. Se habría publicado igual con 5.000
        midiendo 500 ms, que es justo el caso de abajo: serie no monótona
        (3.000 baja) y 5.000 disparatado. El rango honesto es 2.000–4.000.
        """
        v = self._v(self._base(**{"3000": _punto(1.5), "5000": _punto(500.0)}))
        assert not v["monotona"]
        assert v["escalas_que_cumplen"] == [2000, 3000, 4000]
        assert "[2000, 3000, 4000]" in v["veredicto"], v["veredicto"]
        assert "5000" not in v["veredicto"], "sigue incluyendo una escala que mide 500 ms"

    def test_distingue_un_motor_plano_de_un_barrido_que_no_resuelve(self) -> None:
        """«No resuelve» salía IDÉNTICO con el motor sustituido por `pass`.

        Con un motor plano, TODAS las escalas miden lo mismo —incluida la del
        control positivo— y los saltos caen bajo el ruido. Antes eso producía
        el mismo veredicto que un barrido con efecto real tapado por ruido.
        Ahora el control positivo lo separa: no es que el barrido no resuelva,
        es que la medición está sorda.
        """
        plano = {k: _punto(2.0) for k in ("2000", "3000", "4000", "5000", "nulo", "positivo")}
        v = self._v(plano)
        assert not v["positivo_discrimina"]
        assert "NO DISCRIMINA" in v["veredicto"] and "sorda" in v["veredicto"]
        # …y el caso legítimo NO se confunde con él: mismo empate entre escalas
        # contiguas, pero el positivo sí se separa.
        ruidoso = dict(plano, positivo=_punto(9.0))
        w = self._v(ruidoso)
        assert w["positivo_discrimina"]
        assert "NO DISCRIMINA" not in w["veredicto"]
        assert "NO RESUELVE" in w["veredicto"], w["veredicto"]

    def test_el_control_nulo_roto_manda_sobre_todo_lo_demas(self) -> None:
        v = self._v(self._base(nulo=_punto(7.0)))
        assert not v["nulo_sano"]
        assert "NINGÚN número" in v["veredicto"]

    def test_no_coge_el_maximo_que_cumple_saltandose_un_fallo(self) -> None:
        """El 5.000 falso de la Fase 6: cumple, pero 4.000 no."""
        v = self._v(
            self._base(**{"4000": _punto(3.5), "5000": _punto(2.9), "positivo": _punto(9.0)})
        )
        assert v["prefijo_monotono"] == [2000, 3000]
        # 4.000 NO cumple y 5.000 sí: publicar «2000-5000» afirmaría de 4.000
        # lo contrario de lo medido. Se publica la lista, con el hueco visible.
        assert v["escalas_que_cumplen"] == [2000, 3000, 5000]
        assert "[2000, 3000, 5000]" in v["veredicto"], v["veredicto"]
        assert "sostenible" not in v["veredicto"], v["veredicto"]


# **La clase `TestPublicabilidadDelP99` se movió a `tests/test_publicabilidad.py`**
# con el subsistema 55 de la Fase 15, que reformuló la regla: lo que se le pasa
# ya no es `motor_p99 − suelo_p99` —la resta de dos p99 absolutos— sino un
# cociente pareado con el suelo intercalado. Aquí quedaba duplicada.
