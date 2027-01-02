"""The patch canvas grows and shrinks with its cards, and tells its canvas when it did.

The rule is ``BaseGraph._check_canvas_size``'s docstring: each axis reaches past the
furthest card edge by the larger of the space before the nearest card and the shorter
side of the box around all cards, and is never below the minimum. A batch carries the
new extent in ``ValidationResult.canvas_sizes`` when it changed, and
``trimmed_positions`` centres the cards with that margin on every side. Every expected
size below is worked out from that rule and the positions and card sizes the test sets.

The cards are real nodes, added, moved and removed through the graph; the graph holds
its clock, so a test reads what the next batch reports by draining it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.types import ValidationResult
from haywire.core.node.node_wrapper import NodeWrapper
from tests.conftest import make_node
from tests.core.test_graph.graph_setup import HeldScheduler

_ADD = "haybale-testing:node:AddFloatProbeNode"

_MIN = 4000
"""A characterization: the canvas's minimum extent on each axis, which no document gives."""

W, H = 200, 100
"""Card size of every card unless a test says otherwise."""


@pytest.fixture
def graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph(filestem="G", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def _card(graph: BaseGraph, x: float, y: float, width: int = W, height: int = H) -> NodeWrapper:
    return make_node(graph, _ADD, position=(x, y), props={"width": width, "height": height})


def _extent(graph: BaseGraph) -> tuple[int, int]:
    return graph.canvas_width, graph.canvas_height


def _reported(graph: BaseGraph) -> dict[str, tuple[int, int]]:
    """The canvas sizes the next batch carries; a test's add or move is always in that batch."""
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)
    try:
        graph.force_validation()
    finally:
        graph.unsubscribe_from_validation(seen.append)
    (result,) = seen
    return result.canvas_sizes


# ---------------------------------------------------------------------------
# Growing and shrinking
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestTheExtentFollowsTheCards:
    def test_a_new_graph_has_the_minimum_canvas(self, graph: BaseGraph):
        assert _extent(graph) == (_MIN, _MIN)

    def test_a_card_well_inside_the_minimum_changes_nothing(self, graph: BaseGraph):
        _card(graph, 100, 100)

        assert _extent(graph) == (_MIN, _MIN)
        assert _reported(graph) == {}

    def test_a_card_reaching_past_the_minimum_widens_the_canvas(self, graph: BaseGraph):
        """Its right edge at 2200 plus the 2000 before it."""
        _card(graph, 2000, 100)

        assert _extent(graph) == (4200, _MIN)
        assert _reported(graph) == {"patch": (4200, _MIN)}

    def test_a_card_reaching_past_the_minimum_heightens_the_canvas(self, graph: BaseGraph):
        """Its bottom edge at 2100 plus the 2000 above it."""
        _card(graph, 100, 2000)

        assert _extent(graph) == (_MIN, 4100)

    def test_the_margin_mirrors_the_space_before_the_nearest_card(self, graph: BaseGraph):
        """One card at (9500, 4500): the space before it outgrows the box's shorter side, 100."""
        _card(graph, 9500, 4500)

        assert _extent(graph) == (9700 + 9500, 4600 + 4500)

    def test_the_margin_is_the_shorter_side_of_the_box_when_that_is_larger(self, graph: BaseGraph):
        """Cards from the origin to (6500, 2800): the box's shorter side, 2800, is the margin."""
        _card(graph, 0, 0, width=500, height=300)
        _card(graph, 6000, 2500, width=500, height=300)

        assert _extent(graph) == (6500 + 2800, 2800 + 2800)

    def test_the_furthest_card_edge_on_each_axis_sets_the_extent(self, graph: BaseGraph):
        """The box runs from (100, 100) to (11200, 9600); its shorter side, 9500, is the margin."""
        _card(graph, 100, 100)
        _card(graph, 11000, 3000)
        _card(graph, 5000, 9500)

        assert _extent(graph) == (11200 + 9500, 9600 + 9500)

    def test_a_card_moved_back_in_shrinks_the_canvas(self, graph: BaseGraph):
        card = _card(graph, 10000, 100)
        assert _extent(graph) == (10200 + 10000, _MIN)
        graph.force_validation()

        graph.move_node(card.node_id, 100, 100)

        assert _extent(graph) == (_MIN, _MIN)
        assert _reported(graph) == {"patch": (_MIN, _MIN)}

    def test_removing_the_last_card_returns_to_the_minimum(self, graph: BaseGraph):
        card = _card(graph, 15000, 15000)

        graph.remove_node_wrapper(card)

        assert _extent(graph) == (_MIN, _MIN)

    def test_a_batch_after_an_unchanged_extent_reports_no_resize(self, graph: BaseGraph):
        """The report is taken by the batch that carries it, so the next one starts clear."""
        card = _card(graph, 9000, 100)
        assert _reported(graph) == {"patch": (9200 + 9000, _MIN)}

        graph.move_node(card.node_id, 9000, 200)

        assert _reported(graph) == {}


# ---------------------------------------------------------------------------
# estimate_canvas_size()
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_an_estimated_extent_is_not_reported_as_a_resize(graph: BaseGraph):
    """After a load the extent is set, and the first batch must not tell a canvas it changed.

    Every card is measured as it is added, so what the estimate adds is that no batch
    reports the sizes it set.
    """
    _card(graph, 9500, 4500)

    graph.estimate_canvas_size()

    assert _extent(graph) == (9700 + 9500, 4600 + 4500)
    assert _reported(graph) == {}


# ---------------------------------------------------------------------------
# ValidationResult.has_changes
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_an_empty_result_has_no_changes():
    assert not ValidationResult().has_changes()


@pytest.mark.unit
def test_a_resize_alone_is_a_change():
    """A canvas applies a resize even when no node or edge changed in the batch."""
    assert ValidationResult(canvas_sizes={"patch": (10000, 8000)}).has_changes()


# ---------------------------------------------------------------------------
# trimmed_positions()
# ---------------------------------------------------------------------------


def _apply(graph: BaseGraph, positions: dict[str, dict[str, float]]) -> None:
    for node_id, pos in positions.items():
        graph.move_node(node_id, pos["x"], pos["y"])


@pytest.mark.integration
class TestTrimmedPositions:
    """trimmed_positions() centres the cards with an equal margin and keeps the extent stable."""

    def test_an_empty_graph_has_nothing_to_trim(self, graph: BaseGraph):
        assert graph.trimmed_positions() == {}

    def test_a_large_layout_gets_the_shorter_side_as_margin_on_every_side(self, graph: BaseGraph):
        """A box of 7000 by 5300: a margin of 5300 on each side, so 17600 by 15900 in all."""
        a = _card(graph, 3000, 7000, width=500, height=300)
        _card(graph, 9500, 12000, width=500, height=300)

        positions = graph.trimmed_positions()
        _apply(graph, positions)

        assert positions[a.node_id] == {"x": 5300, "y": 5300}
        assert _extent(graph) == (7000 + 2 * 5300, 5300 + 2 * 5300)

    def test_a_small_layout_is_centred_on_the_minimum_canvas(self, graph: BaseGraph):
        a = _card(graph, 9000, 9000)

        positions = graph.trimmed_positions()
        _apply(graph, positions)

        assert positions[a.node_id] == {"x": (_MIN - W) / 2, "y": (_MIN - H) / 2}
        assert _extent(graph) == (_MIN, _MIN)

    def test_the_cards_keep_their_relative_layout(self, graph: BaseGraph):
        a = _card(graph, 5000, 6000)
        b = _card(graph, 5300, 6450)

        positions = graph.trimmed_positions()

        assert positions[b.node_id]["x"] - positions[a.node_id]["x"] == 300
        assert positions[b.node_id]["y"] - positions[a.node_id]["y"] == 450

    def test_a_trimmed_layout_returns_nothing_to_move(self, graph: BaseGraph):
        _card(graph, 3000, 7000, width=500, height=300)
        _card(graph, 9500, 12000, width=500, height=300)
        _apply(graph, graph.trimmed_positions())

        assert graph.trimmed_positions() == {}
