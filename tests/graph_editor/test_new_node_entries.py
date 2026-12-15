"""The New Node wizard's two entries: the canvas menu's New Node button and the selection menu's Clone row.

Both write a node class into a library, which needs admin; a lower tier is not offered them.
The Clone row is offered for one selected node whose class may be cloned, never for a framework
role node (which classes those are is ``test_templates_and_targets.py``'s). A real graph editor
(``tests/graph_editor/real_editor.py``) opens the menus as the browser's right-click does, the
selection sent before it, and a test reads the menu by its icons. The wizard itself is
``test_new_node_flow.py``'s.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuSelectedEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_REROUTE = "haywire-core:node:RerouteNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.EDIT)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


async def _opened(user: Any, studio: Studio, *nodes: str) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=list(nodes))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


async def _popup(user: Any, *events: Any) -> Popup:
    """Send ``events`` from the browser; return the one menu that opens."""
    for event in events:
        browser_sends(user, event)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


async def _menu(user: Any, *nodes: str) -> Popup:
    """Select ``nodes`` and right-click them."""
    selection = SelectionChangedEvent(selectedNodes=list(nodes), selectedEdges=[], activeNodeId=nodes[0])
    return await _popup(
        user, selection, ContextMenuSelectedEvent(**_AT, selectedNodes=list(nodes), selectedEdges=[])
    )


def _offers_clone(menu: Popup) -> bool:
    assert _rows(menu, hui.icon.copy), "the menu has drawn its rows"
    return bool(_rows(menu, hui.icon.node_clone))


def _offers_new_node(menu: Popup) -> bool:
    """Whether the canvas menu's toolbar holds a New Node button a click reaches."""
    buttons = [el for el in menu.descendants() if isinstance(el, ui.button)]
    assert buttons, "the menu has drawn its toolbar"
    return any(
        _icon_of(el) == hui.icon.node_new and el.style.get("pointer-events") != "none" for el in buttons
    )


async def test_one_ordinary_node_is_offered_the_clone_row(studio_user, studio, tier):
    tier(AccessTier.ADMIN)
    opened = await _opened(studio_user, studio, _PRINT)

    assert _offers_clone(await _menu(studio_user, opened.nodes[0]))


async def test_two_nodes_are_offered_no_clone_row(studio_user, studio, tier):
    tier(AccessTier.ADMIN)
    opened = await _opened(studio_user, studio, _PRINT, _PRINT)

    assert not _offers_clone(await _menu(studio_user, *opened.nodes))


async def test_a_framework_role_node_is_offered_no_clone_row(studio_user, studio, tier):
    tier(AccessTier.ADMIN)
    opened = await _opened(studio_user, studio, _REROUTE)

    assert not _offers_clone(await _menu(studio_user, opened.nodes[0]))


async def test_below_admin_no_clone_row_is_offered(studio_user, studio, tier):
    tier(AccessTier.EDIT)
    opened = await _opened(studio_user, studio, _PRINT)

    assert not _offers_clone(await _menu(studio_user, opened.nodes[0]))


@pytest.mark.parametrize(("level", "offered"), [(AccessTier.ADMIN, True), (AccessTier.EDIT, False)])
async def test_the_new_node_button_is_offered_to_an_admin_only(studio_user, studio, tier, level, offered):
    tier(level)
    await _opened(studio_user, studio)

    menu = await _popup(studio_user, ContextMenuCanvasEvent(**_AT))

    assert _offers_new_node(menu) is offered
