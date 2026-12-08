"""``ComponentRegistry`` is the kind-agnostic half of the registry contract."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


class _Element:
    """Minimal ``RegisteredClass``: a class_identity with a ``hidden`` flag."""

    class class_identity:  # stands in for a BaseIdentity
        hidden = False
        label = "Element"

    class class_library:
        label = "testlib"


class _HiddenElement(_Element):
    class class_identity:
        hidden = True
        label = "Hidden"


def _identity():
    """A throwaway LibraryIdentity — LifeCycleEvent requires one."""
    from haywire.core.library.identity import LibraryIdentity

    return LibraryIdentity(label="testlib")


def _event(registry_key="k"):
    """A CLASS_ADDED event. ``affected_class`` and ``library_identity`` are required."""
    from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType

    return LifeCycleEvent(
        registry_key=registry_key,
        event_type=LifeCycleEventType.CLASS_ADDED,
        affected_class=_Element,
        library_identity=_identity(),
    )


def _registry():
    """A concrete ComponentRegistry with the folder abstracts stubbed out."""
    from haywire.core.registry.component import ComponentRegistry

    class _Fake(ComponentRegistry):
        def add_folder(self, folder_path, library_identity, exclude_patterns=None):
            self._folder_to_library[folder_path] = library_identity

        def remove_folder(self, folder_path, library_identity, exclude_patterns=None):
            del self._folder_to_library[folder_path]

        def event_dispatcher(self, event):
            return None

    return _Fake()


def test_list_visible_names_drops_hidden_elements():
    reg = _registry()
    reg._classes["shown"] = _Element
    reg._classes["hidden"] = _HiddenElement

    assert reg.list_visible_names() == ["shown"]
    assert set(reg.list_names()) == {"shown", "hidden"}


def test_queued_events_reach_batch_subscribers_then_drain():
    from haywire.core.registry.lifecycle_event import LifeCycleEvent

    reg = _registry()
    seen: list[list[LifeCycleEvent]] = []
    reg.add_batch_event_subscriber(lambda batch: seen.append(list(batch)))

    reg._queue_lifecycle_event(_event())
    reg._notify_batch_event_subscribers()

    assert [e.registry_key for e in seen[0]] == ["k"]
    assert reg._lifecycle_event_queue == []
