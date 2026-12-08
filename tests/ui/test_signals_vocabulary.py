"""Tests for the Signal / CommandSignal vocabulary.

Both observation (plain ``Signal``) and imperative (``CommandSignal``)
payloads share the :class:`~haywire.core.signals.Signal` base and
travel through the same per-session bus. ``Session.publish(...)`` routes
either; ``Session.subscribe(SignalType, handler)`` listens for either.

Covers:
- Signal base + CommandSignal inheritance
- Concrete signal classes (cross_session flags)
- CommandSignal subclasses: Reveal, Close, BroadcastClose
- Session.publish() local-only routing for cross_session=False signals
- Session.publish() + SessionManager.broadcast for cross_session=True signals
- SessionManager.broadcast fan-out (every session, including origin)
- Signal / lifecycle sequential ordering contract
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.core.session.session import Session
from haywire.core.session.session_manager import SessionManager
from haywire.core.signals import (
    BroadcastClose,
    Close,
    ErrorLogged,
    GraphDataMutated,
    Signal,
    SignalDispatcher,
)
from haywire.core.state import LibraryStateContainer, StateRegistry

# ----------------------------------------------------------------------
# Signal base + hierarchy
# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# Reveal / Close / BroadcastClose (lifecycle commands)
# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# Session.publish() routing through the signal bus
# ----------------------------------------------------------------------


def _make_session(dispatcher=None):
    return Session(
        app_state=MagicMock(),
        workspace_manager=MagicMock(),
        dispatcher=dispatcher or MagicMock(),
    )


def test_publish_local_only_for_cross_session_false_command():
    """A local Close goes only to local subscribers — no broadcast."""
    sm = MagicMock()
    session = _make_session(dispatcher=sm)
    handler = MagicMock()
    session.subscribe(Close, handler)

    c = Close(binding_id="x")
    session.publish(c)

    handler.assert_called_once_with(c)
    sm.broadcast.assert_not_called()


def test_publish_broadcasts_for_cross_session_true_signal():
    """For cross_session=True signals, Session.publish() delegates to
    SessionManager.broadcast which is responsible for dispatching to every
    session (including origin). Local subscribers are NOT called directly —
    the broadcast path reaches them via _dispatch.
    """
    sm = MagicMock()
    session = _make_session(dispatcher=sm)
    handler = MagicMock()
    session.subscribe(GraphDataMutated, handler)

    s = GraphDataMutated()
    session.publish(s)

    handler.assert_not_called()
    sm.broadcast.assert_called_once_with(s)


# ----------------------------------------------------------------------
# Subscribe by exact type — no subclass inheritance
# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# Signal / command sequential ordering
# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# SessionManager.broadcast — fan-out delivery
# ----------------------------------------------------------------------


def test_broadcast_delivers_to_every_session_including_origin():
    """Every registered session — including the origin — receives the
    signal exactly once.
    """
    dispatcher = SignalDispatcher()
    sm = SessionManager(dispatcher=dispatcher, container=LibraryStateContainer(StateRegistry()))
    origin = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    peer_a = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    peer_b = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())

    received: dict[str, list] = {origin.session_id: [], peer_a.session_id: [], peer_b.session_id: []}
    origin.subscribe(GraphDataMutated, lambda s: received[origin.session_id].append(s))
    peer_a.subscribe(GraphDataMutated, lambda s: received[peer_a.session_id].append(s))
    peer_b.subscribe(GraphDataMutated, lambda s: received[peer_b.session_id].append(s))

    s = GraphDataMutated()
    dispatcher.broadcast(s)

    for sid in (origin.session_id, peer_a.session_id, peer_b.session_id):
        assert received[sid] == [s]


def test_broadcast_swallows_per_peer_exceptions():
    """A subscriber raising in one session does not abort delivery to others."""
    dispatcher = SignalDispatcher()
    sm = SessionManager(dispatcher=dispatcher, container=LibraryStateContainer(StateRegistry()))
    origin = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    bad = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    good = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())

    delivered: list[tuple[str, Signal]] = []
    origin.subscribe(GraphDataMutated, lambda s: delivered.append(("origin", s)))
    bad.subscribe(GraphDataMutated, MagicMock(side_effect=RuntimeError("boom")))
    good.subscribe(GraphDataMutated, lambda s: delivered.append(("good", s)))

    dispatcher.broadcast(GraphDataMutated())

    delivered_kinds = {kind for kind, _ in delivered}
    assert "origin" in delivered_kinds
    assert "good" in delivered_kinds


def test_broadcast_close_end_to_end_with_session_manager():
    """A BroadcastClose published on one session reaches every session's
    BroadcastClose subscribers.
    """
    dispatcher = SignalDispatcher()
    sm = SessionManager(dispatcher=dispatcher, container=LibraryStateContainer(StateRegistry()))
    origin = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    peer = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())

    origin_received: list[BroadcastClose] = []
    peer_received: list[BroadcastClose] = []
    origin.subscribe(BroadcastClose, origin_received.append)
    peer.subscribe(BroadcastClose, peer_received.append)

    bc = BroadcastClose(binding_id="entry-x")
    origin.publish(bc)

    assert origin_received == [bc]
    assert peer_received == [bc]


def test_error_ledger_listener_broadcasts_to_every_session():
    """Contract behind the studio bridge: a ledger listener that calls
    SessionManager.broadcast(ErrorLogged()) reaches every session's
    ErrorLogged subscribers. Mirrors HaywireApp._wire_error_ledger_broadcast
    minus the loop hop (which the studio app owns).
    """
    from haywire.core.errors.ledger import ErrorLedger

    dispatcher = SignalDispatcher()
    sm = SessionManager(dispatcher=dispatcher, container=LibraryStateContainer(StateRegistry()))
    a = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())
    b = sm.create_session(app_state=MagicMock(), workspace_manager=MagicMock())

    a_received: list[ErrorLogged] = []
    b_received: list[ErrorLogged] = []
    a.subscribe(ErrorLogged, a_received.append)
    b.subscribe(ErrorLogged, b_received.append)

    ledger = ErrorLedger()
    ledger.add_listener(lambda: dispatcher.broadcast(ErrorLogged()))

    from haywire.core.errors.haywire_exception import HaywireException

    ledger.record(HaywireException.create("boom"))

    assert len(a_received) == 1
    assert len(b_received) == 1
