"""Tests for the session-scoped typed signal bus.

- SignalBus.subscribe / publish / unsubscribe semantics
- Exact-class match on dispatch (no isinstance, no inheritance)
- Registration-order dispatch
- Error isolation per handler
- Snapshot iteration (mid-dispatch subscribe/unsubscribe is safe)
- Session.publish / Session.subscribe pass-through
- Session._dispatch (peer-incoming) reaches bus subscribers
- cross_session signals delegate to SessionManager.broadcast
- Session.cleanup() drops bus subscriptions
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast
from unittest.mock import MagicMock

from haywire.core.session.session import Session
from haywire.core.signals import (
    GraphDataMutated,
    Signal,
    SignalBus,
)

# ----------------------------------------------------------------------
# Test fixtures: lightweight signal types
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class _LocalSignalA(Signal):
    pass


@dataclass(frozen=True)
class _LocalSignalB(Signal):
    pass


def _make_session(dispatcher=None) -> Session:
    return Session(
        app_state=MagicMock(),
        workspace_manager=MagicMock(),
        dispatcher=dispatcher or MagicMock(),
    )


# ----------------------------------------------------------------------
# SignalBus (unit)
# ----------------------------------------------------------------------


def test_bus_subscribe_and_publish_delivers():
    bus = SignalBus()
    seen: list[Signal] = []
    bus.subscribe(cast(Any, _LocalSignalA), seen.append)

    signal = _LocalSignalA()
    bus.publish(signal)

    assert seen == [signal]


def test_bus_exact_class_match_not_isinstance():
    """A subscriber to a base class does NOT fire for a subclass.

    The design doc explicitly defers inherited-subscription behaviour until
    a real grouping use case appears. We enforce that here.
    """

    @dataclass(frozen=True)
    class _DerivedSignal(_LocalSignalA):
        pass

    bus = SignalBus()
    base_seen: list[Signal] = []
    derived_seen: list[Signal] = []
    bus.subscribe(cast(Any, _LocalSignalA), base_seen.append)
    bus.subscribe(cast(Any, _DerivedSignal), derived_seen.append)

    bus.publish(_DerivedSignal())
    assert base_seen == []
    assert len(derived_seen) == 1

    bus.publish(_LocalSignalA())
    assert len(base_seen) == 1
    assert len(derived_seen) == 1


def test_bus_only_matching_type_fires():
    bus = SignalBus()
    a_calls: list[Signal] = []
    b_calls: list[Signal] = []
    bus.subscribe(cast(Any, _LocalSignalA), a_calls.append)
    bus.subscribe(cast(Any, _LocalSignalB), b_calls.append)

    bus.publish(_LocalSignalA())
    assert len(a_calls) == 1
    assert b_calls == []


def test_bus_registration_order_is_preserved():
    bus = SignalBus()
    log: list[str] = []
    bus.subscribe(cast(Any, _LocalSignalA), lambda e: log.append("first"))
    bus.subscribe(cast(Any, _LocalSignalA), lambda e: log.append("second"))
    bus.subscribe(cast(Any, _LocalSignalA), lambda e: log.append("third"))

    bus.publish(_LocalSignalA())
    assert log == ["first", "second", "third"]


def test_bus_handler_exception_does_not_block_subsequent_handlers():
    bus = SignalBus()
    log: list[str] = []

    def boom(event):
        log.append("boom")
        raise RuntimeError("intentional")

    bus.subscribe(cast(Any, _LocalSignalA), boom)
    bus.subscribe(cast(Any, _LocalSignalA), lambda e: log.append("after"))

    # Should not raise.
    bus.publish(_LocalSignalA())
    assert log == ["boom", "after"]


def test_bus_unsubscribe_handle_removes_subscription():
    bus = SignalBus()
    calls: list[Signal] = []
    unsub = bus.subscribe(cast(Any, _LocalSignalA), calls.append)

    bus.publish(_LocalSignalA())
    assert len(calls) == 1

    unsub()
    bus.publish(_LocalSignalA())
    assert len(calls) == 1  # still 1; unsubscribed


def test_bus_snapshot_iteration_isolates_mid_dispatch_unsubscribe():
    """A handler that unsubscribes another during dispatch does not affect this pass."""
    bus = SignalBus()
    log: list[str] = []
    other_unsub = None

    def first(event):
        log.append("first")
        assert other_unsub is not None
        other_unsub()

    def other(event):
        log.append("other")

    bus.subscribe(cast(Any, _LocalSignalA), first)
    other_unsub = bus.subscribe(cast(Any, _LocalSignalA), other)

    bus.publish(_LocalSignalA())
    # "other" still fires this pass — snapshot was taken before dispatch.
    assert log == ["first", "other"]

    log.clear()
    bus.publish(_LocalSignalA())
    # Now "other" is gone.
    assert log == ["first"]


# ----------------------------------------------------------------------
# Session integration
# ----------------------------------------------------------------------


def test_session_dispatch_reaches_bus_subscribers():
    """Peer-broadcast incoming signals fan out to bus subscribers."""
    session = _make_session()
    received: list[Signal] = []
    session.subscribe(cast(Any, GraphDataMutated), received.append)

    signal = GraphDataMutated()
    session._dispatch(signal)

    assert received == [signal]


def test_session_cleanup_clears_bus_subscriptions():
    session = _make_session()
    received: list[Signal] = []
    session.subscribe(cast(Any, _LocalSignalA), received.append)

    session.cleanup()
    session.publish(_LocalSignalA())

    assert received == []
