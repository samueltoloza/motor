# Fase 23 — informe (reencuadrada): huella exacta, cápsula cableada y rozamiento

**Estado:** **CERRADA (reencuadrada)** el 2026-12-23 · tres subsistemas de motor (**83–85**) · sin contenido de Mario/castillo
**Base git:** `aff9a6d` (commits `56e4777`, `7c14fef`, `aff9a6d`)
**Diseño original:** [v2](design/fase23-v2.md) · **Panel:** [acta](design/fase23-v1-panel.md) · **v1:** [conservado](design/fase23-v1.md)

Por decisión del director, los subsistemas **86–87** (generador de la explanada del castillo y mecánica portada de Mario) y los cambios experimentales posteriores en `games/plataformas/` y `src/engine/render/` se **descartaron** (`git reset --hard aff9a6d; git clean -fd`), conservando únicamente los tres subsistemas puros de motor en `engine.collision`.

## 1. Qué entrega

| # | Subsistema | Dónde | Commit |
|---|---|---|---|
| **83** | `TriangleGrid` inserta por **huella exacta** (rasterización conservadora SAT 2D) | `src/engine/collision/grid.py` | `56e4777` |
| **84** | La **cápsula cableada** en `ScalarDynamicWorld.step` | `src/engine/collision/dynamic.py`, `src/engine/collision/__init__.py` | `7c14fef` |
| **85** | **Rozamiento** y **umbral de pendiente andable** | `src/engine/collision/dynamic.py`, `src/engine/collision/__init__.py` | `aff9a6d` |

## 2. Qué se descartó (declarado)

- Commits `48bddef`, `451b168`, `326c5d8`, `cd36a26` (castillo, topografía de la referencia y mecánica de Mario).
- Borrador sin commitear de reorganización de `games/plataformas/` y sombreado horneado por vértice en `src/engine/render/`.
- Subsistema **81** (separación visual/colisión del castillo) y **82** (identificadores de superficie por submalla de colisión): no se implementaron al retirar el escenario del castillo.

## 3. Verificación

Se verificó la batería de los subsistemas 83–85 (`test_huella_exacta.py`, `test_capsula_cableada.py`, `test_rozamiento.py`), `test_layering.py`, `test_idioma.py` y el CI local `.\scripts\check.ps1` antes del commit de cierre.
