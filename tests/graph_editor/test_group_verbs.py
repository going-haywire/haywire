"""The Group verbs: the Editor's collapse and expand, and the rows of the selection menu that run them.

The menu half opens a real graph editor (``tests/graph_editor/real_editor.py``) on a Group's card,
a macro placement or a modified instance, right-clicks it as the canvas's Vue component does and
reads the menu that opens. The Group rows share the Group icon and the macro rows the macro icon,
so a row is told by where it stands among them and by what clicking it does, never by its text.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.macro.source import is_macro_placement, modified_instance_origin
from tests.access_stubs import TierStub
from tests.conftest import make_node
from tests.graph_editor.real_editor import OpenGraph, level_bar, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_graph_editor_placement_levels import Macros
from tests.graph_editor.test_layout_submenu import _click, _menu
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _opens_a_submenu, _rows
from tests.ui.user_wait import eventually

_PRINT = "haybale-testing:node:PrintProbeNode"
_CARD = "haywire-core:node:GraphNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_BLUR = "testlib:macro:Blur"  # a Print node between its boundaries (the ``macros`` fixture)


@pytest.fixture
def graph(library_system) -> BaseGraph:
    """A graph with the library system loaded, validating inline.

    ``tests/core`` has this as ``graph_with_library_system``; this package has
    no such fixture, and the Group verbs need real nodes.
    """
    from haywire.core.graph.scheduler import SyncScheduler

    return BaseGraph(filestem="Group Verbs", validation_scheduler=SyncScheduler())


def _editor(graph: BaseGraph, library_system) -> Editor:
    return Editor(graph, library_system.get_node_factory())


def _collapse(editor: Editor, node_ids, label: str = "Group"):
    return editor.collapse_to_group(
        node_ids=list(node_ids),
        card_registry_key=_CARD,
        input_registry_key=_INPUT,
        output_registry_key=_OUTPUT,
        label=label,
    )


@pytest.mark.integration
class TestEditorVerbs:
    def test_collapse_returns_the_new_cards_id(self, graph: BaseGraph, library_system):
        a, b = make_node(graph, _PRINT), make_node(graph, _PRINT)
        graph.create_edge_wrapper(a.node_id, "done", b.node_id, "exec")
        editor = _editor(graph, library_system)

        card_id, reason = _collapse(editor, [a.node_id, b.node_id])

        assert reason is None
        assert card_id is not None
        assert graph.get_node_wrapper(card_id) is not None

    def test_collapse_is_undoable_through_the_editor(self, graph: BaseGraph, library_system):
        a, b = make_node(graph, _PRINT), make_node(graph, _PRINT)
        graph.create_edge_wrapper(a.node_id, "done", b.node_id, "exec")
        editor = _editor(graph, library_system)
        before = set(graph.node_wrappers)

        _collapse(editor, [a.node_id, b.node_id])

        assert editor.can_undo()
        editor.undo()

        assert set(graph.node_wrappers) == before
        assert graph.subgraphs == {}

    def test_a_non_convex_collapse_reports_a_reason_naming_the_node(self, graph: BaseGraph, library_system):
        """The reason is written to be shown to the user."""
        a, b, c = (make_node(graph, _PRINT) for _ in range(3))
        graph.create_edge_wrapper(a.node_id, "done", b.node_id, "exec")
        graph.create_edge_wrapper(b.node_id, "done", c.node_id, "exec")
        editor = _editor(graph, library_system)

        card_id, reason = _collapse(editor, [a.node_id, c.node_id])

        assert card_id is None
        assert reason is not None
        assert b.node_id in reason

    def test_a_refused_collapse_records_no_undo_step(self, graph: BaseGraph, library_system):
        a, b, c = (make_node(graph, _PRINT) for _ in range(3))
        graph.create_edge_wrapper(a.node_id, "done", b.node_id, "exec")
        graph.create_edge_wrapper(b.node_id, "done", c.node_id, "exec")
        editor = _editor(graph, library_system)

        _collapse(editor, [a.node_id, c.node_id])
        editor.history_manager.add_fence()

        assert editor.can_undo() is False

    def test_expand_undoes_a_collapse_as_its_own_step(self, graph: BaseGraph, library_system):
        a, b = make_node(graph, _PRINT), make_node(graph, _PRINT)
        graph.create_edge_wrapper(a.node_id, "done", b.node_id, "exec")
        editor = _editor(graph, library_system)
        before = set(graph.node_wrappers)

        card_id, _ = _collapse(editor, [a.node_id, b.node_id])
        assert card_id is not None

        assert editor.expand_group(card_id) is True
        assert set(graph.node_wrappers) == before

    def test_expanding_a_plain_node_reports_failure(self, graph: BaseGraph, library_system):
        node = make_node(graph, _PRINT)
        editor = _editor(graph, library_system)

        assert editor.expand_group(node.node_id) is False


@pytest.mark.integration
class TestDiscovery:
    def test_all_three_classes_resolve_from_the_registry(self, library_system):
        """The verbs name no concrete node — they discover it by identity flag."""
        factory = library_system.get_node_factory()

        assert factory.get_graph_node() is not None
        assert factory.get_subgraph_input_node() is not None
        assert factory.get_subgraph_output_node() is not None

    def test_the_card_is_the_one_flagged_is_graph_node(self, library_system):
        from haywire.barn.builtin.nodes.graph_node import GraphNode

        assert library_system.get_node_factory().get_graph_node() is GraphNode


# ---------------------------------------------------------------------------
# the selection menu, on a real editor
# ---------------------------------------------------------------------------


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.EDIT)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _wired(entry: Any) -> None:
    """Wire the document's two Print nodes ``done → exec``."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "done", b, "exec")


def _grouped(entry: Any) -> None:
    _wired(entry)
    card_id, reason = _collapse(entry.editor, list(entry.graph.node_wrappers))
    assert card_id is not None, reason


def _detached(entry: Any) -> None:
    (placement,) = entry.graph.node_wrappers
    entry.graph.force_validation()
    card_id, reason = entry.editor.detach_placement_from_macro(placement, _CARD)
    assert card_id is not None, reason


async def _open(user: Any, studio: Any, what: str) -> tuple[OpenGraph, list[str]]:
    """An editor over ``what``; the second item is the selection to right-click.

    ``what`` is ``"a node"``, ``"two nodes"``, ``"an edge"`` (the one between them, its ids the
    selection), ``"a Group"`` (the two nodes collapsed), ``"a placement"`` of ``Blur`` or
    ``"a modified instance"`` (that placement detached).
    """
    nodes, prepare = {
        "a node": ([_PRINT], None),
        "two nodes": ([_PRINT, _PRINT], _wired),
        "an edge": ([_PRINT, _PRINT], _wired),
        "a Group": ([_PRINT, _PRINT], _grouped),
        "a placement": ([_BLUR], None),
        "a modified instance": ([_BLUR], _detached),
    }[what]
    opened = await open_graph_editor(user, studio, nodes=nodes, prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    if what == "an edge":
        return opened, list(opened.entry.graph.edge_wrappers)
    selection = list(opened.entry.graph.node_wrappers)
    return opened, selection if what == "two nodes" else selection[:1]


def _group_rows(menu: Any) -> list[Any]:
    """The rows of the menu itself that show the Group icon, in order: Enter, Collapse, Expand."""
    return _rows(menu, hui.icon.subgraph)


def _macro_submenu(menu: Any) -> Any | None:
    rows = [
        el
        for el in menu.descendants()
        if _is_row(el) and _opens_a_submenu(el) and _icon_of(el) == hui.icon.macro
    ]
    return rows[0] if rows else None


def _macro_rows(menu: Any, *, greyed: bool = False) -> list[Any]:
    """The rows of the "Macro" submenu that can be clicked, or those greyed."""
    submenu = _macro_submenu(menu)
    assert submenu is not None
    if not greyed:
        return _rows(submenu, hui.icon.macro)
    return [
        el
        for el in submenu.descendants()
        if _is_row(el) and "hw-disabled" in el.classes and _icon_of(el) == hui.icon.macro
    ]


def _tooltip_of(menu: Any, row: Any) -> str:
    """The text of the tooltip NiceGUI draws beside ``row``, pointed at it."""
    (tooltip,) = [
        el
        for el in menu.descendants()
        if isinstance(el, ui.tooltip) and el.props.get("target") == f"#{row.html_id}"
    ]
    return str(tooltip.text)


def _card(opened: OpenGraph) -> Any:
    """The one card at the top of the document."""
    (card,) = opened.entry.graph.node_wrappers.values()
    return card


def _kind(opened: OpenGraph) -> str:
    """What the document's one card is now: a placement, a modified instance or a plain Group."""
    node = _card(opened).node
    if is_macro_placement(node):
        return "placement"
    return "modified instance" if modified_instance_origin(node) is not None else "plain Group"


@pytest.mark.parametrize(
    ("what", "group_rows", "macro_submenu"),
    [
        ("a node", 0, False),
        ("an edge", 0, False),  # a menu with no node in it
        ("two nodes", 1, False),  # Collapse
        ("a Group", 2, True),  # Enter, Expand
        ("a placement", 1, True),  # Enter: its interior is the macro's, not the graph's to expand
    ],
)
@pytest.mark.integration
@pytest.mark.anyio
async def test_the_rows_offered_follow_what_was_right_clicked(
    studio_user, studio, macros: Macros, caplog, what, group_rows, macro_submenu
):
    """A row whose check raised would be left out too, with a warning, so the log is read as well."""
    _opened, selection = await _open(studio_user, studio, what)
    caplog.clear()

    if what == "an edge":
        menu = await _menu(studio_user, edges=tuple(selection))
    else:
        menu = await _menu(studio_user, *selection)

    assert len(_group_rows(menu)) == group_rows
    assert (_macro_submenu(menu) is not None) is macro_submenu
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.integration
@pytest.mark.anyio
async def test_collapse_makes_the_two_nodes_one_group(studio_user, studio):
    opened, selection = await _open(studio_user, studio, "two nodes")
    (collapse,) = _group_rows(await _menu(studio_user, *selection))

    _click(studio_user, collapse)

    assert await eventually(lambda: len(opened.entry.graph.subgraphs) == 1)
    assert opened.entry.graph.get_node_wrapper(selection[0]) is None


@pytest.mark.parametrize("what", ["a Group", "a placement"])
@pytest.mark.integration
@pytest.mark.anyio
async def test_enter_opens_the_card_as_a_level(studio_user, studio, macros: Macros, what):
    opened, selection = await _open(studio_user, studio, what)
    assert level_bar(studio_user).tabs == []
    enter = _group_rows(await _menu(studio_user, *selection))[0]

    _click(studio_user, enter)

    assert await eventually(lambda: len(level_bar(studio_user).tabs) == 2)


@pytest.mark.integration
@pytest.mark.anyio
async def test_expand_puts_the_group_back_into_the_graph(studio_user, studio):
    opened, selection = await _open(studio_user, studio, "a Group")
    expand = _group_rows(await _menu(studio_user, *selection))[-1]

    _click(studio_user, expand)

    assert await eventually(lambda: opened.entry.graph.subgraphs == {})
    assert set(opened.entry.graph.node_wrappers) == set(opened.nodes)


@pytest.mark.integration
@pytest.mark.anyio
async def test_save_new_macro_opens_its_flow_over_the_group(studio_user, studio):
    _opened, selection = await _open(studio_user, studio, "a Group")
    menu = await _menu(studio_user, *selection)
    (save,) = _macro_rows(menu)

    _click(studio_user, save)

    assert await eventually(lambda: [p for p in _open_popups(studio_user) if p is not menu] != [])
    (flow,) = _open_popups(studio_user)
    assert any(isinstance(el, ui.input) for el in flow.descendants())  # the macro's name


@pytest.mark.integration
@pytest.mark.anyio
async def test_save_new_macro_is_not_offered_below_admin(studio_user, studio, tier):
    """Saving a macro writes into a library, which needs admin."""
    _opened, selection = await _open(studio_user, studio, "a Group")
    tier(AccessTier.EDIT)

    menu = await _menu(studio_user, *selection)

    assert _macro_submenu(menu) is None or _macro_rows(menu) == []


@pytest.mark.integration
@pytest.mark.anyio
async def test_edit_instance_turns_the_placement_into_a_modified_instance(studio_user, studio, macros, tier):
    """Below admin, Edit Macro (which edits the macro's own file) is not offered; Edit Instance is."""
    opened, selection = await _open(studio_user, studio, "a placement")
    tier(AccessTier.EDIT)
    (edit_instance,) = _macro_rows(await _menu(studio_user, *selection))

    _click(studio_user, edit_instance)

    assert await eventually(lambda: _kind(opened) == "modified instance")


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_modified_instance_is_offered_revert_and_forget(studio_user, studio, macros, tier):
    """One row puts the card back as a placement of the macro, the other keeps it as a plain Group.

    Each row is clicked on a menu of its own, the first undone before the second.
    """
    opened, selection = await _open(studio_user, studio, "a modified instance")
    tier(AccessTier.EDIT)  # leaves out Update Macro and Save new Macro, which write into the library
    done = []
    for index in range(2):
        rows = _macro_rows(await _menu(studio_user, _card(opened).node_id))
        assert len(rows) == 2

        _click(studio_user, rows[index])

        assert await eventually(lambda: _kind(opened) != "modified instance")
        done.append(_kind(opened))
        opened.entry.editor.undo()
        assert await eventually(lambda: _kind(opened) == "modified instance")

    assert sorted(done) == ["placement", "plain Group"]


@pytest.mark.integration
@pytest.mark.anyio
async def test_with_the_macro_gone_revert_greys_and_forget_still_acts(studio_user, studio, macros, tier):
    opened, selection = await _open(studio_user, studio, "a modified instance")
    tier(AccessTier.EDIT)
    macros.registry.remove_folder(str(macros.folder), macros.identity)

    menu = await _menu(studio_user, *selection)
    (revert,) = _macro_rows(menu, greyed=True)
    (forget,) = _macro_rows(menu)
    assert "Blur" in _tooltip_of(menu, revert)  # names the macro that is missing

    _click(studio_user, forget)

    assert await eventually(lambda: _kind(opened) == "plain Group")
