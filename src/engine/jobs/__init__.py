"""engine.jobs — L2: scheduler declarativo de sistemas ECS.

Diseño en docs/design/frame-v1.md (v1.1) y ADR-0005. Capa L2: importa
engine.core (L1) y engine.ecs (L2); jamás L0 — el `SystemContext` no lleva
recursos gráficos a propósito.
"""

from engine.jobs.executors import Executor, SequentialExecutor, ThreadPoolExecutor
from engine.jobs.schedule import (
    MainThread,
    Schedule,
    ScheduleError,
    ScheduleStats,
    Structural,
    SystemContext,
)

__all__ = [
    "Executor",
    "MainThread",
    "Schedule",
    "ScheduleError",
    "ScheduleStats",
    "SequentialExecutor",
    "Structural",
    "SystemContext",
    "ThreadPoolExecutor",
]
