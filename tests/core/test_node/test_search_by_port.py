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


def test_a_query_splits_into_words_and_tokens():
    query = NodeQuery.parse("In:IMAGE blur out:haybale-image:type:MASK LIB:Image type: sharp")

    assert query.words == "blur sharp"
    assert query.ports == (
        PortFilter(("outlet",), "IMAGE"),
        PortFilter(("inlet",), "haybale-image:type:MASK"),
    )
    assert query.libraries == ("image",)


@pytest.mark.parametrize(
    ("type_name", "names"),
    [("IMAGE", True), ("image", True), ("haybale-image:type:IMAGE", True), ("IMAGE_CALLBACK", False)],
)
def test_a_type_is_named_by_its_registry_id_or_key_in_any_case(type_name, names):
    assert PortFilter(("outlet",), type_name).names("haybale-image:type:IMAGE") is names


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
