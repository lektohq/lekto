"""Adapters to the operating system: the system clock, child processes, files written beside their
place (`files`)."""

from lekto.adapters.outbound.system.clock import SystemClock
lazy from lekto.adapters.outbound.system.process import Completed, run_process

__all__ = ["Completed", "SystemClock", "run_process"]
