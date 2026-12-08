from __future__ import annotations


def test_bag_accessor_returns_none_for_foreign_bag(make_node_with_setting):
    from haywire.core.node.promotion import bag_accessor

    node = make_node_with_setting(accessor="filter", field="threshold")
    other = make_node_with_setting(accessor="filter", field="threshold")
    assert bag_accessor(node, other.filter) is None
