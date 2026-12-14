"""Which types convert into which, as node search reads it from the libraries' indexes (#509)."""

from __future__ import annotations

import pytest

from haywire.core.library.index import ADAPTER_HOPS, AdapterPairs

pytestmark = pytest.mark.unit


def _chain(length: int) -> AdapterPairs:
    """``lib:type:T0`` → ``T1`` → … → ``T<length>``, one adapter per hop."""
    return AdapterPairs((f"lib:type:T{n}", f"lib:type:T{n + 1}") for n in range(length))


@pytest.mark.parametrize(("hops", "converts"), [(1, True), (ADAPTER_HOPS, True), (ADAPTER_HOPS + 1, False)])
def test_a_type_converts_through_at_most_three_adapters(hops, converts):
    """As far as ``AdapterRegistry.find_adapter_chain`` builds an edge's chain, no further."""
    assert _chain(hops).converts("lib:type:T0", f"lib:type:T{hops}") is converts


def test_an_adapter_converts_only_one_way():
    assert _chain(1).converts("lib:type:T1", "lib:type:T0") is False


def test_a_type_does_not_convert_into_itself():
    """Search finds a port of the same type exactly; an adapter loop back adds no grade."""
    pairs = AdapterPairs([("lib:type:A", "lib:type:B"), ("lib:type:B", "lib:type:A")])

    assert pairs.converts("lib:type:A", "lib:type:A") is False
    assert pairs.converts("lib:type:A", "lib:type:B") is True


@pytest.mark.parametrize("name", ["lib:type:T0", "T0", "t0"])
def test_a_type_is_named_as_a_search_token_names_it(name):
    assert _chain(1).converts(name, "T1") is True
