"""Dictator overlay UI package. Re-exports the monitor singleton."""
from .monitor import OverlayMonitor, monitor

__all__ = ["monitor", "OverlayMonitor"]
