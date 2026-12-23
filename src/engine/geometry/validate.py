"""Validación topológica de ficheros `.glb` usando `engine.assets` (L2)."""

from pathlib import Path

from engine.assets.gltf import (
    _check_extensions,
    _merge_work,
    parse_glb,
    scene_instances,
)
from engine.geometry.topology import DEFAULT_WELD_EPS, TopologyReport, inspect_topology


def _unique_name(base: str, reports: dict[str, TopologyReport]) -> str:
    if base not in reports:
        return base
    k = 1
    while f"{base}_{k}" in reports:
        k += 1
    return f"{base}_{k}"


def validate_glb_topology(
    source: Path | bytes,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
) -> dict[str, TopologyReport]:
    """Audita cada nodo de un `.glb` parseando el fichero una sola vez."""
    data = source.read_bytes() if isinstance(source, Path) else bytes(source)
    gltf, binary = parse_glb(data)
    _check_extensions(gltf)
    nodes_json = gltf.get("nodes", ())
    instances = scene_instances(gltf)

    if not instances and not gltf.get("scenes"):
        work = [(-1, i, None) for i in range(len(gltf.get("meshes", ())))]
    else:
        work = list(instances)

    reports: dict[str, TopologyReport] = {}
    for node_index, mesh_index, world in work:
        raw_name = nodes_json[node_index].get("name") if 0 <= node_index < len(nodes_json) else None
        if isinstance(raw_name, str) and raw_name:
            base_name = raw_name
        elif node_index >= 0:
            base_name = f"node_{node_index}"
        else:
            base_name = f"mesh_{mesh_index}"
        name = _unique_name(base_name, reports)
        mesh = _merge_work(gltf, binary, [(mesh_index, world)])
        # `MeshAsset.indices` conserva su nombre heredado de Fase 5b.
        reports[name] = inspect_topology(mesh.vertices, mesh.indices, weld_eps=weld_eps)
    return reports
