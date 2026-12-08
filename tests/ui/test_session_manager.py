"""Tests for SessionManager session lifecycle.

Cross-peer fan-out lives on SignalDispatcher, not here — see
``tests/core/test_signals/test_dispatcher_and_peer.py``.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.core.session.session_manager import SessionManager
from haywire.core.signals import SignalDispatcher
from haywire.core.state import LibraryStateContainer, StateRegistry


def _make_manager() -> SessionManager:
    return SessionManager(
        dispatcher=SignalDispatcher(),
        container=LibraryStateContainer(StateRegistry()),
    )


def test_remove_session_calls_cleanup_and_drops_it():
    manager = _make_manager()
    session = manager.create_session(
        app_state=MagicMock(),
        workspace_manager=MagicMock(),
    )
    sid = session.session_id

    manager.remove_session(sid)

    assert manager.get_session(sid) is None
    assert manager.session_count == 0
