"""The order a peer's bus delivers in, and what a handler that changes the subscriptions mid-delivery hears.

A rule of the bus, so no session or page is built: a ``SignalPeer`` on a ``SignalDispatcher``,
the endpoint every session is, with handlers of the test's own that record what they hear. Its
routing (a local signal stays on its peer, a cross-session one reaches every peer) is
``test_dispatcher_and_peer.py``'s; exact-class matching is ``test_signal_and_bus.py``'s.

The expected values come from ``SignalBus``: ``publish`` ("Handlers fire in registration order.
Each handler runs in its own ``try/except``: a raising handler lands in the error ledger and the
next handler still fires. Multiple raisers in one publish do not short-circuit"; "New
subscriptions made mid-dispatch land in the next publish, not this one") and ``subscribe``'s
handle ("Calling it removes this subscription; calling it twice is a no-op"; "The same handler
subscribed twice is two subscriptions").
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Signal, SignalDispatcher, SignalPeer

pytestmark = pytest.mark.unit


@dataclass(frozen=True, kw_only=True)
class Tick(Signal):
    """A local signal of the test's own."""


def _peer() -> SignalPeer:
    return SignalPeer(SignalDispatcher())


def test_handlers_hear_a_signal_in_the_order_they_subscribed():
    peer = _peer()
    heard: list[str] = []

    def records(name: str):
        return lambda _signal: heard.append(name)

    for name in ("first", "second", "third"):
        peer.subscribe(Tick, records(name))

    peer.publish(Tick())

    assert heard == ["first", "second", "third"]


def test_raising_handlers_stop_none_of_the_others_and_each_is_recorded():
    peer = _peer()
    heard: list[str] = []

    def first_fails(_signal: Tick) -> None:
        heard.append("first")
        raise RuntimeError("first fails")

    def second_fails(_signal: Tick) -> None:
        heard.append("second")
        raise RuntimeError("second fails")

    peer.subscribe(Tick, first_fails)
    peer.subscribe(Tick, second_fails)
    peer.subscribe(Tick, lambda _s: heard.append("third"))
    since = get_error_ledger().current_seq

    peer.publish(Tick())

    assert heard == ["first", "second", "third"]
    entries = get_error_ledger().query(since_seq=since).entries
    assert sorted(
        entry.details.get("handler", "") for entry in entries if entry.operation == "Signal handler"
    ) == [
        first_fails.__qualname__,
        second_fails.__qualname__,
    ]


def test_a_handler_subscribed_during_a_delivery_first_hears_the_next_signal():
    peer = _peer()
    late: list[Signal] = []
    subscribed: list[bool] = []

    def subscribes_another(_signal: Tick) -> None:
        if not subscribed:
            subscribed.append(True)
            peer.subscribe(Tick, late.append)

    peer.subscribe(Tick, subscribes_another)
    first, second = Tick(), Tick()

    peer.publish(first)
    peer.publish(second)

    assert late == [second]


def test_a_handler_unsubscribed_during_a_delivery_still_hears_it_and_not_the_next():
    peer = _peer()
    heard: list[Signal] = []
    unsubscribe_other: list = []

    peer.subscribe(Tick, lambda _s: unsubscribe_other[0]())
    unsubscribe_other.append(peer.subscribe(Tick, heard.append))
    first, second = Tick(), Tick()

    peer.publish(first)
    peer.publish(second)

    assert heard == [first]


def test_an_unsubscribe_handle_called_twice_takes_off_its_own_subscription_alone():
    peer = _peer()
    kept: list[Signal] = []
    unsubscribe = peer.subscribe(Tick, lambda _s: None)
    peer.subscribe(Tick, kept.append)

    unsubscribe()
    unsubscribe()
    signal = Tick()
    peer.publish(signal)

    assert kept == [signal]


def test_a_handler_subscribed_twice_keeps_one_subscription_when_one_handle_is_called_twice():
    """#714: the handle removed its handler by equality, so its second call took the other's."""
    peer = _peer()
    heard: list[Signal] = []
    # Two bound methods of one list: distinct objects that compare equal.
    unsubscribe = peer.subscribe(Tick, heard.append)
    peer.subscribe(Tick, heard.append)
    both = Tick()
    peer.publish(both)
    assert heard == [both, both]

    unsubscribe()
    unsubscribe()
    one = Tick()
    peer.publish(one)

    assert heard == [both, both, one]
