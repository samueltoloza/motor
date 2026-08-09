"""engine.core — L1: infraestructura pura del motor.

No conoce render, ventanas ni juegos. No importa nada de L0.
"""

from engine.core.clock import FrameClock, FrameStats
from engine.core.config import EngineConfig, GcPolicy, RunMode
from engine.core.events import EventBus
from engine.core.gametime import FIXED_DT, MAX_STEPS, GameClock
from engine.core.lifecycle import Application, AppState
from engine.core.log import configure_logging, get_logger
from engine.core.plugins import Plugin, PluginError, PluginInfo, PluginRegistry

__all__ = [
    "FIXED_DT",
    "MAX_STEPS",
    "AppState",
    "Application",
    "EngineConfig",
    "EventBus",
    "FrameClock",
    "FrameStats",
    "GameClock",
    "GcPolicy",
    "Plugin",
    "PluginError",
    "PluginInfo",
    "PluginRegistry",
    "RunMode",
    "configure_logging",
    "get_logger",
]
