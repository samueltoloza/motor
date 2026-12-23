# Fase 24 — diseño v1: `engine.geometry` (geometría sólida, auditoría, simplificación y preview sin GPU)

**Estado:** en ejecución · **Licencia:** MIT limpio (implementación 100 % propia, cero código de terceros GPL)
**Capa:** **L2** (`engine.geometry`): solo stdlib, `numpy`, `engine.core`, `engine.assets` y `engine.collision`. Prohibido importar `wgpu`, `glfw`, `engine.rhi`, `engine.platform`, `engine.render` o `engine.runtime`.

## 1. Motivación

Inspirado conceptualmente en las ideas de autoría declarativa y validación estricta de herramientas CAD ligeras para agentes (como `wrong-nebula/sculta`), este paquete dota a `Motor` de un flujo **headless, determinista y MIT limpio** para:

1. **Auditar y reparar topología** de cualquier malla o `.glb` antes de cocinar o colisionar (vértices duplicados, degenerados, aristas de borde, no-manifold, conflictos de *winding*, característica de Euler, volumen con signo).
2. **Simplificar parches coplanares exactos** para abaratar mallas de colisión sin alterar el volumen ni la superficie.
3. **Construir sólidos estancos en código o con un DSL declarativo seguro (`parse_pipe`)**, con transformaciones que corrigen *winding* en reflexión, corte exacto por plano con tapa cerrada, selectores semánticos de caras y exportación directa a `MeshAsset`, `CollisionMesh` y `.glb` con trazabilidad en `extras["motor_geometry"]`.
4. **Renderizar previsualizaciones PNG 4-vistas sin GPU ni ventana**, para inspeccionar assets en CI, desarrollo y flujos asistidos por agentes.

> **Renuncia legal explícita:** `wrong-nebula/sculta` es GPL-3.0-or-later; `Motor` es MIT. No se copia, traduce ni enlaza una sola línea de `sculta`. Todo el diseño e implementación son originales.

## 2. Subsistemas

| # | Módulo | Responsabilidad |
|---|---|---|
| **86** | `engine.geometry.topology` | `TopologyReport`, `RepairReport`, `inspect_topology`, `weld_vertices`, `repair_mesh`, `ear_clip_2d`, `simplify_coplanar` |
| **87** | `engine.geometry.solid` + `engine.geometry.pipe` | `Solid` inmutable (primitivas, transformaciones con guarda de reflexión, `slice_plane` con tapa cerrada, `chamfer_polygon`, `array`, `radial_array`, `select_faces`, `paint`, exportación a `MeshAsset`/`CollisionMesh`/`.glb`) y parser declarativo seguro `parse_pipe` sin `eval`/`exec` |
| **88** | `engine.geometry.preview` | `encode_png` (RGB8/RGBA8 puro Python+`zlib`+`struct`), `render_preview` (z-buffer vectorizado en `numpy`, ortográfica autoencuadrada, lambertiano + hemisférico + silueta por profundidad) y `render_quad_preview` (2×2) |
| **89** | `engine.geometry.validate` + `__init__.py` + demo | `validate_glb_topology` (sobre `import_scene` + `import_instances`), registro en `tests/test_layering.py` (`_L2_LIMPIOS`) y `examples/demo_geometry.py` |

## 3. Criterios de salida falsables (`G1`–`G8`)

| Criterio | Qué verifica | Sabotaje que debe hacerlo fallar |
|---|---|---|
| **`G1`** | `inspect_topology` clasifica correctamente un cubo con normales duras (vértices duplicados) como estanco (`is_watertight`, `is_manifold`, χ = 2, V = 1.0) y detecta cada defecto topológico | Retirar una cara (`boundary_edges > 0`), invertir una cara (`winding_conflicts > 0`), añadir aleta (`non_manifold_edges > 0`), invertir todo (`signed_volume < 0`) |
| **`G2`** | `repair_mesh` restaura estanqueidad, orientación consistente y volumen positivo sobre mallas sueltas con duplicados, degenerados e inversiones; `to_extras()` es JSON válido para glTF | Verificar que `before.is_watertight` es `False` y `after.is_watertight` es `True` con volumen exacto |
| **`G3`** | `simplify_coplanar` reduce un cubo subdividido 8×8 (768 → 12 triángulos) y una rejilla 10×10 (200 → 2) preservando volumen y superficie (`< 1e-4`), y **no** colapsa parches con huecos internos | Parche planar con hueco: debe conservar el hueco y el área exacta (no taparlo) |
| **`G4`** | Todas las primitivas (`box`, `cylinder`, `cone`, `sphere`, `ramp`, `extrude`, `revolve`) son estancas con volumen positivo cercano al analítico; `scale`/`mirror` con `det < 0` preservan `winding_conflicts == 0` y `signed_volume > 0` | Reflejar posiciones sin invertir *winding* produce `signed_volume < 0` |
| **`G5`** | `slice_plane` (axial y diagonal) produce sólidos estancos con volumen exacto; `chamfer_polygon` + `extrude` coincide con el volumen analítico; `select_faces`/`paint` pintan solo el subconjunto semántico pedido | Corte sin tapa (`cap=False`) deja `is_watertight == False` y `boundary_edges > 0` |
| **`G6`** | `parse_pipe` es determinista bit a bit y seguro (sin `eval`/`exec`); rechaza identificadores desconocidos, sintaxis inválida y exceso de `max_ops` con `GeometryError` | Pasar `__import__("os")`, comando desconocido o superar `max_ops` debe lanzar `GeometryError` |
| **`G7`** | `encode_png` hace round-trip bit a bit contra `engine.assets.decode_image` (RGB8 y RGBA8); `render_quad_preview` produce PNG determinista con 4 cuadrantes distintos y cobertura razonable (5 %–95 %) | Malla vacía produce 0 píxeles distintos del fondo |
| **`G8`** | Circuito cerrado `Solid`/`parse_pipe` → `to_glb` → `import_scene`/`import_instances` (conserva `extras["motor_geometry"]`, submallas y materiales) + `to_collision_mesh` → `TriangleGrid` + `validate_glb_topology` (incluido `games/plataformas/assets/nivel.glb`), además de `test_layering` y `test_idioma` en verde | Un `.glb` corrupto o un `Solid` abierto falla la aserción de estanqueidad en `validate_glb_topology` |

## 4. Deuda y límites declarados

- **Sin booleanas CSG generales (unión/resta/intersección arbitraria de dos mallas):** `Solid.merge` concatena sólidos y `slice_plane` corta por plano con tapa exacta; las booleanas CSG generales entre mallas arbitrarias quedan fuera de alcance para v1 por exigir aritmética exacta / BSP robusto.
- **Sin `simplify_coplanar` sobre parches con huecos internos:** la guarda rechaza cualquier parche cuyo borde no sea exactamente un ciclo cerrado simple, preservando la geometría original.
- **Sin exportación de texturas embebidas ni *rigging*:** `Solid.to_glb` exporta materiales PBR escalares (`GltfMaterial`) y UV planares, suficiente para prototipado, bloques y colisión.
- **Sin GPU en `preview.py`:** el rasterizador es ortográfico en CPU con `numpy`, pensado para inspección rápida de assets y CI headless, no para renderizado en tiempo real.
