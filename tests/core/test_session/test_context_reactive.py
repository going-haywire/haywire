# tests/core/test_session/test_context_reactive.py
"""SessionContext fields are signal_field descriptors.

Class access yields the synthetic Signal subclass (used as a subscription
key on the per-session bus); instance access yields the stored value.
Writes auto-emit the synthetic signal via the descriptor's __set__.

After v1.2 C5, the editor-cluster fields (``active_node``, ``active_edge``,
``active_graph``, ``active_port``, ``selected_nodes``, ``selected_edges``,
``active_graph_path``, ``clipboard``) live on
``haybale_graph_editor.states.edit_state.EditState`` and are no longer declared
on ``SessionContext``. The descriptor-mechanism tests below use
``active_file`` — a remaining session-level signal field — as the
representative example.
"""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

from haywire.core.session.context import SessionContext


def _make_ctx() -> SessionContext:
    """Build a SessionContext with mock dependencies + stubbed session."""
    from tests.conftest import attach_stub_session

    return attach_stub_session(SessionContext(session_id="test", app=MagicMock()))


def test_active_file_write_stores_and_emits():
    ctx = _make_ctx()
    sentinel = MagicMock(name="file")
    ctx.active_file = sentinel
    assert ctx.active_file is sentinel
    # Write went through the descriptor; the descriptor emitted the
    # synthetic signal via session.publish.
    cast(Any, ctx.session.publish).assert_called_once()
    emitted = cast(Any, ctx.session.publish).call_args.args[0]
    assert isinstance(emitted, cast(Any, SessionContext.active_file))
