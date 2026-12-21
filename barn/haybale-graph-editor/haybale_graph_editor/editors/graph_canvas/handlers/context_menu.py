"""ContextMenuHandlers, IContextMenuProvider, and SessionContextMenuProvider.

ContextMenuHandlers translates canvas context-menu events into provider intent
calls.  The provider decides how to surface the menu.

Design:
- IContextMenuProvider defines *intent* methods, not imperative "show" calls.
- SessionContextMenuProvider is the panel-driven implementation: it updates
  SessionContext, then opens one Surface, whose panels the shared host
  machinery gates, filters and draws into a Popup.
- ContextMenuHandlers accepts any IContextMenuProvider and never imports
  concrete implementations directly.

Dispatch shape (ADR-0029, Routing). The canvas detects **structurally** what
it already knows — pin, node, edge, empty canvas — from the attributes those
carry for dragging, selection and routing, and which surface each opens is the
framework's decision rather than the skin's. The one **declarative** path is
``data-hw-menu-surface-id``, which exists only so a library can add a menu the
framework knows nothing about; its id may not resolve, and then nothing opens.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from haybale_graph_editor.editors.graph_canvas.event_handlers import handles_event
from haybale_graph_editor.editors.graph_canvas.handlers.selection import (
    copy_selection_event,
    remove_selection_event,
)
from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import VisualLayerHandlers
from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import LevelMode, PanelRegistry, SessionContext
from haywire.core.node.inspector import NodeInstanceInspector
from haywire.core.session.session import Session
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    ContextMenuSurfaceEvent,
    NodeSearchCanvasEvent,
    SyncEdgeConnectResumeEvent,
)
from haywire.ui.panel.context_menu_base import BaseContextMenuProvider
from haywire.ui.surface import surface_by_id

if TYPE_CHECKING:
    from haywire.core.edge.edge_wrapper import EdgeWrapper
    from haywire.core.graph.arrange import ArrangeScope
    from haywire.core.graph.edit_route import EditRoute
    from haywire.core.graph.stacking import Restack
    from haywire.core.types.enums import Propagation

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


class IContextMenuProvider:
    """Intent-based interface for surfacing context menus.

    Implementors receive *what* the user wants and decide *how* to show it.
    The method signatures use plain positional tuples for positions so
    implementations are not coupled to canvas-specific types.
    """

    def close_open_menu(self) -> None:
        """Dismiss whatever menu is currently open, if any.

        Not an intent — a lifecycle verb the dispatcher calls before routing a
        new gesture, so a second right-click replaces the open menu instead of
        stacking on it.

        .. warning::
           This class is a plain interface, not a ``typing.Protocol``, and
           concrete providers list it **first**
           (``SessionContextMenuProvider(IContextMenuProvider,
           BaseContextMenuProvider)``). So every ``...`` body here **shadows**
           the mixin's real implementation via the MRO — silently, since the
           stub returns ``None`` rather than raising. Anything declared here
           must therefore be re-declared on the concrete provider, which is
           why the intent methods below all reappear there.
        """
        ...

    def on_canvas_context(
        self,
        pos: tuple[float, float],
        canvas_pos: tuple[float, float],
        pending_connection: dict | None = None,
    ) -> None:
        """User right-clicked on empty canvas space."""
        ...

    def on_node_search(
        self,
        pos: tuple[float, float],
        canvas_pos: tuple[float, float],
        pending_connection: dict | None = None,
    ) -> None:
        """User asked for the node search (``SearchNodes``) at a canvas point."""
        ...

    def on_edge_context(
        self,
        pos: tuple[float, float],
        edge_id: str,
        edge: Any,
        state: Any,
        at_sink_end: bool = False,
        canvas_pos: tuple[float, float] | None = None,
    ) -> None:
        """User right-clicked on an edge."""
        ...

    def on_selection_context(
        self,
        pos: tuple[float, float],
        nodes: list,
        edges: list,
    ) -> None:
        """User right-clicked on a multi-element selection."""
        ...

    def on_surface_context(
        self,
        pos: tuple[float, float],
        node_id: str,
        surface_id: str,
    ) -> None:
        """User right-clicked an element carrying data-hw-menu-surface-id."""
        ...

    def on_port_context(
        self,
        pos: tuple[float, float],
        node_id: str,
        port_id: str,
    ) -> None:
        """User right-clicked a pin (detected structurally from data-pin-id)."""
        ...


# ---------------------------------------------------------------------------
# Per-popup gesture state
# ---------------------------------------------------------------------------


@dataclass
class _OpenMenuContext:
    """Per-popup gesture state held by SessionContextMenuProvider.

    Created when _open_menu opens a popup; cleared on popup close.
    """

    click_pos: tuple[float, float]
    canvas_pos: tuple[float, float] | None = None
    pending_connection: dict | None = None
    edge_state: Any = None
    edge_reconnect_end: bool = False


# ---------------------------------------------------------------------------
# Session-context-driven provider
# ---------------------------------------------------------------------------


class SessionContextMenuProvider(IContextMenuProvider, BaseContextMenuProvider):
    """Panel-driven IContextMenuProvider implementation.

    On each intent call this provider:
    1. Updates SessionContext (active_node/edge/port).
    2. Opens one Surface; the base gates it, partitions its panels and
       renders the tree into a Popup, keeping the popup only if a leaf drew.
    3. Registers a close callback that clears active_port/active_edge and
       resumes any pending edge-drag connection.

    It implements every Protocol the surfaces it opens declare — GraphActions,
    EdgeActions, SelectionActions and PortActions — which the base checks
    before injecting itself as the host.

    Inherits popup/registry/poll/draw machinery from BaseContextMenuProvider.
    """

    def __init__(
        self,
        context: SessionContext,
        session: Session,
        panel_registry: PanelRegistry,
        on_emit_event: Callable | None = None,
        on_emit_sync_event: Callable | None = None,
        canvas_vue: Any | None = None,
    ):
        super().__init__(context, session, panel_registry)
        self._on_emit_event = on_emit_event
        self._on_emit_sync_event = on_emit_sync_event
        self._canvas_vue = canvas_vue
        self._open_ctx: _OpenMenuContext | None = None  # per-popup gesture state

    def close_open_menu(self) -> None:
        """Dismiss the open menu — see ``BaseContextMenuProvider``.

        Re-declared purely to defeat the MRO: ``IContextMenuProvider`` is
        listed first among this class's bases, so its ``...`` stub would
        otherwise shadow the mixin's implementation and this would become a
        silent no-op. That is exactly what happened when the verb was first
        added, and nothing failed — the menu simply never closed.
        """
        BaseContextMenuProvider.close_open_menu(self)

    def _open_menu(
        self,
        surface: type,  # type[Surface] but loose to avoid a circular import
        pos: tuple[float, float],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        """Canvas-specific _open_menu: manage gesture state, then delegate to base.

        The _open_ctx gesture state is populated by intent handlers before
        calling this method; here we ensure it exists and update click_pos,
        then pass the canvas-specific cleanup as an on_close to the base.

        The ``on_close`` parameter is accepted for signature compatibility with
        the base; canvas intent methods do not use it (they rely on the
        canvas-specific ``_on_close`` defined below).
        """
        # Open _OpenMenuContext for this popup; the intent handlers above
        # (on_canvas_context, on_edge_context, etc.) populated the rest of
        # its fields before calling _open_menu.
        if self._open_ctx is None:
            # Defensive: an intent handler called _open_menu without
            # building _open_ctx. Build a minimal one.
            self._open_ctx = _OpenMenuContext(click_pos=pos)
        else:
            self._open_ctx.click_pos = pos

        def _on_close() -> None:
            edit_state = self._context.data[EditState]
            edit_state.active_port = None
            edit_state.active_edge = None
            # Resume drag if pending_connection wasn't consumed
            pending = self._open_ctx.pending_connection if self._open_ctx else None
            self._open_ctx = None
            # Note: base's _wrapped_on_close clears self._open_popup; don't duplicate it here.
            if pending is not None and self._on_emit_sync_event:
                self._on_emit_sync_event(SyncEdgeConnectResumeEvent())

        super()._open_menu(surface, pos, on_close=_on_close)

    def on_canvas_context(self, pos, canvas_pos, pending_connection=None):
        from haybale_graph_editor.surfaces import GraphContext

        self._open_ctx = _OpenMenuContext(
            click_pos=pos,
            canvas_pos=canvas_pos,
            pending_connection=pending_connection,
        )
        self._open_menu(GraphContext, pos)

    def on_node_search(self, pos, canvas_pos, pending_connection=None):
        """Open the node search at ``pos``; a node picked there lands at ``canvas_pos``.

        ``pending_connection`` is the dragged connection the canvas paused, if any: the
        picked node is wired to it, and closing the search without a pick resumes the drag.
        """
        from haybale_graph_editor.surfaces import NodeSearch

        self._open_ctx = _OpenMenuContext(
            click_pos=pos,
            canvas_pos=canvas_pos,
            pending_connection=pending_connection,
        )
        self._open_menu(NodeSearch, pos)

    def on_edge_context(self, pos, edge_id, edge, state, at_sink_end=False, canvas_pos=None):
        from haybale_graph_editor.surfaces import EdgeMenu

        graph = self._context.data[EditState].active_graph
        if graph is not None:
            wrapper = graph.get_edge_wrapper(edge_id)
            if wrapper is not None:
                self._context.data[EditState].active_edge = wrapper

        self._open_ctx = _OpenMenuContext(
            click_pos=pos,
            canvas_pos=canvas_pos,
            edge_state=state,
            edge_reconnect_end=at_sink_end,
        )
        self._open_menu(EdgeMenu, pos)

    def on_port_context(self, pos, node_id, port_id):
        """Open the pin menu. The surface is the framework's decision.

        Reached structurally (``data-pin-id``), so a skin no longer decides
        whether a pin has a menu at all and cannot suppress the built-in one.
        """
        from haybale_graph_editor.surfaces import PinMenu

        graph = self._context.data[EditState].active_graph
        if graph is not None:
            wrapper = graph.get_node_wrapper(node_id)
            if wrapper is not None:
                port = wrapper.node.ports.get(port_id)
                edit_state = self._context.data[EditState]
                edit_state.active_node = wrapper
                edit_state.active_port = port
                self._context.active_component = wrapper.registry_key

        self._open_ctx = _OpenMenuContext(click_pos=pos)
        self._open_menu(PinMenu, pos)

    def on_selection_context(self, pos, nodes, edges):
        from haybale_graph_editor.surfaces import SelectionMenu

        # Seed the Selection axis from the event payload so the menu's panels
        # poll against fresh state — independent of whether a separate
        # selectionChanged event has landed yet. Mirrors on_node_context,
        # which writes active_node from its own event.
        edit = self._context.data[EditState]
        edit.selected_nodes = set(nodes)
        edit.selected_edges = set(edges)
        # Keep the Active axis (inspector subject) inside the selection. The
        # active element the browser's selectionChanged set stays when it was
        # right-clicked; otherwise the first selected one in graph order takes
        # its place, so the choice never depends on set order.
        graph = edit.active_graph
        if graph is not None:
            active_node = edit.active_node
            if active_node is None or active_node.node_id not in edit.selected_nodes:
                active_node = next(
                    (w for w in graph.list_node_wrappers() if w.node_id in edit.selected_nodes), None
                )
            active_edge = edit.active_edge
            if active_edge is None or active_edge.edge_id not in edit.selected_edges:
                active_edge = next(
                    (w for w in graph.list_edge_wrappers() if w.edge_id in edit.selected_edges), None
                )
            edit.active_node = active_node
            edit.active_edge = active_edge

        self._open_ctx = _OpenMenuContext(click_pos=pos)
        self._open_menu(SelectionMenu, pos)

    def on_surface_context(self, pos, node_id, surface_id):
        """Open whatever surface the DOM attribute named.

        **No fallback.** The old ``or NodeFocus`` is what made the node
        inspector reachable by default from a right-click, giving it a second,
        menu-shaped duty nobody declared. Deleting the branch deletes the
        problem: an unresolved id logs and opens nothing.

        **No addressability check** either. Every id in that attribute was
        typed by someone, so there is no default left to misfire. An id naming
        an inspector renders inspector panels with no host — inert, since
        inspector panels never call ``self.actions`` — and its author sees it
        on the first right-click.
        """
        graph = self._context.data[EditState].active_graph
        if graph is not None and node_id:
            wrapper = graph.get_node_wrapper(node_id)
            if wrapper is not None:
                self._context.data[EditState].active_node = wrapper
                self._context.active_component = wrapper.registry_key

        surface = surface_by_id(surface_id)
        if surface is None:
            logger.warning("No surface registered for id %r", surface_id)
            return

        self._open_ctx = _OpenMenuContext(click_pos=pos)
        self._open_menu(surface, pos)

    # ------------------------------------------------------------------
    # ContextMenuActions Protocol implementations
    # ------------------------------------------------------------------

    def _emit(self, event) -> None:
        """Emit an event from a context-menu action.

        Leaves the menu open: whether a command closes it is the row's
        ``closes=`` (see ``hui.menu_row``).
        """
        if self._on_emit_event:
            self._on_emit_event(event)

    def _emit_sync(self, event) -> None:
        """Emit a sync event (a Python→Vue round-trip, e.g. paste) from a context-menu action."""
        if self._on_emit_sync_event:
            self._on_emit_sync_event(event)

    # CanvasContextActions

    def create_node_at_click(self, registry_key: str) -> None:
        """Emit NodeCreateRequestEvent at the click's canvas position.

        If the menu was opened mid-drag from a pin, the pending_connection
        dict is forwarded on the event so the visual layer can auto-wire
        the new node. Mark it consumed so the popup-close path does not
        also emit SyncEdgeConnectResumeEvent.
        """
        from haywire.ui.components.graph.event_definitions import NodeCreateRequestEvent

        if self._open_ctx is None or self._open_ctx.canvas_pos is None:
            return
        x, y = self._open_ctx.canvas_pos
        pending = self._open_ctx.pending_connection
        self._open_ctx.pending_connection = None
        self._emit(
            NodeCreateRequestEvent(
                registryKey=registry_key,
                position={"x": x, "y": y},
                pending_connection=pending,
            )
        )

    def paste_at_click(self) -> None:
        """Ask Vue to read the OS clipboard and emit a paste at the click position."""
        from haywire.ui.components.graph.event_definitions import SyncRequestClipboardPasteEvent

        if self._open_ctx is None or self._open_ctx.canvas_pos is None:
            return
        x, y = self._open_ctx.canvas_pos
        self._emit_sync(SyncRequestClipboardPasteEvent(canvasX=x, canvasY=y))

    def open_new_node_wizard(self) -> None:
        """Emit OpenNewNodeWizardEvent carrying the click's canvas position.

        The position travels on the event because the gesture state is gone
        once the menu closes, and Place needs it later.
        """
        from haywire.ui.components.graph.event_definitions import OpenNewNodeWizardEvent

        if self._open_ctx is None or self._open_ctx.canvas_pos is None:
            return
        x, y = self._open_ctx.canvas_pos
        self._emit(OpenNewNodeWizardEvent(position={"x": x, "y": y}))

    def pending_connection(self) -> dict | None:
        """Return the connection dragged when the open menu opened, or ``None``.

        Its keys are those of ``NodeCreateRequestEvent.pending_connection``.
        """
        return self._open_ctx.pending_connection if self._open_ctx is not None else None

    def open_node_search(self) -> None:
        """Swap the open canvas menu for the node search at the same click.

        The dragged connection, if any, passes to the search, so closing the menu does
        not resume the drag in between.
        """
        ctx = self._open_ctx
        if ctx is None or ctx.canvas_pos is None:
            return
        pending = ctx.pending_connection
        ctx.pending_connection = None
        self.close_open_menu()
        self.on_node_search(ctx.click_pos, ctx.canvas_pos, pending_connection=pending)

    def focus_on_graph(self) -> None:
        """Fit the viewport to show every node in the graph.

        Pure client-side viewport op — no event round-trip needed, unlike
        paste/create-node, since it doesn't touch graph state. Runs directly
        against the Vue zoom container the canvas was built with.
        """
        zoom_container = getattr(self._canvas_vue, "zoom_container", None)
        if zoom_container is not None:
            zoom_container.center_on_content()

    def trim_canvas(self) -> None:
        """Emit TrimCanvasEvent; the canvas the menu opened on applies it."""
        from haywire.ui.components.graph.event_definitions import TrimCanvasEvent

        self._emit(TrimCanvasEvent())

    # EdgeContextActions

    def delete_edge(self, edge_id: str) -> None:
        from haywire.ui.components.graph.event_definitions import UserRemoveEvent

        self._emit(UserRemoveEvent(nodes=[], edges=[edge_id]))

    def reconnect_active_edge(self) -> None:
        """Emit SyncEdgeReconnectEvent for the active edge, anchored on ``_reconnect_anchor()``.

        Reads `ctx.data[EditState].active_edge` (the edge to reconnect)
        and `self._open_ctx.edge_reconnect_end` (which end was right-clicked).
        Panels never pass these as arguments — the provider holds them as
        gesture state. Does nothing when neither end has a pin to anchor on.
        """
        from haywire.ui.components.graph.event_definitions import SyncEdgeReconnectEvent

        wrapper = self._context.data[EditState].active_edge
        anchor = self._reconnect_anchor()
        if wrapper is None or anchor is None:
            return

        anchor_node_id, anchor_pin_id, anchor_end = anchor
        self._emit(
            SyncEdgeReconnectEvent(
                edge_id=wrapper._edge_id,
                anchorNodeId=anchor_node_id,
                anchorPinId=anchor_pin_id,
                anchorEnd=anchor_end,
            )
        )

    def can_reconnect_active_edge(self) -> bool:
        """True when the active edge has an end with a pin a reconnect drag can start from."""
        return self._reconnect_anchor() is not None

    def _reconnect_anchor(self) -> tuple[str, str, str] | None:
        """The ``(node_id, port_id, end)`` a reconnect drag starts from, or ``None``.

        The end away from the click anchors the drag and the clicked end follows
        the pointer. An end whose port is gone (its edge is drawn to the node's
        ghost pin) cannot anchor, so the other end does. ``end`` is the anchor's
        role in the old edge: ``"outlet"`` for the source, ``"inlet"`` for the
        sink. A swinglet anchor dropped on a pure inlet or outlet takes its
        orientation from that pure pin; between two swinglets it keeps ``end``.
        """
        wrapper = self._context.data[EditState].active_edge
        if wrapper is None or self._open_ctx is None:
            return None
        source = (wrapper.source_node_id, wrapper.outlet_port_id, "outlet")
        sink = (wrapper.sink_node_id, wrapper.inlet_port_id, "inlet")
        ends = (source, sink) if self._open_ctx.edge_reconnect_end else (sink, source)
        return next((end for end in ends if self._has_pin(end[0], end[1])), None)

    def _has_pin(self, node_id: str, port_id: str) -> bool:
        """True when the active graph's node ``node_id`` has a port ``port_id`` drawn as a pin."""
        graph = self._context.data[EditState].active_graph
        node_wrapper = graph.get_node_wrapper(node_id) if graph is not None else None
        if node_wrapper is None:
            return False
        try:
            port = node_wrapper.node.ports.get(port_id)
        except RuntimeError:
            # NodeWrapper.node raises for a node that is not built.
            return False
        return port is not None and port.has_pin()

    def split_edge_with_reroute(self, edge_id: str) -> None:
        """Emit SplitEdgeWithRerouteEvent for the right-clicked edge.

        The reroute node lands at the click position (canvas coords captured in
        the _OpenMenuContext). The visual layer handles the event and drives the
        editor's undoable split.
        """
        from haywire.ui.components.graph.event_definitions import SplitEdgeWithRerouteEvent

        if self._open_ctx is None or self._open_ctx.canvas_pos is None:
            return
        x, y = self._open_ctx.canvas_pos
        self._emit(SplitEdgeWithRerouteEvent(edge_id=edge_id, position={"x": x, "y": y}))

    def edge_propagation(self, edge_id: str) -> Propagation | None:
        """Return the propagation mode in effect on edge ``edge_id``, or ``None`` if no such edge exists."""
        wrapper = self._active_edge_wrapper(edge_id)
        return None if wrapper is None else wrapper.propagation

    def edge_propagation_locked(self, edge_id: str) -> bool:
        """True when edge ``edge_id`` exists and its propagation mode is locked."""
        wrapper = self._active_edge_wrapper(edge_id)
        return wrapper is not None and wrapper.locked_propagation is not None

    def toggle_edge_propagation(self, edge_id: str) -> Propagation | None:
        """Switch an edge between lazy and eager, redraw it, and report the new mode.

        Decided here, on each click, for the same reason as
        ``toggle_selection_collapsed``: the menu stays open after the row's
        click, so a value captured at draw time would only ever apply once.
        The switch is one undo step through the session's edit route. Returns the
        edge's mode unchanged when it is locked or the route hands out no
        ``Editor`` (below level mode edit), or ``None`` when there is no such edge.
        """
        from haybale_graph_editor.states.graph_app_state import route_for

        wrapper = self._active_edge_wrapper(edge_id)
        if wrapper is None:
            return None
        route = route_for(self._context)
        editor = route.editor() if route is not None else None
        # locked_propagation: the lock can arrive while the menu is open, its row still enabled.
        if editor is not None and wrapper.propagation is not None and wrapper.locked_propagation is None:
            editor.set_edge_propagation(edge_id, wrapper.propagation.toggled())
        return wrapper.propagation

    def _active_edge_wrapper(self, edge_id: str) -> EdgeWrapper | None:
        graph = self._context.data[EditState].active_graph
        return None if graph is None else graph.get_edge_wrapper(edge_id)

    # SelectionContextActions

    def copy_selection(self) -> None:
        """Emit UserCopySelectedEvent for the current ctx.data[EditState] selection."""
        edit = self._context.data[EditState]
        self._emit(copy_selection_event(edit.selected_nodes, edit.selected_edges))

    def delete_selection(self) -> None:
        """Emit UserRemoveEvent for the whole ctx.data[EditState] selection.

        Removal is a single undoable operation (editor.remove_elements).
        """
        edit = self._context.data[EditState]
        self._emit(remove_selection_event(edit.selected_nodes, edit.selected_edges))

    def redraw_selection(self) -> None:
        """Emit ElementRedrawEvent for every node/edge in the selection."""
        from haywire.ui.components.graph.event_definitions import ElementRedrawEvent

        edit = self._context.data[EditState]
        self._emit(
            ElementRedrawEvent(
                nodes=list(edit.selected_nodes),
                edges=list(edit.selected_edges),
            )
        )

    def revalidate_selection(self) -> None:
        """Emit ElementRevalidateEvent for every node/edge in the selection."""
        from haywire.ui.components.graph.event_definitions import ElementRevalidateEvent

        edit = self._context.data[EditState]
        self._emit(
            ElementRevalidateEvent(
                nodes=list(edit.selected_nodes),
                edges=list(edit.selected_edges),
            )
        )

    def reset_selection(self) -> None:
        """Emit ElementResetEvent for every node/edge in the selection."""
        from haywire.ui.components.graph.event_definitions import ElementResetEvent

        edit = self._context.data[EditState]
        self._emit(
            ElementResetEvent(
                nodes=list(edit.selected_nodes),
                edges=list(edit.selected_edges),
            )
        )

    def _selected_props(self):
        """The props bag of every selected node that still resolves.

        A selection can name a node that has since gone (deleted under a menu
        that was already open), so each lookup is checked rather than assumed.
        """
        edit = self._context.data[EditState]
        graph = edit.active_graph
        if graph is None:
            return []
        bags = []
        for node_id in edit.selected_nodes:
            wrapper = graph.get_node_wrapper(node_id)
            if wrapper is not None:
                props = wrapper.node.props
                if props is not None:
                    bags.append(props)
        return bags

    def _route(self) -> EditRoute | None:
        from haybale_graph_editor.states.graph_app_state import route_for

        return route_for(self._context)

    def set_selection_collapsed(self, collapsed: bool) -> None:
        """Fold or unfold every selected node as one undo step through the session's edit route (ADR 0032).

        Does nothing below level mode edit, or before a level is open. A node
        redraws because ``collapsed`` is in ``REDRAW_FIELDS``.
        """
        route = self._route()
        if route is None:
            return
        route.set_settings(self._selected_props(), "collapsed", collapsed, minimum=LevelMode.EDIT)

    def selection_is_collapsed(self) -> bool:
        """True when every selected node is folded.

        A mixed selection reads as "not folded", so :meth:`toggle_selection_collapsed`
        folds all of it rather than unfolding the folded ones.
        """
        bags = self._selected_props()
        return bool(bags) and all(getattr(p, "collapsed", False) for p in bags)

    def toggle_selection_collapsed(self) -> bool:
        """Flip the fold state of the selection, and report the new state.

        The decision is made HERE, on each click, rather than captured when the
        menu drew. The Collapse row keeps its menu open after a click, so a row
        that closed over the state it read at draw time would keep re-sending
        the same value, and the toggle would only ever work once.
        """
        collapsed = not self.selection_is_collapsed()
        self.set_selection_collapsed(collapsed)
        return collapsed

    def set_selection_detail(self, detail: str) -> None:
        """Set the density rank on every selected node as one undo step (ADR 0032).

        Goes through the session's edit route. Does nothing below level mode
        edit, or before a level is open.
        """
        route = self._route()
        if route is None:
            return
        route.set_settings(self._selected_props(), "detail", detail, minimum=LevelMode.EDIT)

    def clear_node_card_overrides(self) -> int:
        """Make EVERY node in the graph follow the graph's detail rank again.

        Returns how many nodes had an opinion to drop, so the caller can say so
        — a command that silently does nothing on an already-clean graph reads
        as broken.

        This is what keeps the graph tier usable over time. Mirrors are "unset
        tracks, set ignores" per hop, so each node the user re-ranks by hand
        permanently stops listening; without a way back, a graph-wide detail
        change gradually covers fewer and fewer nodes with no indication why.
        Collapse is NOT reset here: it is no longer inherited from the graph,
        so there is nothing for a node's own collapse state to fall back to.
        The resets go through the session's edit route as one undo step, so below
        level mode edit, or before a level is open, nothing is reset and it returns 0.
        """
        edit = self._context.data[EditState]
        graph = edit.active_graph
        route = self._route()
        if graph is None or route is None:
            return 0

        overridden = []
        for wrapper in graph.node_wrappers.values():
            props = getattr(getattr(wrapper, "node", None), "props", None)
            if props is not None and props._is_locally_set("detail"):
                overridden.append(props)
        if not overridden:
            return 0
        cleared = (
            len(overridden) if route.reset_settings(overridden, "detail", minimum=LevelMode.EDIT) else 0
        )
        logger.info(f"cleared detail overrides on {cleared} node(s)")
        return cleared

    def clear_selection_detail_overrides(self) -> None:
        """Drop each selected node's own detail rank so it follows its graph again.

        The counterpart to ``set_selection_detail``: without it a node that has
        ever been given a rank by hand is pinned forever, and the graph tier
        can never reassert over it ("unset tracks, set ignores"). Collapse is
        NOT reset here: it is no longer inherited from the graph, so there is
        nothing for a node's own collapse state to fall back to. The resets go
        through the session's edit route as one undo step: below level mode
        edit, or before a level is open, nothing changes.
        """
        route = self._route()
        if route is None:
            return
        route.reset_settings(self._selected_props(), "detail", minimum=LevelMode.EDIT)

    def add_to_stage(self) -> None:
        """Emit AddToStageEvent for the whole selection."""
        from haywire.ui.components.graph.event_definitions import AddToStageEvent

        edit = self._context.data[EditState]
        self._emit(AddToStageEvent(node_ids=list(edit.selected_nodes)))

    def remove_from_stage(self) -> None:
        """Emit RemoveFromStageEvent for the whole selection."""
        from haywire.ui.components.graph.event_definitions import RemoveFromStageEvent

        edit = self._context.data[EditState]
        self._emit(RemoveFromStageEvent(node_ids=list(edit.selected_nodes)))

    def restack_selection(self, how: Restack) -> None:
        """Emit RestackEvent for the whole selection; the canvas the menu opened on applies it."""
        from haywire.ui.components.graph.event_definitions import RestackEvent

        edit = self._context.data[EditState]
        self._emit(RestackEvent(node_ids=list(edit.selected_nodes), how=how.value))

    def arrange_from(self, node_ids: list[str], scope: ArrangeScope) -> None:
        """Emit ArrangeNodesEvent from ``node_ids``; the canvas the menu opened on applies it."""
        from haywire.ui.components.graph.event_definitions import ArrangeNodesEvent

        self._emit(ArrangeNodesEvent(node_ids=list(node_ids), scope=scope.value))

    def select_from(self, node_id: str, scope: ArrangeScope) -> None:
        """Emit SelectConnectedEvent from ``node_id``; the canvas the menu opened on applies it."""
        from haywire.ui.components.graph.event_definitions import SelectConnectedEvent

        self._emit(SelectConnectedEvent(node_id=node_id, scope=scope.value))

    def rotate_selection(self, clockwise: bool) -> None:
        """Emit RotateNodesEvent for the whole selection; the canvas the menu opened on applies it."""
        from haywire.ui.components.graph.event_definitions import RotateNodesEvent

        edit = self._context.data[EditState]
        self._emit(RotateNodesEvent(node_ids=sorted(edit.selected_nodes), clockwise=clockwise))

    def arrange_graph(self) -> None:
        """Emit ArrangeNodesEvent for the whole graph."""
        from haywire.core.graph.arrange import ArrangeScope
        from haywire.ui.components.graph.event_definitions import ArrangeNodesEvent

        self._emit(ArrangeNodesEvent(node_ids=[], scope=ArrangeScope.ALL.value))

    def dissolve_reroute(self, node_id: str) -> None:
        """Emit DissolveRerouteEvent for the given reroute node.

        The visual layer handles the event and drives the editor's undoable
        dissolution of the reroute node back into a direct connection.
        """
        from haywire.ui.components.graph.event_definitions import DissolveRerouteEvent

        self._emit(DissolveRerouteEvent(node_id=node_id))

    # SelectionActions — Group verbs

    def collapse_to_group(self) -> None:
        """Emit CollapseToGroupEvent for the whole selection."""
        from haywire.ui.components.graph.event_definitions import CollapseToGroupEvent

        edit = self._context.data[EditState]
        self._emit(CollapseToGroupEvent(node_ids=list(edit.selected_nodes)))

    def expand_group(self, node_id: str) -> None:
        """Emit ExpandGroupEvent for the given Graph-node."""
        from haywire.ui.components.graph.event_definitions import ExpandGroupEvent

        self._emit(ExpandGroupEvent(node_id=node_id))

    def enter_group(self, node_id: str) -> None:
        """Emit EnterGroupEvent for the given Graph-node."""
        from haywire.ui.components.graph.event_definitions import EnterGroupEvent

        self._emit(EnterGroupEvent(node_id=node_id))

    def promote_to_macro(self, node_id: str) -> None:
        """Emit PromoteToMacroEvent for the given Graph-node."""
        from haywire.ui.components.graph.event_definitions import PromoteToMacroEvent

        self._emit(PromoteToMacroEvent(node_id=node_id))

    def detach_from_macro(self, node_id: str) -> None:
        """Emit DetachFromMacroEvent for the given macro placement."""
        from haywire.ui.components.graph.event_definitions import DetachFromMacroEvent

        self._emit(DetachFromMacroEvent(node_id=node_id))

    def revert_to_macro(self, node_id: str) -> None:
        """Emit RevertToMacroEvent for the given modified instance."""
        from haywire.ui.components.graph.event_definitions import RevertToMacroEvent

        self._emit(RevertToMacroEvent(node_id=node_id))

    def forget_macro_origin(self, node_id: str) -> None:
        """Emit ForgetMacroOriginEvent for the given modified instance."""
        from haywire.ui.components.graph.event_definitions import ForgetMacroOriginEvent

        self._emit(ForgetMacroOriginEvent(node_id=node_id))

    def clone_to_library(self, node_id: str) -> None:
        """Emit OpenNewNodeWizardEvent cloning the given node's class."""
        from haywire.ui.components.graph.event_definitions import OpenNewNodeWizardEvent

        self._emit(OpenNewNodeWizardEvent(node_id=node_id))

    # PortContextActions — setting demotion, promoted-port widget visibility

    def demote_setting(self, port_id: str) -> None:
        """Remove the promoted port for ``port_id`` on the right-clicked node, as one undo step."""
        self.remove_port(port_id)

    def remove_port(self, port_id: str) -> None:
        """Remove the user-created port ``port_id`` on the right-clicked node, as one undo step."""
        from haybale_graph_editor.states.graph_app_state import route_for

        wrapper = self._context.data[EditState].active_node
        route = route_for(self._context)
        editor = route.editor() if route is not None else None
        if wrapper is None or editor is None:
            return
        if editor.remove_port(wrapper.node_id, port_id):
            self._redraw_node(wrapper.node_id)

    def hide_port(self, port_id: str) -> None:
        """Hide the row of ``port_id`` on the right-clicked node, as one undo step.

        Needs level mode edit; the Ports panel shows it again.
        """
        from haybale_graph_editor.states.graph_app_state import route_for

        wrapper = self._context.data[EditState].active_node
        route = route_for(self._context)
        editor = route.editor() if route is not None else None
        if wrapper is None or editor is None:
            return
        if editor.set_port_hidden(wrapper.node_id, port_id, True):
            self._redraw_node(wrapper.node_id)

    def reset_setting(self, port_id: str) -> None:
        """Reset the setting behind the promoted port ``port_id`` to the value it takes when not set locally.

        The same act as the Properties row's Reset, reached from the pin, and
        written to the setting, so the setting no longer counts as set locally.
        Goes through the session's edit route: below level mode edit, before a
        level is open, or for a port matching no setting, nothing changes.
        """
        self._with_promoted_setting(
            port_id, lambda route, bag, name: route.reset_setting(bag, name, minimum=LevelMode.EDIT)
        )

    def clear_setting(self, port_id: str) -> None:
        """Set the setting behind ``port_id`` to absence (``OPTIONAL[T]`` only), through the edit route."""
        self._with_promoted_setting(
            port_id, lambda route, bag, name: route.set_setting(bag, name, None, minimum=LevelMode.EDIT)
        )

    def _with_promoted_setting(self, port_id: str, write: Callable[[EditRoute, Any, str], bool]) -> None:
        """Resolve ``port_id`` to its bag and field, apply *write* through the route, and redraw if it wrote.

        Ignores a port matching no setting, an absent route and a refused write.
        """
        from haywire.core.node.promotion import _resolve_promoted

        wrapper = self._context.data[EditState].active_node
        route = self._route()
        if wrapper is None or route is None:
            return
        try:
            bag, descriptor = _resolve_promoted(wrapper.node, port_id)
        except KeyError:
            return
        if write(route, bag, descriptor._attr_name):
            self._redraw_node(wrapper.node_id)

    def set_port_show_widget(self, port_id: str, strategy: str) -> None:
        """Set a promoted port's widget-visibility strategy from the pin menu.

        Takes the strategy by its enum *value* so the surface Protocol stays
        free of a core enum import. An unrecognised value is ignored rather
        than raised: the only caller builds its rows from the enum itself, so
        a bad value means a coding error, not user input worth a dialog.

        Needs level mode edit, and does nothing below it or before a level is
        open. The strategy is presentation kept in the promotion record, not a
        settings field, so it is written directly: not undoable, and it marks
        nothing unsaved (ADR 0055).
        """
        from haywire.api import ShowWidgetStrategy
        from haywire.core.node.promotion import set_promoted_show_widget

        wrapper = self._context.data[EditState].active_node
        route = self._route()
        if wrapper is None or route is None or not route.allows(LevelMode.EDIT):
            return
        try:
            resolved = ShowWidgetStrategy(strategy)
        except ValueError:
            logger.warning("set_port_show_widget: unknown strategy %r — ignored", strategy)
            return
        set_promoted_show_widget(wrapper.node, port_id, resolved)
        self._redraw_node(wrapper.node_id)

    def _redraw_node(self, node_id: str) -> None:
        """Emit ElementRedrawEvent for a single node (refresh its pins)."""
        from haywire.ui.components.graph.event_definitions import ElementRedrawEvent

        self._emit(ElementRedrawEvent(nodes=[node_id], edges=[]))


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


class ContextMenuHandlers:
    """Handle context-menu canvas events.

    Reads edge data from VisualLayerHandlers (via the get_edge accessor) and
    delegates all menu-surface decisions to an IContextMenuProvider.
    Menu events are declared ``EDIT``-only, so the dispatcher refuses them
    below level mode ``EDIT``.
    """

    def __init__(
        self,
        visual_layer: VisualLayerHandlers,
        provider: IContextMenuProvider,
    ):
        self.visual_layer = visual_layer
        self.provider = provider

    @handles_event(
        ContextMenuCanvasEvent,
        ContextMenuEdgeEvent,
        ContextMenuSelectedEvent,
        ContextMenuSurfaceEvent,
        ContextMenuPortEvent,
        NodeSearchCanvasEvent,
    )
    def process_context_menu(self, event):
        """Route context-menu events to the provider as intent calls.

        The dispatcher refuses these events below level mode ``EDIT``.

        A menu already open is dismissed first, so right-clicking a second node
        swaps menus in one gesture rather than stacking two live popups. This
        has to happen HERE rather than in ``_open_menu``: the intent handlers
        below seed ``EditState`` and ``_OpenMenuContext`` before opening
        anything, and the previous menu's ``on_close`` resets exactly those —
        so closing any later would have the old gesture's cleanup wipe the new
        gesture's state.

        In the browser the right-click reaches the canvas directly: an open
        menu's overlay takes no input, and the popup closes itself on the
        press (``HwPopup._dismissesOutside``), so its close arrives here first.
        """
        self.provider.close_open_menu()

        if isinstance(event, ContextMenuCanvasEvent):
            logger.debug(f"Canvas context menu at ({event.screenX}, {event.screenY})")
            self.provider.on_canvas_context(
                (event.screenX, event.screenY),
                (event.canvasX, event.canvasY),
                pending_connection=_pending_connection(event, self.visual_layer.graph),
            )

        elif isinstance(event, NodeSearchCanvasEvent):
            logger.debug(f"Node search at ({event.screenX}, {event.screenY})")
            self.provider.on_node_search(
                (event.screenX, event.screenY),
                (event.canvasX, event.canvasY),
                pending_connection=_pending_connection(event, self.visual_layer.graph),
            )

        elif isinstance(event, ContextMenuEdgeEvent):
            logger.debug(f"Edge context menu for {event.edge_id} at ({event.screenX}, {event.screenY})")
            edge_wrapper = self.visual_layer.graph.get_edge_wrapper(event.edge_id)
            if edge_wrapper is not None:
                self.provider.on_edge_context(
                    (event.screenX, event.screenY),
                    event.edge_id,
                    edge_wrapper.edge,
                    edge_wrapper.get_state(),
                    at_sink_end=event.atSinkEnd,
                    canvas_pos=(event.canvasX, event.canvasY),
                )

        elif isinstance(event, ContextMenuSelectedEvent):
            logger.debug(
                f"Selection context menu at ({event.screenX}, {event.screenY}) "
                f"for {len(event.selectedNodes)} nodes, {len(event.selectedEdges)} connections"
            )
            self.provider.on_selection_context(
                (event.screenX, event.screenY),
                event.selectedNodes,
                event.selectedEdges,
            )

        elif isinstance(event, ContextMenuSurfaceEvent):
            logger.debug(
                f"Surface context menu surface={event.surfaceId!r} "
                f"for node {event.nodeId} at ({event.screenX}, {event.screenY})"
            )
            self.provider.on_surface_context(
                (event.screenX, event.screenY),
                event.nodeId,
                event.surfaceId,
            )

        elif isinstance(event, ContextMenuPortEvent):
            logger.debug(
                f"Pin context menu for port {event.portId} on node {event.nodeId} "
                f"at ({event.screenX}, {event.screenY})"
            )
            self.provider.on_port_context(
                (event.screenX, event.screenY),
                event.nodeId,
                event.portId,
            )


def _pending_connection(event: ContextMenuCanvasEvent | NodeSearchCanvasEvent, graph: Any) -> dict | None:
    """The dragged connection the canvas paused for ``event``, or ``None`` when none was dragged.

    Beside what the pin advertises, ``type`` is the chain its values travel as, read from
    the dragged port (``ARRAY[FILE_PATH]``, where the pin names only ``ARRAY``); empty when
    the port is gone.
    """
    if not event.pendingPinId:
        return None
    return {
        "pin_id": event.pendingPinId,
        "node_id": event.pendingNodeId,
        "pin_dir": event.pendingPinDir,
        "wire": event.pendingWire,
        "data_type": event.pendingDataType,
        "type": _stored_chain(graph, event.pendingNodeId, event.pendingPinId),
    }


def _stored_chain(graph: Any, node_id: str, pin_id: str) -> list[str]:
    """The chain the port *pin_id* of node *node_id* passes values as, or ``[]`` without one."""
    wrapper = graph.get_node_wrapper(node_id) if graph is not None else None
    if wrapper is None:
        return []
    port = next((p for p in NodeInstanceInspector(wrapper.node).ports() if p.id == pin_id), None)
    return list(port.stored_chain) if port is not None else []
