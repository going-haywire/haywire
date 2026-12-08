"""Tests for Session core wiring (post-elevation).

Replaces tests/ui/test_session.py. Verifies that Session has no
AppShell back-reference. Per Q7A (shell-upstream model), AppShell
teardown is driven by studio.app.on_client_deleted — Session itself
only manages its own bus subscriptions.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.core.session.session import Session


def _make_session(dispatcher=None):
    return Session(
        app_state=MagicMock(),
        workspace_manager=MagicMock(),
        dispatcher=dispatcher or MagicMock(),
    )


def test_session_registers_itself_with_the_dispatcher():
    from haywire.core.signals import SignalDispatcher

    dispatcher = SignalDispatcher()
    session = _make_session(dispatcher=dispatcher)

    assert dispatcher.peers[session.session_id] is session


def test_session_cleanup_is_idempotent():
    """Repeated cleanup() calls are safe."""
    session = _make_session()
    session.cleanup()
    session.cleanup()  # should not raise
