"""Tests for the Signal root class hierarchy."""

from __future__ import annotations

from typing import Any, cast

from haywire.core.signals import Signal, SignalBus


def test_signal_bus_subscribe_and_publish():
    bus = SignalBus()
    received = []

    class Tick(Signal):
        pass

    bus.subscribe(cast(Any, Tick), lambda s: received.append(s))
    sig = Tick()
    bus.publish(sig)
    assert received == [sig]


def test_signal_bus_exact_type_match_no_subclass_routing():
    """Subscribers to Parent do NOT receive Child events."""
    bus = SignalBus()
    parent_received = []

    class Parent(Signal):
        pass

    class Child(Parent):
        pass

    bus.subscribe(cast(Any, Parent), lambda s: parent_received.append(s))
    bus.publish(Child())
    assert parent_received == []


def test_signal_bus_unsubscribe():
    bus = SignalBus()
    received = []

    class Tick(Signal):
        pass

    def handler(s):
        received.append(s)

    unsub = bus.subscribe(cast(Any, Tick), handler)
    unsub()
    bus.publish(Tick())
    assert received == []


def test_signal_bus_handler_error_isolated():
    bus = SignalBus()
    received = []

    class Tick(Signal):
        pass

    def boom(s):
        raise RuntimeError("boom")

    bus.subscribe(cast(Any, Tick), boom)
    bus.subscribe(cast(Any, Tick), lambda s: received.append(s))
    bus.publish(Tick())  # must not raise
    assert len(received) == 1
