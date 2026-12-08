"""Unit tests for PanelRedrawCoordinator.

The coordinator owns an editor's panel-driven redraw subscriptions:
per-signal bus subscriptions (one per redraw_on signal type declared by
panels in the tree under the editor's surfaces) plus the panel registry's batch
lifecycle channel used to reconcile that set on catalog change.

These tests exercise the coordinator directly with fakes — no
EditorWrapper, no real Session — which is the whole point of the
extraction.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from haywire.core.signals import Signal
from haywire.ui.panel.redraw_coordinator import PanelRedrawCoordinator

# --- Fakes -----------------------------------------------------------------


@dataclass(frozen=True)
class _SigA(Signal):
    pass


@dataclass(frozen=True)
class _SigB(Signal):
    pass


class _FakeSurface:
    """Stand-in Surface class. The coordinator only uses identity / passes it
    straight to registry.get_redraw_signals, so any object works.
    """

    id = "fake-surface"


class _FakeSession:
    """Records subscribe() calls and lets tests fire a signal type."""

    def __init__(self) -> None:
        self.handlers: dict[type, list[Callable]] = {}
        self.unsub_calls = 0

    def subscribe(self, signal_type, handler):
        self.handlers.setdefault(signal_type, []).append(handler)

        def _unsub():
            self.unsub_calls += 1
            lst = self.handlers.get(signal_type, [])
            lst.remove(handler)
            if not lst:
                self.handlers.pop(signal_type, None)

        return _unsub

    def fire(self, signal_type) -> None:
        for h in list(self.handlers.get(signal_type, [])):
            h(signal_type())


class _FakeRegistry:
    """Records batch-subscriber wiring and returns a fixed signal union."""

    def __init__(self, signals_by_surface: dict | None = None) -> None:
        self._signals_by_surface = signals_by_surface or {}
        self.batch_subscribers: list[Callable] = []

    def get_redraw_signals(self, surface):
        return set(self._signals_by_surface.get(surface, set()))

    def add_batch_event_subscriber(self, cb) -> None:
        if cb not in self.batch_subscribers:
            self.batch_subscribers.append(cb)

    def remove_batch_event_subscriber(self, cb) -> None:
        if cb in self.batch_subscribers:
            self.batch_subscribers.remove(cb)

    def notify(self) -> None:
        for cb in list(self.batch_subscribers):
            cb([])


def _make_coordinator(registry, session):
    redraws: list[int] = []
    surface = _FakeSurface()
    coord = PanelRedrawCoordinator(
        registry=registry,
        session=session,
        on_redraw=lambda: redraws.append(1),
        surface_provider=lambda: cast(Any, [surface]),
    )
    return coord, redraws, surface


# --- Tests -----------------------------------------------------------------


def test_subscribed_signal_fires_on_redraw():
    """Publishing a subscribed signal type invokes on_redraw."""
    registry = _FakeRegistry()
    session = _FakeSession()
    coord, redraws, surface = _make_coordinator(registry, session)
    registry._signals_by_surface = {surface: {_SigA}}

    coord.start()
    session.fire(_SigA)

    assert redraws == [1]


def test_cleanup_drops_subs_and_detaches():
    """cleanup() unsubscribes every per-signal handle and detaches the
    lifecycle channel.
    """
    registry = _FakeRegistry()
    session = _FakeSession()
    coord, _redraws, surface = _make_coordinator(registry, session)
    registry._signals_by_surface = {surface: {_SigA, _SigB}}

    coord.start()
    assert session.unsub_calls == 0

    coord.cleanup()

    assert session.unsub_calls == 2
    assert session.handlers == {}
    assert registry.batch_subscribers == []


def test_cleanup_is_idempotent():
    """Calling cleanup twice must not raise or double-unsubscribe."""
    registry = _FakeRegistry()
    session = _FakeSession()
    coord, _redraws, surface = _make_coordinator(registry, session)
    registry._signals_by_surface = {surface: {_SigA}}

    coord.start()
    coord.cleanup()
    coord.cleanup()  # must be a no-op

    assert session.unsub_calls == 1
    assert registry.batch_subscribers == []


def test_catalog_change_rebuilds_subscriptions_and_redraws():
    """Firing the registry lifecycle channel recomputes the union and
    redraws once. Start with an empty union, then 'install' a panel that
    declares _SigA.
    """
    registry = _FakeRegistry({})
    session = _FakeSession()
    coord, redraws, surface = _make_coordinator(registry, session)

    coord.start()
    assert session.handlers == {}
    session.fire(_SigA)
    assert redraws == []

    # 'Install': the union now includes _SigA. Fire the lifecycle channel.
    registry._signals_by_surface = {surface: {_SigA}}
    registry.notify()

    assert redraws == [1]  # the reconciliation itself redrew once
    redraws.clear()

    # Now _SigA publishes reach the coordinator.
    session.fire(_SigA)
    assert redraws == [1]


def test_rebuild_drops_stale_subscriptions():
    """A catalog change that removes a signal from the union must
    unsubscribe the stale per-signal handle.
    """
    registry = _FakeRegistry()
    session = _FakeSession()
    coord, _redraws, surface = _make_coordinator(registry, session)
    registry._signals_by_surface = {surface: {_SigA, _SigB}}

    coord.start()
    assert set(session.handlers.keys()) == {_SigA, _SigB}

    # 'Uninstall' the panel that declared _SigB.
    registry._signals_by_surface = {surface: {_SigA}}
    registry.notify()

    assert set(session.handlers.keys()) == {_SigA}


def test_registry_query_raising_degrades_gracefully():
    """If get_redraw_signals raises, the coordinator logs and
    leaves zero subscriptions rather than propagating.
    """

    class _RaisingRegistry(_FakeRegistry):
        def get_redraw_signals(self, surface):
            raise RuntimeError("intentional bad query")

    registry = _RaisingRegistry()
    session = _FakeSession()
    coord, _redraws, _surface = _make_coordinator(registry, session)

    coord.start()  # must not raise

    assert session.handlers == {}


class _HeldScheduler:
    """Holds each scheduled call until the test runs it, as a turn of the event loop would."""

    def __init__(self) -> None:
        self.calls: list[Callable[[], object]] = []
        self.cancelled = 0

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> Any:
        self.calls.append(fn)
        scheduler = self

        class _Handle:
            def cancel(self) -> None:
                scheduler.cancelled += 1
                if fn in scheduler.calls:
                    scheduler.calls.remove(fn)

        return _Handle()

    def run(self) -> None:
        calls, self.calls = self.calls, []
        for fn in calls:
            fn()


def _make_held_coordinator(registry, session, scheduler):
    redraws: list[int] = []
    surface = _FakeSurface()
    coord = PanelRedrawCoordinator(
        registry=registry,
        session=session,
        on_redraw=lambda: redraws.append(1),
        surface_provider=lambda: cast(Any, [surface]),
        scheduler=cast(Any, scheduler),
    )
    return coord, redraws, surface


def test_signals_in_one_turn_redraw_once():
    """Two signals before the scheduled redraw runs give one redraw, after both."""
    registry = _FakeRegistry()
    session = _FakeSession()
    scheduler = _HeldScheduler()
    coord, redraws, surface = _make_held_coordinator(registry, session, scheduler)
    registry._signals_by_surface = {surface: {_SigA, _SigB}}
    coord.start()

    session.fire(_SigA)
    session.fire(_SigB)
    assert redraws == []

    scheduler.run()
    assert redraws == [1]


def test_cleanup_drops_a_pending_redraw():
    """A redraw scheduled before cleanup never runs."""
    registry = _FakeRegistry()
    session = _FakeSession()
    scheduler = _HeldScheduler()
    coord, redraws, surface = _make_held_coordinator(registry, session, scheduler)
    registry._signals_by_surface = {surface: {_SigA}}
    coord.start()

    session.fire(_SigA)
    coord.cleanup()
    scheduler.run()

    assert redraws == []
    assert scheduler.cancelled == 1
