"""The state canon's examples: an AppState the app shares, a SessionState read through a context."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from haybale_testing.states.example_cache import ExampleCacheState
from haybale_testing.states.test_session_state import TestSessionState as SessionStateExample
from haywire.core.session.context import SessionContext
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
