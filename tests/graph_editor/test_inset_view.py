"""The Inset skin's body: a Group's staged nodes, each drawn by its own card at its stage position.

A real graph editor (``tests/graph_editor/real_editor.py``) opens the Group of ``test_inset_skin.py``:
its card drawn by the Inset skin, one interior adder on the Group's stage and one off it. A test reads
the interior cards in the card's body on the page (``data-hw-inset-node``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.ui.skin.factory import SkinFactory
from tests.graph_editor.test_inset_skin import bodies, card_of, open_grouped

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _interior_cards(user: Any, card: Any) -> dict[str, Any]:
    """The interior cards in ``card``'s body, by node id."""
    (body,) = bodies(card_of(user, card))
    return {
        el.props["data-hw-inset-node"]: el for el in body.descendants() if "data-hw-inset-node" in el.props
    }


def _interior(card: Any) -> list[Any]:
    """The Group's adders: the one on its stage, then the one off it."""
    adders = [w for w in card.node.resolve_definition().node_wrappers.values() if w.registry_key == _ADD]
    return sorted(adders, key=lambda w: not w.node.props.on_stage)


async def test_only_the_staged_interior_nodes_get_a_card(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio)
    staged, _hidden = _interior(card)

    assert set(_interior_cards(studio_user, card)) == {staged.node_id}


async def test_an_interior_card_sits_at_its_stage_position(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio)
    staged, _hidden = _interior(card)
    x, y = staged.node.props.stage_x, staged.node.props.stage_y

    shown = _interior_cards(studio_user, card)[staged.node_id]

    assert (shown.style["left"], shown.style["top"]) == (f"{x}px", f"{y}px")


async def test_an_interior_card_is_not_a_node_of_the_canvas(studio_user, studio):
    """The canvas takes a card holding ``data-node-id`` for one of its own nodes, to drag and select.

    The pins inside carry their node's id as every pin does; the canvas hides them in an inset body.
    """
    _opened, card = await open_grouped(studio_user, studio)

    (shown,) = _interior_cards(studio_user, card).values()

    assert shown.props["data-hw-inset-node"]
    assert "data-node-id" not in shown.props


async def test_a_redraw_of_the_card_releases_its_old_interior_cards(studio_user, studio, library_system):
    """A card the redraw dropped would still answer every skin reload of its node, drawing into a page gone.

    The skin factory keeps no public count of the cards that listen for a node; its index is read.
    """
    opened, card = await open_grouped(studio_user, studio)
    staged, _hidden = _interior(card)
    listening = library_system.injector.get(SkinFactory)._nodeid_to_factory_subscriber
    assert len(listening[staged.node_id]) == 1

    opened.entry.graph.request_node_redraw(card.node_id)
    opened.entry.graph.force_validation()

    assert len(listening[staged.node_id]) == 1, "the new interior card listens, the old one does not"
