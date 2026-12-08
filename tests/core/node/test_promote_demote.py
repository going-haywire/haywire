from __future__ import annotations

import pytest


@pytest.mark.integration
def test_promote_binding_is_the_port_id(make_node_with_setting):
    """The port id + DataPort.promoted are the whole binding signal — there is
    no descriptor flag.
    """
    node = make_node_with_setting(accessor="filter", field="threshold")
    from haywire.core.node.promotion import (
        is_field_promoted,
        promote_setting,
    )

    promote_setting(node, "filter", "threshold")
    pid = type(node.filter).__dict__["threshold"].storage_key
    assert pid in node.ports
    assert node.ports[pid].promoted is True
    assert is_field_promoted(node.filter, "threshold") is True
