"""Disabling the haystack's state releases its graphs: their nodes stop answering reloads (#608).

The state is disabled when its library is (a ``CLASS_REMOVED`` of the state class) and when its
class is hot-reloaded (``CLASS_RELOADED``: the old instance is disabled, a new one reopens the
last haystack), as ``LibraryStateContainer`` does both. A graph dropped unreleased keeps every
node subscribed to the node factory, so it rebuilds on each later reload of their classes. The
reload here is a real one: a save of the macro ``Blur``, whose placements rebuild from the file.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from tests.core.test_macro.test_macro_reload import _document, _identity, _modified, _save
from tests.haystack.real_haystack import saved

pytestmark = [pytest.mark.integration]

_MACRO = "testlib:macro:Blur"


@dataclass
class _Blur:
    """The registered macro file, and a way to save it with another interface."""

    path: Any
    identity: Any
    registry: Any
    scratch: Any  # a graph to build documents in

    def save_with(self, *interface_ports: str) -> None:
        """Write the macro with ``interface_ports`` and deliver the watcher's event for the save."""
        _save(self.path, _document(self.scratch, interface_ports=interface_ports))
        _modified(self.registry, self.path, self.identity)


@pytest.fixture
def blur(tmp_path, library_system, graph_with_library_system) -> Iterator[_Blur]:
    """``Blur``, with one interface port ``gain``, registered for the test."""
    folder = tmp_path / "macros"
    folder.mkdir()
    path = folder / "Blur.hwm"
    _save(path, _document(graph_with_library_system))
    registry = library_system.get_macro_registry()
    identity = _identity(str(folder))
    registry.add_folder(str(folder), identity)
    try:
        yield _Blur(path, identity, registry, graph_with_library_system)
    finally:
        registry.remove_folder(str(folder), identity)


def _pins(node: Any) -> set[str]:
    return {port.id for port in node.get_ports(has_pin=True)}


def _placement(entry: Any) -> Any:
    (wrapper,) = [w for w in entry.graph.node_wrappers.values() if w.registry_key == _MACRO]
    return wrapper.node


def _state_event(studio: Any, event_type: LifeCycleEventType, new_class: type | None) -> None:
    """Deliver ``event_type`` for the haystack's state class, as its library's registry does."""
    library = studio.library_service.get_library_registry().get_library("haybale-haystack")
    assert library is not None
    key = HaystackState.class_identity.registry_key
    studio.container.on_lifecycle_events([LifeCycleEvent(key, event_type, new_class, library.identity)])


def test_a_disabled_haystack_leaves_its_graphs_deaf_to_reloads(studio, haystack, blur):
    entry = haystack.create_new()
    assert entry.editor.create_wrapper(_MACRO, position=(0.0, 0.0)) is not None
    placement = _placement(entry)
    assert "in_gain" in _pins(placement)

    _state_event(studio, LifeCycleEventType.CLASS_REMOVED, None)
    blur.save_with("gain", "radius")

    assert studio.container.get(HaystackState) is None, "the state was disabled and dropped"
    assert "in_radius" not in _pins(placement)


def test_a_hot_reload_of_the_state_releases_the_old_graphs_and_reopens_working_ones(
    studio, haystack, blur, tmp_path
):
    """The new instance reopens the saved haystack; only its graphs follow the macro's save."""
    path = tmp_path / "graphs" / "g.haywire"
    old = _placement(saved(haystack, path, [_MACRO]))
    haystack.save_haystack("h")

    _state_event(studio, LifeCycleEventType.CLASS_RELOADED, HaystackState)
    reopened = studio.container.get(HaystackState)
    assert reopened is not None
    assert reopened is not haystack
    (entry,) = reopened.all_entries()
    assert entry.path == path
    new = _placement(entry)
    blur.save_with("gain", "radius")

    assert "in_radius" in _pins(new)
    assert "in_radius" not in _pins(old)
