# Fase 24 — informe: `engine.geometry` (sólidos, topología, DSL `pipe` y preview PNG sin GPU)

**Estado:** **CERRADA** el 2026-12-23 · cuatro subsistemas (**86–89**) · **criterios `G1`–`G8` verificados** · deuda declarada abajo
**Licencia:** MIT limpio (implementación 100 % propia; cero código de terceros GPL)
**Diseño:** [v1](design/fase24-v1.md) · **Demo:** `examples/demo_geometry.py`

Inspirado conceptualmente en herramientas CAD declarativas ligeras para agentes (`wrong-nebula/sculta`, GPL-3.0, **no** enlazada ni copiada), este paquete añade a `Motor` un flujo L2 headless, determinista y comprobable para modelado sólido, auditoría/reparación topológica, simplificación coplanar de colisión y previsualización PNG 4-vistas sin GPU ni ventana.

## 1. Qué entrega

| # | Subsistema | Dónde | Tamaño |
|---|---|---|---|
| **86** | Auditoría topológica, soldado, reparación, *ear clipping* 2D y simplificación coplanar exacta | `src/engine/geometry/topology.py` | incluido abajo |
| **87** | Modelo sólido inmutable `Solid` + DSL declarativo seguro `parse_pipe` (sin `eval`/`exec`) | `src/engine/geometry/solid.py`, `src/engine/geometry/pipe.py` | incluido abajo |
| **88** | Codificador PNG puro (`struct`+`zlib`) y rasterizador ortográfico CPU con z-buffer y silueta | `src/engine/geometry/preview.py` | incluido abajo |
| **89** | Validación topológica de `.glb`, API pública, frontera L2 y demo ejecutable | `src/engine/geometry/validate.py`, `src/engine/geometry/__init__.py`, `examples/demo_geometry.py` | incluido abajo |

Tamaño medido:
- `src/engine/geometry/`: **7 ficheros · 2.500 líneas** (más `errors.py`).
- `tests/test_geometry_*.py`: **3 ficheros · 591 líneas**.
- `tests/test_layering.py`: `"geometry"` añadido a `_L2_LIMPIOS`.
- `tests/test_idioma.py`: `src/engine/geometry/preview.py` y `src/engine/geometry/validate.py` añadidos a `DEUDA` con `["indices"]` siguiendo el precedente exacto de `src/engine/render/level.py` (acceso a `MeshAsset.indices`).

## 2. Criterios `G1`–`G8` y mediciones reales

| Criterio | Resultado | Medición / verificación |
|---|---|---|
| **`G1`** | ✅ | Cubo con normales duras: `vertex_count=36`, `welded_vertex_count=8`, `duplicate_vertices=28`, `euler_characteristic=2`, `is_watertight=True`, `V=1.0`. Sabotajes (cara faltante, cara invertida, aleta no-manifold, inversión total, degenerados, entradas inválidas) todos detectados. |
| **`G2`** | ✅ | `repair_mesh` recupera cubo roto (sopa suelta, invertido, caras duplicadas y degeneradas): `before.is_watertight=False`, `after.is_watertight=True`, `V=24.0`, `to_extras()` JSON válido. Test de cubo invertido completo: `orient_outward=True` invierte 12 caras a `V=+1.0`; `orient_outward=False` deja `V=-1.0`. |
| **`G3`** | ✅ | `simplify_coplanar`: cubo subdividido `n=4` (**192 → 12 tri** en 11,63 ms) y `n=8` (**768 → 12 tri** en 22,17 ms), ambos `is_watertight=True`, `V=1.000000`. Rejilla `10×10`: **200 → 2 tri**. Parche planar con hueco interno: conserva los **16 tri** y el área `8/9` sin tapar el hueco. |
| **`G4`** | ✅ | Las 9 primitivas/casos (`box`, `ramp`, `cylinder`, `cone`, `sphere`, `extrude` cóncavo L y CW, `revolve` con tapas y con polos) salen `is_watertight=True`, `winding_conflicts=0` y volumen positivo analítico. Reflexiones (`scale(-1,1,1)`, `mirror`) conservan `winding_conflicts=0` y `V>0`; el sabotaje sin invertir winding da `V<0`. |
| **`G5`** | ✅ | `slice_plane` axial y diagonal en cubo unitario: `is_watertight=True`, `V=0.5`; sin tapa (`cap=False`) queda abierto (`boundary_edges > 0`). `chamfer_polygon` + `extrude` coincide con `(4 - 2c²) × 2`. `select_faces` y `paint` verificados en todos los selectores. |
| **`G6`** | ✅ | `parse_pipe` determinista bit a bit (con subexpresiones `(expr)`), seguro (sin `eval`/`exec`) y acotado por `max_ops`; rechaza los 9 casos inválidos/maliciosos con `GeometryError`. |
| **`G7`** | ✅ | `encode_png` hace round-trip bit a bit contra `engine.assets.decode_image` (RGB8 y RGBA8). `render_quad_preview` determinista, 4 cuadrantes distintos con cobertura entre 5 % y 95 %, *backface culling* verificado con cara única y malla vacía con 0 píxeles de primer plano. |
| **`G8`** | ✅ | Circuito cerrado `parse_pipe` → `to_glb` → `import_scene`/`import_instances` (conserva `extras['motor_geometry']`, submallas y materiales) + `to_collision_mesh` → `TriangleGrid` + `validate_glb_topology` (incluido `games/plataformas/assets/nivel.glb`). |

### Salida de `examples/demo_geometry.py`

```text
Solido: 308 tri · estanco=True · V=46.754 · comps=8
Colision simplificada: 308 -> 284 tri · rejilla (5, 6) (589 entradas, max_occ=73)
GLB: 35732 B · 1 nodo(s) · 4 submallas · extras=['motor_geometry']
  validar[templete]: tri=308 estanco=True dup=754
GLB escrito en .pytest_cache\demo_templete.glb
PNG 4-vistas escrito en .pytest_cache\demo_preview.png (7488 B)
```

El PNG 4-vistas generado (`.pytest_cache\demo_preview.png`) se inspeccionó visualmente: z-buffer, orientación de las 4 vistas (`front`, `right`, `top`, `iso`), colores de material y siluetas de profundidad correctos.

## 3. Campaña de mutantes

7 mutantes reales sembrados sobre `src/engine/geometry/` + 1 control inocuo:

| Mutante | Veredicto |
|---|---|
| `M1_scale_sin_invertir_winding` | **MUERE** |
| `M2_repair_sin_orientar_fuera` | **MUERE** |
| `M3_simplify_tapa_hueco` | SOBREVIVE *(defensa en profundidad redundante: la guarda de área/borde aguas abajo también bloquea el parche con hueco)* |
| `M4_slice_ignora_tapa` | **MUERE** |
| `M5_weld_desactivado` | **MUERE** |
| `M6_preview_sin_culling` | **MUERE** |
| `M7_pipe_ignora_max_ops` | **MUERE** |
| `M8_control_inocuo` | SOBREVIVE *(esperado)* |

Resultado: **6/7 mutantes reales muertos** (`M8` vivo).

## 4. Verificación y CI (`-Hardware`)

- `ruff check` y `ruff format --check`: **limpios** (332 ficheros).
- `scripts/smoke_ecs.py`: `smoke ECS OK` (`EXIT = 0`).
- `.venv-t` (`smoke_freethreaded.py`): ejecutable `cpython-3.14.3+freethreaded` no presente en la máquina (informativo, no bloqueante).
- `pytest tests --hardware`: **2.062 passed, 1 skipped, 3 xfailed** (100 % de `test_geometry_*.py`, `test_layering.py`, `test_idioma.py` y `test_puertas_absolutas.py` en verde) y **4 fallos preexistentes/de plataforma ajenos a `engine.geometry`**:
  1. `tests/test_terrain.py::TestC14::test_la_cadencia_hace_que_quepa` — `[XPASS(strict)]` (deuda #63; en aislado `p50 GLOBAL 0.4525 suelos`, dispersión `2.609`).
  2. `tests/test_slice_completo.py::TestSliceCompleto::test_el_audio_no_pierde_bloques_con_el_motor_dibujando` — `22,41 %` en suite completa y `15,62 %` en aislado frente a `< 15,0 %` (deuda #14, planificación/carga de plataforma).
  3. `tests/test_backbuffer.py::TestC21::test_la_imagen_final_se_lee_y_es_el_color_que_se_pinto` — `(137, 188, 225, 255)` vs `(137, 187, 225, 255)` (1 LSB en canal verde; en `0.5` lineal, sRGB exacto es `187.516`, frontera de redondeo en este driver/GPU).
  4. `tests/test_backbuffer.py::TestC21::test_una_region_de_anchura_no_alineada_se_recorta_bien` — mismo 1 LSB (`188` vs `187`).

## 5. Deuda declarada

- **Sin booleanas CSG generales** (unión/resta/intersección entre mallas arbitrarias): `Solid.merge` concatena y `slice_plane` recorta por plano con tapa exacta.
- **`simplify_coplanar` no simplifica parches con huecos internos:** conserva la geometría original cuando el borde no es un único ciclo simple.
- **Sin texturas embebidas ni *rigging*** en `Solid.to_glb` (emite materiales PBR escalares y UV planares).
- **Preview ortográfico en CPU (`numpy`)**: pensado para inspección headless y CI, no para renderizado en tiempo real.
- **`indices` en `DEUDA` de `tests/test_idioma.py`** para `preview.py` y `validate.py` por referencia al atributo heredado `MeshAsset.indices`.
- **Incidencias preexistentes/de plataforma del CI `-Hardware`** (no modificadas en esta fase): deuda #14 (audio), deuda #63 (`TestC14`) y deuda #66 (`test_backbuffer.py::TestC21`, 1 LSB sRGB en `187.516`).
