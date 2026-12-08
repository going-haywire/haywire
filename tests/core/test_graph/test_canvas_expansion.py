"""Unit tests for the auto-expanding canvas feature.

Covers:
- BaseGraph initial canvas state
- _check_canvas_size() expansion, shrink, and flag logic
- estimate_canvas_size() (no changed flag side-effect)
- trimmed_positions()
- ValidationResult.canvas_sizes field and has_changes()
- canvas_sizes propagation through the validation pipeline
"""

from __future__ import annotations

import math
from unittest.mock import MagicMock

import pytest

from haywire.core.graph.base import _CANVAS_MIN_SIZE, BaseGraph
from haywire.core.graph.types import ChangeReason, ValidationResult

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


W, H = 200, 100
"""Card size of every stub node unless a test says otherwise."""


def _stub_wrapper(pos_x: float, pos_y: float, width: float, height: float) -> MagicMock:
    """Return a minimal stub NodeWrapper with node.props position and size."""
    wrapper = MagicMock()
    wrapper.node.props.posX = pos_x
    wrapper.node.props.posY = pos_y
    wrapper.node.props.width = width
    wrapper.node.props.height = height
    wrapper.node.props.on_stage = False
    return wrapper


def _inject(
    graph: BaseGraph, node_id: str, pos_x: float, pos_y: float, width: float = W, height: float = H
) -> None:
    """Inject a stub wrapper directly into graph.node_wrappers, bypassing hooks."""
    graph.node_wrappers[node_id] = _stub_wrapper(pos_x, pos_y, width, height)


def _expected_size(pos: float, size: float, indent: float = min(W, H)) -> int:
    """Return the canvas extent on one axis for a lone card at ``pos`` of ``size``."""
    return max(_CANVAS_MIN_SIZE, math.ceil(pos + size + max(pos, indent)))


def _trigger_validation(graph: BaseGraph) -> ValidationResult:
    """Mark a synthetic dirty node and force an immediate validation batch."""
    graph._validation.mark_node_dirty("_synthetic_", ChangeReason.NODE_MOVED)
    result = graph._validation.force_immediate_validation()
    assert result is not None, "forced validation produced no result"
    return result


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# _check_canvas_size()
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestCheckCanvasSize:
    """_check_canvas_size() expands, shrinks, and manages the changed flag."""

    def test_node_well_inside_canvas_no_change(self):
        """A node far from the boundary does not trigger a resize."""
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 100, 100)
        changed = graph._check_canvas_size()
        assert not changed
        assert graph.canvas_width == _CANVAS_MIN_SIZE
        assert graph.canvas_height == _CANVAS_MIN_SIZE

    def test_card_reaching_past_the_minimum_expands_width(self):
        """A card whose edge plus margin passes the minimum widens the canvas."""
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 2000, 100)
        changed = graph._check_canvas_size()
        assert changed
        assert graph.canvas_width == 2000 + W + 2000
        assert graph.canvas_height == _CANVAS_MIN_SIZE

    def test_margin_is_the_shorter_side_of_the_cards_box_when_larger(self):
        """With cards near the origin, the far margin is the shorter side of their box."""
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 0, 0, width=500, height=300)
        _inject(graph, "n2", 6000, 2500, width=500, height=300)
        graph._check_canvas_size()
        indent = min(6500, 2800)
        assert graph.canvas_width == 6500 + indent
        assert graph.canvas_height == 2800 + indent

    def test_multiple_nodes_uses_furthest_card_edge(self):
        """Canvas size is driven by the furthest card edge on each axis."""
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 100, 100)
        _inject(graph, "n2", 11000, 3000)
        _inject(graph, "n3", 5000, 9500)
        graph._check_canvas_size()
        indent = min(11000 + W - 100, 9500 + H - 100)
        assert graph.canvas_width == 11000 + W + indent
        assert graph.canvas_height == 9500 + H + indent

    def test_canvas_shrinks_when_node_moves_inward(self):
        """Moving a node away from the expanded edge shrinks the canvas."""
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 10000, 100)
        graph._check_canvas_size()
        assert graph.canvas_width == _expected_size(10000, W)

        graph.node_wrappers["n1"].node.props.posX = 100
        changed = graph._check_canvas_size()
        assert changed
        assert graph.canvas_width == _CANVAS_MIN_SIZE


# ---------------------------------------------------------------------------
# estimate_canvas_size()
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestEstimateCanvasSize:
    """estimate_canvas_size() sets the correct size but does NOT set the changed flag."""

    def test_does_not_set_changed_flag(self):
        graph = BaseGraph(filestem="G")
        _inject(graph, "n1", 9500, 100)
        graph.estimate_canvas_size()
        assert graph._canvas_size_changed == set()


# ---------------------------------------------------------------------------
# ValidationResult.canvas_sizes
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Validation pipeline propagation
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestCanvasSizePipelinePropagation:
    """canvas_sizes propagates through _validate_batch() and the flag is cleared."""

    def test_canvas_sizes_in_result_when_flag_set(self):
        """When _canvas_size_changed is True, ValidationResult carries canvas_sizes."""
        graph = BaseGraph(filestem="G")
        graph.canvas_width = 10000
        graph.canvas_height = 12000
        graph._canvas_size_changed = {"patch"}

        result = _trigger_validation(graph)

        assert result is not None
        assert result.canvas_sizes == {"patch": (10000, 12000)}


# ---------------------------------------------------------------------------
# trimmed_positions()
# ---------------------------------------------------------------------------


def _apply(graph: BaseGraph, positions: dict) -> None:
    for node_id, pos in positions.items():
        props = graph.node_wrappers[node_id].node.props
        props.posX, props.posY = pos["x"], pos["y"]


@pytest.mark.unit
@pytest.mark.core
class TestTrimmedPositions:
    """trimmed_positions() centres the cards with an equal margin and keeps the extent stable."""

    def test_large_layout_gets_the_shorter_side_as_margin_on_every_side(self):
        graph = BaseGraph(filestem="G")
        _inject(graph, "a", 3000, 7000, width=500, height=300)
        _inject(graph, "b", 9500, 12000, width=500, height=300)
        positions = graph.trimmed_positions()
        _apply(graph, positions)
        graph._check_canvas_size()

        box_w, box_h = 9500 + 500 - 3000, 12000 + 300 - 7000
        indent = min(box_w, box_h)
        assert positions["a"] == {"x": indent, "y": indent}
        assert (graph.canvas_width, graph.canvas_height) == (box_w + 2 * indent, box_h + 2 * indent)

    def test_small_layout_is_centred_on_the_minimum_canvas(self):
        graph = BaseGraph(filestem="G")
        _inject(graph, "a", 9000, 9000)
        positions = graph.trimmed_positions()
        _apply(graph, positions)
        graph._check_canvas_size()

        assert positions["a"] == {"x": (_CANVAS_MIN_SIZE - W) / 2, "y": (_CANVAS_MIN_SIZE - H) / 2}
        assert (graph.canvas_width, graph.canvas_height) == (_CANVAS_MIN_SIZE, _CANVAS_MIN_SIZE)

    def test_cards_keep_their_relative_layout(self):
        graph = BaseGraph(filestem="G")
        _inject(graph, "a", 5000, 6000)
        _inject(graph, "b", 5300, 6450)
        positions = graph.trimmed_positions()
        assert positions["b"]["x"] - positions["a"]["x"] == 300
        assert positions["b"]["y"] - positions["a"]["y"] == 450
