# Arquitectura Global

**Estado:** Propuesta — pendiente de ratificación
**Fecha:** 2026-07-25

Visión estructural del motor. Las decisiones que sustentan este documento están en los [ADRs](adr/); las normas, en la [Constitución](00-CONSTITUCION.md).

---

## 1. Principio rector: CPU delgada, GPU gorda

La física de CPython (~decenas de ns por operación de bytecode, objetos boxeados) dicta la arquitectura entera. El frame de un motor AAA se divide en tres clases de trabajo, y cada una tiene un destino distinto aquí:

| Clase de trabajo | Ejemplos | Destino en este motor |
|---|---|---|
| **Orquestación** | game loop, eventos, gameplay, gestión de recursos, UI lógica | Python idiomático (viable hasta ~10³–10⁴ entidades activas) |
| **Trabajo en masa CPU** | culling, skinning, partículas, sort de draws, transformaciones | numpy vectorizado por columnas **o** migrado a GPU compute — nunca bucles por-objeto |
| **Trabajo GPU** | raster, shading, post-proceso | GPU vía RHI, con el mínimo de llamadas Python por frame |

Este es el modelo Panda3D/Ren'Py **invertido**: los motores Python históricos pusieron el músculo en un núcleo C++; nosotros lo ponemos en la GPU y en columnas numpy, y Python es el cerebro. Es la única configuración coherente con la política de frontera nativa.

## 2. Capas y regla de dependencia

Las dependencias apuntan **solo hacia abajo**. Ningún módulo importa de una capa superior. La comunicación ascendente es por eventos/interfaces registradas.

```mermaid
graph TD
    subgraph L5["L5 · Productos"]
        Launcher --- ProjectWizard["Project Wizard"] --- Templates["Template Generator"]
    end
    subgraph L4["L4 · Herramientas"]
        Editor --- Profilers["Profiler / Frame Debugger"] --- DocGen["Doc Generator"] --- Console
    end
    subgraph L3["L3 · Motor de alto nivel"]
        Scene["Scene / Prefab"] --- Renderer --- Physics["Física"] --- Audio --- AI["IA / Navegación"] --- Anim["Animación"] --- UI --- Net["Networking"] --- Particles["Partículas"] --- Terrain["Terreno/Foliage"]
    end
    subgraph L2["L2 · Runtime"]
        ECS --- Jobs["Job System"] --- Assets["Asset System / Streaming"] --- Spatial["Estructuras espaciales"] --- RenderGraph["Render Graph"] --- Materials["Material/Shader System"] --- Scripting --- HotReload["Hot Reload"] --- Serial["Reflection / Serialization"]
    end
    subgraph L1["L1 · Core"]
        Kernel["App Lifecycle"] --- Events["Event Bus"] --- Config --- Log["Logging"] --- Time --- Math["Math (SoA)"] --- Plugin["Plugin Registry"] --- Memory["Buffer/Pool Manager"]
    end
    subgraph L0["L0 · Frontera de plataforma"]
        RHI["RHI (wgpu-py)"] --- Window["Platform Window/Input (glfw)"] --- AudioDev["Audio Device"] --- FS["Filesystem/IO"]
    end
    L5 --> L4 --> L3 --> L2 --> L1 --> L0
```

Notas de capas:

- **L0** es el único lugar donde viven los bindings de la lista blanca (Constitución §2). Ningún tipo de `wgpu`, `glfw` o del backend de audio escapa de L0: la RHI y Platform exponen tipos propios. Es el seguro existencial contra dependencias pre-1.0.
- **Excepción transversal única:** `engine.core.log` es infraestructura sin dependencias (capa fina sobre la stdlib) y puede importarse desde L0. Ningún otro módulo de L1 goza de esta excepción; el test de capas lo verifica módulo a módulo.
- **L1 Core** no conoce juegos ni render: es infraestructura pura (lifecycle, eventos, config, logging, tiempo, math, pools, plugins).
- **L2 Runtime** es el corazón data-oriented: ECS, jobs, assets, estructuras espaciales, render graph, materiales, scripting, hot reload, serialización/reflexión.
- **Las estructuras espaciales son L2 y no L3** (`engine.spatial`, Fase 7). La regla que lo decide: una rejilla uniforme **no sabe qué indexa** —recursos para la IA, agentes para la física— así que es un dato, no una política, y quien la usa declara sus propios radios, cotas y cadencias. Bajó desde `engine.ai` porque `engine.ai` y `engine.physics` son **ambos L3**, y dos módulos de la misma capa no pueden depender entre sí. El caso general: **si dos módulos de L3 necesitan la misma estructura y ninguno de los dos es dueño natural de ella, la estructura es de L2.**
- **L3** son los sistemas de dominio, todos implementados **como plugins** sobre L2.
- **L4/L5** herramientas y productos; el Editor es un cliente privilegiado del Runtime, nunca una dependencia de él.

## 3. Sistema de plugins como columna vertebral

Todo L3+ es un plugin. Un plugin declara: identidad y versión, dependencias (de otros plugins e interfaces de L1/L2), sistemas ECS que registra (con sus read/write sets), assets/importers que aporta, y puntos de extensión que expone. El núcleo del motor debe poder arrancar sin ningún plugin (headless: útil para tests, cook de assets y servidores dedicados).

## 4. El frame (ciclo de vida)

```
┌─ Frame N ────────────────────────────────────────────────────────┐
│ 1. Platform: bombeo de eventos (glfw) → colas de input           │
│ 2. Drenar colas del IOThread (assets listos, red) — mensajes     │
│    inmutables o de propiedad transferida                         │
│ 3. Simulación: scheduler ejecuta etapas de sistemas ECS según    │
│    DAG de read/write sets; command buffers difieren cambios      │
│    estructurales al fin de cada etapa                            │
│ 4. Extracción: sistemas de render producen columnas numpy en     │
│    layout GPU (instancias, matrices, draws)                      │
│ 5. Render graph: compila passes → RHI emite command buffers      │
│    (render bundles pre-grabados, write_buffer en bloque,         │
│    indirect draws) — presupuesto: centenares de llamadas         │
│ 6. Present + fin de frame: timers, contadores, gc.collect(0) si  │
│    hay presupuesto y el modo lo permite                          │
└──────────────────────────────────────────────────────────────────┘
   IOThread (asyncio TaskGroup): streaming de assets, red,
   telemetría, watchers de hot-reload — nunca toca datos del frame
   salvo por las colas del paso 2.
```

Simulación y render operan sobre datos del ECS; la extracción (paso 4) es la única frontera entre ambos, lo que deja preparada la evolución futura a render thread separado sin rediseño.

## 5. Módulos del motor → mapa de capas

Asignación de los módulos objetivo del proyecto a capas (los no listados derivan de estos):

| Capa | Módulos |
|---|---|
| L0 | RHI, Window System, Input (raw), Audio Device, Filesystem |
| L1 | Core, Memory (pools/buffers), Math, Plugin System, Console (backend), Telemetry (backend), Crash Reporter |
| L2 | ECS, Job System/Task Scheduler, Asset System/Database/Pipeline, Resource Manager, Streaming, **Estructuras espaciales** (`engine.spatial`), Render Graph, Material/Shader System, Reflection, Serialization, Scripting API, Hot Reload, Testing Framework |
| L3 | Renderer (Forward+/Clustered, HDR, PBR, IBL, sombras, SSAO/SSR, GI preparada), Lighting, Physics, Audio, Animation (+Graph), Particles, AI/Navigation, Networking, Terrain/Landscape/Foliage, UI, Scene/Prefab, Visual Scripting (runtime) |
| L4 | Editor (Scene View, Inspector, Hierarchy, Content Browser, Material/Shader/Animation Editors, Sequencer, Graph Editor), Profilers (CPU/GPU/Memory/Frame Debugger), Debug Tools, Documentation Generator |
| L5 | Launcher, Project System, Build System, Project Wizard, Template Generator |

## 6. Decisiones estructurales clave (resumen ejecutivo)

| Área | Decisión | ADR |
|---|---|---|
| Estado implementado | L0 (`engine.platform`, `engine.rhi`) y L1 (`engine.core`) desde Fase 1–2; **L2 arranca con `engine.ecs`** (Fase 3) | — |
| Runtime | CPython ≥3.14.5 estándar; free-threading como upside validado en CI | [ADR-0001](adr/ADR-0001-runtime.md) |
| Dependencias | Frontera nativa de 3 niveles, lista blanca cerrada | [ADR-0002](adr/ADR-0002-frontera-nativa.md) |
| Gráficos | wgpu-py único backend 1–2 años, tras RHI propia de 3 niveles (core WebGPU / feature bits / escape hatch); GPU-driven; WGSL hoy, Slang mañana | [ADR-0003](adr/ADR-0003-stack-grafico.md) |
| ECS | Arquetipos sin chunks, columnas numpy SoA, API de queries dual (columnar/entidad), command buffers, change detection gruesa | [ADR-0004](adr/ADR-0004-ecs.md) |
| Concurrencia | Scheduler declarativo por read/write sets con ejecutores intercambiables; secuencial determinista como contrato hoy | [ADR-0005](adr/ADR-0005-concurrencia.md) |
| Modos | Desarrollo (dinamismo total) vs Rendimiento (disciplinas GC/slots), ambos de primera clase | [ADR-0006](adr/ADR-0006-modos-ejecucion.md) |
| Audio | `sounddevice` (PortAudio) tras `AudioDevice`; mezcla en el hilo del frame y **callback de copia**; invariante: ningún retenedor atómico del GIL con el flujo abierto | [ADR-0007](adr/ADR-0007-audio.md) |
