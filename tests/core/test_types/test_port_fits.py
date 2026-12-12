"""Whether a new node's port takes a dragged wire: the rule auto-wiring and node search share (#489)."""

from __future__ import annotations

import pytest

from haywire.core.types.wire import WILDCARD, port_fits

pytestmark = pytest.mark.unit

DATA = "haywire-core:wire:DataWire"
CONTROL = "haywire-core:wire:ControlWire"
IMAGE = "lib:type:IMAGE"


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
    assert port_fits("outlet", DATA, None, "inlet", wire, None) is fits


@pytest.mark.parametrize(
    ("dragged_type", "port_type", "fits"),
    [(IMAGE, IMAGE, True), (IMAGE, "lib:type:MASK", False), (None, "lib:type:MASK", True)],
)
def test_a_port_fits_only_the_data_type_the_drag_carries(dragged_type, port_type, fits):
    assert port_fits("outlet", DATA, dragged_type, "inlet", DATA, port_type) is fits


def test_a_hidden_port_never_fits():
    assert port_fits("outlet", DATA, IMAGE, "inlet", DATA, IMAGE, hidden=True) is False
