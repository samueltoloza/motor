"""Tests de la regla de capas (Arquitectura §2).

La regla «ningún tipo de wgpu/glfw escapa de L0» y «L1 no importa L0» se
verifica con imports en subproceso limpio: es un contrato, no una convención.
"""

import subprocess
import sys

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
