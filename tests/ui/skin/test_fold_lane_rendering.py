"""A fold's children are drawn in their own lane, whatever direction they have.

A fold is minted as a config (``FOLD.as_config``), and takes the direction of the ports inside
it, so that it renders in their lane (``fold()``'s docstring). The stacked skin draws the
outlet, config and inlet lanes in turn, a fold in its lane. A fold that kept its config type
was visited only in the config lane, where its inlets were filtered out and never drawn; a
config-only fold worked by coincidence. A fold header has no pin, so it indents like a config
row: by the clamped gutter plus gap, never left of the card padding (``NodeSkin``'s
``_config_indent`` docstring).

``FoldProbeNode`` (its docstring) has an inlet fold (``Inputs``: ``a``, ``b``), a config fold
(``Solver``: ``substeps``) and a closed one (``Advanced``). Its default card is drawn as the
canvas draws it (``on_card.py``), at detail ``PINS_ALL``: freshly added unlinked pins are
hidden below it by the detail class alone, which is not what this file checks.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_testing.nodes.testbed.fold_probe import FoldProbeNode
from haywire.core.types import NodeDetail
from tests.conftest import make_node

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def card(cards: Any, graph: Any) -> Any:
    wrapper = make_node(graph, FoldProbeNode.class_identity.registry_key)
    wrapper.node.props.detail = NodeDetail.PINS_ALL.value
    return await cards.draw(wrapper)


async def test_an_inlet_folds_children_draw_their_pins(card):
    assert {"a", "b"} <= set(card.pin_ids()), "the inlets inside the 'Inputs' fold have no pin"
    assert "Inputs" in card.labels(), "the fold header itself must still render"


async def test_a_config_folds_children_still_draw(card):
    """The config-only fold path, which worked before the fix, must not regress."""
    assert "Solver" in card.labels(), "the fold header itself must still render"
    assert card.widget("substeps") is not None, "the fold's config child ('substeps') must render"


async def test_a_fold_header_sits_at_or_past_the_card_padding(card):
    """Measured against the content gap alone (negative, to overlap the pin gutter), a header
    would be pulled left of the card padding.
    """
    rows = {}
    for header in card.with_prop("data-hw-fold-id"):
        assert header.parent_slot is not None
        rows[str(header.props["data-hw-fold-id"])] = header.parent_slot.parent

    assert rows.keys() == {"solver", "inputs", "advanced"}
    for fold_id, row in rows.items():
        assert int(row.style["padding-left"].removesuffix("px")) >= 0, f"{fold_id} sits left of the padding"
