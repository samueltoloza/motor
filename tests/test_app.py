"""U1 de la Fase 19: el ejecutable de escritorio.

**Lo que separa «biblioteca» de «aplicación».** Hasta esta fase, publicar un juego
del motor exigía que el jugador tuviera CPython 3.14 instalado.

El criterio `P1` del diseño dice que esto **no se comprueba mirando el bundle sino
ejecutándolo**, y la razón es un modo de fallo concreto: si `motor_native.dll` no
viaja, el motor **no revienta** — degrada al camino de numpy y sigue. Un `.exe` que
existe y arranca degradado parece entregado y no lo está.

Y la degradación **no se ve en el cronómetro**: medido al escribir este fichero, a
2.000 agentes el camino de numpy da 1,509 ms de física contra 1,111 del nativo
—×1,36— y ×1,66 en el frame. El ruido de un portátil pasivo se come esa diferencia,
así que el juego **publica** si el kernel viajó, y el test lo pregunta.
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
EXE = RAIZ / "dist" / "colonia" / "colonia.exe"


def _build_app():
    import importlib.util

    ruta = RAIZ / "scripts" / "build_app.py"
    spec = importlib.util.spec_from_file_location("build_app", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class TestElConstructor:
    """Lo barato: que el script recoja lo que hay que recoger.

    Corre siempre, sin construir nada. Su valor es cazar el día en que una rueda
    nueva de `wgpu` o de `glfw` mueva sus binarios de sitio — que es un fallo que
    aparecería en la máquina del jugador y no aquí.
    """

    def test_recoge_los_TRES_origenes_de_binario_nativo(self) -> None:
        pytest.importorskip("PyInstaller")
        datos = _build_app()._datos_nativos()
        nombres = {pathlib.Path(o).name.lower() for o, _ in datos}

        assert any("wgpu_native" in n for n in nombres), (
            f"falta el wgpu-native: sin él no hay GPU. Recogidos: {sorted(nombres)}"
        )
        assert "glfw3.dll" in nombres, f"falta glfw3: sin él no hay ventana. {sorted(nombres)}"
        assert "motor_native.dll" in nombres, (
            "falta la biblioteca del motor: el juego arrancaría degradado al "
            "camino de numpy **sin decirlo**, que es la peor forma de fallar"
        )

    def test_cada_binario_va_a_la_ruta_donde_el_motor_lo_BUSCA(self) -> None:
        """`expected_path()` busca la `.dll` **junto al módulo que la usa**, así que
        el destino dentro del bundle no es decorativo: si cambia, `library()`
        devuelve `None` y el motor degrada en silencio."""
        pytest.importorskip("PyInstaller")
        destinos = {pathlib.Path(o).name.lower(): d for o, d in _build_app()._datos_nativos()}
        assert destinos["motor_native.dll"] == "engine/native"
        assert destinos["glfw3.dll"] == "glfw"


@pytest.mark.gpu
class TestElEjecutable:
    """Lo que importa: que **arranque**, y que no arranque degradado.

    Va con `--hardware` porque construirlo cuesta 43 s y ejecutarlo abre el camino
    de GPU. Se salta —con motivo— si nadie ha construido el ejecutable todavía:
    un test que construye 67 MB en cada corrida de CI no lo quiere nadie.
    """

    def test_arranca_FUERA_DEL_REPO_y_NO_degrada(self) -> None:
        # **El bundle tiene que ser el de ESTE árbol, y si no lo es SE CONSTRUYE.**
        # Tres versiones de esta guarda, y las dos primeras eran malas:
        #
        # 1. `skip` si no existía. La revisión adversarial lo llamó por su nombre:
        #    un skip que solo se apaga si alguien hizo el trabajo a mano no es una
        #    puerta, y el CI quedaba verde **sin ejecutable**.
        # 2. Fallar si el sello no cuadra. Cierra el agujero grave —aprobar un
        #    `dist/` de hace tres commits, que la revisión demostró mutando la
        #    fuente sin reconstruir— pero deja el CI dependiendo de que alguien se
        #    acuerde, y el primer CI de cierre de la fase falló por eso.
        # 3. **Construirlo.** ~40 s, y solo corre con `--hardware`. Con esto el
        #    ejecutable que se prueba es siempre el del árbol de hoy, que es lo
        #    único que hace verificable el criterio P1.
        constructor = _build_app()
        sello = EXE.parent / ".motor-build"
        al_dia = (
            EXE.exists()
            and sello.exists()
            and sello.read_text(encoding="utf-8").strip() == constructor.huella("colonia")
        )
        if not al_dia:
            assert constructor.construir("colonia") == 0, "no se pudo construir"

        # **Se corre desde FUERA del repositorio, con el PATH vacío.** Filtrar el
        # PATH era rigor decorativo y la revisión lo midió: un `--onedir` carga
        # `_internal/python314.dll` por ruta relativa y **nunca mira el PATH**
        # —arranca con `PATH=""`—, y el filtro además dejaba en pie tres
        # lanzadores de Python de esta misma máquina. Lo que sí discrimina es
        # sacarlo del árbol: eso descarta el `sys.path` del repositorio.
        temporal = pathlib.Path(tempfile.mkdtemp(prefix="motor-exe-"))
        copia = temporal / "colonia"
        shutil.copytree(EXE.parent, copia)
        entorno = {
            k: os.environ[k] for k in ("SystemRoot", "windir", "TEMP", "TMP") if k in os.environ
        }
        entorno["PATH"] = ""

        try:
            res = subprocess.run(
                [str(copia / "colonia.exe"), "2000", "--headless"],
                cwd=copia,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=entorno,
                timeout=600,
                check=False,
            )
        finally:
            shutil.rmtree(temporal, ignore_errors=True)

        assert res.returncode == 0, f"el ejecutable salió {res.returncode}: {res.stderr[-2000:]}"
        lineas_json = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
        assert lineas_json, f"no publicó JSON: {res.stdout[-1500:]}"
        d = json.loads(lineas_json[-1])

        # Que simuló de verdad, no que abrió y cerró.
        assert d["frames"] >= 600 and d["recolecciones"] > 0

        # **Y que el kernel nativo viajó.** Se pregunta, no se cronometra: medido
        # con la `.dll` retirada del bundle, a 2.000 agentes el camino de numpy da
        # 1,509 ms de física contra 1,111 del nativo —×1,36— y ×1,66 en el frame.
        # El ruido de un portátil pasivo se come esa diferencia.
        assert d["fisica"] == "on"
        assert d["nativo"] is True, (
            f"el ejecutable corre DEGRADADO al camino de numpy: {d['nativo_motivo']}"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="el ejecutable es de Windows")
    def test_el_bundle_lleva_las_tres_dll_donde_toca(self) -> None:
        if not EXE.exists():
            pytest.skip("no hay ejecutable; ver el test de arriba")
        interno = EXE.parent / "_internal"
        assert (interno / "engine" / "native" / "motor_native.dll").exists()
        assert (interno / "glfw" / "glfw3.dll").exists()
        assert list((interno / "wgpu" / "resources").glob("wgpu_native*.dll"))


class TestU2LaPlantilla:
    """U2 de la Fase 19: el esqueleto del que se copia un juego.

    Antes, empezar un juego era copiar `games/colonia` —2.000 líneas de colonia
    de hormigas— y borrar. El criterio `P2` pide que la plantilla arranque vacía
    y que **añadir un sistema no obligue a tocar más de un fichero**: el motor ya
    tiene veinticuatro subsistemas y lo último que necesita quien empieza es
    decidir en cuál vive su primera línea.
    """

    PLANTILLA = RAIZ / "games" / "plantilla"

    def _modulo(self):
        import importlib.util

        ruta = self.PLANTILLA / "__main__.py"
        spec = importlib.util.spec_from_file_location("plantilla_bajo_prueba", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    def test_todo_vive_en_un_solo_fichero(self) -> None:
        """El criterio literal. `__init__.py` no cuenta: no se toca para nada."""
        fuentes = [
            f
            for f in self.PLANTILLA.glob("*.py")
            if f.name != "__init__.py" and "__pycache__" not in str(f)
        ]
        assert [f.name for f in fuentes] == ["__main__.py"], (
            f"la plantilla se ha repartido en {[f.name for f in fuentes]}: quien la "
            "copie tendrá que decidir dónde va su primera línea, que es justo lo "
            "que P2 evita"
        )

    def test_no_importa_NADA_de_la_colonia(self) -> None:
        """Una plantilla que dependa de un juego concreto no es una plantilla: es
        ese juego con menos cosas."""
        fuente = (self.PLANTILLA / "__main__.py").read_text(encoding="utf-8")
        assert "colonia" not in fuente.lower(), "la plantilla arrastra la colonia"

    def test_arranca_headless_y_el_mundo_AVANZA(self) -> None:
        """Que arranque no basta: un bucle que no mueve nada arranca igual.

        Se comprueba que las entidades **cambian de sitio**, que es lo mínimo que
        demuestra que el sistema corrió y que el `dt` llega.
        """
        res = subprocess.run(
            [sys.executable, "-m", "games.plantilla", "--headless", "--frames", "30"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        assert res.returncode == 0, res.stderr[-1500:]
        # **Se exige el NÚMERO, no la palabra.** La primera versión comprobaba
        # que la salida contuviera «entidades» y «frames», y la revisión
        # adversarial mató tres mutantes contra ella y los tres **sobrevivieron**:
        # quitar el único sistema del juego, dejar el bucle sin correr un solo
        # frame, y anular el `dt`. Los tres dejan la salida intacta.
        recorrido = re.search(r"recorrido ([\d.]+)", res.stdout)
        assert recorrido, res.stdout[-800:]
        assert float(recorrido.group(1)) > 0.0, (
            f"el mundo NO avanzó: {res.stdout[-300:]}. El proceso terminó bien, que es otra cosa"
        )
        assert "nativo True" in res.stdout, (
            "la plantilla corre degradada al camino de numpy, o no lo publica"
        )

    def test_el_ciclo_de_GUARDAR_y_CARGAR_funciona(self) -> None:
        """El botón «Cargar» **lanzaba siempre**, y ningún test lo tocaba.

        `load()` exige mundo vacío y la plantilla deja 64 entidades vivas, así que
        el despacho daba `SaveError` garantizado: la plantilla de la que todo el
        mundo copia enseñaba un ciclo de guardado y carga **que no cargaba**. Lo
        encontró la revisión adversarial de la Fase 19 montando el despacho a mano
        —que es lo que hacía falta porque el menú tampoco estaba cableado—.
        """
        modulo = self._modulo()

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="t", mode=RunMode.DEV, gc_policy=GcPolicy.ENGINE),
            headless=True,
        )
        engine.add_system(modulo.mover)
        modulo.poblar(engine)
        acciones = modulo.despacho(engine)

        antes = modulo._posiciones(engine)
        acciones["guardar"]()
        assert modulo.ruta_de_partida().exists()

        acciones["cargar"]()  # lanzaba SaveError aquí
        despues = modulo._posiciones(engine)
        assert len(despues) == len(antes) == modulo.ENTIDADES
        assert np.allclose(antes, despues)

    def test_el_menu_esta_CABLEADO_y_no_solo_construido(self) -> None:
        """El menú se construía y no lo llamaba nadie.

        La ventana salía vacía y el docstring de `menu()` prometía una garantía
        —«un comando sin atender lanza»— que **ninguna línea ejercía**. Y el
        cableado no se puede escribir como `@system`: `SystemContext` da mundo,
        `dt`, `frame` y consultas, pero **no la entrada**, así que hace falta el
        bucle explícito. Eso es justo lo que la plantilla tiene que enseñar.
        """
        modulo = self._modulo()
        fuente = (self.PLANTILLA / "__main__.py").read_text(encoding="utf-8")
        assert "atender_menu(engine)" in fuente, "el menú no se llama desde el bucle"
        assert ".click(" in fuente, "nadie resuelve el clic"
        assert "button_just_pressed" in fuente, (
            "sondea el estado del botón: un botón mantenido dispararía el comando "
            "en todos los frames"
        )
        assert hasattr(modulo, "atender_menu")

    def test_el_sistema_de_ejemplo_mueve_y_rebota(self) -> None:
        """El sistema, en proceso y sin arrancar el motor entero.

        Rebotar importa tanto como moverse: sin el rebote la escena se vacía por
        el borde en unos segundos y quien copie la plantilla creerá que el ECS
        pierde entidades.
        """
        import importlib.util

        ruta = RAIZ / "games" / "plantilla" / "__main__.py"
        spec = importlib.util.spec_from_file_location("plantilla_bajo_prueba", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)

        from engine.ecs import World

        mundo = World(debug=True)
        mundo.spawn(modulo.Posicion(x=99.0, y=50.0, vx=10.0, vy=0.0))

        class _Ctx:
            """El mínimo que `mover` necesita. Se monta a mano y no con el motor
            entero: lo que se prueba es el sistema, no el arranque."""

            def __init__(self, world, dt):
                self.world = world
                self.dt = dt
                self.queries = [world.query(modulo.Posicion, write=(modulo.Posicion,))]

        modulo.mover(_Ctx(mundo, 0.5))
        (p,) = next(iter(mundo.query(modulo.Posicion)))
        assert float(p.x[0]) > 99.0, "no se movió"
        assert float(p.vx[0]) < 0.0, "salió de la caja y no rebotó"
