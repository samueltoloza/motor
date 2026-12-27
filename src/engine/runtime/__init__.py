"""engine.runtime — L3: raíz de composición del motor.

Compone ventana (L0), RHI (L0), mundo (L2), schedule (L2) y features (L3) en
un frame coherente. Es el único módulo que conoce todas las capas a la vez:
por eso vive arriba y nadie lo importa.
"""

from engine.runtime.engine import Engine, EngineContext, FramePhaseStats, GcLadderConfig
from engine.runtime.replay import ReplayTape

__all__ = ["Engine", "EngineContext", "FramePhaseStats", "GcLadderConfig", "ReplayTape"]
