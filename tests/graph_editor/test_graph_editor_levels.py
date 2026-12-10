"""The graph editor's levels: one document per tab, the Groups open inside it on a row of their own.

A real editor over a real haystack graph (``tests/graph_editor/real_editor.py``). A Group is made
and entered as the browser asks for it, from the canvas; a test reads what the user sees (the
level bar, the breadcrumb) and what the session's panels read (``EditState``). The editor owns
its levels, which is what lets it close one the moment its Subgraph stops existing: expanded,
deleted, or the collapse that made it undone.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.signals import (
    Redo,
    Reveal,
    RevealGraphInstance,
    Save,
    SelectionMoved,
    SubgraphNavigation,
    ToggleLock,
    Undo,
)
from haywire.ui.components.graph.event_definitions import (
    CollapseToGroupEvent,
    EnterGroupEvent,
    ExpandGroupEvent,
    SelectionChangedEvent,
    UserRemoveEvent,
)
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    breadcrumb,
    browser_sends,
    canvas_of,
    level_bar,
    open_graph_editor,
    open_graph_tabs,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_MACRO = "testlib:macro:Blur"  # the macro ``macro_folder`` registers


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _collapse(user: Any, opened: OpenGraph, node: str, label: str = "Filter") -> Any:
    """Collapse ``node`` on screen into a Group named ``label``, as the canvas asks; return its card."""
    browser_sends(user, CollapseToGroupEvent(node_ids=[node]))
    card = opened.session.context.data[EditState].active_node  # the collapse selects the new card
    assert card is not None, "the collapse was refused"
    card.node.props.label = label  # renaming the card names the Group
    opened.entry.editor.add_fence()  # the user's next edit comes after the history's grouping window
    return card


def _enter(user: Any, card: Any) -> None:
    browser_sends(user, EnterGroupEvent(node_id=card.node_id))


def _interior(card: Any) -> Any:
    """The Group's own graph, behind its card."""
    return card.node.resolve_definition()


def _select(user: Any, node: str) -> None:
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))


def _edit_state(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _listen(opened: OpenGraph, signal_type: type) -> list[Any]:
    heard: list[Any] = []
    opened.session.subscribe(signal_type, heard.append)
    return heard


def _send(user: Any, opened: OpenGraph, command: type) -> None:
    with user:
        opened.session.publish(command(binding_id=opened.wrapper.editor_binding_id))


async def _in_group(user: Any, studio: Any) -> tuple[OpenGraph, Any, str]:
    """An editor with the first of two nodes collapsed into the Group "Filter", entered.

    Returns the editor, the Group's card and the id of the node inside it.
    """
    opened = await open_graph_editor(user, studio, nodes=[_PRINT, _PRINT])
    inside = opened.nodes[0]
    card = _collapse(user, opened, inside)
    _enter(user, card)
    return opened, card, inside


# ---------------------------------------------------------------------------
# entering a Group
# ---------------------------------------------------------------------------


async def test_entering_a_group_opens_its_level_and_shows_it(studio_user, studio) -> None:
    opened, card, _inside = await _in_group(studio_user, studio)

    bar = level_bar(studio_user)
    assert bar.tabs == [opened.entry.display_name, "Filter"]
    assert bar.shown == "Filter"
    assert _edit_state(opened).active_graph is _interior(card)


async def test_re_entering_a_group_keeps_the_level_already_open(studio_user, studio) -> None:
    """The same canvas, so the Group keeps its viewport and selection."""
    opened, card, _inside = await _in_group(studio_user, studio)
    canvas = canvas_of(studio_user)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    _enter(studio_user, card)

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Filter"]
    assert canvas_of(studio_user) is canvas


async def test_a_group_inside_a_group_opens_a_level_below_it(studio_user, studio) -> None:
    opened, _card, inside = await _in_group(studio_user, studio)
    inner = _collapse(studio_user, opened, inside, label="Inner")

    _enter(studio_user, inner)

    bar = level_bar(studio_user)
    assert bar.tabs == [opened.entry.display_name, "Filter", "Inner"]
    assert bar.shown == "Inner"
    assert _edit_state(opened).active_graph is _interior(inner)


@pytest.mark.parametrize("target", ["plain node", "unknown node"])
async def test_only_a_group_can_be_entered(studio_user, studio, target) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    node = opened.nodes[0] if target == "plain node" else "nobody"

    browser_sends(studio_user, EnterGroupEvent(node_id=node))

    assert level_bar(studio_user).tabs == []
    assert _edit_state(opened).active_graph is opened.entry.graph


@pytest.mark.usefixtures("macro_folder")
async def test_a_macro_placement_opens_locked(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_MACRO])

    browser_sends(studio_user, EnterGroupEvent(node_id=opened.nodes[0]))

    assert len(level_bar(studio_user).tabs) == 2
    assert opened.session.context.level_mode is LevelMode.OPERATE
    assert canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value


@pytest.mark.usefixtures("macro_folder")
async def test_unlocking_a_macro_placement_asks_first(studio_user, studio) -> None:
    """Its interior is the macro file's: unlocking it makes the placement an instance of its own."""
    from haywire.ui.components.popup.popup import Popup

    opened = await open_graph_editor(studio_user, studio, nodes=[_MACRO])
    browser_sends(studio_user, EnterGroupEvent(node_id=opened.nodes[0]))

    _send(studio_user, opened, ToggleLock)

    assert opened.session.context.level_mode is LevelMode.OPERATE
    assert [p for p in studio_user.client.elements.values() if isinstance(p, Popup) and p.is_open]


async def test_a_view_session_enters_no_group(studio_user, studio, tier) -> None:
    """Asked by a signal, as another panel asks: the canvas's own gate already refuses the double-click."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    card = _collapse(studio_user, opened, opened.nodes[0])
    tier(AccessTier.VIEW)

    with studio_user:
        opened.session.publish(
            SubgraphNavigation(graph_id=opened.entry.graph.graph_id, node_id=card.node_id)
        )

    assert level_bar(studio_user).tabs == []


async def test_an_operate_session_enters_a_group_in_operate(studio_user, studio, tier) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    card = _collapse(studio_user, opened, opened.nodes[0])
    tier(AccessTier.OPERATE)

    _enter(studio_user, card)

    assert level_bar(studio_user).shown == "Filter"
    assert opened.session.context.level_mode is LevelMode.OPERATE


# ---------------------------------------------------------------------------
# moving between levels
# ---------------------------------------------------------------------------


async def test_the_documents_tab_shows_it_and_leaves_the_group_open(studio_user, studio) -> None:
    """Going back up does not close what is below: that is the point of the row."""
    opened, _card, _inside = await _in_group(studio_user, studio)

    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    bar = level_bar(studio_user)
    assert bar.tabs == [opened.entry.display_name, "Filter"]
    assert bar.shown == opened.entry.display_name
    assert _edit_state(opened).active_graph is opened.entry.graph


async def test_the_breadcrumb_names_the_way_down(studio_user, studio) -> None:
    opened, _card, inside = await _in_group(studio_user, studio)
    _enter(studio_user, _collapse(studio_user, opened, inside, label="Inner"))

    assert breadcrumb(studio_user).crumbs == [opened.entry.display_name, "Filter", "Inner"]


async def test_a_crumb_shows_its_level(studio_user, studio) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    _enter(studio_user, _collapse(studio_user, opened, inside, label="Inner"))

    breadcrumb(studio_user).click(studio_user, "Filter")

    assert level_bar(studio_user).shown == "Filter"
    assert _edit_state(opened).active_graph is _interior(card)


async def test_the_document_has_no_breadcrumb(studio_user, studio) -> None:
    opened, _card, _inside = await _in_group(studio_user, studio)

    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    assert breadcrumb(studio_user).crumbs == []


async def test_renaming_a_group_renames_its_tab_and_crumb(studio_user, studio) -> None:
    """A Group is named by renaming its card, a settings write that raises no signal of its own."""
    opened, card, _inside = await _in_group(studio_user, studio)

    card.node.props.label = "Blur"

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Blur"]
    assert breadcrumb(studio_user).crumbs == [opened.entry.display_name, "Blur"]


# ---------------------------------------------------------------------------
# closing a level
# ---------------------------------------------------------------------------


async def test_closing_the_level_on_screen_shows_the_one_above(studio_user, studio) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    _enter(studio_user, _collapse(studio_user, opened, inside, label="Inner"))

    level_bar(studio_user).close(studio_user, "Inner")

    bar = level_bar(studio_user)
    assert bar.tabs == [opened.entry.display_name, "Filter"]
    assert bar.shown == "Filter"
    assert _edit_state(opened).active_graph is _interior(card)


async def test_closing_a_level_closes_the_levels_inside_it(studio_user, studio) -> None:
    opened, _card, inside = await _in_group(studio_user, studio)
    _enter(studio_user, _collapse(studio_user, opened, inside, label="Inner"))

    level_bar(studio_user).close(studio_user, "Filter")

    assert level_bar(studio_user).tabs == []


async def test_closing_a_level_in_the_background_leaves_the_one_on_screen(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    first = _collapse(studio_user, opened, opened.nodes[0], label="First")
    second = _collapse(studio_user, opened, opened.nodes[1], label="Second")
    _enter(studio_user, first)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    _enter(studio_user, second)

    level_bar(studio_user).close(studio_user, "First")

    bar = level_bar(studio_user)
    assert bar.tabs == [opened.entry.display_name, "Second"]
    assert bar.shown == "Second"


async def test_the_documents_tab_cannot_be_closed(studio_user, studio) -> None:
    """The document is the editor's tab; it closes there."""
    opened, _card, _inside = await _in_group(studio_user, studio)

    assert not level_bar(studio_user).can_close(opened.entry.display_name)


# ---------------------------------------------------------------------------
# the selection belongs to the level on screen
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("held", "announced"),
    [("a node", True), ("a component", True), ("nothing", False)],
)
async def test_leaving_a_level_drops_its_selection(studio_user, studio, held, announced) -> None:
    """Moving the session to another graph empties what it held, and says so only when there was something.

    A component chosen in the library counts: Component Docs follows it as it follows a node.
    """
    opened, _card, inside = await _in_group(studio_user, studio)
    context = opened.session.context
    if held == "a node":
        _select(studio_user, inside)
        assert await eventually(lambda: _edit_state(opened).selected_nodes == {inside})
    elif held == "a component":
        context.active_component = _PRINT  # what choosing it in the node library does
    moved = _listen(opened, SelectionMoved)

    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    edit_state = _edit_state(opened)
    assert edit_state.active_node is None
    assert edit_state.selected_nodes == set()
    assert context.active_component is None
    assert bool(moved) is announced


async def test_entering_a_group_drops_the_selection_made_above(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    card = _collapse(studio_user, opened, opened.nodes[0])
    _select(studio_user, opened.nodes[1])
    assert await eventually(lambda: _edit_state(opened).selected_nodes == {opened.nodes[1]})

    _enter(studio_user, card)

    assert _edit_state(opened).selected_nodes == set()
    assert _edit_state(opened).active_node is None


async def test_closing_the_level_on_screen_drops_its_selection(studio_user, studio) -> None:
    opened, _card, inside = await _in_group(studio_user, studio)
    _select(studio_user, inside)
    assert await eventually(lambda: _edit_state(opened).selected_nodes == {inside})

    level_bar(studio_user).close(studio_user, "Filter")

    assert _edit_state(opened).selected_nodes == set()
    assert _edit_state(opened).active_node is None


async def test_closing_a_level_in_the_background_keeps_the_selection(studio_user, studio) -> None:
    opened, _card, _inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    other = opened.nodes[1]
    _select(studio_user, other)
    assert await eventually(lambda: _edit_state(opened).selected_nodes == {other})

    level_bar(studio_user).close(studio_user, "Filter")

    assert _edit_state(opened).selected_nodes == {other}
    assert _edit_state(opened).active_node is opened.entry.graph.get_node_wrapper(other)


# ---------------------------------------------------------------------------
# revealing a node
# ---------------------------------------------------------------------------


def _reveal(user: Any, opened: OpenGraph, graph: Any, node: str) -> None:
    with user:
        opened.session.publish(RevealGraphInstance(graph_id=graph.graph_id, node_id=node))


async def test_revealing_a_node_on_a_level_in_the_background_shows_and_selects_it(
    studio_user, studio
) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    _reveal(studio_user, opened, _interior(card), inside)

    assert level_bar(studio_user).shown == "Filter"
    assert _edit_state(opened).active_node is _interior(card).get_node_wrapper(inside)


async def test_revealing_a_node_of_the_document_selects_it_in_every_mode(studio_user, studio, tier) -> None:
    """In view too: a view session follows a reveal, it only cannot change what it finds."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    node = opened.nodes[0]
    tier(AccessTier.VIEW)
    revealed, moved = _listen(opened, Reveal), _listen(opened, SelectionMoved)

    _reveal(studio_user, opened, opened.entry.graph, node)

    assert _edit_state(opened).active_node is opened.entry.graph.get_node_wrapper(node)
    assert [r.binding_id for r in revealed] == [opened.entry.binding_id]  # its tab is brought forward
    assert moved


async def test_revealing_a_node_inside_a_group_opens_the_group_in_operate(studio_user, studio, tier) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    inside = opened.nodes[0]
    card = _collapse(studio_user, opened, inside)
    tier(AccessTier.OPERATE)
    revealed = _listen(opened, Reveal)

    _reveal(studio_user, opened, _interior(card), inside)

    assert level_bar(studio_user).shown == "Filter"
    assert _edit_state(opened).active_node is _interior(card).get_node_wrapper(inside)
    assert revealed


async def test_revealing_a_node_inside_a_group_in_view_opens_nothing(studio_user, studio, tier) -> None:
    """A view session cannot enter a Group, so a reveal does not take it there either."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    inside = opened.nodes[0]
    card = _collapse(studio_user, opened, inside)
    _edit_state(opened).active_node = None
    tier(AccessTier.VIEW)
    revealed, moved = _listen(opened, Reveal), _listen(opened, SelectionMoved)

    _reveal(studio_user, opened, _interior(card), inside)

    assert level_bar(studio_user).tabs == []
    assert _edit_state(opened).active_node is None
    assert not revealed
    assert not moved


# ---------------------------------------------------------------------------
# a level dies with its Subgraph
# ---------------------------------------------------------------------------


async def test_expanding_a_group_closes_its_level(studio_user, studio) -> None:
    opened, card, _inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, ExpandGroupEvent(node_id=card.node_id))

    assert await eventually(lambda: level_bar(studio_user).tabs == [])


async def test_deleting_a_groups_card_closes_its_level(studio_user, studio) -> None:
    opened, card, _inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, UserRemoveEvent(nodes=[card.node_id], edges=[]))

    assert await eventually(lambda: level_bar(studio_user).tabs == [])


async def test_undoing_the_collapse_from_inside_the_group_closes_its_level(studio_user, studio) -> None:
    """The undo reaches the document's history from inside the Group it then takes away."""
    opened, _card, inside = await _in_group(studio_user, studio)

    _send(studio_user, opened, Undo)

    assert await eventually(lambda: level_bar(studio_user).tabs == [])
    assert opened.entry.graph.subgraphs == {}
    assert opened.entry.graph.get_node_wrapper(inside) is not None
    assert _edit_state(opened).active_graph is opened.entry.graph


async def test_the_levels_inside_a_dead_group_close_too(studio_user, studio) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    _enter(studio_user, _collapse(studio_user, opened, inside, label="Inner"))
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, ExpandGroupEvent(node_id=card.node_id))

    assert await eventually(lambda: level_bar(studio_user).tabs == [])


async def test_an_edit_elsewhere_leaves_an_open_group_open(studio_user, studio) -> None:
    opened, _card, _inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[1]], edges=[]))

    assert await eventually(lambda: opened.entry.graph.get_node_wrapper(opened.nodes[1]) is None)
    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Filter"]


async def test_saving_the_document_under_a_new_name_keeps_its_groups_open(
    studio_user, studio, tmp_path
) -> None:
    """A save-as re-keys the document, as the haystack's own row does it; the levels stay where they are."""
    opened, card, _inside = await _in_group(studio_user, studio)

    with studio_user:
        studio.session.context.app_data[HaystackState].save_graph(
            opened.entry, save_as=tmp_path / "doc.haywire"
        )

    bar = level_bar(studio_user)
    assert bar.tabs[1:] == ["Filter"]
    assert bar.shown == "Filter"
    assert _edit_state(opened).active_graph is _interior(card)


# ---------------------------------------------------------------------------
# one file, one history, at every level
# ---------------------------------------------------------------------------


async def test_undo_and_redo_inside_a_group_walk_the_documents_history(studio_user, studio) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    group = _interior(card)
    browser_sends(studio_user, UserRemoveEvent(nodes=[inside], edges=[]))
    assert await eventually(lambda: group.get_node_wrapper(inside) is None)

    _send(studio_user, opened, Undo)
    assert await eventually(lambda: group.get_node_wrapper(inside) is not None)
    _send(studio_user, opened, Redo)
    assert await eventually(lambda: group.get_node_wrapper(inside) is None)

    # The step is the document's: the document's tab undoes it too.
    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    _send(studio_user, opened, Undo)
    assert await eventually(lambda: group.get_node_wrapper(inside) is not None)


async def test_saving_inside_a_group_writes_the_document(studio_user, studio, tmp_path) -> None:
    opened, card, inside = await _in_group(studio_user, studio)
    path = tmp_path / "doc.haywire"
    opened.entry.save(save_as=path)
    browser_sends(studio_user, UserRemoveEvent(nodes=[inside], edges=[]))
    assert await eventually(lambda: opened.entry.unsaved)

    _send(studio_user, opened, Save)

    assert await eventually(lambda: not opened.entry.unsaved)
    assert inside not in Path(path).read_text()


# ---------------------------------------------------------------------------
# the selection belongs to the tab on screen
# ---------------------------------------------------------------------------


async def test_showing_another_graphs_tab_drops_the_selection(studio_user, studio) -> None:
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    first, second = tabs.graphs
    _select(studio_user, first.nodes[0])
    assert await eventually(lambda: _edit_state(first).selected_nodes == {first.nodes[0]})
    moved = _listen(first, SelectionMoved)

    tabs.focus(studio_user, second)

    edit_state = _edit_state(first)
    assert edit_state.active_graph is second.entry.graph
    assert edit_state.selected_nodes == set()
    assert edit_state.active_node is None
    assert moved


async def test_a_node_revealed_in_another_tab_stays_selected_when_its_tab_comes_forward(
    studio_user, studio
) -> None:
    """The reveal selects first and asks for its tab; the focus that follows keeps what it selected."""
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    first, second = tabs.graphs
    tabs.focus(studio_user, second)  # its editor exists once its tab has been shown
    tabs.focus(studio_user, first)
    node = second.nodes[0]

    _reveal(studio_user, first, second.entry.graph, node)
    tabs.focus(studio_user, second)  # what the shell does with the Reveal

    edit_state = _edit_state(first)
    assert edit_state.active_graph is second.entry.graph
    assert edit_state.active_node is second.entry.graph.get_node_wrapper(node)


async def test_a_tab_whose_graph_is_gone_closes_when_shown(studio_user, studio) -> None:
    """Removed before its tab was ever shown, so no editor of it heard the removal."""
    tabs = await open_graph_tabs(studio_user, studio, [[], []])
    first, second = tabs.graphs
    studio.session.context.app_data[HaystackState].remove_entry(second.entry)

    tabs.focus(studio_user, second)

    assert not tabs.is_open(studio_user, second)
    assert tabs.is_open(studio_user, first)
