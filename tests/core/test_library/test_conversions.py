"""Which types an edge converts into which, as node search reads it from the libraries' indexes (#509)."""

from __future__ import annotations

import pytest

from haywire.core.library.index import ADAPTER_HOPS, Conversions

pytestmark = pytest.mark.unit


def _hops(length: int) -> Conversions:
    """``lib:type:T0`` → ``T1`` → … → ``T<length>``, one adapter per hop."""
    return Conversions((f"lib:type:T{n}", f"lib:type:T{n + 1}") for n in range(length))


@pytest.mark.parametrize(("hops", "converts"), [(1, True), (ADAPTER_HOPS, True), (ADAPTER_HOPS + 1, False)])
def test_a_type_converts_through_at_most_three_adapters(hops, converts):
    """As far as ``AdapterRegistry.find_adapter_chain`` builds an edge's chain, no further."""
    assert _hops(hops).converts(("lib:type:T0",), (f"lib:type:T{hops}",)) is converts


def test_an_adapter_converts_only_one_way():
    assert _hops(1).converts(("lib:type:T1",), ("lib:type:T0",)) is False


def test_a_type_does_not_convert_into_itself():
    """Search finds a port of the same type exactly; an adapter loop back adds no grade."""
    loop = Conversions([("lib:type:A", "lib:type:B"), ("lib:type:B", "lib:type:A")])

    assert loop.converts(("lib:type:A",), ("lib:type:A",)) is False
    assert loop.converts(("lib:type:A",), ("lib:type:B",)) is True


@pytest.mark.parametrize("name", ["lib:type:T0", "T0", "t0"])
def test_a_type_is_named_as_a_search_token_names_it(name):
    assert _hops(1).converts((name,), ("T1",)) is True


# ---------------------------------------------------------------- parents (#509, decision 2a)

FAMILY = Conversions(
    [("lib:type:FLOAT", "lib:type:STRING")],
    parents={"lib:type:TEMPERATURE": ("lib:type:FLOAT",)},
)


def test_a_type_converts_into_one_it_derives_from_with_no_adapter():
    """An edge passes a TEMPERATURE into a FLOAT port as it is (``AdapterFactory``)."""
    assert FAMILY.converts(("TEMPERATURE",), ("FLOAT",)) is True


def test_a_type_converts_through_the_adapters_of_one_it_derives_from():
    assert FAMILY.converts(("TEMPERATURE",), ("STRING",)) is True


def test_a_type_does_not_convert_into_one_that_derives_from_it():
    assert FAMILY.converts(("FLOAT",), ("TEMPERATURE",)) is False


# ---------------------------------------------------------------- items (#509, decision 3a)

ITEMS = Conversions([("lib:type:ARRAY", "lib:type:ARRAY"), ("lib:type:INT", "lib:type:FLOAT")])


def test_a_containers_items_convert_through_the_containers_own_adapter():
    """The edge puts the items' chain into the adapter that converts the container into itself."""
    assert ITEMS.converts(("ARRAY", "INT"), ("ARRAY", "FLOAT")) is True


@pytest.mark.parametrize(
    ("conversions", "source", "target"),
    [
        # No adapter converts the container into itself: the edge has nothing to give the chain.
        (Conversions([("lib:type:INT", "lib:type:FLOAT")]), ("ARRAY", "INT"), ("ARRAY", "FLOAT")),
        # Another container: decision 3a asks for the same one at both ends.
        (ITEMS, ("POOL", "INT"), ("ARRAY", "FLOAT")),
        # Two containers deep: the edge converts only the outer container's items.
        (ITEMS, ("ARRAY", "ARRAY", "INT"), ("ARRAY", "ARRAY", "FLOAT")),
        # A container never converts into a single value.
        (ITEMS, ("ARRAY", "INT"), ("FLOAT",)),
    ],
)
def test_items_do_not_convert_where_the_edge_builds_no_chain(conversions, source, target):
    assert conversions.converts(source, target) is False
