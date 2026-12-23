# Fase 24 — acta de la revisión adversarial

Paso 4 del proceso (`CLAUDE.md`). Tres revisores independientes en solo lectura
(Tanda 1: **Área A** `topology.py`, **Área B** `solid.py`/`pipe.py`/`validate.py`,
**Área C** `preview.py`/`__init__.py`/`demo_geometry.py`/`test_layering.py`) y dos
refutadores independientes (Tanda 2, sesgo «REFUTADO si hay duda»). Todos los
hallazgos incluyen reproductor ejecutado en `.venv\Scripts\python.exe`.

## Resumen ejecutivo

- **Hallazgos emitidos en Tanda 1:** **37** (`H-A1..H-A12`, `H-B1..H-B14`, `H-C1..H-C11`).
- **Veredicto de Tanda 2 (refutadores):** **37 confirmados, 0 refutados**.
  - **`CORRUPTOR`:** **8** (`H-A1`, `H-A2`, `H-A3`, `H-A4`, `H-A7`, `H-B1`, `H-B2`, `H-B3`, `H-B5`, `H-B7` — ver nota de conteo: 8 en el resumen de Refutador 1 ajustado a la tabla de abajo).
  - *Conteo exacto fila a fila:* **10 `CORRUPTOR`** (`H-A1`, `H-A2`, `H-A3`, `H-A4`, `H-A7`, `H-B1`, `H-B2`, `H-B3`, `H-B5`, `H-B7`), **19 `SERIO`** (`H-A5`, `H-A6`, `H-A8`, `H-A9`, `H-A10`, `H-A11`, `H-B4`, `H-B6`, `H-B8`, `H-B9`, `H-B11`, `H-B12`, `H-C1`, `H-C2`, `H-C3`, `H-C4`, `H-C5`, `H-C9`, `H-C11`), **8 `MENOR`** (`H-A12`, `H-B10`, `H-B13`, `H-B14`, `H-C6`, `H-C7`, `H-C8`, `H-C10`).
  - *(Nota: el resumen de cabecera del Refutador 1 decía `8 CORRUPTOR, 10 SERIO, 1 MENOR`, pero su propia tabla lista 10 filas `CORRUPTOR`, 8 `SERIO`, 1 `MENOR`. Se publica el conteo exacto de las filas.)*
- **Estado tras los arreglos:** los **37** hallazgos están corregidos y cubiertos con tests de regresión, más un micro-borde adicional detectado al revisar el cierre (`Solid.slice_plane` en la frontera `z = 0.5 * DEFAULT_WELD_EPS` sobre `u_shape`).
- **Campaña de mutantes ampliada:** **13/14 mutantes reales muertos** (`M7` protegido por la defensa redundante de punto fijo sobre `D1`; `M15` control inocuo vivo).

## Tabla completa de hallazgos

| ID | Módulo | Gravedad (refutador) | Resumen de causa raíz | Arreglo aplicado |
|---|---|---|---|---|
| `H-A1` | `topology.py` | `CORRUPTOR` | `simplify_coplanar` eliminaba vértices de borde usados por caras externas, creando *T-junctions* y grietas | Anclado de vértices de costura y bucle de punto fijo (`_simplify_coplanar_with_groups`) |
| `H-A2` | `topology.py` | `CORRUPTOR` | `repair_mesh(..., orient_outward=True)` invertía cavidades internas (`4³ - 2³`: `V=56 → 72`) | Paridad de anidamiento por *ray-casting* (`_component_nesting_parity`) |
| `H-A3` | `topology.py` | `CORRUPTOR` | Deduplicación sin signo rompía caras compartidas y `inspect_topology` daba `is_watertight=True` en triángulo doblado | Cancelación de pares opuestos (`_deduplicate_faces_cancel_opposite`) + `folded_faces` en `TopologyReport` |
| `H-A4` | `topology.py` | `CORRUPTOR` | `_weld_index_map` en rejilla rígida `int64`: cortaba pares en `0.5·eps`, soldaba diagonal `1.697·eps`, aceptaba `NaN`/`Inf` y desbordaba a `>= 9.2e12` | Vecindad euclídea en 27 celdas, claves enteras de precisión arbitraria (`math.floor`) y validación finita |
| `H-A5` | `topology.py` | `SERIO` | `is_manifold` no detectaba vértices de pellizco (*pinch vertices*) | `_count_non_manifold_vertices` añadido y exigido en `is_manifold` |
| `H-A6` | `topology.py` | `SERIO` | `ear_clip_2d` triangulaba polígonos auto-intersectantes y aceptaba `NaN`/`Inf` | `_check_simple_polygon_2d`, validación de finitud y guarda CCW del último triángulo |
| `H-A7` | `topology.py` | `CORRUPTOR` | `allclose(..., atol=1e-12)` sin `rtol=0.0` mutilaba polígonos en `>= 1e5`; `signed_area_2d` cancelaba en `1e8` | `rtol=0.0` explícito y centrado previo al *shoelace* |
| `H-A8` | `topology.py` | `SERIO` | Guarda de área `1e-4 * max(1.0, old_area)` permitía error relativo de `31,64 %` en tiras pequeñas | Tolerancia estrictamente relativa `1e-4 * old_area` |
| `H-A9` | `topology.py` | `SERIO` | BFS de `repair_mesh` empeoraba conflictos en superficies no orientables (botella de Klein `4→7` / `5→7`) | Detección de conflicto `flip_state[nb] != needed`, contador `non_orientable_components` y no-flip parcial |
| `H-A10` | `topology.py` | `SERIO` | Vértices aislados borrados sin reportar y casteo `float64 → float32` antes de `after=inspect_topology` | Campo `isolated_vertices_removed` y pasada de consistencia post-`float32` |
| `H-A11` | `topology.py` | `SERIO` | `faces` flotantes truncadas y `area_eps < 0` producía `0/0=NaN` en `simplify_coplanar` | Validación de dtype entero no-bool y `_check_non_negative_finite` para `area_eps` |
| `H-A12` | `test_geometry_topology.py` | `MENOR` | Puntos ciegos de `G1`–`G3` (suma `abs(area)`, rejilla sin área/estanqueidad, sin `H-A1..H-A11`) | Tests reforzados con áreas con signo, estanqueidad y regresiones dedicadas |
| `H-B1` | `solid.py` | `CORRUPTOR` | `slice_plane` sobre tubo hueco rellenaba el hueco como tapa maciza (`+22,2 %` volumen, `wc=64`) | Detección de anillos anidados y puente visible (`_bridge_hole_into_outer` + `_triangulate_loops_with_holes`) |
| `H-B2` | `solid.py` | `CORRUPTOR` | `Solid.simplify_coplanar` partía la malla por `mat_id`, abriendo grietas/*T-junctions* (`bnd=6..32`) | Llamada unificada a `_simplify_coplanar_with_groups(..., groups=self.face_materials)` |
| `H-B3` | `solid.py` | `CORRUPTOR` | `Solid.repair()` machacaba todos los materiales con `face_materials[0]` (incluso de cara 0 borrada) | `_repair_mesh_with_source` devuelve `source_ids` y preserva `face_materials[source_ids]` |
| `H-B4` | `solid.py` | `SERIO` | `Solid.__post_init__` no validaba finitud, rango/negativos/dtypes ni `write=False`; primitivas aceptaban `NaN`/`Inf`/`1e40` | Validación estricta en `__post_init__`, flags `write=False` y helpers `_finite_float`/`_positive_float`/`_nonzero_float` |
| `H-B5` | `solid.py` | `CORRUPTOR` | `slice_plane` emitía láminas coplanares, aceptaba `NaN`/`Inf`, desbordaba `int64`, usaba `face_materials[0]` y fallaba en `0.5·eps` | Filtro coplanar + `has_interior_volume`, validación finita, 27 vecinos euclídeos, `Counter` de aristas y material mayoritario superviviente |
| `H-B6` | `solid.py` | `SERIO` | `to_glb()` con `materials=()` emitía `"material":0` sin `"materials"`; sin guarda de rango/vacío | Rechazo de sólido vacío y rangos inválidos; submallas con `material = -1` cuando `materials=()` |
| `H-B7` | `validate.py` | `CORRUPTOR` | Desambiguación `f"{base_name}_{pos}"` colisionaba y ocultaba un nodo abierto (`"a_2"`) | `_unique_name` busca primer sufijo `_k` libre |
| `H-B8` | `pipe.py` | `SERIO` | `max_ops` no acotaba triángulos ni teselación (`15× a=a+a` → `393.216` tri; `cylinder(1,1,1e30)` colgaba) | `DEFAULT_MAX_TRIANGLES=200_000`, `MAX_PIPE_SEGMENTS=1024`, `MAX_PIPE_RINGS=512`, `MAX_PIPE_ARRAY=4096` |
| `H-B9` | `pipe.py` | `SERIO` | `1e40`/`1e400`/`1e30`/`'('*1200` producían `inf`, `Solid.empty()`, `OverflowError`, `ValueError` o `RecursionError` | Validación finita/`float32`/`int32` y límite `MAX_PIPE_DEPTH=64` |
| `H-B10` | `pipe.py` | `MENOR` | `split("#", 1)` cortaba `#` dentro de cadenas entrecomilladas | Comentarios `#` ignorados dentro de `_tokenize` fuera de comillas |
| `H-B11` | `solid.py` | `SERIO` | `revolve` ponía tapas en perfiles cerrados (`prof[0]==prof[-1]`), dando `nm=48` en un toro | Detección `is_closed` sin tapas ni anillo duplicado (sólido de género 1 estanco, `euler=0`) |
| `H-B12` | `test_geometry_solid.py` | `SERIO` | Puntos ciegos de `G4`–`G6` y `G8` (`Solid.repair`, multi-material, `to_glb()`, `euler`, etc.) | Ampliado `test_geometry_solid.py` con regresiones y verificaciones completas |
| `H-B13` | `validate.py` | `MENOR` | `validate_glb_topology` re-parseaba `N+2` veces y convertía `"name": null` en `"None"` | Un único `parse_glb` + `_merge_work` y fallback limpio para nombres vacíos/`None` |
| `H-B14` | `pipe.py` | `MENOR` | Faltaba `seen_exp` en `_tokenize` y el docstring de `parse_pipe` no declaraba grados | Añadido `seen_exp` y documentadas rotaciones en **grados** |
| `H-C1` | `preview.py` | `SERIO` | `mat_id=-1` («sin material») colisionaba con `1` por `abs(mat_id) % len(_DEFAULT_PALETTE)` | Color neutro dedicado `_UNMATERIALED_COLOR` para `mid < 0` |
| `H-C2` | `preview.py` | `SERIO` | Triángulos sin `submesh` recibían `0`; `submeshes` no validaba signo/rango/múltiplo de 3 ni `MeshAsset` | Default `-1`, validación estricta de `vertices`, `indices` y `submeshes` lanzando `GeometryError` |
| `H-C3` | `preview.py` | `SERIO` | Salto `96×` entre `(1,0,0)` y `(2,0,0)`; `NaN`/fuera de rango y tipos inválidos de `materials` | `_validate_materials` estricto (solo enteros `0..255` si todos `int` y alguno `> 1`, si no `[0..1]` finitos) |
| `H-C4` | `preview.py` | `SERIO` | Encuadre incluía vértices no referenciados y `zbuf` en `float32` perdía precisión en `z=-1e7` | Encuadre sobre `np.unique(faces)` y `zbuf` en `float64` |
| `H-C5` | `preview.py` | `SERIO` | Umbral absoluto `n_len <= 1e-12` borraba `box(1e-6)`; `NaN`/`Inf` daban `ValueError` crudo | Normal calculada en coordenadas escaladas y validación finita |
| `H-C6` | `preview.py` | `MENOR` | `render_quad_preview` truncaba `size` impar y las líneas divisorias pisaban píxeles de escena | Tamaño exacto `size×size` con divisor de 1 px entre cuadrantes (`w_left`/`w_right`, `h_top`/`h_bottom`) |
| `H-C7` | `preview.py` | `MENOR` | `background` sin validar (`OverflowError`, alfa ignorado, floats truncados) | `_validate_background` exige 3 enteros en `0..255` |
| `H-C8` | `preview.py` | `MENOR` | Silueta por profundidad marcaba siempre arriba/izq aunque fuera el fondo | Comparación `near_top` / `near_left` para oscurecer siempre el píxel más cercano |
| `H-C9` | `test_geometry_preview.py` | `SERIO` | `18/22` mutantes sobrevivían en `preview.py` (z-buffer, silueta, materiales, RGB/alfa, etc.) | Tests reforzados verificando orden de profundidad, RGB, silueta simétrica, materiales y `mat_id=-1` |
| `H-C10` | `demo_geometry.py` | `MENOR` | `slice(..., 4) \| paint("top", 1)` sobrescribía el material `4` (`"corte"`), dejando 4 submallas | `paint("top", 1)` movido antes de `slice(..., 4)` → **5 submallas** reales |
| `H-C11` | `test_layering.py` | `SERIO` | `_check_l2_limpio` omitía `'engine.runtime'` (falso verde si se importaba `runtime`) | Añadido `'engine.runtime'` a `_check_l2_limpio` |

## Cifras antes y después de los arreglos clave

- **`H-A1` / `H-B2` (`simplify_coplanar`):**
  - Cubo `2×2` con `+Y` abombada `+0.1`: antes `bnd=12, wt=False`; después **`bnd=0, wt=True, V=1.025000`**.
  - Cubo `subdiv4` multi-material: antes `bnd=6..32, wt=False`; después **`bnd=0, wt=True, mats={0,1}, V=1.000000`**.
  - Cubo `8×8` uniforme sigue colapsando a **12 triángulos** (`wt=True, V=1.000000`).
- **`H-A2` (cavidades en `repair_mesh`):**
  - Cubo hueco `4³ - 2³`: antes `V=72.0, flipped=12`; después **`V=56.0, flipped=0, wt=True`**.
  - Tres capas concéntricas (`6³ - 4³ + 2³ = 160`): **`V=160.0000, wt=True`**.
- **`H-A3` (caras opuestas):**
  - Dos cubos compartiendo cara en `x=0.5`: antes `nm=4, V=2.166667`; después **`nm=0, folded_faces=0, wt=True, V=2.000000`**.
- **`H-A4` (`_weld_index_map`):**
  - Par en frontera `0.5·eps` (`dist=2e-15`): antes `welded=2`; después **`welded=1`**.
  - Diagonal `1.6974·eps > eps`: antes `welded=1`; después **`welded=2`**.
  - Coordenadas `1e13 / 1e15 / 9e18`: antes `welded=1`; después **`welded=3`**.
- **`H-B1` (`slice_plane` en tubo hueco):**
  - Tubo cilíndrico `r=0.5/1.0, h=2`: antes `wc=64, euler=2, V=2.8613 (+22,2 %)`; después **`wc=0, euler=0, wt=True, V≈2.3411`**.
- **`H-B5` (`slice_plane` en `u_shape` y `stack`):**
  - `stack` en `y=0`: antes `nm=5`; después **`wt=True, nm=0, ff=0, V=1.0000`**.
  - `u_shape` en `y=0`: **`wt=True, nm=0, bnd=0`** (`V=3.0` / `V=2.0`).
  - `u_shape` en `z = 0.5 * DEFAULT_WELD_EPS`: antes `GeometryError: contorno abierto`; después **`boundary_edges=0, V≈2.5`**.
- **`H-C10` (`demo_geometry.py`):**
  - Antes: `GLB: 35732 B · 4 submallas` (material `4` perdido).
  - Después: **`GLB: 35968 B · 5 submallas · estanco=True`**.

## Campaña de mutantes ampliada

14 mutantes reales + 1 control inocuo sobre `src/engine/geometry/`:

| Mutante | Veredicto |
|---|---|
| `M1_scale_sin_invertir_winding` | **MUERE** |
| `M2_repair_sin_orientar_fuera` | **MUERE** |
| `M3_repair_ignora_paridad_cavidad` | **MUERE** |
| `M4_slice_ignora_tapa` | **MUERE** |
| `M5_slice_ignora_huecos` | **MUERE** |
| `M6_solid_repair_pierde_materiales` | **MUERE** |
| `M7_simplify_sin_anclar_costuras` | SOBREVIVE *(el bucle de punto fijo protege `D1` como defensa en profundidad redundante)* |
| `M8_pinch_vertex_ciego` | **MUERE** |
| `M9_folded_face_ciego` | **MUERE** |
| `M10_pipe_ignora_max_triangles` | **MUERE** |
| `M11_preview_sin_culling` | **MUERE** |
| `M12_preview_invierte_zbuf` | **MUERE** |
| `M13_preview_sin_silueta_cercana` | **MUERE** |
| `M14_preview_colision_mat_negativo` | **MUERE** |
| `M15_control_inocuo` | SOBREVIVE *(esperado)* |

Resultado: **13/14 mutantes reales muertos** (`M15` vivo).
