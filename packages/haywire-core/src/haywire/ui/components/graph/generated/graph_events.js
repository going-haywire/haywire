// Auto-generated from Python event definitions
// DO NOT EDIT MANUALLY - Run `python ./scripts/generate_vue_events.py` to update

// Event type constants - Make available globally
window.GraphEvents = {
  UserInteractions: {
    USER_DRAG_START: 'userDragStart', // User started dragging nodes
    USER_DRAG_UPDATE: 'userDragUpdate', // Drag ended: final snapped node positions
    USER_DRAG_END: 'userDragEnd', // User finished dragging nodes
    USER_RESIZE_END: 'userResizeEnd', // User finished resizing a node via the gadget
    NODES_MEASURED: 'nodesMeasured', // One frame's worth of host-slot measurements (auto-axis write-back, rAF-batched)
    NODE_CREATE_REQUEST: 'nodeCreateRequest', // Request to create node from context menu
    SPLIT_EDGE_WITH_REROUTE: 'splitEdgeWithReroute', // Split a data edge and insert a reroute node from the edge context menu
    DISSOLVE_REROUTE: 'dissolveReroute', // Dissolve a reroute node and bridge its connections
    ADD_TO_STAGE: 'addToStage', // Put the selected nodes on the stage
    REMOVE_FROM_STAGE: 'removeFromStage', // Take the selected nodes off the stage
    RESTACK_NODES: 'restackNodes', // Change the stacking order of the selected nodes
    ARRANGE_NODES: 'arrangeNodes', // Lay out the flow of nodes, a node's downstream or upstream nodes, or the whole graph
    SELECT_CONNECTED: 'selectConnected', // Select the nodes downstream or upstream of a node
    ROTATE_NODES: 'rotateNodes', // Turn the layout of the selected nodes a quarter turn
    TRIM_CANVAS: 'trimCanvas', // Centre every node on a canvas trimmed to them, then fit the view
    COLLAPSE_TO_GROUP: 'collapseToGroup', // Collapse the selected nodes into a Group
    EXPAND_GROUP: 'expandGroup', // Expand a Group back into the graph around it
    ENTER_GROUP: 'enterGroup', // Enter a Graph-node: a Group or a macro placement
    SHOW_NODE_DOCS: 'showNodeDocs', // Show the documentation of a node's component (its title's info icon)
    PROMOTE_TO_MACRO: 'promoteToMacro', // Turn a Group into a macro: its own file, placeable in any graph
    OPEN_NEW_NODE_WIZARD: 'openNewNodeWizard', // Open the New Node wizard: write a new node class into a library
    DETACH_FROM_MACRO: 'detachFromMacro', // Turn one macro placement into a Group that no longer tracks the template
    REVERT_TO_MACRO: 'revertToMacro', // Swap a modified instance for a placement of the macro it was copied from
    FORGET_MACRO_ORIGIN: 'forgetMacroOrigin', // Turn a modified instance into a plain Group that no longer records its macro
    EDGE_CREATED: 'edgeCreated', // New connection created
    EDGE_CLICKED: 'edgeClicked', // Connection clicked
    EDGE_RECONNECT_STARTED: 'edgeReconnectStarted', // A reconnect drag started from the anchor pin; the edge may now be removed
    CANVAS_MOUNTED: 'canvasMounted', // The canvas component finished mounting and holds no edges yet
    ELEMENT_REDRAW: 'elementRedraw', // redraw selected element
    ELEMENT_RESET: 'elementReset', // reset selected element
    ELEMENT_REVALIDATE: 'elementRevalidate', // revalidate selected element
    SELECTION_CHANGED: 'selectionChanged', // Selection state changed
    SELECTION_BOUNDS: 'selectionBounds', // Selection screen bounding box (toolbar anchor)
    SELECTION_BOUNDS_HIDE: 'selectionBoundsHide', // Hide the floating toolbar (gesture in progress)
    USER_REMOVE: 'userRemove', // User wants to remove elements
    USER_COPY_SELECTED: 'userCopySelected', // Copy selected elements to clipboard
    CONTEXT_MENU_CANVAS: 'contextMenuCanvas', // Canvas context menu triggered
    NODE_SEARCH_CANVAS: 'nodeSearchCanvas', // Node search requested on the canvas
    CONTEXT_MENU_EDGE: 'contextMenuEdge', // Connection context menu triggered
    CONTEXT_MENU_SELECTED: 'contextMenuSelected', // Context menu triggered on selected elements
    CONTEXT_MENU_SURFACE: 'contextMenuSurface', // Context menu on an element carrying data-hw-menu-surface-id
    CONTEXT_MENU_PORT: 'contextMenuPort', // Context menu on a pin, detected structurally from data-pin-id
    USER_PASTE_CLIPBOARD: 'userPasteClipboard', // Paste clipboard contents
  },
  
  SyncCommands: {
    TOOLBAR_ACTION: 'toolbarAction', // Floating-toolbar button clicked
    SYNC_NODE_ADDITION: 'syncNodeAddition', // Sync node addition to UI
    SYNC_NODE_REMOVAL: 'syncNodeRemoval', // Sync node removal from UI
    SYNC_NODE_POSITION: 'syncNodePosition', // Sync node position to UI
    SYNC_EDGE_ADDITION: 'syncEdgeAddition', // Sync connection addition/update to UI with visual properties
    SYNC_EDGE_REMOVAL: 'syncEdgeRemoval', // Sync connection removal from UI
    SYNC_SELECTIONS: 'syncSelections', // Sync selection state to UI
    SYNC_CANVAS_CLEAR: 'syncCanvasClear', // Clear entire canvas
    SYNC_ALL_EDGES: 'syncAllEdges', // Sync all connections to UI
    SYNC_NODE_REDRAW: 'syncNodeRedraw', // Node DOM was rebuilt — re-attach observer and redraw edges
    SYNC_NODE_SIZE: 'syncNodeSize', // Sync node size to UI
    SYNC_EDGES_UPDATE: 'syncEdgesUpdate', // Update connections for node
    SYNC_EDGE_RECONNECT: 'syncEdgeReconnect', // Start a new connection drag from the anchor pin, removing the edge once it starts
    SYNC_EDGE_CONNECT_RESUME: 'syncEdgeConnectResume', // Resume a paused pending connection drag (context menu dismissed without action)
    SYNC_EDGE_CONNECT_CANCEL: 'syncEdgeConnectCancel', // Cancel an in-progress connection drag (e.g. after auto-wire committed the edge)
    SYNC_REQUEST_CLIPBOARD_PASTE: 'syncRequestClipboardPaste', // Ask Vue to read the OS clipboard and emit a paste
    SYNC_REQUEST_NODE_SEARCH: 'syncRequestNodeSearch', // Ask Vue where the node search opens; it answers with nodeSearchCanvas
  }
};

// Event creators - Make available globally
window.EventCreators = {
  createUserDragStart(nodes, sessionId = 'default') {
    return {
      event_type: 'userDragStart',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes },
      requires_broadcast: true
    };
  },

  createUserDragUpdate(positions, sessionId = 'default') {
    return {
      event_type: 'userDragUpdate',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { positions },
      requires_broadcast: true
    };
  },

  createUserDragEnd(nodes, sessionId = 'default') {
    return {
      event_type: 'userDragEnd',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes },
      requires_broadcast: true
    };
  },

  createUserResizeEnd(nodeId, width, height, size_adapt, posX, posY, sessionId = 'default') {
    return {
      event_type: 'userResizeEnd',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodeId, width, height, size_adapt, posX, posY },
      requires_broadcast: true
    };
  },

  createNodesMeasured(measurements, sessionId = 'default') {
    return {
      event_type: 'nodesMeasured',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { measurements },
      requires_broadcast: true
    };
  },

  createNodeCreateRequest(registryKey, position, pending_connection, sessionId = 'default') {
    return {
      event_type: 'nodeCreateRequest',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { registryKey, position, pending_connection },
      requires_broadcast: true
    };
  },

  createSplitEdgeWithReroute(edge_id, position, sessionId = 'default') {
    return {
      event_type: 'splitEdgeWithReroute',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { edge_id, position },
      requires_broadcast: true
    };
  },

  createDissolveReroute(node_id, sessionId = 'default') {
    return {
      event_type: 'dissolveReroute',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createAddToStage(node_ids, sessionId = 'default') {
    return {
      event_type: 'addToStage',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids },
      requires_broadcast: true
    };
  },

  createRemoveFromStage(node_ids, sessionId = 'default') {
    return {
      event_type: 'removeFromStage',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids },
      requires_broadcast: true
    };
  },

  createRestack(node_ids, how, sessionId = 'default') {
    return {
      event_type: 'restackNodes',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids, how },
      requires_broadcast: true
    };
  },

  createArrangeNodes(node_ids, scope, sessionId = 'default') {
    return {
      event_type: 'arrangeNodes',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids, scope },
      requires_broadcast: true
    };
  },

  createSelectConnected(node_id, scope, sessionId = 'default') {
    return {
      event_type: 'selectConnected',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id, scope },
      requires_broadcast: true
    };
  },

  createRotateNodes(node_ids, clockwise, sessionId = 'default') {
    return {
      event_type: 'rotateNodes',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids, clockwise },
      requires_broadcast: true
    };
  },

  createTrimCanvas(sessionId = 'default') {
    return {
      event_type: 'trimCanvas',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: {  },
      requires_broadcast: true
    };
  },

  createCollapseToGroup(node_ids, sessionId = 'default') {
    return {
      event_type: 'collapseToGroup',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_ids },
      requires_broadcast: true
    };
  },

  createExpandGroup(node_id, sessionId = 'default') {
    return {
      event_type: 'expandGroup',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createEnterGroup(node_id, sessionId = 'default') {
    return {
      event_type: 'enterGroup',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createShowNodeDocs(node_id, sessionId = 'default') {
    return {
      event_type: 'showNodeDocs',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createPromoteToMacro(node_id, sessionId = 'default') {
    return {
      event_type: 'promoteToMacro',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createOpenNewNodeWizard(position, node_id, sessionId = 'default') {
    return {
      event_type: 'openNewNodeWizard',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { position, node_id },
      requires_broadcast: true
    };
  },

  createDetachFromMacro(node_id, sessionId = 'default') {
    return {
      event_type: 'detachFromMacro',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createRevertToMacro(node_id, sessionId = 'default') {
    return {
      event_type: 'revertToMacro',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createForgetMacroOrigin(node_id, sessionId = 'default') {
    return {
      event_type: 'forgetMacroOrigin',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { node_id },
      requires_broadcast: true
    };
  },

  createEdgeCreated(sourceNodeId, outletPinId, sinkNodeId, inletPinId, sessionId = 'default') {
    return {
      event_type: 'edgeCreated',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { sourceNodeId, outletPinId, sinkNodeId, inletPinId },
      requires_broadcast: true
    };
  },

  createEdgeClicked(edge_id, sessionId = 'default') {
    return {
      event_type: 'edgeClicked',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { edge_id },
      requires_broadcast: true
    };
  },

  createEdgeReconnectStarted(edge_id, sessionId = 'default') {
    return {
      event_type: 'edgeReconnectStarted',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { edge_id },
      requires_broadcast: true
    };
  },

  createCanvasMounted(sessionId = 'default') {
    return {
      event_type: 'canvasMounted',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: {  },
      requires_broadcast: true
    };
  },

  createElementRedraw(nodes, edges, sessionId = 'default') {
    return {
      event_type: 'elementRedraw',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes, edges },
      requires_broadcast: true
    };
  },

  createElementReset(nodes, edges, sessionId = 'default') {
    return {
      event_type: 'elementReset',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes, edges },
      requires_broadcast: true
    };
  },

  createElementRevalidate(nodes, edges, sessionId = 'default') {
    return {
      event_type: 'elementRevalidate',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes, edges },
      requires_broadcast: true
    };
  },

  createSelectionChanged(selectedNodes, selectedEdges, activeNodeId, activeEdgeId, sessionId = 'default') {
    return {
      event_type: 'selectionChanged',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { selectedNodes, selectedEdges, activeNodeId, activeEdgeId },
      requires_broadcast: true
    };
  },

  createSelectionBounds(left, top, right, bottom, sessionId = 'default') {
    return {
      event_type: 'selectionBounds',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { left, top, right, bottom },
      requires_broadcast: true
    };
  },

  createSelectionBoundsHide(sessionId = 'default') {
    return {
      event_type: 'selectionBoundsHide',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: {  },
      requires_broadcast: true
    };
  },

  createUserRemove(nodes, edges, sessionId = 'default') {
    return {
      event_type: 'userRemove',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { nodes, edges },
      requires_broadcast: true
    };
  },

  createUserCopySelected(selectedNodes, selectedEdges, sessionId = 'default') {
    return {
      event_type: 'userCopySelected',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { selectedNodes, selectedEdges },
      requires_broadcast: true
    };
  },

  createContextMenuCanvas(screenX, screenY, canvasX, canvasY, pendingPinId, pendingNodeId, pendingPinDir, pendingWire, pendingDataType, sessionId = 'default') {
    return {
      event_type: 'contextMenuCanvas',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, pendingPinId, pendingNodeId, pendingPinDir, pendingWire, pendingDataType },
      requires_broadcast: true
    };
  },

  createNodeSearchCanvas(screenX, screenY, canvasX, canvasY, pendingPinId, pendingNodeId, pendingPinDir, pendingWire, pendingDataType, sessionId = 'default') {
    return {
      event_type: 'nodeSearchCanvas',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, pendingPinId, pendingNodeId, pendingPinDir, pendingWire, pendingDataType },
      requires_broadcast: true
    };
  },

  createContextMenuEdge(screenX, screenY, canvasX, canvasY, edge_id, atSinkEnd, sessionId = 'default') {
    return {
      event_type: 'contextMenuEdge',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, edge_id, atSinkEnd },
      requires_broadcast: true
    };
  },

  createContextMenuSelected(screenX, screenY, canvasX, canvasY, selectedNodes, selectedEdges, sessionId = 'default') {
    return {
      event_type: 'contextMenuSelected',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, selectedNodes, selectedEdges },
      requires_broadcast: true
    };
  },

  createContextMenuSurface(screenX, screenY, canvasX, canvasY, nodeId, surfaceId, sessionId = 'default') {
    return {
      event_type: 'contextMenuSurface',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, nodeId, surfaceId },
      requires_broadcast: true
    };
  },

  createContextMenuPort(screenX, screenY, canvasX, canvasY, nodeId, portId, sessionId = 'default') {
    return {
      event_type: 'contextMenuPort',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { screenX, screenY, canvasX, canvasY, nodeId, portId },
      requires_broadcast: true
    };
  },

  createUserPasteClipboard(canvasX, canvasY, clipboardText, sessionId = 'default') {
    return {
      event_type: 'userPasteClipboard',
      source_session_id: sessionId,
      timestamp: Date.now(),
      data: { canvasX, canvasY, clipboardText },
      requires_broadcast: true
    };
  }
};

// Event validators - Make available globally  
window.EventValidators = {
  validateUserDragStart(data) {
    const requiredFields = ["nodes"];
    return requiredFields.every(field => field in data);
  },

  validateUserDragUpdate(data) {
    const requiredFields = ["positions"];
    return requiredFields.every(field => field in data);
  },

  validateUserDragEnd(data) {
    const requiredFields = ["nodes"];
    return requiredFields.every(field => field in data);
  },

  validateUserResizeEnd(data) {
    const requiredFields = ["nodeId", "width", "height", "size_adapt", "posX", "posY"];
    return requiredFields.every(field => field in data);
  },

  validateNodesMeasured(data) {
    const requiredFields = ["measurements"];
    return requiredFields.every(field => field in data);
  },

  validateNodeCreateRequest(data) {
    const requiredFields = ["registryKey", "position", "pending_connection"];
    return requiredFields.every(field => field in data);
  },

  validateSplitEdgeWithReroute(data) {
    const requiredFields = ["edge_id", "position"];
    return requiredFields.every(field => field in data);
  },

  validateDissolveReroute(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateAddToStage(data) {
    const requiredFields = ["node_ids"];
    return requiredFields.every(field => field in data);
  },

  validateRemoveFromStage(data) {
    const requiredFields = ["node_ids"];
    return requiredFields.every(field => field in data);
  },

  validateRestack(data) {
    const requiredFields = ["node_ids", "how"];
    return requiredFields.every(field => field in data);
  },

  validateArrangeNodes(data) {
    const requiredFields = ["node_ids", "scope"];
    return requiredFields.every(field => field in data);
  },

  validateSelectConnected(data) {
    const requiredFields = ["node_id", "scope"];
    return requiredFields.every(field => field in data);
  },

  validateRotateNodes(data) {
    const requiredFields = ["node_ids", "clockwise"];
    return requiredFields.every(field => field in data);
  },

  validateTrimCanvas(data) {
    const requiredFields = [];
    return requiredFields.every(field => field in data);
  },

  validateCollapseToGroup(data) {
    const requiredFields = ["node_ids"];
    return requiredFields.every(field => field in data);
  },

  validateExpandGroup(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateEnterGroup(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateShowNodeDocs(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validatePromoteToMacro(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateOpenNewNodeWizard(data) {
    const requiredFields = ["position", "node_id"];
    return requiredFields.every(field => field in data);
  },

  validateDetachFromMacro(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateRevertToMacro(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateForgetMacroOrigin(data) {
    const requiredFields = ["node_id"];
    return requiredFields.every(field => field in data);
  },

  validateEdgeCreated(data) {
    const requiredFields = ["sourceNodeId", "outletPinId", "sinkNodeId", "inletPinId"];
    return requiredFields.every(field => field in data);
  },

  validateEdgeClicked(data) {
    const requiredFields = ["edge_id"];
    return requiredFields.every(field => field in data);
  },

  validateEdgeReconnectStarted(data) {
    const requiredFields = ["edge_id"];
    return requiredFields.every(field => field in data);
  },

  validateCanvasMounted(data) {
    const requiredFields = [];
    return requiredFields.every(field => field in data);
  },

  validateElementRedraw(data) {
    const requiredFields = ["nodes", "edges"];
    return requiredFields.every(field => field in data);
  },

  validateElementReset(data) {
    const requiredFields = ["nodes", "edges"];
    return requiredFields.every(field => field in data);
  },

  validateElementRevalidate(data) {
    const requiredFields = ["nodes", "edges"];
    return requiredFields.every(field => field in data);
  },

  validateSelectionChanged(data) {
    const requiredFields = ["selectedNodes", "selectedEdges", "activeNodeId", "activeEdgeId"];
    return requiredFields.every(field => field in data);
  },

  validateSelectionBounds(data) {
    const requiredFields = ["left", "top", "right", "bottom"];
    return requiredFields.every(field => field in data);
  },

  validateSelectionBoundsHide(data) {
    const requiredFields = [];
    return requiredFields.every(field => field in data);
  },

  validateUserRemove(data) {
    const requiredFields = ["nodes", "edges"];
    return requiredFields.every(field => field in data);
  },

  validateUserCopySelected(data) {
    const requiredFields = ["selectedNodes", "selectedEdges"];
    return requiredFields.every(field => field in data);
  },

  validateContextMenuCanvas(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "pendingPinId", "pendingNodeId", "pendingPinDir", "pendingWire", "pendingDataType"];
    return requiredFields.every(field => field in data);
  },

  validateNodeSearchCanvas(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "pendingPinId", "pendingNodeId", "pendingPinDir", "pendingWire", "pendingDataType"];
    return requiredFields.every(field => field in data);
  },

  validateContextMenuEdge(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "edge_id", "atSinkEnd"];
    return requiredFields.every(field => field in data);
  },

  validateContextMenuSelected(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "selectedNodes", "selectedEdges"];
    return requiredFields.every(field => field in data);
  },

  validateContextMenuSurface(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "nodeId", "surfaceId"];
    return requiredFields.every(field => field in data);
  },

  validateContextMenuPort(data) {
    const requiredFields = ["screenX", "screenY", "canvasX", "canvasY", "nodeId", "portId"];
    return requiredFields.every(field => field in data);
  },

  validateUserPasteClipboard(data) {
    const requiredFields = ["canvasX", "canvasY", "clipboardText"];
    return requiredFields.every(field => field in data);
  }
};

