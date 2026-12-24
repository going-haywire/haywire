"""A canvas event that fails is recorded in the error ledger (#406, ADR 0061).

The browser is the one thing outside the process: it sends a real graph editor
(``tests/graph_editor/real_editor.py``) an event its handler cannot carry out, or one that
does not decode, as a canvas whose Vue side disagrees with the server would. The test reads
the ledger and the toasts the page shows, never their wording.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haywire.barn.builtin.nodes.annotation import AnnotationNode
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.ui.components.graph.event_definitions import RestackEvent, UserRemoveEvent
from tests.graph_editor.real_editor import browser_sends, canvas_of, open_graph_editor

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """A ledger of the test's own, so the entries it reads are the test's."""
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


async def test_a_failing_canvas_handler_leaves_one_ledger_entry_and_one_toast(studio_user, studio, ledger):
    """No ``Restack`` is named "sideways", so the restack handler raises: only a bug sends it."""
    opened = await open_graph_editor(studio_user, studio, nodes=[AnnotationNode.class_identity.registry_key])

    browser_sends(studio_user, RestackEvent(node_ids=opened.nodes, how="sideways"), opened)

    (entry,) = ledger.query().entries
    assert entry.details["event"] == RestackEvent.event_type
    assert entry.graph_id == opened.entry.graph.graph_id
    assert len(studio_user.notify.messages) == 1


async def test_a_canvas_event_that_does_not_decode_leaves_one_ledger_entry(studio_user, studio, ledger):
    opened = await open_graph_editor(studio_user, studio)
    missing_fields = {"event_type": UserRemoveEvent.event_type, "data": {}}

    UserInteraction(studio_user, {canvas_of(studio_user, opened)}, None).trigger(
        "canvasEvent", missing_fields
    )

    (entry,) = ledger.query().entries
    assert entry.details["event"] == UserRemoveEvent.event_type
