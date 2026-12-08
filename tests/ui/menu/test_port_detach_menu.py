from __future__ import annotations

import pytest


@pytest.mark.integration
def test_remove_port_demotes_a_promoted_pin(make_node_with_setting):
    """The row's one verb reaches demotion on a promoted pin, clearing the record."""
    from haywire.core.node.promotion import is_field_promoted, promote_setting, remove_port

    node = make_node_with_setting(accessor="filter", field="threshold")
    promote_setting(node, "filter", "threshold")
    pid = type(node.filter).__dict__["threshold"].storage_key

    assert remove_port(node, pid) is True

    assert pid not in node.ports
    assert not is_field_promoted(node.filter, "threshold")
