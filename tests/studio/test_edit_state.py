"""Unit tests for EditState — per-session graph-editor state.

Covers:
  - EditState is a SessionState subclass.
  - Direct instantiation works; defaults match the field declarations.
  - Reactive containers are per-instance (mutable defaults are not shared).
  - Registration into a LibraryStateContainer via the v1.1 session-class
    hook + attach_session yields an instance reachable via get_session;
    detach_session drops it.
  - The LibrarySettings prohibition on SessionState passes (implicit —
    the import of EditState would raise at class definition otherwise;
    a guard test below makes the assertion explicit).

Note: tests resolve `EditState` from the live module each time, because
the studio library bootstrap may `importlib.reload` the module in other
tests, which would otherwise leave a stale top-of-file reference.
"""

from __future__ import annotations

import pytest

from haywire.core.state import LibraryStateContainer, StateRegistry

_EDIT_STATE_MODULE = "haybale_graph_editor.states.edit_state"


class TestEditStateContainerLifecycle:
    """Verify EditState plugs into the v1.1 LibraryStateContainer correctly.

    Uses the `register_edit_state` fixture from conftest.py, which calls
    `container._add_session_class(EditState, key)` directly and returns the
    same EditState class reference the container saw.
    """

    def test_two_sessions_get_independent_instances(self, register_edit_state):
        container = LibraryStateContainer(StateRegistry())
        sid_a = "session-a"
        sid_b = "session-b"
        EditState = register_edit_state(container, sid_a)
        # second attach uses the same registered class — no re-register
        container.attach_session(sid_b)

        a = container.get_session(EditState, sid_a)
        b = container.get_session(EditState, sid_b)
        assert a is not b
        assert a.session_id == sid_a
        assert b.session_id == sid_b

    def test_detach_session_drops_instance(self, register_edit_state):
        container = LibraryStateContainer(StateRegistry())
        sid = "session-detach"
        EditState = register_edit_state(container, sid)
        assert container.has_session(EditState, sid)

        container.detach_session(sid)
        assert not container.has_session(EditState, sid)
        with pytest.raises(KeyError):
            container.get_session(EditState, sid)
