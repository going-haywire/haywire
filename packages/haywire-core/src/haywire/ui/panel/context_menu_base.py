"""BaseContextMenuProvider — shared infrastructure for panel-driven context menus.

Concrete subclasses define their own intent methods (e.g. on_node_context,
on_file_context); the base provides _build_popup, the panel iteration
loop, and shared bookkeeping.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from haywire.ui import elements as hui
from haywire.ui.components.popup import Popup
from haywire.ui.panel.host_rendering import (
    counting_leaves,
    partition_panels,
    poll_surface,
    render_panels,
    render_path_extended,
)
from haywire.ui.panel.layout import PanelLayout

if TYPE_CHECKING:
    from haywire.core.session.context import SessionContext
    from haywire.core.session.session import Session
    from haywire.ui.panel.registry import PanelRegistry
    from haywire.ui.surface import Surface

logger = logging.getLogger(__name__)


class BaseContextMenuProvider:
    """Shared base for panel-driven context menu providers.

    Subclasses provide intent methods (e.g. on_node_context) and implement
    whatever Protocol the surfaces they open declare as ``provides``. They
    call ``_open_menu(surface, pos, on_close=...)`` to surface the menu. The
    base injects ``self`` as the ``actions`` host on each mounted panel, so
    panel bodies reach the host via ``self.actions``.

    The host renders only the *root* surface's panels; anything nested is a
    panel's own ``render_surface`` call.
    """

    def __init__(
        self,
        context: SessionContext,
        session: Session,
        panel_registry: PanelRegistry,
    ):
        self._context = context
        self._session = session
        self._panel_registry = panel_registry
        self._open_popup: Popup | None = None

    def _build_popup(self, pos: tuple[float, float]) -> Popup:
        """Build a Popup at the given position. Extracted for testability.

        ``clamp_to_viewport`` keeps the menu on-screen when ``pos`` sits near
        an edge — e.g. the account menu, which opens from a header icon
        pinned at the far-right edge and would otherwise overshoot.
        """
        return Popup(
            position_x=pos[0],
            position_y=pos[1],
            backdrop_click_close=True,
            clamp_to_viewport=True,
        )

    def close_open_menu(self) -> None:
        """Dismiss the menu this provider currently has open, if any.

        **Call this before a new gesture seeds any state, not from inside
        ``_open_menu``.** Closing fires the previous popup's ``on_close``,
        which resets that gesture's edit state and its ``_OpenMenuContext``.
        By the time ``_open_menu`` runs, the *new* gesture has already written
        both — an intent handler sets ``active_node`` / ``pending_connection``
        and only then opens the menu — so closing there would have the old
        cleanup wipe the new gesture's context. The single dispatch point
        (``ContextMenuHandlers.process_context_menu``) is early enough that the
        old cleanup can only touch the gesture it belongs to.

        Closing is what clears ``_open_popup``, via that ``on_close`` — so this
        must not clear the attribute itself, or the cleanup would see a
        provider with no open menu and the two would disagree.
        """
        if self._open_popup is not None:
            self._open_popup.close()

    def _open_menu(
        self,
        surface: type[Surface],
        pos: tuple[float, float],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        """Gate the surface, render its tree into a hidden popup, keep it if a leaf drew.

        Emptiness is a property of the tree, not the root surface (ADR-0029):
        a layout panel polls true unconditionally, so the popup is built
        invisible, the whole tree rendered into it, and it opens only if a
        leaf panel — one declaring no ``hosts=`` — drew through ``draw()`` or
        ``draw_disabled()``, or a ``hui.submenu_row`` or ``hui.flyout`` whose
        body did. Otherwise
        it is deleted at once, reclaiming the subtree.

        An opened popup is deleted once it is dismissed, by a row's command or
        a click beside it: after ``on_close`` has run, on the event loop's next
        turn, so a command that closed the menu finishes in its own row first.

        Args:
            on_close: Cleanup run once the menu is dismissed, or immediately
                if no popup opens. Intent handlers set edit state before
                calling here and rely on this to reset it.
        """

        def _wrapped_on_close() -> None:
            self._open_popup = None
            if on_close is not None:
                try:
                    on_close()
                except Exception as exc:
                    logger.exception(f"on_close handler raised: {exc}")

        # Gate the surface before building anything. A surface that does not
        # apply costs nothing and takes the cheap early return, which is what
        # keeps the common paths off the render-then-discard path below.
        if not poll_surface(surface, self._context):
            _wrapped_on_close()
            return

        panels = self._panel_registry.get_panels(surface)
        applies, disabled = partition_panels(panels, self._context)
        if not applies and not disabled:
            _wrapped_on_close()
            return

        satisfied, host = self._host_for(surface)
        if not satisfied:
            _wrapped_on_close()
            return

        popup = self._build_popup(pos)
        layout = PanelLayout(popup.content)

        # A popup is a menu *level*: push the root flyout-sibling group around
        # its content so any submenu rows drawn inside — on this surface or
        # any nested one — share one group and close each other. It is also
        # the menu root, so a command row anywhere inside closes the popup.
        with counting_leaves() as leaves, render_path_extended(surface.id):
            with popup.content, hui.open_flyout_group(dismiss=popup.close):
                render_panels(
                    surface,
                    applies,
                    disabled,
                    self._context,
                    layout,
                    actions_host=host,
                    registry=self._panel_registry,
                )
            drew = leaves() > 0

        if not drew:
            popup.delete()
            _wrapped_on_close()
            return

        def _close_and_discard() -> None:
            _wrapped_on_close()
            _delete_once_handler_returns(popup)

        self._open_popup = popup
        popup.on_close(_close_and_discard)
        popup.open()

    def _host_for(self, surface: type[Surface]) -> tuple[bool, object | None]:
        """``(contract_satisfiable, host)`` for this surface's panels.

        - ``(True, self)`` — the surface's ``provides`` Protocol is satisfied
          here, and its panels reach this provider through ``self.actions``.
        - ``(True, None)`` — the surface declares no ``provides``, so its
          panels render with ``actions=None`` and never call it. The common
          case for a third-party surface, which cannot extend the Protocol
          (ADR-0029).
        - ``(False, None)`` — the surface demands verbs this provider lacks.
          An authoring error, reported as one, and the only case that aborts.
        """
        want = getattr(surface, "provides", None)
        if want is None:
            return True, None
        if not isinstance(self, want):
            logger.warning(
                "%s does not satisfy %s, required by surface %r — no menu opened.",
                type(self).__name__,
                want.__name__,
                surface.id,
            )
            return False, None
        return True, self


def _delete_once_handler_returns(popup: Popup) -> None:
    """Delete ``popup`` and its subtree on the event loop's next turn, unless already gone.

    The handler that closed it may run in a row inside it, whose slot a delete now would
    remove under it (``.insights/feedback_nicegui_async.md``, section 2). A coroutine that
    closes the menu and then awaits is past that turn: it takes ``ui.context.client`` first.
    """

    def _delete() -> None:
        if not popup.is_deleted:
            popup.delete()

    asyncio.get_running_loop().call_soon(_delete)
