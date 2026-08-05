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
