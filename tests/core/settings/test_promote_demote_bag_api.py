"""Settings.promote()/demote() — bag-level convenience API over the module-level
promote_setting/demote_setting functions in haywire.core.node.promotion.

General-purpose across all three directions (INLET/OUTLET/CONFIG); intended
primarily for a node's post_init() call sites, e.g.:

    def post_init(self):
        self.my_bag.promote("my_choice_field", PortType.CONFIG)
"""

from __future__ import annotations

import pytest

from haywire.core.types.enums import PortType

pytestmark = pytest.mark.integration


def test_removing_a_promoted_pin_through_the_action_is_undoable(make_node_with_setting):
    from unittest.mock import MagicMock

    from haywire.core.undo.actions.graph_actions import RemovePortAction

    node = make_node_with_setting(accessor="filter", field="threshold")
    node.filter._promote("threshold", PortType.OUTLET)
    pid = type(node.filter).__dict__["threshold"].storage_key
    graph = MagicMock()
    graph.get_node_wrapper.return_value.node = node

    action = RemovePortAction(graph, "n1", pid)
    action.execute()
    assert pid not in node.ports
    assert node.filter._is_promoted("threshold") is False

    action.undo()
    assert node.ports[pid].is_outlet()
    assert node.filter._is_promoted("threshold") is True
