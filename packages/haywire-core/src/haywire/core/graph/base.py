# haywire/core/graph/base.py
"""BaseGraph — the container for a graph's nodes, edges and variables.

It owns the validation pipeline those elements feed, and the graph-tier
settings bags ``props`` and ``meta``.
"""

from __future__ import annotations

import copy
import logging
import math
import threading
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from haywire.core.errors import Refusal, report_failure
from haywire.core.library.utils import get_registry_id_from_key
from haywire.core.validation.interface import IStructuralValidator
from haywire.core.validation.structural_validator import StructuralValidator

from ...ui.utils import generate_edge_uuid
from ..types import Propagation
from ..types.enums import PortType
from ..types.wire import WireRole
from .types import ChangeReason
from .validation import ValidationCallback, ValidationManager

if TYPE_CHECKING:
    from ..edge.edge_wrapper import EdgeWrapper
    from ..node.layout import LayoutChannel
    from ..node.node_wrapper import NodeWrapper
    from ..settings.settings_graph import GraphSettings
    from ..types import DataPort
    from .properties import GraphProperties
    from .scheduler import ValidationScheduler
    from .subgraph import SubgraphDefinition

logger = logging.getLogger(__name__)

# Smallest canvas extent on either axis.
_CANVAS_MIN_SIZE = 4000


@dataclass
class Variable:
    """A named value owned by a graph that keeps state between execution runs.

    Every variable's ``current_value`` is copied into the local context of each
    execution, where a node's worker can read it.
    """

    name: str
    data_type: str
    default_value: Any = None
    current_value: Any = None
    description: str | None = None

    def __post_init__(self):
        """Default ``current_value`` to ``default_value`` when it is ``None``."""
        if self.current_value is None:
            self.current_value = self.default_value

    def reset_to_default(self):
        """Reset ``current_value`` to ``default_value``."""
        self.current_value = self.default_value

    def to_dict(self) -> dict[str, Any]:
        """Return the variable's fields as a JSON-serializable dict."""
        return {
            "name": self.name,
            "data_type": self.data_type,
            "default_value": self.default_value,
            "current_value": self.current_value,
            "description": self.description,
        }


class BaseGraph:
    """A graph: the nodes, edges and variables describing a flow of data and control.

    Nodes are held as ``NodeWrapper``s, edges as ``EdgeWrapper``s, and every
    structural change marks the element dirty so the validation pipeline
    batches it and notifies subscribers. Use the methods here rather than the
    private managers behind them.
    """

    def __init__(
        self,
        filestem: str = "",
        validation_delay_ms: float = 50.0,
        validation_scheduler: ValidationScheduler | None = None,
    ):
        """Initialize an empty graph, requiring a settings registry on the DI context.

        ``graph_id`` is minted here as a uuid4 and is never supplied,
        serialized or reassigned, so two tabs on one file hold two different
        ids.

        Args:
            filestem: The graph's filename without extension. Only a seed —
                ``save_to_file`` and ``load_from_file`` both restamp it from
                the real path. Pass the ``"Untitled N"`` placeholder for a
                graph that has no file yet.
            validation_delay_ms: Debounce window before a batch of dirty marks
                is validated. Marks that never pause for it still validate five
                times that after the first of them (250 ms at the default).
            validation_scheduler: Strategy that runs the debounced validation
                pass. Defaults to a background ``threading.Timer``. See
                ``haywire.core.graph.scheduler``.

        Raises:
            RuntimeError: If no settings registry is configured on the DI context.
        """
        # Transient identity of this loaded instance, never serialized.
        self.graph_id: str = str(uuid.uuid4())

        self.node_wrappers: dict[str, NodeWrapper] = {}
        self.edge_wrappers: dict[str, EdgeWrapper] = {}
        self.variables: dict[str, Variable] = {}

        # Subgraph definitions, by key. A Graph-node in this graph references
        # one by key; a definition is itself a graph and may hold its own
        # table, so this is a tree. See ``core.graph.subgraph``.
        self.subgraphs: dict[str, SubgraphDefinition] = {}

        # The graph whose ``subgraphs`` table holds this one; None at the root.
        # Set by ``add_subgraph``, and what makes ``root_graph`` walkable.
        self._host_graph: BaseGraph | None = None

        # Framework-written metadata; the editable fields live in the `meta` bag
        # below. filestem is derived from the real path by save_to_file and
        # load_from_file, never read back from the file it was saved in.
        self.filestem: str = filestem or "Untitled"
        self.created_at: str = datetime.now().isoformat()
        self.modified_at: str | None = None

        # Auto-expanded when nodes approach the boundary. Derived from node
        # positions and not serialized; add_node_wrapper grows it as each node is added.
        # ``canvas_width``/``canvas_height`` are the PATCH extent; every other channel's
        # extent is held by name.
        self.canvas_width: int = _CANVAS_MIN_SIZE
        self.canvas_height: int = _CANVAS_MIN_SIZE
        self._channel_extents: dict[str, tuple[int, int]] = {}
        self._canvas_size_changed: set[str] = set()

        # Library-wide compatibility findings from the most recent load_from_dict call.
        # Node-specific findings are written directly onto node state as NodeWarnings.
        self.library_compatibility_findings: list[str] = []
        # As the loaded file had them: what a save writes for a node whose class is not loaded.
        self._loaded_requires: dict[str, str] = {}
        self._loaded_declarations: dict[str, Any] = {}

        # The graph tier. The registry comes from the DI context, like node
        # bags, and must already be configured.
        from haywire.core.di.context import get_settings_registry
        from haywire.core.graph.metadata import GraphMetadata
        from haywire.core.graph.properties import GraphProperties

        settings_registry = get_settings_registry()
        self.props: GraphProperties = GraphProperties(registry=settings_registry, graph=self)
        self.props._subscribe_settings()

        # Graphs have no _settings_bags auto-discovery, so settings_bag_for()
        # and cleanup() name both bags by hand.
        self.meta: GraphMetadata = GraphMetadata(registry=settings_registry, graph=self)
        self.meta._subscribe_settings()

        # Kept so a Subgraph loaded into this graph can debounce the way its
        # host does. A definition left on the default background timer can
        # validate after the host has been flushed and subscribed, which
        # reports a load as a user edit.
        self.validation_scheduler: ValidationScheduler | None = validation_scheduler
        self.validation_delay_ms: float = validation_delay_ms

        self._validation = ValidationManager(
            graph=self, debounce_ms=validation_delay_ms, scheduler=validation_scheduler
        )

        self._structural: IStructuralValidator = StructuralValidator(graph=self)

    # =========================================================================
    # VALIDATION API (delegates to internal manager)
    # =========================================================================

    def subscribe_to_validation(self, callback: ValidationCallback) -> None:
        """Register ``callback`` to run after each validation batch that found changes.

        The callback receives the batch's ``ValidationResult``. Registering the same
        callback twice still calls it once per batch.
        """
        self._validation.subscribe(callback)

    def unsubscribe_from_validation(self, callback: ValidationCallback) -> None:
        """Remove ``callback`` from the subscribers; a callback that isn't subscribed is ignored."""
        self._validation.unsubscribe(callback)

    def get_validation_stats(self) -> dict[str, Any]:
        """Return the validation pipeline's counters.

        Returns:
            The dict described in ``ValidationManager.get_statistics``.
        """
        return self._validation.get_statistics()

    def force_validation(self):
        """Validate every queued request now, without waiting for the debounce.

        Call before handing the graph to the interpreter for assembly.

        Subgraphs are drained first, deepest first, because a Graph-node
        reports its interior's batch on this graph — draining this graph alone
        would leave marks queued below it that land afterwards.
        """
        for definition in list(self.subgraphs.values()):
            definition.force_validation()
        self._validation.force_immediate_validation()

    # =========================================================================
    # REFRESH REQUESTS (bypass undo history - non-mutating operations)
    # =========================================================================

    def request_node_redraw(self, node_id: str) -> None:
        """Request visual refresh for a node. Does not modify state."""
        if node_id in self.node_wrappers:
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_REDRAW_REQUESTED)

    def request_node_revalidation(self, node_id: str) -> None:
        """Request structural revalidation for a node and its connected edges."""
        if node_id in self.node_wrappers:
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_VALIDATION_REQUESTED)

    def request_node_rebuild(self, node_id: str, node_data: dict[str, Any] | None = None) -> None:
        """Rebuild a node in the next validation pass: exactly from *node_data*, or through ``init()``.

        *node_data* is a ``NodeWrapper.serialize()["node_data"]``. The pass rebuilds the
        node's edges with it, as for a reset. An unknown node id is ignored.
        """
        wrapper = self.node_wrappers.get(node_id)
        if wrapper is not None:
            wrapper.set_rebuild_data(node_data)
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_RESET_REQUESTED)

    def request_edge_redraw(self, edge_id: str) -> None:
        """Request visual refresh for an edge. Does not modify state."""
        if edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_REDRAW_REQUESTED)

    def request_edge_revalidation(self, edge_id: str) -> None:
        """Request structural revalidation for an edge."""
        if edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_VALIDATION_REQUESTED)

    def request_edge_reset(self, edge_id: str) -> None:
        """Request full rebuild for an edge (re-runs build + port link update)."""
        if edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_RESET_REQUESTED)

    def request_full_redraw(self) -> None:
        """Request visual refresh for all nodes and edges."""
        for node_id in self.node_wrappers:
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_REDRAW_REQUESTED)
        for edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_REDRAW_REQUESTED)

    def request_full_revalidation(self) -> None:
        """Request structural revalidation for all nodes and edges."""
        for node_id in self.node_wrappers:
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_VALIDATION_REQUESTED)
        for edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_VALIDATION_REQUESTED)

    def request_full_reset(self) -> None:
        """Request full rebuild for all nodes and edges."""
        for node_id in self.node_wrappers:
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_RESET_REQUESTED)
        for edge_id in self.edge_wrappers:
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_RESET_REQUESTED)

    # =========================================================================
    # NODE MANAGEMENT
    # =========================================================================

    def generate_unique_node_id(self, registry_key: str = "node") -> str:
        """Return a node ID, prefixed from ``registry_key``, that no node in this graph's Subgraph tree uses.

        Ids are unique across the whole tree, from ``root_graph`` down, so a node
        can be looked up by id alone — see
        ``haywire.core.assembly.flat_view.FlatGraphView.get_node_wrapper``.
        :meth:`add_subgraph` is where an id space from elsewhere could break
        that, and checks.
        """
        prefix = get_registry_id_from_key(registry_key)
        root = self.root_graph

        while True:
            node_id = f"{prefix}_{uuid.uuid4().hex[:8]}"
            if not root.tree_contains_node_id(node_id):
                return node_id

    # =========================================================================
    # SUBGRAPH TABLE
    # =========================================================================

    @property
    def root_graph(self) -> BaseGraph:
        """The graph at the top of this Subgraph tree; ``self`` for a graph that owns a file."""
        graph: BaseGraph = self
        while graph._host_graph is not None:
            graph = graph._host_graph
        return graph

    def tree_contains_node_id(self, node_id: str) -> bool:
        """Return whether ``node_id`` names a node in this graph or any Subgraph beneath it."""
        if node_id in self.node_wrappers:
            return True
        return any(definition.tree_contains_node_id(node_id) for definition in self.subgraphs.values())

    def tree_node_ids(self) -> set[str]:
        """Every node id in this graph and in every Subgraph beneath it."""
        ids = set(self.node_wrappers)
        for definition in self.subgraphs.values():
            ids |= definition.tree_node_ids()
        return ids

    def add_subgraph(self, definition: SubgraphDefinition) -> SubgraphDefinition:
        """Register ``definition`` in this graph's table under its own key and return it.

        A node id is unique across the whole tree, which is what lets a node be
        found by id alone. Attaching a definition is the one moment an id space
        from another tree arrives, so it is checked here.

        The definition, and every Subgraph already nested in it, also adopts
        this graph's validation scheduler. Most callers build a
        ``SubgraphDefinition`` with no scheduler of its own, so without this a
        Subgraph of a ``SyncScheduler`` graph would validate on a background
        timer — see ``ValidationManager.adopt_scheduler`` for what that
        deadlocks. They also validate under this graph's lock from now on, so
        the whole tree runs one batch at a time; see
        ``ValidationManager.share_lock``.

        Raises:
            ValueError: If the key is already taken, or if the definition holds
                a node id the destination tree already uses.
        """
        if definition.key in self.subgraphs:
            raise ValueError(f"Subgraph definition '{definition.key}' already exists in graph")

        collisions = definition.tree_node_ids() & self.root_graph.tree_node_ids()
        if collisions:
            raise ValueError(
                f"Subgraph definition '{definition.key}' holds node ids already in this graph: "
                f"{', '.join(sorted(collisions))}"
            )

        self.subgraphs[definition.key] = definition
        definition._host_graph = self
        definition._join_host_validation(self.validation_scheduler, self._validation.lock)
        return definition

    def _join_host_validation(self, scheduler: ValidationScheduler | None, lock: threading.RLock) -> None:
        """Validate this graph and every Subgraph nested in it on ``scheduler`` and under ``lock``."""
        self.validation_scheduler = scheduler
        self._validation.adopt_scheduler(scheduler)
        self._validation.share_lock(lock)
        for definition in self.subgraphs.values():
            definition._join_host_validation(scheduler, lock)

    def get_subgraph(self, key: str) -> SubgraphDefinition | None:
        """Return the Subgraph definition under ``key``, or ``None`` if this graph has none."""
        return self.subgraphs.get(key)

    def detach_subgraph(self, key: str) -> SubgraphDefinition | None:
        """Take the Subgraph definition under ``key`` out of this table intact, or ``None``.

        The definition keeps its live nodes and edges and is left with no host,
        ready to be handed to another graph's :meth:`add_subgraph`. That move is
        what a Graph-node needs when it is collapsed into a Group or expanded
        out of one: ``resolve_definition`` reads the table of the graph that
        owns the node, so the definition has to travel with the card.

        Use :meth:`remove_subgraph` to get rid of a definition for good.

        Example::

            target.add_subgraph(source.detach_subgraph(key))
        """
        definition = self.subgraphs.pop(key, None)
        if definition is None:
            return None

        definition._host_graph = None
        return definition

    def remove_subgraph(self, key: str) -> SubgraphDefinition | None:
        """Remove and return the Subgraph definition under ``key``, or ``None`` if unknown.

        The removed definition is cleared and cleaned up, so its nodes release
        their settings subscriptions. Its own Subgraphs go with it.
        """
        definition = self.detach_subgraph(key)
        if definition is None:
            return None

        definition.clear()
        definition.cleanup()
        return definition

    def generate_unique_subgraph_key(self, prefix: str = "subgraph") -> str:
        """Return a Subgraph key that no definition in this graph's table uses."""
        while True:
            key = f"{prefix}_{uuid.uuid4().hex[:6]}"
            if key not in self.subgraphs:
                return key

    # =========================================================================
    # Node Wrapper Management
    # =========================================================================

    def create_node_wrapper(
        self,
        registry_key: str,
        node_data: dict[str, Any] | None = None,
        node_id: str | None = None,
        *,
        position: tuple[float, float] | None = None,
        props: Mapping[str, Any] | None = None,
    ) -> NodeWrapper | None:
        """Create a node of type ``registry_key``, build it, and add it to the graph.

        Args:
            node_data: Serialized node data to build the node from, as for a
                paste or a load; it carries the node's position in its props.
                When ``None`` the node is built blank.
            node_id: A pre-minted node id to adopt, so edges already remapped
                to it connect to the node this call creates. When ``None`` a
                fresh unique id is generated.
            position: ``(x, y)`` in canvas coordinates for a node built blank.
                When ``None`` the node keeps its props default, ``(0, 0)``.
            props: Values of ``NodeProperties`` fields to set once the node is
                built, e.g. ``{"on_stage": True, "stage_x": 40.0}``. A blank node
                still runs its ``init()``; ``node_data`` is for a saved node.

        Returns:
            The added wrapper.

        Raises:
            ValueError: If ``node_id`` is already in the graph.
        """
        from ..node.node_wrapper import NodeWrapper

        if node_id is None:
            node_id = self.generate_unique_node_id(registry_key)
        wrapper = NodeWrapper(registry_key=registry_key, node_id=node_id, graph=self)

        wrapper.build(node_data or {})
        if position is not None:
            wrapper.move(*position)
        if props:
            wrapper.set_props(props)

        return self.add_node_wrapper(wrapper)

    def add_node_wrapper(self, wrapper: NodeWrapper) -> NodeWrapper:
        """Add an already built wrapper to the graph and mark it dirty as ``NODE_ADDED``.

        Registers the wrapper and resizes the canvas to fit it.

        Returns:
            The added wrapper.

        Raises:
            ValueError: If a wrapper with the same ``node_id`` is already in the graph.
        """
        if wrapper.node_id in self.node_wrappers:
            raise ValueError(f"Node wrapper with ID '{wrapper.node_id}' already exists in graph")

        self.node_wrappers[wrapper.node_id] = wrapper

        wrapper.set_as_registered(True)

        self._check_all_canvas_sizes()

        self._validation.mark_node_dirty(wrapper.node_id, ChangeReason.NODE_ADDED)

        logger.debug(f"Added node wrapper: {wrapper.node_id}")

        return wrapper

    def remove_node_wrapper(self, wrapper: NodeWrapper) -> NodeWrapper | None:
        """Remove ``wrapper`` and every edge attached to it, marking them all dirty as removed.

        Returns:
            The removed wrapper, or ``None`` if it isn't in this graph.
        """
        node_id = wrapper.node_id

        if node_id not in self.node_wrappers:
            return None

        # Collected before the node goes, so the edges are still reachable.
        connected_edges = self._get_all_edges(node_id)

        wrapper = self.node_wrappers.pop(node_id)

        wrapper.set_as_registered(False)

        self._check_all_canvas_sizes()

        self._validation.mark_node_dirty(node_id, ChangeReason.NODE_REMOVED)

        for edge_wrapper in connected_edges:
            self.remove_edge_wrapper(edge_wrapper.edge_id)

        logger.debug(f"Removed node wrapper: {node_id} (removed {len(connected_edges)} connected edges)")

        return wrapper

    def get_node_wrapper(self, node_id: str) -> NodeWrapper | None:
        """Return the wrapper for ``node_id``, or ``None`` if this graph has no such node."""
        return self.node_wrappers.get(node_id)

    def move_node(
        self, node_id: str, new_x: float, new_y: float, channel: LayoutChannel | None = None
    ) -> bool:
        """Move a node to ``(new_x, new_y)`` in ``channel`` and mark it dirty as ``NODE_MOVED``.

        Resizes the canvas if the new position needs it.

        Args:
            node_id: Id of the node to move.
            new_x: Target x position.
            new_y: Target y position.
            channel: Layout channel to write. ``None`` means ``PATCH``.

        Returns:
            ``True`` if the node was moved, ``False`` if this graph has no
            node with ``node_id``.
        """
        from ..node.layout import PATCH  # a module-level import cycles through haywire.core.node

        channel = channel if channel is not None else PATCH
        wrapper = self.node_wrappers.get(node_id)
        if wrapper is None:
            return False

        wrapper.move(new_x, new_y, channel)

        self._check_canvas_size(channel)

        self._validation.mark_node_dirty(node_id, ChangeReason.NODE_MOVED)

        return True

    def get_node_wrappers_by_type(self, registry_key: str) -> list[NodeWrapper]:
        """Return every node wrapper in the graph whose type is ``registry_key``."""
        return [wrapper for wrapper in self.node_wrappers.values() if wrapper.registry_key == registry_key]

    def list_node_wrappers(self) -> list[NodeWrapper]:
        """Return every node wrapper in the graph."""
        return list(self.node_wrappers.values())

    # =========================================================================
    # CANVAS SIZE MANAGEMENT
    # =========================================================================

    def canvas_extent(self, channel: LayoutChannel) -> tuple[int, int]:
        """Return the ``(width, height)`` of the canvas that lays nodes out in ``channel``.

        The ``PATCH`` extent is ``canvas_width`` by ``canvas_height``. A channel whose extent
        has not been measured reads as ``_CANVAS_MIN_SIZE`` on both axes.
        """
        if channel.name == "patch":
            return self.canvas_width, self.canvas_height
        return self._channel_extents.get(channel.name, (_CANVAS_MIN_SIZE, _CANVAS_MIN_SIZE))

    def _member_bounds(self, channel: LayoutChannel) -> tuple[float, float, float, float] | None:
        """Return ``(left, top, right, bottom)`` in canvas pixels of the cards ``channel`` includes.

        ``None`` when the channel includes no node.
        """
        members = [w.node.props for w in self.node_wrappers.values() if channel.includes(w.node.props)]
        if not members:
            return None
        lefts, tops, rights, bottoms = [], [], [], []
        for props in members:
            x, y = channel.to_canvas(getattr(props, channel.x), getattr(props, channel.y))
            lefts.append(x)
            tops.append(y)
            rights.append(x + getattr(props, channel.width))
            bottoms.append(y + getattr(props, channel.height))
        return min(lefts), min(tops), max(rights), max(bottoms)

    @staticmethod
    def _canvas_indent(bounds: tuple[float, float, float, float]) -> float:
        """Return the margin a trimmed canvas leaves around ``bounds``: its shorter side."""
        left, top, right, bottom = bounds
        return min(right - left, bottom - top)

    def _check_canvas_size(self, channel: LayoutChannel | None = None) -> bool:
        """Recompute the canvas extent of ``channel`` from the nodes it includes.

        Each axis reaches past the furthest card edge by the larger of the space before the
        nearest card and the shorter side of the box around all cards, and is never below
        ``_CANVAS_MIN_SIZE``. So a layout from :meth:`trimmed_positions` keeps its extent.
        Adds the channel's name to ``_canvas_size_changed`` when the extent actually
        changes, so the next ``ValidationResult`` carries it.

        Args:
            channel: Layout channel to measure. ``None`` means ``PATCH``.

        Returns:
            ``True`` if the extent changed.
        """
        from ..node.layout import PATCH  # a module-level import cycles through haywire.core.node

        channel = channel if channel is not None else PATCH
        bounds = self._member_bounds(channel)
        if bounds is None:
            new_w = _CANVAS_MIN_SIZE
            new_h = _CANVAS_MIN_SIZE
        else:
            left, top, right, bottom = bounds
            indent = self._canvas_indent(bounds)
            new_w = max(_CANVAS_MIN_SIZE, math.ceil(right + max(left, indent)))
            new_h = max(_CANVAS_MIN_SIZE, math.ceil(bottom + max(top, indent)))

        if (new_w, new_h) == self.canvas_extent(channel):
            return False

        if channel.name == "patch":
            self.canvas_width = new_w
            self.canvas_height = new_h
        else:
            self._channel_extents[channel.name] = (new_w, new_h)
        self._canvas_size_changed.add(channel.name)
        logger.debug(f"Canvas '{channel.name}' resized to {new_w}×{new_h}")
        return True

    def _check_all_canvas_sizes(self) -> bool:
        """Run ``_check_canvas_size`` for every layout channel; ``True`` if any extent changed."""
        from ..node.layout import CHANNELS  # a module-level import cycles through haywire.core.node

        return any([self._check_canvas_size(channel) for channel in CHANNELS])

    def _take_canvas_size_changes(self) -> dict[str, tuple[int, int]]:
        """Return the extent of each channel flagged as changed, and clear the flags."""
        from ..node.layout import CHANNELS  # a module-level import cycles through haywire.core.node

        changed = {
            channel.name: self.canvas_extent(channel)
            for channel in CHANNELS
            if channel.name in self._canvas_size_changed
        }
        self._canvas_size_changed.clear()
        return changed

    def estimate_canvas_size(self) -> None:
        """Set every channel's canvas extent from the current node positions.

        Call after loading a graph from disk, before attaching any UI. Leaves
        ``_canvas_size_changed`` clear, so no ``ValidationResult`` reports the
        initial sizes as a resize.
        """
        self._check_all_canvas_sizes()
        self._canvas_size_changed.clear()

    def trimmed_positions(self, channel: LayoutChannel | None = None) -> dict[str, dict[str, float]]:
        """Return the positions that centre every card in ``channel`` on a trimmed canvas.

        The cards move together, locked ones included, so a margin the size of the shorter
        side of the box around them is left on all four sides. Where that makes an axis
        shorter than ``_CANVAS_MIN_SIZE``, the cards are centred on that axis instead. The
        canvas extent follows on the next size check.

        Args:
            channel: Layout channel to trim. ``None`` means ``PATCH``.

        Returns:
            Node id to ``{"x": ..., "y": ...}`` in ``channel`` coordinates, ready for
            ``Editor.move_nodes_to``. Only nodes that move are listed, so an
            already-trimmed canvas returns an empty dict.

        Example::

            editor.move_nodes_to(graph.trimmed_positions())
        """
        from ..node.layout import PATCH  # a module-level import cycles through haywire.core.node

        channel = channel if channel is not None else PATCH
        bounds = self._member_bounds(channel)
        if bounds is None:
            return {}
        left, top, right, bottom = bounds
        indent = self._canvas_indent(bounds)
        width, height = right - left, bottom - top
        dx = round((max(_CANVAS_MIN_SIZE, width + 2 * indent) - width) / 2 - left)
        dy = round((max(_CANVAS_MIN_SIZE, height + 2 * indent) - height) / 2 - top)
        if dx == 0 and dy == 0:
            return {}
        positions = {}
        for node_id, wrapper in self.node_wrappers.items():
            props = wrapper.node.props
            if channel.includes(props):
                positions[node_id] = {
                    "x": getattr(props, channel.x) + dx,
                    "y": getattr(props, channel.y) + dy,
                }
        return positions

    def _get_port(self, node_id: str, port_id: str) -> DataPort:
        """Convenience method to get a port from a node."""
        return self.node_wrappers[node_id].node.ports[port_id]

    def _get_ports(self, node_id: str) -> list[DataPort]:
        """Get all current inlet and outlet ports from a node."""
        ports = []
        for port in self.node_wrappers[node_id].node.ports.values():
            if port.is_inlet() or port.is_outlet():
                ports.append(port)

        return ports

    # =========================================================================
    # EDGE MANAGEMENT
    # =========================================================================

    def create_edge_wrapper(
        self,
        source_node_id: str,
        outlet_port_id: str,
        sink_node_id: str,
        inlet_port_id: str,
        propagation: Propagation = Propagation.EAGER,
        style: Mapping[str, Any] | None = None,
    ) -> EdgeWrapper | None:
        """Create an edge between two ports, build its adapter chain, and add it to the graph.

        Args:
            propagation: The mode chosen for the edge; the wire type fits or locks it.
            style: The edge's saved style values (see ``EdgeWrapper.serialize``).

        Returns:
            The added wrapper.

        Raises:
            Refusal: If an edge with the same id is already in the graph, or
                one already links these pins the other way.
        """
        from ..edge.edge_wrapper import EdgeWrapper

        edge_wrapper = EdgeWrapper(
            graph=self,
            source_node_id=source_node_id,
            outlet_port_id=outlet_port_id,
            sink_node_id=sink_node_id,
            inlet_port_id=inlet_port_id,
            propagation=propagation,
            style=style,
        )

        edge_wrapper.build()

        return self.add_edge_wrapper(edge_wrapper)

    def add_edge_wrapper(self, edge_wrapper: EdgeWrapper) -> EdgeWrapper:
        """Add an already built wrapper to the graph, link it to its ports, and mark it ``EDGE_ADDED``.

        Returns:
            The added wrapper.

        Raises:
            Refusal: If a wrapper with the same ``edge_id`` is already in the graph, or one
                already links the same two pins the other way (one edge between two pins).
        """
        if edge_wrapper.edge_id in self.edge_wrappers:
            raise Refusal(f"Edge wrapper with UUID '{edge_wrapper.edge_id}' already exists in graph")

        reverse = generate_edge_uuid(
            edge_wrapper.sink_node_id,
            edge_wrapper.inlet_port_id,
            edge_wrapper.source_node_id,
            edge_wrapper.outlet_port_id,
        )
        if reverse in self.edge_wrappers:
            raise Refusal(f"Edge wrapper '{reverse}' already links these pins the other way")

        self.edge_wrappers[edge_wrapper.edge_id] = edge_wrapper
        edge_wrapper.set_as_registered(True)

        edge_wrapper.link()

        self._validation.mark_edge_dirty(edge_wrapper.edge_id, ChangeReason.EDGE_ADDED)

        logger.debug(f"Added edge wrapper: {edge_wrapper.edge_id}")

        return edge_wrapper

    def remove_edge_wrapper(self, edge_id: str) -> EdgeWrapper | None:
        """Remove the edge with ``edge_id``, detach it from its ports, and mark it ``EDGE_REMOVED``.

        Returns:
            The removed wrapper, or ``None`` if this graph has no such edge.
        """
        if edge_id not in self.edge_wrappers:
            return None

        edge_wrapper = self.edge_wrappers[edge_id]

        del self.edge_wrappers[edge_id]
        edge_wrapper.set_as_registered(False)

        edge_wrapper.detach()

        self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_REMOVED)

        logger.debug(f"Removed edge wrapper: {edge_id}")

        return edge_wrapper

    def get_edge_wrapper(self, edge_id: str) -> EdgeWrapper | None:
        """Return the wrapper for ``edge_id``, or ``None`` if this graph has no such edge."""
        return self.edge_wrappers.get(edge_id)

    def list_edge_wrappers(self) -> list[EdgeWrapper]:
        """Return every edge wrapper in the graph."""
        return list(self.edge_wrappers.values())

    def _get_edge_wrappers_for_port(
        self, node_id: str, port_id: str, *, incoming: bool
    ) -> list[EdgeWrapper]:
        """Return the edge wrappers at one end of ``port_id`` on ``node_id``.

        A swinglet may be either end of an edge, so the caller names the end:
        ``incoming=True`` returns the edges whose inlet end is this port,
        ``incoming=False`` those whose outlet end is.
        """
        connected_wrappers = []

        for wrapper in self.edge_wrappers.values():
            if incoming and wrapper.sink_node_id == node_id and wrapper.inlet_port_id == port_id:
                connected_wrappers.append(wrapper)
            if not incoming and wrapper.source_node_id == node_id and wrapper.outlet_port_id == port_id:
                connected_wrappers.append(wrapper)

        return connected_wrappers

    def control_transitions(self, node_id: str) -> dict[str, tuple[str, str]]:
        """Return where control leaves ``node_id``, by control outlet.

        The control topology of the graph, asked as one question so a view over
        the graph can answer it differently — see
        ``haywire.core.assembly.flat_view.FlatGraphView``, which splices
        Subgraph crossings in here.

        An outlet with no valid edge is left out. A returned key need not name a
        real port and a returned inlet id need not either: the VM stores the
        inlet id on ``ExecutionContext.control_pin`` without resolving it, and
        looks the outlet id up only in the map this builds.

        Returns:
            ``{outlet_port_id: (next_node_id, inlet_port_id)}``.
        """
        transitions: dict[str, tuple[str, str]] = {}

        wrapper = self.get_node_wrapper(node_id)
        if wrapper is None:
            return transitions

        outlets = wrapper.node.get_ports(is_port_type=PortType.OUTLET, is_role=WireRole.SEQUENCE)
        for outlet in outlets:
            # A control outlet carries at most one connection.
            edges = outlet.outgoing.valid_edges()
            if edges:
                transitions[outlet.id] = (edges[0].sink_node_id, edges[0].edge.inlet_port_id)

        return transitions

    def _get_edge_wrappers_for_node(self, node_id: str) -> list[EdgeWrapper]:
        """Return every edge wrapper whose source or sink is ``node_id``."""
        connected_wrappers = []

        for wrapper in self.edge_wrappers.values():
            if wrapper.sink_node_id == node_id or wrapper.source_node_id == node_id:
                connected_wrappers.append(wrapper)

        return connected_wrappers

    def _get_all_edges(self, node_id: str) -> list[EdgeWrapper]:
        """Return every edge wrapper attached to ``node_id``, linked or not."""
        connected_edges = []
        for edges in self.edge_wrappers.values():
            if edges.sink_node_id == node_id or edges.source_node_id == node_id:
                connected_edges.append(edges)
        return connected_edges

    def _get_linked_edges(self, node_id: str) -> list[EdgeWrapper]:
        """Return the edge wrappers currently linked to ``node_id``'s ports.

        An edge attached to the node but not linked to its ports is left out;
        see ``_get_all_edges``.
        """
        connected_edges = []
        for port in self._get_ports(node_id):
            for edge_uuid in port._get_linked_edges_uuid():
                connected_edges.append(self.edge_wrappers[edge_uuid])
        return connected_edges

    # =========================================================================
    # VARIABLE MANAGEMENT
    # =========================================================================

    def add_variable(self, variable: Variable) -> Variable:
        """Add a variable to the graph and return it.

        Raises:
            ValueError: If the graph already has a variable with that name.
        """
        if variable.name in self.variables:
            raise ValueError(f"Variable '{variable.name}' already exists in graph")

        self.variables[variable.name] = variable
        return variable

    def remove_variable(self, name: str) -> Variable | None:
        """Remove the variable called ``name`` and return it, or ``None`` if there is none."""
        return self.variables.pop(name, None)

    def get_variable(self, name: str) -> Variable | None:
        """Return the variable called ``name``, or ``None`` if there is none."""
        return self.variables.get(name)

    def set_variable_value(self, name: str, value: Any) -> bool:
        """Set the current value of the variable called ``name``.

        Returns:
            ``False`` if the graph has no such variable, otherwise ``True``.
        """
        if name in self.variables:
            self.variables[name].current_value = value
            return True
        return False

    def get_variable_value(self, name: str) -> Any:
        """Return the current value of the variable called ``name``, or ``None`` if there is none."""
        variable = self.variables.get(name)
        return variable.current_value if variable else None

    def reset_all_variables(self):
        """Reset every variable to its default value."""
        for variable in self.variables.values():
            variable.reset_to_default()

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    def get_disconnected_components(self) -> list[list[str]]:
        """Return the graph's connected components, each as a list of node IDs.

        Edge direction is ignored, so two nodes joined by any edge land in the
        same component.
        """
        visited = set()
        components = []

        def dfs(node_id: str, component: list[str]):
            if node_id in visited:
                return
            visited.add(node_id)
            component.append(node_id)

            for edge in self.edge_wrappers.values():
                if edge.source_node_id == node_id:
                    dfs(edge.sink_node_id, component)
                elif edge.sink_node_id == node_id:
                    dfs(edge.source_node_id, component)

        for node_id in self.node_wrappers.keys():
            if node_id not in visited:
                component: list[str] = []
                dfs(node_id, component)
                components.append(component)

        return components

    # =========================================================================
    # CLEANUP
    # =========================================================================

    def clear(self):
        """Remove every node, edge, variable and Subgraph definition from the graph.

        Subscribers are notified of all the removals, through an immediate
        validation pass, before the wrappers are cleaned up. The graph stays
        usable afterwards; ``cleanup()`` is what releases it for good.
        """
        # Definitions go first, and through remove_subgraph so each releases
        # its own nodes' settings subscriptions.
        for key in list(self.subgraphs.keys()):
            self.remove_subgraph(key)

        # Edges before nodes: the edge marks need their wrappers still in place.
        for edge_id in list(self.edge_wrappers.keys()):
            self._validation.mark_edge_dirty(edge_id, ChangeReason.EDGE_REMOVED)

        for node_id in list(self.node_wrappers.keys()):
            self._validation.mark_node_dirty(node_id, ChangeReason.NODE_REMOVED)

        # Notify listeners while the wrappers are still alive.
        self._validation.force_immediate_validation()

        for node_wrapper in self.node_wrappers.values():
            node_wrapper.cleanup()

        for edge_wrapper in self.edge_wrappers.values():
            edge_wrapper.cleanup()

        self.node_wrappers.clear()
        self.edge_wrappers.clear()
        self.variables.clear()

        self._validation.clear()

    def settings_bag_for(self, owner_cls: type) -> GraphSettings | None:
        """Return this graph's settings bag that is an instance of ``owner_cls``, or ``None``.

        Matches ``props`` and ``meta`` by class (see ADR 0022).
        """
        for bag in (self.props, self.meta):
            if isinstance(bag, owner_cls):
                return bag
        return None

    def cleanup(self) -> None:
        """Release graph-owned resources: every node and edge, and both settings bags.

        The nodes stop hearing about reloads of their class. Unlike ``clear()``,
        no subscriber is notified of the removals. Recurses into every Subgraph
        definition. Call when the graph object is discarded for good. ``clear()``
        does not call it, so a cleared graph stays usable.
        """
        for definition in self.subgraphs.values():
            definition.cleanup()
        for node_wrapper in self.node_wrappers.values():
            node_wrapper.cleanup()
        for edge_wrapper in self.edge_wrappers.values():
            edge_wrapper.cleanup()
        self.node_wrappers.clear()
        self.edge_wrappers.clear()
        self.props._cleanup()
        self.meta._cleanup()

    # =========================================================================
    # SERIALIZATION
    # =========================================================================

    def to_dict(self, include_data: bool = True) -> dict[str, Any]:
        """Return the graph as a JSON-serializable dict, stamped with the current format version.

        Subgraph definitions go in a ``subgraphs`` table, except a macro
        placement's interior: it is rebuilt from its template on load.

        Args:
            include_data: When ``False``, node field values are left out and
                only the structure is serialized.
        """
        from haywire.core.graph.prehydration import CURRENT_FORMAT_VERSION

        requires, declarations = self._requires_and_declarations()
        nodes = {
            node_id: wrapper.serialize(include_data=include_data)
            for node_id, wrapper in self.node_wrappers.items()
        }
        self._add_own_declarations(nodes, declarations)
        return {
            "format_version": CURRENT_FORMAT_VERSION,
            "filestem": self.filestem,
            "created_at": self.created_at,
            "modified_at": self.modified_at,
            "requires": requires,
            "declarations": declarations,
            "meta": self.meta._to_dict(),
            "nodes": nodes,
            "edges": {edge_id: wrapper.serialize() for edge_id, wrapper in self.edge_wrappers.items()},
            "variables": {name: var.to_dict() for name, var in self.variables.items()},
            "props": self.props._to_dict(),
            # A template-instantiated definition is left out: the macro file is
            # what it is rebuilt from, and writing a copy here would let the two
            # drift apart. See ADR 0038.
            "subgraphs": {
                key: definition.to_dict(include_data=include_data)
                for key, definition in self.subgraphs.items()
                if getattr(definition, "template_key", None) is None
            },
        }

    def _requires_and_declarations(self) -> tuple[dict[str, str], dict[str, Any]]:
        """Return the file's ``requires`` and ``declarations`` tables for the nodes held now.

        ``requires`` maps each library a node comes from to its version, and
        ``declarations`` each node class's registry key to the ports its ``init()``
        declares (``NodeData.saved_declaration``). A node whose class is not loaded keeps
        the entries of the file it came from.
        """
        requires: dict[str, str] = {}
        declarations: dict[str, Any] = {}
        for wrapper in self.node_wrappers.values():
            key = wrapper.registry_key
            library_name = key.split(":", 1)[0]
            node = wrapper._node_instance
            if node is None or wrapper.is_stand_in:
                if library_name in self._loaded_requires:
                    requires.setdefault(library_name, self._loaded_requires[library_name])
                if key in self._loaded_declarations:
                    declarations.setdefault(key, self._loaded_declarations[key])
                continue
            library = node.library
            if library.name and library.version:
                requires[library.name] = library.version
            declarations.setdefault(key, node.saved_declaration)
        return dict(sorted(requires.items())), dict(sorted(declarations.items()))

    def _add_own_declarations(self, nodes: dict[str, Any], declarations: dict[str, Any]) -> None:
        """Give each serialized node whose declaration is not its class's entry its own, in place.

        A node whose ``init()`` declares something of its own, such as its id as a default,
        differs from the one entry ``declarations`` holds for its class. It carries its
        declaration in its data under ``DECLARED_KEY``, which a load reads before the entry.
        """
        from ..node.previous_setup import DECLARED_KEY, same_declaration

        for node_id, wrapper in self.node_wrappers.items():
            node = wrapper._node_instance
            node_data = nodes[node_id].get("node_data")
            if node is None or wrapper.is_stand_in or node_data is None:
                continue
            own = node.saved_declaration
            if not same_declaration(declarations.get(wrapper.registry_key), own):
                node_data[DECLARED_KEY] = copy.deepcopy(own)

    def load_from_dict(self, data: dict[str, Any]) -> bool:
        """Replace this graph's contents with ``data``, upgraded to the current file format first.

        Clears the graph, restores the ``props`` and ``meta`` bags, then the
        variables, the Subgraph definitions, nodes and edges; a Subgraph, node
        or edge that fails to load is logged and skipped. Definitions come
        before nodes so a Graph-node finds its Subgraph when it is built.
        ``created_at`` and ``modified_at`` come from ``data``, ``filestem``
        does not. Compatibility warnings for the loaded nodes are applied at
        the end.

        Returns:
            ``True`` on success, ``False`` if the load raised.

        Raises:
            HaywireException: If ``data`` came from a newer Haywire, or is not a graph.
        """
        from haywire.core.graph.prehydration import prehydrate

        data = prehydrate(data)

        try:
            # graph_id and filestem are not read back: the first is this
            # instance's identity, the second comes from the real path.
            self.created_at = data.get("created_at") or self.created_at
            self.modified_at = data.get("modified_at")

            self.clear()

            self._loaded_requires = dict(data.get("requires") or {})
            self._loaded_declarations = copy.deepcopy(data.get("declarations") or {})

            # Restored before the nodes: a node bag's graph mirrors seed from
            # these cells at construction. _reset_all first, because this graph
            # may be reused and still carry the previous file's opinions.
            self.props._reset_all()
            self.props._from_dict(data.get("props", {}))

            # No node-side mirrors, so its order relative to the nodes is free.
            self.meta._reset_all()
            self.meta._from_dict(data.get("meta", {}))

            if "variables" in data:
                for name, var_data in data["variables"].items():
                    var = Variable(
                        name=var_data["name"],
                        data_type=var_data["data_type"],
                        default_value=var_data.get("default_value"),
                        current_value=var_data.get("current_value"),
                        description=var_data.get("description"),
                    )
                    self.variables[name] = var

            # Restored BEFORE the nodes: a Graph-node resolves its definition
            # from this table during wrapper.build(), to mirror the boundary
            # nodes' ports onto its own card.
            if "subgraphs" in data:
                from .subgraph import SubgraphDefinition

                for key, definition_data in data["subgraphs"].items():
                    try:
                        # Debounced like its host: a definition left on the
                        # default background timer can validate after the host
                        # has been flushed, reporting a load as a user edit.
                        definition = SubgraphDefinition(
                            key=key,
                            validation_delay_ms=self.validation_delay_ms,
                            validation_scheduler=self.validation_scheduler,
                        )
                        self.add_subgraph(definition)
                        definition.load_from_dict(definition_data)
                    except Exception as e:
                        report_failure(
                            e,
                            operation="Load graph",
                            message=f"Could not load subgraph '{key}'",
                            refusals_fail=True,
                            graph_id=self.graph_id,
                            subgraph=key,
                        )

            if "nodes" in data:
                from ..node.node_wrapper import NodeWrapper
                from ..node.previous_setup import DECLARED_KEY

                for node_id, wrapper_data in data["nodes"].items():
                    try:
                        wrapper = NodeWrapper(
                            registry_key=wrapper_data["registry_key"],
                            node_id=node_id,
                            graph=self,
                        )

                        node_data = wrapper_data.get("node_data", {})
                        # A node's own declaration comes before its class's entry.
                        declared = node_data.get(DECLARED_KEY) or self._loaded_declarations.get(
                            wrapper_data["registry_key"]
                        )
                        wrapper.build(node_data, declared=declared)

                        self.add_node_wrapper(wrapper)
                    except Exception as e:
                        report_failure(
                            e,
                            operation="Load graph",
                            message=f"Could not load node '{node_id}'",
                            refusals_fail=True,
                            graph_id=self.graph_id,
                            node_id=node_id,
                        )

            if "edges" in data:
                from ..edge.edge_wrapper import EdgeWrapper

                for edge_id, edge_data in data["edges"].items():
                    try:
                        edge_wrapper = EdgeWrapper(
                            graph=self,
                            source_node_id=edge_data["source_node_id"],
                            outlet_port_id=edge_data["outlet_port_id"],
                            sink_node_id=edge_data["sink_node_id"],
                            inlet_port_id=edge_data["inlet_port_id"],
                            propagation=Propagation(edge_data.get("propagation", Propagation.EAGER.value)),
                            style=edge_data.get("style"),
                        )

                        edge_wrapper.build()

                        chain = edge_data["chain_adapter_keys"]
                        edge_wrapper._check_chain_for_changes(chain)

                        self.add_edge_wrapper(edge_wrapper)
                    except Exception as e:
                        report_failure(
                            e,
                            operation="Load graph",
                            message=f"Could not load edge '{edge_id}'",
                            refusals_fail=True,
                            graph_id=self.graph_id,
                            edge_id=edge_id,
                        )

            for wrapper in self.node_wrappers.values():
                wrapper._housekeeping()

            from ..node.declaration_merge import report_merge
            from ..node.previous_setup import report_previous_setup

            for wrapper in self.node_wrappers.values():
                if wrapper.previous_setup is not None:
                    report_previous_setup(wrapper, operation="Load graph")
                elif wrapper.merged_changes:
                    report_merge(wrapper, operation="Load graph", changes=wrapper.merged_changes)

            self._apply_compatibility_warnings(data)

            return True

        except Exception as e:
            report_failure(
                e,
                operation="Load graph",
                message="Could not load the graph data",
                refusals_fail=True,
                graph_id=self.graph_id,
            )
            return False

    def _apply_compatibility_warnings(self, data: dict[str, Any]) -> None:
        """Record compatibility warnings for the nodes just loaded from ``data``.

        Checks each node's library version as saved in ``data``, not the live
        class, against that library's warning history. Per-node findings become
        ``NodeWarning`` records on node state, library-wide ones replace
        ``library_compatibility_findings``, and node data is never touched.
        With no library system configured it returns having cleared the findings.
        """
        from haywire.core.library.compatibility import (
            CompatibilityChecker,
            SavedNode,
        )
        from haywire.core.node.node_warning import NodeWarning

        self.library_compatibility_findings = []

        try:
            from haywire.core.di.config import get_library_system

            lib_registry = get_library_system().get_library_registry()
        except Exception as exc:  # a bare graph has no library system to check against
            logger.debug(f"Compatibility check skipped (no library system): {exc}")
            return

        def history_lookup(lib_id: str):
            lib = lib_registry._libraries.get(lib_id)
            if lib is None:
                return []
            try:
                return lib.compatibility_warnings()
            except Exception as exc:
                logger.warning(f"compatibility_warnings() failed for '{lib_id}': {exc}")
                return []

        requires = data.get("requires") or {}
        saved_nodes: list[SavedNode] = []
        for node_id, wrapper_data in data.get("nodes", {}).items():
            registry_key = wrapper_data.get("registry_key", "")
            # A registry key starts with the name of the library it comes from.
            library_name = registry_key.split(":", 1)[0]
            saved_nodes.append(
                SavedNode(
                    node_id=node_id,
                    registry_key=registry_key,
                    library_id=library_name,
                    saved_version=requires.get(library_name),
                )
            )

        checker = CompatibilityChecker(history_lookup)
        findings = checker.check(saved_nodes)

        for finding in findings:
            if finding.node_id is None:
                self.library_compatibility_findings.append(finding.message)
                continue
            wrapper = self.node_wrappers.get(finding.node_id)
            if wrapper is not None:
                wrapper.state.add_warning(
                    NodeWarning(
                        message=finding.message,
                        source_version=finding.source_version,
                        kind="compatibility",
                    )
                )

    def __str__(self) -> str:
        """Return a one-line summary naming the file stem, id, and element counts."""
        return (
            f"HaywireGraph(filestem='{self.filestem}', id={self.graph_id[:8]}, "
            f"nodes={len(self.node_wrappers)}, edges={len(self.edge_wrappers)}, "
            f"variables={len(self.variables)})"
        )

    def __repr__(self) -> str:
        """Return the same summary as ``__str__``."""
        return self.__str__()

    # =========================================================================
    # FILE I/O
    # =========================================================================

    def save_to_file(self, filepath: str, include_data: bool = True) -> bool:
        """Write the graph to ``filepath`` as JSON, restamping ``modified_at`` and ``filestem``.

        The JSON is written to a temporary file and renamed over the target, so
        a failure leaves any existing file untouched. A failed save also leaves
        ``modified_at`` and ``filestem`` as they were.

        Args:
            include_data: When ``False``, saves the structure without field values.

        Returns:
            ``True`` if the save succeeded, ``False`` if it raised.

        Example::

            graph.save_to_file("my_graph.json")
            graph.save_to_file("template.json", include_data=False)
        """
        import json
        import os
        from datetime import datetime
        from pathlib import Path

        previous_modified_at, previous_filestem = self.modified_at, self.filestem
        try:
            # Stamped before serializing, or the write persists the previous
            # save's values.
            self.modified_at = datetime.now().isoformat()
            self.filestem = Path(filepath).stem

            data = self.to_dict(include_data=include_data)

            # Serialized to a string first: if this fails, the file is untouched.
            json_str = json.dumps(data, indent=2, ensure_ascii=False)

            # Atomic write: fill a temp file, then rename it over the target.
            target = Path(filepath)
            tmp_path = target.with_suffix(".haywire.tmp")
            try:
                tmp_path.write_text(json_str, encoding="utf-8")
                os.replace(str(tmp_path), str(target))
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise

            logger.info(f"Successfully saved graph to {filepath}")
            return True

        except Exception as e:
            self.modified_at, self.filestem = previous_modified_at, previous_filestem
            report_failure(
                e,
                operation="Save graph",
                message=f"Could not save graph '{Path(filepath).name}'",
                refusals_fail=True,
                graph_id=self.graph_id,
                path=str(filepath),
            )
            return False

    def load_from_file(self, filepath: str) -> bool:
        """Load the graph from the JSON file at ``filepath``.

        On success ``filestem`` is stamped from the path, not read from the
        file's own copy.

        Returns:
            ``True`` if the load succeeded, ``False`` on a read, parse or load error.
        """
        import json
        from pathlib import Path

        try:
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            success = self.load_from_dict(data)

            if success:
                self.filestem = Path(filepath).stem
                logger.info(
                    f"Successfully loaded graph from {filepath}: "
                    f"{len(self.node_wrappers)} nodes, "
                    f"{len(self.edge_wrappers)} edges"
                )
            else:
                logger.error(f"Failed to load graph from {filepath}")

            return success

        except Exception as e:
            report_failure(
                e,
                operation="Load graph",
                message=f"Could not load graph '{Path(filepath).name}'",
                refusals_fail=True,
                graph_id=self.graph_id,
                path=str(filepath),
            )
            return False
