"""A stage view draws a node's patch card with only its on-stage pins, and a row only for a shown widget.

The expected behaviour is ADR 0054's skin contract (*the stage view*), as amended by ADR 0056:

- a stage canvas draws the node with its normal card, the same classes and title, its ghost pins
  kept; the skin it draws with is the node's stage skin (ADR 0056);
- a row only for a port that shows a widget; a port without one draws no label and no row, and an
  on-stage pin without a widget (an annotation swinglet) draws its pin alone;
- ``render_pin`` draws only the pins of on-stage wires (``WireType.on_stage``) there; a pin of one
  is marked ``data-pin-on-stage`` in the patch too, the mark the stage canvas starts an edge drag
  from;
- collapse is forced off, and the default skins ignore layout direction and detail on stage;
- folds work on stage: the header draws under the widget rule, the open or closed state hides the
  children, and the split skin's config band honours it and draws no empty band;
- ``SkinFactory`` forwards ``on_stage`` to the error-skin fallback, and a skin whose ``render``
  takes no ``on_stage`` breaks loudly: it draws the error card.

Each card is drawn on a page as a canvas draws it, through the studio's ``SkinFactory`` and a
``UINode`` of the patch or the stage channel (``on_card.py``). A test reads what the browser gets.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.barn.builtin.types import ADD, ANNOTATION, EXEC, FLOAT
from haywire.barn.builtin.widget_keys import NUMBER_WIDGET
from haywire.core.types import NodeDetail
from haywire.core.types.enums import LayoutDirection, ShowWidgetStrategy
from tests.conftest import make_edge, make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, Card

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD_PROBE = "haybale-testing:node:AddFloatProbeNode"


def _stacked() -> str:
    from haybale_graph_editor.skins.stacked_skin import StackedNodeSkin

    return StackedNodeSkin.class_identity.registry_key


def _split() -> str:
    from haybale_graph_editor.skins.split_skin import SplitNodeSkin

    return SplitNodeSkin.class_identity.registry_key


def _probe(graph: Any, skin: str | None = None) -> Any:
    """A node with an inlet showing a widget (``x``), a control inlet (``flow``) and an annotation swinglet.

    ``x``'s widget is a number, so it shows on stage; ``flow`` shows none; ``note`` is the only
    port of an on-stage wire. ``skin`` is the node's skin in both views.
    """
    from haybale_testing.nodes.testbed.display_probe import DisplayProbeNode

    wrapper = make_node(graph, DisplayProbeNode.class_identity.registry_key, position=(0, 0))
    wrapper.node.add(FLOAT.as_inlet("x", default=1.0, widget_key=NUMBER_WIDGET))
    wrapper.node.add(EXEC.as_inlet("flow"))
    wrapper.node.add(ANNOTATION.as_swinglet("note"))
    if skin is not None:
        wrapper.node.props.skin = skin
        wrapper.node.props.stage_skin = skin
    return wrapper


def _port_rows(card: Card) -> set[str]:
    """The labels of the node's port rows the card draws (not the title, not a fold header)."""
    port_labels = {p.label for p in card.wrapper.node.ports.values() if not p.is_fold}
    return {text for text in card.labels() if text in port_labels}


# =============================================================================
# The stage card is the patch card
# =============================================================================


async def test_the_stage_card_has_the_patch_cards_classes_style_and_title(cards, graph):
    wrapper = _probe(graph, _stacked())

    patch, stage = await cards.draw_views(wrapper)

    assert set(stage.frame().classes) == set(patch.frame().classes)
    assert stage.frame().style == patch.frame().style
    assert wrapper.node.display_label in stage.labels()


async def test_a_stage_view_draws_with_the_nodes_stage_skin(cards, graph):
    """ADR 0056: the view picks the skin; here the title skin, which draws the title alone."""
    from haybale_testing.skins.title_skin import TitleSkin

    wrapper = _probe(graph, _stacked())
    wrapper.node.props.stage_skin = TitleSkin.class_identity.registry_key

    patch, stage = await cards.draw_views(wrapper)

    assert stage.labels() == [wrapper.node.display_label]
    assert wrapper.node.ports["x"].label in _port_rows(patch)


async def test_the_stage_card_keeps_the_ghost_pins(cards, graph):
    patch, stage = await cards.draw_views(_probe(graph, _stacked()))

    assert stage.ghosts()
    assert len(stage.ghosts()) == len(patch.ghosts())


# =============================================================================
# Rows and pins
# =============================================================================


async def test_on_stage_only_a_port_showing_a_widget_draws_a_row(cards, graph):
    wrapper = _probe(graph, _stacked())
    ports = wrapper.node.ports

    patch, stage = await cards.draw_views(wrapper)

    assert ports["x"].label in _port_rows(stage)
    assert {ports["flow"].label, ports["note"].label}.isdisjoint(_port_rows(stage))
    assert {ports["x"].label, ports["flow"].label, ports["note"].label} <= _port_rows(patch)


async def test_on_stage_only_the_pins_of_on_stage_wires_are_drawn(cards, graph):
    patch, stage = await cards.draw_views(_probe(graph, _stacked()))

    assert stage.pin_ids() == ["note"]
    assert {"x", "flow", "note"} <= set(patch.pin_ids())


async def test_the_stage_card_draws_the_widget_of_a_port_without_a_pin_there(cards, graph):
    _patch, stage = await cards.draw_views(_probe(graph, _stacked()))

    assert stage.widget("x") is not None


async def test_a_pin_of_an_on_stage_wire_is_marked_in_the_patch(cards, graph):
    """The stage canvas starts an edge drag only from a marked pin (canvas.vue's ``pinOnStage``)."""
    patch = await cards.draw(_probe(graph, _stacked()))

    marked = {str(el.props["data-pin-id"]) for el in patch.pins() if "data-pin-on-stage" in el.props}

    assert marked == {"note"}


@pytest.mark.parametrize("direction", [LayoutDirection.LEFT_TO_RIGHT, LayoutDirection.TOP_TO_BOTTOM])
async def test_the_patch_card_draws_every_pin_in_either_flow(cards, graph, direction):
    """One case per pin path of the stacked skin: a row per port, or a strip per side."""
    graph.props.layout_direction = direction.value

    patch = await cards.draw(_probe(graph, _stacked()))

    assert {"x", "flow", "note"} <= set(patch.pin_ids())
    assert {el.props["data-hw-layout"] for el in patch.pins()} == {direction.value}


@pytest.mark.parametrize("direction", [LayoutDirection.TOP_TO_BOTTOM, LayoutDirection.BOTTOM_TO_TOP])
async def test_on_stage_a_vertical_node_reads_left_to_right(cards, graph, direction):
    graph.props.layout_direction = direction.value

    _patch, stage = await cards.draw_views(_probe(graph, _stacked()))

    assert stage.pin_ids() == ["note"]
    assert {el.props["data-hw-layout"] for el in stage.pins()} == {LayoutDirection.LEFT_TO_RIGHT.value}
    assert stage.ghosts()


async def test_a_node_collapsed_in_the_patch_draws_expanded_on_stage(cards, graph):
    expanded = _probe(graph, _stacked())
    folded = _probe(graph, _stacked())
    folded.node.props.collapsed = True

    expanded_patch, expanded_stage = await cards.draw_views(expanded)
    folded_patch, folded_stage = await cards.draw_views(folded)

    assert len(folded_patch.labels()) < len(expanded_patch.labels())
    assert folded.node.ports["x"].label in _port_rows(folded_stage)
    assert _port_rows(folded_stage) == _port_rows(expanded_stage)


# =============================================================================
# Reroutes and annotations: the on-stage wire
# =============================================================================


def _reroute(graph: Any, library_system: Any, edge: Any) -> Any:
    """Split ``edge`` with a reroute while a stage canvas is active, as the stage's edge menu does."""
    from haywire.core.graph.editor import Editor
    from haywire.core.node.layout import STAGE

    factory = library_system.get_node_factory()
    reroute_cls = factory.get_reroute_node()
    assert reroute_cls is not None
    reroute_id = Editor(graph, factory).split_edge_with_reroute(
        edge.edge_id, (150.0, 40.0), registry_key=reroute_cls.class_identity.registry_key, channel=STAGE
    )
    assert reroute_id is not None
    return graph.get_node_wrapper(reroute_id)


async def test_a_reroute_on_an_annotation_wire_draws_both_pins_on_stage(cards, graph, library_system):
    from haywire.barn.builtin.nodes.annotation import AnnotationNode

    key = AnnotationNode.class_identity.registry_key
    a = make_node(graph, key, position=(0, 0))
    b = make_node(graph, key, position=(400, 0))
    reroute = _reroute(graph, library_system, make_edge(graph, a.node_id, "bottom_0", b.node_id, "top_0"))
    assert reroute.node.props.on_stage is True

    stage = await cards.draw(reroute, stage=True)

    assert sorted(stage.pin_ids()) == sorted(reroute.node.ports)
    assert len(stage.pin_ids()) == 2


async def test_a_reroute_on_a_data_wire_draws_no_pins_on_stage(cards, graph, library_system):
    source = make_node(graph, _ADD_PROBE, position=(0, 0))
    sink = make_node(graph, _ADD_PROBE, position=(300, 0))
    reroute = _reroute(
        graph, library_system, make_edge(graph, source.node_id, "result", sink.node_id, "value_a")
    )

    patch, stage = await cards.draw_views(reroute)

    assert stage.pin_ids() == []
    assert len(patch.pin_ids()) == 2


async def test_an_annotation_on_stage_draws_its_text_and_slots_but_no_control_pin(cards, graph):
    from haywire.barn.builtin.nodes.annotation import AnnotationNode
    from haywire.barn.builtin.widgets.annotation_text_widget import AnnotationTextWidget

    key = AnnotationNode.class_identity.registry_key
    a = make_node(graph, key, position=(0, 0))
    b = make_node(graph, key, position=(400, 0))
    make_edge(graph, a.node_id, "bottom_0", b.node_id, "top_0")
    make_edge(graph, a.node_id, "done", b.node_id, "exec")
    assert a.node.ports["done"].is_linked()
    slots = {p.id for p in a.node.ports.values() if p.type_cls is not None and issubclass(p.type_cls, ADD)}
    assert slots

    patch, stage = await cards.draw_views(a)

    assert [type(w) for w in stage.widgets().values()] == [AnnotationTextWidget]
    assert {"exec", "done"}.isdisjoint(stage.pin_ids())
    assert "bottom_0" in stage.pin_ids()
    assert {p for p in slots if a.node.ports[p].has_pin()} <= set(stage.pin_ids())
    assert "done" in patch.pin_ids()


# =============================================================================
# The error fallback, and a skin that takes no on_stage
# =============================================================================


_RAISING = (
    SKIN_PRELUDE
    + """
@skin(label="Raising")
class RaisingSkin(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        raise RuntimeError("this skin is broken")
"""
)

_OLD = (
    SKIN_PRELUDE
    + """
@skin(label="Old")
class OldSkin(BaseSkin):
    def render(self, main_card, wrapper):
        main_card.classes("node-card")
"""
)


async def test_the_error_card_on_stage_draws_only_the_on_stage_pins(cards, graph, skin_library):
    """The fallback is drawn for the same view: SkinFactory forwards ``on_stage`` to the error skin."""
    library = skin_library({"raising": _RAISING})
    wrapper = _probe(graph, library.key("raising", "RaisingSkin"))

    patch, stage = await cards.draw_views(wrapper)

    assert "error-node-card" in stage.frame().classes
    assert "error-node-card" in patch.frame().classes
    assert stage.pin_ids() == ["note"]
    assert {"x", "flow", "note"} <= set(patch.pin_ids())


async def test_a_skin_whose_render_takes_no_on_stage_draws_the_error_card(cards, graph, skin_library):
    library = skin_library({"old": _OLD})
    wrapper = _probe(graph, library.key("old", "OldSkin"))

    patch = await cards.draw(wrapper)

    assert "error-node-card" in patch.frame().classes


# =============================================================================
# Folds on stage
# =============================================================================


def _with_fold(graph: Any, *, open_: bool, skin: str) -> Any:
    """The probe with a fold ``Adv`` (port ``adv``), open or closed, holding a config ``eps``."""
    wrapper = _probe(graph, skin)
    with wrapper.node.fold("Adv", default=open_):
        wrapper.node.add(FLOAT.as_config("eps", label="Epsilon", default=1.0, widget_key=NUMBER_WIDGET))
    return wrapper


def _fold_headers(card: Card) -> list[str]:
    """The open state of each fold header the card draws: ``"true"`` or ``"false"``."""
    return [str(el.props["data-hw-fold-open"]) for el in card.with_prop("data-hw-fold-open")]


@pytest.mark.parametrize("open_", [True, False])
async def test_on_stage_a_fold_draws_its_header_and_its_state_shows_or_hides_its_children(
    cards, graph, open_
):
    wrapper = _with_fold(graph, open_=open_, skin=_stacked())

    patch, stage = await cards.draw_views(wrapper)

    assert _fold_headers(stage) == _fold_headers(patch) == ["true" if open_ else "false"]
    assert ("Epsilon" in stage.labels()) is open_
    assert ("Epsilon" in patch.labels()) is open_


@pytest.mark.parametrize("open_", [True, False])
async def test_a_fold_whose_widget_is_hidden_draws_no_header_on_stage_and_keeps_its_state(
    cards, graph, open_
):
    wrapper = _with_fold(graph, open_=open_, skin=_stacked())
    wrapper.node.ports["adv"].set_show_widget(ShowWidgetStrategy.NEVER)

    patch, stage = await cards.draw_views(wrapper)

    assert _fold_headers(stage) == []
    assert ("Epsilon" in stage.labels()) is open_
    assert len(_fold_headers(patch)) == 1


@pytest.mark.parametrize("open_", [True, False])
async def test_the_split_skins_config_band_follows_the_fold_on_stage(cards, graph, open_):
    wrapper = _with_fold(graph, open_=open_, skin=_split())

    _patch, stage = await cards.draw_views(wrapper)

    assert ("Epsilon" in stage.labels()) is open_


async def test_the_split_skin_draws_no_empty_config_band_on_stage(cards, graph):
    """A config that shows no widget leaves the stage card as if the node had none."""
    bare = _probe(graph, _split())
    bare.node.add(FLOAT.as_config("bare", label="Bare", default=1.0, show_widget=ShowWidgetStrategy.NEVER))
    plain = _probe(graph, _split())

    bare_patch, bare_stage = await cards.draw_views(bare)
    plain_patch, plain_stage = await cards.draw_views(plain)

    assert len(bare_stage.with_class("hw-detail-label")) == len(plain_stage.with_class("hw-detail-label"))
    assert len(bare_patch.with_class("hw-detail-label")) > len(plain_patch.with_class("hw-detail-label"))


# =============================================================================
# Detail
# =============================================================================


@pytest.mark.parametrize("skin", [_stacked, _split], ids=["stacked", "split"])
async def test_a_default_skin_follows_detail_in_the_patch_only(cards, graph, skin):
    """The canvas thins a card by its container's ``data-node-props-detail``."""
    wrapper = _probe(graph, skin())
    wrapper.node.props.detail = NodeDetail.PINS.value

    patch, stage = await cards.draw_views(wrapper)

    assert patch.container.props["data-node-props-detail"] == NodeDetail.PINS.value
    assert stage.container.props["data-node-props-detail"] == NodeDetail.FULL.value


async def test_a_skin_follows_detail_in_both_views_by_default(cards, graph):
    """``BaseSkin.honours_detail``'s default, here the annotation skin's, which keeps it."""
    from haywire.barn.builtin.nodes.annotation import AnnotationNode
    from haywire.barn.builtin.skins.annotation_skin import AnnotationSkin

    wrapper = make_node(graph, AnnotationNode.class_identity.registry_key)
    wrapper.node.props.skin = wrapper.node.props.stage_skin = AnnotationSkin.class_identity.registry_key
    wrapper.node.props.detail = NodeDetail.PINS.value

    patch, stage = await cards.draw_views(wrapper)

    assert patch.container.props["data-node-props-detail"] == NodeDetail.PINS.value
    assert stage.container.props["data-node-props-detail"] == NodeDetail.PINS.value
