# Motor

Motor de videojuegos profesional en Python 3.14. Arquitectura modular conceptualmente comparable a Unreal Engine; nicho competitivo: **el motor de iteración más rápida del mundo** para juegos de sistemas y simulación en PC.

**Estado:** Fase 2 cerrada — RHI v1 completa (recursos, pipelines WGSL con layouts declarativos, passes multi-attachment, timestamps de GPU sin stalls, stats por frame) y primer render real: **100.000 cubos instanciados a 60 fps con ~1 ms de CPU Python**, la tesis GPU-driven demostrada empíricamente. Informes: [Fase 1](docs/fase1-informe.md) · [Fase 2](docs/fase2-informe.md). Siguiente: Fase 3 — ECS v1.

Para desarrollar: `uv sync --group dev` y `.\scripts\check.ps1 -Hardware` (CI local). Demos: `uv run python examples/instanced_cubes.py 100000` · `examples/clear_window.py`.

## Documentos fundacionales

| Documento | Contenido |
|---|---|
| [Constitución](docs/00-CONSTITUCION.md) | Normas supremas: misión, nicho y renuncias; política de frontera nativa; runtime; presupuestos p99; reglas de hot path; GC; modos de ejecución; proceso |
| [Arquitectura global](docs/01-ARQUITECTURA.md) | Principio «CPU delgada, GPU gorda»; capas L0–L5 y regla de dependencia; plugins; ciclo de vida del frame; mapa de módulos |
| [Roadmap](docs/02-ROADMAP.md) | Fases 0–7+ con criterios de salida medibles; registro de riesgos vivos |

## Decisiones registradas (ADRs)

1. [ADR-0001](docs/adr/ADR-0001-runtime.md) — CPython ≥3.14.5 estándar; GC gestionado; free-threading como upside
2. [ADR-0002](docs/adr/ADR-0002-frontera-nativa.md) — Política de frontera nativa de tres niveles
3. [ADR-0003](docs/adr/ADR-0003-stack-grafico.md) — wgpu-py tras una RHI de tres niveles; arquitectura GPU-driven
4. [ADR-0004](docs/adr/ADR-0004-ecs.md) — ECS de arquetipos con columnas numpy SoA; API de queries dual
5. [ADR-0005](docs/adr/ADR-0005-concurrencia.md) — Scheduler declarativo con ejecutores intercambiables
6. [ADR-0006](docs/adr/ADR-0006-modos-ejecucion.md) — Modos desarrollo/rendimiento como contrato de primera clase

Las decisiones se fundamentan en una investigación multi-agente con verificación adversarial (2026-07-25) sobre el estado real de Python 3.14 (free-threading, subinterpretadores, JIT, reversión del GC incremental en 3.14.5), el ecosistema gráfico Python (wgpu-py/WebGPU) y los precedentes históricos de motores en Python.
