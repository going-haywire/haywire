"""``AppState.publish_threadsafe``: a signal published on any thread reaches the sessions on the event loop.

The event loop is a real asyncio loop on a thread of its own, put where the studio's is
(``nicegui.core.loop``); the sessions are a real ``SignalDispatcher`` with a ``SignalPeer``.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, ClassVar

import pytest
from nicegui import core

from haywire.core.signals import Signal, SignalDispatcher, SignalPeer
from haywire.core.state import AppState, state
from tests.bound_state import bound_app_state


@dataclass(frozen=True, kw_only=True)
class _Changed(Signal):
    cross_session: ClassVar[bool] = True


@state()
class _Devices(AppState):
    pass


class _Loop:
    """A running event loop on its own thread, recording what fails in a callback it runs."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.failures: list[dict[str, Any]] = []
        self.loop.set_exception_handler(lambda _loop, context: self.failures.append(context))
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def drain(self) -> None:
        """Return once the loop has run every callback scheduled on it before this call."""
        done = threading.Event()
        self.loop.call_soon_threadsafe(done.set)
        assert done.wait(10)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.fixture
def running_loop(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Loop]:
    loop = _Loop()
    monkeypatch.setattr(core, "loop", loop.loop)
    yield loop
    loop.close()


@pytest.fixture
def dispatcher() -> SignalDispatcher:
    return SignalDispatcher()


@pytest.fixture
def received(dispatcher: SignalDispatcher) -> Iterator[list[tuple[Signal, int]]]:
    """Each signal a session receives, with the thread it was delivered on."""
    peer = SignalPeer(dispatcher)
    got: list[tuple[Signal, int]] = []
    peer.subscribe(_Changed, lambda signal: got.append((signal, threading.get_ident())))
    yield got
    peer.cleanup()


def test_a_signal_published_on_another_thread_reaches_the_sessions_on_the_loops_thread(
    running_loop: _Loop, dispatcher: SignalDispatcher, received: list[tuple[Signal, int]]
) -> None:
    """A subscriber draws UI, which NiceGUI allows only on its event loop (#312)."""
    devices = bound_app_state(_Devices, dispatcher)
    signal = _Changed()
    worker = threading.Thread(target=devices.publish_threadsafe, args=(signal,))
    worker.start()
    worker.join(10)

    running_loop.drain()
    assert received == [(signal, running_loop.thread.ident)]


def test_a_signal_published_while_no_loop_is_set_is_dropped(
    monkeypatch: pytest.MonkeyPatch, dispatcher: SignalDispatcher, received: list[tuple[Signal, int]]
) -> None:
    """Before the studio's loop starts, a publish neither raises nor runs a subscriber in the caller."""
    monkeypatch.setattr(core, "loop", None)

    bound_app_state(_Devices, dispatcher).publish_threadsafe(_Changed())

    assert received == []


def test_a_signal_published_while_the_loop_is_stopped_is_not_delivered_when_it_runs_again(
    monkeypatch: pytest.MonkeyPatch, dispatcher: SignalDispatcher, received: list[tuple[Signal, int]]
) -> None:
    """Dropped, not queued: a stopped loop would otherwise deliver it on its next run."""
    loop = asyncio.new_event_loop()
    monkeypatch.setattr(core, "loop", loop)
    try:
        bound_app_state(_Devices, dispatcher).publish_threadsafe(_Changed())
        loop.run_until_complete(asyncio.sleep(0))  # runs whatever was scheduled before it
    finally:
        loop.close()

    assert received == []


def test_a_signal_published_by_a_state_bound_to_no_app_is_dropped(running_loop: _Loop) -> None:
    """A state built outside a library container has no sessions to tell; the loop records no failure."""
    _Devices().publish_threadsafe(_Changed())

    running_loop.drain()
    assert running_loop.failures == []
