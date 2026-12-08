"""Unit tests for SessionDataNamespace — the per-session typed proxy."""

from __future__ import annotations

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.core.state import (
    LibraryStateContainer,
    SessionState,
    StateRegistry,
)
from haywire.core.state.data_namespace import SessionDataNamespace


def make_lib_identity() -> LibraryIdentity:
    return LibraryIdentity(
        name="midi",
        label="Midi",
        version="0.0.1",
        linked_libraries=[],
        module_name="haybale_midi",
        folder_path="",
    )


class TestSessionDataNamespace:
    def test_getitem_returns_per_session_instance(self):
        class TimelineCursor(SessionState):
            position = 0.0

        reg = StateRegistry()
        container = LibraryStateContainer(StateRegistry())
        lib_id = make_lib_identity()
        container._mark_library_enabled(lib_id.name)
        reg._register_class(TimelineCursor, lib_id)
        container.on_lifecycle_events(
            [
                LifeCycleEvent(
                    registry_key=TimelineCursor.class_identity.registry_key,
                    event_type=LifeCycleEventType.CLASS_ADDED,
                    affected_class=TimelineCursor,
                    library_identity=lib_id,
                )
            ]
        )
        container.attach_session("s1")
        container.attach_session("s2")

        ns_s1 = SessionDataNamespace(container, "s1")
        ns_s2 = SessionDataNamespace(container, "s2")

        assert isinstance(ns_s1[TimelineCursor], TimelineCursor)
        assert isinstance(ns_s2[TimelineCursor], TimelineCursor)
        assert ns_s1[TimelineCursor] is not ns_s2[TimelineCursor]
        assert ns_s1[TimelineCursor].session_id == "s1"
        assert ns_s2[TimelineCursor].session_id == "s2"
