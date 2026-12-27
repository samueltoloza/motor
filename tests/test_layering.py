"""Tests de la regla de capas (Arquitectura §2).

La regla «ningún tipo de wgpu/glfw escapa de L0» y «L1 no importa L0» se
verifica con imports en subproceso limpio: es un contrato, no una convención.
"""

import ast
import pathlib
import re
import subprocess
import sys

import pytest

_CHECK_CORE = (
    "import sys; import engine.core; "
    "leaked = [m for m in ('wgpu', 'glfw') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)

_CHECK_RHI_API = (
    "import sys; import engine.rhi; import engine.rhi.api; "
    "leaked = [m for m in ('wgpu', 'glfw') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)

_CHECK_ECS = (
    "import sys; import engine.ecs; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform') "
    "if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


_CHECK_AI = (
    "import sys; import engine.ai; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform') "
    "if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.spatial` es **L2**, y ahí la lista de prohibidos es más larga que en
# L3: además de L0 no puede arrastrar L3. La rejilla bajó de `engine.ai` en la
# Fase 7 precisamente para que `engine.physics` pudiera usarla sin que dos
# módulos de L3 dependieran entre sí; si al bajar se hubiera traído a la IA
# consigo, la mudanza no habría servido de nada y el test no lo diría.
_CHECK_SPATIAL = (
    "import sys; import engine.spatial; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.ai', 'engine.physics', 'engine.render', 'engine.runtime') "
    "if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.light` es **L2** (subsistema 10 de la Fase 10): la representación de
# las luces y su WGSL, sin recurso de GPU. Si arrastrase la RHI, el conjunto de
# luces dejaría de poder construirse y probarse sin adaptador, y el criterio C10
# —que compara contra la ley analítica— tendría que ejecutarse entero en GPU.
_CHECK_LIGHT = (
    "import sys; import engine.light; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.serial` es **L2**: guardar una partida no puede exigir un adaptador
# gráfico. Si arrastrase la RHI, el criterio C5 —que corre entero sin GPU— se
# volvería un test de hardware, y el CI por defecto dejaría de ejecutarlo.
_CHECK_SERIAL = (
    "import sys; import engine.serial; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.terrain` es **L2**: el heightmap, su muestreo y su gradiente son
# aritmética, y quien los convierte en triángulos es `engine.render` (43b, L3).
# Si el import arrastrase la RHI, la física con altura dejaría de poder medirse
# **headless** — y eso no es cosmético: con la iGPU dibujando, la contención de
# bus multiplica la simulación por ~4 y se mediría la plataforma, no el motor.
_CHECK_TERRAIN = (
    "import sys; import engine.terrain; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.anim` es **L2**: mezclar clips y anotar contactos es aritmética de
# esqueleto, y los criterios C7, C8 y C9 de la Fase 12 se miden enteros sin
# adaptador gráfico. Si el import arrastrase la RHI, esos tres criterios se
# volverían tests de hardware que el CI por defecto se salta.
#
# **Existe por el hallazgo B8 del panel**: `test_layering` nombra los paquetes
# uno a uno, así que un paquete nuevo sin su comprobación no dispara ningún
# test — la frontera no existiría y nadie se enteraría hasta romperla.
_CHECK_ANIM = (
    "import sys; import engine.anim; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.net` es **L2**: replicar un mundo es aritmética sobre columnas y un
# formato de bytes. Si el import arrastrase la RHI, los criterios de la Fase 13
# —que se miden enteros headless— pasarían a ser tests de hardware que el CI por
# omisión se salta.
#
# **Ojo con lo que esta comprobación NO puede hacer**: `socket` no está en la
# lista, y no puede estarlo. El panel de la Fase 13 midió que `import asyncio`
# mete `socket` en `sys.modules` incondicionalmente, y la Constitución §3 obliga
# a que el transporte viva en el IOThread con asyncio — hoy ya pasa por
# `engine.assets.iothread`. Con `socket` en la lista fallaría el camino correcto;
# sin él pasa el sabotaje. La frontera del socket se verifica por **uso** y por
# AST, y es el criterio C8 de la fase quien lo hace, no este test.
_CHECK_NET = (
    "import sys; import engine.net; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.ui` es **L3 sin GPU**: la resolución de widgets es CPU pura y el
# criterio C3 mide 200 interacciones sin abrir ventana. Si el import arrastrase
# la RHI, ese criterio pasaría a ser un test de hardware que el CI por defecto
# se salta — que es exactamente lo que la enmienda E2 del panel evitó al
# desatar la UI del picking.
_CHECK_UI = (
    "import sys; import engine.ui; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform') "
    "if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.audio` no puede arrastrar el backend al importarse: el criterio C4
# corre entero sin tarjeta de sonido, y `SounddeviceDevice` importa el backend
# dentro de `start()`. Si el import subiera al módulo, C4 pasaría a ser un test
# de hardware que el CI por defecto se salta.
_CHECK_AUDIO = (
    "import sys; import engine.audio; "
    "leaked = [m for m in ('sounddevice', 'wgpu', 'glfw', 'engine.rhi', "
    "'engine.platform') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.collision` es **L2** (subsistemas 63–66 de la Fase 20): triángulos,
# un índice y aritmética. Su lista de prohibidos incluye `engine.physics` y
# `engine.render` además de L0, y las dos por su motivo:
#
# - `engine.physics` es **L3** y es *dinámica de agentes* — círculos en XZ,
#   solver Jacobi. Si `engine.collision` tirase de él, dos capas quedarían
#   invertidas y la colisión de superficies dejaría de poder usarse desde L2.
#   La tentación es real y tiene nombre: `penetracion_residual` y
#   `_dilatar_estaticos` viven allí y hacen cosas parecidas sobre círculos.
# - `engine.render` mete `engine.rhi` en `sys.modules` al importarse, así que
#   traerlo convertiría los criterios `S2`–`S7` en tests de hardware que el CI
#   por omisión se salta. Es también la razón de que la cámara de seguimiento
#   (subsistema 67) no pueda vivir en el paquete de render.
#
# **Existe porque el panel de la Fase 20 lo levantó**: `test_layering` nombra los
# paquetes uno a uno, así que un paquete nuevo sin su comprobación no dispara
# ningún test — su capa sería una afirmación de la documentación y nadie se
# enteraría hasta romperla.
_CHECK_COLLISION = (
    "import sys; import engine.collision; import engine.collision.queries; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.ai', 'engine.physics', 'engine.render', 'engine.runtime') "
    "if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


# `engine.camera` es **L3** (subsistema 67 de la Fase 20): consume
# `engine.collision` para acortar el brazo, así que no puede ser L2. Lo que sí
# tiene prohibido es `engine.render`, y ahí está la razón de que este paquete
# exista en vez de meter la cámara en el de render, que es lo intuitivo:
# `import engine.render` mete `engine.rhi` en `sys.modules`, y entonces el
# criterio `S8` pasaría a ser un test de hardware que el CI por omisión se salta.
#
# Es también lo que fija el contrato del módulo: la cámara devuelve **puntos**
# —`eye`, `target`, `up`—, nunca matrices. Componer la vista es trabajo de quien
# ya puede importar render.
_CHECK_CAMERA = (
    "import sys; import engine.camera; import engine.camera.follow; "
    "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
    "'engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)


def _run(code: str) -> int:
    return subprocess.run([sys.executable, "-c", code], check=False).returncode


class TestLayering:
    def test_core_no_carga_bindings_de_frontera(self) -> None:
        assert _run(_CHECK_CORE) == 0, "engine.core importó wgpu o glfw (viola L1→L0)"

    def test_rhi_api_no_carga_wgpu(self) -> None:
        assert _run(_CHECK_RHI_API) == 0, (
            "engine.rhi/api importó wgpu al nivel de módulo; el backend debe ser perezoso"
        )

    def test_ecs_no_importa_l0(self) -> None:
        assert _run(_CHECK_ECS) == 0, (
            "engine.ecs (L2) importó L0 (rhi/platform/wgpu/glfw): viola la regla de capas"
        )

    def test_ai_no_importa_l0(self) -> None:
        """`engine.ai` es L3, pero la IA no toca GPU ni ventana.

        No es cosmética: es lo que permite validar el presupuesto de CPU
        headless (Constitución §4.4). Si la IA arrastrase la RHI, medir la
        simulación sin GPU compitiendo dejaría de ser posible.
        """
        assert _run(_CHECK_AI) == 0, "engine.ai importó L0: la IA dejaría de medirse headless"

    def test_spatial_no_importa_l0_ni_l3(self) -> None:
        """`engine.spatial` es L2: ni frontera, ni dominio.

        La razón de que exista este paquete es que `engine.ai` y
        `engine.physics` son los dos L3 y necesitan la misma estructura. Si al
        bajarla se hubiera arrastrado `engine.ai`, la dependencia entre iguales
        seguiría ahí, solo que escondida detrás de un import indirecto.
        """
        assert _run(_CHECK_SPATIAL) == 0, (
            "engine.spatial (L2) importó L0 o L3: la mudanza de la Fase 7 no sirvió"
        )

    def test_light_no_importa_l0_ni_l3(self) -> None:
        assert _run(_CHECK_LIGHT) == 0, (
            "engine.light (L2) importó L0 o L3: las luces dejarían de poder "
            "empaquetarse sin adaptador gráfico"
        )

    def test_terrain_no_importa_l0_ni_l3(self) -> None:
        assert _run(_CHECK_TERRAIN) == 0, (
            "engine.terrain (L2) importó L0 o L3: la física con altura dejaría "
            "de poder medirse headless"
        )

    def test_anim_no_importa_l0_ni_l3(self) -> None:
        assert _run(_CHECK_ANIM) == 0, (
            "engine.anim (L2) importó L0 o L3: los criterios de animación "
            "dejarían de poder medirse sin adaptador gráfico"
        )

    def test_net_no_importa_l0_ni_l3(self) -> None:
        assert _run(_CHECK_NET) == 0, (
            "engine.net (L2) importó L0 o L3: los criterios de red dejarían de "
            "poder medirse headless y el CI por omisión se los saltaría"
        )

    def test_collision_no_importa_l0_ni_l3(self) -> None:
        """`engine.collision` (L2) no puede tirar de la física ni del render.

        Las dos direcciones importan. Hacia L3, porque `engine.physics` hace
        cosas de nombre parecido sobre círculos y sería la dependencia invertida
        más fácil de escribir sin darse cuenta. Hacia L0, porque los criterios
        de superficies se miden **headless** y con la iGPU dibujando la
        contención de bus multiplica la simulación por ~4: se mediría la
        plataforma, no el motor.
        """
        assert _run(_CHECK_COLLISION) == 0, (
            "engine.collision (L2) importó L0 o L3: las consultas de superficie "
            "dejarían de poder medirse headless, o la capa quedaría invertida"
        )

    def test_camera_no_carga_el_render(self) -> None:
        """`engine.camera` (L3) no puede arrastrar `engine.render` ni L0.

        Si lo hiciera, el criterio `S8` dejaría de poder medirse headless — y con
        la iGPU dibujando, la contención de bus multiplica la simulación por ~4:
        se mediría la plataforma en vez del motor.
        """
        assert _run(_CHECK_CAMERA) == 0, (
            "engine.camera importó render o L0: la cámara dejaría de poder "
            "probarse sin adaptador gráfico"
        )

    def test_serial_no_importa_l0_ni_l3(self) -> None:
        assert _run(_CHECK_SERIAL) == 0, "engine.serial (L2) importó L0 o L3: guardar exigiría GPU"

    def test_ui_no_carga_la_rhi(self) -> None:
        assert _run(_CHECK_UI) == 0, (
            "engine.ui importó L0: el hit-test dejaría de poder probarse sin GPU"
        )

    def test_audio_no_carga_el_backend_al_importarse(self) -> None:
        assert _run(_CHECK_AUDIO) == 0, (
            "engine.audio importó el backend o la RHI: el criterio C4 dejaría de "
            "poder medirse sin tarjeta de sonido"
        )

    def test_l0_solo_importa_core_log(self) -> None:
        """L0 no importa L1, con la única excepción transversal declarada en
        Arquitectura §2: engine.core.log. Verificación estática por fuente."""
        import re
        from pathlib import Path

        l0_root = Path(__file__).parent.parent / "src" / "engine"
        pattern = re.compile(r"^\s*(?:from|import)\s+(engine\.core[\w.]*)", re.MULTILINE)
        violations: list[str] = []
        for package in ("platform", "rhi"):
            for source in (l0_root / package).rglob("*.py"):
                violations.extend(
                    f"{source.name}: {match}"
                    for match in pattern.findall(source.read_text(encoding="utf-8"))
                    if match != "engine.core.log"
                )
        assert not violations, f"L0 importa L1 más allá de core.log: {violations}"


class TestLosSabotajesNoSonAPI:
    """**Un sabotaje declarado no puede ser API pública del paquete.**

    La Fase 16 reexportó el interés desde `engine.net` —hacía falta: el juego lo
    necesita y sin export tenía que importar un submódulo, que el auditor de
    frontera marca con razón— y se llevó por delante **los dos sabotajes**:
    `visible_all` (el de C5: mandar el mundo entero a todos) y
    `visible_blind_at_edge` (el de N7).

    Un juego que llamara a `visible_all` por autocompletado mandaría 1.000.000 de
    pares en vez de 30.886 —32× medido en C5— **sin que nada fallara**. Viven en
    `engine.net.interest` a propósito, para que el criterio no pueda reescribir
    la función que juzga; ponerlos en `__all__` deshacía esa separación.
    """

    #: Lo que el proyecto declara sabotaje. Se reconoce por el nombre y por su
    #: docstring, que en los dos casos empieza diciendo qué criterio sabotea.
    SABOTAJES = ("visible_all", "visible_blind_at_edge", "removed_by_scan")

    def test_ningun_sabotaje_esta_en_un_dunder_all(self) -> None:
        import importlib
        import pkgutil

        import engine

        expuestos: list[str] = []
        for info in pkgutil.walk_packages(engine.__path__, prefix="engine."):
            if info.name.endswith(".udp"):
                continue  # L0: no se importa sin querer abrir un socket
            try:
                modulo = importlib.import_module(info.name)
            except Exception:
                continue
            expuestos.extend(
                f"{info.name}.__all__ expone {nombre}"
                for nombre in getattr(modulo, "__all__", ())
                if nombre in self.SABOTAJES
            )
        assert not expuestos, (
            "hay sabotajes declarados en la API pública:\n"
            + "\n".join(expuestos)
            + "\nUn sabotaje que se puede llamar por autocompletado deja de ser un "
            "sabotaje y pasa a ser una trampa. Viven en su módulo y se importan "
            "por su nombre completo."
        )

    def test_el_control_es_que_lo_LEGITIMO_si_esta(self) -> None:
        """Sin esto, el test de arriba pasaría con un `__all__` vacío."""
        from engine.net import __all__ as publico

        assert "visible" in publico, "el interés legítimo tiene que seguir exportado"
        assert "NORMATIVE_RADIUS" in publico


# --- `R8` de la Fase 21: los nueve paquetes sin comprobar, y el meta-guardián --

#: Los paquetes de L2 que no pueden tocar **ni L0 ni L3**. La comprobación es la
#: misma para los cinco porque su restricción es la misma: son lógica pura.
#:
#: `assets` es el que importa hoy: **es donde viven los subsistemas 70 y 71**, y
#: hasta esta fase no tenía comprobación de capas ninguna. El importador de glTF
#: y el de materiales podrían haber empezado a importar `engine.render` para
#: resolver texturas y nadie se habría enterado — y de hecho la tentación existía,
#: porque `load_gltf_textures` **vive en `engine.render` justo por eso**.
_L2_LIMPIOS = ("assets", "geometry", "jobs", "native", "physics", "text", "i18n", "scripting")


def _check_l2_limpio(paquete: str) -> str:
    return (
        f"import sys; import engine.{paquete}; "
        "leaked = [m for m in ('wgpu', 'glfw', 'engine.rhi', 'engine.platform', "
        "'engine.render', 'engine.runtime') if m in sys.modules]; "
        "sys.exit(1 if leaked else 0)"
    )


#: `engine.compute` **sí** puede tocar la RHI: es cómputo en GPU, así que L0 es su
#: sitio. Lo que no puede es subir a L3.
_CHECK_COMPUTE = (
    "import sys; import engine.compute; "
    "leaked = [m for m in ('engine.render', 'engine.runtime') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)

#: `engine.platform` **es** L0 y abre la ventana, así que `glfw` es suyo. Lo que
#: no puede es depender de la API gráfica: una ventana que necesite la RHI para
#: existir hace imposible arrancar en headless, que es como se mide la CPU.
_CHECK_PLATFORM = (
    "import sys; import engine.platform; "
    "leaked = [m for m in ('wgpu', 'engine.rhi') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)

#: `engine.render` y `engine.picking` son L3 y viven sobre la RHI. Lo que no
#: pueden es tirar hacia arriba —al `runtime`, que los orquesta— ni abrir ventana
#: por su cuenta.
_CHECK_L3_NO_SUBE = (
    "import sys; import engine.{paquete}; "
    "leaked = [m for m in ('engine.runtime', 'glfw') if m in sys.modules]; "
    "sys.exit(1 if leaked else 0)"
)

#: **La única exención, y con su razón.** `engine.runtime` es el orquestador: su
#: trabajo es juntar el ECS, el render, la plataforma y los sistemas del juego,
#: así que importar hacia abajo no es una violación sino su definición. Ponerle
#: una comprobación sería teatro: pasaría por construcción y no ataría nada.
#:
#: Está aquí y no callada porque una exención invisible es una lista que crece.
EXENTOS_DE_CAPAS = {
    "runtime": (
        "es el orquestador: junta ECS, render, plataforma y sistemas, y no tiene "
        "nada por encima de lo que separarse. Una comprobación aquí pasaria por "
        "construccion"
    ),
}


def _paquetes_de_engine(raiz: pathlib.Path) -> set[str]:
    """Los paquetes de primer nivel bajo una raíz de `engine`.

    Toma la raíz por parámetro **para que el sabotaje se pueda ejecutar**: se le
    apunta a un árbol de mentira con un paquete nuevo y se comprueba que la
    batería lo ve. Sin eso, «hay que añadir el paquete a mano y mirar» es una
    instrucción, no un test.
    """
    return {p.parent.name for p in raiz.glob("*/__init__.py")}


def _literales(nodo) -> set[str]:
    """Todas las cadenas literales que cuelgan de un nodo del AST."""
    return {
        n.value for n in ast.walk(nodo) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


def _paquetes_comprobados(fuente: str, existentes: set[str]) -> set[str]:
    """Qué paquetes ejercita esta batería, **leído de sus TESTS**.

    La primera versión parseaba las constantes `_CHECK_*` con una expresión
    regular y añadía a mano `_L2_LIMPIOS` y `("render", "picking")`. La revisión
    adversarial demostró que eso no era un guardián: borró
    `test_platform_no_depende_de_la_rhi` **dejando `_CHECK_PLATFORM` intacta**, y
    recortó el `parametrize` de `["render", "picking"]` a `["render"]` dejando el
    literal puesto. Dos fronteras desaparecidas, 27 tests verdes y el
    meta-guardián diciendo «0 sin cubrir».

    El defecto era justo el que el docstring anterior decía evitar: seguía
    habiendo un segundo sitio que se podía separar del primero — la constante
    frente al test, en vez de la lista frente al test.

    Ahora un paquete cuenta como cubierto solo si alguna función `test_*` lo
    alcanza: por una constante `_CHECK_*` que referencia, por un literal de su
    `parametrize`, o por una constante de módulo que nombre. **Una constante que
    ningún test usa no cubre nada**, que es exactamente lo que significa.
    """
    arbol = ast.parse(fuente)

    # Constantes de módulo: nombre -> las cadenas que contiene.
    constantes: dict[str, set[str]] = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1:
            destino = nodo.targets[0]
            if isinstance(destino, ast.Name):
                constantes[destino.id] = _literales(nodo.value)

    vistos: set[str] = set()
    for nodo in ast.walk(arbol):
        if not (isinstance(nodo, ast.FunctionDef) and nodo.name.startswith("test_")):
            continue
        # **Las constantes que el test nombra**, en el cuerpo o en un decorador.
        # De ahí sale el `import engine.X` de las comprobaciones.
        codigo: set[str] = set()
        for rama in (nodo, *nodo.decorator_list):
            for referencia in ast.walk(rama):
                if isinstance(referencia, ast.Name) and referencia.id in constantes:
                    codigo |= constantes[referencia.id]
        vistos |= set(re.findall(r"import engine\.(\w+)", " ".join(codigo)))

        # **Nombres de paquete sueltos: SOLO de los decoradores.** Las
        # comprobaciones que arman el `import` con una plantilla no dejan el
        # nombre literal, y ahí el paquete viene del `parametrize`.
        #
        # Del CUERPO no se cogen, y la primera versión sí lo hacía: recogía las
        # cadenas de todo el nodo, docstring incluido, así que un paquete
        # **nombrado de pasada en la prosa** de un test contaba como cubierto.
        # Lo destapó intentar sembrar el sabotaje de borrar una comprobación:
        # `platform` seguía «cubierto» porque el docstring del meta-guardián
        # enumera los diez paquetes que un día no lo estuvieron.
        de_decoradores: set[str] = set()
        for decorador in nodo.decorator_list:
            de_decoradores |= _literales(decorador)
            for referencia in ast.walk(decorador):
                if isinstance(referencia, ast.Name) and referencia.id in constantes:
                    de_decoradores |= constantes[referencia.id]
        vistos |= de_decoradores & existentes
    return vistos


class TestR8MetaGuardian:
    """`R8`: ningún paquete de `engine` se queda sin comprobación de capas."""

    @pytest.mark.parametrize("paquete", _L2_LIMPIOS)
    def test_l2_no_toca_ni_l0_ni_l3(self, paquete) -> None:
        assert _run(_check_l2_limpio(paquete)) == 0, (
            f"engine.{paquete} (L2) importó L0 o L3 al cargarse: viola la regla de capas"
        )

    def test_compute_no_sube_a_l3(self) -> None:
        assert _run(_CHECK_COMPUTE) == 0, "engine.compute importó render o runtime"

    def test_platform_no_depende_de_la_rhi(self) -> None:
        assert _run(_CHECK_PLATFORM) == 0, (
            "engine.platform importó wgpu o engine.rhi: la ventana no puede necesitar "
            "la API gráfica para existir, o no se arranca headless"
        )

    @pytest.mark.parametrize("paquete", ["render", "picking"])
    def test_l3_no_tira_hacia_arriba(self, paquete) -> None:
        assert _run(_CHECK_L3_NO_SUBE.format(paquete=paquete)) == 0, (
            f"engine.{paquete} (L3) importó engine.runtime o glfw"
        )

    def test_todo_paquete_de_engine_tiene_comprobacion(self) -> None:
        """El meta-guardián. **Sin él, la cobertura era del 58 %.**

        Medido al abrir `R8`: 14 de 24 paquetes tenían comprobación y **diez no**
        —`assets`, `compute`, `jobs`, `native`, `physics`, `picking`, `platform`,
        `render`, `runtime` y `text`—. El diseño de la fase decía nueve; son diez.
        """
        raiz = pathlib.Path(__file__).resolve().parent.parent / "src" / "engine"
        fuente = pathlib.Path(__file__).read_text(encoding="utf-8")
        existentes = _paquetes_de_engine(raiz)
        sin_comprobar = existentes - _paquetes_comprobados(fuente, existentes)
        sin_comprobar -= set(EXENTOS_DE_CAPAS)
        assert not sin_comprobar, (
            f"{sorted(sin_comprobar)} no tienen comprobación de capas. Añade una, o "
            f"declara la exención en EXENTOS_DE_CAPAS con su razón — pero una exención "
            f"es para un paquete que no TIENE restricción, no para uno que la incumple"
        )

    def test_sabotaje_un_paquete_nuevo_pone_la_bateria_ROJA(self, tmp_path) -> None:
        """El sabotaje que el diseño exige, **ejecutado**.

        Sin él, el meta-guardián es una lista de excepciones que crece: alguien
        añade `engine.loquesea`, nadie le pone comprobación, y la batería sigue
        verde porque la lista se actualizó a mano.
        """
        falso = tmp_path / "engine"
        for paquete in ("core", "ecs", "paquete_nuevo_sin_comprobar"):
            (falso / paquete).mkdir(parents=True)
            (falso / paquete / "__init__.py").write_text("")

        fuente = pathlib.Path(__file__).read_text(encoding="utf-8")
        reales = _paquetes_de_engine(
            pathlib.Path(__file__).resolve().parent.parent / "src" / "engine"
        )
        sin_comprobar = _paquetes_de_engine(falso) - _paquetes_comprobados(fuente, reales)
        sin_comprobar -= set(EXENTOS_DE_CAPAS)
        print(
            f"{chr(10)}R8 sabotaje · con un paquete nuevo la batería señala: "
            f"{sorted(sin_comprobar)}"
        )
        assert sin_comprobar == {"paquete_nuevo_sin_comprobar"}, (
            "el meta-guardián no vio el paquete nuevo: es una lista, no una puerta"
        )

    def test_la_exencion_es_para_paquetes_que_EXISTEN(self) -> None:
        """Una exención de algo que ya no está es una excusa heredada."""
        raiz = pathlib.Path(__file__).resolve().parent.parent / "src" / "engine"
        vivos = _paquetes_de_engine(raiz)
        muertos = set(EXENTOS_DE_CAPAS) - vivos
        assert not muertos, f"EXENTOS_DE_CAPAS exime paquetes que no existen: {sorted(muertos)}"
        for paquete, razon in EXENTOS_DE_CAPAS.items():
            assert len(razon) > 40, f"la exención de {paquete} no explica nada: {razon!r}"

    def test_sabotaje_retirar_una_comprobacion_pone_la_bateria_ROJA(self) -> None:
        """La **segunda dirección** del sabotaje, y la que faltaba.

        El sabotaje original solo probaba «llega un paquete nuevo». La revisión
        adversarial atacó por el otro lado —retirar una comprobación de las que
        ya hay— y el meta-guardián no se enteró: borró
        `test_platform_no_depende_de_la_rhi` dejando `_CHECK_PLATFORM` intacta y
        recortó un `parametrize`, y quedaron **dos fronteras muertas con 27 tests
        verdes y «0 sin cubrir»**.

        Aquí se retira cada test de capas, uno a uno y con sus decoradores, y se
        exige que el guardián destape justo los paquetes que ese test cubría.
        Cortar sin los decoradores no vale: el `parametrize` huérfano se pega al
        método siguiente y sus literales siguen llegando a un test — me pasó al
        montar esta comprobación y por eso está escrito.
        """
        fuente = pathlib.Path(__file__).read_text(encoding="utf-8")
        existentes = _paquetes_de_engine(
            pathlib.Path(__file__).resolve().parent.parent / "src" / "engine"
        )

        def sin_el_test(nombre: str) -> str:
            lineas = fuente.splitlines(keepends=True)
            ini = next(i for i, ln in enumerate(lineas) if ln.lstrip().startswith(f"def {nombre}"))
            while ini > 0 and lineas[ini - 1].lstrip().startswith("@"):
                ini -= 1
            sangria = len(lineas[ini]) - len(lineas[ini].lstrip())
            fin = ini + 1
            while fin < len(lineas):
                ln = lineas[fin]
                if ln.strip() and (len(ln) - len(ln.lstrip())) <= sangria:
                    break
                fin += 1
            return "".join(lineas[:ini] + lineas[fin:])

        esperado = {
            "test_platform_no_depende_de_la_rhi": {"platform"},
            "test_l3_no_tira_hacia_arriba": {"render", "picking"},
            "test_l2_no_toca_ni_l0_ni_l3": set(_L2_LIMPIOS),
            "test_compute_no_sube_a_l3": {"compute"},
        }
        for nombre, paquetes in esperado.items():
            recortado = sin_el_test(nombre)
            assert len(recortado) < len(fuente), f"no se llegó a borrar {nombre}"
            destapados = (
                existentes - _paquetes_comprobados(recortado, existentes) - set(EXENTOS_DE_CAPAS)
            )
            print(f"{chr(10)}R8 sabotaje · sin {nombre}: destapa {sorted(destapados)}")
            assert destapados == paquetes, (
                f"retirar {nombre} tenía que destapar {sorted(paquetes)} y destapó "
                f"{sorted(destapados)}: el meta-guardián no mira los tests"
            )

    def test_un_paquete_nombrado_de_pasada_NO_cuenta_como_cubierto(self) -> None:
        """Y el guardián tampoco puede cazarse a sí mismo con prosa.

        La primera versión de `_paquetes_comprobados` recogía las cadenas de todo
        el nodo del test, **docstring incluido**, así que un paquete nombrado en
        un comentario contaba como cubierto. Lo destapó intentar sembrar el
        sabotaje de arriba: `platform` seguía «cubierto» después de borrar su
        test, porque el docstring del meta-guardián enumera los diez paquetes que
        un día no lo estuvieron.
        """
        falso = (
            "import pytest\n"
            "def test_algo():\n"
            '    """Este test habla de platform, de render y de assets."""\n'
            "    assert True\n"
        )
        assert _paquetes_comprobados(falso, {"platform", "render", "assets"}) == set()
