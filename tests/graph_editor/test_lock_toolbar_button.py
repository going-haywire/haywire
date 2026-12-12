"""The selection toolbar's Lock button, and the Fold button beside it, which a lock takes away.

**One node only.** Locking is never applied to a set, so a set is never partly locked, and the
button has two states to show rather than three.

**It reads the state on each click.** A handler closing over the state it was drawn with sends the
same value forever, and the toggle works once.

**Fold hides on a locked node, not on a set.** Fold was first gated on the Lock button's "exactly
one node" rule, which hid it from every multi-selection.

A real graph editor (``tests/graph_editor/real_editor.py``) receives the selection and its bounds as
the canvas's Vue component sends them, and draws the toolbar; a test clicks its buttons, found by
their icon, and reads the node, the undo history and the toolbar. Below edit no toolbar shows at all
(``test_canvas_event_gating.py``), so no click is made there.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _BOUNDS, _buttons, _click, _icon_of, _toolbar
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_LOCK_ICONS = (hui.icon.locked, hui.icon.unlocked)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _locked(*indexes: int) -> Any:
    """A ``prepare`` locking the nodes at ``indexes``, as a graph saved with them locked."""

    def prepare(entry: Any) -> None:
        wrappers = list(entry.graph.node_wrappers.values())
        for i in indexes:
            wrappers[i].node.props.locked = True

    return prepare


async def _opened(user: Any, studio: Any, count: int = 1, prepare: Any = None) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=[_PRINT] * count, prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


def _shown_toolbar(user: Any) -> Popup:
    """The toolbar open on the page; an edit may have drawn it anew."""
    (toolbar,) = _open_popups(user)
    return toolbar


def _lock(toolbar: Popup) -> Any:
    (button,) = [
        el for el in toolbar.descendants() if isinstance(el, ui.button) and _icon_of(el) in _LOCK_ICONS
    ]
    return button


def _tooltips(button: Any) -> list[str]:
    return [el.text for el in button.descendants() if isinstance(el, ui.tooltip)]


def _is_locked(opened: OpenGraph) -> bool:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props.locked


# ---------------------------------------------------------------------------
# what is offered
# ---------------------------------------------------------------------------


async def test_one_node_is_offered_the_lock(studio_user, studio):
    opened = await _opened(studio_user, studio)

    toolbar = await _toolbar(studio_user, opened.nodes[0])

    assert _buttons(toolbar) & set(_LOCK_ICONS)


async def test_two_nodes_are_not_offered_the_lock(studio_user, studio):
    opened = await _opened(studio_user, studio, 2)

    toolbar = await _toolbar(studio_user, *opened.nodes)

    assert hui.icon.node_collapse in _buttons(toolbar), "the toolbar is drawn"
    assert not _buttons(toolbar) & set(_LOCK_ICONS)


async def test_a_selection_with_no_node_clicked_last_is_not_offered_the_lock(studio_user, studio):
    """A bulk select (a box, Select All) names no node clicked last, so there is no one node to lock."""
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]

    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId="")
    )
    browser_sends(studio_user, _BOUNDS)
    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)

    toolbar = _shown_toolbar(studio_user)
    assert hui.icon.node_collapse in _buttons(toolbar), "the toolbar is drawn"
    assert not _buttons(toolbar) & set(_LOCK_ICONS)


@pytest.mark.parametrize("locked", [False, True])
async def test_the_lock_shows_the_state_the_node_is_in(studio_user, studio, locked):
    opened = await _opened(studio_user, studio, prepare=_locked(0) if locked else None)

    toolbar = await _toolbar(studio_user, opened.nodes[0])

    assert _icon_of(_lock(toolbar)) == (hui.icon.locked if locked else hui.icon.unlocked)


async def test_fold_is_offered_for_several_nodes(studio_user, studio):
    opened = await _opened(studio_user, studio, 3)

    toolbar = await _toolbar(studio_user, *opened.nodes)

    assert hui.icon.node_collapse in _buttons(toolbar)


async def test_fold_is_not_offered_on_a_locked_node(studio_user, studio):
    """A locked node's geometry is frozen."""
    opened = await _opened(studio_user, studio, prepare=_locked(0))

    toolbar = await _toolbar(studio_user, opened.nodes[0])

    assert _icon_of(_lock(toolbar)) == hui.icon.locked, "the toolbar is drawn"
    assert hui.icon.node_collapse not in _buttons(toolbar)


# ---------------------------------------------------------------------------
# what a click does
# ---------------------------------------------------------------------------


async def test_each_click_turns_the_lock_over_and_the_button_follows(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])
    (unlocked_tip,) = _tooltips(_lock(toolbar))

    for locked in (True, False, True):
        _click(studio_user, _lock(_shown_toolbar(studio_user)))

        assert _is_locked(opened) is locked
        button = _lock(_shown_toolbar(studio_user))
        assert _icon_of(button) == (hui.icon.locked if locked else hui.icon.unlocked)
        (tip,) = _tooltips(button)  # retexted, not stacked
        assert (tip == unlocked_tip) is not locked, "the tooltip names the state, as the icon does"


async def test_a_lock_is_one_undo_step(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])

    _click(studio_user, _lock(toolbar))

    assert _is_locked(opened)
    assert opened.entry.editor.undo()
    assert not _is_locked(opened)
    assert not opened.entry.editor.can_undo()
