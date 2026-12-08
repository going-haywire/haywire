"""What the Metadata node stamps and reads when it runs."""

from __future__ import annotations

import pytest

from haybale_testing.types.test_types import TEST_INT
from haywire.barn.builtin.carrier import BundleValue
from haywire.barn.builtin.nodes import metadata as mdn
from haywire.barn.builtin.nodes.metadata import MetadataNode
from haywire.barn.builtin.types import BUNDLE, FIELD_LIST, FLOAT, INT, STRING
from tests.core.test_types.test_add_type import _make_link_node

pytestmark = pytest.mark.integration


def _validate(graph):
    graph._validation.force_immediate_validation()


def _make(graph, stamp=(), read=()):
    wrapper = graph.create_node_wrapper(MetadataNode.class_identity.registry_key, position=(300, 0))
    assert isinstance(wrapper.node, MetadataNode)
    stamps, reads = FIELD_LIST(), FIELD_LIST()
    for key, type_cls in stamp:
        stamps = stamps.with_added(key, type_cls)
    for key, type_cls in read:
        reads = reads.with_added(key, type_cls)
    wrapper.node.metadata_fields.stamp = stamps
    wrapper.node.metadata_fields.read = reads
    _validate(graph)
    return wrapper


def _feed(graph, wrapper, value, type_cls=BUNDLE):
    """Wire a source of ``type_cls`` holding ``value`` into the carrier inlet."""
    source = _make_link_node(graph, (0, 0))
    source.node.add(type_cls.as_outlet("carrier_src"))
    edge = graph.create_edge_wrapper(source.node_id, "carrier_src", wrapper.node_id, "carrier_inlet")
    _validate(graph)
    assert edge.is_functional()
    source.node.out("carrier_src", value)
    return source


def _outlet(wrapper):
    return wrapper.node.ports["carrier_outlet"].data.get_value()


def test_a_key_absent_now_replaces_the_last_value_with_the_default(
    graph_with_library_system, library_system
):
    graph = graph_with_library_system
    meta = _make(graph, read=[("n", TEST_INT)])
    source = _feed(graph, meta, BundleValue().stamped("n", 5, TEST_INT))
    sink = _make_link_node(graph, (600, 0))
    edge = graph.create_edge_wrapper(meta.node_id, "n_out", sink.node_id, "int_inlet")
    _validate(graph)
    assert edge.is_functional()

    meta.node.worker(None)
    assert sink.node.value("int_inlet") == 5

    source.node.out("carrier_src", BundleValue())
    meta.node.worker(None)
    assert sink.node.value("int_inlet") == 0


def test_a_type_mismatch_writes_defaults_and_raises_after_the_other_pins(
    graph_with_library_system, library_system
):
    graph = graph_with_library_system
    meta = _make(graph, read=[("t", STRING), ("ok", INT)])
    meta.node.ports["t_out"].data.set_value("stale")
    _feed(graph, meta, BundleValue().stamped("t", 1.5, FLOAT).stamped("ok", 3, INT))
    with pytest.raises(ValueError, match="Field 't' holds FLOAT, this pin reads STRING"):
        meta.node.worker(None)
    assert meta.node.ports["t_out"].data.get_value() == ""
    assert meta.node.ports["ok_out"].data.get_value() == 3
    assert "ok" in _outlet(meta).fields


def test_an_absent_key_on_a_type_with_no_default_is_reported(
    graph_with_library_system, library_system, monkeypatch
):
    """Such an outlet cannot clear its consumer, which would keep the last value."""
    graph = graph_with_library_system
    meta = _make(graph, read=[("n", INT), ("ok", INT)])
    _feed(graph, meta, BundleValue().stamped("ok", 3, INT))
    written: dict = {}
    monkeypatch.setattr(mdn, "_default_of", lambda port: None if port.id == "n_out" else 0)
    monkeypatch.setattr(meta.node, "out", written.__setitem__)
    with pytest.raises(ValueError, match="Field 'n' is absent and INT has no default"):
        meta.node.worker(None)
    assert written["ok_out"] == 3
