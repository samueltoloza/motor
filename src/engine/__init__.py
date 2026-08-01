"""Motor — motor de videojuegos en Python 3.14.

Capas (docs/01-ARQUITECTURA.md):
    engine.platform  L0 — frontera de plataforma: ventana/input (glfw)
    engine.rhi       L0 — Render Hardware Interface (backend wgpu)
    engine.core      L1 — lifecycle, eventos, config, logging, tiempo, plugins
    engine.ecs       L2 — arquetipos con columnas numpy
    engine.jobs      L2 — scheduler declarativo por read/write sets
    engine.assets    L2 — identidad, cocinado, carga sin bloquear, hot reload
    engine.render    L3 — features de render que consumen el ECS
    engine.ai        L3 — utility AI por lotes, time-slicing, consulta espacial
    engine.runtime   L3 — el Engine: raíz de composición y ciclo de frame

La regla de dependencia es estricta: las capas solo importan hacia abajo.
Ningún tipo de las bibliotecas de frontera (wgpu, glfw) escapa de L0.

El paquete raíz **no reexporta nada**: cada subpaquete es el punto de entrada de
su capa, y ``__all__`` está aquí para declararlo explícitamente en vez de dejarlo
indefinido. Importa desde el subpaquete: ``from engine.ecs import World``.
"""

__version__ = "0.1.0.dev0"

__all__ = ["__version__"]
