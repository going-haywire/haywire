"""``SettingsRegistry.unsubscribe`` ends the subscription ``subscribe`` made for that key (#728).

The registry holds a bound method through a ``WeakMethod`` and a plain function through a
``weakref.ref``; each is removed by the callable it was subscribed with. The expected values come
from the contract of ``subscribe`` and ``unsubscribe``: after an unsubscribe, a change of the key
reaches that callback no more, and reaches every other subscriber as before.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.settings.descriptor import setting
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.settings.settings_framework import FrameworkSettings

KEY = "test.unsub.level"


class _Schema(FrameworkSettings, namespace="test.unsub"):
    level = setting[FLOAT](1.0, label="Level")


@pytest.fixture
def registry() -> SettingsRegistry:
    reg = SettingsRegistry()
    reg.register_schema(_Schema)
    return reg


class _Listener:
    """A subscriber whose callback is a bound method, as a shell's or a settings bag's is."""

    def __init__(self) -> None:
        self.heard: list[Any] = []

    def on_change(self, _key: str, value: Any) -> None:
        self.heard.append(value.value)


def test_an_unsubscribed_bound_method_hears_no_more_changes(registry):
    listener = _Listener()
    registry.subscribe(KEY, listener.on_change)
    registry.set_global(KEY, 2.0)
    assert listener.heard == [2.0], "subscribed, it hears a change"

    registry.unsubscribe(KEY, listener.on_change)
    registry.set_global(KEY, 3.0)

    assert listener.heard == [2.0]


def test_an_unsubscribed_function_hears_no_more_changes(registry):
    heard: list[Any] = []

    def on_change(_key: str, value: Any) -> None:
        heard.append(value.value)

    registry.subscribe(KEY, on_change)
    registry.set_global(KEY, 2.0)
    assert heard == [2.0], "subscribed, it hears a change"

    registry.unsubscribe(KEY, on_change)
    registry.set_global(KEY, 3.0)

    assert heard == [2.0]


def test_unsubscribing_one_listener_keeps_another_of_its_class(registry):
    """Two bound methods of one function on two objects are two subscriptions."""
    gone, kept = _Listener(), _Listener()
    registry.subscribe(KEY, gone.on_change)
    registry.subscribe(KEY, kept.on_change)

    registry.unsubscribe(KEY, gone.on_change)
    registry.set_global(KEY, 2.0)

    assert (gone.heard, kept.heard) == ([], [2.0])
