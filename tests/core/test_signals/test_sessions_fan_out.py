"""Where a signal published on a session goes, and which sessions are on the fan-out.

The sessions are real: a ``SessionManager`` creates them over a ``SignalDispatcher`` and a
``LibraryStateContainer`` of the test's own, each with a ``WorkspaceManager`` rooted at
``tmp_path``. A session reads one thing of its app, the state container, so the app is a plain
holder of that container (``_App``); the studio's app is not built. The handlers are the test's
own and record what they hear. A rule of the fan-out, so no page is drawn.

The expected values come from the signals guide (``docs/guides/signals.md``): its vocabulary
tables say which of the framework's signals cross sessions, and "``ctx.session.publish``
delivers a local signal to this session's handlers, and a ``cross_session`` one to every
session, this one included"; from ADR 0108 ("A class with ``cross_session = True`` is handed to
a dispatcher, which delivers it to every peer, the publisher included"); and from
``SessionManager`` ("``Session.cleanup()`` unregisters it from the dispatcher, so a removed
session stops receiving broadcasts immediately").
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from haywire.core.session.session import Session
from haywire.core.session.session_manager import SessionManager
from haywire.core.session.workspace.manager import WorkspaceManager
from haywire.core.signals import (
    ActiveGraphMoved,
    BroadcastClose,
    Close,
    ErrorLedgerChanged,
    ErrorLogged,
    GraphDataMutated,
    GraphUnsavedChanged,
    LibraryCatalogChanged,
    Reveal,
    RevealAddVolume,
    RevealComponentDocs,
    RevealComponentSource,
    RevealGraphInstance,
    RevealSource,
    SelectionMoved,
    Signal,
    SignalDispatcher,
    VolumesChanged,
)
from haywire.core.state import LibraryStateContainer, StateRegistry

pytestmark = pytest.mark.unit


@dataclass
class _App:
    """The one part of the app a session reads: the pool of library states it joins."""

    library_state_container: LibraryStateContainer


@dataclass
class _Sessions:
    manager: SessionManager
    container: LibraryStateContainer
    root: Path

    def new(self) -> Session:
        """A session of the manager, as a page that opens creates one."""
        return self.manager.create_session(
            app_state=cast(Any, _App(self.container)), workspace_manager=WorkspaceManager(self.root)
        )


@pytest.fixture
def sessions(tmp_path: Path) -> Iterator[_Sessions]:
    """A manager of the test's own; every session it still holds is removed after the test."""
    container = LibraryStateContainer(StateRegistry())
    manager = SessionManager(dispatcher=SignalDispatcher(), container=container)
    yield _Sessions(manager=manager, container=container, root=tmp_path)
    manager.cleanup_all()


def _hears(session: Session, signal_type: type[Signal]) -> list[Signal]:
    heard: list[Signal] = []
    session.subscribe(signal_type, heard.append)
    return heard


class _Viewer:
    """An editor class to name in a ``Reveal``; the signal only carries it."""


# The signals guide's vocabulary tables, *Cross-session* column: ✅ crosses, — stays.
_GUIDE = [
    (ActiveGraphMoved(), False),
    (SelectionMoved(), False),
    (RevealGraphInstance(graph_id="g"), False),
    (GraphDataMutated(), True),
    (GraphUnsavedChanged(), True),
    (LibraryCatalogChanged(), True),
    (ErrorLogged(), True),
    (ErrorLedgerChanged(), True),
    (VolumesChanged(), True),
    (Reveal(editor=cast(Any, _Viewer)), False),
    (RevealComponentSource(registry_key="lib:node:x"), False),
    (RevealComponentDocs(registry_key="lib:node:x"), False),
    (RevealSource(binding_id="a.py"), False),
    (RevealAddVolume(name="media"), False),
    (Close(binding_id="a.txt"), False),
    (BroadcastClose(binding_id="a.txt"), True),
]


@pytest.mark.parametrize(("signal", "crosses"), _GUIDE, ids=[type(s).__name__ for s, _ in _GUIDE])
def test_a_signal_reaches_the_sessions_the_guide_says(sessions: _Sessions, signal: Signal, crosses: bool):
    """Published once, it reaches its own session once, and another session only when it crosses."""
    origin, other = sessions.new(), sessions.new()
    at_origin, at_other = _hears(origin, type(signal)), _hears(other, type(signal))

    origin.publish(signal)

    assert at_origin == [signal]
    assert at_other == ([signal] if crosses else [])


def test_a_session_the_manager_creates_is_found_by_its_id_and_counted(sessions: _Sessions):
    first, second = sessions.new(), sessions.new()

    assert sessions.manager.get_session(first.session_id) is first
    assert sessions.manager.get_session(second.session_id) is second
    assert sessions.manager.session_count == 2


def test_a_removed_session_is_gone_and_hears_nothing_more(sessions: _Sessions):
    """Neither another session's broadcast nor a signal published on itself."""
    removed, stays = sessions.new(), sessions.new()
    broadcasts, locals_ = _hears(removed, GraphDataMutated), _hears(removed, SelectionMoved)
    still_hears = _hears(stays, GraphDataMutated)

    sessions.manager.remove_session(removed.session_id)
    stays.publish(GraphDataMutated())
    removed.publish(SelectionMoved())

    assert sessions.manager.get_session(removed.session_id) is None
    assert sessions.manager.session_count == 1
    assert (broadcasts, locals_) == ([], [])
    assert len(still_hears) == 1
