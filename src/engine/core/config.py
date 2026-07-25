"""Configuración del motor (L1).

Los modos de ejecución y la política de GC son contratos de primera clase
(ADR-0006): el motor jamás toca estado global del proceso (gc, hilos) sin
que la configuración lo autorice explícitamente.
"""

import enum
from dataclasses import dataclass


class RunMode(enum.Enum):
    """Modo de ejecución (ADR-0006).

    DEV: iteración primero — GC activo, recarga, validaciones de contrato.
    PERF: presupuesto p99 primero — disciplinas de Constitución §5–§6.
    """

    DEV = "dev"
    PERF = "perf"


class GcPolicy(enum.Enum):
    """Quién gobierna el recolector de basura del proceso (Constitución §6).

    HOST: «huésped educado» — el motor no toca ``gc`` global (default).
    ENGINE: el motor posee el proceso — freeze tras arranque y disable
        durante el bucle, solo efectivo en ``RunMode.PERF``.
    """

    HOST = "host"
    ENGINE = "engine"


@dataclass(slots=True, frozen=True)
class EngineConfig:
    """Configuración inmutable de una instancia del motor."""

    app_name: str = "motor-app"
    mode: RunMode = RunMode.DEV
    gc_policy: GcPolicy = GcPolicy.HOST
    max_frame_dt: float = 0.25
    stats_window: int = 600

    def __post_init__(self) -> None:
        if self.max_frame_dt <= 0.0:
            raise ValueError("max_frame_dt debe ser positivo")
        if self.stats_window <= 0:
            raise ValueError("stats_window debe ser positivo")
