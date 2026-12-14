"""Node search by port: ``in:``, ``out:``, ``type:`` and ``lib:`` tokens (#489).

The ports come from the libraries' indexes (``docs/index.json``), which ``haywire docs`` writes
and CI keeps current.
"""

from __future__ import annotations

import pytest

from haywire.core.node.info import NodeQuery, PortFilter

INFO = "haybale-image:node:ImageInfoNode"  # IMAGE inlet
SAVE = "haybale-image:node:SaveImageNode"  # IMAGE inlet
VIEW = "haybale-image:node:ViewImageNode"  # IMAGE inlet and outlet
EVENT = "haybale-image:node:ImageEventNode"  # IMAGE outlet
LOAD = "haybale-image:node:LoadImageNode"  # IMAGE outlet
EDGE_LINK = "haybale-testing:node:EdgeLinkProbeNode"  # CALLBACK, POOLED[ARRAY[TEST_STRING]] inlets
ARRAY_CALLBACK = "haybale-testing:node:ArrayCallbackProbeNode"  # ARRAY[CALLBACK] inlet, no CALLBACK one
STEP_ARRAY = "haybale-core:node:StepArrayNode"  # ADD[ARRAY] inlet: any array
FOR_LOOP = "haybale-core:node:ForLoopNode"  # INT inlets
ADD_FLOAT = "haybale-testing:node:AddFloatProbeNode"  # FLOAT inlets, which an INT reaches by an adapter


def test_a_query_splits_into_words_and_tokens():
    query = NodeQuery.parse("In:IMAGE blur out:haybale-image:type:MASK LIB:Image type: sharp")

    assert query.words == "blur sharp"
    assert query.ports == (
        PortFilter(("outlet",), "IMAGE"),
        PortFilter(("inlet",), "haybale-image:type:MASK"),
    )
    assert query.libraries == ("image",)


@pytest.mark.parametrize(
    ("type_name", "chain"),
    [
        ("STRING", ("STRING",)),
        ("POOLED[ARRAY[STRING]]", ("POOLED", "ARRAY", "STRING")),
        ("ARRAY[haybale-testing:type:TEST_STRING]", ("ARRAY", "haybale-testing:type:TEST_STRING")),
    ],
)
def test_a_type_names_its_items_in_brackets(type_name, chain):
    assert PortFilter(("outlet",), type_name).chain == chain


@pytest.fixture(scope="module")
def factory(library_system):
    return library_system.get_node_factory()


def _keys(factory, query: str) -> list[str]:
    return [info.identity.registry_key for info in factory.search_nodes(query)]


@pytest.mark.integration
def test_in_keeps_only_the_nodes_with_an_inlet_of_the_type(factory):
    keys = _keys(factory, "in:IMAGE")

    assert {INFO, SAVE, VIEW} <= set(keys)
    assert EVENT not in keys
    assert LOAD not in keys


@pytest.mark.integration
def test_out_keeps_only_the_nodes_with_an_outlet_of_the_type(factory):
    keys = _keys(factory, "out:IMAGE")

    assert {EVENT, LOAD, VIEW} <= set(keys)
    assert INFO not in keys


@pytest.mark.integration
def test_type_keeps_the_nodes_with_a_port_of_the_type_either_way(factory):
    keys = set(_keys(factory, "type:IMAGE"))

    assert {INFO, EVENT, VIEW} <= keys


@pytest.mark.integration
def test_the_words_rank_the_nodes_the_tokens_keep(factory):
    """Without the token, "save" alone finds nodes with no IMAGE inlet too."""
    assert _keys(factory, "in:IMAGE save")[0] == SAVE
    assert set(_keys(factory, "in:IMAGE save")) < set(_keys(factory, "save")) | {SAVE}


@pytest.mark.integration
def test_lib_keeps_only_the_nodes_of_the_libraries_it_names(factory):
    keys = _keys(factory, "lib:image")

    assert keys
    assert all(key.startswith("haybale-image:") for key in keys)


@pytest.mark.integration
def test_an_unknown_type_keeps_no_node(factory):
    assert _keys(factory, "in:NO_SUCH_TYPE") == []


@pytest.mark.integration
def test_the_items_of_an_array_tell_arrays_apart(factory):
    """No adapter leads from IMAGE to TEST_STRING, so no edge converts the one array into the other."""
    assert EDGE_LINK in _keys(factory, "in:ARRAY[TEST_STRING]")
    assert EDGE_LINK not in _keys(factory, "in:ARRAY[IMAGE]")


@pytest.mark.integration
def test_an_array_finds_an_array_inlet_whose_items_its_items_convert_into(factory):
    """TEST_INT reaches TEST_STRING in two adapters, which the edge puts into ARRAY → ARRAY (#509)."""
    assert EDGE_LINK in _keys(factory, "in:ARRAY[TEST_INT]")


@pytest.mark.integration
def test_a_wrapper_can_be_asked_for(factory):
    """Edge Link Probe's pooled inlets travel as their items; ``in:POOLED`` finds them still."""
    assert EDGE_LINK in _keys(factory, "in:POOLED")
    assert EDGE_LINK in _keys(factory, "in:POOLED[ARRAY]")


@pytest.mark.integration
def test_a_slot_is_found_by_its_name(factory):
    assert STEP_ARRAY in _keys(factory, "in:ADD")


@pytest.mark.integration
def test_a_slot_that_takes_any_array_is_found_by_an_array_of_any_items(factory):
    """Shift+A during a drag from an array outlet types ``in:ARRAY[FILE_PATH]`` (#510)."""
    assert STEP_ARRAY in _keys(factory, "in:ARRAY[FILE_PATH]")


@pytest.mark.integration
def test_a_node_that_only_holds_the_type_inside_another_comes_after_those_that_take_it(factory):
    """Array Callback Probe takes an ``ARRAY[CALLBACK]``, which a CALLBACK wire would not fill."""
    keys = _keys(factory, "in:CALLBACK")

    assert keys.index(ARRAY_CALLBACK) > keys.index(EDGE_LINK)


@pytest.mark.integration
def test_a_node_whose_inlet_takes_the_type_through_an_adapter_is_found(factory):
    """``INT → FLOAT`` is an adapter of haywire-core: a manual drop wires it, so search finds it (#509)."""
    assert ADD_FLOAT in _keys(factory, "in:INT")


@pytest.mark.integration
def test_an_adapter_is_followed_only_the_way_it_converts(factory):
    """``STRING`` converts into ``CHOICES`` alone, never into ``FLOAT``."""
    assert ADD_FLOAT not in _keys(factory, "in:STRING")


@pytest.mark.integration
def test_the_nodes_that_take_the_type_exactly_come_before_those_that_adapt_it(factory):
    keys = _keys(factory, "in:INT")

    assert keys.index(FOR_LOOP) < keys.index(ADD_FLOAT)


@pytest.mark.integration
def test_a_type_finds_the_inlets_of_a_type_it_derives_from(factory):
    """``TEMPERATURE`` derives from ``FLOAT``: an edge passes it into a FLOAT inlet as it is (#509)."""
    assert ADD_FLOAT in _keys(factory, "in:TEMPERATURE")
