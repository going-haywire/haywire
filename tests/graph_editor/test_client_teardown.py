"""A canvas tears its cards down when the page is discarded, not on every websocket drop.

NiceGUI runs a client's disconnect handlers on every drop, also one the browser reconnects from (the
page and its DOM stay). A card or widget that tore itself down there would stay on screen deaf to
every later change. A real graph editor (``tests/graph_editor/real_editor.py``) draws the cards on a
NiceGUI page; a drop runs the page client's disconnect handlers, as ``Client.handle_disconnect``
does, and a discard deletes the client.

A card listens for reloads of its node's skin through the skin factory, which keeps no public count
of its listeners: two tests read its index.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.skin.factory import SkinFactory
from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor, open_graph_tabs
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any) -> OpenGraph:
    """One adder, its card on the canvas."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD])
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    assert await eventually(lambda: _card(user, opened.nodes[0]) is not None), (
        "the canvas has drawn the card"
    )
    return opened


def _card(user: Any, node: str) -> Any:
    return next((el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == node), None)


def _handlers(user: Any) -> int:
    client = user.client
    return len(client.disconnect_handlers) + len(client.delete_handlers)


def _drop(user: Any) -> None:
    """Run the client's disconnect handlers, as ``Client.handle_disconnect`` does on a websocket drop."""
    client = user.client
    for handler in list(client.disconnect_handlers):
        client.safe_invoke(handler)


def _listening(library_system: Any, node: str) -> int:
    """How many cards listen for reloads of ``node``'s skin."""
    return len(library_system.injector.get(SkinFactory)._nodeid_to_factory_subscriber.get(node, ()))


async def test_a_card_registers_no_client_handler(studio_user, studio):
    """Neither the card nor its widgets: a widget anchors its cleanup to its own element."""
    opened = await _opened(studio_user, studio)
    before = _handlers(studio_user)

    added = opened.entry.editor.create_wrapper(_ADD, position=(300.0, 10.0))
    opened.entry.graph.force_validation()

    assert await eventually(lambda: _card(studio_user, added.node_id) is not None)
    assert [el for el in _card(studio_user, added.node_id).descendants() if isinstance(el, NumberDrag)], (
        "the card has widgets to check"
    )
    assert _handlers(studio_user) == before


async def test_remounting_the_canvas_adds_no_handler_to_the_page(studio_user, studio):
    """A handler a torn-down canvas left on the page held it, and its graph, until the page went (#608).

    The graph is a tab of a real edit slot, whose redraw remounts the editor's canvas.
    """
    (opened,) = (await open_graph_tabs(studio_user, studio, [[_ADD]])).graphs
    canvas = canvas_of(studio_user)
    before = _handlers(studio_user)

    for _ in range(3):
        with studio_user:
            opened.wrapper.redraw()

    assert canvas_of(studio_user) is not canvas, "the redraw mounted a new canvas"
    assert _handlers(studio_user) == before


async def test_a_card_field_follows_its_port_after_a_drop(studio_user, studio):
    opened = await _opened(studio_user, studio)
    port = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.ports["value_a"]

    _drop(studio_user)
    port.set_value(7.0)

    fields = [el for el in _card(studio_user, opened.nodes[0]).descendants() if isinstance(el, NumberDrag)]
    assert await eventually(lambda: any(field.value == 7.0 for field in fields))


async def test_a_card_keeps_listening_for_its_skin_after_a_drop(studio_user, studio, library_system):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    listening = _listening(library_system, node)
    assert listening

    _drop(studio_user)

    assert _listening(library_system, node) == listening


async def test_discarding_the_page_tears_the_cards_down(studio_user, studio, library_system):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    assert _listening(library_system, node)

    studio_user.client.delete()

    assert _listening(library_system, node) == 0
