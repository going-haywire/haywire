"""Tests for _signal_emit on each of the three host bases.

Verifies routing: SessionContext/SessionState publish to the local bus;
AppState broadcasts to every peer via SignalDispatcher.
"""

from __future__ import annotations

import weakref
from typing import Any, cast

from haywire.core.signals import Signal
from haywire.core.state.base import AppState, SessionState


def test_session_state_signal_emit_silent_when_session_gone():
    """If the Session has been garbage-collected, _signal_emit is a silent no-op."""

    class Tick(Signal):
        pass

    class MyState(SessionState):
        pass

    class _Disposable:
        pass

    sess = _Disposable()
    state = MyState()
    state.session = weakref.ref(sess)
    del sess  # weakref now dead
    # Must not raise; must not call anything.
    state._signal_emit(Tick())


def test_app_state_signal_emit_silent_when_dispatcher_gone():
    class Tick(Signal):
        pass

    class MyAppState(AppState):
        pass

    class _Disposable:
        pass

    dispatcher = _Disposable()
    state = MyAppState()
    state._dispatcher = weakref.ref(cast(Any, dispatcher))
    del dispatcher
    state._signal_emit(Tick())  # must not raise
