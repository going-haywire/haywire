"""An ``AppState`` bound to an app's dispatcher, as the studio holds one, for tests of what it publishes."""

from __future__ import annotations

from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.core.signals import SignalDispatcher
from haywire.core.state import AppState, LibraryStateContainer, StateRegistry


def bound_app_state[A: AppState](cls: type[A], dispatcher: SignalDispatcher) -> A:
    """Return a new instance of ``cls``, added to a library container bound to ``dispatcher``.

    Its ``on_enable`` does not run. ``cls`` carries its ``@state`` identity. The container holds
    ``dispatcher`` weakly: the test keeps it alive for as long as the state publishes.

    Example::

        dispatcher = SignalDispatcher()
        peer = SignalPeer(dispatcher)  # a session, receiving what the state publishes
        state = bound_app_state(GraphAppState, dispatcher)
    """
    container = LibraryStateContainer(StateRegistry())
    container.bind_dispatcher(dispatcher)
    key = cls.class_identity.registry_key
    container.on_lifecycle_events(
        [LifeCycleEvent(key, LifeCycleEventType.CLASS_ADDED, cls, cls.class_library)]
    )
    return container[cls]
