"""The Inset skin: a Graph-node card whose body shows its interior's stage.

A real graph editor (``tests/graph_editor/real_editor.py``) opens a graph as if from its file: three
adders in a row, the middle one collapsed into a Group with a fourth, unlinked adder, so the Group's
card has an inlet and an outlet. Inside, the middle adder is on the stage and the fourth is not. The
card draws with the Inset skin in both views, and a test reads it on the page: its title, its pins
and its body (``data-hw-inset``). The interior's own cards are ``test_inset_view.py``'s.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.skins.inset_skin import FAILED_TO_BUILD, NO_INTERIOR, InsetSkin
from haywire.api.workbench import hui
from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _show, _view_on_screen
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _toolbar
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_CARD = "haywire-core:node:GraphNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_INSET = InsetSkin.class_identity.registry_key


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _inset(wrapper: Any) -> None:
    wrapper.node.props.skin = _INSET
    wrapper.node.props.stage_skin = _INSET
    wrapper.node.props.on_stage = True


def grouped(entry: Any, *, staged: bool = True) -> tuple[Any, Any, Any]:
    """Collapse the middle of three linked adders, with a fourth, into a Group drawn by the Inset skin.

    The middle adder is on the Group's stage when ``staged``; the fourth never is. Returns the
    Group's card and the two interior adders.
    """
    first, middle, last, loose = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "result", middle, "value_a")
    assert entry.editor.create_edge(middle, "result", last, "value_a")
    entry.graph.get_node_wrapper(middle).node.props.on_stage = staged
    card_id, reason = entry.editor.collapse_to_group(
        node_ids=[middle, loose],
        card_registry_key=_CARD,
        input_registry_key=_INPUT,
        output_registry_key=_OUTPUT,
    )
    assert reason is None, reason
    card = entry.graph.get_node_wrapper(card_id)
    _inset(card)
    interior = card.node.resolve_definition()
    return card, interior.get_node_wrapper(middle), interior.get_node_wrapper(loose)


async def open_grouped(user: Any, studio: Any, view: str = "patch", **kwargs: Any) -> tuple[OpenGraph, Any]:
    """An editor on the grouped graph showing ``view``; the Group's card is on its canvas."""
    made: list[Any] = []
    opened = await open_graph_editor(
        user, studio, nodes=[_ADD] * 4, prepare=lambda entry: made.extend(grouped(entry, **kwargs))
    )
    card = made[0]
    await _shown_on(user, opened, view, card)
    return opened, card


async def _shown_on(user: Any, opened: OpenGraph, view: str, wrapper: Any) -> None:
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    if view == "stage":
        _show(user, "stage")
        assert await eventually(lambda: _view_on_screen(user) == "stage")
    assert await eventually(lambda: card_of(user, wrapper) is not None), "the canvas has drawn the card"


def card_of(user: Any, wrapper: Any) -> Any:
    """The element holding ``wrapper``'s card on the canvas on screen, if drawn."""
    return next(
        (el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == wrapper.node_id), None
    )


def bodies(card: Any) -> list[Any]:
    return [el for el in card.descendants() if "data-hw-inset" in el.props]


def _outside_body(card: Any) -> list[Any]:
    inside = {id(d) for body in bodies(card) for d in body.descendants()}
    return [el for el in card.descendants() if id(el) not in inside]


def _labels(elements: list[Any]) -> list[str]:
    """The text labels among ``elements``; the title's docs icon is a glyph, not a label."""
    return [el.text for el in elements if isinstance(el, ui.label) and "data-hw-node-docs" not in el.props]


def _pins(elements: list[Any]) -> set[str]:
    return {
        el.props["data-pin-id"]
        for el in elements
        if "data-pin-id" in el.props and "data-pin-ghost" not in el.props
    }


async def _skins_offered(user: Any, wrapper: Any) -> dict[str, list[Any]]:
    """The skins the toolbar's appearance dropdown offers for ``wrapper``, per field name."""
    toolbar = await _toolbar(user, wrapper.node_id)
    (anchor,) = [
        el for el in toolbar.descendants() if isinstance(el, ui.button) and _icon_of(el) == hui.icon.theme
    ]
    offered = {}
    for field in anchor.descendants():
        name = field.props.get("data-field")
        if name in ("skin", "stage_skin"):
            (select,) = [el for el in field.descendants() if isinstance(el, ui.select)]
            offered[name] = list(select.options)
    return offered


async def test_the_inset_is_offered_for_a_group_and_not_for_a_plain_node(studio_user, studio):
    opened, card = await open_grouped(studio_user, studio)
    plain = opened.entry.graph.get_node_wrapper(opened.nodes[0])

    for_group = await _skins_offered(studio_user, card)
    for_plain = await _skins_offered(studio_user, plain)

    assert set(for_group) == set(for_plain) == {"skin", "stage_skin"}
    assert all(_INSET in offered for offered in for_group.values())
    assert not any(_INSET in offered for offered in for_plain.values())


async def test_the_patch_face_is_title_pins_and_body(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio)
    drawn = card_of(studio_user, card)
    outside = _outside_body(drawn)

    assert len(bodies(drawn)) == 1
    assert _labels(outside) == [card.node.props.label or card.node.identity.label]
    pins = {p.id for p in card.node.get_all_ports() if p.has_pin() and not p.is_fold}
    assert pins, "the Group has an interface"
    assert _pins(outside) == pins


async def test_the_stage_face_is_the_body_only(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio, view="stage")
    outside = _outside_body(card_of(studio_user, card))

    assert len(bodies(card_of(studio_user, card))) == 1
    assert _labels(outside) == []
    assert not [el for el in outside if "data-pin-id" in el.props]


async def test_the_body_draws_the_staged_interior(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio)
    (body,) = bodies(card_of(studio_user, card))

    staged = card.node.resolve_definition().node_wrappers
    shown = {el.props.get("data-hw-inset-node") for el in body.descendants()} - {None}
    assert shown == {w.node_id for w in staged.values() if w.node.props.on_stage}
    assert shown


async def test_an_empty_stage_shows_the_placeholder(studio_user, studio):
    _opened, card = await open_grouped(studio_user, studio, staged=False)
    (body,) = bodies(card_of(studio_user, card))

    assert not [el for el in body.descendants() if "data-hw-inset-node" in el.props]
    assert len(_labels(list(body.descendants()))) == 1, "one line says the stage is empty"


async def _drawn_alone(user: Any, studio: Any, make: Any) -> list[str]:
    """Open a graph holding the node ``make(entry)`` returns, drawn by the Inset skin; its body's labels."""
    made: list[Any] = []

    def prepare(entry: Any) -> None:
        wrapper = make(entry)
        assert wrapper is not None
        _inset(wrapper)
        made.append(wrapper)

    opened = await open_graph_editor(user, studio, prepare=prepare)
    await _shown_on(user, opened, "stage", made[0])
    (body,) = bodies(card_of(user, made[0]))
    return _labels(list(body.descendants()))


async def test_a_node_without_an_interior_says_so(studio_user, studio):
    labels = await _drawn_alone(studio_user, studio, lambda entry: entry.graph.create_node_wrapper(_ADD))

    assert labels == [NO_INTERIOR]


async def test_a_group_whose_interior_is_missing_says_so(studio_user, studio):
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY

    def unbound(entry: Any) -> Any:
        return entry.graph.create_node_wrapper(_CARD, node_data={"store": {SUBGRAPH_KEY: "gone"}})

    assert await _drawn_alone(studio_user, studio, unbound) == [NO_INTERIOR]


async def test_a_stand_in_says_its_node_failed_to_build(studio_user, studio):
    def stand_in(entry: Any) -> Any:
        wrapper = entry.graph.create_node_wrapper("haybale-testing:node:NoSuchGroup", position=(0.0, 0.0))
        assert wrapper.is_stand_in
        return wrapper

    assert await _drawn_alone(studio_user, studio, stand_in) == [FAILED_TO_BUILD]


async def test_a_folded_inset_has_no_body(studio_user, studio):
    opened, card = await open_grouped(studio_user, studio)

    card.node.props.collapsed = True
    opened.entry.graph.force_validation()

    assert await eventually(
        lambda: card_of(studio_user, card) is not None and not bodies(card_of(studio_user, card))
    )
