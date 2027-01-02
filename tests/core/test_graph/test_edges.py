"""Integration tests for edge connections between real probe nodes of the test library.

Covers:
- Each port end's link ceiling; a new edge on a full end displaces the active one, which is
  kept and takes over again when the active one goes
- Adapter chain creation for different type combinations, derived types and arrays
- The formal check: wire keys, directions, a node joined to itself
- Removal, and a node rebuilt or revalidated under its edges, dynamic ports included
- Eager and lazy propagation, and the deferred ``on_change``

The expected values come from ``docs/architecture/execution/edges/edges-arch.md``
(*Connecting*, *Carrying values*, *Saving and reloading*), ADR 0105 (the link ceiling and
link sets, displacement, propagation, the deferred ``on_change``), and the adapters and ports
the test library declares: ``TEST_BOOL`` → ``TEST_INT`` → ``TEST_FLOAT`` → ``TEST_STRING``, one
adapter a step, and ``TEST_TEMPERATURE`` derived from ``TEST_FLOAT``. The graph validates
inline (``SyncScheduler``), so each edit's batch has run when the call returns. The rebuild
tests hold the clock instead (``HeldScheduler``): inline, each port a rebuilt node's ``init()``
adds runs a batch of its own in the middle of the rebuild, and those batches link the edges
whatever the rebuild's own batch does. Held, the rebuild is one batch, and the test reads it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.edge.edge_wrapper import EdgeWrapper
from haywire.core.graph.base import BaseGraph
from haywire.core.node.node_wrapper import NodeWrapper
from haywire.core.types import Propagation
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration


def _probe_key() -> str:
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    return EdgeLinkProbeNode.class_identity.registry_key


def _make_node(graph: BaseGraph, position: tuple[float, float], key: str | None = None) -> NodeWrapper:
    """Create one node (an EdgeLinkProbeNode unless ``key`` says otherwise), failing loudly on None."""
    wrapper = graph.create_node_wrapper(key or _probe_key(), position=position)
    assert wrapper is not None, f"node creation failed at {position}"
    return wrapper


def _two(graph: BaseGraph) -> tuple[NodeWrapper, NodeWrapper]:
    return _make_node(graph, (100, 100)), _make_node(graph, (300, 100))


def _three(graph: BaseGraph) -> tuple[NodeWrapper, NodeWrapper, NodeWrapper]:
    return _make_node(graph, (100, 100)), _make_node(graph, (300, 100)), _make_node(graph, (500, 100))


def _dynamic(graph: BaseGraph) -> NodeWrapper:
    """A DynamicPortProbeNode: ``port_count`` (default 2) grows ``dynamic_outlet_<i>`` and its inlet."""
    from haybale_testing.nodes.testbed.dynamic_port_probe import DynamicPortProbeNode

    return _make_node(graph, (100, 100), DynamicPortProbeNode.class_identity.registry_key)


def _link(
    graph: BaseGraph,
    source: NodeWrapper,
    outlet: str,
    sink: NodeWrapper,
    inlet: str,
    lazy: bool = False,
) -> EdgeWrapper:
    """Create an edge, asserting the wrapper exists.

    A None here means the graph refused to build an edge at all — distinct from
    building an *invalid* edge, which the tests assert on via ``edge.state``.
    """
    edge = graph.create_edge_wrapper(
        source.node_id,
        outlet,
        sink.node_id,
        inlet,
        propagation=Propagation.LAZY if lazy else Propagation.EAGER,
    )
    assert edge is not None, f"edge creation failed: {outlet} -> {inlet}"
    return edge


@pytest.fixture
def graph(graph_with_library_system: BaseGraph) -> BaseGraph:
    return graph_with_library_system


@pytest.fixture
def held(own_ambient_di) -> Iterator[BaseGraph]:
    """A graph whose batches run only on ``force_validation()``, one batch a call."""
    graph = BaseGraph(filestem="Held", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def _rebuilt(graph: BaseGraph, node: NodeWrapper) -> None:
    """Drain what is queued, then run the one batch of ``node``'s rebuild."""
    graph.force_validation()
    graph.request_node_rebuild(node.node_id)
    graph.force_validation()


# ==================================================================
# A valid edge
# ==================================================================


def test_a_valid_data_edge_is_built_tested_and_linked_at_both_ends(graph: BaseGraph):
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")

    state = edge.state
    assert state.is_registered
    assert state.is_formally_validated
    assert state.is_built
    assert state.has_test_passed
    assert state.is_inlet_linked
    assert state.is_outlet_linked
    assert state.is_linked
    assert state.is_functional()
    assert state.is_valid()
    assert state.get_error() is None
    assert list(node_b.node.ports["bool_inlet"].incoming.linked) == [edge.edge_id]


def test_an_exec_edge_is_valid(graph: BaseGraph):
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, "execute_out", node_b, "execute_inlet")

    assert edge.state.is_valid()


def test_a_callback_edge_passes_the_formal_check(graph: BaseGraph):
    """Its wire keys match; a callback outlet is only built against an event node, so no more."""
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, "callback_outlet", node_b, "callback_inlet")

    assert edge.state.is_formally_validated


# ==================================================================
# The link ceiling
# ==================================================================


@pytest.mark.parametrize(
    ("port_id", "takes_many"),
    [
        ("bool_outlet", True),
        ("execute_out", False),
        ("bool_inlet", False),
        ("execute_inlet", True),
        ("pooled_bool_inlet", True),
        ("pooled_array_string_inlet", True),
    ],
    ids=[
        "data-outlet",
        "control-outlet",
        "data-inlet",
        "control-inlet",
        "pooled-inlet",
        "pooled-array-inlet",
    ],
)
def test_each_port_end_has_its_link_ceiling(graph: BaseGraph, port_id: str, takes_many: bool):
    """Outlets take many edges except a control outlet; inlets take one except a control and a pooled one."""
    node_a, _ = _two(graph)

    assert node_a.node.ports[port_id].takes_many_links is takes_many


def test_a_pooled_inlet_takes_many_edges_of_different_types(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)

    edge_1 = _link(graph, node_a, "bool_outlet", node_c, "pooled_int_inlet")  # through BoolToInt
    edge_2 = _link(graph, node_b, "int_outlet", node_c, "pooled_int_inlet")

    assert edge_1.state.is_valid()
    assert edge_2.state.is_valid()
    assert set(node_c.node.ports["pooled_int_inlet"].incoming.linked) == {edge_1.edge_id, edge_2.edge_id}


def test_a_data_outlet_takes_many_edges(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)

    edge_1 = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")
    edge_2 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")

    assert edge_1.state.is_valid()
    assert edge_2.state.is_valid()
    assert set(node_a.node.ports["bool_outlet"].outgoing.linked) == {edge_1.edge_id, edge_2.edge_id}


def test_an_exec_inlet_takes_many_edges(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)

    edge_1 = _link(graph, node_a, "execute_out", node_c, "execute_inlet")
    edge_2 = _link(graph, node_b, "execute_out", node_c, "execute_inlet")

    assert edge_1.state.is_valid()
    assert edge_2.state.is_valid()
    assert set(node_c.node.ports["execute_inlet"].incoming.linked) == {edge_1.edge_id, edge_2.edge_id}


def test_removing_one_edge_of_a_pooled_inlet_keeps_the_others(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)
    edge_1 = _link(graph, node_a, "bool_outlet", node_c, "pooled_bool_inlet")
    edge_2 = _link(graph, node_b, "bool_outlet", node_c, "pooled_bool_inlet")

    graph.remove_edge_wrapper(edge_1.edge_id)

    assert list(node_c.node.ports["pooled_bool_inlet"].incoming.linked) == [edge_2.edge_id]
    assert edge_2.state.is_valid()


# ==================================================================
# Displacement
# ==================================================================


@pytest.mark.parametrize(
    "first_outlet",
    ["bool_outlet", "int_outlet"],
    ids=["same-type", "through-an-adapter"],
)
def test_a_second_edge_on_a_full_inlet_displaces_the_first_which_is_kept(
    graph: BaseGraph, first_outlet: str
):
    """The new edge is the inlet's one linked edge; the displaced one stays at that end, drawn invalid."""
    node_a, node_b, node_c = _three(graph)
    inlet_id = "bool_inlet" if first_outlet == "bool_outlet" else "int_inlet"
    second_outlet = "bool_outlet"  # bool → int goes through BoolToInt

    edge_1 = _link(graph, node_a, first_outlet, node_c, inlet_id)
    edge_2 = _link(graph, node_b, second_outlet, node_c, inlet_id)

    inlet = node_c.node.ports[inlet_id]
    assert list(inlet.incoming.linked) == [edge_2.edge_id]
    assert edge_2.state.is_valid()
    assert edge_1.edge_id in inlet.incoming.all
    assert not edge_1.state.is_inlet_linked
    assert not edge_1.state.is_valid()
    assert edge_1.edge_id in graph.edge_wrappers


def test_an_invalid_edge_displaces_nothing(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)
    edge_valid = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")

    edge_invalid = _link(graph, node_b, "execute_out", node_c, "bool_inlet")  # a control wire

    assert not edge_invalid.state.is_functional()
    assert list(node_c.node.ports["bool_inlet"].incoming.linked) == [edge_valid.edge_id]
    assert edge_valid.state.is_valid()


def test_an_edge_displaced_at_an_inlet_tells_its_source_outlet(graph: BaseGraph):
    """The outlet drops its pipe, so it no longer feeds the inlet."""
    node_a, node_b, node_c = _three(graph)
    edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
    assert edge_1.edge_id in node_a.node.ports["bool_outlet"].outgoing.linked

    _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")

    assert edge_1.edge_id not in node_a.node.ports["bool_outlet"].outgoing.linked
    assert not edge_1.state.is_outlet_linked
    assert not edge_1.state.is_linked


def test_an_edge_displaced_at_an_outlet_does_not_tell_its_inlet(graph: BaseGraph):
    """ADR 0105: "one displaced at an outlet does not tell its inlet"."""
    node_a, node_b, node_c = _three(graph)
    edge_1 = _link(graph, node_a, "execute_out", node_b, "execute_inlet")

    edge_2 = _link(graph, node_a, "execute_out", node_c, "execute_inlet")

    assert list(node_a.node.ports["execute_out"].outgoing.linked) == [edge_2.edge_id]
    assert not edge_1.state.is_outlet_linked
    assert edge_1.edge_id in node_b.node.ports["execute_inlet"].incoming.linked
    assert edge_1.state.is_inlet_linked
    assert not edge_1.state.is_linked


def test_a_displaced_edge_takes_over_when_the_active_one_is_removed(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)
    edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
    edge_2 = _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")
    assert not edge_1.state.is_linked

    graph.remove_edge_wrapper(edge_2.edge_id)

    assert list(node_c.node.ports["bool_inlet"].incoming.linked) == [edge_1.edge_id]
    assert edge_1.state.is_inlet_linked
    assert edge_1.state.is_outlet_linked
    assert edge_1.state.error_link is None


def test_a_displaced_edge_that_stopped_working_is_passed_over_for_the_next(graph: BaseGraph):
    """The oldest displaced edge lost its source port (``port_count`` 2 → 1 pops ``dynamic_outlet_1``).

    The take-over goes to the oldest displaced edge that still works, the next one.
    """
    dynamic = _dynamic(graph)
    node_b, node_c, node_d = _three(graph)
    dead = _link(graph, dynamic, "dynamic_outlet_1", node_c, "int_inlet")
    working = _link(graph, node_b, "int_outlet", node_c, "int_inlet")
    active = _link(graph, node_d, "int_outlet", node_c, "int_inlet")
    inlet = node_c.node.ports["int_inlet"]

    dynamic.node.ports["port_count"].set_value(1)
    assert not dead.state.is_functional()
    assert dead.edge_id in inlet.incoming.all  # still a candidate at that end, and the oldest

    graph.remove_edge_wrapper(active.edge_id)

    assert list(inlet.incoming.linked) == [working.edge_id]
    assert not dead.state.is_linked


# ==================================================================
# Adapter chains
# ==================================================================


@pytest.mark.parametrize(
    ("outlet", "inlet", "adapters"),
    [
        ("bool_outlet", "bool_inlet", 0),
        ("bool_outlet", "int_inlet", 1),
        ("bool_outlet", "float_inlet", 2),
        ("bool_outlet", "string_inlet", 3),
        ("temperature_outlet", "float_inlet", 0),
        ("temperature_outlet", "string_inlet", 1),
        ("array_string_outlet", "pooled_array_string_inlet", 0),
        ("array_bool_outlet", "pooled_array_string_inlet", 4),
    ],
    ids=[
        "same-type",
        "one-step",
        "two-steps",
        "three-steps",
        "derived-to-its-base",
        "derived-through-its-base",
        "array-of-the-same-type",
        "array-through-an-element-chain",
    ],
)
def test_an_edge_takes_the_shortest_chain_of_adapters(
    graph: BaseGraph, outlet: str, inlet: str, adapters: int
):
    """A type passes to its own base type unchanged; anything else needs the shortest chain.

    An array converts through the array adapter wrapping the element chain (1 + 3 for
    ``TEST_BOOL`` to ``TEST_STRING``).
    """
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, outlet, node_b, inlet)

    assert edge.state.is_valid()
    assert len(edge.edge.chain_adapter_keys) == adapters


@pytest.mark.parametrize(
    ("outlet", "inlet"),
    [("float_outlet", "temperature_inlet"), ("bool_outlet", "pooled_array_string_inlet")],
    ids=["base-to-derived", "scalar-to-compound"],
)
def test_an_edge_no_chain_can_convert_fails_to_build(graph: BaseGraph, outlet: str, inlet: str):
    """A base type does not narrow to a derived one, and a scalar and a compound type never connect."""
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, outlet, node_b, inlet)

    assert not edge.state.is_built
    assert edge.state.error_build is not None
    assert not edge.state.is_valid()
    assert edge.edge_id in graph.edge_wrappers  # kept in the graph, drawn invalid


# ==================================================================
# The formal check
# ==================================================================


@pytest.mark.parametrize(
    ("outlet", "inlet", "to_itself"),
    [
        ("execute_out", "bool_inlet", False),
        ("bool_outlet", "execute_inlet", False),
        ("execute_out", "callback_inlet", False),
        ("callback_outlet", "execute_inlet", False),
        ("callback_outlet", "bool_inlet", False),
        ("bool_outlet", "callback_inlet", False),
        ("bool_outlet", "bool_outlet", False),
        ("bool_inlet", "bool_inlet", False),
        ("bool_outlet", "bool_inlet", True),
    ],
    ids=[
        "control-to-data",
        "data-to-control",
        "control-to-callback",
        "callback-to-control",
        "callback-to-data",
        "data-to-callback",
        "outlet-to-outlet",
        "inlet-to-inlet",
        "a-node-to-itself",
    ],
)
def test_an_edge_between_pins_that_do_not_connect_fails_its_formal_check(
    graph: BaseGraph, outlet: str, inlet: str, to_itself: bool
):
    """Pins connect only when their wire keys match, outlet to inlet, and never a node to itself."""
    node_a, node_b = _two(graph)

    edge = _link(graph, node_a, outlet, node_a if to_itself else node_b, inlet)

    assert not edge.state.is_formally_validated
    assert edge.state.error_formal is not None
    assert edge.state.get_error() is not None
    assert not edge.state.is_valid()


# ==================================================================
# Removal
# ==================================================================


def test_removing_an_edge_takes_it_off_both_ports_in_both_tiers(graph: BaseGraph):
    node_a, node_b = _two(graph)
    edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")
    outlet_port = node_a.node.ports["bool_outlet"]
    inlet_port = node_b.node.ports["bool_inlet"]
    assert outlet_port.is_linked()
    assert inlet_port.is_linked()

    graph.remove_edge_wrapper(edge.edge_id)

    assert not outlet_port.is_linked()
    assert not inlet_port.is_linked()
    assert edge.edge_id not in inlet_port.incoming.all
    assert edge.edge_id not in outlet_port.outgoing.all


# ==================================================================
# A node rebuilt or revalidated under its edges
# ==================================================================


def test_a_revalidated_node_keeps_its_edges_linked(graph: BaseGraph):
    node_a, node_b = _two(graph)
    edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")

    graph.request_node_revalidation(node_a.node_id)

    assert edge.state.is_valid()
    assert edge.edge_id in node_a.node.ports["bool_outlet"].outgoing.linked
    assert edge.edge_id in node_b.node.ports["bool_inlet"].incoming.linked


def test_a_rebuilt_node_gets_new_ports_and_its_edges_link_to_them(held: BaseGraph):
    """A rebuilt node gets new port objects; its edges are rebuilt in the same batch and link to them.

    A rebuild (``request_node_rebuild``) and a class reload take the same path for the edges:
    the batch rebuilds every edge of a node whose reason calls for a rebuild.
    """
    node_a, node_b = _two(held)
    edge = _link(held, node_a, "bool_outlet", node_b, "bool_inlet")
    held.force_validation()
    old_outlet = node_a.node.ports["bool_outlet"]

    _rebuilt(held, node_a)

    new_outlet = node_a.node.ports["bool_outlet"]
    assert new_outlet is not old_outlet
    assert edge.state.is_valid()
    assert edge.edge_id in new_outlet.outgoing.linked


def test_a_rebuilt_sink_keeps_its_edges_adapter_chain(held: BaseGraph):
    node_a, node_b = _two(held)
    edge = _link(held, node_a, "bool_outlet", node_b, "int_inlet")  # through BoolToInt
    held.force_validation()
    old_inlet = node_b.node.ports["int_inlet"]

    _rebuilt(held, node_b)

    new_inlet = node_b.node.ports["int_inlet"]
    assert new_inlet is not old_inlet
    assert edge.state.is_valid()
    assert len(edge.edge.chain_adapter_keys) == 1
    assert edge.edge_id in new_inlet.incoming.linked


def test_a_rebuilt_sink_keeps_the_displaced_edge_displaced(held: BaseGraph):
    """Both edges are rebuilt and linked in order, so the one linked last is active again."""
    node_a, node_b, node_c = _three(held)
    edge_1 = _link(held, node_a, "bool_outlet", node_c, "bool_inlet")
    held.force_validation()
    edge_2 = _link(held, node_b, "bool_outlet", node_c, "bool_inlet")
    held.force_validation()
    old_inlet = node_c.node.ports["bool_inlet"]

    _rebuilt(held, node_c)

    new_inlet = node_c.node.ports["bool_inlet"]
    assert new_inlet is not old_inlet
    assert list(new_inlet.incoming.linked) == [edge_2.edge_id]
    assert edge_2.state.is_valid()
    assert edge_1.edge_id in new_inlet.incoming.all


def test_a_dynamic_port_that_goes_takes_its_edge_off(graph: BaseGraph):
    dynamic = _dynamic(graph)
    node_b, _ = _two(graph)
    edge = _link(graph, dynamic, "dynamic_outlet_1", node_b, "int_inlet")
    assert edge.state.is_valid()

    dynamic.node.ports["port_count"].set_value(1)

    assert "dynamic_outlet_1" not in dynamic.node.ports
    assert not edge.state.is_linked
    assert not node_b.node.ports["int_inlet"].is_linked()


def test_a_dynamic_port_that_stays_keeps_its_edge(graph: BaseGraph):
    dynamic = _dynamic(graph)
    node_b, _ = _two(graph)
    edge = _link(graph, dynamic, "dynamic_outlet_0", node_b, "int_inlet")

    dynamic.node.ports["port_count"].set_value(3)

    assert "dynamic_outlet_2" in dynamic.node.ports
    assert edge.state.is_valid()
    assert edge.state.is_linked


def test_a_static_port_keeps_its_edge_when_every_dynamic_port_goes(graph: BaseGraph):
    dynamic = _dynamic(graph)
    node_b, _ = _two(graph)
    edge = _link(graph, dynamic, "bool_outlet", node_b, "bool_inlet")

    dynamic.node.ports["port_count"].set_value(0)

    assert "dynamic_outlet_0" not in dynamic.node.ports
    assert edge.state.is_valid()
    assert edge.state.is_linked


def test_a_widget_write_with_on_change_fires_it_at_once(graph: BaseGraph):
    """Only an edge's write defers ``on_change``: ``port_count`` regrows the ports as it is set."""
    dynamic = _dynamic(graph)
    assert "dynamic_outlet_2" not in dynamic.node.ports

    dynamic.node.ports["port_count"].set_value(3)

    assert "dynamic_outlet_2" in dynamic.node.ports


# ==================================================================
# Propagation
# ==================================================================


def test_the_chosen_propagation_is_on_the_edge_and_saved(graph: BaseGraph):
    node_a, node_b, node_c = _three(graph)

    lazy = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet", lazy=True)
    eager = _link(graph, node_a, "int_outlet", node_c, "int_inlet", lazy=False)

    assert lazy.state.is_valid()
    assert lazy.propagation is Propagation.LAZY
    assert lazy.edge.to_dict()["propagation"] == "lazy"
    assert eager.propagation is Propagation.EAGER
    assert eager.edge.to_dict()["propagation"] == "eager"


def _on_change_probes(graph: BaseGraph) -> tuple[NodeWrapper, NodeWrapper]:
    """Two OnChangeProbeNodes, the first's ``path_out`` feeding the second's ``path_in`` eagerly.

    ``path_in``'s ``on_change`` appends ``(port id, value)`` to the node's ``heard``.
    """
    from haybale_testing.nodes.testbed.on_change_probe import OnChangeProbeNode

    key = OnChangeProbeNode.class_identity.registry_key
    source, sink = _make_node(graph, (100, 100), key), _make_node(graph, (300, 100), key)
    _link(graph, source, "path_out", sink, "path_in")
    sink.node.heard.clear()  # type: ignore[attr-defined]
    return source, sink


def test_an_eager_write_arrives_at_once_and_defers_on_change_to_the_resolve(graph: BaseGraph):
    """``on_change`` fires once, just before the node runs, however many writes came in."""
    source, sink = _on_change_probes(graph)
    inlet = sink.node.ports["path_in"]

    source.node.out("path_out", "/tmp/first.txt")
    source.node.out("path_out", "/tmp/second.txt")

    assert inlet.get_value() == "/tmp/second.txt"
    assert sink.node.heard == []  # type: ignore[attr-defined]

    inlet.resolve_dirty_data()

    assert sink.node.heard == [("path_in", "/tmp/second.txt")]  # type: ignore[attr-defined]


def test_a_lazy_edge_delivers_through_its_chain_only_when_the_inlet_resolves(graph: BaseGraph):
    node_a, node_b = _two(graph)
    _link(graph, node_a, "bool_outlet", node_b, "int_inlet", lazy=True)  # through BoolToInt
    inlet = node_b.node.ports["int_inlet"]
    node_a.node.ports["bool_outlet"].set_value(False)
    inlet.resolve_dirty_data()
    assert inlet.get_value() == 0

    node_a.node.ports["bool_outlet"].set_value(True)
    assert inlet.get_value() == 0  # not pushed

    inlet.resolve_dirty_data()

    assert inlet.get_value() == 1


def test_a_lazy_inlet_pulls_the_latest_value(graph: BaseGraph):
    """Always the latest: three writes before the resolve deliver the last."""
    node_a, node_b = _two(graph)
    _link(graph, node_a, "int_outlet", node_b, "int_inlet", lazy=True)
    outlet = node_a.node.ports["int_outlet"]
    inlet = node_b.node.ports["int_inlet"]

    outlet.set_value(10)
    outlet.set_value(20)
    outlet.set_value(30)
    inlet.resolve_dirty_data()

    assert inlet.get_value() == 30


def test_a_pooled_inlet_takes_the_eager_value_at_once_and_the_lazy_one_when_it_resolves(graph: BaseGraph):
    """A pooled inlet reads as a dict keyed by the id of each feeding edge (ports guide)."""
    node_a, node_b, node_c = _three(graph)
    eager = _link(graph, node_a, "bool_outlet", node_c, "pooled_bool_inlet", lazy=False)
    lazy = _link(graph, node_b, "bool_outlet", node_c, "pooled_bool_inlet", lazy=True)
    pooled = node_c.node.ports["pooled_bool_inlet"]
    assert set(pooled.incoming.linked) == {eager.edge_id, lazy.edge_id}

    node_a.node.out("bool_outlet", True)
    node_b.node.out("bool_outlet", True)
    assert pooled.get_value().get(eager.edge_id) is True
    assert pooled.get_value().get(lazy.edge_id) is not True

    pooled.resolve_dirty_data()

    assert pooled.get_value() == {eager.edge_id: True, lazy.edge_id: True}
