"""bag.subscribe rides the cell event — one change primitive.

``subscribe(cb)`` attaches one adapter per field cell, so EVERY writer —
descriptor set, registry write-through, edge drive into a shared cell —
notifies uniformly. The legacy channels (``_callbacks`` fan-out,
``_on_property_change``, ``on_change='method'`` string dispatch) are gone.
"""

from __future__ import annotations

import pytest

from haywire.api import subscribe, unsubscribe
from haywire.barn.builtin.types import FLOAT
from haywire.core.di.context import set_settings_registry
from haywire.core.settings.descriptor import setting
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.settings.settings import Settings
from haywire.core.settings.settings_framework import FrameworkSettings


class _SubSchema(FrameworkSettings, namespace="test.cellsub"):
    threshold = setting[FLOAT](1.5, label="Threshold")


KEY = "test.cellsub.threshold"


class _PlainBag(Settings):
    threshold = setting[FLOAT](0.5)


@pytest.fixture
def registry() -> SettingsRegistry:
    reg = SettingsRegistry()
    reg.register_schema(_SubSchema)
    set_settings_registry(reg)
    return reg


def test_subscribe_hears_descriptor_writes():
    bag = _PlainBag()
    seen: list[tuple] = []
    bag._subscribe(lambda name, value, old: seen.append((name, value, old)))

    bag.threshold = 0.75

    assert seen == [("threshold", 0.75, 0.5)]


def test_subscribe_hears_raw_cell_writes():
    """An edge drive writes the shared cell directly — subscribers must hear it."""
    bag = _PlainBag()
    desc = _PlainBag.__dict__["threshold"]
    seen: list[tuple] = []
    bag._subscribe(lambda name, value, old: seen.append((name, value, old)))

    bag._cell_for(desc).set_value(0.9)  # simulate edge drive into shared cell

    assert seen == [("threshold", 0.9, 0.5)]


def test_subscribe_hears_registry_write_through(registry):
    bag = _SubSchema()
    seen: list[tuple] = []
    bag._subscribe(lambda name, value, old: seen.append((name, value, old)))

    registry.set_global(KEY, 4.0, tier="workspace")

    assert ("threshold", 4.0, 1.5) in seen


def test_unsubscribe_stops_delivery():
    bag = _PlainBag()
    seen: list[tuple] = []
    cb = lambda name, value, old: seen.append((name, value, old))  # noqa: E731
    bag._subscribe(cb)
    bag._unsubscribe(cb)

    bag.threshold = 0.75

    assert seen == []


def test_cleanup_detaches_adapters_from_borrowed_registry_cell(registry):
    """A registry-owned cell outlives the bag — cleanup MUST detach adapters."""
    bag = _SubSchema()
    cell = registry.cell_for(KEY)
    before = cell.on_changed.handler_size
    bag._subscribe(lambda name, value, old: None)
    assert cell.on_changed.handler_size == before + 1

    bag._cleanup()

    assert cell.on_changed.handler_size == before


def test_reset_notifies_subscribers():
    bag = _PlainBag()
    bag.threshold = 0.75
    seen: list[tuple] = []
    bag._subscribe(lambda name, value, old: seen.append((name, value, old)))

    bag._reset("threshold")

    assert seen == [("threshold", 0.5, 0.75)]


def test_on_change_and_stored_params_are_gone():
    with pytest.raises(TypeError):
        setting[FLOAT](1.0, on_change="_cb")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        setting[FLOAT](1.0, stored=False)  # type: ignore[call-arg]


# ---------------------------------------------------------------------------
# subscribe() / unsubscribe() — one field's changes, the Author API (#424)
# ---------------------------------------------------------------------------


class _TwoFieldBag(Settings):
    threshold = setting[FLOAT](0.5)
    gain = setting[FLOAT](1.0)


def test_subscribe_passes_the_new_and_the_old_value():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    subscribe(bag, "threshold", lambda value, old: seen.append((value, old)))

    bag.threshold = 0.75

    assert seen == [(0.75, 0.5)]


def test_subscribe_does_not_hear_another_field():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    subscribe(bag, "threshold", lambda value, old: seen.append((value, old)))

    bag.gain = 2.0

    assert seen == []


def test_subscribe_hears_a_library_setting_write(registry):
    """A write through the settings registry, as the panel makes for a library setting, reaches it."""
    bag = _SubSchema()
    seen: list[tuple] = []
    subscribe(bag, "threshold", lambda value, old: seen.append((value, old)))

    registry.set_global(KEY, 4.0, tier="workspace")

    assert seen == [(4.0, 1.5)]


def test_subscribe_to_an_unknown_field_raises():
    bag = _TwoFieldBag()
    with pytest.raises(KeyError, match="no_such_field"):
        subscribe(bag, "no_such_field", lambda value, old: None)


def test_subscribing_twice_calls_once():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    cb = lambda value, old: seen.append((value, old))  # noqa: E731
    subscribe(bag, "threshold", cb)
    subscribe(bag, "threshold", cb)

    bag.threshold = 0.75

    assert seen == [(0.75, 0.5)]


def test_one_callback_follows_two_fields():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    cb = lambda value, old: seen.append((value, old))  # noqa: E731
    subscribe(bag, "threshold", cb)
    subscribe(bag, "gain", cb)

    bag.threshold = 0.75
    bag.gain = 2.0

    assert seen == [(0.75, 0.5), (2.0, 1.0)]


def test_after_unsubscribe_no_field_calls_it():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    cb = lambda value, old: seen.append((value, old))  # noqa: E731
    subscribe(bag, "threshold", cb)
    subscribe(bag, "gain", cb)
    unsubscribe(bag, cb)

    bag.threshold = 0.75
    bag.gain = 2.0

    assert seen == []


def test_unsubscribe_of_a_callback_never_subscribed_is_ignored():
    bag = _TwoFieldBag()
    seen: list[tuple] = []
    subscribe(bag, "threshold", lambda value, old: seen.append((value, old)))

    unsubscribe(bag, lambda value, old: None)
    bag.threshold = 0.75

    assert seen == [(0.75, 0.5)]


def test_cleanup_detaches_field_adapters_from_registry_cell(registry):
    """A registry-owned cell outlives the bag: cleanup must detach what subscribe attached."""
    bag = _SubSchema()
    cell = registry.cell_for(KEY)
    before = cell.on_changed.handler_size
    subscribe(bag, "threshold", lambda value, old: None)
    assert cell.on_changed.handler_size == before + 1

    bag._cleanup()

    assert cell.on_changed.handler_size == before
