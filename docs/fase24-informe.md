# Fase 24 — informe: `engine.geometry` (sólidos, topología, DSL `pipe` y preview PNG sin GPU)

**Estado:** **CERRADA** el 2026-12-23 · cuatro subsistemas (**86–89**) · **criterios `G1`–`G8` verificados** · **revisión adversarial completada ([acta](fase24-revision.md))**
**Licencia:** MIT limpio (implementación 100 % propia; cero código de terceros GPL)
**Diseño:** [v1](design/fase24-v1.md) · **Revisión:** [acta completa](fase24-revision.md) · **Demo:** `examples/demo_geometry.py`

Inspirado conceptualmente en herramientas CAD declarativas ligeras para agentes (`wrong-nebula/sculta`, GPL-3.0, **no** enlazada ni copiada), este paquete añade a `Motor` un flujo L2 headless, determinista y comprobable para modelado sólido, auditoría/reparación topológica, simplificación coplanar de colisión y previsualización PNG 4-vistas sin GPU ni ventana.

## 1. Qué entrega

| # | Subsistema | Dónde |
|---|---|---|
| **86** | Auditoría topológica (incl. `non_manifold_vertices`, `folded_faces`), soldado euclídeo en 27 celdas con claves arbitrarias, reparación con cancelación de opuestos y paridad de cavidades, *ear clipping* 2D y simplificación coplanar sin *T-junctions* | `src/engine/geometry/topology.py` |
| **87** | Modelo sólido inmutable `Solid` (validación estricta, `write=False`, `revolve` cerrado, `slice_plane` con huecos anidados, `repair` preservando materiales, `simplify_coplanar` multi-material, `to_glb` válido sin paleta) + DSL declarativo seguro `parse_pipe` (con cotas `max_ops`, `max_triangles`, teselación y profundidad) | `src/engine/geometry/solid.py`, `src/engine/geometry/pipe.py` |
| **88** | Codificador PNG puro (`struct`+`zlib`) y rasterizador ortográfico CPU (`float64` `zbuf`, silueta simétrica del lado cercano, tamaño `size×size` exacto sin pisar escena) | `src/engine/geometry/preview.py` |
| **89** | Validación topológica de `.glb` en un solo parseo y sin colisiones de nombre, API pública, frontera L2 (`engine.runtime` incluido) y demo ejecutable | `src/engine/geometry/validate.py`, `src/engine/geometry/__init__.py`, `examples/demo_geometry.py` |

Tamaño medido tras los arreglos de la revisión adversarial:
- `src/engine/geometry/`: **7 ficheros · 3.633 líneas**.
- `tests/test_geometry_*.py`: **3 ficheros · 1.117 líneas**.
- `tests/test_layering.py`: `"geometry"` en `_L2_LIMPIOS` y `'engine.runtime'` añadido a `_check_l2_limpio`.
- `tests/test_idioma.py`: `preview.py`, `solid.py` y `validate.py` en `DEUDA` con `["indices"]` por referencia a `MeshAsset.indices` (mismo precedente que `src/engine/render/level.py`).

## 2. Revisión adversarial

Ejecutada en dos tandas independientes ([acta completa](fase24-revision.md)):
- **3 revisores** (`A`, `B`, `C`) emitieron **37 hallazgos** con reproductor ejecutado.
- **2 refutadores** independientes confirmaron **37/37** (**10 `CORRUPTOR`, 19 `SERIO`, 8 `MENOR`**, **0 refutados**).
- Todos los **37** hallazgos (más un micro-borde en `Solid.slice_plane` a `z = 0.5 * DEFAULT_WELD_EPS`) quedaron corregidos y cubiertos con regresiones.
- Campaña ampliada de mutantes: **13/14 mutantes reales muertos** (`M7` protegido por la defensa redundante de punto fijo sobre `D1`; `M15` control inocuo vivo).

## 3. Salida de `examples/demo_geometry.py`

```text
Solido: 308 tri · estanco=True · V=46.754 · comps=8
Colision simplificada: 308 -> 284 tri · rejilla (5, 6) (589 entradas, max_occ=73)
GLB: 35968 B · 1 nodo(s) · 5 submallas · extras=['motor_geometry']
  validar[templete]: tri=308 estanco=True dup=754
```

## 4. Deuda declarada

- **Sin booleanas CSG generales** (unión/resta/intersección entre mallas arbitrarias): `Solid.merge` concatena y `slice_plane` recorta por plano con tapa exacta (incluidos huecos anidados).
- **`simplify_coplanar` no simplifica parches con huecos internos:** conserva la geometría original cuando el borde no es un único ciclo simple.
- **Sin texturas embebidas ni *rigging*** en `Solid.to_glb` (emite materiales PBR escalares y UV planares).
- **Preview ortográfico en CPU (`numpy`)**: pensado para inspección headless y CI, no para renderizado en tiempo real.
- **`indices` en `DEUDA` de `tests/test_idioma.py`** para `preview.py`, `solid.py` y `validate.py` por referencia al atributo heredado `MeshAsset.indices`.
- **Incidencias preexistentes/de plataforma del CI `-Hardware`** (observadas en el cierre inicial de Fase 24, no modificadas): deuda #14 (audio), deuda #63 (`TestC14` `XPASS(strict)`) y deuda #66 (`test_backbuffer.py::TestC21`, 1 LSB sRGB en `187,516`).
