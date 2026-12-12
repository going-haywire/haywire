"""A card draws with the skin of its view: ``props.skin`` in the patch, ``props.stage_skin`` on a stage.

A real graph editor (``tests/graph_editor/real_editor.py``) holds one node on the stage, drawn by a
card on the patch canvas and one on the stage canvas. A test reads each card on the page: the pins
it draws, the split skin's own class (``split-node-card``), the detail it is stamped with.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.skins.split_skin import SplitNodeSkin
from tests.graph_editor.real_editor import OpenGraph, canvases_of, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _on_stage, _show, _view, _view_on_screen
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any) -> OpenGraph:
    """One node on the stage; both views shown once, so each canvas holds its card."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD], prepare=_on_stage(0))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    _show(user, "stage")
    assert await eventually(lambda: _view_on_screen(user) == "stage")
    assert await eventually(lambda: set(_cards(user, opened)) == {"patch", "stage"})
    return opened


def _cards(user: Any, opened: OpenGraph) -> dict[str, Any]:
    """The element holding the node's card on each canvas that has drawn one, by view."""
    node = opened.nodes[0]
    found = {}
    for canvas in canvases_of(user, opened):
        card = next((el for el in canvas.descendants() if el.props.get("data-node-id") == node), None)
        if card is not None:
            found[_view(canvas)] = card
    return found


def _pins(card: Any) -> set[str]:
    return {el.props["data-pin-id"] for el in card.descendants() if "data-pin-id" in el.props}


def _split(card: Any) -> bool:
    return any("split-node-card" in el.classes for el in card.descendants())


def _props(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props


def _data_pins(opened: OpenGraph) -> set[str]:
    node = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node
    return {p.id for p in node.ports.values() if p.has_pin()}


async def test_both_cards_start_on_the_default_skin_and_the_stage_card_draws_no_pins(studio_user, studio):
    opened = await _opened(studio_user, studio)
    cards = _cards(studio_user, opened)

    assert not _split(cards["patch"])
    assert not _split(cards["stage"])
    assert _data_pins(opened) <= _pins(cards["patch"])
    assert not _data_pins(opened) & _pins(cards["stage"])


async def test_a_stage_skin_redraws_the_stage_card_only(studio_user, studio):
    opened = await _opened(studio_user, studio)
    patch_pins = _pins(_cards(studio_user, opened)["patch"])

    assert opened.entry.editor.set_property(
        opened.nodes[0], "stage_skin", SplitNodeSkin.class_identity.registry_key
    )
    opened.entry.graph.force_validation()

    cards = _cards(studio_user, opened)
    assert _split(cards["stage"])
    assert not _split(cards["patch"])
    assert _pins(cards["patch"]) == patch_pins
    assert not _data_pins(opened) & _pins(cards["stage"])


async def test_a_default_skin_ignores_the_detail_on_the_stage_only(studio_user, studio):
    opened = await _opened(studio_user, studio)

    _props(opened).detail = "pins"

    cards = _cards(studio_user, opened)
    assert cards["patch"].props["data-node-props-detail"] == "pins"
    assert cards["stage"].props["data-node-props-detail"] == "full"


async def test_an_untouched_graph_saves_no_stage_skin_keys(studio_user, studio):
    opened = await _opened(studio_user, studio)

    wrapper = opened.entry.graph.get_node_wrapper(opened.nodes[0])
    assert "stage_skin" not in wrapper.serialize()["node_data"]["props"]["values"]
    assert "default_stage_skin" not in opened.entry.graph.to_dict()["props"]["values"]
