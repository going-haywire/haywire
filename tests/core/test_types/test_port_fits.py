"""Whether a new node's port takes a dragged wire: the rule auto-wiring and node search share (#489)."""

from __future__ import annotations

import pytest

from haywire.core.types.wire import WILDCARD, port_fits

pytestmark = pytest.mark.unit

DATA = "haywire-core:wire:DataWire"
CONTROL = "haywire-core:wire:ControlWire"
IMAGE = ("lib:type:IMAGE",)


@pytest.mark.parametrize(
    ("dragged", "direction", "fits"),
    [
        ("outlet", "inlet", True),
        ("outlet", "swinglet", True),
        ("outlet", "outlet", False),
        ("swinglet", "inlet", True),
        ("swinglet", "outlet", False),
        ("inlet", "outlet", True),
        ("inlet", "swinglet", True),
        ("inlet", "inlet", False),
        ("outlet", "config", False),
    ],
)
def test_a_port_fits_only_when_it_faces_the_dragged_pin(dragged, direction, fits):
    assert port_fits(dragged, DATA, IMAGE, direction, DATA, IMAGE) is fits


@pytest.mark.parametrize(
    ("wire", "fits"),
    [(DATA, True), (CONTROL, False), (WILDCARD, True), (None, False)],
)
def test_a_port_fits_only_when_its_wire_matches(wire, fits):
    assert port_fits("outlet", DATA, (), "inlet", wire, ()) is fits


def test_a_drag_that_names_no_wire_takes_any():
    """A typed search token names a type, not a wire: ``in:ADD`` finds a bare ADD slot, wire ``*``."""
    assert port_fits("outlet", None, ("ADD",), "inlet", WILDCARD, ("haywire-core:type:ADD",)) is True


@pytest.mark.parametrize(
    ("dragged_type", "port_type", "fits"),
    [(IMAGE, IMAGE, True), (IMAGE, ("lib:type:MASK",), False), ((), ("lib:type:MASK",), True)],
)
def test_a_port_fits_only_the_data_type_the_drag_carries(dragged_type, port_type, fits):
    assert port_fits("outlet", DATA, dragged_type, "inlet", DATA, port_type) is fits


def test_a_hidden_port_never_fits():
    assert port_fits("outlet", DATA, IMAGE, "inlet", DATA, IMAGE, hidden=True) is False


def _fit(query: str, declared: str, stored: str) -> str:
    """``"exact"``, ``"loose"`` or ``"none"``: how a port typed *declared* fits the type *query*.

    The types are written as ``"POOLED ARRAY STRING"``, outermost first; *stored* is the part
    a value travels on an edge as.
    """
    chain, port, travels = (tuple(text.split()) for text in (query, declared, stored))
    if port_fits("outlet", DATA, chain, "inlet", DATA, travels):
        return "exact"
    return (
        "loose"
        if port_fits("outlet", DATA, chain, "inlet", DATA, travels, declared=port, loose=True)
        else "none"
    )


@pytest.mark.parametrize(
    ("query", "declared", "stored", "fit"),
    [
        # A wrapper the value does not travel in fits as its element, however deep.
        ("STRING", "POOLED STRING", "STRING", "exact"),
        ("STRING", "ADD STRING", "STRING", "exact"),
        ("STRING", "OPTIONAL OPTIONAL STRING", "OPTIONAL STRING", "loose"),
        # An array is found by its items, but a value is not an array of it.
        ("STRING", "ARRAY STRING", "ARRAY STRING", "loose"),
        ("ARRAY STRING", "POOLED ARRAY STRING", "ARRAY STRING", "exact"),
        ("ARRAY STRING", "POOLED ARRAY INT", "ARRAY INT", "none"),
        # A type without its items, on either side, takes any.
        ("ARRAY STRING", "POOLED ARRAY", "ARRAY", "exact"),
        ("ARRAY FILE_PATH", "ADD ARRAY", "ARRAY", "exact"),
        ("ARRAY", "ARRAY STRING", "ARRAY STRING", "exact"),
        # The wrapper itself can be asked for.
        ("POOLED", "POOLED STRING", "STRING", "loose"),
        ("POOLED STRING", "POOLED STRING", "STRING", "loose"),
        ("INT", "POOLED STRING", "STRING", "none"),
    ],
)
def test_a_type_fits_inside_out(query, declared, stored, fit):
    assert _fit(query, declared, stored) == fit


@pytest.mark.parametrize("name", ["lib:type:IMAGE", "IMAGE", "image", "LIB:TYPE:image"])
def test_a_type_is_named_by_its_registry_key_or_id_in_any_case(name):
    assert port_fits("outlet", DATA, (name,), "inlet", DATA, IMAGE) is True


def test_a_type_is_not_named_by_a_longer_id():
    assert port_fits("outlet", DATA, ("IMAGE_CALLBACK",), "inlet", DATA, IMAGE) is False


def _int_to_float(source: str, target: str) -> bool:
    """One adapter, ``INT`` into ``FLOAT``."""
    return (source, target) == ("lib:type:INT", "lib:type:FLOAT")


@pytest.mark.parametrize(
    ("dragged", "dragged_type", "direction", "port_type", "fits"),
    [
        # From an outlet the value leaves the dragged pin: an INT drag fills a FLOAT inlet.
        ("outlet", "lib:type:INT", "inlet", "lib:type:FLOAT", True),
        ("outlet", "lib:type:FLOAT", "inlet", "lib:type:INT", False),
        # From an inlet it arrives there: a FLOAT inlet takes an INT outlet.
        ("inlet", "lib:type:FLOAT", "outlet", "lib:type:INT", True),
        ("inlet", "lib:type:INT", "outlet", "lib:type:FLOAT", False),
    ],
)
def test_an_adapter_fits_a_port_the_way_the_value_flows(dragged, dragged_type, direction, port_type, fits):
    assert (
        port_fits(dragged, DATA, (dragged_type,), direction, DATA, (port_type,), adapts=_int_to_float)
        is fits
    )


def test_an_adapted_fit_counts_only_when_asked_for():
    """Auto-wiring asks for an exact port first; only without one does it take an adapted one."""
    assert port_fits("outlet", DATA, ("lib:type:INT",), "inlet", DATA, ("lib:type:FLOAT",)) is False


def test_an_array_does_not_fit_through_its_items_adapter():
    """Element chains (``ARRAY[INT]`` into ``ARRAY[FLOAT]``) wait on #509's open point."""
    dragged, port = ("lib:type:ARRAY", "lib:type:INT"), ("lib:type:ARRAY", "lib:type:FLOAT")
    assert port_fits("outlet", DATA, dragged, "inlet", DATA, port, adapts=_int_to_float) is False
