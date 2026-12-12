"""VisualLayerHandlers — node/edge visual registry and graph-sync events.

Owns: node_panels, edge_states.
Responsible for:
- Translating ValidationResult into add/remove/update visual calls
- Managing the Python-side registry of UINode objects and edge visual states
- Emitting sync events to the Vue canvas component

Edges are emitted in ONE batched ``SyncAllEdgesEvent`` per validation pass, not
one message per edge. Each server->client message costs the client roughly
0.15 ms per mounted node regardless of payload size, so a per-edge message made
opening a graph O(nodes x edges): 672 edges on a 128-node graph took 18.9 s to
reach the screen, against 184 ms for the same edges delivered in one message.
"""

from __future__ import annotations

import asyncio
import logging
import time
import traceback
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import Client, ui

from haybale_graph_editor.editors.graph_canvas.event_handlers import handles_event
from haybale_graph_editor.editors.graph_canvas.ui_edge import (
    EdgeVisualState,
    edge_sync_payload,
    edge_visual_state,
)
from haybale_graph_editor.editors.graph_canvas.ui_node import UINode
from haybale_graph_editor.states.edit_state import EditState
from haywire.api import BaseNode, MacroRegistry
from haywire.api.workbench import AccessTier, LevelMode, RevealComponentDocs
from haywire.core.edge.edge_wrapper import EdgeWrapper
from haywire.core.execution import gc_freeze
from haywire.core.graph.stacking import Restack
from haywire.core.graph.stage import stage_takes_edge
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.inspector import NodeInstanceInspector
from haywire.core.node.layout import PATCH, LayoutChannel
from haywire.core.types.wire import port_fits
from haywire.ui.components.graph.event_definitions import (
    AddToStageEvent,
    CanvasMountedEvent,
    CollapseToGroupEvent,
    DetachFromMacroEvent,
    DissolveRerouteEvent,
    EdgeCreatedEvent,
    EdgeReconnectStartedEvent,
    ElementRedrawEvent,
    ElementResetEvent,
    ElementRevalidateEvent,
    EnterGroupEvent,
    ExpandGroupEvent,
    ForgetMacroOriginEvent,
    NodeCreateRequestEvent,
    NodesMeasuredEvent,
    OpenNewNodeWizardEvent,
    PromoteToMacroEvent,
    RemoveFromStageEvent,
    RestackEvent,
    RevertToMacroEvent,
    ShowNodeDocsEvent,
    SplitEdgeWithRerouteEvent,
    SyncAllEdgesEvent,
    SyncCanvasClearEvent,
    SyncEdgeConnectCancelEvent,
    SyncEdgeReconnectEvent,
    SyncEdgeRemovalEvent,
    SyncNodePositionEvent,
    SyncNodeRemovalEvent,
    SyncNodeSizeEvent,
    SyncSelectionsEvent,
    UserRemoveEvent,
)

if TYPE_CHECKING:
    from haywire.api import NodeWrapper
    from haywire.api.workbench import BaseGraph, SessionContext
    from haywire.core.graph.edit_route import EditRoute
    from haywire.ui.components.graph.canvas import GraphCanvasVue
    from haywire.ui.skin.factory import SkinFactory

logger = logging.getLogger(__name__)

#: The notice when a stage canvas refuses an edge it would not draw.
STAGE_EDGE_REFUSED = "This connection would not show on the stage. Make it in the patch view."

#: Canvas units to the right of a cloned node where Place puts its clone.
_CLONE_OFFSET_X = 280.0

#: The card size assumed for a node not yet drawn, in canvas units; matches ``pan.vue``'s fit fallback.
_FIT_CARD_SIZE = (200.0, 100.0)


def summarize_compatibility(node_warning_count: int, library_messages: list[str]) -> str | None:
    """Build the on-open compatibility summary text, or None if nothing to report.

    Pure/UI-free so it is unit-testable. Library-wide messages are listed
    verbatim; per-node warnings are summarised as a count (the badges carry
    the detail per node).
    """
    if node_warning_count == 0 and not library_messages:
        return None
    parts: list[str] = []
    if node_warning_count:
        noun = "node" if node_warning_count == 1 else "nodes"
        parts.append(
            f"{node_warning_count} {noun} were saved with an older library "
            f"version and may not reflect later changes (see the warning badges)."
        )
    parts.extend(library_messages)
    return " ".join(parts)


class VisualLayerHandlers:
    """Manage the Python-side visual registry for the graph canvas.

    Owns node_panels and edge_states, and keeps them in sync with the graph
    by processing ValidationResult objects from the graph's validation callback.
    """

    # Class default too, so an instance built without __init__ reads the patch.
    channel: LayoutChannel = PATCH

    reports_compatibility: bool | None = None
    """Whether this canvas reports the load's compatibility summary; ``None`` leaves it to the
    patch canvas, which reports, while a stage canvas does not."""

    on_node_unmounted: Callable[[str], None] | None = None
    """Called with the node id when a node leaves this canvas because its channel membership
    ended (it left the stage); ``None`` reports nothing."""

    on_canvas_mounted: Callable[[], None] | None = None
    """Called when the canvas element mounts in the browser; ``None`` reports nothing."""

    on_nodes_redrawn: Callable[[list[NodeWrapper]], None] | None = None
    """Called after a batch with the nodes that asked for a redraw (``NODE_REDRAW_REQUESTED``) and
    had no value edited by a user in it, whether or not this canvas draws them; ``None`` reports
    nothing."""

    def __init__(
        self,
        graph: BaseGraph,
        route: EditRoute,
        skin_factory: SkinFactory,
        canvas_vue: GraphCanvasVue,
        context: SessionContext | None = None,
        channel: LayoutChannel = PATCH,
        patch_viewport_centre: Callable[[], tuple[float, float] | None] | None = None,
    ):
        """Set up the handlers for ``graph``'s canvas.

        Args:
            route: This session's edit route at the level. Every structure edit takes its
                Editor and does nothing while there is none; every node card writes through it.
            channel: The props fields this canvas lays its nodes out with.
            patch_viewport_centre: On a stage canvas, returns the centre of the level's patch
                canvas's last-known viewport, or ``None`` when that is not mounted. A node made
                on an empty stage lands there in the patch.
        """
        self.channel = channel
        self.patch_viewport_centre = patch_viewport_centre
        self.graph = graph
        self.route = route
        self.skin_factory = skin_factory
        self.canvas_vue = canvas_vue
        self.context = context

        self.node_panels: dict[str, UINode] = {}
        # Last visual state emitted per edge. Doubles as the "is this edge
        # already drawn?" registry — membership, not the value, is what
        # ``on_validated`` and ``process_start_reconnect`` test.
        self.edge_states: dict[str, EdgeVisualState] = {}
        # True while sync_with_graph_chunked mounts nodes; edges wait until it ends.
        self.mounting = False
        # Set by fit_view_after_validation; the next on_validated fits the view and clears it.
        self._fit_pending = False

        if hasattr(canvas_vue, "client"):
            self._release_on_client_delete(canvas_vue.client)

    def _release_on_client_delete(self, client: Client) -> None:
        """Tear this canvas's cards down when *client*'s page is discarded."""
        # on_delete, not on_disconnect: NiceGUI also runs disconnect handlers on a
        # websocket drop the browser reconnects from, with the cards still on screen.
        client.on_delete(self.cleanup)

    # -------------------------------------------------------------------------
    # Graph sync
    # -------------------------------------------------------------------------

    def on_validated(self, result: ValidationResult):
        """Handle validation results and update visual layer accordingly.

        Processes node and edge change reasons, delegating to the appropriate
        add/remove/refresh methods.
        """
        logger.info(f"🔄 Validation: {result.total_changes} changes in {result.validation_time_ms:.2f}ms")

        canvas_size = result.canvas_sizes.get(self.channel.name)
        if canvas_size is not None:
            self._apply_canvas_resize(*canvas_size)

        # Adds and redraws collect into one batch; removals stay per-edge
        # (they are rare, and a removal carries no payload worth batching).
        batch: list[dict] = []

        for node_id, reason in result.nodes.items():
            if reason == ChangeReason.NODE_ADDED:
                node_wrapper = self.graph.get_node_wrapper(node_id)
                if (
                    node_wrapper
                    and node_id not in self.node_panels
                    and self.channel.includes(node_wrapper.node.props)
                ):
                    self.add_node_visual(node_wrapper.node, self._canvas_position(node_wrapper.node))
                    logger.debug(f"  + Added node UI: {node_id}")

            elif reason == ChangeReason.NODE_REMOVED:
                if node_id in self.node_panels:
                    self.remove_node_visual(node_id)
                    logger.debug(f"  - Removed node UI: {node_id}")

            elif reason == ChangeReason.NODE_MOVED:
                ui_node = self.node_panels.get(node_id)
                if ui_node:
                    moved_wrapper = self.graph.get_node_wrapper(node_id)
                    if moved_wrapper:
                        self.update_node_position(node_id, self._canvas_position(moved_wrapper.node))
                        logger.debug(f"  ↔ Moved node: {node_id}")

            else:
                if reason == ChangeReason.NODE_STAGE_CHANGED:
                    # Only a channel with a membership field cares who is in it.
                    if self.channel.member is not None:
                        self._follow_membership(node_id, batch)
                elif reason.requires_redraw():
                    ui_node = self.node_panels.get(node_id)
                    if ui_node:
                        self.refresh_node_visual(ui_node, reason)
                        logger.debug(f"  🔄 Redrawn node: {node_id} ({reason.value})")
                # A batch keeps one reason per node, so a move can hide behind this one.
                self._sync_position(node_id)

        for edge_uuid, reason in result.edges.items():
            if reason == ChangeReason.EDGE_ADDED:
                if self.mounting:
                    # The chunked load sends every edge once its nodes exist.
                    continue
                edge_wrapper = self.graph.get_edge_wrapper(edge_uuid)
                if edge_wrapper and edge_uuid not in self.edge_states:
                    payload = self._register_edge_visual(edge_wrapper)
                    if payload is not None:
                        batch.append(payload)
                        logger.debug(f"  + Added edge UI: {edge_uuid}")

            elif reason == ChangeReason.EDGE_REMOVED:
                if edge_uuid in self.edge_states:
                    self.remove_edge_visual(edge_uuid)
                    logger.debug(f"  - Removed edge UI: {edge_uuid}")

            elif reason.requires_redraw():
                payload = self._refresh_edge_visual(edge_uuid)
                if payload is not None:
                    batch.append(payload)
                    logger.debug(f"  🔄 Redrawn edge: {edge_uuid} ({reason.value})")

        if batch:
            self.canvas_vue.emit_sync_event(SyncAllEdgesEvent(edges=batch))

        self.canvas_vue.update()
        self._report_redrawn_nodes(result)

        if self._fit_pending:
            self._fit_pending = False
            self.fit_view()

    def _report_redrawn_nodes(self, result: ValidationResult) -> None:
        """Pass the batch's redraw requests to ``on_nodes_redrawn``, leaving out the nodes a user edited."""
        if self.on_nodes_redrawn is None:
            return
        wrappers = [
            wrapper
            for node_id, reason in result.nodes.items()
            if reason is ChangeReason.NODE_REDRAW_REQUESTED and node_id not in result.edited_nodes
            if (wrapper := self.graph.get_node_wrapper(node_id)) is not None
        ]
        if wrappers:
            self.on_nodes_redrawn(wrappers)

    def fit_view(self) -> None:
        """Fit the viewport to show every card on this canvas."""
        zoom_container = getattr(self.canvas_vue, "zoom_container", None)
        if zoom_container is not None:
            zoom_container.center_on_content()

    def fit_view_after_validation(self) -> None:
        """Fit the viewport once the next validation result has moved and resized the canvas."""
        self._fit_pending = True

    def _canvas_position(self, node: BaseNode) -> tuple[float, float]:
        """Return the node's position on this canvas, the channel origin included."""
        position = node.props.get_position(self.channel)
        if not self.channel.origin:
            return position
        return self.channel.to_canvas(*position)

    def _includes_node(self, node_id: str) -> bool:
        """Whether this canvas shows the node: it exists and its channel includes it."""
        wrapper = self.graph.get_node_wrapper(node_id)
        return wrapper is not None and self.channel.includes(wrapper.node.props)

    def shows_node(self, node_id: str) -> bool:
        """Whether this canvas shows the node (it exists and the channel includes it)."""
        return self._includes_node(node_id)

    def shows_edge(self, edge_id: str) -> bool:
        """Whether this canvas draws the edge under ``edge_id``."""
        wrapper = self.graph.get_edge_wrapper(edge_id)
        return wrapper is not None and self._includes_edge(wrapper)

    def _includes_edge(self, edge_wrapper: EdgeWrapper) -> bool:
        """Whether this canvas draws the edge.

        A stage canvas draws an edge only when it is on stage and both end nodes are included.
        """
        if not self.channel.stage:
            return True
        return (
            edge_wrapper.on_stage
            and self._includes_node(edge_wrapper.source_node_id)
            and self._includes_node(edge_wrapper.sink_node_id)
        )

    def included_node_count(self) -> int:
        """Return how many of the graph's nodes this canvas shows."""
        if self.channel.member is None:
            return len(self.graph.node_wrappers)
        return sum(1 for w in self.graph.node_wrappers.values() if self.channel.includes(w.node.props))

    def content_bounds(self) -> tuple[float, float, float, float] | None:
        """Return ``(min_x, min_y, max_x, max_y)`` around this canvas's nodes, in canvas units.

        Reads saved positions, so it works before any card is drawn; each card is
        taken as ``_FIT_CARD_SIZE``. Returns ``None`` when the canvas shows no nodes.
        """
        positions = [
            self._canvas_position(w.node)
            for w in self.graph.node_wrappers.values()
            if self.channel.includes(w.node.props)
        ]
        if not positions:
            return None
        width, height = _FIT_CARD_SIZE
        return (
            min(x for x, _ in positions),
            min(y for _, y in positions),
            max(x for x, _ in positions) + width,
            max(y for _, y in positions) + height,
        )

    def included_edge_count(self) -> int:
        """Return how many of the graph's edges this canvas draws."""
        if not self.channel.stage:
            return len(self.graph.edge_wrappers)
        return sum(1 for e in self.graph.edge_wrappers.values() if self._includes_edge(e))

    def _follow_membership(self, node_id: str, batch: list[dict]) -> None:
        """Mount or unmount a node whose channel membership changed.

        Mounting also registers the node's eligible edges into ``batch``, except during a chunked
        load, which sends every edge once its nodes exist. Unmounting drops the node's edges with it.
        """
        wrapper = self.graph.get_node_wrapper(node_id)
        included = wrapper is not None and self.channel.includes(wrapper.node.props)
        if included and wrapper is not None and node_id not in self.node_panels:
            self.add_node_visual(wrapper.node, self._canvas_position(wrapper.node))
            if self.mounting:
                return
            for edge_wrapper in list(self.graph.edge_wrappers.values()):
                if node_id not in (edge_wrapper.source_node_id, edge_wrapper.sink_node_id):
                    continue
                if edge_wrapper.edge_id in self.edge_states:
                    continue
                payload = self._register_edge_visual(edge_wrapper)
                if payload is not None:
                    batch.append(payload)
        elif not included and node_id in self.node_panels:
            self.remove_node_visual(node_id)
            if self.on_node_unmounted is not None:
                self.on_node_unmounted(node_id)

    def sync_with_graph(self):
        """Synthesise a full-add ValidationResult and process it via on_validated.

        Synchronous: the whole graph is mounted inside one call, blocking the
        event loop for its duration. for a large graphs
        (>=``CHUNKED_LOAD_THRESHOLD`` nodes) — see :meth:`sync_with_graph_chunked`
        """
        node_count = self.included_node_count()
        edge_count = self.included_edge_count()
        logger.info(f"🔄 Initial sync: {node_count} nodes, {edge_count} edges")
        try:
            # Measure the full node/edge render (on_validated → per-node
            # UINode.render via add_node_visual). This is the Python-side cost of
            # selecting/opening a graph; browser-side Vue mount is not included.
            render_t0 = time.perf_counter()
            self.on_validated(self._full_add_result())
            self._log_render_cost(render_t0, node_count, edge_count)
            self._notify_compatibility()
        except Exception as e:
            logger.error(f"❌ Error during initial sync: {e}")
            traceback.print_exc()

    @handles_event(CanvasMountedEvent, requires=LevelMode.VIEW)
    def process_canvas_mounted(self, event: CanvasMountedEvent) -> None:
        """Send this canvas its edges, because a fresh component has none.

        Fires on every mount, and the re-mounts are the ones that matter: a tab
        panel that is not the active one is not rendered, so a canvas in a
        background level or behind a re-keyed panel is destroyed and rebuilt.
        Its nodes come back with it — they are server-side elements — while its
        edges do not, because the canvas draws those itself from messages that
        were addressed to the component that no longer exists.
        """
        self.resync_edges()
        if self.on_canvas_mounted is not None:
            self.on_canvas_mounted()

    def resync_edges(self) -> None:
        """Re-emit every edge of this graph as one batch, drawn or not.

        Deliberately not routed through ``on_validated``: that skips an edge
        already in ``edge_states``, which every edge here is — the state is the
        server's record of having sent the edge, and this method exists for the
        case where the client no longer has what was sent.

        Sends nothing while a chunked load is mounting nodes; the load sends the edges itself.
        """
        if self.mounting or not self.graph.edge_wrappers:
            return
        payloads = [self._register_edge_visual(e) for e in self.graph.edge_wrappers.values()]
        batch = [payload for payload in payloads if payload is not None]
        if batch:
            self.canvas_vue.emit_sync_event(SyncAllEdgesEvent(edges=batch))

    async def sync_with_graph_chunked(
        self,
        on_progress: Callable[[int, int], None] | None = None,
        on_phase: Callable[[str], None] | None = None,
        on_nodes_mounted: Callable[[], None] | None = None,
    ) -> None:
        """Mount the graph a node at a time, yielding to the event loop between.

        Same end state as :meth:`sync_with_graph` — identical element tree — but
        the node mounts are interleaved with ``await asyncio.sleep(0)`` so the
        server keeps serving everyone else while a large graph opens.

        Edges are NOT chunked: they already go out as a single batched
        ``SyncAllEdgesEvent``, so there is nothing to interleave. To the contrary,
        a chuncked edge batch would be a performance regression: after every
        chunck the vue component tree walk would be er-run.

        Cancellation: the caller's task is cancelled by
        :meth:`GraphCanvasManager.cleanup` when the editor closes mid-load.
        ``CancelledError` propagates untouched — a half-built canvas is being
        torn down anyway, and ``cleanup`` clears ``node_panels`` after.

        Args:
            on_progress: Called after each node as ``(mounted, total)``, for the
                load overlay's readout. Runs inside the loop, so it must stay
                cheap — anything slow here is paid once per node.
            on_phase: Called once with a status line when the load moves off
                per-node mounting and onto the edge batch.
            on_nodes_mounted: Called once after the last node is mounted, so the
                viewport can be placed over content that exists.

        The edges go out in one batch after the last node. While nodes mount,
        ``mounting`` is True, so a validation pass (the scheduler's timer fires
        ~50 ms into a file load) or a canvas mount sends no edges, whose pins
        would not exist yet.
        """
        node_count = self.included_node_count()
        edge_count = self.included_edge_count()
        logger.info(f"🔄 Initial sync (chunked): {node_count} nodes, {edge_count} edges")
        try:
            render_t0 = time.perf_counter()

            # Snapshot the wrappers: the loop awaits, so the graph's own dict
            # could be mutated under us by an event that lands mid-load.
            wrappers = [w for w in self.graph.node_wrappers.values() if self.channel.includes(w.node.props)]
            self.mounting = True
            try:
                with gc_freeze.collection_paused():
                    for index, wrapper in enumerate(wrappers, start=1):
                        node = wrapper.node
                        if node.node_id not in self.node_panels:
                            self.add_node_visual(node, self._canvas_position(node))
                        if on_progress is not None:
                            on_progress(index, node_count)
                        await asyncio.sleep(0)
            finally:
                self.mounting = False

            nodes_t = time.perf_counter()
            # Recounted: the batch below sends the edges the graph has now, and the
            # client wait must expect exactly those or it runs out its deadline.
            edge_count = self.included_edge_count()
            if on_nodes_mounted is not None:
                on_nodes_mounted()

            # Edges + canvas resize + the batched sync event, in one pass. Node
            # entries are omitted: they are mounted above, and on_validated
            # skips any node already in node_panels anyway.
            if on_phase is not None and edge_count:
                # Nodes are done; what remains is the edge batch reaching the
                # browser. Say so rather than sitting on "200 / 200".
                on_phase(f"Drawing {edge_count} edges…")

            self.on_validated(self._full_add_result(include_nodes=False))

            await self._await_client_drawn(edge_count)

            self._log_render_cost(render_t0, node_count, edge_count, chunked=True, nodes_t=nodes_t)
            self._notify_compatibility()
        except asyncio.CancelledError:
            logger.info("🔄 Chunked sync cancelled (editor closed mid-load)")
            raise
        except Exception as e:
            logger.error(f"❌ Error during chunked initial sync: {e}")
            traceback.print_exc()

    async def _await_client_drawn(self, edge_count: int) -> None:
        """Block until the browser has actually drawn the edges just emitted.

        ``emit_sync_event`` is fire-and-forget: ``run_method`` queues a message
        in the client outbox and returns, so the Python loop finishes with the
        edge batch still in flight. Releasing the load overlay there hands back
        a canvas with every node drawn and NOT ONE EDGE — measured on a
        100-node/198-edge graph: 0 edge paths at the moment of unlock, all 198
        about a second later.

        An awaited ``run_javascript`` fixes the ordering rather than guessing at
        a delay: it is queued behind the edge message and the outbox is FIFO, so
        its reply cannot come back until the client has processed the batch.

        What it waits for is the canvas having *accounted for* every edge:
        ``_syncAllEdges`` stamps how many it has drawn and how many it parked,
        and the wait ends once those two add up to the graph's edge count.

        Both halves of that matter, and each was a way of hanging for the full
        deadline:

        * Not drawn-paths-against-the-total. An edge whose node is culled
          off-viewport, or whose pins have not mounted, is parked and drawn
          later, so that count is unreachable on any graph large enough to cull.
        * Not "wait for a new batch". The batch may already have been drawn
          by the time this runs (a re-mount resends it, and a small batch
          lands in one frame). A condition that is satisfied on the first frame
          is the correct answer, not a missed event.

        The root is resolved by ``GraphCanvasVue.dom_selector``, not by
        ``getElementById``: the canvas's ``containerId`` never reaches the DOM,
        so a lookup on it finds nothing and the wait either runs out its whole
        deadline or skips entirely, depending on how the miss is handled.

        Best-effort by design. A timeout, a disconnected browser, or a test
        without a real client must not strand the user behind an overlay that
        has no dismiss button, so every failure just returns and lets the load
        finish.
        """
        if not edge_count:
            return
        client = getattr(self.canvas_vue, "client", None)
        if client is None:
            try:
                client = ui.context.client
            except Exception as exc:
                logger.debug(f"VisualLayer: no client to confirm edge draw ({exc})")
                return
        script = f"""
            const root = document.querySelector('{self.canvas_vue.dom_selector}');
            if (!root) return null;
            const want = {edge_count};
            const drawn = () => Number(root.dataset.hwEdgeDrawn || 0);
            const parked = () => Number(root.dataset.hwEdgeParked || 0);
            const deadline = performance.now() + 20000;
            while (drawn() + parked() < want && performance.now() < deadline) {{
                await new Promise(r => requestAnimationFrame(r));
            }}
            // One more frame so the batch's paths are laid out, not just present.
            await new Promise(r => requestAnimationFrame(r));
            return {{
                drawn: drawn(),
                parked: parked(),
                timedOut: drawn() + parked() < want,
            }};
        """
        try:
            result = await client.run_javascript(script, timeout=25.0)
        except Exception as exc:
            logger.debug(f"VisualLayer: edge-draw confirmation skipped ({exc})")
            return
        if isinstance(result, dict):
            if result.get("timedOut"):
                logger.warning(
                    f"VisualLayer: the canvas accounted for "
                    f"{result.get('drawn', 0) + result.get('parked', 0)} of {edge_count} edges"
                )
            elif result.get("parked"):
                logger.info(
                    f"VisualLayer: {result.get('drawn')} edges drawn, "
                    f"{result.get('parked')} waiting for their nodes to be on screen"
                )

    # -- shared scaffolding for the two sync paths ----------------------------

    def _full_add_result(self, *, include_nodes: bool = True) -> ValidationResult:
        """Synthesise the "everything was just added" result the sync paths process.

        Lists every graph node and edge; ``on_validated`` skips the ones this canvas does not show.
        """
        return ValidationResult(
            nodes=(
                {node_id: ChangeReason.NODE_ADDED for node_id in self.graph.node_wrappers.keys()}
                if include_nodes
                else {}
            ),
            edges={edge_uuid: ChangeReason.EDGE_ADDED for edge_uuid in self.graph.edge_wrappers.keys()},
            canvas_sizes={self.channel.name: self.graph.canvas_extent(self.channel)},
            validation_time_ms=0.0,
        )

    def _log_render_cost(
        self,
        render_t0: float,
        node_count: int,
        edge_count: int,
        *,
        chunked: bool = False,
        nodes_t: float | None = None,
    ) -> None:
        """Log what the load cost.

        Args:
            nodes_t: ``perf_counter()`` as the last node finished mounting.
                Splits the total into the node phase and the edge phase, which
                is what says whether the load overlay is sitting on real work.
        """
        now = time.perf_counter()
        render_ms = (now - render_t0) * 1000.0
        per_node = render_ms / node_count if node_count else 0.0
        how = " (chunked)" if chunked else ""
        logger.info(
            f"⏱️ Graph render{how}: {render_ms:.1f} ms for {node_count} nodes "
            f"({per_node:.2f} ms/node), {edge_count} edges"
        )
        if nodes_t is not None:
            logger.info(
                f"⏱️   nodes {(nodes_t - render_t0) * 1000.0:.1f} ms, "
                f"edges {(now - nodes_t) * 1000.0:.1f} ms (emit + client confirmation)"
            )
        logger.info("✅ Initial sync completed via validation pipeline")

    def _notify_compatibility(self) -> None:
        """One-time compatibility summary for this load."""
        reports = (
            self.reports_compatibility if self.reports_compatibility is not None else not self.channel.stage
        )
        if not reports:
            return
        node_warning_count = sum(1 for w in self.graph.node_wrappers.values() if w.state.has_warning())
        library_messages = list(getattr(self.graph, "library_compatibility_findings", []))
        summary = summarize_compatibility(node_warning_count, library_messages)
        if summary:
            ui.notify(summary, type="warning", multi_line=True, timeout=0, close_button=True)

    # -------------------------------------------------------------------------
    # Canvas resize
    # -------------------------------------------------------------------------

    def _apply_canvas_resize(self, width: int, height: int) -> None:
        """Push new canvas dimensions to canvas_vue and its zoom viewport."""
        logger.debug(f"🖼️ Canvas resize → {width}×{height}")
        if self.canvas_vue:
            self.canvas_vue.set_canvas_size(width, height)
            zoom_container = getattr(self.canvas_vue, "zoom_container", None)
            if zoom_container:
                zoom_container.set_canvas_size(width, height)

    # -------------------------------------------------------------------------
    # Node visual management
    # -------------------------------------------------------------------------

    def add_node_visual(self, node: BaseNode, position: tuple[float, float] = (100, 100)) -> bool:
        """Create and register a UINode for the given node.

        Idempotent per node id, mirroring ``remove_node_visual``'s guard.
        Overwriting ``node_panels[node_id]`` would drop only the PYTHON
        reference — the first UINode's container stays mounted in
        ``canvas_vue``, orphaning a card that duplicates its ``data-node-id``
        and every pin uuid, so ``getElementById`` resolves edges to whichever
        copy comes first.

        Warns rather than returning quietly: a second add is not expected,
        since ``sync_with_graph`` already synthesises NODE_ADDED for every node.
        """
        x, y = position
        node_id = node.node_id
        logger.debug(f"Adding node visual for {node_id} at position ({x}, {y})")

        existing = self.node_panels.get(node_id)
        if existing is not None:
            logger.warning(
                f"⚠️ Node visual for {node_id} already exists; refreshing in place "
                "rather than mounting a duplicate"
            )
            self.refresh_node_visual(existing, ChangeReason.NODE_ADDED)
            return True

        wrapper = self.graph.get_node_wrapper(node_id)
        if not wrapper:
            logger.warning(f"⚠️ ERROR: No wrapper found for node {node_id}, hot reload won't work")
            return False

        with self.canvas_vue:
            with (
                ui.element("div")
                .classes("absolute")
                .style(f"left: {x}px; top: {y}px; transform-origin: top-left; cursor: move;")
                .props(f'id="{node_id}" data-node-id="{node_id}" ') as container
            ):
                ui_node = UINode(container, wrapper, self.skin_factory, self.route, channel=self.channel)
                ui_node.register_sync_event_emitter(self.canvas_vue.emit_sync_event)
                ui_node.refresh(ChangeReason.NODE_ADDED)
                ui_node.position = position
                self.node_panels[node_id] = ui_node
        self._keep_graph_order(container, node_id)

        logger.debug(f"Successfully added node visual for {node_id}")
        return True

    def _keep_graph_order(self, container: ui.element, node_id: str) -> None:
        """Move a new card's container before the next mounted card in graph order.

        Cards sharing a z-index paint in DOM order, and ``stacking_order`` breaks that tie by
        graph order: a card mounted later (a node put on stage) must not land on top of them.
        """
        if self.mounting:
            return  # a chunked load mounts in graph order already; skipping keeps it linear
        ids = list(self.graph.node_wrappers)
        if node_id not in ids:
            return
        following = next(
            (self.node_panels[n].container for n in ids[ids.index(node_id) + 1 :] if n in self.node_panels),
            None,
        )
        if following is not None:
            container.move(target_index=self.canvas_vue.default_slot.children.index(following))

    def refresh_node_visual(self, ui_node: UINode, reason: ChangeReason) -> None:
        """Refresh a node's visual representation."""
        ui_node.refresh(reason)

    def remove_node_visual(self, node_id: str) -> bool:
        """Remove a node's visual representation and any connected edge visuals."""
        if node_id not in self.node_panels:
            return False

        # Unfiltered: remove_edge_visual skips an edge this canvas never drew.
        edges_to_remove = [
            edge_id
            for edge_id, wrapper in self.graph.edge_wrappers.items()
            if wrapper.sink_node_id == node_id or wrapper.source_node_id == node_id
        ]
        for edge_id in edges_to_remove:
            self.remove_edge_visual(edge_id)

        ui_node = self.node_panels.pop(node_id)
        ui_node.delete()
        self.canvas_vue.emit_sync_event(SyncNodeRemovalEvent(nodeId=node_id))
        return True

    def remove_all_node_visuals(self):
        """Remove all node visuals."""
        for node_id in list(self.node_panels.keys()):
            self.remove_node_visual(node_id)

    def update_node_position(self, node_id: str, position: tuple[float, float]):
        """Update a node's visual position and emit a sync event."""
        if node_id not in self.node_panels:
            return

        x, y = position
        container = self.node_panels[node_id].container
        container.style(f"left: {x}px; top: {y}px;")
        container.update()
        self.node_panels[node_id].position = position

        sync_event = SyncNodePositionEvent(nodeId=node_id, position={"x": x, "y": y})
        self.canvas_vue.emit_sync_event(sync_event)

    def _sync_position(self, node_id: str) -> None:
        """Move a node's card to its model position if it is elsewhere; an unmounted node is skipped."""
        ui_node = self.node_panels.get(node_id)
        wrapper = self.graph.get_node_wrapper(node_id)
        if ui_node is None or wrapper is None:
            return
        position = self._canvas_position(wrapper.node)
        if ui_node.position != position:
            self.update_node_position(node_id, position)

    def resync_positions(self, node_ids: Iterable[str]) -> None:
        """Move each node's visual back to its model position; unknown ids are skipped."""
        for node_id in node_ids:
            wrapper = self.graph.get_node_wrapper(node_id)
            if wrapper is not None:
                self.update_node_position(node_id, self._canvas_position(wrapper.node))

    def resync_size(self, node_id: str) -> None:
        """Put a node's card in the browser back to its model size; an unknown id is skipped."""
        ui_node = self.node_panels.get(node_id)
        if ui_node is None:
            return
        ui_node._apply_slot_style()
        props = ui_node.wrapper.node.props
        channel = self.channel
        self.canvas_vue.emit_sync_event(
            SyncNodeSizeEvent(
                nodeId=node_id,
                size_adapt=getattr(props, channel.size_adapt),
                width=getattr(props, channel.width),
                height=getattr(props, channel.height),
            )
        )

    # -------------------------------------------------------------------------
    # Edge visual management
    # -------------------------------------------------------------------------

    def _register_edge_visual(self, edge_wrapper: EdgeWrapper) -> dict | None:
        """Record an edge's visual state and return its sync payload.

        Registers only — the caller batches the returned payload into the
        pass's single ``SyncAllEdgesEvent``. Returns ``None``, registering nothing, for an
        edge this canvas does not draw.
        """
        if not self._includes_edge(edge_wrapper):
            return None
        edge_id = edge_wrapper.edge_id
        logger.debug(
            f"🔗 Creating edge visual: "
            f"{edge_wrapper.source_node_id}:{edge_wrapper.outlet_port_id} -> "
            f"{edge_wrapper.sink_node_id}:{edge_wrapper.inlet_port_id}"
        )
        state = edge_visual_state(edge_wrapper)
        self.edge_states[edge_id] = state
        return edge_sync_payload(edge_wrapper, state)

    def _refresh_edge_visual(self, edge_id: str) -> dict | None:
        """Re-run the visual policy for a drawn edge; payload only if it changed.

        The unchanged case is the common one — a validation pass marks many
        edges for redraw whose stroke values are identical — so returning None
        here is what keeps the batch small.
        """
        if edge_id not in self.edge_states:
            return None
        edge_wrapper = self.graph.get_edge_wrapper(edge_id)
        if edge_wrapper is None:
            return None

        state = edge_visual_state(edge_wrapper)
        if state == self.edge_states[edge_id]:
            return None

        self.edge_states[edge_id] = state
        return edge_sync_payload(edge_wrapper, state)

    def add_edge_visual(self, edge_wrapper: EdgeWrapper) -> bool:
        """Register an edge visual and sync it on its own.

        The single-edge path, for callers outside the validation pass; the
        pass itself batches through ``_register_edge_visual``.
        """
        payload = self._register_edge_visual(edge_wrapper)
        if payload is None:
            return False
        self.canvas_vue.emit_sync_event(SyncAllEdgesEvent(edges=[payload]))
        return True

    def remove_edge_visual(self, edge_id: str) -> bool:
        """Remove an edge's visual representation."""
        if edge_id not in self.edge_states:
            return False

        del self.edge_states[edge_id]

        sync_event = SyncEdgeRemovalEvent(edge_id=edge_id)
        self.canvas_vue.emit_sync_event(sync_event)
        logger.debug(f"🔗 Removed edge visual: {edge_id}")
        return True

    def remove_all_edge_visuals(self):
        """Remove all edge visuals."""
        for edge_id in list(self.edge_states.keys()):
            self.remove_edge_visual(edge_id)

    # -------------------------------------------------------------------------
    # Selection + full clear
    # -------------------------------------------------------------------------

    def sync_selections(self, selected_nodes, selected_edges, active=None):
        """Emit consolidated selection sync event to Vue.

        ``active`` is the single primary element to reconcile on the canvas:
        ``{"kind": "node"|"edge"|"", "id": str}``. ``None`` (the default) means
        "no primary" and is sent as the ``{"kind": "", "id": ""}`` sentinel,
        clearing any active highlight.
        """
        if active is None:
            active = {"kind": "", "id": ""}
        sync_event = SyncSelectionsEvent(
            nodes=list(selected_nodes),
            edges=list(selected_edges),
            active=active,
        )
        self.canvas_vue.emit_sync_event(sync_event)

    def _make_sole_active_node(self, wrapper: NodeWrapper) -> None:
        """Make ``wrapper`` the whole selection, and its active (primary) element.

        A freshly created node is a single-element, user-initiated change, so it
        gets a primary — unlike a bulk paste, which selects without one (see the
        Active axis / Active-promotion glossary entries). Writes EditState first,
        then pushes the same state to the canvas so both sides agree.
        """
        if self.context is None:
            return
        node_id = wrapper.node_id
        edit_state = self.context.data[EditState]
        edit_state.selected_nodes = {node_id}
        edit_state.selected_edges = set()
        edit_state.active_node = wrapper
        edit_state.active_edge = None
        self.context.active_component = wrapper.registry_key
        self.sync_selections([node_id], [], active={"kind": "node", "id": node_id})

    def clear_all_visuals(self):
        """Clear all visual representations and notify Vue."""
        self.remove_all_edge_visuals()
        self.remove_all_node_visuals()
        self.canvas_vue.emit_sync_event(SyncCanvasClearEvent())

    def cleanup(self):
        """Bulk-teardown path for full canvas close.

        Drops each node's Haywire-side subscriptions (no per-node DOM delete —
        the owning container's clear/delete removes all node DOM in one batch)
        and clears edge state without emitting per-edge sync events. Use
        ``remove_node_visual`` / ``remove_edge_visual`` for in-session
        single-element removal, which do delete DOM / emit sync.
        """
        for ui_node in self.node_panels.values():
            try:
                ui_node.teardown_subscriptions()
            except Exception as exc:
                logger.warning(f"VisualLayer.cleanup: node teardown error: {exc}")
        self.node_panels.clear()

        # Edge visuals hold no subscriptions and no DOM of their own — the
        # canvas clear removes their SVG paths — so dropping the states is the
        # whole teardown.
        self.edge_states.clear()

    # -------------------------------------------------------------------------
    # Event handlers — graph mutation requests
    # -------------------------------------------------------------------------

    @handles_event(NodesMeasuredEvent, requires=LevelMode.VIEW)
    def process_nodes_measured(self, event: NodesMeasuredEvent):
        """Write one frame's measured auto-axis sizes back into node props.

        The ResizeObserver (see UINode._attach_size_observer) reports
        offsetWidth/offsetHeight for AUTO axes only; a manual axis is omitted
        (``None``) so measurement never clobbers a user-fixed size. The client
        rAF-batches a frame's measurements into a single event — a large graph
        fires every node's observer in one layout pass, and a message per node
        made 200+ node graphs unusable.

        Each write goes straight to ``props`` (NOT through the editor) so it is
        not undoable and does not trigger a card redraw — it lands on the size
        subscriber (UINode._on_size_field_change), which only restyles the
        slot. Epsilon-gated ~1px so sub-pixel jitter doesn't churn props; the
        client applies the same epsilon so unchanged sizes never reach here.
        """
        for measurement in event.measurements:
            node_id = measurement.get("nodeId")
            if node_id is None:
                continue
            ui_node = self.node_panels.get(node_id)
            if ui_node is None:
                continue
            props = ui_node.wrapper.node.props
            width = measurement.get("width")
            height = measurement.get("height")
            channel = self.channel
            if width is not None and abs(width - getattr(props, channel.width)) > 1.0:
                setattr(props, channel.width, float(width))
            if height is not None and abs(height - getattr(props, channel.height)) > 1.0:
                setattr(props, channel.height, float(height))

    def is_locked(self, node_id: str) -> bool:
        """True when the node exists and carries ``props.locked``."""
        wrapper = self.graph.get_node_wrapper(node_id)
        if wrapper is None:
            return False
        return bool(wrapper.node.props.locked)

    @handles_event(UserRemoveEvent)
    def process_element_removal(self, event: UserRemoveEvent):
        """Handle unified element removal, skipping locked nodes.

        Nodes and edges the graph no longer has are dropped, and the rest is deleted.

        The primary guard is upstream, in the selection model: canvas.vue keeps
        a locked node out of any multi-selection, so the usual delete never
        carries one. What reaches here is the case that survives that rule — a
        locked node selected ALONE (which stays possible, since its properties
        panel is the only way to unlock it) and then deleted.

        Kept as a filter rather than a veto so the shape holds whatever the
        selection model does later, and the skip is REPORTED either way: a
        silent skip is the failure mode where the user assumes it worked.

        Only the node is protected; its edges are not. An edge belongs to two
        nodes, so letting one veto operations on its neighbour would surprise in
        the other direction (see the locked-node design, ADR 0032's successor
        notes in properties.py).
        """
        editor = self.route.editor()
        if editor is None:
            return
        # A selection can name an element deleted under a menu that was already open;
        # remove_elements refuses the whole call for one id the graph lacks.
        present = [n for n in event.nodes if self.graph.get_node_wrapper(n) is not None]
        edges = [e for e in event.edges if self.graph.get_edge_wrapper(e) is not None]
        nodes = [n for n in present if not self.is_locked(n)]
        skipped = len(present) - len(nodes)

        if not nodes and not edges:
            if skipped:
                ui.notify(f"{skipped} locked node(s) — nothing deleted", type="warning")
            return

        total = len(nodes) + len(edges)
        logger.info(f"🗑️ Removing {total} elements: {len(nodes)} nodes, {len(edges)} connections")
        if editor.remove_elements(nodes, edges):
            msg = f"Deleted {total} element(s)"
            if skipped:
                msg += f" — {skipped} locked node(s) skipped"
            ui.notify(msg, type="positive")
        else:
            ui.notify("Failed to delete elements", type="warning")

    # Class default too, so an instance built without __init__ has no patch canvas to ask.
    patch_viewport_centre: Callable[[], tuple[float, float] | None] | None = None

    def _patch_fallback(self) -> tuple[float, float] | None:
        """The patch position of a node made on an empty stage, or ``None`` without a patch viewport."""
        if not self.channel.stage or self.patch_viewport_centre is None:
            return None
        return self.patch_viewport_centre()

    @handles_event(NodeCreateRequestEvent)
    def process_node_creation_request(self, event: NodeCreateRequestEvent):
        """Handle node creation requests."""
        editor = self.route.editor()
        if editor is None:
            return
        logger.info(
            f"📝 Creating node: {event.registryKey} at ({event.position['x']}, {event.position['y']})"
        )
        try:
            wrapper = editor.create_wrapper(
                event.registryKey,
                (event.position["x"], event.position["y"]),
                self.channel,
                self._patch_fallback(),
            )
            if wrapper:
                ui.notify(f"Created {event.registryKey} node", type="positive")
                if event.pending_connection:
                    self._try_auto_wire(wrapper, event.pending_connection)
                self._make_sole_active_node(wrapper)
            else:
                ui.notify(f"Failed to create node of type: {event.registryKey}", type="negative")
        except Exception as e:
            logger.error(f"Error creating node: {e}")
            ui.notify(f"Error creating node: {e}", type="negative")

    @handles_event(SplitEdgeWithRerouteEvent)
    def process_split_edge_with_reroute(self, event: SplitEdgeWithRerouteEvent):
        """Split a data edge and insert a reroute node (one undoable op).

        The reroute node type is discovered via the registry's ``_is_reroute``
        flag so this handler carries no import dependency on any concrete
        reroute implementation.
        """
        editor = self.route.editor()
        if editor is None:
            return
        reroute_cls = editor._node_factory.get_reroute_node()
        if reroute_cls is None:
            ui.notify("No reroute node available", type="negative")
            return

        logger.info(f"✂️ Splitting edge {event.edge_id} with reroute")
        try:
            reroute_id = editor.split_edge_with_reroute(
                event.edge_id,
                (event.position["x"], event.position["y"]),
                registry_key=reroute_cls.class_identity.registry_key,
                channel=self.channel,
                patch_fallback=self._patch_fallback(),
            )
            if reroute_id:
                ui.notify("Inserted reroute", type="positive")
            else:
                ui.notify("Failed to insert reroute", type="negative")
        except Exception as e:
            logger.error(f"Error splitting edge with reroute: {e}")
            ui.notify(f"Error inserting reroute: {e}", type="negative")

    @handles_event(AddToStageEvent)
    def process_add_to_stage(self, event: AddToStageEvent):
        """Put the nodes on the stage (one undoable op). Runs on a patch canvas only."""
        editor = self.route.editor()
        if editor is None:
            return
        logger.info(f"Adding {len(event.node_ids)} nodes to the stage")
        if not editor.add_to_stage(list(event.node_ids)):
            ui.notify("Nothing to add to the stage", type="warning")

    @handles_event(RemoveFromStageEvent)
    def process_remove_from_stage(self, event: RemoveFromStageEvent):
        """Take the nodes off the stage (one undoable op); they stay in the patch."""
        editor = self.route.editor()
        if editor is None:
            return
        logger.info(f"Removing {len(event.node_ids)} nodes from the stage")
        if not editor.remove_from_stage(list(event.node_ids)):
            ui.notify("Nothing to remove from the stage", type="warning")

    @handles_event(RestackEvent)
    def process_restack(self, event: RestackEvent):
        """Change the stacking order of the nodes in this canvas's view (one undoable op)."""
        editor = self.route.editor()
        if editor is None:
            return
        editor.restack_nodes(list(event.node_ids), Restack(event.how), self.channel)

    @handles_event(DissolveRerouteEvent)
    def process_dissolve_reroute(self, event: DissolveRerouteEvent):
        """Dissolve a reroute node (one undoable op)."""
        editor = self.route.editor()
        if editor is None:
            return
        logger.info(f"🔗 Dissolving reroute {event.node_id}")
        if editor.dissolve_reroute(event.node_id):
            ui.notify("Dissolved reroute", type="positive")
        else:
            ui.notify("Failed to dissolve reroute", type="negative")

    @handles_event(CollapseToGroupEvent)
    def process_collapse_to_group(self, event: CollapseToGroupEvent):
        """Collapse the selected nodes into a Group (one undoable op).

        The Graph-node and boundary-node classes are discovered through the
        registry's ``_is_graph_node`` / ``_is_subgraph_input`` /
        ``_is_subgraph_output`` flags, so this handler names no concrete node.

        A refusal (a non-convex selection) is surfaced with the reason the
        action gives, which names the nodes that would have to be added.
        """
        editor = self.route.editor()
        if editor is None:
            return
        classes = self._subgraph_node_classes()
        if classes is None:
            return
        card_cls, input_cls, output_cls = classes

        logger.info(f"📦 Collapsing {len(event.node_ids)} nodes into a Group")
        card_id, reason = editor.collapse_to_group(
            node_ids=list(event.node_ids),
            card_registry_key=card_cls.class_identity.registry_key,
            input_registry_key=input_cls.class_identity.registry_key,
            output_registry_key=output_cls.class_identity.registry_key,
        )
        if card_id is None:
            ui.notify(reason or "Could not collapse the selection", type="warning", multi_line=True)
            return

        self.sync_with_graph()
        wrapper = self.graph.get_node_wrapper(card_id)
        if wrapper is not None:
            self._make_sole_active_node(wrapper)
        ui.notify("Collapsed to Group", type="positive")

    @handles_event(ExpandGroupEvent)
    def process_expand_group(self, event: ExpandGroupEvent):
        """Expand a Group back into the graph around it (one undoable op)."""
        editor = self.route.editor()
        if editor is None:
            return
        logger.info(f"📦 Expanding Group {event.node_id}")
        if editor.expand_group(event.node_id):
            self.sync_with_graph()
            ui.notify("Expanded Group", type="positive")
        else:
            ui.notify("Failed to expand Group", type="negative")

    @handles_event(EnterGroupEvent, requires=LevelMode.OPERATE)
    def process_enter_group(self, event: EnterGroupEvent):
        """Ask this session's editors to enter the Group or macro placement on this node.

        The canvas knows the node but not which tab is showing it, so the
        descent travels as a signal the owning editor answers — the same
        self-check ``RevealGraphInstance`` uses.
        """
        if self.context is None:
            return
        from haywire.core.signals import SubgraphNavigation

        logger.info(f"📦 Entering Group {event.node_id}")
        self.context.session.publish(SubgraphNavigation(graph_id=self.graph.graph_id, node_id=event.node_id))

    @handles_event(ShowNodeDocsEvent, requires=LevelMode.VIEW)
    def process_show_node_docs(self, event: ShowNodeDocsEvent):
        """Bring the documentation of the node's component into view, in every level mode."""
        if self.context is None:
            return
        wrapper = self.graph.get_node_wrapper(event.node_id)
        if wrapper is None:
            return

        self.context.session.publish(RevealComponentDocs(registry_key=wrapper.registry_key))

    @handles_event(PromoteToMacroEvent)
    def process_promote_to_macro(self, event: PromoteToMacroEvent):
        """Open the Save new Macro flow over the Group on this node.

        The flow itself writes nothing until its last step; everything here is
        resolving what it needs — the Subgraph to serialize and the libraries
        that could receive it. Refused below admin, the tier writing into a
        library needs: the level mode this handler declares tops out at edit.
        """
        editor = self.route.editor()
        if editor is None:
            return
        if self.context is None or not self.context.can_access(AccessTier.ADMIN):
            ui.notify("Saving a new macro needs admin access", type="warning")
            return
        from haybale_graph_editor._promote_flow import EditorPromoteSource, show_promote_flow
        from haywire.core.authoring.targets import authoring_targets
        from haywire.core.di.config import get_library_system

        wrapper = self.graph.get_node_wrapper(event.node_id)
        if wrapper is None:
            return

        resolve = getattr(wrapper.node, "resolve_definition", None)
        definition = resolve() if resolve is not None else None
        if definition is None:
            ui.notify("This node has no Subgraph to save as a macro", type="warning")
            return

        try:
            library_system = get_library_system()
        except Exception:
            ui.notify("The library system is unavailable", type="negative")
            return

        workspace_root = None
        try:
            from haywire.core.di.context import get_workspace_root

            workspace_root = get_workspace_root()
        except Exception:
            # No project open: targets still resolve, just unordered by
            # project-locality.
            workspace_root = None

        logger.info(f"📦 Saving Group {event.node_id} as a new macro")
        show_promote_flow(
            EditorPromoteSource(editor, library_system),
            definition,
            event.node_id,
            authoring_targets(library_system, MacroRegistry, workspace_root),
            on_done=self.sync_with_graph,
        )

    @handles_event(OpenNewNodeWizardEvent)
    def process_open_new_node_wizard(self, event: OpenNewNodeWizardEvent):
        """Open the New Node wizard, at its Source step or cloning the node on ``event.node_id``.

        Place puts the new node at the right-click point, or beside the
        cloned node. The wizard writes nothing until its Create step. Refused
        below admin, the tier writing into a library needs: the level mode this
        handler declares tops out at edit.
        """
        editor = self.route.editor()
        if editor is None:
            return
        if self.context is None or not self.context.can_access(AccessTier.ADMIN):
            verb = "Cloning to a library" if event.node_id is not None else "A new node"
            ui.notify(f"{verb} needs admin access", type="warning")
            return
        from haybale_graph_editor._new_node_flow import EditorNewNodeHost, new_node_flow, show_new_node_flow
        from haywire.core.authoring import is_clone_source
        from haywire.core.di.config import get_library_system

        if self.context is None:
            return

        source_cls = None
        position = (event.position["x"], event.position["y"]) if event.position else None
        if event.node_id is not None:
            wrapper = self.graph.get_node_wrapper(event.node_id)
            if wrapper is None:
                return
            source_cls = type(wrapper.node)
            if not is_clone_source(source_cls):
                ui.notify("This node cannot be cloned into a library", type="warning")
                return
            x, y = self.channel.to_canvas(*wrapper.node.props.get_position(self.channel))
            position = (x + _CLONE_OFFSET_X, y)
        if position is None:
            return

        try:
            library_system = get_library_system()
        except Exception:
            ui.notify("The library system is unavailable", type="negative")
            return

        workspace_root = None
        try:
            from haywire.core.di.context import get_workspace_root

            workspace_root = Path(get_workspace_root())
        except Exception:
            workspace_root = None

        def _create(registry_key: str, at: tuple[float, float]) -> None:
            self.process_node_creation_request(
                NodeCreateRequestEvent(registryKey=registry_key, position={"x": at[0], "y": at[1]})
            )

        host = EditorNewNodeHost(self.context, position, _create)
        flow = new_node_flow(
            host, library_system, editor._node_factory, workspace_root, source_cls=source_cls
        )
        show_new_node_flow(flow)

    @handles_event(DetachFromMacroEvent)
    def process_detach_from_macro(self, event: DetachFromMacroEvent):
        """Turn one macro placement into a Group (one undoable op) and enter it.

        The Group carries the placement's origin. The macro file and its other
        placements are untouched.
        """
        editor = self.route.editor()
        if editor is None:
            return
        card_cls = editor._node_factory.get_graph_node()
        if card_cls is None:
            ui.notify("Groups are unavailable: no Graph-node in the registry", type="negative")
            return

        logger.info(f"📦 Detaching placement {event.node_id} from its macro")
        card_id, refusal = editor.detach_placement_from_macro(
            event.node_id,
            card_cls.class_identity.registry_key,
        )
        if card_id is None:
            ui.notify(refusal or "Could not detach this card", type="warning", multi_line=True)
            return

        self.sync_with_graph()
        wrapper = self.graph.get_node_wrapper(card_id)
        if wrapper is not None:
            self._make_sole_active_node(wrapper)
        # Notify first: entering the Group may redraw this canvas and delete its slot.
        ui.notify("Editing this instance — Update Macro… or Revert to Macro when done", type="positive")
        if self.context is not None:
            from haywire.core.signals import SubgraphNavigation

            self.context.session.publish(
                SubgraphNavigation(graph_id=self.graph.graph_id, node_id=card_id, unlocked=True)
            )

    @handles_event(RevertToMacroEvent)
    def process_revert_to_macro(self, event: RevertToMacroEvent):
        """Swap a modified instance for a placement of its origin macro (one undoable op)."""
        editor = self.route.editor()
        if editor is None:
            return
        from haywire.core.macro.source import modified_instance_origin, origin_label

        wrapper = self.graph.get_node_wrapper(event.node_id)
        origin = modified_instance_origin(wrapper.node) if wrapper is not None else None
        if wrapper is None or origin is None:
            ui.notify("This card is not a modified instance", type="warning")
            return
        # Read before the swap, which replaces the card and its definition.
        definition = getattr(wrapper.node, "resolve_definition", lambda: None)()
        label = origin_label(definition) if definition is not None else origin.key

        logger.info(f"📦 Reverting {event.node_id} to macro {origin.key}")
        placement_id, refusal = editor.promote_to_macro(
            event.node_id, origin.key, description="Revert to Macro", drop_unmatched_edges=True
        )
        if placement_id is None:
            ui.notify(refusal or "Could not revert this card", type="warning", multi_line=True)
            return

        self.sync_with_graph()
        placement = self.graph.get_node_wrapper(placement_id)
        if placement is not None:
            self._make_sole_active_node(placement)
        message = f"Reverted to {label}"
        dropped = editor.last_promotion_dropped_edges
        if dropped:
            message += f" — {dropped} connection(s) to pins {label} does not have were removed"
        ui.notify(message, type="positive")

    @handles_event(ForgetMacroOriginEvent)
    def process_forget_macro_origin(self, event: ForgetMacroOriginEvent):
        """Turn a modified instance into a plain Group (one undoable op)."""
        editor = self.route.editor()
        if editor is None:
            return
        from haywire.core.macro.source import origin_label

        wrapper = self.graph.get_node_wrapper(event.node_id)
        definition = getattr(wrapper.node, "resolve_definition", lambda: None)() if wrapper else None
        # Read before the change: the label names the macro through the origin.
        label = origin_label(definition) if definition is not None else ""

        logger.info(f"📦 Forgetting the macro origin of {event.node_id}")
        if not editor.forget_macro_origin(event.node_id):
            ui.notify("This card is not a modified instance", type="warning")
            return
        ui.notify(
            f"No longer linked to {label}" if label else "No longer linked to its macro", type="positive"
        )

    def _subgraph_node_classes(self):
        """The Graph-node and two boundary classes, or ``None`` after notifying.

        All three come from the framework's own builtin library, so a missing
        one means that library did not load — worth saying out loud rather than
        failing silently at the first use.
        """
        editor = self.route.editor()
        if editor is None:
            return None
        card_cls = editor._node_factory.get_graph_node()
        input_cls = editor._node_factory.get_subgraph_input_node()
        output_cls = editor._node_factory.get_subgraph_output_node()
        if card_cls is None or input_cls is None or output_cls is None:
            ui.notify("Groups are unavailable: no Graph-node in the registry", type="negative")
            return None
        return card_cls, input_cls, output_cls

    def _try_auto_wire(self, wrapper, pending: dict) -> None:
        """Auto-wire a node created from a mid-drag menu or search to its first port that fits.

        A port fits by ``port_fits``, exactly: node search lists a loose fit too, but its
        values would not travel as the drag's. Without one the edge goes to the node's
        ghost pin.

        ``pending`` carries the dragged-from pin's metadata (pin_id, node_id, pin_dir,
        wire, data_type, and ``type``: the chain its values travel as) — see
        NodeCreateRequestEvent.
        """
        editor = self.route.editor()
        if editor is None:
            return
        if self.context is None:
            return

        pending_pin_dir = pending.get("pin_dir", "")  # 'inlet', 'outlet' or 'swinglet'
        pending_wire = pending.get("wire", "")
        # The chain the dragged pin's values travel as; a drag without one names only its key.
        pending_type = pending.get("type") or [pending.get("data_type") or ""]
        pending_node_id = pending.get("node_id", "")
        pending_pin_id = pending.get("pin_id", "")

        # A dragged swinglet becomes the outlet end, as a drop from it onto another swinglet does.
        as_outlet = pending_pin_dir in ("outlet", "swinglet")
        # The new node's compatible direction is the opposite of the dragged pin.
        target_dir = "inlet" if as_outlet else "outlet"

        compatible_ports = [
            port.id
            for port in NodeInstanceInspector(wrapper.node).ports()
            if port_fits(
                pending_pin_dir,
                pending_wire,
                [name for name in pending_type if name],
                port.direction,
                port.wire_type,
                port.stored_chain,
                hidden=port.hidden,
            )
        ]

        if not compatible_ports:
            logger.debug(
                f"Auto-wire: {len(compatible_ports)} compatible typed ports on {wrapper.node_id}, "
                f"connecting to ghost pin (edge will be unlinked)"
            )
            # No exact match — connect to the ghost pin. The graph will create an
            # unlinked/invalid edge that draws to the ghost pin via the fallback mechanism.
            target_port_id = "root_in" if target_dir == "inlet" else "root_out"
        else:
            target_port_id = compatible_ports[0]
        new_node_id = wrapper.node_id

        if as_outlet:
            ends = (pending_node_id, pending_pin_id, new_node_id, target_port_id)
        else:
            ends = (new_node_id, target_port_id, pending_node_id, pending_pin_id)
        if self._refuses_off_stage_edge(*ends):
            self.canvas_vue.emit_sync_event(SyncEdgeConnectCancelEvent())
            return
        success = editor.create_edge(*ends)

        if success:
            logger.info(f"Auto-wired {pending_node_id}:{pending_pin_id} → {new_node_id}:{target_port_id}")
            self.canvas_vue.emit_sync_event(SyncEdgeConnectCancelEvent())
        else:
            logger.warning(
                f"Auto-wire failed for {pending_node_id}:{pending_pin_id} → {new_node_id}:{target_port_id}"
            )

    def _refuses_off_stage_edge(
        self, source_node_id: str, outlet_port_id: str, sink_node_id: str, inlet_port_id: str
    ) -> bool:
        """On a stage canvas, refuse with a notice an edge this canvas would not draw.

        Returns ``True`` when refused. A patch canvas never refuses. See ``stage_takes_edge``.
        """
        if not self.channel.stage or stage_takes_edge(
            self.graph, source_node_id, outlet_port_id, sink_node_id, inlet_port_id
        ):
            return False
        ui.notify(STAGE_EDGE_REFUSED, type="warning")
        return True

    @handles_event(EdgeCreatedEvent)
    def process_edge_creation(self, event: EdgeCreatedEvent):
        """Handle connection creation; a stage canvas refuses an edge it would not draw."""
        editor = self.route.editor()
        if editor is None:
            return
        if self._refuses_off_stage_edge(
            event.sourceNodeId, event.outletPinId, event.sinkNodeId, event.inletPinId
        ):
            return
        logger.debug(
            f"Creating connection: {event.sourceNodeId}:{event.outletPinId} -> "
            f"{event.sinkNodeId}:{event.inletPinId}"
        )
        if editor.create_edge(
            event.sourceNodeId,
            event.outletPinId,
            event.sinkNodeId,
            event.inletPinId,
        ):
            ui.notify("Connection created")
        else:
            ui.notify("Failed to create connection", type="negative")

    @handles_event(ElementRedrawEvent, ElementResetEvent, ElementRevalidateEvent)
    def process_update_element(self, event):
        """Forward element update requests directly to the graph."""
        if isinstance(event, ElementRedrawEvent):
            for node_id in event.nodes:
                self.graph.request_node_redraw(node_id)
            for edge_id in event.edges:
                self.graph.request_edge_redraw(edge_id)

        elif isinstance(event, ElementRevalidateEvent):
            for node_id in event.nodes:
                self.graph.request_node_revalidation(node_id)
            for edge_id in event.edges:
                self.graph.request_edge_revalidation(edge_id)

        elif isinstance(event, ElementResetEvent):
            # A node Reset is an undoable edit; below level mode edit there is no editor to take it.
            editor = self.route.editor()
            if editor is not None and event.nodes:
                editor.reset_nodes(list(event.nodes))
            for edge_id in event.edges:
                self.graph.request_edge_reset(edge_id)

    @handles_event(SyncEdgeReconnectEvent)
    def process_start_reconnect(self, event: SyncEdgeReconnectEvent):
        """Forward the reconnect command to Vue; the edge stays until the drag starts.

        Vue answers with ``EdgeReconnectStartedEvent`` once it found the anchor pin, and
        only then is the edge removed (see ``process_reconnect_started``).
        """
        self.canvas_vue.emit_sync_event(event)

    @handles_event(EdgeReconnectStartedEvent)
    def process_reconnect_started(self, event: EdgeReconnectStartedEvent):
        """Remove the edge whose reconnect drag Vue started.

        Order matters:
        1. Pre-remove the edge from edge_states so that the validation callback fired
           by editor.remove_elements does not emit a redundant syncEdgeRemoval to Vue,
           which already dropped the edge's visual.
        2. Remove the edge from the graph so a subsequent edgeCreated for the same
           pins is not rejected as a duplicate.
        """
        editor = self.route.editor()
        if editor is None:
            return
        self.edge_states.pop(event.edge_id, None)
        editor.remove_elements([], [event.edge_id], release_pins=False)
