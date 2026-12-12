"""Event definitions for the enhanced graph canvas event system - CONSOLIDATED VERSION

This module provides:
- Class-based event definitions using dataclasses
- Type-safe event registration and serialization
- Single source of truth for all event types
- Automatic code generation support
- Consolidated drag, selection, and removal events
"""

from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass, field
from typing import Any, ClassVar

# Global registry for all event types (every registered class is a BaseGraphEvent
# subclass via the @graph_event decorator).
GRAPH_EVENT_REGISTRY: dict[str, type[BaseGraphEvent]] = {}


def graph_event(event_type: str, category: str = "user", description: str = ""):
    """Decorator to register event classes in the global registry"""

    def decorator(cls):
        cls.event_type = event_type
        cls.category = category
        cls.description = description
        GRAPH_EVENT_REGISTRY[event_type] = cls
        return cls

    return decorator


@dataclass
class GraphEventMetadata:
    source_session_id: str = "default"
    timestamp: float = field(default_factory=time.time)
    requires_broadcast: bool = True


@dataclass
class BaseGraphEvent:
    """Base class without default fields"""

    # Set by @graph_event decorator at class definition time
    event_type: ClassVar[str]
    category: ClassVar[str]
    description: ClassVar[str]

    def to_dict(self, metadata: GraphEventMetadata | None = None) -> dict[str, Any]:
        if metadata is None:
            metadata = GraphEventMetadata()

        event_data = {}
        for datafield in dataclasses.fields(self):
            event_data[datafield.name] = getattr(self, datafield.name)

        return {
            "event_type": self.event_type,
            "source_session_id": metadata.source_session_id,
            "timestamp": metadata.timestamp,
            "data": event_data,
            "requires_broadcast": metadata.requires_broadcast,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]):
        """Create event instance from wire format"""
        event_data = data.get("data", {})
        # Only pass the actual event fields, not metadata
        return cls(**event_data)

    def get_metadata_from_dict(self, data: dict[str, Any]) -> GraphEventMetadata:
        """Extract metadata from wire format"""
        return GraphEventMetadata(
            source_session_id=data.get("source_session_id", "default"),
            timestamp=data.get("timestamp", time.time()),
            requires_broadcast=data.get("requires_broadcast", True),
        )


# =============================================================================
# CONSOLIDATED USER INTERACTION EVENTS (Vue → Python)
# =============================================================================


@graph_event("userDragStart", category="user", description="User started dragging nodes")
@dataclass
class UserDragStartEvent(BaseGraphEvent):
    nodes: list[str]  # List of node IDs being dragged


@graph_event("userDragUpdate", category="user", description="Drag ended: final snapped node positions")
@dataclass
class UserDragUpdateEvent(BaseGraphEvent):
    positions: dict[str, dict[str, float]]  # {nodeId: {x, y}} absolute snapped positions


@graph_event("userDragEnd", category="user", description="User finished dragging nodes")
@dataclass
class UserDragEndEvent(BaseGraphEvent):
    nodes: list[str]  # List of node IDs that were dragged


@graph_event(
    "userResizeEnd",
    category="user",
    description="User finished resizing a node via the gadget",
)
@dataclass
class UserResizeEndEvent(BaseGraphEvent):
    nodeId: str
    width: float
    height: float
    size_adapt: str
    # Present only for top/left/relevant-corner drags that also moved the origin
    # (resize + move composition, opposite edge pinned). None = size-only commit.
    posX: float | None = None
    posY: float | None = None


@graph_event(
    "nodesMeasured",
    category="user",
    description="One frame's worth of host-slot measurements (auto-axis write-back, rAF-batched)",
)
@dataclass
class NodesMeasuredEvent(BaseGraphEvent):
    # One entry per node measured during the frame: {nodeId, width, height}.
    # Batched because a large graph fires every node's ResizeObserver in the
    # same layout pass — one message per node made 200+ node graphs unusable.
    # Only the AUTO axes are reported; a manual axis is owned by the user and
    # is omitted (None) so measurement never overwrites it.
    measurements: list[dict[str, Any]]


@graph_event("nodeCreateRequest", category="user", description="Request to create node from context menu")
@dataclass
class NodeCreateRequestEvent(BaseGraphEvent):
    registryKey: str
    position: dict[str, float]  # {x: float, y: float}
    # Set when the canvas context menu was opened mid-drag from a pin.
    # The visual-layer handler uses it to auto-wire the new node to a
    # compatible port. Carries pin_id, node_id, pin_dir, wire, data_type, and
    # "type", the chain of registry keys the pin's values travel as.
    pending_connection: dict[str, Any] | None = None


@graph_event(
    "splitEdgeWithReroute",
    category="user",
    description="Split a data edge and insert a reroute node from the edge context menu",
)
@dataclass
class SplitEdgeWithRerouteEvent(BaseGraphEvent):
    edge_id: str
    position: dict[str, float]  # {x: float, y: float} — where to place the reroute node


@graph_event(
    "dissolveReroute",
    category="user",
    description="Dissolve a reroute node and bridge its connections",
)
@dataclass
class DissolveRerouteEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "addToStage",
    category="user",
    description="Put the selected nodes on the stage",
)
@dataclass
class AddToStageEvent(BaseGraphEvent):
    node_ids: list[str]


@graph_event(
    "removeFromStage",
    category="user",
    description="Take the selected nodes off the stage",
)
@dataclass
class RemoveFromStageEvent(BaseGraphEvent):
    node_ids: list[str]


@graph_event(
    "restackNodes",
    category="user",
    description="Change the stacking order of the selected nodes",
)
@dataclass
class RestackEvent(BaseGraphEvent):
    node_ids: list[str]
    how: str
    """A ``Restack`` value: ``"front"``, ``"back"``, ``"forward"`` or ``"backward"``."""


@graph_event(
    "arrangeNodes",
    category="user",
    description="Lay out the flow of nodes, a node's downstream or upstream nodes, or the whole graph",
)
@dataclass
class ArrangeNodesEvent(BaseGraphEvent):
    node_ids: list[str]
    """The start nodes; one keeps its position, several arrange every flow they touch. Empty
    for ``"all"``."""
    scope: str
    """An ``ArrangeScope`` value: ``"flow"``, ``"downstream"``, ``"upstream"`` or ``"all"``."""


@graph_event(
    "selectConnected",
    category="user",
    description="Select the nodes downstream or upstream of a node",
)
@dataclass
class SelectConnectedEvent(BaseGraphEvent):
    node_id: str
    """The start node; it is not selected itself."""
    scope: str
    """An ``ArrangeScope`` value: ``"downstream"`` or ``"upstream"``."""


@graph_event(
    "rotateNodes",
    category="user",
    description="Turn the layout of the selected nodes a quarter turn",
)
@dataclass
class RotateNodesEvent(BaseGraphEvent):
    node_ids: list[str]
    clockwise: bool


@graph_event(
    "trimCanvas",
    category="user",
    description="Centre every node on a canvas trimmed to them, then fit the view",
)
@dataclass
class TrimCanvasEvent(BaseGraphEvent):
    pass


@graph_event(
    "collapseToGroup",
    category="user",
    description="Collapse the selected nodes into a Group",
)
@dataclass
class CollapseToGroupEvent(BaseGraphEvent):
    node_ids: list[str]


@graph_event(
    "expandGroup",
    category="user",
    description="Expand a Group back into the graph around it",
)
@dataclass
class ExpandGroupEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "enterGroup",
    category="user",
    description="Enter a Graph-node: a Group or a macro placement",
)
@dataclass
class EnterGroupEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "showNodeDocs",
    category="user",
    description="Show the documentation of a node's component (its title's info icon)",
)
@dataclass
class ShowNodeDocsEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "promoteToMacro",
    category="user",
    description="Turn a Group into a macro: its own file, placeable in any graph",
)
@dataclass
class PromoteToMacroEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "openNewNodeWizard",
    category="user",
    description="Open the New Node wizard: write a new node class into a library",
)
@dataclass
class OpenNewNodeWizardEvent(BaseGraphEvent):
    # Where Place puts the new node: the canvas right-click point. None when
    # the wizard opens on a selected node, which Place puts the node beside.
    position: dict[str, float] | None = None
    # The node whose class is cloned. None opens the wizard at its Source step.
    node_id: str | None = None


@graph_event(
    "detachFromMacro",
    category="user",
    description="Turn one macro placement into a Group that no longer tracks the template",
)
@dataclass
class DetachFromMacroEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "revertToMacro",
    category="user",
    description="Swap a modified instance for a placement of the macro it was copied from",
)
@dataclass
class RevertToMacroEvent(BaseGraphEvent):
    node_id: str


@graph_event(
    "forgetMacroOrigin",
    category="user",
    description="Turn a modified instance into a plain Group that no longer records its macro",
)
@dataclass
class ForgetMacroOriginEvent(BaseGraphEvent):
    node_id: str


@graph_event("edgeCreated", category="user", description="New connection created")
@dataclass
class EdgeCreatedEvent(BaseGraphEvent):
    sourceNodeId: str
    outletPinId: str
    sinkNodeId: str
    inletPinId: str


@graph_event("edgeClicked", category="user", description="Connection clicked")
@dataclass
class EdgeClickedEvent(BaseGraphEvent):
    edge_id: str


@graph_event(
    "edgeReconnectStarted",
    category="user",
    description="A reconnect drag started from the anchor pin; the edge may now be removed",
)
@dataclass
class EdgeReconnectStartedEvent(BaseGraphEvent):
    """Sent once the canvas found the anchor pin of a ``SyncEdgeReconnectEvent`` and began the drag.

    The server removes the edge only on this event, so an edge whose anchor pin is not in the
    DOM (a culled node, a ghost end) is never lost.
    """

    edge_id: str


@graph_event(
    "canvasMounted",
    category="user",
    description="The canvas component finished mounting and holds no edges yet",
)
@dataclass
class CanvasMountedEvent(BaseGraphEvent):
    """Sent once per mount of the Vue component, including every RE-mount.

    A tab panel that is not the active one is not rendered at all, so a canvas
    inside one does not exist and every message addressed to it is dropped.
    The component that appears on first activation — or after its panel is
    re-keyed — is therefore brand new and holds none of the edges the server
    has already sent. This is what tells the server to send them again.
    """


@graph_event("elementRedraw", category="user", description="redraw selected element")
@dataclass
class ElementRedrawEvent(BaseGraphEvent):
    nodes: list[str]
    edges: list[str]


@graph_event("elementReset", category="user", description="reset selected element")
@dataclass
class ElementResetEvent(BaseGraphEvent):
    nodes: list[str]
    edges: list[str]


@graph_event("elementRevalidate", category="user", description="revalidate selected element")
@dataclass
class ElementRevalidateEvent(BaseGraphEvent):
    nodes: list[str]
    edges: list[str]


@graph_event("selectionChanged", category="user", description="Selection state changed")
@dataclass
class SelectionChangedEvent(BaseGraphEvent):
    selectedNodes: list[str]
    selectedEdges: list[str]
    # The single active (primary) element, by kind. At most one is non-empty;
    # both empty means the selection has no primary (bulk/programmatic change).
    # Defaults keep existing positional call sites working.
    activeNodeId: str = ""
    activeEdgeId: str = ""


@graph_event(
    "selectionBounds", category="user", description="Selection screen bounding box (toolbar anchor)"
)
@dataclass
class SelectionBoundsEvent(BaseGraphEvent):
    # Screen-space rectangle of the current selection's bounding box, in CSS px
    # relative to the viewport. Emitted on selection change and on pan/zoom/drag
    # END (never at frame rate). Python anchors the floating toolbar to this.
    left: float
    top: float
    right: float
    bottom: float


@graph_event(
    "selectionBoundsHide", category="user", description="Hide the floating toolbar (gesture in progress)"
)
@dataclass
class SelectionBoundsHideEvent(BaseGraphEvent):
    # Emitted on pan/zoom/drag START. Python hides the toolbar until the next
    # selectionBounds arrives at gesture end (Miro hide-during-gesture rule).
    pass


@graph_event("toolbarAction", category="system", description="Floating-toolbar button clicked")
@dataclass
class ToolbarActionEvent(BaseGraphEvent):
    # Currently unused by the curated face (panels call provider verbs directly),
    # reserved for any future Vue-side toolbar affordance.
    actionId: str


@graph_event("userRemove", category="user", description="User wants to remove elements")
@dataclass
class UserRemoveEvent(BaseGraphEvent):
    nodes: list[str]
    edges: list[str]


@graph_event("userCopySelected", category="user", description="Copy selected elements to clipboard")
@dataclass
class UserCopySelectedEvent(BaseGraphEvent):
    selectedNodes: list[str]
    selectedEdges: list[str]


@graph_event("contextMenuCanvas", category="user", description="Canvas context menu triggered")
@dataclass
class ContextMenuCanvasEvent(BaseGraphEvent):
    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    # Non-empty when right-clicked while a connection drag was in progress.
    pendingPinId: str = ""
    pendingNodeId: str = ""
    pendingPinDir: str = ""  # 'inlet' | 'outlet' | 'swinglet' | ''
    pendingWire: str = ""  # the dragged pin's wire key ('*' for a bare ADD slot) or ''
    pendingDataType: str = ""  # data-type registry key or ''


@graph_event("nodeSearchCanvas", category="user", description="Node search requested on the canvas")
@dataclass
class NodeSearchCanvasEvent(BaseGraphEvent):
    """The canvas's answer to ``SyncRequestNodeSearchEvent``: where the search opens.

    The position is the pointer's when it is inside the canvas viewport, else the
    viewport's centre. The pending fields are those of ``ContextMenuCanvasEvent``.
    """

    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    # Non-empty when requested while a connection drag was in progress; the drag is paused.
    pendingPinId: str = ""
    pendingNodeId: str = ""
    pendingPinDir: str = ""  # 'inlet' | 'outlet' | 'swinglet' | ''
    pendingWire: str = ""  # the dragged pin's wire key ('*' for a bare ADD slot) or ''
    pendingDataType: str = ""  # data-type registry key or ''


@graph_event("contextMenuEdge", category="user", description="Connection context menu triggered")
@dataclass
class ContextMenuEdgeEvent(BaseGraphEvent):
    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    edge_id: str
    # True if the right-click was closer to the inlet (sink) end of the edge.
    atSinkEnd: bool = False


@graph_event(
    "contextMenuSelected", category="user", description="Context menu triggered on selected elements"
)
@dataclass
class ContextMenuSelectedEvent(BaseGraphEvent):
    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    selectedNodes: list[str]
    selectedEdges: list[str]


@graph_event(
    "contextMenuSurface",
    category="user",
    description="Context menu on an element carrying data-hw-menu-surface-id",
)
@dataclass
class ContextMenuSurfaceEvent(BaseGraphEvent):
    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    nodeId: str
    surfaceId: str


@graph_event(
    "contextMenuPort",
    category="user",
    description="Context menu on a pin, detected structurally from data-pin-id",
)
@dataclass
class ContextMenuPortEvent(BaseGraphEvent):
    screenX: float
    screenY: float
    canvasX: float
    canvasY: float
    nodeId: str
    portId: str


@graph_event("userPasteClipboard", category="user", description="Paste clipboard contents")
@dataclass
class UserPasteClipboardEvent(BaseGraphEvent):
    canvasX: float
    canvasY: float
    # OS-clipboard text read in the Vue layer (avoids a NiceGUI async trap on
    # the synchronous Python dispatcher). Empty when the in-process mirror
    # should be used instead.
    clipboardText: str = ""


# =============================================================================
# SYNC EVENTS (Python → Vue)
# =============================================================================


@graph_event("syncNodeAddition", category="sync", description="Sync node addition to UI")
@dataclass
class SyncNodeAdditionEvent(BaseGraphEvent):
    nodeId: str
    position: dict[str, float]


@graph_event("syncNodeRemoval", category="sync", description="Sync node removal from UI")
@dataclass
class SyncNodeRemovalEvent(BaseGraphEvent):
    nodeId: str


@graph_event("syncNodePosition", category="sync", description="Sync node position to UI")
@dataclass
class SyncNodePositionEvent(BaseGraphEvent):
    nodeId: str
    position: dict[str, float]


@graph_event(
    "syncEdgeAddition",
    category="sync",
    description="Sync connection addition/update to UI with visual properties",
)
@dataclass
class SyncEdgeAdditionEvent(BaseGraphEvent):
    """Sync edge to UI - handles both creation and updates.

    Visual properties:
    - strokeColor: 'auto' uses gradient, otherwise solid color
    - arrowAt: The end a computed edge's arrow head sits at (inlet, outlet, none)
    - strokeDasharray: Dash pattern ('' for solid)
    - opacity: Transparency (0.0-1.0)
    - isValid: Connection validity state
    - hasWarning: Warning indicator
    - style: A styled edge's declared width and heads (width, arrowStart, arrowEnd,
      arrowStartSize, arrowEndSize)
    """

    edge_id: str
    sourceNodeId: str
    outletPinId: str
    sinkNodeId: str
    inletPinId: str
    outletPinFallback: str
    inletPinFallback: str
    isValid: bool = True
    hasWarning: bool = False
    strokeColor: str = "auto"  # 'auto' = use gradient, else solid color
    arrowAt: str = "inlet"  # ArrowAt value: where a computed head sits
    strokeDasharray: str = ""
    opacity: float = 1.0
    style: dict[str, Any] = field(default_factory=dict)  # declared width and heads


@graph_event("syncEdgeRemoval", category="sync", description="Sync connection removal from UI")
@dataclass
class SyncEdgeRemovalEvent(BaseGraphEvent):
    edge_id: str


@graph_event("syncSelections", category="sync", description="Sync selection state to UI")
@dataclass
class SyncSelectionsEvent(BaseGraphEvent):
    nodes: list[str]
    edges: list[str]
    # Single active element to reconcile in the canvas: {"kind": "node"|"edge"|"", "id": str}.
    # {"kind": "", "id": ""} means "no primary" (clears any active highlight).
    active: dict[str, str] = field(default_factory=lambda: {"kind": "", "id": ""})


@graph_event("syncCanvasClear", category="sync", description="Clear entire canvas")
@dataclass
class SyncCanvasClearEvent(BaseGraphEvent):
    pass


@graph_event("syncAllEdges", category="sync", description="Sync all connections to UI")
@dataclass
class SyncAllEdgesEvent(BaseGraphEvent):
    edges: list[dict[str, Any]]


@graph_event(
    "syncNodeRedraw",
    category="sync",
    description="Node DOM was rebuilt — re-attach observer and redraw edges",
)
@dataclass
class SyncNodeRedrawEvent(BaseGraphEvent):
    nodeId: str


@graph_event("syncNodeSize", category="sync", description="Sync node size to UI")
@dataclass
class SyncNodeSizeEvent(BaseGraphEvent):
    """Write a node's model size onto its card in the browser.

    ``size_adapt`` is one of ``auto``, ``manual``, ``manual_width`` or
    ``manual_height``; ``width`` and ``height`` are in canvas px and apply
    only to a manual axis.
    """

    nodeId: str
    size_adapt: str
    width: float
    height: float


@graph_event("syncEdgesUpdate", category="sync", description="Update connections for node")
@dataclass
class SyncEdgesUpdateEvent(BaseGraphEvent):
    nodeId: str


@graph_event(
    "syncEdgeReconnect",
    category="sync",
    description="Start a new connection drag from the anchor pin, removing the edge once it starts",
)
@dataclass
class SyncEdgeReconnectEvent(BaseGraphEvent):
    edge_id: str
    anchorNodeId: str
    anchorPinId: str
    anchorEnd: str  # 'outlet' | 'inlet': the anchor's end of the edge, which the new edge keeps


@graph_event(
    "syncEdgeConnectResume",
    category="sync",
    description="Resume a paused pending connection drag (context menu dismissed without action)",
)
@dataclass
class SyncEdgeConnectResumeEvent(BaseGraphEvent):
    pass


@graph_event(
    "syncEdgeConnectCancel",
    category="sync",
    description="Cancel an in-progress connection drag (e.g. after auto-wire committed the edge)",
)
@dataclass
class SyncEdgeConnectCancelEvent(BaseGraphEvent):
    pass


@graph_event(
    "syncRequestClipboardPaste",
    category="sync",
    description="Ask Vue to read the OS clipboard and emit a paste",
)
@dataclass
class SyncRequestClipboardPasteEvent(BaseGraphEvent):
    canvasX: float
    canvasY: float


@graph_event(
    "syncRequestNodeSearch",
    category="sync",
    description="Ask Vue where the node search opens; it answers with nodeSearchCanvas",
)
@dataclass
class SyncRequestNodeSearchEvent(BaseGraphEvent):
    pass
