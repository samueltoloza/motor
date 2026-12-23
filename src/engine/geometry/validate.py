"""Validación topológica de ficheros `.glb` usando `engine.assets` (L2)."""

from pathlib import Path

from engine.assets.gltf import import_instances, import_scene, parse_glb
from engine.geometry.topology import DEFAULT_WELD_EPS, TopologyReport, inspect_topology


def validate_glb_topology(
    source: Path | bytes,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
) -> dict[str, TopologyReport]:
    """Audita cada nodo de un `.glb` y devuelve `{nombre_nodo: TopologyReport}`."""
    data = source.read_bytes() if isinstance(source, Path) else bytes(source)
    gltf, _binary = parse_glb(data)
    nodes_json = gltf.get("nodes", ())
    scene_nodes = import_scene(data)

    reports: dict[str, TopologyReport] = {}
    for pos, scene_node in enumerate(scene_nodes):
        if 0 <= scene_node.node < len(nodes_json):
            base_name = str(nodes_json[scene_node.node].get("name", f"node_{scene_node.node}"))
        else:
            base_name = f"mesh_{scene_node.mesh}"
        name = base_name if base_name not in reports else f"{base_name}_{pos}"
        mesh = import_instances(data, [scene_node])
        # `MeshAsset.indices` conserva su nombre heredado de Fase 5b.
        reports[name] = inspect_topology(mesh.vertices, mesh.indices, weld_eps=weld_eps)
    return reports
