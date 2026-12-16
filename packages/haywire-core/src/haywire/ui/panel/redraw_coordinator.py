from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from haywire.core.graph.scheduler import LoopScheduler
from haywire.ui.utils import on_event_loop

if TYPE_CHECKING:
    from haywire.core.graph.scheduler import ScheduleHandle, ValidationScheduler
    from haywire.core.session.session import Session
    from haywire.core.signals import Signal
    from haywire.ui.panel.registry import PanelRegistry
    from haywire.ui.surface import Surface

logger = logging.getLogger(__name__)


class PanelRedrawCoordinator:
    """Owns one editor instance's panel-driven redraw subscriptions.

    A long-lived panel host (today only PropertiesEditor) wants to redraw
    whenever any panel in the tree under its surfaces declares, via
    ``@panel(..., redraw_on=(...))``, that it cares about a signal — and to
    keep that subscription set correct as the panel catalog changes
    (install / uninstall / hot-reload). The union spans each surface's whole
    ``hosts=`` tree, so a panel deep inside a flyout can trigger a redraw of
    the surface that contains it; that is intended, since a host redraws its
    tree as a unit (ADR-0029, Redraw).

    Transient hosts subscribe to nothing — a context menu is built per
    gesture and dismissed, so it is never live when a signal arrives. The
    floating toolbar is long-lived but *event-driven*: it is rebuilt when
    the canvas emits new selection bounds, and its surface is defined by the
    selection, so it deliberately has no coordinator either.

    This coordinator owns both halves of that machine:

    1. Per-signal bus subscriptions: one ``session.subscribe`` per signal
       type in the union of ``redraw_on`` across the host's surfaces. Each
       asks for a redraw (the host re-mounts its panels).
    2. The panel registry's batch lifecycle channel: reconciles (1)
       whenever the catalog changes.

    Requests coalesce: however many arrive in one turn of the event loop,
    ``on_redraw`` runs once, after them. With no event loop running, it runs
    at each request.

    Construction is inert. Call :meth:`start` to wire everything and
    :meth:`cleanup` to tear it down. Owned by the host editor; not shared.
    """

    def __init__(
        self,
        registry: PanelRegistry,
        session: Session,
        on_redraw: Callable[[], None],
        surface_provider: Callable[[], list[type[Surface]]],
        scheduler: ValidationScheduler | None = None,
    ) -> None:
        """Construct (inert — no subscriptions until ``start``).

        Args:
            registry: PanelRegistry to query for ``redraw_on`` unions and
                to attach to for catalog-change reconciliation.
            session: Session whose signal bus carries the redraw signals.
            on_redraw: Called (no args) once for the subscribed signals that
                fire in one turn of the event loop.
            surface_provider: Returns the host's current surface list.
                Called on every (re)build so the host stays the single
                source of truth for "which surfaces do I show".
            scheduler: Runs the coalesced redraw; a ``LoopScheduler`` when
                ``None``.
        """
        self._registry = registry
        self._session = session
        self._on_redraw = on_redraw
        self._surface_provider = surface_provider
        self._scheduler: ValidationScheduler = scheduler or LoopScheduler()
        self._requested = False
        self._pending: ScheduleHandle | None = None
        self._unsubscribes: list[Callable[[], None]] = []
        self._attached = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Attach to the registry lifecycle channel and build the per-signal subscription set.

        Idempotent attach; safe to call once per coordinator instance.
        """
        if not self._attached:
            try:
                self._registry.add_batch_event_subscriber(self._on_registry_event)
                self._attached = True
            except Exception as exc:
                logger.warning(f"PanelRedrawCoordinator: registry attach raised: {exc}")
        self._rebuild()

    def cleanup(self) -> None:
        """Drop all per-signal subscriptions and detach from the registry lifecycle channel.

        Safe to call multiple times. A redraw still pending is dropped.
        """
        if self._pending is not None:
            self._pending.cancel()
        self._requested = False
        self._pending = None
        self._unsubscribe_all()
        if self._attached:
            try:
                self._registry.remove_batch_event_subscriber(self._on_registry_event)
            except Exception as exc:
                logger.warning(f"PanelRedrawCoordinator: registry detach raised: {exc}")
            self._attached = False

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _rebuild(self) -> None:
        """Drop current per-signal subs and re-subscribe to the union of ``redraw_on`` signals.

        The union is taken across the host's current surfaces (each walked transitively
        through ``hosts=``).
        """
        self._unsubscribe_all()
        signal_types: set[type[Signal]] = set()
        try:
            for surface in self._surface_provider():
                signal_types |= self._registry.get_redraw_signals(surface)
        except Exception as exc:
            logger.warning(f"PanelRedrawCoordinator: get_redraw_signals raised: {exc}")
            return
        if not signal_types:
            return
        handler = self._make_redraw_handler()
        for signal_type in signal_types:
            self._unsubscribes.append(self._session.subscribe(signal_type, handler))

    def _make_redraw_handler(self) -> Callable[[Signal], None]:
        """Closure subscribed to every redraw signal.

        The panel author already declared the intent via ``redraw_on=``; the handler just
        asks the host to redraw.
        """

        def _on_signal(signal: Signal) -> None:
            del signal  # forwarded, not inspected
            self._request_redraw()

        return _on_signal

    def _request_redraw(self) -> None:
        """Schedule one redraw, unless one is already pending."""
        if self._requested:
            return
        self._requested = True
        handle = self._scheduler.schedule(0, self._flush)
        # A scheduler with no loop to run on has already flushed inline.
        if self._requested:
            self._pending = handle

    def _flush(self) -> None:
        """Run the pending redraw."""
        self._requested = False
        self._pending = None
        self._on_redraw()

    def _unsubscribe_all(self) -> None:
        """Call every held unsubscribe handle, then clear. Idempotent."""
        for unsub in self._unsubscribes:
            try:
                unsub()
            except Exception as exc:
                logger.warning(f"PanelRedrawCoordinator: unsubscribe raised: {exc}")
        self._unsubscribes.clear()

    def _on_registry_event(self, events: list) -> None:
        """Reconcile on any catalog change, then ask the host to redraw.

        We don't inspect the event list: any event might change the union
        (a panel registers / unregisters / reloads with a different
        ``redraw_on=``). Drop all subs and recompute. The catalog change
        can mean new signal types appeared, so the current rendered state
        may be stale — ask for a redraw too.

        The session bus is the event loop's, so a change reported on another
        thread (the library file watcher's) is reconciled on the loop, through
        the scheduler; one reported on the loop is reconciled at once.
        """
        del events  # consumed by the LifeCycleBatchCallback interface
        if on_event_loop():
            self._reconcile()
        else:
            self._scheduler.schedule(0, self._reconcile)

    def _reconcile(self) -> None:
        """Re-subscribe to the catalog's current signals and ask for a redraw, unless cleaned up since."""
        if not self._attached:
            return
        self._rebuild()
        self._request_redraw()
