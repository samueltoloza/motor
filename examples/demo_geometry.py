"""Demo del paquete `engine.geometry`: DSL -> auditoría -> `.glb` -> preview PNG.

Ejecución:

    .venv\\Scripts\\python.exe examples\\demo_geometry.py
    .venv\\Scripts\\python.exe examples\\demo_geometry.py --png preview_templete.png
"""

import argparse
import pathlib

from engine.assets import GltfMaterial, import_instances, import_scene
from engine.collision import TriangleGrid
from engine.geometry import parse_pipe, render_quad_preview, validate_glb_topology

ESCENA = """
# Base escalonada con rampa de acceso y cuatro columnas radiales.
base = box(6, 0.8, 6) | move(0, 0.4, 0) | paint("top", 2) | paint("bottom", 0)
escalon = box(4.2, 0.4, 4.2) | move(0, 1.0, 0) | paint("top", 2)
rampa = ramp(2.0, 0.8, 2.2) | move(0, 0.4, -4.1) | paint("side", 1)
columna = cylinder(0.32, 3.0, 16) | move(0, 2.7, 0) | material(3)
columnas = columna | radial(4, 2.0)
techo = box(4.8, 0.4, 4.8) | move(0, 4.4, 0) | slice(0, 4.5, 0, 0.25, 1, 0, 4) | paint("top", 1)
base + escalon + rampa + columnas + techo
"""

MATERIALES = (
    GltfMaterial(name="piedra", base_color=(0.68, 0.69, 0.72, 1.0), metallic=0.0, roughness=0.85),
    GltfMaterial(
        name="terracota", base_color=(0.76, 0.42, 0.28, 1.0), metallic=0.0, roughness=0.75
    ),
    GltfMaterial(name="musgo", base_color=(0.42, 0.62, 0.36, 1.0), metallic=0.0, roughness=0.90),
    GltfMaterial(name="pilar", base_color=(0.44, 0.56, 0.74, 1.0), metallic=0.1, roughness=0.55),
    GltfMaterial(name="corte", base_color=(0.86, 0.74, 0.36, 1.0), metallic=0.0, roughness=0.65),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo de engine.geometry (Fase 24)")
    parser.add_argument("--png", type=pathlib.Path, default=None, help="Ruta del PNG 4-vistas")
    parser.add_argument("--glb", type=pathlib.Path, default=None, help="Ruta del .glb exportado")
    args = parser.parse_args()

    solid = parse_pipe(ESCENA)
    report = solid.inspect()
    simplified = solid.simplify_coplanar()
    collision_mesh = solid.to_collision_mesh(simplify=True)
    grid = TriangleGrid(collision_mesh, cell_size=1.5)

    glb_bytes = solid.to_glb(materials=MATERIALES, name="templete")
    nodes = import_scene(glb_bytes)
    reloaded = import_instances(glb_bytes, nodes)
    glb_reports = validate_glb_topology(glb_bytes)

    print(
        f"Solido: {report.triangle_count} tri · estanco={report.is_watertight} "
        f"· V={report.signed_volume:.3f} · comps={report.connected_components}"
    )
    print(
        f"Colision simplificada: {solid.triangle_count} -> {simplified.triangle_count} tri "
        f"· rejilla {grid.shape} ({grid.entries} entradas, max_occ={grid.max_occupancy})"
    )
    print(
        f"GLB: {len(glb_bytes)} B · {len(nodes)} nodo(s) · {len(reloaded.submeshes)} submallas "
        f"· extras={sorted(nodes[0].extras or {})}"
    )
    for name, rep in glb_reports.items():
        print(
            f"  validar[{name}]: tri={rep.triangle_count} estanco={rep.is_watertight} "
            f"dup={rep.duplicate_vertices}"
        )

    if args.glb is not None:
        args.glb.write_bytes(glb_bytes)
        print(f"GLB escrito en {args.glb}")

    if args.png is not None:
        png_bytes = render_quad_preview(solid, size=512, materials=MATERIALES)
        args.png.write_bytes(png_bytes)
        print(f"PNG 4-vistas escrito en {args.png} ({len(png_bytes)} B)")


if __name__ == "__main__":
    main()
