"""The selection toolbar: where it opens, what hides it, what redraws it, and what its ⋯ does.

A real graph editor (``tests/graph_editor/real_editor.py``) receives the selection and its bounds
as the canvas's Vue component sends them. The ⋯ draws the right-click selection menu with the
toolbar as its host, so a test clicks a row there and reads the graph, the session, or what the
server sent the browser. Rows and buttons are found by their icon, never by their text.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.core.graph.setting_owner import setting_owner
from haywire.core.graph.types import ChangeReason
from haywire.ui.components.graph.event_definitions import (
    SelectionBoundsEvent,
    SelectionBoundsHideEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from haywire.ui.elements.flyout import FlyoutMenu
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    level_bar,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_graph_editor_levels import _collapse, _enter
from tests.graph_editor.test_graph_editor_placement_levels import _BLUR, _CARD, macros  # noqa: F401
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_BOUNDS = SelectionBoundsEvent(left=10.0, top=200.0, right=110.0, bottom=260.0)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any, count: int = 1) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=[_PRINT] * count)
    _ticked(opened)  # the studio's tick has run since the graph was made
    return opened


def _ticked(opened: OpenGraph) -> bool:
    """Run the graph's validation, as the studio's tick does; the canvas follows what it reports."""
    opened.entry.graph.force_validation()
    return True


def _select(user: Any, *nodes: str) -> None:
    """What the browser sends when nodes are clicked: the selection, then where it sits."""
    selection = SelectionChangedEvent(
        selectedNodes=list(nodes), selectedEdges=[], activeNodeId=nodes[0] if nodes else ""
    )
    browser_sends(user, selection)
    browser_sends(user, _BOUNDS)


async def _toolbar(user: Any, *nodes: str) -> Popup:
    _select(user, *nodes)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (toolbar,) = _open_popups(user)
    return toolbar


def _props(opened: OpenGraph, node: str) -> Any:
    return opened.entry.graph.get_node_wrapper(node).node.props


def _icon_of(element: Any) -> str | None:
    """The icon an element of the toolbar shows: a button's, or the first icon inside a row."""
    if isinstance(element, ui.button):
        return element.props.get("icon")
    icon = next((el for el in element.descendants() if isinstance(el, ui.icon)), None)
    return None if icon is None else icon.props.get("name")


def _is_row(element: Any) -> bool:
    return "hw-menu-row" in element.classes


def _opens_a_submenu(row: Any) -> bool:
    return any(isinstance(el, FlyoutMenu) for el in row.descendants())


def _rows(within: Any, icon: str) -> list[Any]:
    """The rows under ``within`` that run a command and show ``icon``, in order; greyed rows left out."""
    return [
        el
        for el in within.descendants()
        if _is_row(el)
        and "hw-disabled" not in el.classes
        and not _opens_a_submenu(el)
        and _icon_of(el) == icon
    ]


def _submenu(within: Any, icon: str) -> Any:
    """The row under ``within`` that opens a submenu and shows ``icon``."""
    (row,) = [
        el for el in within.descendants() if _is_row(el) and _opens_a_submenu(el) and _icon_of(el) == icon
    ]
    return row


def _button(toolbar: Popup, icon: str) -> Any:
    (button,) = [el for el in toolbar.descendants() if isinstance(el, ui.button) and _icon_of(el) == icon]
    return button


def _buttons(toolbar: Popup) -> set[str]:
    return {str(_icon_of(el)) for el in toolbar.descendants() if isinstance(el, ui.button)}


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _reasons(opened: OpenGraph) -> dict[str, ChangeReason]:
    """Each node the graph's validation reports from now on, with the reason it gives."""
    reported: dict[str, ChangeReason] = {}
    opened.entry.graph.subscribe_to_validation(lambda result: reported.update(result.nodes))
    return reported


def _fold(opened: OpenGraph, node: str) -> None:
    """Fold ``node`` from outside this toolbar, as another session or an agent would."""
    owner = setting_owner(opened.entry.graph, _props(opened, node))
    assert owner is not None
    assert opened.entry.editor.set_settings([owner], "collapsed", True)


# ---------------------------------------------------------------------------
# where it opens and what hides it
# ---------------------------------------------------------------------------


async def test_the_toolbar_follows_the_selection_above_it(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])
    sent = record_browser(studio_user)

    browser_sends(studio_user, SelectionBoundsEvent(left=300.0, top=500.0, right=500.0, bottom=600.0))

    assert await eventually(lambda: bool(sent.methods_run_on(toolbar)))
    ((method, (x, y)),) = [call for call in sent.methods_run_on(toolbar) if call[0] == "setPosition"]
    assert x == 400.0, "centred on the selection"
    assert 0.0 <= y < 500.0, "above the selection"


async def test_a_gesture_hides_the_toolbar_and_its_end_brings_the_same_one_back(studio_user, studio):
    """Hiding keeps the toolbar's elements, so a pan or a drag does not rebuild it from nothing."""
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])

    browser_sends(studio_user, SelectionBoundsHideEvent())
    assert await eventually(lambda: _open_popups(studio_user) == [])
    assert toolbar.id in studio_user.client.elements

    browser_sends(studio_user, _BOUNDS)
    assert await eventually(lambda: _open_popups(studio_user) == [toolbar])


async def test_an_emptied_selection_closes_the_toolbar(studio_user, studio):
    opened = await _opened(studio_user, studio)
    await _toolbar(studio_user, opened.nodes[0])

    _select(studio_user)

    assert await eventually(lambda: _open_popups(studio_user) == [])


async def test_closing_the_level_takes_its_toolbar_away(studio_user, studio):
    opened = await _opened(studio_user, studio, 2)
    card = _collapse(studio_user, opened, opened.nodes[0])
    _enter(studio_user, card)
    toolbar = await _toolbar(studio_user, opened.nodes[0])

    level_bar(studio_user).close(studio_user, "Filter")

    assert await eventually(lambda: toolbar.id not in studio_user.client.elements)


# ---------------------------------------------------------------------------
# what redraws it
# ---------------------------------------------------------------------------


async def test_an_edit_of_the_selection_from_elsewhere_redraws_the_open_toolbar(studio_user, studio):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    toolbar = await _toolbar(studio_user, node)
    assert hui.icon.node_collapse in _buttons(toolbar)

    _fold(opened, node)

    assert await eventually(lambda: _ticked(opened) and hui.icon.node_expand in _buttons(toolbar))


async def test_an_edit_while_the_toolbar_is_hidden_does_not_bring_it_back(studio_user, studio):
    """A pan hides the toolbar; an edit arriving mid-pan must not show it under the moving canvas."""
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    await _toolbar(studio_user, node)
    browser_sends(studio_user, SelectionBoundsHideEvent())
    assert await eventually(lambda: _open_popups(studio_user) == [])
    folded = _reasons(opened)

    _fold(opened, node)

    assert await eventually(lambda: _ticked(opened) and node in folded), "the edit reached the canvas"
    assert _open_popups(studio_user) == []


# ---------------------------------------------------------------------------
# what its buttons and its ⋯ do
# ---------------------------------------------------------------------------


async def test_the_fold_button_folds_the_selection(studio_user, studio):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    toolbar = await _toolbar(studio_user, node)

    _click(studio_user, _button(toolbar, hui.icon.node_collapse))

    assert await eventually(lambda: _props(opened, node).collapsed is True)


async def test_copy_puts_the_selection_on_the_clipboard(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])

    (row,) = _rows(toolbar, hui.icon.copy)
    _click(studio_user, row)

    edit = opened.session.context.data[EditState]
    assert await eventually(lambda: edit.clipboard is not None)


async def test_delete_removes_the_selection(studio_user, studio):
    opened = await _opened(studio_user, studio, 2)
    gone, kept = opened.nodes
    toolbar = await _toolbar(studio_user, gone)

    (row,) = _rows(toolbar, hui.icon.delete)
    _click(studio_user, row)

    assert await eventually(lambda: set(opened.entry.graph.node_wrappers) == {kept})


async def test_each_detail_row_sets_its_own_rank_and_the_reset_row_drops_it(studio_user, studio):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    toolbar = await _toolbar(studio_user, node)
    followed = _props(opened, node).detail

    def rank_rows() -> list[Any]:
        # each edit redraws the toolbar, so the rows are looked up again
        _ticked(opened)
        return _rows(_submenu(toolbar, hui.icon.node_detail), hui.icon.node_detail)

    ranks = []
    for index in range(len(rank_rows())):
        _click(studio_user, rank_rows()[index])
        ranks.append(_props(opened, node).detail)
    assert len(set(ranks)) == len(ranks) > 1, "each row sets a different rank"

    _click(studio_user, rank_rows()[ranks.index(next(r for r in ranks if r != followed))])
    assert _props(opened, node).detail != followed
    (reset,) = _rows(_submenu(toolbar, hui.icon.node_detail), hui.icon.reset)
    _click(studio_user, reset)
    assert _props(opened, node).detail == followed


@pytest.mark.parametrize(
    ("icon", "reason"),
    [
        (hui.icon.refresh, ChangeReason.NODE_REDRAW_REQUESTED),
        (hui.icon.node_status, ChangeReason.NODE_VALIDATION_REQUESTED),
    ],
)
async def test_a_rebuild_row_asks_the_graph_for_its_own_pass(studio_user, studio, icon, reason):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    toolbar = await _toolbar(studio_user, node)
    reported = _reasons(opened)

    (row,) = _rows(_submenu(toolbar, hui.icon.refresh), icon)
    _click(studio_user, row)

    assert await eventually(lambda: _ticked(opened) and reported.get(node) == reason)


async def test_the_rebuild_reset_row_resets_the_selection_as_one_step(studio_user, studio):
    opened = await _opened(studio_user, studio)
    history = opened.entry.editor.history_manager
    toolbar = await _toolbar(studio_user, opened.nodes[0])
    steps = len(history.snapshot())

    (row,) = _rows(_submenu(toolbar, hui.icon.refresh), hui.icon.reset)
    _click(studio_user, row)

    assert await eventually(lambda: len(history.snapshot()) == steps + 1)


async def test_collapse_to_group_makes_the_selection_a_group(studio_user, studio):
    opened = await _opened(studio_user, studio, 2)
    toolbar = await _toolbar(studio_user, *opened.nodes)

    (row,) = _rows(toolbar, hui.icon.subgraph)
    _click(studio_user, row)

    assert await eventually(lambda: len(opened.entry.graph.node_wrappers) == 1)
    (card,) = opened.entry.graph.node_wrappers.values()
    assert card.node.resolve_definition() is not None, "the one node left is a Group"


async def _click_group_row(user: Any, studio: Any, index: int) -> str:
    """On a Group's toolbar, click its ``index``-th Group row; say what it did to the Group."""
    opened = await _opened(user, studio, 2)
    card = _collapse(user, opened, opened.nodes[0])
    toolbar = await _toolbar(user, card.node_id)
    rows = _rows(toolbar, hui.icon.subgraph)
    assert len(rows) == 2, "a Group's toolbar offers to enter it and to expand it"

    _click(user, rows[index])

    entered = lambda: opened.session.context.data[EditState].active_graph is not opened.entry.graph  # noqa: E731
    expanded = lambda: card.node_id not in opened.entry.graph.node_wrappers  # noqa: E731
    assert await eventually(lambda: entered() or expanded())
    return "entered" if entered() else "expanded"


async def test_the_group_rows_enter_the_group_and_expand_it(studio_user, studio):
    """Each Group row does its own verb; which row comes first is the menu's to decide."""
    done = {await _click_group_row(studio_user, studio, 0), await _click_group_row(studio_user, studio, 1)}
    assert done == {"entered", "expanded"}


def _flows_open(user: Any, toolbar: Popup) -> list[Popup]:
    return [popup for popup in _open_popups(user) if popup is not toolbar]


async def test_clone_to_library_opens_the_new_node_flow(studio_user, studio):
    opened = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, opened.nodes[0])

    (row,) = _rows(toolbar, hui.icon.node_clone)
    _click(studio_user, row)

    assert await eventually(lambda: len(_flows_open(studio_user, toolbar)) == 1)


def _modified(entry: Any) -> None:
    """Make the placement a modified instance: a Group that remembers its macro."""
    (placement,) = entry.graph.node_wrappers
    card, refusal = entry.editor.detach_placement_from_macro(placement, _CARD)
    assert card is not None, refusal


def _card_is(opened: OpenGraph) -> str:
    """What the document's one card is now."""
    (card,) = opened.entry.graph.node_wrappers.values()
    definition = card.node.resolve_definition()
    if definition.template_key is not None:
        return "a placement"
    return "a modified instance" if definition.origin is not None else "a plain Group"


async def _what_a_macro_row_does(user: Any, studio: Any, prepare: Any, index: int) -> tuple[str, int]:
    """In an editor of its own, click the ``index``-th row of the Macro submenu.

    Returns what the row did (a flow opened, a notice told the user something, or what the card is
    now), and how many rows the submenu has.
    """
    opened = await open_graph_editor(user, studio, nodes=[_BLUR], prepare=prepare)
    _ticked(opened)
    was = _card_is(opened)
    notices = len(user.notify.messages)
    (card,) = opened.entry.graph.node_wrappers
    toolbar = await _toolbar(user, card)
    rows = _rows(_submenu(toolbar, hui.icon.macro), hui.icon.macro)

    _click(user, rows[index])

    def answered() -> bool:
        return (
            bool(_flows_open(user, toolbar))
            or _card_is(opened) != was
            or len(user.notify.messages) > notices
        )

    assert await eventually(answered), f"row {index} of the Macro submenu did something"
    if _flows_open(user, toolbar):
        return "a flow opens", len(rows)
    return (_card_is(opened) if _card_is(opened) != was else "a notice"), len(rows)


async def _what_the_macro_rows_do(user: Any, studio: Any, prepare: Any = None) -> list[str]:
    """Click each row of the Macro submenu, each in an editor of its own; say what each did to the card."""
    done, count = await _what_a_macro_row_does(user, studio, prepare, 0)
    return [done] + [(await _what_a_macro_row_does(user, studio, prepare, i))[0] for i in range(1, count)]


@pytest.mark.usefixtures("macros")
async def test_a_macro_row_of_a_placement_edits_the_instance(studio_user, studio):
    """The other row, the haystack's, leaves the card alone.

    It opens the macro's own document; here it says why it can't, since the macro's library is not
    installed.
    """
    done = await _what_the_macro_rows_do(studio_user, studio)
    assert done.count("a modified instance") == 1


@pytest.mark.usefixtures("macros")
async def test_the_macro_rows_of_a_modified_instance_revert_forget_or_save_it(studio_user, studio):
    """Each row does its own verb; in which order they come is the menu's to decide."""
    done = await _what_the_macro_rows_do(studio_user, studio, _modified)
    assert sorted(done) == ["a flow opens", "a placement", "a plain Group"]
