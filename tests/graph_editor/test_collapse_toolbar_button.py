"""The toolbar's Fold button — ADR 0032's fold gesture at one click.

The button is a toggle drawn once and left on screen, so the interesting part
is not that it renders: it is that it decides nothing at draw time. An earlier
version of the equivalent MENU row closed over the fold state it read while
drawing, and so folded once and then refused to unfold.

A real graph editor (``tests/graph_editor/real_editor.py``) receives the selection and its bounds as
the canvas's Vue component sends them, and draws the toolbar; a test clicks the button, found by its
icon, and reads the nodes, the undo history and the button. Where the button is offered for a lock
is ``test_lock_toolbar_button.py``'s (``test_fold_is_not_offered_on_a_locked_node``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.graph_editor.test_appearance_dropdown import _toolbar_over
from tests.graph_editor.test_selection_toolbar_provider import _buttons, _click, _icon_of, _toolbar

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_FOLD_ICONS = (hui.icon.node_collapse, hui.icon.node_expand)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any, *, folded: bool = False) -> OpenGraph:
    """Two nodes joined by an edge, both folded when ``folded``, as a graph saved that way."""

    def prepare(entry: Any) -> None:
        a, b = entry.graph.node_wrappers
        assert entry.editor.create_edge(a, "result", b, "value_a")
        for wrapper in entry.graph.node_wrappers.values():
            wrapper.node.props.collapsed = folded

    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.editor.history_manager.clear()  # as opened from its file: nothing to undo
    return opened


def _fold(toolbar: Popup) -> Any:
    (button,) = [
        el for el in toolbar.descendants() if isinstance(el, ui.button) and _icon_of(el) in _FOLD_ICONS
    ]
    return button


def _tooltips(button: Any) -> list[str]:
    return [el.text for el in button.descendants() if isinstance(el, ui.tooltip)]


def _folded(opened: OpenGraph) -> list[bool]:
    return [opened.entry.graph.get_node_wrapper(n).node.props.collapsed for n in opened.nodes]


@pytest.mark.parametrize("folded", [False, True], ids=["unfolded", "folded"])
async def test_the_button_shows_what_a_click_will_do(studio_user, studio, folded):
    """The icon names the action, as the tooltip does: an icon naming the state beside words
    naming the action would contradict them.
    """
    opened = await _opened(studio_user, studio, folded=folded)

    toolbar = await _toolbar(studio_user, *opened.nodes)

    assert _icon_of(_fold(toolbar)) == (hui.icon.node_expand if folded else hui.icon.node_collapse)


async def test_each_click_turns_the_fold_over_and_the_button_follows(studio_user, studio):
    """The regression: a click handler closing over the state it was drawn with sends the same
    value forever and stops after the first press. The button is held from the first draw, so
    it must restyle itself, not wait for the toolbar to be drawn anew.
    """
    opened = await _opened(studio_user, studio)
    button = _fold(await _toolbar(studio_user, *opened.nodes))
    (fold_tip,) = _tooltips(button)

    for folded in (True, False, True):
        _click(studio_user, button)

        assert _folded(opened) == [folded, folded]
        assert _icon_of(button) == (hui.icon.node_expand if folded else hui.icon.node_collapse)
        (tip,) = _tooltips(button)  # retexted, not stacked
        assert (tip == fold_tip) is not folded, "the tooltip follows the icon"


async def test_a_fold_is_one_undo_step(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, *opened.nodes)

    _click(studio_user, _fold(toolbar))

    assert _folded(opened) == [True, True]
    assert opened.entry.editor.undo()
    assert _folded(opened) == [False, False]
    assert not opened.entry.editor.can_undo()


async def test_an_edge_alone_is_offered_no_fold(studio_user, studio):
    """A verb on the selected nodes: an edges-only selection has nothing to fold."""
    opened = await _opened(studio_user, studio)
    (edge,) = opened.entry.graph.edge_wrappers

    toolbar = await _toolbar_over(studio_user, [], [edge])

    assert _buttons(toolbar), "the toolbar is drawn"
    assert not _buttons(toolbar) & set(_FOLD_ICONS)
