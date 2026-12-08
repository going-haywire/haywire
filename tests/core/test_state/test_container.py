"""Unit tests for LibraryStateContainer."""

from __future__ import annotations

from typing import Any, cast

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.core.state import AppState
from haywire.core.state.container import LibraryStateContainer
from haywire.core.state.registry import StateRegistry


def make_lib_identity(lib_id: str = "midi") -> LibraryIdentity:
    return LibraryIdentity(
        name=lib_id,
        label=lib_id.capitalize(),
        version="0.0.1",
        linked_libraries=[],
        module_name=f"haybale_{lib_id}",
        folder_path="",
    )


def make_added_event(cls: Any, lib_id: LibraryIdentity) -> LifeCycleEvent:
    return LifeCycleEvent(
        registry_key=cls.class_identity.registry_key,
        event_type=LifeCycleEventType.CLASS_ADDED,
        affected_class=cls,
        library_identity=lib_id,
    )


def make_removed_event(cls: Any, lib_id: LibraryIdentity) -> LifeCycleEvent:
    return LifeCycleEvent(
        registry_key=cls.class_identity.registry_key,
        event_type=LifeCycleEventType.CLASS_REMOVED,
        affected_class=cls,
        library_identity=lib_id,
    )


class TestLibraryStateContainer:
    def test_class_added_event_creates_instance_without_on_enable(self):
        """CLASS_ADDED only instantiates — on_enable is deferred to on_library_enabled."""
        calls: list[str] = []

        class MyState(AppState):
            def on_enable(self) -> None:
                calls.append("enable")

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity()

        reg._register_class(MyState, lib_id)
        container.on_lifecycle_events([make_added_event(MyState, lib_id)])

        # Instance exists and is reachable immediately.
        assert MyState in container
        assert isinstance(container[MyState], MyState)
        # on_enable has NOT fired yet — deferred to on_library_enabled.
        assert calls == []

    def test_on_library_enabled_calls_on_enable_on_existing_instance(self):
        """on_library_enabled is the second phase: it calls on_enable on the
        already-instantiated instance.
        """
        calls: list[str] = []

        class MyState(AppState):
            def on_enable(self) -> None:
                calls.append("enable")

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity()
        reg._register_class(MyState, lib_id)

        # Phase 1: instantiate.
        container.on_lifecycle_events([make_added_event(MyState, lib_id)])
        assert calls == []

        # Phase 2: enable.
        class FakeLibrary:
            identity = lib_id
            enabled = True

        container.on_library_enabled(cast(Any, FakeLibrary()))
        assert calls == ["enable"]

    def test_class_removed_event_calls_on_disable_and_drops_instance(self):
        calls: list[str] = []

        class MyState(AppState):
            def on_enable(self) -> None:
                calls.append("enable")

            def on_disable(self) -> None:
                calls.append("disable")

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity()
        container._mark_library_enabled(lib_id.name)

        reg._register_class(MyState, lib_id)
        # Phase 1+2 together (library already marked enabled).
        container.on_lifecycle_events([make_added_event(MyState, lib_id)])

        class FakeLibrary:
            identity = lib_id
            enabled = True

        container.on_library_enabled(cast(Any, FakeLibrary()))
        assert calls == ["enable"]

        container.on_lifecycle_events([make_removed_event(MyState, lib_id)])

        assert MyState not in container
        assert calls == ["enable", "disable"]

    def test_class_reloaded_event_swaps_instance_with_disable_then_enable(self):
        """Hot-reload = disable old + enable new. Old class's on_disable fires
        before the new class is instantiated. CLASS_RELOADED calls on_enable
        immediately because the library is already fully enabled.
        """
        calls: list[str] = []

        class V1(AppState):
            def on_enable(self) -> None:
                calls.append("v1-enable")

            def on_disable(self) -> None:
                calls.append("v1-disable")

        # Simulate the registry's behaviour: emit a CLASS_RELOADED event whose
        # affected_class is the NEW version.
        class V2(AppState):
            def on_enable(self) -> None:
                calls.append("v2-enable")

            def on_disable(self) -> None:
                calls.append("v2-disable")

        # Hand-build matching identities so the same registry_key lands on both
        # — that's the hot-reload contract (same key, new class object).
        from haywire.core.state.identity import LibraryStateClassIdentity

        ident = LibraryStateClassIdentity(
            class_name="V",
            module=__name__,
            registry_id="V",
            registry_key="midi:state:V",
            label="V",
        )
        V1.class_identity = ident
        V2.class_identity = ident

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity()

        reg._register_class(V1, lib_id)

        # Phase 1: instantiate V1.
        container.on_lifecycle_events([make_added_event(V1, lib_id)])
        assert calls == []

        # Phase 2: enable V1 (library fully loaded).
        class FakeLibrary:
            identity = lib_id
            enabled = True

        container.on_library_enabled(cast(Any, FakeLibrary()))
        assert calls == ["v1-enable"]

        # Hot-reload event: CLASS_RELOADED fires on an already-enabled library,
        # so on_enable runs immediately for the new instance.
        reload_event = LifeCycleEvent(
            registry_key="midi:state:V",
            event_type=LifeCycleEventType.CLASS_RELOADED,
            affected_class=V2,
            library_identity=lib_id,
        )
        container.on_lifecycle_events([reload_event])

        assert calls == ["v1-enable", "v1-disable", "v2-enable"]
        # The instance is now of the new class.
        assert isinstance(container[V2], V2)


class TestOnLibraryEnabledCatchUp:
    """on_library_enabled calls on_enable on already-instantiated state
    instances and marks the library id so CLASS_REMOVED / CLASS_RELOADED
    events for it pass the filter in on_lifecycle_events.
    """

    def test_on_library_enabled_enables_instantiated_classes(self):
        """Two-phase: CLASS_ADDED instantiates, on_library_enabled enables."""
        calls: list[str] = []

        class MyState(AppState):
            def on_enable(self) -> None:
                calls.append("enable")

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity("midi")
        reg._register_class(MyState, lib_id)

        # Phase 1: CLASS_ADDED instantiates (fired during library.enable()).
        container.on_lifecycle_events([make_added_event(MyState, lib_id)])
        assert MyState in container
        assert calls == []

        class FakeLibrary:
            identity = lib_id
            enabled = True

        # Phase 2: on_library_enabled enables (fired after library.enable() returns).
        container.on_library_enabled(cast(Any, FakeLibrary()))
        assert calls == ["enable"]


class TestOnLibraryDisabled:
    """on_library_disabled drops the library id from _enabled_library_ids
    so CLASS_REMOVED / CLASS_RELOADED events for the library are subsequently
    filtered out.
    """

    def test_class_removed_after_disable_is_dropped(self):
        """CLASS_REMOVED after on_library_disabled is filtered — nothing to tear
        down for a disabled library (instances already removed by the CLASS_REMOVED
        that fired before on_library_disabled).
        """
        calls: list[str] = []

        class MyState(AppState):
            def on_enable(self) -> None:
                calls.append("enable")

            def on_disable(self) -> None:
                calls.append("disable")

        reg = StateRegistry()
        container = LibraryStateContainer(reg)
        lib_id = make_lib_identity("midi")
        reg._register_class(MyState, lib_id)

        class FakeLibrary:
            identity = lib_id
            enabled = True

        # Full enable cycle.
        container.on_lifecycle_events([make_added_event(MyState, lib_id)])
        container.on_library_enabled(cast(Any, FakeLibrary()))
        assert calls == ["enable"]

        # Disable: CLASS_REMOVED fires while library is still marked enabled,
        # then on_library_disabled drops the id.
        container.on_lifecycle_events([make_removed_event(MyState, lib_id)])
        container.on_library_disabled(cast(Any, FakeLibrary()))
        assert calls == ["enable", "disable"]
        assert MyState not in container

        # A second CLASS_REMOVED (spurious) is now dropped.
        container.on_lifecycle_events([make_removed_event(MyState, lib_id)])
        assert calls == ["enable", "disable"]  # no extra disable
