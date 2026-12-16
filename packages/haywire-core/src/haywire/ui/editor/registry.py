# packages/haywire-core/src/haywire/ui/editor/registry.py
"""EditorRegistry for managing editor type registrations.

Extends BaseRegistry for hot-reload support, folder scanning, lifecycle
events, dependency tracking, and snapshot rollback.
"""

from __future__ import annotations

import inspect
import logging
from typing import TYPE_CHECKING

from haywire.core.graph.scheduler import LoopScheduler
from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.base import BaseRegistry
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventCallback
from haywire.ui.utils import on_event_loop

from .base import BaseEditor

if TYPE_CHECKING:
    from .identity import SlotName

logger = logging.getLogger(__name__)


class EditorRegistry(BaseRegistry[BaseEditor]):
    """Registry of editor types.

    Extends BaseRegistry for hot-reload support, folder scanning, lifecycle
    events, dependency tracking, and snapshot rollback. Provided as a DI
    singleton by HaywireModule.

    Libraries register editors with ``add_folder_to_registry(...,
    registry_cls=EditorRegistry)`` in ``register_components()``. Core ships
    no editor: the studio's own come from libraries the same way.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._lifecycle_event_subscribers: dict[str, list[LifeCycleEventCallback]] = {}

    def _class_filter(self, cls) -> bool:
        """Return True if cls is a valid, decorated BaseEditor subclass."""
        try:
            return (
                inspect.isclass(cls)
                and issubclass(cls, BaseEditor)
                and cls is not BaseEditor
                and hasattr(cls, "class_identity")
            )
        except TypeError:
            return False

    def _register_class(
        self, cls: type[BaseEditor], library_identity: LibraryIdentity | None = None
    ) -> str | None:
        """Register an editor class by its registry_key."""
        registry_key = cls.class_identity.registry_key
        logger.debug(f"EditorRegistry: Registering '{registry_key}' ({cls.__name__})")
        return super()._register(registry_key, cls, library_identity)

    def _unregister_class(self, registry_key: str) -> type[BaseEditor] | None:
        """Unregister an editor class by its registry_key."""
        return super()._unregister(registry_key)

    def get_by_key(self, registry_key: str) -> type[BaseEditor] | None:
        """Find an editor class by its full registry_key.

        Used by AppShell to resolve workspace editor_key strings to actual
        editor classes. WorkspaceState stores full registry_key values.

        Args:
            registry_key: Full key as computed by the @editor decorator,
                e.g. 'studio:editor:graph_editor'.

        Returns:
            The editor class, or None if not found.
        """
        return self._classes.get(registry_key)

    def get_by_default_slot(self, slot: SlotName | str) -> dict[str, type[BaseEditor]]:
        """Get all editor classes suggested for a given default slot.

        Args:
            slot: A :class:`SlotName` (or its string value) — one of
                ACTION, CONTEXT, EDIT, INFO. ``SlotName`` is a ``str``,
                so the ``==`` comparison below works for either form.

        Returns:
            Dict mapping registry_key -> editor class, sorted by the editor's
            ``class_identity.order`` (lower = earlier). Equal-order editors
            keep registration order (stable sort), so the slot/bar placement
            is deterministic and independent of library load order.
        """
        matching = [(k, v) for k, v in self._classes.items() if v.class_identity.default_slot == slot]
        matching.sort(key=lambda kv: kv[1].class_identity.order)
        return dict(matching)

    # ------------------------------------------------------------------
    # Per-key event subscription (mirrors NodeFactory.add_event_subscriber)
    # ------------------------------------------------------------------

    def add_event_subscriber(self, registry_key: str, callback: LifeCycleEventCallback) -> None:
        """Register a callback for lifecycle events of a specific registry_key.

        Used by EditorWrapper to self-subscribe for hot-reload notifications
        without going through the slot. Mirrors NodeFactory's per-key API.
        """
        self._lifecycle_event_subscribers.setdefault(registry_key, []).append(callback)

    def remove_event_subscriber(self, registry_key: str, callback: LifeCycleEventCallback) -> None:
        """Unregister a per-key callback."""
        if registry_key in self._lifecycle_event_subscribers:
            if callback in self._lifecycle_event_subscribers[registry_key]:
                self._lifecycle_event_subscribers[registry_key].remove(callback)
                if not self._lifecycle_event_subscribers[registry_key]:
                    del self._lifecycle_event_subscribers[registry_key]

    def _notify_batch_event_subscribers(self) -> None:
        """Hand the queued lifecycle events to the subscribers, on the event loop.

        Batch subscribers first, then the per-key callbacks of each event's
        registry key. Subscribers may draw, so they run on NiceGUI's event
        loop: called there, or while no loop runs, the fan-out runs before this
        returns; called on another thread (the library file watcher's), it
        runs on the loop later, and reaches the subscribers registered then.
        """
        events = list(self._lifecycle_event_queue)
        self._lifecycle_event_queue.clear()
        if on_event_loop():
            self._fan_out(events)
        else:
            LoopScheduler().schedule(0, lambda: self._fan_out(events))

    def _fan_out(self, events: list[LifeCycleEvent]) -> None:
        """Call every batch subscriber with ``events``, then each event's per-key callbacks."""
        for callback in self._batch_event_subscribers[:]:
            callback(events)
        for event in events:
            for cb in list(self._lifecycle_event_subscribers.get(event.registry_key, [])):
                try:
                    cb(event)
                except Exception as exc:
                    logger.error(
                        f"EditorRegistry: per-key subscriber for '{event.registry_key}' raised: {exc}",
                        exc_info=True,
                    )


# The name libraries outside this repository import until they move onto haywire.api.
EditorTypeRegistry = EditorRegistry
