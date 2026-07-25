"""Motor — motor de videojuegos en Python 3.14.

Capas (docs/01-ARQUITECTURA.md):
    engine.platform  L0 — frontera de plataforma: ventana/input (glfw)
    engine.rhi       L0 — Render Hardware Interface (backend wgpu)
    engine.core      L1 — lifecycle, eventos, config, logging, tiempo, plugins

La regla de dependencia es estricta: las capas solo importan hacia abajo.
Ningún tipo de las bibliotecas de frontera (wgpu, glfw) escapa de L0.
"""

__version__ = "0.1.0.dev0"
