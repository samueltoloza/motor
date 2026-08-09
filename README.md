# Motor

Motor de videojuegos profesional en Python 3.14. Arquitectura modular conceptualmente comparable a Unreal Engine; nicho competitivo: **el motor de iteración más rápida del mundo** para juegos de sistemas y simulación en PC.

**Estado:** Fase 5b cerrada — **el circuito está cerrado**: un `.glb` de disco se cocina, se carga con memmap y se dibuja; varias mallas conviven con un draw cada una; y te mueves por la escena con teclado y ratón mientras editas el asset y aparece solo. Informes: [1](docs/fase1-informe.md) · [2](docs/fase2-informe.md) · [3](docs/fase3-informe.md) · [4](docs/fase4-informe.md) · [5a](docs/fase5-informe.md) · [5b](docs/fase5b-informe.md). Siguiente: Fase 5c — texturas y materiales.

Pruébalo: `uv run python examples/visor_glb.py --editar` (WASD para moverte, ratón derecho para mirar; la pirámide se reescribe sola cada 2 s y la verás cambiar sin reiniciar).

Para desarrollar: `uv sync --group dev` y `.\scripts\check.ps1 -Hardware` (CI local).
Demos: `uv run python examples/ecs_cubes.py 100000` (motor completo; añade `--headless` para medir CPU sin GPU compitiendo, `--dev` para el modo con validaciones) · `examples/instanced_cubes.py` · `examples/clear_window.py`.
Benchmarks: `s5_ecs.py` (escenario ECS), `s5_ecs_overhead.py` (coste de la abstracción, medición pareada), `s6_layout.py` (layout CPU vs GPU).

## Empieza aquí

**[Manual de uso](docs/manual/manual.html)** — cómo se construye un juego con este motor: el paradigma, cada término explicado, código de todas las piezas e ilustraciones. Si es tu primer contacto con el proyecto, este es el documento.

En PDF: `python scripts/build_manual.py` genera `docs/manual/Motor-Manual.pdf` (26 páginas). **Todos sus ejemplos se ejecutan** con `python examples/manual_verificado.py`, y el generador se niega a producir el PDF si alguno falla.

Ejemplos acompañantes: `uv run python examples/tutorial_particulas.py` (paso a paso comentado) y `examples/manual_verificado.py` (los bloques del manual, uno a uno).

**[Guía del motor](docs/GUIA.md)** — anterior al manual y **parcialmente desfasada** (llega hasta la Fase 5). Conserva las analogías largas y el recorrido del frame línea a línea, que el manual resume.

## Documentos fundacionales

| Documento | Contenido |
|---|---|
| [Constitución](docs/00-CONSTITUCION.md) | Normas supremas: misión, nicho y renuncias; política de frontera nativa; runtime; presupuestos p99; reglas de hot path; GC; modos de ejecución; proceso |
| [Arquitectura global](docs/01-ARQUITECTURA.md) | Principio «CPU delgada, GPU gorda»; capas L0–L5 y regla de dependencia; plugins; ciclo de vida del frame; mapa de módulos |
| [Roadmap](docs/02-ROADMAP.md) | Fases 0–7+ con criterios de salida medibles; registro de riesgos vivos |

## Diseños de subsistema

- [RHI v1](docs/design/rhi-v1.md) — API gráfica del motor (Fase 2)
- [ECS v1](docs/design/ecs-v1.md) — arquetipos columnar y queries duales (Fase 3)

## Decisiones registradas (ADRs)

1. [ADR-0001](docs/adr/ADR-0001-runtime.md) — CPython ≥3.14.5 estándar; GC gestionado; free-threading como upside
2. [ADR-0002](docs/adr/ADR-0002-frontera-nativa.md) — Política de frontera nativa de tres niveles
3. [ADR-0003](docs/adr/ADR-0003-stack-grafico.md) — wgpu-py tras una RHI de tres niveles; arquitectura GPU-driven
4. [ADR-0004](docs/adr/ADR-0004-ecs.md) — ECS de arquetipos con columnas numpy SoA; API de queries dual
5. [ADR-0005](docs/adr/ADR-0005-concurrencia.md) — Scheduler declarativo con ejecutores intercambiables
6. [ADR-0006](docs/adr/ADR-0006-modos-ejecucion.md) — Modos desarrollo/rendimiento como contrato de primera clase

Las decisiones se fundamentan en una investigación multi-agente con verificación adversarial (2026-07-25) sobre el estado real de Python 3.14 (free-threading, subinterpretadores, JIT, reversión del GC incremental en 3.14.5), el ecosistema gráfico Python (wgpu-py/WebGPU) y los precedentes históricos de motores en Python.
