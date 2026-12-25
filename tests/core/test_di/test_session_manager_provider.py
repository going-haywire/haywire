"""Test that the DI providers wire SignalDispatcher + SessionManager
via DI and ambient context.
"""

from __future__ import annotations

import pytest

import haywire.core.di.context as ctx_mod


@pytest.fixture(autouse=True)
def no_ambient_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start each test with no manager or dispatcher set, and put the worker's back after it (#678).

    The providers publish what they build; left in place, a later test of the worker reads them.
    """
    monkeypatch.setattr(ctx_mod, "_session_manager", None)
    monkeypatch.setattr(ctx_mod, "_signal_dispatcher", None)


def test_provider_returns_session_manager():
    """The provider returns a SessionManager configured with the container."""
    from haywire.core.di.config import HaywireModule
    from haywire.core.session.session_manager import SessionManager
    from haywire.core.state import LibraryStateContainer, StateRegistry

    container = LibraryStateContainer(StateRegistry())
    module = HaywireModule(workspace_root="/tmp/test")
    dispatcher = module.provide_signal_dispatcher(container)
    sm = module.provide_session_manager(dispatcher, container)

    assert isinstance(sm, SessionManager)
    assert sm._container is container
    assert sm._dispatcher is dispatcher


def test_provider_publishes_to_ambient_context():
    """The provider also publishes the instance via set_session_manager."""
    from haywire.core.di.config import HaywireModule
    from haywire.core.di.context import get_session_manager
    from haywire.core.state import LibraryStateContainer, StateRegistry

    container = LibraryStateContainer(StateRegistry())
    module = HaywireModule(workspace_root="/tmp/test")
    dispatcher = module.provide_signal_dispatcher(container)
    sm = module.provide_session_manager(dispatcher, container)

    assert get_session_manager() is sm


def test_dispatcher_provider_publishes_and_binds_container():
    """provide_signal_dispatcher publishes ambiently AND stamps the container.

    The container binding lives in the provider rather than in
    SignalDispatcher.__init__ so the dispatcher stays dependency-free.
    """
    from haywire.core.di.config import HaywireModule
    from haywire.core.di.context import get_signal_dispatcher
    from haywire.core.signals import SignalDispatcher
    from haywire.core.state import LibraryStateContainer, StateRegistry

    container = LibraryStateContainer(StateRegistry())
    module = HaywireModule(workspace_root="/tmp/test")
    dispatcher = module.provide_signal_dispatcher(container)

    assert isinstance(dispatcher, SignalDispatcher)
    assert get_signal_dispatcher() is dispatcher
    assert container._dispatcher_ref is not None
    assert container._dispatcher_ref() is dispatcher
