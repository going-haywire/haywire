"""Setup for this folder's graph tests: a validation clock that never fires, and a graph built per file."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from haywire.core.graph.scheduler import ScheduleHandle
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di


class _Held:
    """The handle of a batch that never runs on its own: cancelling it changes nothing."""

    def cancel(self) -> None:
        return None


class HeldScheduler:
    """A validation clock that never fires: every mark waits for ``graph.force_validation()``.

    The debounce is the process's clock, the one edge the validation pipeline has (CS-V3).
    Holding it lets several marks share one batch without waiting on time, and starts no
    timer thread that could outlive the test.
    """

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> ScheduleHandle:
        return _Held()


@contextmanager
def session_ambient(library_system: Any) -> Iterator[None]:
    """Make the session library system ambient while a module fixture builds its graph.

    A graph builds its nodes through the ambient factories, as ``own_ambient_di`` in
    ``tests/conftest.py`` says; that fixture is per test. What was ambient before is put
    back on exit, so the file's tests start from the ambient context they would have had.
    """
    from haywire.core.di import context as di_context
    from haywire.core.di.config import set_global_injector, set_library_system

    snap = _snapshot_ambient_di()
    set_library_system(library_system)
    set_global_injector(library_system.injector)
    di_context.set_node_factory(library_system.get_node_factory())
    di_context.set_adapter_factory(library_system.get_adapter_factory())
    di_context.set_type_registry(library_system.get_type_registry())
    di_context.set_settings_registry(library_system.get_settings_registry())
    try:
        yield
    finally:
        _restore_ambient_di(snap)
