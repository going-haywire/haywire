"""The state canon's examples: an AppState the app shares, a SessionState read through a context."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from haybale_testing.settings.testing import TestingSettings as LibrarySettingsExample
from haybale_testing.states.example_cache import ExampleCacheState
from haybale_testing.states.test_session_state import TestSessionState as SessionStateExample
from haywire.core.session.context import SessionContext
from haywire.core.signals import Signal
from haywire.core.state import LibraryStateContainer
from haywire.core.state.data_namespace import AppDataNamespace

pytestmark = pytest.mark.integration


@pytest.fixture
def cache(library_system) -> Iterator[ExampleCacheState]:
    """The one instance the app holds, restored to a freshly enabled cache afterwards."""
    container = library_system.injector.get(LibraryStateContainer)
    state = AppDataNamespace(container)[ExampleCacheState]
    yield state
    state.on_disable()
    state.on_enable()


def test_the_state_is_registered_under_its_key_and_enabled_with_its_library(
    cache: ExampleCacheState,
) -> None:
    assert ExampleCacheState.class_identity.registry_key == "haybale-testing:state:ExampleCacheState"
    assert cache.capacity == LibrarySettingsExample().default_count  # on_enable ran and read the settings
    assert cache.size == 0


def test_every_lookup_returns_the_same_instance(library_system, cache: ExampleCacheState) -> None:
    container = library_system.injector.get(LibraryStateContainer)

    assert AppDataNamespace(container)[ExampleCacheState] is cache
    assert AppDataNamespace(container).get(ExampleCacheState) is cache


def test_a_full_cache_drops_its_oldest_value_and_size_follows(cache: ExampleCacheState) -> None:
    cache.capacity = 2

    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)

    assert (cache.get("a"), cache.get("b"), cache.get("c")) == (None, 2, 3)
    assert cache.size == 2


def test_disabling_empties_the_cache(cache: ExampleCacheState) -> None:
    cache.put("a", 1)

    cache.on_disable()

    assert cache.get("a") is None
    assert cache.size == 0


def test_the_signal_field_is_a_signal_an_editor_can_redraw_on() -> None:
    signal_type: Any = ExampleCacheState.size  # read on the class, a signal field is its signal type
    assert issubclass(signal_type, Signal)


def test_a_session_reads_its_own_session_state_through_its_context(library_system) -> None:
    container = library_system.injector.get(LibraryStateContainer)
    app = type("App", (), {"library_state_container": container, "workspace_root": "/tmp"})()
    container.attach_session("canon-a")
    container.attach_session("canon-b")
    try:
        a = SessionContext(session_id="canon-a", app=cast(Any, app))
        b = SessionContext(session_id="canon-b", app=cast(Any, app))

        assert a.data[SessionStateExample] is not b.data[SessionStateExample]
        assert a.data[SessionStateExample].session_id == "canon-a"
        assert a.app_data[ExampleCacheState] is b.app_data[ExampleCacheState]
    finally:
        container.detach_session("canon-a")
        container.detach_session("canon-b")
