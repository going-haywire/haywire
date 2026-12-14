"""The selection toolbar's Appearance dropdown: the node's appearance fields, and only for nodes.

What makes it a dropdown rather than a menu: it holds the live ``appearance`` slice of the node's own
props, as fields, not command rows, and it is offered only when there is a node to style. A
selection holding an edge has no shared appearance.

A real graph editor (``tests/graph_editor/real_editor.py``) receives the selection and its bounds as
the canvas's Vue component sends them, and draws the toolbar; a test reads the toolbar and the
fields its dropdown holds.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.node.properties import NodeProperties
from haywire.core.settings.settings import settings_fields
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from haywire.ui.elements.elements import MENU_ROW_CLASS
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _BOUNDS, _buttons, _icon_of, _toolbar
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


#: One field of each other category of a node's props: layout, state, stage, annotation.
_NOT_APPEARANCE = {"posX", "locked", "on_stage", "label"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _wired(entry: Any) -> None:
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


async def _opened(user: Any, studio: Any) -> OpenGraph:
    """Two nodes joined by an edge."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=_wired)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


async def _toolbar_over(user: Any, nodes: list[str], edges: list[str]) -> Popup:
    browser_sends(
        user,
        SelectionChangedEvent(
            selectedNodes=nodes, selectedEdges=edges, activeNodeId=nodes[0] if nodes else ""
        ),
    )
    browser_sends(user, _BOUNDS)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (toolbar,) = _open_popups(user)
    return toolbar


def _anchor(toolbar: Popup) -> Any:
    (button,) = [
        el for el in toolbar.descendants() if isinstance(el, ui.button) and _icon_of(el) == hui.icon.theme
    ]
    return button


async def test_one_node_is_offered_its_appearance_fields(studio_user, studio):
    """The dropdown holds the appearance slice of the node's props, as fields, not command rows.

    Which fields make the slice is the props' declaration; a test that listed them would break
    on every field added, so it checks the slice's two ends: the node's theme and skin are there,
    and no field of another category is.
    """
    opened = await _opened(studio_user, studio)

    toolbar = await _toolbar(studio_user, opened.nodes[0])

    inside = list(_anchor(toolbar).descendants())
    fields = {el.props["data-field"] for el in inside if el.props.get("data-field")}
    assert {"node_theme", "skin"} <= fields
    assert fields <= set(settings_fields(NodeProperties)), "the node's own props"
    assert not fields & _NOT_APPEARANCE, "nothing outside the appearance slice"
    assert not [el for el in inside if MENU_ROW_CLASS in el.classes], "fields, not menu rows"


async def test_an_edge_alone_is_offered_no_appearance(studio_user, studio):
    opened = await _opened(studio_user, studio)
    (edge,) = opened.entry.graph.edge_wrappers

    toolbar = await _toolbar_over(studio_user, [], [edge])

    assert _buttons(toolbar), "the toolbar is drawn"
    assert hui.icon.theme not in _buttons(toolbar), "not even greyed"


async def test_nodes_with_an_edge_are_offered_no_appearance(studio_user, studio):
    opened = await _opened(studio_user, studio)
    (edge,) = opened.entry.graph.edge_wrappers

    toolbar = await _toolbar_over(studio_user, list(opened.nodes), [edge])

    assert hui.icon.node_collapse in _buttons(toolbar), "the toolbar is drawn"
    assert hui.icon.theme not in _buttons(toolbar)
