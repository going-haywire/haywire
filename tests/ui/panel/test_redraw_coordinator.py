"""``PanelRedrawCoordinator``: a long-lived host redraws when a signal one of its panels names arrives.

A panel declares ``redraw_on=``; the host (the Properties editor) redraws its whole tree when one
of those signals is published on its session, for any panel in its surfaces' ``hosts=`` tree. The
set follows the panel catalog: a panel installed or removed changes it, and the host redraws.
Requests in one turn of the event loop give one redraw, after them; with no loop running, each
request redraws at once. Construction subscribes to nothing; cleanup drops everything, a pending
redraw included. The expected values are the coordinator's docstrings, ``@panel``'s
``redraw_on=`` and the panel canon (*Rules*).

The registry is a real ``PanelRegistry`` filled from a library's folder by ``add_folder``;
installing and removing a second library are its ``add_folder`` and ``remove_folder``. The
session is a real studio session's, whose bus a panel's signal is published on. The async tests
run on the event loop, as the studio does; the redraw they wait for is the host's ``on_redraw``.
"""

from __future__ import annotations

import asyncio
import gc
import threading
import weakref
from collections.abc import Callable
from typing import Any

import pytest

from haywire.core.graph.scheduler import LoopScheduler
from haywire.ui.panel import PanelRedrawCoordinator
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_HOST_LIBRARY = (
    LIBRARY_PRELUDE
    + """
from dataclasses import dataclass


@dataclass(frozen=True)
class SigA(Signal):
    pass


@dataclass(frozen=True)
class SigB(Signal):
    pass


@dataclass(frozen=True)
class SigNested(Signal):
    pass


@dataclass(frozen=True)
class SigUnused(Signal):
    pass


class Props(Surface):
    id = surface_id("props")


class Flyout(Surface):
    id = surface_id("flyout")


class Quiet(Surface):
    id = surface_id("quiet")


@panel(surface=Quiet, label="QuietPanel")
class QuietPanel(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Props, hosts=(Flyout,), label="Host", redraw_on=(SigA,))
class Host(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Flyout, label="Nested", redraw_on=(SigNested,))
class Nested(BasePanel):
    def draw(self, ctx, layout): ...
"""
)

# A second library's panel on one of the host's surfaces (Props unless named), naming SigB.
_WANTS_B = """
from {package}.panels.host import {surface} as On, SigB
from haywire.ui.panel import BasePanel, panel


@panel(surface=On, label="WantsB", redraw_on=(SigB,))
class WantsB(BasePanel):
    def draw(self, ctx, layout): ...
"""


@pytest.fixture
def lib(panel_library: Callable[..., PanelLibrary]) -> PanelLibrary:
    """The host's library: its signals and surfaces, a panel naming SigA, a nested one naming SigNested."""
    return panel_library({"host": _HOST_LIBRARY})


class _Host:
    """What the Properties editor gives its coordinator: its surfaces, and a redraw, here counted."""

    def __init__(self, ctx: Any, lib: PanelLibrary, surfaces: Callable[[], list[Any]] | None = None) -> None:
        self.redraws = 0
        self.threads: list[threading.Thread] = []
        self._redrawn: asyncio.Event | None = None
        self.module = lib.module("host")
        self.session = ctx.session
        props = self.module.Props
        self.coordinator = PanelRedrawCoordinator(
            registry=lib.registry,
            session=ctx.session,
            on_redraw=self._redraw,
            surface_provider=surfaces or (lambda: [props]),
        )

    def publish(self, name: str) -> None:
        """Publish the host library's signal ``name`` on the session, as a panel's code does."""
        self.session.publish(getattr(self.module, name)())

    def _redraw(self) -> None:
        self.redraws += 1
        self.threads.append(threading.current_thread())
        if self._redrawn is not None:
            self._redrawn.set()

    def expect_redraw(self) -> None:
        """Start listening for the next ``on_redraw``; ``redrawn`` waits for it."""
        self._redrawn = asyncio.Event()

    async def redrawn(self) -> None:
        assert self._redrawn is not None
        await asyncio.wait_for(self._redrawn.wait(), timeout=5)


async def _settled() -> None:
    """Return once every redraw scheduled before the call has run.

    A sentinel is scheduled the way the coordinator schedules its redraw (``LoopScheduler``); its
    timer is armed after theirs, and the test resumes only on a later turn of the loop.
    """
    done = asyncio.Event()
    LoopScheduler().schedule(0, done.set)
    await asyncio.wait_for(done.wait(), timeout=5)


# =============================================================================
# Which signals redraw
# =============================================================================


def test_a_coordinator_not_started_redraws_on_nothing(ctx, lib):
    host = _Host(ctx, lib)

    host.publish("SigA")

    assert host.redraws == 0


@pytest.mark.parametrize(
    ("signal", "redraws"),
    [("SigA", 1), ("SigNested", 1), ("SigUnused", 0)],
    ids=["a panel's", "a nested panel's", "no panel's"],
)
def test_a_signal_a_panel_in_the_tree_names_redraws_the_host(ctx, lib, signal, redraws):
    """The union spans the ``hosts=`` tree: a panel deep in a flyout redraws the surface around it."""
    host = _Host(ctx, lib)
    host.coordinator.start()

    host.publish(signal)

    assert host.redraws == redraws


def test_a_host_whose_surface_list_fails_starts_with_no_redraws(ctx, lib):
    """``start`` must not raise into the editor's draw: the failure is logged."""

    def broken() -> list[Any]:
        raise RuntimeError("the host's surfaces can't be computed")

    host = _Host(ctx, lib, surfaces=broken)
    host.coordinator.start()

    host.publish("SigA")

    assert host.redraws == 0


# =============================================================================
# The catalog changes
# =============================================================================


def test_installing_a_panel_redraws_once_and_its_signal_redraws_from_then_on(ctx, lib, panel_library):
    host = _Host(ctx, lib)
    host.coordinator.start()
    host.publish("SigB")
    assert host.redraws == 0

    panel_library(
        {"wants_b": _WANTS_B.format(package=lib.identity.module_name, surface="Props")},
        registry=lib.registry,
    )
    assert host.redraws == 1

    host.publish("SigB")
    assert host.redraws == 2


def test_removing_a_panel_stops_its_signal_redrawing(ctx, lib, panel_library):
    host = _Host(ctx, lib)
    host.coordinator.start()
    other = panel_library(
        {"wants_b": _WANTS_B.format(package=lib.identity.module_name, surface="Props")},
        registry=lib.registry,
    )

    lib.registry.remove_folder(str(other.folder), other.identity)
    after_removal = host.redraws
    host.publish("SigB")
    host.publish("SigA")

    assert host.redraws == after_removal + 1  # SigA's, not SigB's


async def test_a_catalog_change_off_the_loop_is_reconciled_on_the_loop(user, ctx, lib, panel_library):
    """The library file watcher reports from its own thread; the session bus is the loop's."""
    host = _Host(ctx, lib)
    host.coordinator.start()
    host.expect_redraw()
    package = lib.identity.module_name

    await asyncio.to_thread(
        panel_library, {"wants_b": _WANTS_B.format(package=package, surface="Props")}, lib.registry
    )
    await host.redrawn()

    assert host.threads == [threading.main_thread()]


def test_a_host_whose_panels_name_no_signal_still_follows_the_catalog(ctx, lib, panel_library):
    """With nothing to subscribe to, the host still hears the catalog, so a panel installed later counts."""
    quiet = lib.module("host").Quiet
    host = _Host(ctx, lib, surfaces=lambda: [quiet])
    host.coordinator.start()
    host.publish("SigA")
    assert host.redraws == 0

    panel_library(
        {"wants_b": _WANTS_B.format(package=lib.identity.module_name, surface="Quiet")},
        registry=lib.registry,
    )
    host.publish("SigB")

    assert host.redraws == 2  # the install's, then SigB's


# =============================================================================
# One redraw per turn of the loop
# =============================================================================


async def test_signals_in_one_turn_redraw_once_after_them(user, ctx, lib):
    host = _Host(ctx, lib)
    host.coordinator.start()
    host.expect_redraw()

    host.publish("SigA")
    host.publish("SigNested")
    assert host.redraws == 0
    await host.redrawn()
    await _settled()

    assert host.redraws == 1


async def test_a_signal_after_the_redraw_redraws_again(user, ctx, lib):
    host = _Host(ctx, lib)
    host.coordinator.start()
    host.expect_redraw()
    host.publish("SigA")
    await host.redrawn()

    host.expect_redraw()
    host.publish("SigA")
    await host.redrawn()

    assert host.redraws == 2


def test_with_no_loop_running_each_signal_redraws_at_once(ctx, lib):
    host = _Host(ctx, lib)
    host.coordinator.start()

    host.publish("SigA")
    host.publish("SigA")

    assert host.redraws == 2


# =============================================================================
# Cleanup
# =============================================================================


def test_after_cleanup_neither_a_signal_nor_a_catalog_change_redraws(ctx, lib, panel_library):
    """Cleanup twice is safe: the editor cleans up on every teardown path."""
    host = _Host(ctx, lib)
    host.coordinator.start()

    host.coordinator.cleanup()
    host.coordinator.cleanup()
    host.publish("SigA")
    panel_library(
        {"wants_b": _WANTS_B.format(package=lib.identity.module_name, surface="Props")},
        registry=lib.registry,
    )

    assert host.redraws == 0


async def test_cleanup_drops_a_pending_redraw(user, ctx, lib):
    host = _Host(ctx, lib)
    host.coordinator.start()

    host.publish("SigA")
    host.coordinator.cleanup()
    await _settled()

    assert host.redraws == 0


def test_a_cleaned_up_coordinator_is_released(ctx, lib):
    """The registry outlives every editor: holding a cleaned-up coordinator would leak each editor."""
    host = _Host(ctx, lib)
    host.coordinator.start()
    host.coordinator.cleanup()
    released = weakref.ref(host.coordinator)

    del host
    gc.collect()

    assert released() is None


async def test_a_catalog_change_reported_before_cleanup_is_dropped_after_it(user, ctx, lib, panel_library):
    """The watcher's change reaches the loop later; the editor may be gone by then, and must not redraw."""
    host = _Host(ctx, lib)
    host.coordinator.start()
    package = lib.identity.module_name
    # The watcher's thread reports the change; the loop is held (join) until cleanup has run.
    watcher = threading.Thread(
        target=panel_library,
        args=({"wants_b": _WANTS_B.format(package=package, surface="Props")}, lib.registry),
    )
    watcher.start()
    watcher.join()

    host.coordinator.cleanup()
    await _settled()  # the reconcile the watcher scheduled has run
    await _settled()  # and the redraw a reconcile would ask for

    assert host.redraws == 0
