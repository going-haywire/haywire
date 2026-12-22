<template>
    <div :id="containerId" ref="container" class="graph-canvas" :class="{
        dragging: dragState.isDragging,
        'box-selecting': boxSelectionState.isActive,
        'edge-dragging': edgeDrag.mode === 'active'
    }" :style="[canvasSizeStyle, backgroundStyle]" :data-hw-level-mode="levelMode" tabindex="0" data-hw-pointer-local @click="handleCanvasClick" @dblclick="handleDoubleClick" @contextmenu="handleContextMenu">
        <!-- Box selection rectangle -->
        <div 
            v-if="boxSelectionState.isActive" 
            class="selection-box"
            :style="selectionBoxStyle"
        ></div>

        <!-- Stage origin marker: an L-shaped corner bracket, drawn only when an origin is set. -->
        <svg
            v-if="hasOrigin"
            class="hw-stage-origin"
            data-testid="stage-origin"
            :style="{ left: originX + 'px', top: originY + 'px' }"
            width="24" height="24" viewBox="0 0 24 24"
        >
            <path d="M0 0 H24 M0 0 V24" fill="none" :stroke="gridColor" stroke-opacity="0.8" stroke-width="2" />
        </svg>

        <!-- SVG layer for connections -->
        <svg id="connection-svg" ref="svg" class="connection-svg" :style="[canvasSizeStyle, edgeStyleVars]">
            <defs ref="defs">
                <!-- Dynamic gradients will be added here -->
            </defs>
            <!-- Dynamic paths will be added here -->
        </svg>

        <!-- Node container slot -->
        <div id="node-container" ref="nodeContainer" class="node-container" :style="nodeContainerTransform">
            <slot></slot>

            <!-- End dots of the active edge, above the cards so they sit on the pins.
                 Content space like the cards, so it shares their pan/zoom transform. -->
            <svg ref="handleSvg" class="hw-edge-handles"></svg>

            <!-- Single-node resize gadget (content space; pan/zoom transforms it
                 with the nodes). Wrapper is pointer-events:none so it never eats
                 canvas gestures; only the 8 grips are interactive. -->
            <div
                v-if="resizeGadget.visible"
                class="hw-resize-gadget"
                data-testid="resize-gadget"
                :style="{
                    position: 'absolute',
                    left: resizeGadget.left + 'px',
                    top: resizeGadget.top + 'px',
                    width: resizeGadget.width + 'px',
                    height: resizeGadget.height + 'px',
                    pointerEvents: 'none',
                }"
            >
                <div v-for="h in ['top','bottom','left','right','top-left','top-right','bottom-left','bottom-right']"
                     :key="h"
                     class="hw-resize-grip"
                     :data-handle="h"
                     @mousedown="onResizeGripDown($event, h)"></div>
            </div>
        </div>

    </div>
</template>

<script>
// In NiceGUI 3.x, libraries are ES modules in the importmap and only execute when imported.
// This side-effect import triggers graph_events.js to run, setting window.GraphEvents,
// window.EventCreators, and window.EventValidators that the component uses as globals.
import 'graph_events';
// Sets window.HwArrowHeads, the static head table the markers are built from.
import 'arrow_heads';

/* ---------------------------------------------------------------------------
 * DOM attributes this component reads, and who writes them
 * ---------------------------------------------------------------------------
 * These are a cross-language contract: Python stamps the attribute, this file
 * reads it back during a gesture. Nothing checks the spelling on either side,
 * so a typo fails SILENTLY — the selector simply never matches and the
 * behaviour quietly stops. Constants cannot fix it (the CSS rules below key
 * off the same strings inside selectors), so the names carry their own
 * provenance instead:
 *
 *   data-node-props-*   MIRRORS A FIELD ON `NodeProperties` (the props bag).
 *                       Stamped by UINode in ui_node.py.
 *     …-locked          props.locked — refuses drag pickup, hides the resize
 *                       gadget. On the [data-node-id] CONTAINER.
 *     …-detail          props.detail — the resolved NodeDetail rank
 *                       (ADR 0032). On the [data-node-id] CONTAINER. Always
 *                       present (unlike locked): every node resolves to a
 *                       rank. Read by the [data-node-props-detail] rules
 *                       this file defines further down.
 *     …-size-adapt      props.size_adapt — per-axis manual/auto sizing. On the
 *                       .ui-node-slot, and written back by THIS file during a
 *                       resize drag, so it is shared state, not one-way.
 *
 *   data-node-id        The node's id; the container every lookup starts from.
 *                       Written by visual_layer.py and pin_render.py.
 *   data-node-enterable Present on the [data-node-id] container of a Group or
 *                       macro placement card. A double-click on it (not on a
 *                       widget or a pin) emits EnterGroupEvent in level mode
 *                       operate and edit. Written by ui_node.py.
 *   .hw-requires        A class, with .hw-requires-view | -operate | -edit
 *                       beside it (a class: a Quasar field moves every other
 *                       attribute off its root): the lowest level mode in
 *                       which an element inside a card takes pointer input. An
 *                       unstamped element counts as 'edit'; of nested stamps the
 *                       strictest decides. Written by
 *                       stamp_requires (ui/access_stamp.py): every card widget
 *                       with a route gets required_mode(minimum, operable)
 *                       (WidgetFactory.render_widget); a pin that carries its
 *                       own tooltip (add_pin_tooltip) and the studio skin's
 *                       diagnostics and comment badges get 'view'. A press on
 *                       one the level mode satisfies arms no drag, also inside
 *                       a drag handle, unless a .drag-handle sits nearer to
 *                       the press than the stamp; it selects nothing below
 *                       'edit'. Read by AccessGate's level-mode
 *                       gate (ui/components/access_gate).
 *   data-hw-inset       The body of an Inset card (a Graph-node drawn with the
 *                       Inset skin, haybale_graph_editor/skins/inset_skin.py).
 *                       Inside it only .hw-requires-operate widgets take
 *                       pointer input and pins are hidden (global style block);
 *                       box select skips it.
 *   data-pin-id         A pin's id; drives pin-menu detection.
 *   data-pin-dir        A pin's role in an edge: 'inlet', 'outlet', or
 *                       'swinglet' (either end). A drop links one end that can
 *                       send to one that can receive — see _isValidEdge and
 *                       _orientEdge. Ghost pins carry 'inlet' or 'outlet'.
 *   data-pin-dir-x/y    A pin's direction vector, from LayoutDirection. MUST
 *                       agree with the pin's CSS side — see pin_render.py; a
 *                       mismatch draws edges from the right edge with the
 *                       wrong curve and reports no error.
 *   data-pin-wire       A pin's wire key: its wire type's id, or '*' for a bare
 *                       ADD slot. Two pins may link when _wiresMatch says so,
 *                       the mirror of wires_match in core/types/wire.py.
 *   data-pin-on-stage   Present on a pin of an on-stage wire (an annotation link).
 *                       On a stage canvas only such a pin starts an edge drag.
 *   data-pin-ghost      Present on a node's root ghost pins. A ghost is the
 *                       fallback anchor for an edge whose port is missing: it
 *                       never starts, ends or joins a drag.
 *                       All of these written by ui/skin/pin_render.py.
 *
 *   data-hw-stage       Present on the canvas root of a stage view. Hover,
 *                       selection and drag lift a card only on a canvas without
 *                       it; a stage paints by stacking order alone, and starts
 *                       an edge drag only from a data-pin-on-stage pin. Written by
 *                       GraphCanvasVue (canvas.py).
 *
 * A card's inline z-index is its stacking order, written by UINode
 * (ui_node.py); this file never writes one on a card.
 *
 * Adding one? Follow the data-node-props-* rule if it mirrors a props field,
 * and record it here — this block is the only index of the contract.
 *
 * Props with a contract beyond their declaration:
 *
 *   levelMode           The session's level mode here, 'view' | 'operate' |
 *                       'edit', from GraphCanvasVue.set_level_mode; mirrored
 *                       on the root as data-hw-level-mode. Defaults to 'view'.
 *                       A gesture starts only when _allows(eventType) says
 *                       levelMode reaches gestureRequires[eventType], the
 *                       event type named by its GraphEvents.UserInteractions
 *                       constant, never a string literal: node drag
 *                       ('userDragStart'), resize grips ('userResizeEnd'),
 *                       connection drag ('edgeCreated'), reconnect
 *                       ('edgeReconnectStarted'), paste request
 *                       ('userPasteClipboard'), right-click with its
 *                       replace-then-act selection ('contextMenuSelected'),
 *                       double-click Enter ('enterGroup'). Click, Shift-click
 *                       and box select work in every mode; selecting changes
 *                       no document. Card content takes no pointer input
 *                       below 'edit', except .hw-requires-view
 *                       elements in every mode and .hw-requires-operate
 *                       ones in 'operate'. Distinct from
 *                       data-node-props-locked, which is per node and also
 *                       keeps the node out of a multi-selection. The server
 *                       refuses the same events, so this is the immediate
 *                       half of the level mode, not its enforcement.
 *   gestureRequires     { eventType: 'view' | 'operate' | 'edit' }, the level
 *                       mode each event type's server handler declares
 *                       (@handles_event(requires=)), from
 *                       GraphCanvasVue.set_gesture_requires. An event type
 *                       with no entry is refused in every mode and logged
 *                       with console.error.
 * ------------------------------------------------------------------------ */

// Level modes in cumulative order: each includes the ones before it (LevelMode.rank).
const LEVEL_MODE_RANK = { view: 0, operate: 1, edit: 2 };

/** The mode a .hw-requires stamp names ('view' | 'operate' | 'edit'), or null for none. */
function stampMode(node) {
    for (const mode in LEVEL_MODE_RANK) {
        if (node.classList.contains(`hw-requires-${mode}`)) return mode;
    }
    return null;
}

export default {
    name: 'GraphCanvas',

    props: {
        containerId: { type: String, required: true },
        zoomContainerId: { type: String, default: '' },
        canvasWidth:  { type: Number, default: 8000 },
        canvasHeight: { type: Number, default: 8000 },
        // Canvas position of the stage origin; 0/0 draws no marker and clamps drags at 0.
        originX: { type: Number, default: 0 },
        originY: { type: Number, default: 0 },
        // Canvas appearance settings.
        bgPattern:        { type: String,  default: 'dots' },
        gridColor:        { type: String,  default: '#808080' },
        gridEnabled:      { type: Boolean, default: true },
        gridSize:         { type: Number,  default: 20 },
        gridSubdivisions: { type: Number,  default: 5 },
        snapToGrid:       { type: Boolean, default: true },
        snapScaleToGrid:  { type: Boolean, default: true },
        // Hover magnifier (readability aid; see _setupHoverObserver).
        hoverScaleEnabled:    { type: Boolean, default: true },
        hoverScaleMax:        { type: Number,  default: 1.5 },
        hoverScaleCutoffZoom: { type: Number,  default: 0.5 },
        hoverEnterDelay:      { type: Number,  default: 350 },
        hoverExitDelay:       { type: Number,  default: 0 },
        // Edge appearance: the graph's computed-edge defaults,
        // the studio's hit padding and the static head table.
        edgeWidth:      { type: Number, default: 2 },
        edgeArrow:      { type: String, default: 'none' },
        edgeArrowSize:  { type: String, default: null },
        edgeHitPadding: { type: Number, default: 20 },
        // The session's level mode; see the index at the top of this file.
        // 'view' until told otherwise, so a canvas never starts more permissive than its level.
        levelMode: { type: String, default: 'view' },
        // The level mode each gesture's event type needs; see the index at the top of this file.
        gestureRequires: { type: Object, default: () => ({}) },
    },

    data() {
        return {
            // Connection drag state machine: mode is 'idle' | 'active' | 'paused'
            edgeDrag: {
                mode: 'idle',
                anchorPin: null,         // the pin we're dragging from
                // A reconnect's anchor role, 'outlet' | 'inlet'; null on a fresh drag.
                anchorEnd: null,
                lastMousePos: { x: 0, y: 0 },  // last known screen mouse position
                previewPath: null,       // SVG path element for the in-progress connection
                // Screen-px radius that counts as "the cursor is on this pin".
                // A distance test rather than a DOM hit-test, because
                // hit-testing is exactly what stops being available once a pan
                // gate is up — and the positions are indexed anyway. Divided by
                // zoom at use, so the radius stays constant on screen.
                pinHitRadiusPx: 14,
                suggestionProximityRange: 200,
                suggestionPaths: new Map(),
                nearestCompatiblePin: null
            },
            
            // Unified drag state for all draggable elements
            dragState: {
                isDragging: false,
                draggedElements: [], // [{type: 'node', id: 'node1', element: HTMLElement}, ...]
                startMousePos: { x: 0, y: 0 },
                startPositions: new Map(), // elementId -> {x, y}
                dragOffset: { x: 0, y: 0 },
                hasActuallyMoved: false,
                dragThreshold: 5,
                mouseDownEvent: null
            },
            
            // Unified selection state
            selectionState: {
                selectedNodes: new Set(),
                selectedEdges: new Set(),
                activeElement: null,  // { kind: 'node'|'edge', id: string } | null — the single primary
                lastClickTime: 0,
                clickThreshold: 300
            },
            
            // Box selection state
            boxSelectionState: {
                isActive: false,
                startPos: { x: 0, y: 0 },
                currentPos: { x: 0, y: 0 },
                selectionRect: null
            },
            
            edgePaths: new Map(),
            updateEdgesThrottled: false,
            // True while _syncAllEdges is feeding a batch through
            // _syncEdgeAddition. Suppresses that method's per-edge
            // $nextTick(_updateEdge) so a 1300-edge graph queues one deferred
            // pass instead of 1300 closures. See _syncAllEdges.
            _batchingEdges: false,
            resizeObserver: null,
            mutationObserver: null,
            _pendingNodeWatcher: null,

            // Store current zoom/pan state from the zoom container
            zoomState: {
                zoom: 1,
                panX: 0,
                panY: 0,
                isDragging: false
            },

            // Toolbar gesture tracking — true while a pan/zoom drag is in progress
            // so we suppress and restore the selection-bounds toolbar during gestures.
            _toolbarHiddenForGesture: false,

            // Single-node resize gadget: an 8-handle transform box drawn in
            // content space (inside #node-container) around the sole selected
            // node. Zero per-node DOM — one gadget total. See _fitResizeGadget /
            // onResizeGripDown. left/top/width/height are content-space px.
            resizeGadget: { visible: false, nodeId: null, left: 0, top: 0, width: 0, height: 0 }
        };
    },

    computed: {
        editing() {
            return this.levelMode === 'edit';
        },

        hasOrigin() {
            return this.originX !== 0 || this.originY !== 0;
        },

        canvasSizeStyle() {
            return { width: this.canvasWidth + 'px', height: this.canvasHeight + 'px' };
        },

        edgeStyleVars() {
            return {
                '--hw-edge-width': `${this.edgeWidth}px`,
                '--hw-edge-hit-padding': `${this.edgeHitPadding}px`,
                '--hw-edge-head': this._headUrl(this.edgeArrow, this.edgeArrowSize),
            };
        },

        headInsets() {
            const insets = {};
            for (const head of window.HwArrowHeads || []) insets[head.name] = head.inset;
            return insets;
        },

        svgTransform() {
            return this.canvasSizeStyle;
        },

        nodeContainerTransform() {
            return this.canvasSizeStyle;
        },

        backgroundStyle() {
            if (this.bgPattern === 'none' || !this.gridEnabled) return {};
            const size = this.gridSize;
            const color = encodeURIComponent(this.gridColor);
            // All patterns use SVG tiles with the mark centred at (0,0) so the
            // visual grid points align with the snap coordinates (multiples of size).
            const vb = (pad) => `${-pad} ${-pad} ${size} ${size}`;
            const svgUrl = (body, pad = 0) =>
                `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='${size}' height='${size}' viewBox='${vb(pad)}'%3E${body}%3C/svg%3E")`;

            if (this.bgPattern === 'dots') {
                const dot = `%3Ccircle cx='0' cy='0' r='1.5' fill='${color}'/%3E`;
                return { backgroundImage: svgUrl(dot, 2), backgroundSize: `${size}px ${size}px` };
            }
            if (this.bgPattern === 'lines') {
                // Two lines through (0,0): one horizontal, one vertical, spanning the tile.
                const lines = `%3Cline x1='0' y1='0' x2='${size}' y2='0' stroke='${color}' stroke-width='1'/%3E%3Cline x1='0' y1='0' x2='0' y2='${size}' stroke='${color}' stroke-width='1'/%3E`;
                return { backgroundImage: svgUrl(lines), backgroundSize: `${size}px ${size}px` };
            }
            if (this.bgPattern === 'cross') {
                const arm = 4;
                const cross = `%3Cpath d='M0 ${-arm}v${arm*2}M${-arm} 0h${arm*2}' stroke='${color}' stroke-width='1'/%3E`;
                return { backgroundImage: svgUrl(cross, arm), backgroundSize: `${size}px ${size}px` };
            }
            return {};
        },

        selectionBoxStyle() {
            if (!this.boxSelectionState.isActive) return {};
            
            const start = this.boxSelectionState.startPos;
            const current = this.boxSelectionState.currentPos;
            
            const left = Math.min(start.x, current.x);
            const top = Math.min(start.y, current.y);
            const width = Math.abs(current.x - start.x);
            const height = Math.abs(current.y - start.y);
            
            return {
                left: `${left}px`,
                top: `${top}px`,
                width: `${width}px`,
                height: `${height}px`
            };
        }
    },

    watch: {
        // A width change moves only a headed end of an edge drawn at the graph width; a head
        // change, only an end that takes the graph's head. The stroke itself follows the var.
        // Primitive props, so these fire only when the value changes.
        edgeWidth() { this._relayoutEdges((info) => this._followsGraphWidth(info) && this._isHeaded(info)); },
        edgeArrow() { this._relayoutEdges((info) => this._followsGraphHead(info)); },
        edgeArrowSize() { this._relayoutEdges((info) => this._followsGraphHead(info)); },
        editing(isEditing) {
            // An edge drag under way when edit ends, ends here; a box selection is looking and goes on.
            if (!isEditing && this.edgeDrag.mode !== 'idle') this._returnToIdleEdge();
            this._fitResizeGadget();
            // The selection outlives the mode change, so the toolbar comes back for it.
            if (isEditing && this._selectionSize() > 0) this._emitSelectionBounds();
        },
    },

    mounted() {
        console.log('GraphCanvas Vue component mounted with container ID:', this.containerId);
        this._pendingNodeIds = new Set();
        // Card element -> its NiceGUI element id. See _serverStyleOf.
        this._cardElementIds = new WeakMap();
        // Selected or active nodes not in the DOM yet. See _applyNodeMarks.
        this._nodesAwaitingMarks = new Set();
        // Edges whose pins were not reachable when the batch arrived, by
        // edge_id -> the payload to retry with. See _syncEdgeAddition.
        this._pendingEdges = new Map();
        // Edge batches this canvas has processed, published on the root element
        // so the loader can wait for the browser to have handled one.
        this._edgeBatchSeq = 0;
        // Non-reactive on purpose (see _queueMeasurement): plain instance fields,
        // matching _pendingNodeIds above.
        this._pendingMeasurements = new Map();
        this._measureFlushHandle = null;

        // Measurement instrumentation, published for the debug overlay. Kept on
        // window (not component state) so it survives a graph switch — the point
        // is to watch whether measurement traffic settles over a whole session.
        if (!window.__hwMeasureStats) {
            window.__hwMeasureStats = { observed: 0, queued: 0, batches: 0, sent: 0 };
        }

        // Initialize component
        this._setupEventListeners();
        this._setupObservers();
        this._setupZoomPanListener();

        // Expose sync and context menu handlers for external invocation
        // used by pan.vue to forward context menu events
        this.$el._graphCanvasControls = {
            handleSyncEvent: this.handleSyncEvent,
            handleContextMenu: this.handleContextMenu
        };

        // Read by the keymap listener for a paste's landing point.
        this._lastPointerClient = null;
        this.$refs.container.hwPointerLocal = this._pointerLocal;

        // Readiness marker: by now the event listeners are attached.
        // Playwright tests wait for [data-canvas-ready] before interacting.
        this.$el.setAttribute('data-canvas-ready', '1');

        // Tell the server this component exists. It may be a RE-mount — an
        // inactive tab panel is not rendered, so a canvas inside one is
        // destroyed and rebuilt, and everything sent meanwhile went nowhere.
        // The edges are ours to draw, so only the server can restore them.
        this.emitCanvasEvent(EventCreators.createCanvasMounted());

        // The head table is static and set before the first render, so mount
        // time is the only time it needs reading.
        this._buildHeadMarkers();
    },

    activated() {
        // A tab panel shown again does NOT re-mount its canvas: Quasar caches
        // it with <keep-alive>, so the component survives with its DOM
        // detached. Edges that arrived in that window could not find their
        // pins — getElementById does not reach a detached tree — and are
        // waiting to be drawn now that it is back.
        this._flushParkedOnReattach();
        this._repairEdgeGeometryIfWrong('panel re-attached');
    },

    beforeUnmount() {
        this._cleanupEventListeners();
        this._cleanupObservers();
        this._cleanupZoomPanListener();
        // Clear any pending magnify timers so they don't fire post-unmount.
        this._clearAllMagnified();
        if (this._zoomPanBoundsTimer) { clearTimeout(this._zoomPanBoundsTimer); this._zoomPanBoundsTimer = null; }
        // Drop the queued measurement flush — the graph is going away, and the
        // callback would emit against a torn-down component.
        if (this._measureFlushHandle) { cancelAnimationFrame(this._measureFlushHandle); this._measureFlushHandle = null; }
        if (this._pendingMeasurements) this._pendingMeasurements.clear();
        // Same for the detail-relayout flush (_queueDetailRelayout).
        if (this._detailRelayoutHandle) { cancelAnimationFrame(this._detailRelayoutHandle); this._detailRelayoutHandle = null; }
        if (this._detailRelayoutIds) this._detailRelayoutIds.clear();
    },

    methods: {
        // =============================================================================
        // SETUP & INITIALIZATION
        // =============================================================================

        _setupEventListeners() {
            console.log('🔗 Setting up event listeners on document.body');
            document.body.addEventListener('mousedown', this.handleMouseDown, true);
            document.body.addEventListener('mousemove', this.handleMouseMove, true);
            document.body.addEventListener('mouseup', this.handleMouseUp, true);
            document.body.addEventListener('keydown', this.handleKeyDown, true);
        },

        /** Repaint edges when a NodeDetail rank change relays a card out.
         *
         *  `data-node-props-detail` (stamped by `UINode._apply_detail_attr`) is
         *  read by the `[data-node-props-detail]` rules at the bottom of this
         *  file, which `display: none` whatever the rank excludes. That is the
         *  entire mechanism — no card rebuild, no sync event — so this observer
         *  is the only thing that tells the canvas a rank changed.
         *
         *  It has to, because hiding elements MOVES the ones that stay: at PINS
         *  every unlinked pin leaves the layout, so a linked pin below one
         *  slides up and its edge has to follow.
         *
         *  Trap: the slot's ResizeObserver (`_queueEdgesIfResized`) does not
         *  cover this. It fires on the slot's own box, and a purely internal
         *  shift — a hidden pin above a visible one on a manual-height card —
         *  leaves that box unchanged.
         *
         *  Node MOVES are not routed here: `_syncNodePosition` and the drag
         *  handler call `_updateEdgesForNode` themselves.
         */
        _setupObservers() {
            this.mutationObserver = new MutationObserver((mutations) => {
                mutations.forEach(mutation => {
                    const nodeElement = mutation.target;
                    if (!nodeElement.getAttribute) return;
                    const nodeId = nodeElement.getAttribute('data-node-id');
                    if (nodeId) this._queueDetailRelayout(nodeId);
                });
            });

            const host = this.$refs.nodeContainer;
            if (!host) return;
            this.mutationObserver.observe(host, {
                subtree: true,
                attributes: true,
                attributeFilter: ['data-node-props-detail'],
            });
        },

        /** Repaint a relaid-out node's edges, once per frame.
         *
         *  Deferred to rAF for two reasons. A MutationObserver callback runs
         *  before the browser has laid the new CSS out, so measuring there
         *  would force a synchronous layout per node; and a detail change
         *  usually lands on a whole selection at once, so one flush beats N.
         *  Inside the frame callback, `getBoundingClientRect` flushes style and
         *  layout itself, so the positions read are the post-rank ones.
         */
        _queueDetailRelayout(nodeId) {
            if (!this._detailRelayoutIds) this._detailRelayoutIds = new Set();
            this._detailRelayoutIds.add(nodeId);
            if (this._detailRelayoutHandle) return;
            this._detailRelayoutHandle = requestAnimationFrame(() => {
                this._detailRelayoutHandle = null;
                const ids = this._detailRelayoutIds;
                this._detailRelayoutIds = new Set();
                ids.forEach(id => this._updateEdgesForNode(id));
                // The card's height almost always changes with the rank, and the
                // gadget is fitted from layout size — keep it hugging the node.
                if (this.resizeGadget.visible && ids.has(this.resizeGadget.nodeId)) {
                    this._fitResizeGadget();
                }
            });
        },

        _setupHoverObserver(nodeElement) {
            const lodElement = nodeElement.querySelector('.zoom-pan-lod0');
            if (!lodElement) return;

            const nodeId = nodeElement.getAttribute('data-node-id');
            if (!nodeId) return;

            // Listen for transform transitions (the magnifier scales `transform`,
            // which shifts pin positions — refresh edges as it animates).
            //
            // Trap: `transitionstart` BUBBLES, and this card is full of elements
            // that transition `transform` — every `.connection-pin` carries one
            // (its own rule, and it matches `.zoom-pan-lod0` too), and a pin's
            // hover and its connection-valid/compatible states all animate a
            // scale. The target check is what keeps a cosmetic pin effect from
            // reaching `_scheduleEdgeUpdates`, which is 7 whole-edge-map sweeps.
            lodElement.addEventListener('transitionstart', (e) => {
                if (e.target !== lodElement) return;
                if (e.propertyName === 'transform') {
                    this._scheduleEdgeUpdates(nodeId, nodeElement);
                    // If an edge drag is in progress, the magnify shifts this
                    // node's pins — recompute the preview/suggestions against the
                    // new positions so aiming stays accurate even if the pointer
                    // is held still while the node scales up.
                    //
                    // `_scheduleEdgeUpdates` above has already invalidated the
                    // pin index, so this re-measures against the new geometry.
                    // No `target` is needed: the move handler decides "on a pin"
                    // by distance, not by hit-testing.
                    if (this.edgeDrag.mode === 'active') {
                        this._handleEdgeDragMove({
                            clientX: this.edgeDrag.lastMousePos.x,
                            clientY: this.edgeDrag.lastMousePos.y,
                        });
                    }
                }
            });

            // Hover magnifier: dwell to magnify, release on leave. Timers are
            // stored on the element so leave can cancel a pending enter, and so
            // cleanup can clear them.
            //
            // These listeners deliberately do NOT schedule edge updates. Hover
            // moves no pin; only the magnify transform does, and it fires
            // `transitionstart` in both directions (_applyMagnify sets the
            // transform, _clearMagnify removes it), which is where the edge
            // refresh belongs. With hoverScaleEnabled off — the default in
            // practice — no magnify runs at all.
            //
            // Trap: `_scheduleEdgeUpdates` is expensive enough that calling it
            // per hover crossing is not an option. Each call is one full
            // edgePaths sweep plus six more on setTimeout across 300ms, with
            // overlapping tails and no cross-node cancellation
            // (`_animationTimers` is per-element) — so a pan with the cursor
            // over the cards would schedule thousands of sweeps.
            lodElement.addEventListener('mouseenter', () => {
                this._onNodeHoverEnter(lodElement);
            });
            lodElement.addEventListener('mouseleave', () => {
                this._onNodeHoverLeave(lodElement);
            });

            // Measure the host slot for AUTO axes and write the size back to props.
            this._attachSizeObserver(nodeElement);
        },

        _attachSizeObserver(nodeElement) {
            // The host slot (.ui-node-slot) carries the applied size + clip and
            // the data-node-props-size-adapt stamp (see UINode._apply_size). An auto axis
            // has no inline size, so the slot hugs content and we report the
            // measured offset back into props; a manual axis is user-owned and
            // is skipped. Idempotent: disconnect-then-attach.
            const slot = nodeElement.querySelector('.ui-node-slot');
            if (!slot) return;
            const nodeId = nodeElement.getAttribute('data-node-id');
            if (!nodeId) return;
            if (slot.__hwSizeObs) slot.__hwSizeObs.disconnect();

            const emit = () => {
                if (window.__hwResizeDragging) return;      // a gadget drag owns the axis
                // A detached slot measures 0x0. Viewport culling unmounts the
                // card while keeping the node, so without this every culled
                // node reports width 0 / height 0 and the server writes those
                // back as its size. Also correct for a node being removed.
                if (!slot.isConnected) return;
                // Selection can grow the node (widgets appear) after the gadget
                // was fitted — keep the gadget hugging the slot's live size.
                if (this.resizeGadget.visible && this.resizeGadget.nodeId === nodeId) {
                    this._fitResizeGadget();
                }
                this._queueEdgesIfResized(nodeId, slot);
                const mode = slot.getAttribute('data-node-props-size-adapt') || 'auto';
                const autoW = (mode === 'auto' || mode === 'manual_height');
                const autoH = (mode === 'auto' || mode === 'manual_width');
                const width = autoW ? slot.offsetWidth : null;
                const height = autoH ? slot.offsetHeight : null;
                if (width === null && height === null) return;

                // Instrumentation (read by the debug overlay): every observer
                // firing that produced a candidate measurement, before dedupe.
                // The gap between this and `queued` is what fix-2 suppresses.
                const stats = window.__hwMeasureStats;
                if (stats) stats.observed += 1;

                // Drop measurements the server already agrees with. The server
                // applies the same ~1px epsilon (VisualLayer.process_nodes_measured),
                // so anything inside it would be a no-op round-trip. Without this
                // the steady state churns a message per observer firing.
                const last = slot.__hwLastMeasure;
                if (last
                    && (width === null || Math.abs(width - last.width) <= 1.0)
                    && (height === null || Math.abs(height - last.height) <= 1.0)) {
                    return;
                }
                slot.__hwLastMeasure = { width, height };
                if (stats) stats.queued += 1;

                this._queueMeasurement(nodeId, width, height);
            };

            const obs = new ResizeObserver(emit);
            obs.observe(slot);
            slot.__hwSizeObs = obs;
        },

        /** Repaint a node's edges when its card's layout box really changed size.
         *
         *  Content that grows a card — an image loading, a viewer enlarging, a
         *  widget appearing — moves the pins on its right and bottom edges.
         *  Only this observer sees it, since no server message is involved.
         *
         *  Trap: an edge refresh per style mutation was removed once already
         *  (a3e1e1148): it fired on every hover-magnifier transform. This path
         *  stays quiet because a ResizeObserver never sees transforms, the first
         *  size after mount is only recorded (a graph load repaints nothing), a
         *  change within 1px is ignored, and `_queueDetailRelayout` coalesces to
         *  one repaint of this node's edges per frame.
         */
        _queueEdgesIfResized(nodeId, slot) {
            const width = slot.offsetWidth;
            const height = slot.offsetHeight;
            const last = slot.__hwEdgeSize;
            slot.__hwEdgeSize = { width, height };
            if (!last) return;
            if (Math.abs(width - last.width) <= 1.0 && Math.abs(height - last.height) <= 1.0) return;
            const stats = window.__hwMeasureStats;
            if (stats) stats.edgeRelayouts = (stats.edgeRelayouts || 0) + 1;
            this._queueDetailRelayout(nodeId);
        },

        /** Coalesce this frame's measurements into ONE server message.
         *
         *  Loading a large graph fires every node's ResizeObserver in the same
         *  layout pass. Emitting per node meant one websocket message (and one
         *  console.log) per node — a 2000-node graph wedged the browser and made
         *  graph switching impossible, since a remount re-attaches every observer.
         *  Batching makes the cost O(1 message per frame) instead of O(nodes).
         *
         *  Last write wins within a frame: a node measured twice before the
         *  flush only reports its final size.
         */
        _queueMeasurement(nodeId, width, height) {
            if (!this._pendingMeasurements) this._pendingMeasurements = new Map();
            this._pendingMeasurements.set(nodeId, { nodeId, width, height });
            if (this._measureFlushHandle !== null && this._measureFlushHandle !== undefined) return;
            this._measureFlushHandle = requestAnimationFrame(() => {
                this._measureFlushHandle = null;
                this._flushMeasurements();
            });
        },

        _flushMeasurements() {
            if (!this._pendingMeasurements || this._pendingMeasurements.size === 0) return;
            const measurements = Array.from(this._pendingMeasurements.values());
            this._pendingMeasurements.clear();
            // One batch == one websocket message. In steady state this should
            // stop climbing entirely; see the debug overlay's "measure" line.
            const stats = window.__hwMeasureStats;
            if (stats) { stats.batches += 1; stats.sent += measurements.length; }
            this.emitCanvasEvent(EventCreators.createNodesMeasured(measurements));
        },

        // =============================================================================
        // RESIZE GADGET (single-node, 8 handles, content space)
        // =============================================================================

        /** This canvas's own card for `nodeId` (`[data-node-id]`), found even while its panel is
         *  detached. Never reaches the other view of the same level, which holds the same node ids. */
        _ownNode(nodeId) {
            return this.$el ? this.$el.querySelector(`[data-node-id="${nodeId}"]`) : null;
        },

        /** This canvas's own element whose `id` is `id` (a node holder), found even while detached. */
        _ownById(id) {
            if (!this.$el) return null;
            return this.$el.isConnected ? this._lookupById(id) : this.$el.querySelector(`[id="${id}"]`);
        },

        /** This canvas's own element with `id` (pin, edge, hit area, gradient, glow, handle), or null
         *  while the canvas is detached: its pins have no geometry then, so a miss parks the work
         *  until `activated()`. Pin and edge ids repeat in the other view of the same level. */
        _liveById(id) {
            return this.$el && this.$el.isConnected ? this._lookupById(id) : null;
        },

        /** This attached canvas's element with `id`, or null. `getElementById` is an index
         *  lookup, while an `[id="…"]` selector walks the subtree (in Firefox, ~0.7 ms per call
         *  on a large graph); the walk runs only when the document's first match belongs to
         *  another canvas, since the other view of the same level repeats this canvas's ids. */
        _lookupById(id) {
            const hit = document.getElementById(id);
            if (!hit) return null;
            return this.$el.contains(hit) ? hit : this.$el.querySelector(`[id="${id}"]`);
        },

        /** Return the node's [data-node-id] container and its .ui-node-slot child,
         *  or null if either is missing. Position lives on the container (left/top);
         *  applied size + clip live on the slot. */
        _resizeParts(nodeId) {
            const container = this._ownNode(nodeId);
            if (!container) return null;
            const slot = container.querySelector('.ui-node-slot');
            if (!slot) return null;
            return { container, slot };
        },

        _fitResizeGadget() {
            // Not _allows: this runs outside gestures, so a missing entry refuses without logging.
            const resizeRequires = this.gestureRequires[GraphEvents.UserInteractions.USER_RESIZE_END];
            if (!this._levelModeSatisfies(resizeRequires)) { this.resizeGadget.visible = false; return; }
            const ids = Array.from(this.selectionState.selectedNodes);
            if (ids.length !== 1) { this.resizeGadget.visible = false; return; }
            const nodeId = ids[0];
            const parts = this._resizeParts(nodeId);
            if (!parts) { this.resizeGadget.visible = false; return; }
            const { container, slot } = parts;
            // A locked node's geometry is frozen, so it gets no gadget at all.
            // The absent handles are the signal: locked is a protection
            // mechanism, not a display state, so nothing marks the card at rest.
            if (this._isNodeLocked(container)) { this.resizeGadget.visible = false; return; }
            // A tracked node holds its REAL size: the gadget is fit from layout
            // size, which the hover-magnify transform doesn't change — snap any
            // active magnify back (and _magnifySuppressedFor blocks new ones).
            const lod = container.querySelector('.zoom-pan-lod0');
            if (lod && lod._magnified) {
                if (lod._magnifyExitTimer) { clearTimeout(lod._magnifyExitTimer); lod._magnifyExitTimer = null; }
                this._clearMagnify(lod);
            }
            // Content-space position is the container's inline left/top (the same
            // space #node-container — and thus the gadget — lives in).
            const left = parseFloat(container.style.left) || 0;
            const top = parseFloat(container.style.top) || 0;
            this.resizeGadget = {
                visible: true, nodeId,
                left, top, width: slot.offsetWidth, height: slot.offsetHeight,
            };
        },

        /** Let a pin under the cursor take the gesture instead of a grip.
         *
         *  Pins straddle the card border by design, and the edge grips span
         *  that same border for the node's whole height — so on a node with
         *  pins they overlap, and no offset separates them (measured: pins at
         *  x 230-257 / 575-602 against grips at 238-249 / 583-594). z-index
         *  cannot arbitrate either: a pin's `z-index: 10000` is trapped inside
         *  the selected node's own stacking context (the card's z-index), so
         *  it orders the pin only WITHIN its node, never
         *  against the gadget — which is a sibling of that node's container.
         *
         *  Nor can the grip simply decline the event in its own mousedown: the
         *  browser dispatches to the topmost element, so declining suppresses
         *  the resize but never hands the click to the pin — the connection
         *  drag just never starts.
         *
         *  So the grips are made transparent to hit-testing while the cursor
         *  is over a pin. That is a real handover: the pin becomes the topmost
         *  hit and its own listeners fire normally.
         *
         *  The tie breaks toward the pin deliberately. A pin is ~20px of target
         *  that can only start a connection; a resize can also be started from
         *  any other point along the edge, or from a corner grip. Losing a
         *  connection drag to an accidental resize is the expensive mistake,
         *  and the pins are the smaller target.
         */
        _syncGripPassthrough(e) {
            if (!this.resizeGadget.visible || window.__hwResizeDragging) return;
            // Not while panning. Everything below forces a synchronous style +
            // layout flush (elementFromPoint) between two style writes on the
            // grips, on EVERY mousemove — and only while a node is selected,
            // since the gadget is hidden otherwise. Trap: that makes a
            // SELECTION, not the pointer's position, the thing that turns a pan
            // jerky, so the symptom points nowhere near the cause.
            //
            // Safe to skip: this exists so a pin under the cursor can win the
            // hit area from a grip before a mousedown starts an edge drag, and
            // no edge drag begins in the middle of a pan gesture. The stamp is
            // refreshed every frame by handleZoomPanUpdate and lapses 150ms
            // after the last one, so the passthrough is live again by the time
            // the pointer settles.
            if (performance.now() < (this._panBurstUntil || 0)) return;
            const grips = this.$el.querySelectorAll('.hw-resize-grip');
            if (!grips.length) return;
            // Hit-test with the grips already transparent, so the answer is
            // "what is under the cursor when the grips are not in the way".
            grips.forEach(g => { g.style.pointerEvents = 'none'; });
            const under = document.elementFromPoint(e.clientX, e.clientY);
            const overPin = !!(under && under.closest('.connection-pin'));
            if (!overPin) grips.forEach(g => { g.style.pointerEvents = ''; });
        },

        onResizeGripDown(e, handle) {
            e.preventDefault();
            e.stopPropagation();
            if (!this._allows(GraphEvents.UserInteractions.USER_RESIZE_END)) return;
            const nodeId = this.resizeGadget.nodeId;
            const parts = this._resizeParts(nodeId);
            if (!parts) return;
            const { container, slot } = parts;
            window.__hwResizeDragging = true;

            const scale = this.zoomState.zoom || 1;
            const startX = e.clientX, startY = e.clientY;
            const startW = slot.offsetWidth, startH = slot.offsetHeight;
            const startLeft = parseFloat(container.style.left) || 0;
            const startTop = parseFloat(container.style.top) || 0;
            const movesX = handle.includes('left');
            const movesY = handle.includes('top');
            const affW = handle !== 'top' && handle !== 'bottom';
            const affH = handle !== 'left' && handle !== 'right';

            // Merge the dragged axis with any axis already manual, so a height
            // drag on a manual_width node yields 'manual' instead of silently
            // dropping the width lock. Stamp the merged mode immediately: the
            // card-fill CSS keys off data-node-props-size-adapt, and stamping only at
            // commit would leave the card clamped (max-w-sm) during the drag.
            const prevMode = slot.getAttribute('data-node-props-size-adapt') || 'auto';
            const manW = affW || prevMode === 'manual_width' || prevMode === 'manual';
            const manH = affH || prevMode === 'manual_height' || prevMode === 'manual';
            const size_adapt = (manW && manH) ? 'manual' : manW ? 'manual_width' : 'manual_height';
            slot.setAttribute('data-node-props-size-adapt', size_adapt);

            // The dragged size is the user's intended MINIMUM (see
            // UINode._apply_size) — the slot may refuse to go below its
            // content size. Track the intent separately from the gadget, which
            // always shows the slot's ACTUAL size (so a shrink drag visibly
            // "resists" at the content floor instead of detaching).
            let intentW = startW, intentH = startH;
            // Last actual slot size seen in onMove (the content floor when a
            // shrink is resisted). Compared to intent at commit to decide if an
            // axis hit its floor → return that axis to auto.
            let actualW = startW, actualH = startH;

            // Snap the DRAGGED EDGE to the same grid step a node drag uses
            // (gridSize / gridSubdivisions), so resize and drag obey one grid.
            // We snap the moving edge's position (fixedEdge ± size), then derive
            // the size from it — so the edge under the cursor lands on a grid
            // line whatever the node's prior alignment. Gated on its OWN flag
            // (snapScaleToGrid), independent of node-move snapping; off ⇒ raw px.
            // The fixed edges (right when dragging left, etc.):
            const fixedRight = startLeft + startW;   // used when movesX
            const fixedBottom = startTop + startH;   // used when movesY
            const subSz = this.snapScaleToGrid ? this.gridSize / this.gridSubdivisions : 0;
            const snap = (v) => subSz > 0 ? Math.round(v / subSz) * subSz : v;

            const onMove = (ev) => {
                const dx = (ev.clientX - startX) / scale;
                const dy = (ev.clientY - startY) / scale;
                let left = startLeft, top = startTop;
                if (affW) {
                    // No drag floor — clamp only to > 0 (keep positive). Snap the
                    // moving edge: the left edge when movesX, else the right edge.
                    if (movesX) {
                        const newLeft = snap(startLeft + dx);
                        // Never past the canvas origin (stage nodes: Q3c) — the
                        // fixed right edge stays put, the width shrinks instead.
                        intentW = Math.min(Math.max(1, fixedRight - newLeft), fixedRight - this.originX);
                    } else {
                        intentW = Math.max(1, snap(startLeft + startW + dx) - startLeft);
                    }
                }
                if (affH) {
                    if (movesY) {
                        const newTop = snap(startTop + dy);
                        intentH = Math.min(Math.max(1, fixedBottom - newTop), fixedBottom - this.originY);
                    } else {
                        intentH = Math.max(1, snap(startTop + startH + dy) - startTop);
                    }
                }
                // Min-size on the slot (never width/height — content may need
                // more room and must expand the node, not get clipped).
                if (affW) { slot.style.minWidth = intentW + 'px'; slot.style.width = ''; }
                if (affH) { slot.style.minHeight = intentH + 'px'; slot.style.height = ''; }
                // Read back what the layout actually produced (content floor).
                actualW = slot.offsetWidth; actualH = slot.offsetHeight;
                // Pin the opposite edge using the ACTUAL size, so a resisted
                // shrink doesn't slide the node.
                if (movesX) left = Math.max(this.originX, startLeft + (startW - actualW));
                if (movesY) top = Math.max(this.originY, startTop + (startH - actualH));
                this._setCardStyle(container, 'left', left + 'px');
                this._setCardStyle(container, 'top', top + 'px');
                this.resizeGadget.left = left; this.resizeGadget.top = top;
                this.resizeGadget.width = actualW; this.resizeGadget.height = actualH;
                this._updateEdgesForNode(nodeId);
            };
            const onUp = () => {
                document.removeEventListener('mousemove', onMove, true);
                document.removeEventListener('mouseup', onUp, true);
                window.__hwResizeDragging = false;

                // Per-axis floor detection: if the user dragged an axis below
                // its content floor, that axis returns to AUTO — the gadget was
                // "stuck". Measure the TRUE content floor by clearing the inline
                // min and reading the content-driven size (the running actualW
                // can equal intent while shrinking freely, so it can't tell
                // "shrank" from "stuck" on its own). Restore the drag min right
                // after so nothing visibly flickers before the commit restyles.
                //
                // Measure in the PRE-DRAG mode. The manual stamp above fires on
                // mousedown, and its CSS releases the card's min-w-64/max-w-sm
                // clamp immediately — so measuring after it reads the content's
                // unclamped size as "the floor" (one node: 384px clamped vs
                // 1337px unclamped, before any movement). Restoring prevMode
                // re-applies the clamp, giving the size the node can actually
                // return to. See .insights/feedback_css_containment_node_floor.md.
                const SLOP = 4;  // px — a hair below the floor shouldn't reset
                let floorW = actualW, floorH = actualH;
                if (affW) {
                    slot.setAttribute('data-node-props-size-adapt', prevMode);
                    slot.style.minWidth = '';
                    floorW = slot.offsetWidth;
                    slot.style.minWidth = intentW + 'px';
                    slot.setAttribute('data-node-props-size-adapt', size_adapt);
                }
                if (affH) {
                    slot.setAttribute('data-node-props-size-adapt', prevMode);
                    slot.style.minHeight = '';
                    floorH = slot.offsetHeight;
                    slot.style.minHeight = intentH + 'px';
                    slot.setAttribute('data-node-props-size-adapt', size_adapt);
                }
                const wHitFloor = affW && intentW < floorW - SLOP;
                const hHitFloor = affH && intentH < floorH - SLOP;
                const keepW = manW && !wHitFloor;
                const keepH = manH && !hHitFloor;
                const commitMode = (keepW && keepH) ? 'manual'
                                 : keepW ? 'manual_width'
                                 : keepH ? 'manual_height' : 'auto';
                // A reset axis leaves its prop untouched — the ResizeObserver
                // repopulates it from content within a frame (the existing
                // return-to-auto semantics). Send the intent for kept axes, the
                // content floor for reset axes.
                const width = keepW ? intentW : floorW;
                const height = keepH ? intentH : floorH;

                let posX = null, posY = null;
                if (movesX || movesY) {
                    posX = parseFloat(container.style.left) || startLeft;
                    posY = parseFloat(container.style.top) || startTop;
                }
                this.emitCanvasEvent(
                    EventCreators.createUserResizeEnd(nodeId, width, height, commitMode, posX, posY)
                );
            };
            document.addEventListener('mousemove', onMove, true);
            document.addEventListener('mouseup', onUp, true);
        },

        // ── Hover magnifier ───────────────────────────────────────────────────

        /** Linear, zoom-compensated magnify scale for the current zoom.
         *  Returns 1.0 (no magnify) at/above the cutoff zoom, rising to
         *  hoverScaleMax as zoom approaches 0. */
        _magnifyScaleForZoom() {
            const cutoff = this.hoverScaleCutoffZoom;
            const zoom = this.zoomState.zoom || 1;
            if (zoom >= cutoff) return 1.0;
            // t: 0 at the cutoff, 1 at (or below) the inner reference zoom.
            // Reference floor of 0.1 keeps the curve well-defined when cutoff is
            // small; clamp so t stays within [0, 1].
            const floor = Math.min(0.1, cutoff * 0.5);
            const span = cutoff - floor;
            const t = span > 0 ? Math.min(1, Math.max(0, (cutoff - zoom) / span)) : 1;
            return 1.0 + t * (this.hoverScaleMax - 1.0);
        },

        /** True if a magnify would be disruptive right now (mid gesture).
         *  Node-drag suppresses it (the node you're moving shouldn't jump in
         *  scale under the cursor). Edge-drag deliberately does NOT: magnifying
         *  the hovered target node makes it — and its pins — readable and easier
         *  to aim at while connecting from a zoomed-out overview. */
        _magnifySuppressed() {
            return this.dragState.isDragging;
        },

        /** True if THIS node must not magnify: the resize gadget tracks it.
         *  The gadget is fit from layout size (offsetWidth/Height), which a
         *  magnify transform doesn't change — a magnified tracked node would
         *  render larger than its gadget. A node under resize focus holds its
         *  real size. */
        _magnifySuppressedFor(lodElement) {
            if (!this.resizeGadget.visible) return false;
            const container = lodElement.closest('[data-node-id]');
            return !!container && container.dataset.nodeId === this.resizeGadget.nodeId;
        },

        _onNodeHoverEnter(lodElement) {
            // Clear any pending release so re-entering keeps it magnified.
            if (lodElement._magnifyExitTimer) {
                clearTimeout(lodElement._magnifyExitTimer);
                lodElement._magnifyExitTimer = null;
            }
            if (!this.hoverScaleEnabled) return;
            if (this._magnifySuppressed() || this._magnifySuppressedFor(lodElement)) return;
            // Already magnified (re-enter after a cancelled exit) — nothing to do.
            if (lodElement._magnified) return;

            const arm = () => {
                lodElement._magnifyEnterTimer = null;
                // Re-check on fire: pointer may have moved / a gesture may have
                // started during the dwell (e.g. the node got selected).
                if (!this.hoverScaleEnabled || this._magnifySuppressed()
                    || this._magnifySuppressedFor(lodElement)) return;
                const scale = this._magnifyScaleForZoom();
                if (scale <= 1.0) return;  // nothing to do at/above cutoff
                this._applyMagnify(lodElement, scale);
            };

            if (this.hoverEnterDelay > 0) {
                lodElement._magnifyEnterTimer = setTimeout(arm, this.hoverEnterDelay);
            } else {
                arm();
            }
        },

        _onNodeHoverLeave(lodElement) {
            // Cancel a pending magnify that never fired.
            if (lodElement._magnifyEnterTimer) {
                clearTimeout(lodElement._magnifyEnterTimer);
                lodElement._magnifyEnterTimer = null;
            }
            if (!lodElement._magnified) return;

            const release = () => {
                lodElement._magnifyExitTimer = null;
                this._clearMagnify(lodElement);
            };
            if (this.hoverExitDelay > 0) {
                lodElement._magnifyExitTimer = setTimeout(release, this.hoverExitDelay);
            } else {
                release();
            }
        },

        _applyMagnify(lodElement, scale) {
            lodElement._magnified = true;
            // Lift above neighbours so the magnified node isn't clipped by them.
            lodElement.style.zIndex = '1001';
            lodElement.style.position = 'relative';
            lodElement.style.transform = `scale(${scale})`;
        },

        _clearMagnify(lodElement) {
            lodElement._magnified = false;
            lodElement.style.transform = '';
            lodElement.style.zIndex = '';
            // Leave position alone — node-selected / other rules may rely on it;
            // resetting transform/zIndex is enough to undo the magnify.
        },

        /** Snap any magnified node back. Called when a gesture (drag / edge
         *  connect) starts, so magnify never interferes mid-operation. */
        _clearAllMagnified() {
            this.$el.querySelectorAll('.zoom-pan-lod0').forEach((el) => {
                if (el._magnifyEnterTimer) { clearTimeout(el._magnifyEnterTimer); el._magnifyEnterTimer = null; }
                if (el._magnifyExitTimer) { clearTimeout(el._magnifyExitTimer); el._magnifyExitTimer = null; }
                if (el._magnified) this._clearMagnify(el);
            });
        },

        _setupZoomPanListener() {
            this.handleZoomPanUpdate = (event) => {
                const { zoom, panX, panY, containerId, isDragging } = event.detail;
                // Mark a pan burst in flight. pan.vue dispatches this on every
                // transform write, so the stamp is refreshed each frame and
                // lapses shortly after the gesture stops. Read by
                // _syncGripPassthrough, which must not force layout mid-pan.
                this._panBurstUntil = performance.now() + 150;
                // Ignore events from sibling canvases' ZoomPanContainers —
                // otherwise panning another tab's canvas clobbers this
                // instance's zoomState, and pin coords compute against the
                // wrong zoom until the user pans here to overwrite it.
                if (this.zoomContainerId && containerId && containerId !== this.zoomContainerId) {
                    return;
                }
                this.zoomState = { zoom, panX, panY, isDragging };

                // Hide toolbar while panning (isDragging=true during mouse-drag pan).
                if (isDragging && !this._toolbarHiddenForGesture) {
                    this._toolbarHiddenForGesture = true;
                    this._emitSelectionBoundsHide();
                } else if (!isDragging && this._toolbarHiddenForGesture) {
                    this._toolbarHiddenForGesture = false;
                    this._emitSelectionBounds();
                }

                // Wheel-zoom and trackpad-pan fire zoom-pan-state with isDragging=false
                // on every frame, so they never trigger the drag gate above.
                // Use a short debounce: hide once on the LEADING edge of the burst,
                // restore 120 ms after the last event settles.
                // Guard: skip this path when the drag gate just fired (isDragging→false
                // restores the toolbar above; running this branch would re-hide it for 120 ms).
                else if (!isDragging && !this._toolbarHiddenForGesture) {
                    // Leading edge only: a live timer means we already hid the toolbar
                    // for this burst, so don't re-emit selectionBoundsHide every frame.
                    if (!this._zoomPanBoundsTimer) {
                        this._emitSelectionBoundsHide();
                    } else {
                        clearTimeout(this._zoomPanBoundsTimer);
                    }
                    this._zoomPanBoundsTimer = setTimeout(() => {
                        this._zoomPanBoundsTimer = null;
                        this._emitSelectionBounds();
                    }, 120);
                }
            };

            document.addEventListener('zoom-pan-state', this.handleZoomPanUpdate);

            // A culled node's card is fully unmounted (see cull.vue), so a
            // settings change made while it was culled — e.g. a graph-level
            // NodeDetail rank flip — never reaches the `data-node-props-detail`
            // MutationObserver above: there was no element for it to observe.
            // pan.vue fires this once a node comes back into the near band,
            // after its card has remounted with the CURRENT rank already
            // stamped (no further attribute mutation will happen), so route it
            // through the same rAF-batched relayout the observer uses.
            this.handleZoomPanNodesUncull = (event) => {
                const { nodeIds } = event.detail;
                nodeIds.forEach(id => this._queueDetailRelayout(id));
                // A node coming back brings its pins with it, which may be what
                // a parked edge has been waiting for.
                this._flushPendingEdges();
            };
            document.addEventListener('zoom-pan-nodes-uncull', this.handleZoomPanNodesUncull);
        },

        _cleanupEventListeners() {
            document.body.removeEventListener('mousedown', this.handleMouseDown, true);
            document.body.removeEventListener('mousemove', this.handleMouseMove, true);
            document.body.removeEventListener('mouseup', this.handleMouseUp, true);
            document.body.removeEventListener('keydown', this.handleKeyDown, true);
        },

        _cleanupZoomPanListener() {
            if (this.handleZoomPanUpdate) {
                document.removeEventListener('zoom-pan-state', this.handleZoomPanUpdate);
                this.handleZoomPanUpdate = null;
            }
            if (this.handleZoomPanNodesUncull) {
                document.removeEventListener('zoom-pan-nodes-uncull', this.handleZoomPanNodesUncull);
                this.handleZoomPanNodesUncull = null;
            }
        },

        _cleanupObservers() {
            // Per-slot size observers (see _attachSizeObserver). They would die
            // with their DOM nodes, but teardown reflow can fire them first —
            // disconnect explicitly so no measurement is queued mid-unmount.
            this.$el.querySelectorAll('.ui-node-slot').forEach(slot => {
                if (slot.__hwSizeObs) {
                    slot.__hwSizeObs.disconnect();
                    slot.__hwSizeObs = null;
                }
                slot.__hwLastMeasure = null;
            });
            if (this.mutationObserver) {
                this.mutationObserver.disconnect();
                this.mutationObserver = null;
            }
            if (this.resizeObserver) {
                this.resizeObserver.disconnect();
                this.resizeObserver = null;
            }
            if (this._pendingNodeWatcher) {
                this._pendingNodeWatcher.disconnect();
                this._pendingNodeWatcher = null;
            }
        },

        // =============================================================================
        // UNIFIED EVENT SYSTEM
        // =============================================================================

        emitCanvasEvent(event) {
            if (typeof event === 'object' && event.event_type) {
                console.log(`🚀 Vue→Python Event: ${event.event_type}`, event.data);
                this.$emit('canvasEvent', event);
            } else {
                console.error('emitCanvasEvent now only accepts event objects from EventCreators helper methods');
            }
        },

        async _handleClipboardPasteRequest(data) {
            if (!this._allows(GraphEvents.UserInteractions.USER_PASTE_CLIPBOARD)) return;
            let text = "";
            try {
                text = await navigator.clipboard.readText();
            } catch (err) {
                // Permission denied / unavailable — emit empty text; the Python paste
                // handler falls back to its in-process mirror.
                console.warn("clipboard.readText() failed; emitting empty text (Python uses mirror)", err);
            }
            this.emitCanvasEvent(EventCreators.createUserPasteClipboard(data.canvasX, data.canvasY, text));
        },

        handleSyncEvent(syncEvent) {
            console.log(`🔄 Python→Vue Sync: ${syncEvent.event_type}`, syncEvent.data);
            
            const { event_type, data } = syncEvent;
            
            switch (event_type) {
                case GraphEvents.SyncCommands.SYNC_NODE_POSITION:
                    this._syncNodePosition(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGE_ADDITION:
                    this._syncEdgeAddition(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_ALL_EDGES:
                    this._syncAllEdges(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_NODE_REMOVAL:
                    this._syncNodeRemoval(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGE_REMOVAL:
                    this._syncEdgeRemoval(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_SELECTIONS:
                    this._syncSelections(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_CANVAS_CLEAR:
                    this._syncCanvasClear();
                    break;
                case GraphEvents.SyncCommands.SYNC_NODE_REDRAW:
                    this._syncNodeRedraw(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_NODE_SIZE:
                    this._syncNodeSize(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGES_UPDATE:
                    this._syncEdgesUpdate(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGE_RECONNECT:
                    this._syncEdgeReconnect(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGE_CONNECT_RESUME:
                    this._syncEdgeConnectResume();
                    break;
                case GraphEvents.SyncCommands.SYNC_EDGE_CONNECT_CANCEL:
                    this._syncEdgeConnectCancel();
                    break;
                case GraphEvents.SyncCommands.SYNC_REQUEST_CLIPBOARD_PASTE:
                    this._handleClipboardPasteRequest(data);
                    break;
                case GraphEvents.SyncCommands.SYNC_REQUEST_NODE_SEARCH:
                    this._handleNodeSearchRequest();
                    break;
                default:
                    console.warn(`Unknown sync event: ${event_type}`);
            }
        },

        // Write a style on a node card that NiceGUI also keeps. Since NiceGUI 4.2 Vue gets an
        // element's server style as an object and writes every key of it again on each
        // re-render, so a card's left/top/cursor written here alone snaps back to the server's
        // value until the server's own update lands. Writing the value into NiceGUI's copy of
        // the style too, raw so it causes no render, makes a re-render write the same value
        // (.insights/feedback_nicegui42_style_reapplied.md).
        _setCardStyle(card, property, value) {
            card.style.setProperty(property, value);
            const style = this._serverStyleOf(card);
            if (style && property in style) style[property] = value;
        },

        // NiceGUI's raw style object of one of this canvas's cards, or null. The card's DOM id
        // is the node id, not NiceGUI's, so it is found among the canvas's own children: a page
        // can hold two canvases with the same node id (a level's hidden view).
        _serverStyleOf(card) {
            if (typeof mounted_app === 'undefined' || !mounted_app) return null;
            const elements = Vue.toRaw(mounted_app.elements);
            let id = this._cardElementIds.get(card);
            if (elements[id]?.props?.id !== card.id) {
                const canvas = elements[parseHtmlId(this.$el.id)];
                id = canvas?.slots?.default?.ids?.find(child => elements[child]?.props?.id === card.id);
                if (id === undefined) return null;
                this._cardElementIds.set(card, id);
            }
            return Vue.toRaw(elements[id].style) || null;
        },

        // Sync event handlers (keeping these as-is for backward compatibility)
        _syncNodePosition(data) {
            const { nodeId, position } = data;
            // This canvas's own card: a page-wide lookup would find the card of whichever canvas
            // is attached when this one is the hidden view of a level (same node id in both).
            const nodeElement = this.$el.querySelector(`[data-node-id="${nodeId}"]`);
            if (nodeElement) {
                // Written here as well as by the server's style update: when the server
                // restores a position the browser moved on its own (a refused drag), its
                // style is unchanged, so that update patches nothing.
                if (position) {
                    this._setCardStyle(nodeElement, 'left', `${position.x}px`);
                    this._setCardStyle(nodeElement, 'top', `${position.y}px`);
                }
                this._updateEdgesForNode(nodeId);
                // Server-driven move (undo/redo, arrange, farmhand): keep the
                // resize gadget glued to the node it tracks.
                if (this.resizeGadget.visible && this.resizeGadget.nodeId === nodeId) {
                    this._fitResizeGadget();
                }
            }
        },

        /** Draw a whole validation pass's worth of edges from ONE message.
         *
         *  Python sends every added/changed edge of a pass in a single
         *  SyncAllEdgesEvent rather than one message per edge. The reason is
         *  transport, not drawing: each server→client message costs the client
         *  roughly 0.15 ms per mounted node whatever it carries, so per-edge
         *  messages made opening a graph O(nodes × edges) — 672 edges on a
         *  128-node graph took 18.9 s to arrive, against 184 ms for the same
         *  edges in one message. The drawing itself was never the problem.
         *
         *  Entries are the same shape _syncEdgeAddition already takes, so this
         *  is a loop over the existing path, with the per-edge deferred
         *  _updateEdge collapsed into a single pass at the end.
         */
        _syncAllEdges(data) {
            const entries = (data && data.edges) || [];
            if (!entries.length) return;

            const touched = [];
            this._batchingEdges = true;
            try {
                for (const entry of entries) {
                    this._syncEdgeAddition(entry);
                    touched.push(entry.edge_id);
                }
            } finally {
                // finally, not a trailing assignment: one malformed entry must
                // not leave every later edge's redraw permanently suppressed.
                this._batchingEdges = false;
            }

            this.$nextTick(() => {
                this._updateEdges(touched.filter((edge_id) => this.edgePaths.has(edge_id)));
                // Published only once the batch has been through a render tick,
                // so a loader waiting on it is waiting for drawn edges rather
                // than for the message having been received.
                this._stampEdgeBatch();
                this._repairEdgeGeometryIfWrong('after a batch');
            });
            console.log(
                `🔗 Vue ✅ Batch synced ${touched.length} edges` +
                (this._pendingEdges.size ? `, ${this._pendingEdges.size} parked` : '')
            );
        },

        _stampEdgeBatch() {
            /**
             *  Publish "this canvas has processed an edge batch" on the root
             *  element, where `VisualLayerHandlers._await_client_drawn` reads it.
             *
             *  A counter, not a drawn-path total: an edge whose node is culled
             *  or whose panel is hidden cannot be drawn yet and is parked, so a
             *  loader waiting for every edge to exist would wait for something
             *  that is not coming.
             */
            const root = this.$refs.container;
            if (!root) return;
            root.dataset.hwEdgeBatch = String(++this._edgeBatchSeq);
            root.dataset.hwEdgeDrawn = String(this.edgePaths.size);
            root.dataset.hwEdgeParked = String(this._pendingEdges.size);
        },

        _syncEdgeAddition(data) {
            const {
                edge_id,
                sourceNodeId,
                outletPinId,
                sinkNodeId,
                inletPinId,
                outletPinFallback,
                inletPinFallback,
                isValid = true,
                hasWarning = false,
                strokeColor = 'auto',
                arrowAt = 'inlet',
                strokeDasharray = '',
                opacity = 1.0,
                style = {}
            } = data;

            // Check if connection already exists
            if (this.edgePaths.has(edge_id)) {
                // Drawn by an earlier batch, so it is no longer waiting.
                this._pendingEdges.delete(edge_id);
                // Update existing connection visual properties
                const edgeInfo = this.edgePaths.get(edge_id);

                edgeInfo.isValid = isValid;
                edgeInfo.hasWarning = hasWarning;
                edgeInfo.strokeColor = strokeColor;
                edgeInfo.arrowAt = arrowAt;
                this._applyArrowClass(edgeInfo);
                edgeInfo.strokeDasharray = strokeDasharray;
                edgeInfo.opacity = opacity;
                edgeInfo.style = style;
                this._applyEdgeStyle(edgeInfo);

                // Trigger visual update (the batch caller runs one pass for all
                // of its edges instead — see _syncAllEdges).
                if (!this._batchingEdges) {
                    this.$nextTick(() => {
                        this._updateEdge(edge_id);
                    });
                }

                console.log(
                    `🔗 Vue updated connection: ${edge_id} -> ` +
                    `valid=${isValid}, warning=${hasWarning}, color=${strokeColor}`
                );
                return;
            }

            // Create new connection with visual properties
            const result = this._createEdge(
                edge_id,
                sourceNodeId,
                outletPinId,
                sinkNodeId,
                inletPinId,
                outletPinFallback,
                inletPinFallback,
                isValid,
                hasWarning,
                strokeColor,
                arrowAt,
                strokeDasharray,
                opacity,
                style
            );
            
            if (result.success) {
                this._pendingEdges.delete(edge_id);
                // Per-edge only outside a batch — _syncAllEdges logs one
                // summary line rather than 1300.
                if (!this._batchingEdges) console.log('🔗 Vue ✅ Edge added via sync:', edge_id);
            } else {
                // Park it, do not drop it. An edge arrives with — or just
                // ahead of — the elements it connects, and its pins are absent
                // from the DOM whenever this canvas is culled, hidden in an
                // inactive tab panel, or still mounting the nodes the same
                // message batch created. All three are temporary; a dropped
                // edge is not, and never draws again.
                this._pendingEdges.set(edge_id, data);
                this._ensurePendingWatcher();
            }
        },

        _flushPendingEdges() {
            /**
             *  Retry every parked edge. Each one that finds its pins this time
             *  is created and forgotten; the rest stay parked for the next try.
             *  Safe to call often — it does nothing when nothing is parked.
             */
            if (!this._pendingEdges || this._pendingEdges.size === 0) return 0;
            const before = this._pendingEdges.size;
            this._batchingEdges = true;
            try {
                for (const data of [...this._pendingEdges.values()]) {
                    this._syncEdgeAddition(data);
                }
            } finally {
                this._batchingEdges = false;
            }
            const created = before - this._pendingEdges.size;
            if (created) {
                console.log(`🔗 Vue ✅ ${created} parked edge(s) drawn; ${this._pendingEdges.size} still waiting`);
                this.$nextTick(() => {
                    this._relayoutEdges();
                    // These were measured at a different moment from the batch
                    // that parked them, so the stamps and the geometry check
                    // both have to account for them.
                    this._stampEdgeBatch();
                    this._repairEdgeGeometryIfWrong('after a parked flush');
                });
            }
            return created;
        },

        _syncNodeRemoval(data) {
            const { nodeId } = data;
            let selectionChanged = false;

            this._nodesAwaitingMarks.delete(nodeId);

            if (this.selectionState.selectedNodes.has(nodeId)) {
                this.selectionState.selectedNodes.delete(nodeId);
                selectionChanged = true;
            }

            const active = this.selectionState.activeElement;
            if (active && active.kind === 'node' && active.id === nodeId) {
                this.selectionState.activeElement = null;
                selectionChanged = true;
            }

            if (selectionChanged) {
                this._emitSelectionBounds();
            }

            // The gadget is a sibling of the node's container, not a child —
            // removing the node from the DOM doesn't take the gadget with it.
            if (this.resizeGadget.visible && this.resizeGadget.nodeId === nodeId) {
                this.resizeGadget.visible = false;
            }

            console.log('🗑️ Vue node removed via sync:', nodeId);
        },

        _syncEdgeRemoval(data) {
            const { edge_id } = data;
            const success = this._removeEdge(edge_id);
            
            if (success) {
                console.log('🔗 Vue ✅ Edge removed via sync:', edge_id);
            } else {
                console.error('🔗 Vue ❌ Failed to remove connection via sync:', edge_id);
            }
        },

        _syncSelections(data) {
            // SyncSelectionsEvent serializes the edge list under `edges`; alias
            // it to `connections` for the rest of this handler.
            const { nodes, edges: connections } = data;

            // Get current selection sets
            const currentNodes = this.selectionState.selectedNodes;
            const currentEdges = this.selectionState.selectedEdges;
            
            // Convert arrays to sets for comparison
            const newNodes = new Set(nodes || []);
            const newEdges = new Set(connections || []);
            
            // only iterate connections if there's a change
            if (!this._setsAreEqual(currentNodes, newNodes)) {
                // Find nodes to deselect (in current but not in new)
                currentNodes.forEach(nodeId => {
                    if (!newNodes.has(nodeId)) {
                        this._updateNodeVisualSelection(nodeId, false);
                        this._scheduleEdgeUpdates(nodeId, null, 300);
                    }
                });
                
                // Find nodes to select (in new but not in current)
                newNodes.forEach(nodeId => {
                    if (!currentNodes.has(nodeId)) {
                        this._updateNodeVisualSelection(nodeId, true);
                        this._scheduleEdgeUpdates(nodeId, null, 300);
                    }
                });
                // Update internal state to match new selection
                this.selectionState.selectedNodes = newNodes;
            }
            
            // only iterate connections if there's a change
            if (!this._setsAreEqual(currentEdges, newEdges)) {
                // Find connections to deselect (in current but not in new)
                currentEdges.forEach(edge_id => {
                    if (!newEdges.has(edge_id)) {
                        this._updateEdgeVisualSelection(edge_id, false);
                    }
                });
                
                // Find connections to select (in new but not in current)
                newEdges.forEach(edge_id => {
                    if (!currentEdges.has(edge_id)) {
                        this._updateEdgeVisualSelection(edge_id, true);
                    }
                });
                // Update internal state to match new selection
                this.selectionState.selectedEdges = newEdges;
            }

            // Reconcile the active primary (programmatic paths e.g. paste send
            // {kind:'', id:''} to clear it).
            const active = data.active || { kind: '', id: '' };
            this._setActive(active.kind, active.id);

            // Show the resize gadget only for a single-node selection.
            this._fitResizeGadget();

            console.log(`🔄 Synced selections: ${(nodes || []).length} nodes, ${(connections || []).length} connections`);
        },

        _syncCanvasClear() {
            // ENHANCED: Use edgeInfo for cleanup
            this.edgePaths.forEach((edgeInfo, edge_id) => {
                edgeInfo.path.remove();
                this._setEdgeHandles(edge_id, false);
                this._setEdgeGlow(edge_id, false);
                const hitArea = this._liveById(edge_id + '_hitarea');
                if (hitArea) hitArea.remove();
                const gradient = this._liveById(`gradient_${edge_id}`);
                if (gradient) gradient.remove();
            });
            
            this.edgePaths.clear();
            const svg = this.$refs.svg;
            const paths = svg.querySelectorAll('path');
            paths.forEach(path => path.remove());
            
            this.selectionState.selectedNodes.clear();
            this.selectionState.selectedEdges.clear();
            this._nodesAwaitingMarks.clear();
        },

        _syncNodeRedraw(data) {
            const { nodeId } = data;
            this._addNodeObserver(nodeId);
            // The redraw replaced this node's pin elements: same ids, but new
            // positions and possibly new direction vectors. Every edge touching
            // the node is now describing DOM that no longer exists, so refresh
            // them here rather than waiting for the next incidental trigger
            // (a hover, a drag) to do it. _addNodeObserver parks the node when
            // the canvas is detached and the pending watcher redraws its edges
            // on arrival, so this is skipped for pending nodes — _updateEdge
            // bails on them anyway.
            if (!this._pendingNodeIds.has(nodeId)) {
                this._scheduleEdgeUpdates(nodeId);
            }
            // A redraw may have changed the node's measured size; refit the
            // gadget if it's tracking this node.
            if (this.resizeGadget.visible && this.resizeGadget.nodeId === nodeId) {
                this._fitResizeGadget();
            }
        },

        /** Put a node's card back to its model size (a resize the server refused).
         *
         *  Written here because the resize drag wrote the slot's min size and
         *  size-adapt stamp straight into the DOM: the server's own style for the
         *  slot is unchanged, so its update patches nothing.
         */
        _syncNodeSize(data) {
            const { nodeId, size_adapt, width, height } = data;
            const parts = this._resizeParts(nodeId);
            if (!parts) return;
            const { slot } = parts;
            const manW = size_adapt === 'manual' || size_adapt === 'manual_width';
            const manH = size_adapt === 'manual' || size_adapt === 'manual_height';
            slot.setAttribute('data-node-props-size-adapt', size_adapt);
            slot.style.minWidth = manW ? `${width}px` : '';
            slot.style.minHeight = manH ? `${height}px` : '';
            this._updateEdgesForNode(nodeId);
            if (this.resizeGadget.visible && this.resizeGadget.nodeId === nodeId) {
                this._fitResizeGadget();
            }
        },

        _syncEdgesUpdate(data) {
            const { nodeId } = data;
            this._updateEdgesForNode(nodeId);
        },

        _syncEdgeReconnect(data) {
            // Before the removal below: a refused reconnect keeps its edge.
            if (!this._allows(GraphEvents.UserInteractions.EDGE_RECONNECT_STARTED)) return;
            const { edge_id, anchorNodeId, anchorPinId, anchorEnd } = data;
            // The server removes the edge only once this reports the drag started, so an
            // anchor that is not in the DOM (a culled node, a ghost end) leaves the edge as it is.
            const pinUUID = this._buildPinUUID(anchorNodeId, anchorPinId);
            const pin = this._liveById(pinUUID);
            if (!pin || 'pinGhost' in pin.dataset) {
                console.warn(`[syncEdgeReconnect] Anchor pin not found: ${pinUUID}; edge kept`);
                return;
            }
            this._syncEdgeRemoval({ edge_id });
            this._enterActiveEdge(pin, anchorEnd);
            this.emitCanvasEvent(EventCreators.createEdgeReconnectStarted(edge_id));
        },

        _syncEdgeConnectResume() {
            if (this.edgeDrag.mode !== 'paused') return;
            // The anchor node may have been rebuilt while paused (context menu
            // open); resolve a live element before re-entering active mode.
            this._enterActiveEdge(this._resolveAnchorPin(), this.edgeDrag.anchorEnd);
        },

        _syncEdgeConnectCancel() {
            if (this.edgeDrag.mode !== 'idle') {
                this._returnToIdleEdge();
            }
        },

        _setSelectionState(selectedNodes, selectedEdges) {
            this._clearSelection();
            selectedNodes.forEach(nodeId => this._selectElement('node', nodeId, true));
            selectedEdges.forEach(edge_id => this._selectElement('edge', edge_id, true));
        },

        // =============================================================================
        // UNIFIED EVENT HANDLERS
        // =============================================================================


        handleMouseDown(event) {
            if (event.button === 2) return; // Skip right-click
            if (event.button === 1) return; // Skip middle-click — handled by pan.vue
            // NOTE: these button indices are deliberately hardcoded. Making the
            // pan button configurable in isolation does NOT work: this handler is
            // the single entry point for click-select, drag-move AND box-select,
            // so skipping the pan button here disables all three. Left-drag pan
            // therefore requires re-homing selection onto another gesture — i.e.
            // the whole mouse-interaction scheme has to be designed as one, not
            // one button at a time.

            const target = event.target;

            // 0. Only handle events that originate within this canvas element.
            //    The listener is on document.body (capture), so clicks anywhere on
            //    the page reach this handler — e.g. the minimap, properties panel, etc.
            //    Without this guard those clicks fall through to _startBoxSelection
            //    which calls stopPropagation(), preventing the target element from
            //    ever receiving the event.
            if (!this.$refs.container || !this.$refs.container.contains(target)) {
                return;
            }

            // Invalidate cached container rect at the start of every gesture
            this._cachedNodeContainerRect = null;

            // 0a. A focused text field owns presses inside it, and releases focus on a
            //     press elsewhere: the gestures below preventDefault their mousedown,
            //     which would otherwise leave focus (and an open editor) in place.
            const focused = document.activeElement;
            if (focused && focused.matches('input, textarea, select, [contenteditable]')) {
                if (focused.contains(target)) {
                    return;
                }
                focused.blur();
            }

            // 0b. Skip resize-gadget grips — onResizeGripDown owns the gesture.
            //     Grips overlap the node's drag area (negative offsets), and the
            //     body capture listener runs before the grip's bubble-phase
            //     @mousedown, so this guard (not stopPropagation) is what keeps a
            //     grip drag from also starting a node move / box-select.
            if (target.closest('.hw-resize-grip')) {
                return;
            }

            // 0c. A node title's info icon shows the node's documentation; the press
            //     then selects the node like any other press on it.
            const docsIcon = target.closest('[data-hw-node-docs]');
            if (docsIcon && this._allows(GraphEvents.UserInteractions.SHOW_NODE_DOCS)) {
                const card = docsIcon.closest('[data-node-id]');
                if (card) this.emitCanvasEvent(EventCreators.createShowNodeDocs(card.dataset.nodeId));
            }

            // 1. Skip if clicking inside a popup - let popup handle it.
            //    This must run before active-mode so popup interactions
            //    never cancel a paused or active connection drag.
            const popupElement = target.closest(
                '[data-popup-container="true"], ' +
                '[data-popup-drag-handle="true"], ' +
                '[data-popup="true"], ' +
                '.popup-card, ' +
                '.popup-content-area, ' +
                '.popup-title-bar'
            );
            if (popupElement) {
                return;
            }

            // 2. Active connection mode: this click commits, opens the node search or cancels
            if (this.edgeDrag.mode === 'active') {
                event.preventDefault();
                event.stopPropagation();
                const pin = target.closest('.connection-pin');
                if (pin && !('pinGhost' in pin.dataset)) {
                    this._commitConnection(pin);
                } else if (!pin && this.edgeDrag.nearestCompatiblePin) {
                    // Clicked empty canvas but a suggestion is active — commit to it
                    this._commitConnection(null);
                } else if (!pin && !target.closest('[data-node-id]')
                        && this._allows(GraphEvents.UserInteractions.NODE_SEARCH_CANVAS)) {
                    // Clicked empty canvas with no suggestion: the node search opens there, as
                    // Shift+A opens it. A picked node is wired to the drag; closing the search
                    // resumes the drag, and Escape then cancels it.
                    this._handleNodeSearchRequest({ x: event.clientX, y: event.clientY });
                } else {
                    this._returnToIdleEdge();
                }
                return;
            }

            // 3. Check for connection pin — start a new connection drag
            const pin = target.closest('.connection-pin');
            if (pin) {
                if ('pinGhost' in pin.dataset) return;
                // Saves a drag the server would refuse: a stage draws only on-stage edges.
                if (this.$el.hasAttribute('data-hw-stage') && !('pinOnStage' in pin.dataset)) return;
                event.preventDefault();
                event.stopPropagation();
                this._enterActiveEdge(pin);
                return;
            }

            const clickTime = Date.now();
            this.selectionState.lastClickTime = clickTime;

            // 4. Check for interactive widgets (but NOT drag handles)
            if (this._isInteractiveWidgetElement(target)) {
                return;
            }

            // 5. Check for elements that can be dragged (nodes)
            const draggableElement = this._findDraggableElement(target);
            if (draggableElement) {
                // Below edit a press on a card or edge arms a click that selects and drags
                // nothing; an element whose stamp (.hw-requires) the level mode satisfies keeps its press.
                const keepsPress = !this.editing && this._stampsSatisfied(target);
                if (keepsPress) return;
                this._startUnifiedDrag(event, draggableElement);
                return;
            }

            // 6. Start box selection on empty canvas
            this._startBoxSelection(event);
        },

        handleMouseMove(e) {
            this.edgeDrag.lastMousePos = { x: e.clientX, y: e.clientY };
            this._lastPointerClient = { x: e.clientX, y: e.clientY };

            // Hand the resize grips' hit area back to any pin under the cursor.
            // Runs before the early returns below: it must settle while the
            // pointer merely HOVERS, since by mousedown it is already too late.
            this._syncGripPassthrough(e);

            if (this.boxSelectionState.isActive) {
                this._updateBoxSelection(e);
                return;
            }

            if (this.edgeDrag.mode === 'active' && this.edgeDrag.previewPath) {
                this._handleEdgeDragMove(e);
                return;
            }

            if (this.dragState.isDragging) {
                this._handleUnifiedDragMove(e);
                return;
            }
        },

        handleMouseUp(e) {
            // Invalidate cached container rect at gesture end
            this._cachedNodeContainerRect = null;

            if (this.boxSelectionState.isActive) {
                this._endBoxSelection(e);
                return;
            }

            if (this.dragState.isDragging) {
                this._handleUnifiedDragEnd(e);
                return;
            }
        },

        handleKeyDown(e) {
            // A paused drag belongs to the menu or search open over it: Escape closes that,
            // and its close resumes the drag. Only a drag following the pointer is cancelled.
            if (e.key === 'Escape' && this.edgeDrag.mode === 'active') {
                this._returnToIdleEdge();
            }
        },

        // =============================================================================
        // CONTEXT MENU & REMOVAL SYSTEM
        // =============================================================================

        handleCanvasClick(event) {
            // All click handling is done in handleMouseDown/Up
            return;
        },

        handleDoubleClick(event) {
            if (!this._allows(GraphEvents.UserInteractions.ENTER_GROUP)) return;
            const target = event.target;
            const card = target.closest('[data-node-enterable]');
            if (!card || !card.dataset.nodeId) {
                return;
            }
            if (this._isInteractiveWidgetElement(target) || target.closest('[data-pin-id], [data-port-id]')) {
                return;
            }
            this.emitCanvasEvent(EventCreators.createEnterGroup(card.dataset.nodeId));
        },

        handleContextMenu(event) {
            event.preventDefault();
            // A refused right-click keeps the selection as it is and opens no menu, native or ours.
            if (!this._allows(GraphEvents.UserInteractions.CONTEXT_MENU_SELECTED)) return;

            const clientX = event.clientX;
            const clientY = event.clientY;
            const target = event.target;


            // ── 1. Declarative: an element annotated with a surface id ──────
            // One attribute, so closest() makes the INNERMOST annotation win
            // (the old priority-ordered port/custom pair let an outer marker
            // beat a nearer one). The surface is the library's to declare;
            // an id resolving to nothing opens nothing and logs, Python-side.
            const surfaceEl = target.closest('[data-hw-menu-surface-id]');
            if (surfaceEl) {
                const surfaceId = surfaceEl.getAttribute('data-hw-menu-surface-id');
                const nodeAncestor = surfaceEl.closest('[data-node-id]');
                const nodeId = nodeAncestor ? nodeAncestor.dataset.nodeId : '';
                if (surfaceId) {
                    const canvasCoords = this._transformScreenToSVG(clientX, clientY);
                    this.emitCanvasEvent(EventCreators.createContextMenuSurface(
                        clientX, clientY, canvasCoords.x, canvasCoords.y, nodeId, surfaceId
                    ));
                    return;
                }
            }

            // ── 2. Structural: a pin ────────────────────────────────────────
            // render_pin emits data-pin-id on every pin from every skin, so
            // this is a structural detector exactly parallel to node and edge
            // — and which surface a pin opens is the framework's decision, not
            // the skin's. Checked BEFORE the node branch, since a pin sits
            // inside a node and would otherwise be swallowed by it.
            // data-port-id is accepted as an alias; nothing in-tree emits it.
            // A ghost pin is a fallback anchor, not a port: its id names no
            // entry in node.ports, so it is no menu target.
            const pinElement = target.closest(
                '[data-pin-id]:not([data-pin-ghost]), [data-port-id]'
            );
            if (pinElement) {
                const portId = pinElement.dataset.pinId || pinElement.dataset.portId || '';
                const nodeAncestor = pinElement.closest('[data-node-id]');
                const nodeId = nodeAncestor ? nodeAncestor.dataset.nodeId : '';
                if (portId && nodeId) {
                    const canvasCoords = this._transformScreenToSVG(clientX, clientY);
                    this.emitCanvasEvent(EventCreators.createContextMenuPort(
                        clientX, clientY, canvasCoords.x, canvasCoords.y, nodeId, portId
                    ));
                    return;
                }
            }

            // ── 3. Structural: a node ───────────────────────────────────────
            const nodeElement = target.closest('[data-node-id]');
            
            // Check for connection
            let edgeElement = null;
            let edge_id = null;

            if (target.tagName === 'path' && target.getAttribute('data-edge-id')) {
                edge_id = target.getAttribute('data-edge-id');
                edgeElement = target;
            } else if (!nodeElement) {
                // Only worth scanning when no node was hit: the node branch below
                // wins over the edge branch regardless, so on a node the whole
                // stroke walk is discarded work — and it is not cheap. Each miss
                // costs getTotalLength + up to hundreds of getPointAtLength
                // samples, so on a graph with ~1300 edges an unguarded scan
                // blocked the main thread for seconds before the menu opened.
                //
                // Always query the SVG ref directly — target may be the canvas div
                // itself when the click misses all path elements.
                const svg = this.$refs.svg;
                if (svg) {
                    const paths = svg.querySelectorAll('path[data-edge-id]');
                    const clickPoint = { x: clientX, y: clientY };
                    for (const path of paths) {
                        if (this._isPointNearStroke(path, clickPoint, this.edgeHitPadding)) {
                            edgeElement = path;
                            edge_id = path.getAttribute('data-edge-id');
                            break;
                        }
                    }
                }
            }

            const canvasCoords = this._transformScreenToSVG(clientX, clientY);

            if (nodeElement) {
                const nodeId = nodeElement.dataset.nodeId;
                // Replace-then-act: if the right-clicked node is outside the
                // current selection, replace the selection with just this node
                // and tell Python before opening the menu. If it is already in
                // the selection (incl. a lone selected node), leave selection
                // intact. Either way the menu is always the unified selection
                // menu — there is no separate single-node menu.
                if (!this.selectionState.selectedNodes.has(nodeId)) {
                    this._setSelectionState([nodeId], []);
                    this.emitCanvasEvent(EventCreators.createSelectionChanged(
                        [nodeId], []
                    ));
                }
                this.emitCanvasEvent(EventCreators.createContextMenuSelected(
                    clientX, clientY, canvasCoords.x, canvasCoords.y,
                    Array.from(this.selectionState.selectedNodes),
                    Array.from(this.selectionState.selectedEdges)
                ));
            } else if (edgeElement && edge_id) {
                const isEdgeSelected = this.selectionState.selectedEdges.has(edge_id);
                const hasMultipleSelected = this.selectionState.selectedNodes.size > 0 || this.selectionState.selectedEdges.size > 1;
                
                if (isEdgeSelected && hasMultipleSelected) {
                    this.emitCanvasEvent(EventCreators.createContextMenuSelected(
                        clientX, clientY, canvasCoords.x, canvasCoords.y,
                        Array.from(this.selectionState.selectedNodes),
                        Array.from(this.selectionState.selectedEdges)
                    ));
                } else {
                    // Replace-then-act, as for a node: the edge menu always concerns
                    // a selection of exactly this edge, which the Style flyout reads.
                    if (!isEdgeSelected) {
                        this._clearSelection();
                        this._selectElement('edge', edge_id, false);
                        this._setActive('edge', edge_id);
                        this._emitSelectionChanged();
                    }
                    // Determine which end of the edge was closer to the click point,
                    // measured to each end's pin centre (a missing port's end is
                    // measured to the node's ghost pin). Ends are drawn at the pin
                    // edges, but the centre picks the same nearer end.
                    const edgeInfo = this.edgePaths.get(edge_id);
                    let atSinkEnd = false;
                    if (edgeInfo) {
                        const outletPin = this._drawnPin(edgeInfo.outletNodeId, edgeInfo.outletPinUUID, edgeInfo.outletPinFallback);
                        const inletPin  = this._drawnPin(edgeInfo.inletNodeId, edgeInfo.inletPinUUID, edgeInfo.inletPinFallback);
                        if (outletPin && inletPin) {
                            const op = this._getPinPosition(outletPin);
                            const ip = this._getPinPosition(inletPin);
                            const dOut = (op.x - canvasCoords.x) ** 2 + (op.y - canvasCoords.y) ** 2;
                            const dIn  = (ip.x - canvasCoords.x) ** 2 + (ip.y - canvasCoords.y) ** 2;
                            atSinkEnd = dIn < dOut;
                        }
                    }
                    this.emitCanvasEvent(EventCreators.createContextMenuEdge(
                        clientX, clientY, canvasCoords.x, canvasCoords.y, edge_id, atSinkEnd
                    ));
                }
            } else {

                const p = this._pausePendingConnection();
                this.emitCanvasEvent(EventCreators.createContextMenuCanvas(
                    clientX, clientY, canvasCoords.x, canvasCoords.y,
                    p.pinId, p.nodeId, p.pinDir, p.wire, p.dataType
                ));
            }
        },

        /**
         * The connection being dragged, if any, for a menu or search that may wire a new node to it.
         * An active drag is paused here; the server resumes or cancels it when the menu closes.
         * All fields are '' when no drag is active.
         */
        _pausePendingConnection() {
            const p = { pinId: '', nodeId: '', pinDir: '', wire: '', dataType: '' };
            if (this.edgeDrag.mode === 'active' && this.edgeDrag.anchorPin) {
                const sp = this.edgeDrag.anchorPin.dataset;
                p.pinId = sp.pinId || '';
                p.nodeId = sp.nodeId || '';
                // A reconnect's anchor role outranks its pin's dir: a swinglet's dir is 'swinglet'.
                p.pinDir = this.edgeDrag.anchorEnd || sp.pinDir || '';
                p.wire = sp.pinWire || '';
                p.dataType = sp.pinDataType || '';
                this._enterPausedEdge();
            }
            return p;
        },

        /**
         * Open the node search: at `point` (screen coords) when given, as a click mid-drag does;
         * otherwise, answering the server's request (Shift+A), at the pointer when it is inside
         * the viewport, else the viewport's centre (keyboard Paste's rule). It carries the
         * connection being dragged, if any.
         */
        _handleNodeSearchRequest(point = null) {
            if (!this._allows(GraphEvents.UserInteractions.NODE_SEARCH_CANVAS)) return;
            const viewport = this.$el.closest('.zoom-pan-container');
            if (!viewport) return;
            const r = viewport.getBoundingClientRect();
            const ptr = point || this._lastPointerClient;
            const inside = ptr && ptr.x >= r.left && ptr.x <= r.right && ptr.y >= r.top && ptr.y <= r.bottom;
            const at = inside ? ptr : { x: r.left + r.width / 2, y: r.top + r.height / 2 };
            const canvasCoords = this._transformScreenToSVG(at.x, at.y);
            const p = this._pausePendingConnection();
            this.emitCanvasEvent(EventCreators.createNodeSearchCanvas(
                at.x, at.y, canvasCoords.x, canvasCoords.y,
                p.pinId, p.nodeId, p.pinDir, p.wire, p.dataType
            ));
        },

        /**
         * True if `point` (screen coords) is within `tolerance` pixels of the
         * actual path stroke. Uses SVGPathElement.getPointAtLength() to sample
         * the curve at fixed intervals — far more accurate than bounding-box
         * testing for curved bezier edges.
         */
        _isPointNearStroke(pathElement, point, tolerance = 8) {
            try {
                const svgEl = pathElement.ownerSVGElement;
                if (!svgEl) return false;
                // The screen CTM is a property of the SVG, not of the sample, so
                // it is hoisted: it used to be re-read on every point, and it is
                // the layout-forcing read in this loop.
                const ctm = svgEl.getScreenCTM();
                if (!ctm) return false;

                // Bounding-box reject before any sampling. getBBox is one read
                // per path against the sampling loop's many, and on a click that
                // hits no edge — the common case, canvas background — it rejects
                // essentially every path in the graph.
                const bbox = pathElement.getBBox();
                const pt = svgEl.createSVGPoint();
                pt.x = bbox.x;
                pt.y = bbox.y;
                const topLeft = pt.matrixTransform(ctm);
                pt.x = bbox.x + bbox.width;
                pt.y = bbox.y + bbox.height;
                const bottomRight = pt.matrixTransform(ctm);
                // The transform may flip either axis, so normalise rather than
                // assuming topLeft stays top-left.
                const minX = Math.min(topLeft.x, bottomRight.x) - tolerance;
                const maxX = Math.max(topLeft.x, bottomRight.x) + tolerance;
                const minY = Math.min(topLeft.y, bottomRight.y) - tolerance;
                const maxY = Math.max(topLeft.y, bottomRight.y) + tolerance;
                if (point.x < minX || point.x > maxX || point.y < minY || point.y > maxY) {
                    return false;
                }

                const totalLength = pathElement.getTotalLength();
                if (totalLength === 0) return false;
                const steps = Math.max(20, Math.floor(totalLength / 10));
                for (let i = 0; i <= steps; i++) {
                    const p = pathElement.getPointAtLength((i / steps) * totalLength);
                    // getPointAtLength returns SVG user-space coords; convert to screen
                    pt.x = p.x;
                    pt.y = p.y;
                    const screen = pt.matrixTransform(ctm);
                    const dx = screen.x - point.x;
                    const dy = screen.y - point.y;
                    if (dx * dx + dy * dy <= tolerance * tolerance) return true;
                }
                return false;
            } catch (e) {
                console.warn('Error checking point near stroke:', e);
                return false;
            }
        },

        _getSelectedElementsForRemoval() {
            const elements = [];
            
            // Add selected nodes
            this.selectionState.selectedNodes.forEach(nodeId => {
                elements.push({ type: 'node', id: nodeId });
            });
            
            // Add selected connections
            this.selectionState.selectedEdges.forEach(edge_id => {
                elements.push({ type: 'edge', id: edge_id });
            });
            
            return elements;
        },

        // =============================================================================
        // UNIFIED DRAG SYSTEM
        // =============================================================================

        _findDraggableElement(target) {
            // Check for node
            const nodeElement = target.closest('[data-node-id]');
            if (nodeElement && !target.closest('.connection-pin')) {
                return {
                    type: 'node',
                    id: nodeElement.dataset.nodeId,
                    element: nodeElement
                };
            }

            // Check for connection
            const edgeElement = target.closest('path[data-edge-id]');
            if (edgeElement) {
                return {
                    type: 'edge',
                    id: edgeElement.getAttribute('data-edge-id'),
                    element: edgeElement
                };
            }

            return null;
        },

        _startUnifiedDrag(e, draggedElement) {
            e.preventDefault();
            e.stopPropagation();

            console.log('Starting unified drag for:', draggedElement.type, draggedElement.id);

            this.dragState.isDragging = true;
            this._emitSelectionBoundsHide();
            this.dragState.startMousePos = { x: e.clientX, y: e.clientY };
            this.dragState.hasActuallyMoved = false;

            // Store mouse down event for selection handling
            this.dragState.mouseDownEvent = {
                shiftKey: e.shiftKey,
                elementType: draggedElement.type,
                elementId: draggedElement.id
            };

            // Determine what elements to drag; a refused drag moves nothing.
            this.dragState.draggedElements = this._allows(GraphEvents.UserInteractions.USER_DRAG_START)
                ? this._getDraggedElements(draggedElement, e.shiftKey)
                : [];

            // Store initial positions for all dragged elements.
            // If snap is on, round to the nearest sub-grid point so any
            // pre-existing misalignment is absorbed once at drag start.
            const subSize = this.snapToGrid ? this.gridSize / this.gridSubdivisions : 0;
            const snapPos = (v) => subSize > 0 ? Math.round(v / subSize) * subSize : v;
            this.dragState.startPositions.clear();
            this.dragState.draggedElements.forEach(element => {
                if (element.type === 'node') {
                    const nodeElement = element.element;
                    const currentLeft = parseInt(nodeElement.style.left) || 0;
                    const currentTop = parseInt(nodeElement.style.top) || 0;
                    this.dragState.startPositions.set(element.id, {
                        x: snapPos(currentLeft),
                        y: snapPos(currentTop),
                    });
                }
            });

            // Calculate drag offset for the primary element, when it is dragged at all
            const nodePos = this.dragState.startPositions.get(draggedElement.id);
            if (draggedElement.type === 'node' && nodePos) {
                this.dragState.dragOffset = {
                    x: e.clientX - nodePos.x,
                    y: e.clientY - nodePos.y
                };
            }
        },

        /** True when the node carries props.locked (stamped by UINode). */
        _isNodeLocked(nodeElement) {
            return !!nodeElement && nodeElement.hasAttribute('data-node-props-locked');
        },

        _getDraggedElements(primaryElement, isShiftClick) {
            const elements = [];

            if (primaryElement.type === 'node') {
                const nodeId = primaryElement.id;
                const isNodeSelected = this.selectionState.selectedNodes.has(nodeId);
                const hasMultipleNodesSelected = this.selectionState.selectedNodes.size > 1;

                if (isNodeSelected && hasMultipleNodesSelected && !isShiftClick) {
                    // Drag all selected nodes
                    this.selectionState.selectedNodes.forEach(selectedNodeId => {
                        const nodeElement = this._ownNode(selectedNodeId);
                        if (nodeElement) {
                            elements.push({
                                type: 'node',
                                id: selectedNodeId,
                                element: nodeElement
                            });
                        }
                    });
                } else {
                    // Drag only this node
                    elements.push(primaryElement);
                }
            }
            // Note: Edges can't be dragged, so we only handle nodes

            // Locked nodes are dropped from the drag set. In practice this
            // only ever fires for a lone locked node grabbed directly: a
            // locked node cannot enter a multi-selection (see
            // _findNodesInRectangle and _shiftWouldMixWithLocked), so a group
            // drag never contains one and never splits apart mid-gesture.
            //
            // Filtering HERE, before startPositions are taken, is what makes
            // the node refuse to move at all rather than move and snap back on
            // the next redraw — the reason this guard is client-side.
            return elements.filter(el => el.type !== 'node' || !this._isNodeLocked(el.element));
        },

        _handleUnifiedDragMove(e) {
            // Calculate mouse movement
            const mouseDeltaX = e.clientX - this.dragState.startMousePos.x;
            const mouseDeltaY = e.clientY - this.dragState.startMousePos.y;
            const distance = Math.sqrt(mouseDeltaX * mouseDeltaX + mouseDeltaY * mouseDeltaY);

            if (!this.dragState.hasActuallyMoved && distance > this.dragState.dragThreshold) {
                this.dragState.hasActuallyMoved = true;

                // A confirmed drag (not a plain click) moves pins, so clear any
                // magnify now. Doing this here rather than on mousedown means a
                // plain click leaves the hovered node magnified — clicking a
                // magnified node no longer shrinks it permanently.
                this._clearAllMagnified();

                // Empty when the press was refused: a mode rise mid-press does not start a drag.
                if (this.dragState.draggedElements.length > 0
                    && this._allows(GraphEvents.UserInteractions.USER_DRAG_START)) {
                    this.emitCanvasEvent(EventCreators.createUserDragStart(
                        this._extractNodeIds(this.dragState.draggedElements)
                    ));
                }

                // Add visual feedback
                this.dragState.draggedElements.forEach(element => {
                    if (element.type === 'node') {
                        this._setCardStyle(element.element, 'cursor', 'grabbing');
                        element.element.classList.add('dragging-node');
                    }
                });
            }

            if (!this.dragState.hasActuallyMoved) return;

            // Apply movement to all dragged elements
            const zoomFactor = this.zoomState.zoom || 1;
            const canvasDeltaX = mouseDeltaX / zoomFactor;
            const canvasDeltaY = mouseDeltaY / zoomFactor;
            const subSz = this.snapToGrid ? this.gridSize / this.gridSubdivisions : 0;
            const snap = (v) => subSz > 0 ? Math.round(v / subSz) * subSz : v;

            this.dragState.draggedElements.forEach(element => {
                if (element.type === 'node') {
                    const startPos = this.dragState.startPositions.get(element.id);
                    if (startPos) {
                        const newX = Math.max(this.originX, Math.min(snap(startPos.x + canvasDeltaX), this.canvasWidth - 100));
                        const newY = Math.max(this.originY, Math.min(snap(startPos.y + canvasDeltaY), this.canvasHeight - 100));

                        this._setCardStyle(element.element, 'left', `${newX}px`);
                        this._setCardStyle(element.element, 'top', `${newY}px`);
                        this._updateEdgesForNode(element.id);
                        // Keep the resize gadget glued to the node it tracks
                        // (the drag writes style directly — no observer fires).
                        if (this.resizeGadget.visible && this.resizeGadget.nodeId === element.id) {
                            this._fitResizeGadget();
                        }
                    }
                }
            });
        },

        _extractNodeIds(draggedElements) {
            return draggedElements
                .filter(element => element.type === 'node')
                .map(element => element.id);
        },

        _handleUnifiedDragEnd(e) {
            console.log('Ending unified drag, hasActuallyMoved:', this.dragState.hasActuallyMoved);

            // A press that moved but dragged nothing (below edit) is still a click.
            if (this.dragState.hasActuallyMoved && this.dragState.draggedElements.length > 0) {
                // Remove visual feedback
                this.dragState.draggedElements.forEach(element => {
                    if (element.type === 'node') {
                        this._setCardStyle(element.element, 'cursor', 'grab');
                        element.element.classList.remove('dragging-node');
                    }
                });

                // Emit unified drag update with absolute snapped positions.
                const positions = {};
                this.dragState.draggedElements.forEach(element => {
                    if (element.type === 'node') {
                        positions[element.id] = {
                            x: parseFloat(element.element.style.left) || 0,
                            y: parseFloat(element.element.style.top)  || 0,
                        };
                    }
                });
                this.emitCanvasEvent(EventCreators.createUserDragUpdate(positions));

                // Emit unified drag end event
                this.emitCanvasEvent(EventCreators.createUserDragEnd(
                    this._extractNodeIds(this.dragState.draggedElements)
                ));
            } else {
                // This was a click - handle selection
                if (this.dragState.mouseDownEvent) {
                    this._handleElementSelection(
                        this.dragState.mouseDownEvent.shiftKey,
                        this.dragState.mouseDownEvent.elementType,
                        this.dragState.mouseDownEvent.elementId
                    );
                }
            }

            // Reset drag state
            this.dragState.isDragging = false;
            // Only re-emit bounds after a real drag (click path already emits via
            // _handleElementSelection → _emitSelectionChanged → _emitSelectionBounds).
            if (this.dragState.hasActuallyMoved) {
                this._emitSelectionBounds();
            }
            this.dragState.draggedElements = [];
            this.dragState.startMousePos = { x: 0, y: 0 };
            this.dragState.startPositions.clear();
            this.dragState.dragOffset = { x: 0, y: 0 };
            this.dragState.hasActuallyMoved = false;
            this.dragState.mouseDownEvent = null;
        },

        _serializeDraggedElements(elements) {
            return elements.map(element => ({
                type: element.type,
                id: element.id
            }));
        },

        // =============================================================================
        // UNIFIED SELECTION SYSTEM
        // =============================================================================

        _setActive(kind, id) {
            // Clear the previous active element's highlight (could be either kind).
            const prev = this.selectionState.activeElement;
            if (prev) {
                if (prev.kind === 'node') this._updateNodeVisualActive(prev.id, false);
                else if (prev.kind === 'edge') this._updateEdgeVisualActive(prev.id, false);
            }
            if (kind && id) {
                this.selectionState.activeElement = { kind, id };
                if (kind === 'node') this._updateNodeVisualActive(id, true);
                else if (kind === 'edge') this._updateEdgeVisualActive(id, true);
            } else {
                this.selectionState.activeElement = null;
            }
        },

        /** True if a locked node is in the way of extending the selection.
         *
         *  The Miro rule, both directions: a locked node never joins a
         *  multi-selection, and a selected locked node never gains company.
         *  Selecting one ALONE stays possible — the properties panel is the
         *  only way to unlock it, so a lock that could not be clicked would be
         *  a trap.
         */
        _shiftWouldMixWithLocked(elementType, elementId) {
            if (elementType === 'node') {
                const el = this._ownNode(elementId);
                // Adding a locked node to an existing selection.
                if (this._isNodeLocked(el) && this._selectionSize() > 0) return true;
            }
            // Adding anything to a selection that is a lone locked node.
            for (const id of this.selectionState.selectedNodes) {
                if (id === elementId && elementType === 'node') continue;
                if (this._isNodeLocked(this._ownNode(id))) return true;
            }
            return false;
        },

        _selectionSize() {
            return this.selectionState.selectedNodes.size + this.selectionState.selectedEdges.size;
        },

        _handleElementSelection(isShiftClick, elementType, elementId) {
            console.log(`Element clicked: ${elementType}:${elementId}, shift: ${isShiftClick}`);

            const active = this.selectionState.activeElement;
            const isActive = active && active.kind === elementType && active.id === elementId;
            const isSelected = this._isElementSelected(elementType, elementId);

            // A shift-click that would mix a locked node with anything else
            // degrades to a plain click: the target becomes the whole
            // selection rather than joining one. Refusing outright would leave
            // the user shift-clicking with nothing happening and no reason on
            // screen; replacing keeps the gesture productive.
            if (isShiftClick && !isActive && this._shiftWouldMixWithLocked(elementType, elementId)) {
                isShiftClick = false;
            }

            if (isShiftClick) {
                if (isActive) {
                    // Shift-click the active element -> deselect it; active -> none.
                    this._deSelectElement(elementType, elementId);
                    this._setActive('', '');
                } else if (isSelected) {
                    // Selected but not active -> promote (selection unchanged).
                    this._setActive(elementType, elementId);
                } else {
                    // Not selected -> add and make active.
                    this._selectElement(elementType, elementId, true);
                    this._setActive(elementType, elementId);
                }
            } else {
                // Plain click: replace selection with this one element; it is active.
                this._clearSelection();
                this._selectElement(elementType, elementId, false);
                this._setActive(elementType, elementId);
            }

            this._emitSelectionChanged();
        },

        _selectElement(elementType, elementId, multiSelect = false) {
            if (!multiSelect) {
                this._clearSelection();
            }

            if (elementType === 'node') {
                this.selectionState.selectedNodes.add(elementId);
                this._updateNodeVisualSelection(elementId, true);
                this._scheduleEdgeUpdates(elementId, null, 300);
            } else if (elementType === 'edge') {
                this.selectionState.selectedEdges.add(elementId);
                this._updateEdgeVisualSelection(elementId, true);
            }

            console.log(`🎯 Selected ${elementType}: ${elementId}`);
        },

        _deSelectElement(elementType, elementId) {
            if (elementType === 'node') {
                this.selectionState.selectedNodes.delete(elementId);
                this._updateNodeVisualSelection(elementId, false);
                this._scheduleEdgeUpdates(elementId, null, 300);
            } else if (elementType === 'edge') {
                this.selectionState.selectedEdges.delete(elementId);
                this._updateEdgeVisualSelection(elementId, false);
            }

            console.log(`🎯 Deselected ${elementType}: ${elementId}`);
        },

        _isElementSelected(elementType, elementId) {
            if (elementType === 'node') {
                return this.selectionState.selectedNodes.has(elementId);
            } else if (elementType === 'edge') {
                return this.selectionState.selectedEdges.has(elementId);
            }
            return false;
        },

        _clearSelection() {
            const previouslySelectedNodes = Array.from(this.selectionState.selectedNodes);

            this.selectionState.selectedNodes.forEach(nodeId => {
                this._updateNodeVisualSelection(nodeId, false);
            });

            this.selectionState.selectedEdges.forEach(edge_id => {
                this._updateEdgeVisualSelection(edge_id, false);
            });

            this.selectionState.selectedNodes.clear();
            this.selectionState.selectedEdges.clear();

            previouslySelectedNodes.forEach(nodeId => {
                this._scheduleEdgeUpdates(nodeId, null, 300);
            });

            // Clear the active primary too.
            if (this.selectionState.activeElement) {
                const a = this.selectionState.activeElement;
                if (a.kind === 'node') this._updateNodeVisualActive(a.id, false);
                else if (a.kind === 'edge') this._updateEdgeVisualActive(a.id, false);
                this.selectionState.activeElement = null;
            }

            console.log('🎯 Cleared all selections');
        },

        _emitSelectionChanged() {
            const a = this.selectionState.activeElement;
            const activeNodeId = a && a.kind === 'node' ? a.id : '';
            const activeEdgeId = a && a.kind === 'edge' ? a.id : '';
            this.emitCanvasEvent(EventCreators.createSelectionChanged(
                Array.from(this.selectionState.selectedNodes),
                Array.from(this.selectionState.selectedEdges),
                activeNodeId,
                activeEdgeId
            ));
            this._emitSelectionBounds();
            // Local (interactive) selection path — refit the resize gadget. The
            // programmatic path refits from _syncSelections. The gadget's own
            // "exactly one node" guard keeps this correct for any selection size.
            this._fitResizeGadget();
        },

        /** The visible viewport rect of the ZoomPanContainer (overflow:hidden),
         *  which is the true clip boundary for the canvas. Falls back to null
         *  if the zoom container ID is not set or the element is not found. */
        _getViewportRect() {
            if (!this.zoomContainerId) return null;
            const el = document.getElementById(this.zoomContainerId);
            return el ? el.getBoundingClientRect() : null;
        },

        /** Screen-space bounding box (CSS px, viewport-relative) of all
         *  currently selected nodes. Returns null if nothing selected or no
         *  rects resolvable. Edges-only selections fall back to null (toolbar hides). */
        _computeSelectionScreenBounds() {
            const ids = Array.from(this.selectionState.selectedNodes);
            const edgeIds = Array.from(this.selectionState.selectedEdges);
            if (ids.length === 0 && edgeIds.length === 0) return null;

            let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
            const include = (r) => {
                if (r.left < left) left = r.left;
                if (r.top < top) top = r.top;
                if (r.right > right) right = r.right;
                if (r.bottom > bottom) bottom = r.bottom;
            };
            for (const nodeId of ids) {
                const el = this.$refs.nodeContainer
                    ? this.$refs.nodeContainer.querySelector(`[data-node-id="${nodeId}"]`)
                    : null;
                if (el) include(el.getBoundingClientRect());
            }
            // An edge counts by its drawn curve, so an edges-only selection anchors the toolbar too.
            for (const edgeId of edgeIds) {
                const info = this.edgePaths.get(edgeId);
                if (info && info.path) include(info.path.getBoundingClientRect());
            }
            if (left === Infinity) return null;

            // Hide if the selection is entirely outside the visible viewport.
            const v = this._getViewportRect();
            if (v) {
                const intersects = left < v.right && right > v.left
                    && top < v.bottom && bottom > v.top;
                if (!intersects) return null;
            }

            return { left, top, right, bottom };
        },

        _emitSelectionBounds() {
            const b = this._computeSelectionScreenBounds();
            if (!b) {
                this.emitCanvasEvent(EventCreators.createSelectionBoundsHide());
                return;
            }

            // Hide if the toolbar's anchor point would land outside the viewport.
            // Mirrors the Python formula: center_x=(l+r)/2, pos_y=max(0,top-12-44).
            // Pure geometry, no Python round-trip.
            const v = this._getViewportRect();
            if (v) {
                const toolbarX = (b.left + b.right) / 2;
                const toolbarY = Math.max(0, b.top - 12 - 44);
                if (toolbarX < v.left || toolbarX > v.right
                        || toolbarY < v.top || toolbarY > v.bottom) {
                    this.emitCanvasEvent(EventCreators.createSelectionBoundsHide());
                    return;
                }
            }

            this.emitCanvasEvent(EventCreators.createSelectionBounds(
                b.left, b.top, b.right, b.bottom
            ));
        },

        _emitSelectionBoundsHide() {
            this.emitCanvasEvent(EventCreators.createSelectionBoundsHide());
        },

        // =============================================================================
        // BOX SELECTION SYSTEM
        // =============================================================================

        _startBoxSelection(e) {
            e.preventDefault();
            e.stopPropagation();
            console.log('🔲 Starting box selection');

            const canvasPos = this._transformScreenToCanvas(e.clientX, e.clientY);
            
            this.boxSelectionState.isActive = true;
            this.boxSelectionState.startPos = canvasPos;
            this.boxSelectionState.currentPos = canvasPos;

            if (!e.shiftKey) {
                this._clearSelection();
            }
        },

        _updateBoxSelection(e) {
            if (!this.boxSelectionState.isActive) return;

            const canvasPos = this._transformScreenToCanvas(e.clientX, e.clientY);
            this.boxSelectionState.currentPos = canvasPos;

            this._updateBoxSelectionTargets(e.shiftKey);
        },

        _endBoxSelection(e) {
            console.log('🔲 Ending box selection');

            if (!this.boxSelectionState.isActive) return;

            e.preventDefault();
            e.stopPropagation();

            this._updateBoxSelectionTargets(e.shiftKey);

            this.boxSelectionState.isActive = false;
            this.boxSelectionState.startPos = { x: 0, y: 0 };
            this.boxSelectionState.currentPos = { x: 0, y: 0 };

            // Bulk selection has no primary element.
            this._setActive('', '');
            this._emitSelectionChanged();
        },

        /** End a box selection without selecting anything, and tell no one: the server already refuses it. */
        _cancelBoxSelection() {
            this.boxSelectionState.isActive = false;
            this.boxSelectionState.startPos = { x: 0, y: 0 };
            this.boxSelectionState.currentPos = { x: 0, y: 0 };
            this._clearSelection();
        },

        _updateBoxSelectionTargets(multiSelect) {
            const selectionRect = this._getSelectionRectangle();
            
            const intersectingNodes = this._findNodesInRectangle(selectionRect);
            const intersectingEdges = this._findEdgesInRectangle(selectionRect);

            if (multiSelect) {
                intersectingNodes.forEach(nodeId => {
                    this.selectionState.selectedNodes.add(nodeId);
                    this._updateNodeVisualSelection(nodeId, true);
                });
                
                intersectingEdges.forEach(edge_id => {
                    this.selectionState.selectedEdges.add(edge_id);
                    this._updateEdgeVisualSelection(edge_id, true);
                });
            } else {
                this.selectionState.selectedNodes.forEach(nodeId => {
                    if (!intersectingNodes.includes(nodeId)) {
                        this._updateNodeVisualSelection(nodeId, false);
                    }
                });
                
                this.selectionState.selectedEdges.forEach(edge_id => {
                    if (!intersectingEdges.includes(edge_id)) {
                        this._updateEdgeVisualSelection(edge_id, false);
                    }
                });

                this.selectionState.selectedNodes.clear();
                this.selectionState.selectedEdges.clear();
                
                intersectingNodes.forEach(nodeId => {
                    this.selectionState.selectedNodes.add(nodeId);
                    this._updateNodeVisualSelection(nodeId, true);
                });
                
                intersectingEdges.forEach(edge_id => {
                    this.selectionState.selectedEdges.add(edge_id);
                    this._updateEdgeVisualSelection(edge_id, true);
                });
            }
        },

        _getSelectionRectangle() {
            const start = this.boxSelectionState.startPos;
            const current = this.boxSelectionState.currentPos;
            
            return {
                left: Math.min(start.x, current.x),
                top: Math.min(start.y, current.y),
                right: Math.max(start.x, current.x),
                bottom: Math.max(start.y, current.y),
                width: Math.abs(current.x - start.x),
                height: Math.abs(current.y - start.y)
            };
        },

        _findNodesInRectangle(rect) {
            const intersectingNodes = [];
            const nodeElements = this.$el.querySelectorAll('[data-node-id]');

            nodeElements.forEach(nodeElement => {
                const nodeId = nodeElement.dataset.nodeId;
                if (!nodeId) return;
                // Inside an Inset: an interior node's pin or badge, not a node of this canvas.
                if (nodeElement.closest('[data-hw-inset]')) return;

                // A locked node is not marquee-selectable (the Miro rule). It
                // is skipped HERE rather than filtered out of each command,
                // because a node that cannot enter a selection cannot be
                // dragged, deleted or folded by one — the protection falls out
                // of the selection model instead of being re-stated per verb.
                if (this._isNodeLocked(nodeElement)) return;

                const nodeRect = this._getNodeBoundingRect(nodeElement);

                if (this._rectanglesIntersect(rect, nodeRect)) {
                    intersectingNodes.push(nodeId);
                }
            });

            return intersectingNodes;
        },

        _findEdgesInRectangle(rect) {
            const intersectingEdges = [];

            // Samples the curve; a bezier's bounding box has empty corners.
            // A plain click is a zero-size rect and gets the hit area's
            // half-width as tolerance; a marquee gets none. The pad also
            // covers half the sampling step so a thin rect cannot fall
            // between two samples.
            const svg = this.$refs.svg;
            const ctm = svg && svg.getScreenCTM();
            const scale = (ctm && ctm.a) || this.zoomState.zoom || 1;
            const isClick = rect.width * scale < 3 && rect.height * scale < 3;
            const STEP = 8;
            const pad = (isClick ? (this.edgeHitPadding / 2) / scale : 0) + STEP / 2;
            const left = rect.left - pad, right = rect.right + pad;
            const top = rect.top - pad, bottom = rect.bottom + pad;

            this.edgePaths.forEach((edgeInfo, edge_id) => {
                try {
                    const path = edgeInfo.path;
                    const box = path.getBBox();
                    if (right < box.x || left > box.x + box.width
                        || bottom < box.y || top > box.y + box.height) {
                        return;
                    }
                    const total = path.getTotalLength();
                    const steps = Math.max(2, Math.ceil(total / STEP));
                    for (let i = 0; i <= steps; i++) {
                        const p = path.getPointAtLength((i / steps) * total);
                        if (p.x >= left && p.x <= right && p.y >= top && p.y <= bottom) {
                            intersectingEdges.push(edge_id);
                            return;
                        }
                    }
                } catch (e) {
                    console.warn('Error getting connection bounds for selection:', e);
                }
            });

            return intersectingEdges;
        },

        _getNodeBoundingRect(nodeElement) {
            const style = nodeElement.style;
            const left = parseInt(style.left) || 0;
            const top = parseInt(style.top) || 0;
            
            const width = nodeElement.offsetWidth || 100;
            const height = nodeElement.offsetHeight || 50;
            
            return {
                left: left,
                top: top,
                right: left + width,
                bottom: top + height
            };
        },

        _rectanglesIntersect(rect1, rect2) {
            return !(rect1.right < rect2.left || 
                    rect1.left > rect2.right || 
                    rect1.bottom < rect2.top || 
                    rect1.top > rect2.bottom);
        },

        _getNodeContainerRect() {
            if (!this._cachedNodeContainerRect) {
                this._cachedNodeContainerRect = this.$refs.nodeContainer.getBoundingClientRect();
            }
            return this._cachedNodeContainerRect;
        },

        _transformScreenToCanvas(clientX, clientY) {
            const containerRect = this._getNodeContainerRect();
            const { zoom } = this.zoomState;

            const x = (clientX - containerRect.left) / zoom;
            const y = (clientY - containerRect.top) / zoom;

            return { x, y };
        },


        // =============================================================================
        // CONNECTION DRAG STATE MACHINE
        // States: 'idle' → 'active' → 'paused' → 'active' (or 'idle')
        // =============================================================================

        /**
         * Return the live anchor-pin element, re-resolving by id if the held
         * reference has gone stale.
         *
         * During a drag (especially a reconnect) the anchor node's DOM can be
         * rebuilt by a redraw/validation sync. That detaches the element we
         * captured in `_enterActiveEdge`; `getBoundingClientRect()` on a
         * detached node returns zeros, which sent the anchor end of the preview
         * to the top-left of the canvas. Re-query by the stable pin id and
         * re-apply the active highlight the rebuild wiped.
         */
        _resolveAnchorPin() {
            const held = this.edgeDrag.anchorPin;
            if (held && held.isConnected) return held;
            if (!held || !held.id) return held;

            const fresh = this._liveById(held.id);
            if (!fresh) return held;  // node briefly gone; keep the old ref

            // Re-apply the active highlight lost when the element was rebuilt.
            fresh.style.boxShadow = '0 0 15px #4A90E2';
            // Compose with the layout rotation — a bare scale un-rotates a
            // vertical pin for the duration of the drag.
            fresh.style.transform = 'var(--hw-pin-rotate, ) scale(1.8)';
            fresh.style.zIndex = '10003';

            this.edgeDrag.anchorPin = fresh;
            return fresh;
        },

        /** Transition to active connection mode from a pin; `anchorEnd` is a reconnect's anchor role. */
        _enterActiveEdge(pin, anchorEnd = null) {
            if (!this._allows(GraphEvents.UserInteractions.EDGE_CREATED)) return;
            // A magnified node shifts pins; clear magnify before wiring an edge.
            this._clearAllMagnified();

            this.edgeDrag.mode = 'active';
            this.edgeDrag.anchorPin = pin;
            this.edgeDrag.anchorEnd = anchorEnd;
            this.edgeDrag.nearestCompatiblePin = null;

            // Pin geometry + per-pin validity, resolved once for the gesture.
            // Built lazily on the first move rather than here: entering the
            // mode should not pay for a graph-wide measure the user may never
            // need (a click that immediately cancels).
            this._pinIndex = null;
            this._pinIndexDirty = true;
            this._edgeDragStyled = new Set();

            // Create preview path, from the pin's edge like the edge it may become.
            const [dirX, dirY] = this._getPinDirectionVector(pin);
            const startPos = this._pinEdgePoint(pin, [dirX, dirY]);
            const pinColor = pin.dataset.pinColor || 'currentColor';

            // A resumed drag draws a fresh preview: drop the one drawn before the pause.
            if (this.edgeDrag.previewPath) this.edgeDrag.previewPath.remove();
            this.edgeDrag.previewPath = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            this.edgeDrag.previewPath.classList.add('hw-edge-preview');
            const initialPath = this._createBezierPath(startPos, startPos, [dirX, dirY], [-dirX, -dirY]);

            this.edgeDrag.previewPath.setAttribute('d', initialPath);
            this.edgeDrag.previewPath.setAttribute('stroke', pinColor);
            this.edgeDrag.previewPath.setAttribute('fill', 'none');
            this.edgeDrag.previewPath.setAttribute('stroke-dasharray', '4');
            this.edgeDrag.previewPath.style.pointerEvents = 'none';

            this.$refs.svg.appendChild(this.edgeDrag.previewPath);

            // Highlight anchor pin
            pin.style.boxShadow = '0 0 15px #4A90E2';
            pin.style.transform = 'var(--hw-pin-rotate, ) scale(1.8)';
            pin.style.zIndex = '10003';
        },

        /** Transition to paused mode (context menu open). Preview path stays frozen. */
        _enterPausedEdge() {
            this.edgeDrag.mode = 'paused';
            // Remove glow from anchor pin so it doesn't look active
            if (this.edgeDrag.anchorPin) {
                this.edgeDrag.anchorPin.style.boxShadow = '';
                this.edgeDrag.anchorPin.style.transform = '';
                this.edgeDrag.anchorPin.style.zIndex = '';
            }
            this._clearSuggestions();
            // Canvas-scoped sweep: runs once on a terminal transition, not per
            // mousemove, as the safety net for any pin the tracked set lost (a
            // redraw mid-gesture). Scoped to this canvas so a second mounted
            // canvas is never touched.
            this._clearConnectionPinClasses();
            if (this._edgeDragStyled) this._edgeDragStyled.clear();
        },

        /** Transition to idle — clean up all connection drag visuals. */
        _returnToIdleEdge() {
            // A target node may have magnified under the cursor during the drag
            // (suppression is lifted for edge-drag). Snap it back now so it
            // doesn't stay scaled up after the gesture ends (commit or cancel).
            this._clearAllMagnified();
            if (this.edgeDrag.previewPath) {
                this.edgeDrag.previewPath.remove();
                this.edgeDrag.previewPath = null;
            }
            if (this.edgeDrag.anchorPin) {
                this.edgeDrag.anchorPin.style.boxShadow = '';
                this.edgeDrag.anchorPin.style.transform = '';
                this.edgeDrag.anchorPin.style.zIndex = '';
            }
            this._clearSuggestions();
            this._clearConnectionPinClasses();
            this.edgeDrag.mode = 'idle';
            this.edgeDrag.anchorPin = null;
            this.edgeDrag.anchorEnd = null;
            this.edgeDrag.nearestCompatiblePin = null;
            this._pinIndex = null;
            this._pinIndexDirty = true;
            if (this._edgeDragStyled) this._edgeDragStyled.clear();
        },

        /**
         * Commit the in-progress connection to targetPin (or nearest suggestion).
         * Always returns to idle afterward.
         */
        _commitConnection(targetPin) {
            // Fall back to nearest suggestion when clicking empty canvas
            if (!targetPin && this.edgeDrag.nearestCompatiblePin) {
                targetPin = this.edgeDrag.nearestCompatiblePin;
            }

            // The anchor element may have been rebuilt during the drag; read the
            // live one so dataset and validity reflect the current DOM.
            const anchorPin = this._resolveAnchorPin();

            if (targetPin && this._isValidEdge(anchorPin, targetPin)) {
                const [outletEnd, inletEnd] = this._orientEdge(anchorPin, targetPin);
                const sourceData = outletEnd.dataset;
                const sinkData = inletEnd.dataset;

                if (!this._edgeExists(sourceData.nodeId, sourceData.pinId, sinkData.nodeId, sinkData.pinId)) {
                    this.emitCanvasEvent(EventCreators.createEdgeCreated(
                        sourceData.nodeId, sourceData.pinId, sinkData.nodeId, sinkData.pinId
                    ));
                }
            }
            this._returnToIdleEdge();
        },

        /** Rebuild the pin index that `_handleEdgeDragMove` reads.
         *
         *  Positions are CANVAS space, and that is what makes the cache worth
         *  having: canvas coords are invariant under pan and zoom (both cancel
         *  out in `_transformScreenToSVG`), so the common case during wiring —
         *  panning to reach a distant node — never invalidates it. Only real
         *  geometry changes do, and those all funnel through
         *  `_updateEdgesForNode`, which raises the dirty flag.
         *
         *  Validity is resolved here too: the anchor is fixed for the whole
         *  gesture, so `_isValidEdge` is a per-pin constant.
         */
        _rebuildPinIndex(anchorPin) {
            const index = [];
            this.$el.querySelectorAll('.connection-pin').forEach(pin => {
                if (pin === anchorPin) return;
                if ('pinGhost' in pin.dataset) return;
                const pos = this._getPinPosition(pin);
                const dir = this._getPinDirectionVector(pin);
                index.push({
                    el: pin,
                    x: pos.x,
                    y: pos.y,
                    // Where a suggestion path to this pin ends, and the way it arrives.
                    edge: this._pinEdgePoint(pin, dir, pos),
                    dir,
                    valid: this._isValidEdge(anchorPin, pin),
                    sameType: anchorPin.dataset.pinDataType === pin.dataset.pinDataType,
                });
            });
            this._pinIndex = index;
            this._pinIndexDirty = false;
            return index;
        },

        _handleEdgeDragMove(e) {
            if (!this.edgeDrag.previewPath) return;

            const anchorPin = this._resolveAnchorPin();
            if (!anchorPin) return;
            const [dirX, dirY] = this._getPinDirectionVector(anchorPin);
            const startPos = this._pinEdgePoint(anchorPin, [dirX, dirY]);
            const mousePos = this._transformScreenToSVG(e.clientX, e.clientY);

            const pathData = this._createBezierPath(startPos, mousePos, [dirX, dirY], [-dirX, -dirY]);
            this.edgeDrag.previewPath.setAttribute('d', pathData);

            this._clearSuggestions();

            // Only the pins styled last move. Trap: a class write that actually
            // changes a pin starts a 200ms transition, and those bubble to the
            // card as `transitionstart` — so sweeping every pin in the document
            // per mousemove costs O(all pins) writes AND a transition storm
            // against the magnify listener (see _setupHoverObserver).
            if (!this._edgeDragStyled) this._edgeDragStyled = new Set();
            this._edgeDragStyled.forEach(pin => {
                pin.classList.remove('connection-valid', 'connection-invalid', 'connection-compatible');
            });
            this._edgeDragStyled.clear();

            const index = (this._pinIndexDirty || !this._pinIndex)
                ? this._rebuildPinIndex(anchorPin)
                : this._pinIndex;

            // "The cursor is on this pin" is a distance test, not a DOM
            // hit-test: hit-testing is unavailable while a pan gate is up, and
            // the positions are already here.
            const hitRange = this.edgeDrag.pinHitRadiusPx / (this.zoomState.zoom || 1);
            const suggestRange = this.edgeDrag.suggestionProximityRange;

            let hit = null, hitDistance = Infinity;
            let nearestPin = null, nearestDistance = Infinity;
            const candidates = [];

            for (const p of index) {
                // Self-healing staleness check — a property read, no layout.
                if (!p.el.isConnected) { this._pinIndexDirty = true; continue; }
                const dx = mousePos.x - p.x;
                const dy = mousePos.y - p.y;
                const distance = Math.sqrt(dx * dx + dy * dy);

                if (distance <= hitRange && distance < hitDistance) {
                    hit = p;
                    hitDistance = distance;
                }
                if (p.valid && p.sameType && distance <= suggestRange) {
                    candidates.push({ p, distance });
                }
            }

            // The pin under the cursor wins outright, valid or not.
            if (hit) {
                hit.el.classList.add(hit.valid ? 'connection-valid' : 'connection-invalid');
                this._edgeDragStyled.add(hit.el);
                if (hit.valid) {
                    nearestPin = hit.el;
                    nearestDistance = 0;
                }
            }

            for (const { p, distance } of candidates) {
                if (hit && p.el === hit.el) continue;   // already claimed above
                p.el.classList.add('connection-compatible');
                this._edgeDragStyled.add(p.el);
                this._createSuggestionPath(p.el, startPos, p.edge, [dirX, dirY], p.dir);
                if (distance < nearestDistance) {
                    nearestPin = p.el;
                    nearestDistance = distance;
                }
            }

            this.edgeDrag.nearestCompatiblePin = nearestPin;

            if (nearestPin && nearestDistance <= this.edgeDrag.suggestionProximityRange && nearestDistance > 0) {
                const suggestionPath = this.edgeDrag.suggestionPaths.get(nearestPin);
                if (suggestionPath) {
                    suggestionPath.classList.add('connection-suggestion-nearest');
                }
            }
        },

        /** Draw the dashed "you could land here" path to one compatible pin.
         *
         *  Positions and both pins' directions are passed in rather than
         *  measured: the caller already holds them (from the pin index and its
         *  own anchor read), and measuring here would be three
         *  `getBoundingClientRect` calls per suggestion per mousemove. Each end
         *  leaves along its own pin's vector, as the edge it suggests will.
         */
        _createSuggestionPath(targetPin, startPos, endPos, anchorDir, targetDir) {
            if (this.edgeDrag.suggestionPaths.has(targetPin)) {
                return;
            }

            const pathData = this._createBezierPath(startPos, endPos, anchorDir, targetDir);

            const suggestionPath = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            suggestionPath.setAttribute('d', pathData);
            suggestionPath.setAttribute('stroke', this.edgeDrag.anchorPin.dataset.pinColor || 'currentColor');
            suggestionPath.setAttribute('fill', 'none');
            suggestionPath.setAttribute('opacity', '0.6');
            suggestionPath.style.pointerEvents = 'none';
            suggestionPath.classList.add('connection-suggestion');

            this.$refs.svg.appendChild(suggestionPath);
            this.edgeDrag.suggestionPaths.set(targetPin, suggestionPath);
        },

        /** Strip drag-state classes from every pin of THIS canvas (null-safe). */
        _clearConnectionPinClasses() {
            if (!this.$el || !this.$el.querySelectorAll) return;
            this.$el.querySelectorAll('.connection-pin').forEach(pin => {
                pin.classList.remove('connection-valid', 'connection-invalid', 'connection-compatible');
            });
        },

        _clearSuggestions() {
            this.edgeDrag.suggestionPaths.forEach((path) => {
                path.remove();
            });
            this.edgeDrag.suggestionPaths.clear();
        },

        // =============================================================================
        // CONNECTION MANAGEMENT (keeping connection visual methods as-is)
        // =============================================================================

        _createEdge(
            edge_id,
            sourceNodeId,
            outletPinId,
            sinkNodeId,
            inletPinId,
            outletPinFallback,
            inletPinFallback,
            isValid = true,
            hasWarning = false,
            strokeColor = 'auto',
            arrowAt = 'inlet',
            strokeDasharray = '',
            opacity = 1.0,
            style = {}
        ) {
            const outletPinUUID = this._buildPinUUID(sourceNodeId, outletPinId);
            const inletPinUUID = this._buildPinUUID(sinkNodeId, inletPinId);

            const outletPin = this._drawnPin(sourceNodeId, outletPinUUID, outletPinFallback);
            const inletPin = this._drawnPin(sinkNodeId, inletPinUUID, inletPinFallback);

            if (!outletPin || !inletPin) {
                // Absent pins are the normal parked case; the caller parks the edge and retries.
                return { success: false, pathElement: null };
            }

            // Inside a batch the caller's _updateEdges pass measures every edge at once; a
            // layout read here, between the previous edge's DOM writes and this one's,
            // would force a full page layout per edge.
            const measure = !this._batchingEdges;
            const outletPos = measure ? this._getPinPosition(outletPin) : null;
            const inletPos = measure ? this._getPinPosition(inletPin) : null;
            const outletColor = outletPin.dataset.pinColor || 'currentColor';
            const inletColor = inletPin.dataset.pinColor || 'currentColor';
            const outletConnectDir = this._getPinDirectionVector(outletPin);
            const inletConnectDir = this._getPinDirectionVector(inletPin);
            const outletPinHalf = measure ? this._pinHalfExtent(outletPin, outletConnectDir) : 0;
            const inletPinHalf = measure ? this._pinHalfExtent(inletPin, inletConnectDir) : 0;

            const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            // edge_id contains [ ] and > — a valid DOM id, but NOT a valid CSS
            // selector ('>' parses as the child combinator). Look it up (and the
            // derived `${edge_id}_hitarea` / `gradient_${edge_id}` ids) with
            // getElementById, which takes a literal string, or with the
            // path[data-edge-id="..."] attribute form. querySelector('#' + edge_id)
            // throws a SyntaxError unless the id is passed through CSS.escape().
            path.setAttribute('id', edge_id);
            path.setAttribute('data-edge-id', edge_id);
            path.setAttribute('fill', 'none');
            path.classList.add('hw-edge');
            path.style.pointerEvents = 'stroke';
            path.style.cursor = 'pointer';

            // Store comprehensive connection info with visual properties
            const edgeInfo = {
                path: path,
                outletNodeId: sourceNodeId,
                outletPinUUID: outletPinUUID,
                outletPinId: outletPinId,
                outletPos: outletPos,
                outletPinHalf: outletPinHalf,
                outletColor: outletColor,
                outletConnectDir: outletConnectDir,
                outletPinFallback: outletPinFallback,
                inletNodeId: sinkNodeId,
                inletPinUUID: inletPinUUID,
                inletPinId: inletPinId,
                inletPos: inletPos,
                inletPinHalf: inletPinHalf,
                inletColor: inletColor,
                inletConnectDir: inletConnectDir,
                inletPinFallback: inletPinFallback,
                // Visual state properties
                isValid: isValid,
                hasWarning: hasWarning,
                strokeColor: strokeColor,
                arrowAt: arrowAt,
                strokeDasharray: strokeDasharray,
                opacity: opacity,
                style: style
            };
            this._applyArrowClass(edgeInfo);

            const hitArea = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            hitArea.setAttribute('id', edge_id + '_hitarea');
            hitArea.setAttribute('data-edge-id', edge_id);
            hitArea.setAttribute('stroke', 'transparent');
            hitArea.classList.add('hw-edge-hit');
            hitArea.setAttribute('fill', 'none');
            hitArea.style.pointerEvents = 'stroke';
            hitArea.style.cursor = 'pointer';

            this.$refs.svg.appendChild(path);
            this.$refs.svg.appendChild(hitArea);
            this._applyEdgeStyle(edgeInfo);
            
            // ENHANCED: Store the full connection info instead of just the path
            this.edgePaths.set(edge_id, edgeInfo);
            this._applyEdgeMarks(edge_id);

            const clickHandler = (e) => {
                e.preventDefault();
                e.stopPropagation();
                this.emitCanvasEvent(EventCreators.createEdgeClicked(edge_id));
            };

            path.addEventListener('click', clickHandler);
            hitArea.addEventListener('click', clickHandler);

            // The batch caller runs one deferred pass for all of its edges
            // instead of queueing a closure per edge — see _syncAllEdges.
            if (!this._batchingEdges) {
                this.$nextTick(() => {
                    this._updateEdge(edge_id);
                });
            }

            return { success: true, pathElement: path };
        },

        _applyArrowClass(edgeInfo) {
            const path = edgeInfo.path;
            path.classList.remove('edge-arrow-inlet', 'edge-arrow-outlet', 'edge-arrow-none');
            path.classList.add(`edge-arrow-${edgeInfo.arrowAt}`);
        },

        _headMarkerId(name, size) {
            return `hw-head-${this.containerId}-${name}-${size}`;
        },

        _headUrl(name, size) {
            return this.headInsets[name] === undefined ? 'none' : `url(#${this._headMarkerId(name, size)})`;
        },

        /** The size step of the head at the end named `end`: its style's, else the graph's. */
        _headSizeAt(edgeInfo, end) {
            const style = edgeInfo.style || {};
            const size = end === 'outlet' ? style.arrowStartSize : style.arrowEndSize;
            return (window.HwArrowHeadSizes || {})[size] !== undefined ? size : this.edgeArrowSize;
        },

        _buildHeadMarkers() {
            const defs = this.$refs.defs;
            if (!defs) return;
            defs.querySelectorAll('marker.hw-edge-head').forEach((marker) => marker.remove());
            // One marker per head and size step: a marker's size is its own, not its user's.
            const sizes = Object.entries(window.HwArrowHeadSizes || {});
            for (const head of window.HwArrowHeads || []) for (const [size, factor] of sizes) {
                const marker = document.createElementNS('http://www.w3.org/2000/svg', 'marker');
                marker.setAttribute('id', this._headMarkerId(head.name, size));
                marker.setAttribute('class', 'hw-edge-head');
                marker.setAttribute('viewBox', head.view_box);
                marker.setAttribute('refX', '0');
                marker.setAttribute('refY', '0');
                marker.setAttribute('markerWidth', String(head.width * factor));
                marker.setAttribute('markerHeight', String(head.height * factor));
                marker.setAttribute('markerUnits', 'strokeWidth');
                // One definition serves both ends: at marker-start it turns to
                // point back into the outlet.
                marker.setAttribute('orient', 'auto-start-reverse');
                marker.setAttribute('overflow', 'visible');
                marker.innerHTML = head.svg;
                defs.appendChild(marker);
            }
        },

        /** Re-lay-out every edge, or only those `keep(edgeInfo)` accepts. */
        _relayoutEdges(keep = null) {
            const ids = [];
            for (const [edge_id, edgeInfo] of this.edgePaths) {
                if (keep === null || keep(edgeInfo)) ids.push(edge_id);
            }
            this._updateEdges(ids);
        },

        /** Whether the edge is drawn at the graph's width (its style declares none). */
        _followsGraphWidth(edgeInfo) {
            return (edgeInfo.style || {}).width === undefined;
        },

        /** Whether either end of the edge draws a head. */
        _isHeaded(edgeInfo) {
            return this._endIsHeaded(edgeInfo, 'outlet') || this._endIsHeaded(edgeInfo, 'inlet');
        },

        /** Whether an end of the edge takes the graph's head: undeclared by its style, and
         *  named by its wire type's `arrowAt`. */
        _followsGraphHead(edgeInfo) {
            const style = edgeInfo.style || {};
            const declared = edgeInfo.arrowAt === 'outlet' ? style.arrowStart : style.arrowEnd;
            return (edgeInfo.arrowAt === 'outlet' || edgeInfo.arrowAt === 'inlet') && declared === undefined;
        },

        /** The head drawn at the end named `end` ('inlet' | 'outlet'): the edge's own when its
         *  style declares one there, else the graph's head at the end its wire type names. */
        _headAt(edgeInfo, end) {
            const style = edgeInfo.style || {};
            const declared = end === 'outlet' ? style.arrowStart : style.arrowEnd;
            if (declared !== undefined) return declared;
            return edgeInfo.arrowAt === end ? this.edgeArrow : 'none';
        },

        /** The edge's width in SVG units: its style's, else the graph's. */
        _edgeWidthOf(edgeInfo) {
            const width = (edgeInfo.style || {}).width;
            return width !== undefined ? width : this.edgeWidth;
        },

        /** Whether a head is drawn at the end named `end` ('inlet' | 'outlet'). */
        _endIsHeaded(edgeInfo, end) {
            return this.headInsets[this._headAt(edgeInfo, end)] !== undefined;
        },

        /** How far each end stops short of its pin's centre, [outlet, inlet] in SVG units:
         *  the pin's half-size, plus the head's length at a headed end. */
        _edgeInsets(edgeInfo) {
            const headLength = (end) => this._endIsHeaded(edgeInfo, end)
                ? this.headInsets[this._headAt(edgeInfo, end)] * this._edgeWidthOf(edgeInfo)
                    * ((window.HwArrowHeadSizes || {})[this._headSizeAt(edgeInfo, end)] ?? 1)
                : 0;
            return [
                edgeInfo.outletPinHalf + headLength('outlet'),
                edgeInfo.inletPinHalf + headLength('inlet'),
            ];
        },

        /** Set a styled edge's width and heads as inline vars on its path and hit area; a computed
         *  edge sets none, so the canvas's vars and the arrow class apply. */
        _applyEdgeStyle(edgeInfo) {
            const style = edgeInfo.style || {};
            const hitArea = this._liveById(edgeInfo.path.getAttribute('id') + '_hitarea');
            const width = style.width !== undefined ? `${style.width}px` : null;
            for (const el of [edgeInfo.path, hitArea]) {
                if (!el) continue;
                if (width) el.style.setProperty('--hw-edge-width', width);
                else el.style.removeProperty('--hw-edge-width');
            }
            const heads = {
                '--hw-edge-head-start': [style.arrowStart, this._headSizeAt(edgeInfo, 'outlet')],
                '--hw-edge-head-end': [style.arrowEnd, this._headSizeAt(edgeInfo, 'inlet')],
            };
            for (const [name, [head, size]] of Object.entries(heads)) {
                if (head !== undefined) edgeInfo.path.style.setProperty(name, this._headUrl(head, size));
                else edgeInfo.path.style.removeProperty(name);
            }
        },

        _removeEdge(edge_id) {
            // An edge deleted before its pins ever appeared must stop waiting.
            this._pendingEdges.delete(edge_id);
            const edgeInfo = this.edgePaths.get(edge_id);

            if (edgeInfo) {
                edgeInfo.path.remove();
                this._setEdgeHandles(edge_id, false);
                this._setEdgeGlow(edge_id, false);

                const hitArea = this._liveById(edge_id + '_hitarea');
                if (hitArea) {
                    hitArea.remove();
                }

                const gradient = this._liveById(`gradient_${edge_id}`);
                if (gradient) {
                    gradient.remove();
                }

                this.edgePaths.delete(edge_id);
                return true;
            } else {
                return false;
            }
        },

        /**
         * The pin element an edge end is drawn to: its own pin, else the first
         * present pin up its hierarchy (ending at the node's ghost pin), else null.
         */
        _drawnPin(nodeId, pinUUID, hierarchyString) {
            return this._liveById(pinUUID) || this._findPinInHierarchy(nodeId, hierarchyString);
        },

        _findPinInHierarchy(nodeId, hierarchyString) {
            /**
             * Iterate through port hierarchy to find an existing pin element.
             * 
             * @param {string} nodeId - The node ID
             * @param {string} hierarchyString - Hierarchy string (e.g., 
             *     "port_id>>parent_id>>root")
             * @returns {HTMLElement|null} - First found pin element or null
             * 
             * Iterates through hierarchy levels from specific to general:
             * - First tries the leaf port (most specific)
             * - Then tries parent groups moving up the hierarchy
             * - Finally tries 'root' which is the node's ghost pin
             * 
             * Ghost pins are fallback connection points when ports are hidden
             * (e.g., when a group is collapsed). Each node has inlet and outlet
             * ghost pins to maintain connection continuity.
             */
            if (!hierarchyString) {
                return null;
            }

            // Split the hierarchy string by >>
            const portIds = hierarchyString.split('>>');
            
            // Iterate through each level in the hierarchy (including 'root')
            for (let i = 0; i < portIds.length; i++) {
                const portId = portIds[i];
                
                // Build the pin UUID and try to find the element
                const pinUUID = this._buildPinUUID(nodeId, portId);
                const pinElement = this._liveById(pinUUID);
                
                if (pinElement) {
                    console.debug(
                        `🔍 Found fallback pin: ${pinUUID} (hierarchy level ${i})`
                    );
                    return pinElement;
                }
            }
            
            console.warn(
                `⚠️ No pins found in hierarchy for node ${nodeId}: ` +
                `${hierarchyString}`
            );
            return null;
        },

        /**
         * Is this node's card currently withheld by viewport culling?
         *
         * Distinguishes "the pins are missing because the node is off screen",
         * which is expected and recoverable, from "the pins are missing", which
         * is a bug worth an error. The wrapper stays mounted either way — only
         * the card inside it goes — so the answer comes from the cull handle.
         */
        _isNodeCulled(nodeId) {
            const holder = this._ownById(nodeId);
            const cull = holder && holder.querySelector(':scope > .hw-node-cull');
            return !!(cull && cull._hwCull && !cull._hwCull.isVisible());
        },

        _updateEdge(edge_id) {
            if (this._measureEdge(edge_id)) this._drawEdge(edge_id);
        },

        /** Re-measure and redraw the edges under `ids`: every measurement first, then every
         *  draw. Interleaving them forces a full page layout per edge, since each draw
         *  invalidates the layout the next measurement reads. */
        _updateEdges(ids) {
            const measured = [];
            for (const edge_id of ids) {
                if (this._measureEdge(edge_id)) measured.push(edge_id);
            }
            for (const edge_id of measured) this._drawEdge(edge_id);
        },

        /** Read the edge's pins from the layout into its edgeInfo, writing nothing to the DOM.
         *  Returns whether the edge has anything on screen to draw. */
        _measureEdge(edge_id) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (!edgeInfo) {
                console.error(`Edge not found: ${edge_id}`);
                return false;
            }

            // If either endpoint node is pending (canvas detached), skip silently —
            // _updateEdgesForNode will be called once the node appears in the live DOM.
            if (this._pendingNodeIds.has(edgeInfo.outletNodeId) || this._pendingNodeIds.has(edgeInfo.inletNodeId)) {
                return false;
            }

            const outletPin = this._drawnPin(edgeInfo.outletNodeId, edgeInfo.outletPinUUID, edgeInfo.outletPinFallback);
            const inletPin = this._drawnPin(edgeInfo.inletNodeId, edgeInfo.inletPinUUID, edgeInfo.inletPinFallback);

            // A CULLED node has no pins in the DOM, and that is not an error.
            // Refresh only the end that is actually present and keep the values
            // already on edgeInfo for the other: a culled node cannot move (it
            // cannot be dragged while off screen), so its half of the geometry
            // is still correct — for POSITION. A settings change (e.g. NodeDetail
            // rank) made while culled can still move that end's pins once it
            // remounts; `zoom-pan-nodes-uncull` (see _setupZoomPanListener) is
            // what re-syncs that half once the node is back in the DOM.
            //
            // This used to bail whenever EITHER pin was missing, which froze the
            // VISIBLE end too — dragging a node left every edge that reached a
            // culled node behind, still drawn at the node's old position.
            const outletCulled = !outletPin && this._isNodeCulled(edgeInfo.outletNodeId);
            const inletCulled = !inletPin && this._isNodeCulled(edgeInfo.inletNodeId);

            if ((!outletPin && !outletCulled) || (!inletPin && !inletCulled)) {
                console.error(`Failed to find pins for connection: ${edge_id}`);
                return false;
            }
            if (!outletPin && !inletPin) {
                return false;   // both ends culled — nothing on screen to refresh
            }
            // A culled end keeps its last measured position; one never measured has none to draw from.
            if ((!outletPin && !edgeInfo.outletPos) || (!inletPin && !edgeInfo.inletPos)) {
                return false;
            }

            // Positions, colours, and the direction vectors. The vectors are
            // re-read from the live pins rather than trusted from _createEdge:
            // that only held while every node was left-to-right, and a
            // LayoutDirection change re-renders the pin with new
            // data-pin-dir-x/y, leaving a cached vector aiming the old way —
            // visibly, an outlet's edge doubling back into its own node.
            if (outletPin) {
                edgeInfo.outletPos = this._getPinPosition(outletPin);
                edgeInfo.outletColor = outletPin.dataset.pinColor || 'currentColor';
                edgeInfo.outletConnectDir = this._getPinDirectionVector(outletPin);
                edgeInfo.outletPinHalf = this._pinHalfExtent(outletPin, edgeInfo.outletConnectDir);
            }
            if (inletPin) {
                edgeInfo.inletPos = this._getPinPosition(inletPin);
                edgeInfo.inletColor = inletPin.dataset.pinColor || 'currentColor';
                edgeInfo.inletConnectDir = this._getPinDirectionVector(inletPin);
                edgeInfo.inletPinHalf = this._pinHalfExtent(inletPin, edgeInfo.inletConnectDir);
            }
            return true;
        },

        /** Write the edge's path, stroke and state classes from its measured edgeInfo. */
        _drawEdge(edge_id) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (!edgeInfo) return;
            const pathData = this._createBezierPathForEdge(edge_id);

            edgeInfo.path.setAttribute('d', pathData);
            const hitArea = this._liveById(edge_id + '_hitarea');
            if (hitArea) {
                hitArea.setAttribute('d', this._createBezierPathForEdge(edge_id, { toPins: true }));
            }

            // Apply visual properties from edgeInfo
            const stroke = this._createBezierStroke(edge_id);
            edgeInfo.path.setAttribute('stroke', stroke);
            edgeInfo.path.setAttribute(
                'stroke-dasharray',
                edgeInfo.strokeDasharray
            );
            edgeInfo.path.style.opacity = edgeInfo.opacity;

            // Update CSS classes for additional styling
            edgeInfo.path.classList.toggle(
                'connection-invalid',
                !edgeInfo.isValid
            );
            edgeInfo.path.classList.toggle(
                'connection-warning',
                edgeInfo.hasWarning
            );
            this._positionEdgeHandles(edge_id, edgeInfo);
            this._syncEdgeGlow(edge_id, edgeInfo);
        },

        // ── Selected-edge glow ────────────────────────────────────────────────
        // A copy of the edge's path, blurred and drawn under it, so the glow has
        // the edge's own colour (gradient included). Size and strength are CSS
        // (--hw-edge-glow-size / -strength) on .hw-edge-glow-path.

        _setEdgeGlow(edge_id, on) {
            const id = edge_id + '_glow';
            const existing = this._liveById(id);
            if (!on) {
                if (existing) existing.remove();
                return;
            }
            const edgeInfo = this.edgePaths.get(edge_id);
            if (existing || !edgeInfo || !this.$refs.svg) return;
            const glow = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            glow.setAttribute('id', id);
            glow.setAttribute('fill', 'none');
            glow.classList.add('hw-edge-glow-path');
            this.$refs.svg.insertBefore(glow, edgeInfo.path);
            this._syncEdgeGlow(edge_id, edgeInfo);
        },

        _syncEdgeGlow(edge_id, edgeInfo) {
            const glow = this._liveById(edge_id + '_glow');
            if (!glow) return;
            glow.setAttribute('d', edgeInfo.path.getAttribute('d') || '');
            glow.setAttribute('stroke', edgeInfo.path.getAttribute('stroke') || 'currentColor');
        },

        // ── Active-edge end handles ───────────────────────────────────────────
        // The active edge is marked by a dot at each end of its curve, so the
        // edge itself is drawn exactly as styled.

        _setEdgeHandles(edge_id, on) {
            const svg = this.$refs.handleSvg;
            if (!svg) return;
            for (const end of ['start', 'end']) {
                const id = `${edge_id}_handle_${end}`;
                const existing = this._liveById(id);
                if (!on) {
                    if (existing) existing.remove();
                    continue;
                }
                if (existing) continue;
                const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
                dot.setAttribute('id', id);
                dot.classList.add('hw-edge-handle');
                dot.setAttribute('r', '5');
                svg.appendChild(dot);
            }
            if (on) {
                const edgeInfo = this.edgePaths.get(edge_id);
                if (edgeInfo) this._positionEdgeHandles(edge_id, edgeInfo);
            }
        },

        _positionEdgeHandles(edge_id, edgeInfo) {
            const start = this._liveById(`${edge_id}_handle_start`);
            const end = this._liveById(`${edge_id}_handle_end`);
            if (!start || !end) return;
            // On the pin centres, so the dots never cover an arrow head.
            const a = edgeInfo.outletPos;
            const b = edgeInfo.inletPos;
            if (!a || !b) return;
            start.setAttribute('cx', a.x);
            start.setAttribute('cy', a.y);
            end.setAttribute('cx', b.x);
            end.setAttribute('cy', b.y);
        },

        _flushParkedOnReattach() {
            /**
             *  Draw the edges that were parked while this canvas was detached.
             *
             *  requestAnimationFrame, not a direct call: the DOM is re-attached
             *  by the same update that triggers this, so the pins are only
             *  reachable from the frame after it.
             */
            requestAnimationFrame(() => this._flushPendingEdges());
        },

        _edgeGeometryLooksWrong() {
            /**
             *  Does any of a sample of drawn edges miss its pin's edge?
             *
             *  The end is measured through the browser's own screen CTM and
             *  the pin through its client rect and layout box, read fresh, so
             *  it shares no coordinate arithmetic with the code that drew the
             *  edge — a canvas that measured wrongly cannot agree with itself
             *  here.
             *
             *  A SAMPLE, not the first one that answers: an edge set can be
             *  mixed. Edges drawn in one pass and edges flushed from
             *  `_pendingEdges` later were measured at different moments, so
             *  sampling a single edge can land on a good one while most are
             *  adrift — measured in the field at 144 wrong against 180 right.
             *
             *  Each edge is checked at an end with no head, and an edge headed at
             *  both ends is skipped: a head shortens the path by its own length
             *  (`_edgeInsets`), so that end sits off its pin's edge.
             */
            const SAMPLE = 24;
            let checked = 0;
            for (const [, info] of this.edgePaths) {
                if (checked >= SAMPLE) break;
                const outletHeaded = this._endIsHeaded(info, 'outlet');
                // An edge headed at both ends has no end on its pin's edge to measure.
                if (outletHeaded && this._endIsHeaded(info, 'inlet')) continue;
                const atInlet = outletHeaded;
                const pin = this._liveById(atInlet ? info.inletPinUUID : info.outletPinUUID);
                if (!pin) continue;
                const rect = pin.getBoundingClientRect();
                if (!rect.width) continue;
                const ctm = info.path.getScreenCTM();
                if (!ctm) continue;
                // The pin's edge: its centre moved along its direction by its half-size, in screen px.
                const dir = this._getPinDirectionVector(pin);
                const half = this._pinHalfExtent(pin, dir);
                const edgeX = rect.left + rect.width / 2 + (dir[0] * ctm.a + dir[1] * ctm.c) * half;
                const edgeY = rect.top + rect.height / 2 + (dir[0] * ctm.b + dir[1] * ctm.d) * half;
                const p = info.path.getPointAtLength(atInlet ? info.path.getTotalLength() : 0);
                const dx = (p.x * ctm.a + p.y * ctm.c + ctm.e) - edgeX;
                const dy = (p.x * ctm.b + p.y * ctm.d + ctm.f) - edgeY;
                if (Math.sqrt(dx * dx + dy * dy) > 12) return true;
                checked++;
            }
            return false;
        },

        _repairEdgeGeometryIfWrong(why) {
            /**
             *  Re-measure every edge, but only if one of them has come adrift.
             *
             *  The moments a canvas comes back on screen are raced by things
             *  that decide where an edge is drawn — the zoom the canvas
             *  believes it is at, whether its DOM is attached, whether the
             *  nodes have laid out. Rather than enumerate those races, check
             *  the result and repair it: the check is one rect and one matrix,
             *  and the repair is what a user otherwise gets by selecting every
             *  node and deselecting again.
             */
            requestAnimationFrame(() => {
                if (!this.edgePaths.size) return;
                if (!this._edgeGeometryLooksWrong()) return;
                console.warn(`🔗 Vue edges drawn off their pins (${why}) — re-measuring ${this.edgePaths.size}`);
                this._cachedNodeContainerRect = null;
                this._pinIndexDirty = true;
                this._relayoutEdges();
            });
        },

        _updateEdgesForNode(nodeId) {
            if (!nodeId) return;

            // Every path that moves a node's pins comes through here — a drag,
            // a resize, a redraw, the magnifier's transition sweeps — so this is
            // the one place the edge-drag pin index has to be invalidated from.
            // Pan and zoom deliberately do NOT reach it: canvas-space pin
            // coords are invariant under both.
            this._pinIndexDirty = true;

            const ids = [];
            this.edgePaths.forEach((edgeInfo, edge_id) => {
                if (edgeInfo.outletNodeId === nodeId || edgeInfo.inletNodeId === nodeId) ids.push(edge_id);
            });
            this._updateEdges(ids);
        },

        _addNodeObserver(nodeId) {
            const nodeElement = this._ownById(nodeId);
            if (nodeElement) {
                this._setupHoverObserver(nodeElement);
            } else {
                // Element not in DOM yet (e.g. canvas editor is not the active panel).
                // Park it in the pending set; _ensurePendingNodeWatcher will pick it up
                // whenever the element appears, and also redraw its edges at that point.
                console.log(`[PendingObserver] Node ${nodeId} not in DOM — parked for deferred observation. Pending count: ${this._pendingNodeIds.size + 1}`);
                this._pendingNodeIds.add(nodeId);
                this._ensurePendingWatcher();
            }
        },

        _ensurePendingWatcher() {
            if (this._pendingNodeWatcher) {
                console.log(`[PendingObserver] Watcher already running, skipping setup.`);
                return;
            }

            const container = this.$refs.nodeContainer;
            if (!container) {
                console.warn(`[PendingObserver] nodeContainer ref not available — cannot start watcher.`);
                return;
            }

            // Watch document.body (not nodeContainer) so the observer fires even when the
            // canvas editor is detached from the live document. When the user switches back
            // to the graph editor, the canvas re-attaches to body and this fires immediately.
            console.log(`[PendingObserver] Starting MutationObserver on document.body. nodeContainer.isConnected=${container.isConnected}`);
            this._pendingNodeWatcher = new MutationObserver(() => {
                for (const nodeId of [...this._pendingNodeIds]) {
                    const nodeElement = this._ownById(nodeId);
                    if (nodeElement) {
                        this._pendingNodeIds.delete(nodeId);
                        this._setupHoverObserver(nodeElement);
                        this._updateEdgesForNode(nodeId);
                    }
                }

                for (const nodeId of [...this._nodesAwaitingMarks]) {
                    if (this._ownById(nodeId)) {
                        this._nodesAwaitingMarks.delete(nodeId);
                        this._applyNodeMarks(nodeId);
                    }
                }

                // Parked edges are retried on the same signal: the DOM change
                // that brought a node back is what makes its pins reachable.
                this._flushPendingEdges();

                // Nothing left to wait for — stop watching to save resources.
                if (this._pendingNodeIds.size === 0 && this._pendingEdges.size === 0 && this._nodesAwaitingMarks.size === 0) {
                    console.log(`[PendingObserver] Nothing pending — disconnecting watcher.`);
                    this._pendingNodeWatcher.disconnect();
                    this._pendingNodeWatcher = null;
                }
            });

            this._pendingNodeWatcher.observe(document.body, { childList: true, subtree: true });
            console.log(`[PendingObserver] Watcher active on document.body.`);
        },

        // =============================================================================
        // VISUAL SELECTION UPDATES
        // =============================================================================

        // A selection can name an element the browser has not drawn yet: right
        // after a paste the selection sync arrives ahead of the new node, by
        // however long the server takes to validate and draw it. A missing node
        // waits on the pending watcher (_applyNodeMarks) and a missing edge is
        // marked when it is created (_applyEdgeMarks).

        _updateNodeVisualSelection(nodeId, selected) {
            const nodeElement = this._ownById(nodeId);
            if (nodeElement) {
                if (selected) {
                    nodeElement.classList.add('node-selected');
                } else {
                    nodeElement.classList.remove('node-selected');
                }
            } else if (selected) {
                this._nodesAwaitingMarks.add(nodeId);
                this._ensurePendingWatcher();
            }
            if (!selected) this._nodesAwaitingMarks.delete(nodeId);
        },

        _updateEdgeVisualSelection(edge_id, selected) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (edgeInfo && edgeInfo.path) {
                if (selected) {
                    edgeInfo.path.classList.add('connection-selected');
                } else {
                    edgeInfo.path.classList.remove('connection-selected');
                }
                this._setEdgeGlow(edge_id, selected);
            }
        },

        _updateNodeVisualActive(nodeId, active) {
            const nodeElement = this._ownNode(nodeId);
            if (nodeElement) {
                if (active) {
                    nodeElement.classList.add('node-active');
                } else {
                    nodeElement.classList.remove('node-active');
                }
            } else if (active) {
                this._nodesAwaitingMarks.add(nodeId);
                this._ensurePendingWatcher();
            }
        },

        _updateEdgeVisualActive(edge_id, active) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (edgeInfo && edgeInfo.path) {
                if (active) {
                    edgeInfo.path.classList.add('connection-active');
                } else {
                    edgeInfo.path.classList.remove('connection-active');
                }
                this._setEdgeHandles(edge_id, active);
            }
        },

        /** Give a node that just arrived the marks the current selection holds for it. */
        _applyNodeMarks(nodeId) {
            const active = this.selectionState.activeElement;
            this._updateNodeVisualSelection(nodeId, this.selectionState.selectedNodes.has(nodeId));
            this._updateNodeVisualActive(nodeId, !!active && active.kind === 'node' && active.id === nodeId);
        },

        /** Give a newly created edge the marks the current selection holds for it. */
        _applyEdgeMarks(edge_id) {
            const active = this.selectionState.activeElement;
            if (this.selectionState.selectedEdges.has(edge_id)) this._updateEdgeVisualSelection(edge_id, true);
            if (active && active.kind === 'edge' && active.id === edge_id) this._updateEdgeVisualActive(edge_id, true);
        },

        // =============================================================================
        // UTILITY & HELPER METHODS
        // =============================================================================

        // ENHANCED: New helper method to get connection by node and pin
        _getEdgesByNode(nodeId) {
            const edges = [];
            this.edgePaths.forEach((edgeInfo, edge_id) => {
                if (edgeInfo.outletNodeId === nodeId || edgeInfo.inletNodeId === nodeId) {
                    edges.push({ uuid: edge_id, info: edgeInfo });
                }
            });
            return edges;
        },

        // ENHANCED: New helper method to get connection by specific pin
        _getEdgesByPin(nodeId, pinId, pinType) {
            const edges = [];
            this.edgePaths.forEach((edgeInfo, edge_id) => {
                const isOutletMatch = pinType === 'outlet' && 
                    edgeInfo.outletNodeId === nodeId && 
                    edgeInfo.outletPinId === pinId;
                const isInletMatch = pinType === 'inlet' && 
                    edgeInfo.inletNodeId === nodeId && 
                    edgeInfo.inletPinId === pinId;
                    
                if (isOutletMatch || isInletMatch) {
                    edges.push({ uuid: edge_id, info: edgeInfo });
                }
            });
            return edges;
        },

        _setsAreEqual(set1, set2) {
            if (set1.size !== set2.size) {
                return false;
            }
            for (const item of set1) {
                if (!set2.has(item)) {
                    return false;
                }
            }
            return true;
        },

        /** True when the canvas's level mode satisfies `required` ('view' | 'operate' | 'edit');
         *  false for no mode or an unknown one. */
        _levelModeSatisfies(required) {
            const needed = LEVEL_MODE_RANK[required];
            return needed !== undefined && LEVEL_MODE_RANK[this.levelMode] >= needed;
        },

        /** True when `element` sits in at least one stamp (.hw-requires) and the level mode
         *  satisfies every stamp around it: a nested stamp can only tighten. */
        _stampsSatisfied(element) {
            let node = element.closest('.hw-requires');
            if (!node) return false;
            for (; node && this.$el.contains(node);
                node = node.parentElement ? node.parentElement.closest('.hw-requires') : null) {
                if (!this._levelModeSatisfies(stampMode(node))) return false;
            }
            return true;
        },

        /** True when the canvas's level mode reaches the mode gestureRequires declares for
         *  `eventType`. An event type with no entry is refused in every mode and logged. */
        _allows(eventType) {
            const required = this.gestureRequires[eventType];
            if (required === undefined) {
                console.error('[GraphCanvas] no mode requirement for', eventType);
                return false;
            }
            return this._levelModeSatisfies(required);
        },

        _isInteractiveWidgetElement(element) {
            // Edge pins are NOT interactive widgets
            if (element.closest('.connection-pin')) {
                return false;
            }

            // A widget whose stamp (.hw-requires) the level mode satisfies keeps its press inside
            // a drag handle too: a widget node's whole card is one, and so is an Inset's interior card.
            // The nearer of stamp and drag handle decides, so a widget can hand a part back to the card.
            const stamped = element.closest('.hw-requires');
            const handle = element.closest('.drag-handle');
            if (stamped && (!handle || handle.contains(stamped)) && this._stampsSatisfied(element)) {
                return true;
            }

            // Node drag handles are NOT interactive widgets - they should be draggable
            if (element.closest('.drag-handle')) {
                return false;
            }

            // Popup elements ARE interactive - handled separately in handleMouseDown
            const isPopupElement = element.closest(
                '[data-popup-container="true"], ' +
                '[data-popup-drag-handle="true"], ' +
                '.popup-card, ' +
                '.popup-content-area'
            );
            if (isPopupElement) {
                return true;
            }

            // ... rest of your existing checks ...
            const isFormElement = element.matches('input, textarea, select, button, [contenteditable]') ||
                element.closest('input, textarea, select, button, [contenteditable]');

            const isQuasarElement = element.closest('.q-field, .q-btn, .q-checkbox, .q-radio, .q-toggle, .q-slider, .q-knob, .q-select') ||
                element.closest('[role="button"], [role="checkbox"], [role="radio"], [role="slider"]');

            const isWidgetContainer = element.closest('.widget-container');
            const isMarkedInteractive = element.closest('[data-interactive="true"], .interactive, .clickable');

            return isFormElement || isQuasarElement || isWidgetContainer || isMarkedInteractive;
        },

        _buildEdgeID(sourceNodeId, outletPinId, sinkNodeId, inletPinId) {
            // Must stay byte-identical to Python's generate_edge_uuid() in
            // haywire/ui/utils.py — edge ids cross the wire in both directions.
            // Note this does NOT compose from _buildPinUUID: pin UUIDs are a
            // separate DOM-id scheme. The separator is '->' and not '>>'
            // because '>>' is the port-hierarchy separator (_findPinInHierarchy).
            return `${sourceNodeId}[${outletPinId}]->${sinkNodeId}[${inletPinId}]`;
        },

        _buildPinUUID(nodeId, pinId) {
            return `${pinId}@${nodeId}`;
        },

        _getPinPosition(pinElement) {
            if (!pinElement) return { x: 0, y: 0 };

            const pinRect = pinElement.getBoundingClientRect();
            const position = this._transformScreenToSVG(
                pinRect.left + pinRect.width / 2,
                pinRect.top + pinRect.height / 2
            );

            return position;
        },

        /** Half the pin's size along the edge direction [dx, dy], in SVG units; 0 without a pin. */
        _pinHalfExtent(pinElement, [dx, dy]) {
            if (!pinElement) return 0;
            // The layout box, in the node layer's CSS px, which equal SVG units: zoom, the hover
            // and drag scales and a layout's glyph rotation are transforms, which offsetWidth/Height
            // ignore. Skin assumption: along the edge's direction the box equals the glyph's size,
            // since a pin row stretches it only across that direction. Known limit: the low-zoom
            // node magnifier (`_magnifyScaleForZoom`) is also a transform, so while a card is
            // magnified its edges end inside the enlarged glyphs (transient).
            return (Math.abs(dx) * pinElement.offsetWidth + Math.abs(dy) * pinElement.offsetHeight) / 2;
        },

        /** Where an edge meets the pin, in SVG units: its centre `pos` moved along `dir` by its half-size. */
        _pinEdgePoint(pinElement, dir, pos = this._getPinPosition(pinElement)) {
            const half = this._pinHalfExtent(pinElement, dir);
            return { x: pos.x + dir[0] * half, y: pos.y + dir[1] * half };
        },

        /** Canvas coordinates [x, y] of the last pointer position when it lies over this
         *  canvas's viewport, else of the viewport's centre; null without a viewport. */
        _pointerLocal() {
            const viewport = this.$el.closest('.zoom-pan-container');
            if (!viewport) return null;
            const r = viewport.getBoundingClientRect();
            const p = this._lastPointerClient;
            const inside = p && p.x >= r.left && p.x <= r.right && p.y >= r.top && p.y <= r.bottom;
            const at = inside
                ? this._transformScreenToSVG(p.x, p.y)
                : this._transformScreenToSVG(r.left + r.width / 2, r.top + r.height / 2);
            return [at.x, at.y];
        },

        _transformScreenToSVG(clientX, clientY) {
            if (!this.$refs.svg) return { x: clientX, y: clientY };

            // The SVG's own screen matrix, not `zoomState.zoom`. The cached
            // zoom starts at 1 on every mount and is only corrected when this
            // canvas's ZoomPanContainer reports in, so anything measured in
            // that window came out scaled by the ratio between the two — a
            // whole edge set drawn away from its pins, at a constant factor.
            // The matrix is what the browser is actually painting with, so it
            // cannot be stale. Measured: a canvas caught in that window drew
            // its edges 2.3x oversized.
            const ctm = this.$refs.svg.getScreenCTM();
            if (ctm && ctm.a && ctm.d) {
                return { x: (clientX - ctm.e) / ctm.a, y: (clientY - ctm.f) / ctm.d };
            }

            // Detached or unrendered: no matrix to read. The cached zoom is the
            // only answer available, and the caller is measuring nothing useful
            // against a zero-size rect anyway.
            const svgRect = this.$refs.svg.getBoundingClientRect();
            const zoom = this.zoomState.zoom || 1;
            return { x: (clientX - svgRect.left) / zoom, y: (clientY - svgRect.top) / zoom };
        },

        _createBezierPath(startPos, endPos, startDir = [1, 0], endDir = [-1, 0]) {
            // Control-point distance, measured along the axis the edge actually
            // leaves on. Projecting the delta onto startDir keeps this correct
            // for every LayoutDirection: for L2R (startDir [1,0]) it reduces to
            // |dx| exactly, so horizontal graphs are unchanged, while T2B/B2T
            // no longer collapse to the 50px floor just because dx is ~0.
            // Each end uses its OWN vector, so a T2B node feeding an L2R node
            // still curves correctly — nothing here assumes a shared axis.
            const dx = endPos.x - startPos.x;
            const dy = endPos.y - startPos.y;
            // Fallback covers a purely perpendicular run, where the projection
            // is 0 but the endpoints are far apart.
            const span = Math.abs(dx * startDir[0] + dy * startDir[1]) || Math.hypot(dx, dy);
            const controlDistance = Math.max(50, span * 0.5);
            
            // Calculate control points using direction vectors
            const startControl = {
                x: startPos.x + (startDir[0] * controlDistance),
                y: startPos.y + (startDir[1] * controlDistance)
            };
            
            const endControl = {
                x: endPos.x + (endDir[0] * controlDistance),
                y: endPos.y + (endDir[1] * controlDistance)
            };
            
            return `M ${startPos.x} ${startPos.y} C ${startControl.x} ${startControl.y}, ${endControl.x} ${endControl.y}, ${endPos.x} ${endPos.y}`;
        },

        // Wrapper method for established connections
        /** The edge's bezier path data. With `toPins`, both ends reach their pins' edges, heads
         *  or not: the hit area's path, so a click on a head's span lands on the edge. */
        _createBezierPathForEdge(edge_id, { toPins = false } = {}) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (!edgeInfo) {
                console.error(`Edge info not found for: ${edge_id}`);
                return 'M 0 0';
            }

            // Every end stops at its pin's edge, its pin's half-size short of the
            // centre along the end's own direction. A head is drawn from where the
            // path ends towards the pin, so a headed end stops a head's length
            // shorter still: the tip touches the pin's edge.
            const [startInset, endInset] = toPins
                ? [edgeInfo.outletPinHalf, edgeInfo.inletPinHalf]
                : this._edgeInsets(edgeInfo);
            const [ox, oy] = edgeInfo.outletConnectDir;
            const [ix, iy] = edgeInfo.inletConnectDir;
            const start = { x: edgeInfo.outletPos.x + ox * startInset, y: edgeInfo.outletPos.y + oy * startInset };
            const end = { x: edgeInfo.inletPos.x + ix * endInset, y: edgeInfo.inletPos.y + iy * endInset };
            return this._createBezierPath(start, end, edgeInfo.outletConnectDir, edgeInfo.inletConnectDir);
        },

        _createBezierStroke(edge_id) {
            const edgeInfo = this.edgePaths.get(edge_id);
            if (!edgeInfo) {
                console.error(`Edge not found: ${edge_id}`);
                return 'currentColor';
            }
            
            // If strokeColor is not 'auto', use the solid color directly
            if (edgeInfo.strokeColor !== 'auto') {
                return edgeInfo.strokeColor;
            }
            
            // Otherwise create gradient (existing logic)
            const startPos = edgeInfo.outletPos;
            const endPos = edgeInfo.inletPos;
            const startColor = edgeInfo.outletColor;
            const endColor = edgeInfo.inletColor;
            
            if (!endColor || !edge_id) {
                return startColor || 'currentColor';
            }

            let defs = this.$refs.defs;
            if (!defs) {
                defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
                this.$refs.svg.appendChild(defs);
            }

            const gradientId = `gradient_${edge_id}`;
            let gradient = this._liveById(gradientId);
            if (!gradient) {
                gradient = document.createElementNS('http://www.w3.org/2000/svg', 'linearGradient');
                gradient.setAttribute('id', gradientId);
                gradient.setAttribute('gradientUnits', 'userSpaceOnUse');

                gradient.setAttribute('x1', startPos.x);
                gradient.setAttribute('y1', startPos.y);
                gradient.setAttribute('x2', endPos.x);
                gradient.setAttribute('y2', endPos.y);

                const stop1 = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
                stop1.setAttribute('offset', '0%');
                stop1.setAttribute('stop-color', startColor);

                const stop2 = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
                stop2.setAttribute('offset', '100%');
                stop2.setAttribute('stop-color', endColor);

                gradient.appendChild(stop1);
                gradient.appendChild(stop2);
                defs.appendChild(gradient);
            } else {
                // Update gradient position to match current connection endpoints
                gradient.setAttribute('x1', startPos.x);
                gradient.setAttribute('y1', startPos.y);
                gradient.setAttribute('x2', endPos.x);
                gradient.setAttribute('y2', endPos.y);
                
                const stops = gradient.querySelectorAll('stop');
                if (stops.length >= 2) {
                    stops[0].setAttribute('stop-color', startColor);
                    stops[1].setAttribute('stop-color', endColor);
                }
            }

            return `url(#${gradientId})`;
        },

        _isValidEdge(startPin, endPin) {
            if (!startPin || !endPin || startPin === endPin) return false;

            if (startPin.dataset.nodeId === endPin.dataset.nodeId) {
                return false;
            }

            if (!this._wiresMatch(startPin.dataset.pinWire, endPin.dataset.pinWire)) {
                return false;
            }

            // A swinglet can be either end; one pin must send and the other receive, in either order.
            const sends = (pin) => pin.dataset.pinDir === 'outlet' || pin.dataset.pinDir === 'swinglet';
            const receives = (pin) => pin.dataset.pinDir === 'inlet' || pin.dataset.pinDir === 'swinglet';
            return (sends(startPin) && receives(endPin)) || (sends(endPin) && receives(startPin));
        },

        /** [outletEndPin, inletEndPin] for a drop. A pure inlet or outlet decides; between two
         *  swinglets the drag order does, unless a reconnect keeps the anchor's role. */
        _orientEdge(startPin, endPin) {
            const s = startPin.dataset.pinDir, e = endPin.dataset.pinDir;
            if (s === 'swinglet' && e === 'swinglet') {
                return this.edgeDrag.anchorEnd === 'inlet' ? [endPin, startPin] : [startPin, endPin];
            }
            return (s === 'inlet' || e === 'outlet') ? [endPin, startPin] : [startPin, endPin];
        },

        /** Mirror of wires_match (core/types/wire.py): equal wire keys, or exactly one '*' wildcard. */
        _wiresMatch(a, b) {
            if (!a || !b) return false;
            if (a === '*' && b === '*') return false;
            return a === b || a === '*' || b === '*';
        },

        _scheduleEdgeUpdates(nodeId, nodeElement = null, animationDuration = 300) {
            this._updateEdgesForNode(nodeId);

            if (!nodeElement && nodeId) {
                nodeElement = this._ownById(nodeId);
            }

            if (nodeElement && nodeElement._animationTimers) {
                nodeElement._animationTimers.forEach(timer => clearTimeout(timer));
                nodeElement._animationTimers = [];
            }

            const updateCount = Math.max(3, Math.min(8, Math.ceil(animationDuration / 50)));
            const interval = animationDuration / updateCount;

            console.debug(`-->  _scheduleEdgeUpdates(): ${nodeId}`);
            for (let i = 1; i <= updateCount; i++) {
                const delay = interval * i;
                const timer = setTimeout(() => {
                    this._updateEdgesForNode(nodeId);
                }, delay);

                if (nodeElement) {
                    if (!nodeElement._animationTimers) {
                        nodeElement._animationTimers = [];
                    }
                    nodeElement._animationTimers.push(timer);
                }
            }
        },

        /** True when an edge links these two pins in either order: one edge between two pins. */
        _edgeExists(sourceNodeId, outletPinId, sinkNodeId, inletPinId) {
            return this.edgePaths.has(this._buildEdgeID(sourceNodeId, outletPinId, sinkNodeId, inletPinId)) ||
                this.edgePaths.has(this._buildEdgeID(sinkNodeId, inletPinId, sourceNodeId, outletPinId));
        },

        _getPinDirectionVector(pinElement) {
            // Get the 2D direction vector from pin data attributes
            const dirX = pinElement.dataset.pinDirX;
            const dirY = pinElement.dataset.pinDirY;
            
            if (dirX !== undefined && dirY !== undefined) {
                return [parseFloat(dirX), parseFloat(dirY)];
            }
            
            return [1, 0]; // Default fallback
        }
    }
}
</script>

<style scoped>
/* The CANVAS LADDER — ordering among the canvas root's own children.
 *
 * Local by construction: these siblings share one stacking context, so the
 * ladder never compares with the overlay ladder in app/shell.py despite the
 * larger raw numbers here. See design-guide.md §2.9.
 *
 * Cards inside the node container carry their stacking order as z-index
 * (within ±100000, negative after a Send to Back; the node container is its own
 * stacking context, so a negative card never slips under the edges), so every
 * lift above them (selected, hover, gadget, edge handles) starts at 1000000.
 *
 * NOT tokenised, deliberately: the `.connection-pin` values (10000+) inside a
 * node card, and the transient values the edge-drag paths write from JS. Both are
 * trapped in a node's own stacking context and rank nothing at this level — a
 * pin's 10000 does not beat the resize gadget's `--hw-z-canvas-gadget`. The
 * comments at those sites carry the reasoning; a token name would only make
 * them look comparable to these, which is the exact confusion to avoid.
 */
.graph-canvas {
    position: relative;
    overflow: visible;

    --hw-z-canvas-edges: 1;
    --hw-z-canvas-nodes: 2;
    --hw-z-canvas-marquee: 999;
    --hw-z-canvas-selected: 1000000;
    --hw-z-canvas-hover: 1000001;
    --hw-z-canvas-gadget: 1000002;
}

.debug-info {
    position: absolute;
    top: 10px;
    left: 10px;
    background: rgba(0, 0, 0, 0.8);
    color: white;
    padding: 8px 12px;
    border-radius: 4px;
    font-size: 12px;
    z-index: var(--hw-z-canvas-selected, 1000);
}

.hw-stage-origin {
    position: absolute;
    pointer-events: none;
    overflow: visible;
}

.connection-svg {
    position: absolute;
    top: 0;
    left: 0;
    pointer-events: auto;
    z-index: var(--hw-z-canvas-edges, 1);
}

.node-container {
    position: absolute;
    top: 0;
    left: 0;
    pointer-events: none;
    z-index: var(--hw-z-canvas-nodes, 2);
}

.graph-canvas.dragging {
    cursor: grabbing;
}

.selection-box {
    position: absolute;
    border: 2px solid rgba(74, 144, 226, 0.8);
    background-color: rgba(74, 144, 226, 0.1);
    pointer-events: none;
    z-index: var(--hw-z-canvas-marquee, 999);
    border-radius: 2px;
}

/* Single-node resize gadget: a thin accent outline + 8 edge/corner grips.
   Wrapper is pointer-events:none (set inline); only the grips are interactive.
   Colors ride the selection token (falls back to the accent) — no hardcoded
   blues (design rule). */
.hw-resize-gadget {
    --hw-grip: var(--hw-node-selected, var(--hw-accent, #4a90e2));
    /* Above the node it tracks, whatever that node's z-index: its stacking
       order, or in the patch the selected lift (`--hw-z-canvas-selected`, one
       more on hover). The gadget is a sibling of that node's container in the same
       stacking context, so at any lower value the node paints over it and the
       EDGE grips stop hit-testing: they sit at -4px, half over the card, so
       elementFromPoint at a grip's centre returns the card and the mousedown
       never reaches onResizeGripDown.
       This necessarily puts the grips over the pins as well — a pin's
       z-index:10000 is trapped inside the node's own stacking context and
       cannot lift it above the gadget. That tie is broken in
       onResizeGripDown, which hands the gesture back to any pin under the
       cursor. The gadget itself is pointer-events:none, so only the grips
       take pointer events. */
    z-index: var(--hw-z-canvas-gadget, 1000002);
    outline: 1px solid color-mix(in srgb, var(--hw-grip) 70%, transparent);
    outline-offset: 0;
}

.hw-resize-grip {
    position: absolute;
    pointer-events: auto;
}

/* Edge grips: invisible strips spanning the edge (hit area only). */
.hw-resize-grip[data-handle="right"]  { top: 0; right: -4px; width: 8px; height: 100%; cursor: ew-resize; background: transparent; }
.hw-resize-grip[data-handle="left"]   { top: 0; left: -4px; width: 8px; height: 100%; cursor: ew-resize; background: transparent; }
.hw-resize-grip[data-handle="bottom"] { left: 0; bottom: -4px; height: 8px; width: 100%; cursor: ns-resize; background: transparent; }
.hw-resize-grip[data-handle="top"]    { left: 0; top: -4px; height: 8px; width: 100%; cursor: ns-resize; background: transparent; }

/* Corner grips: hollow circles — canvas-fill center, accent ring, so they
   read over any node content. Centered on the corner via a -50% offset. */
.hw-resize-grip[data-handle="bottom-right"],
.hw-resize-grip[data-handle="top-left"],
.hw-resize-grip[data-handle="top-right"],
.hw-resize-grip[data-handle="bottom-left"] {
    width: 11px;
    height: 11px;
    border-radius: 50%;
    background: var(--hw-canvas-bg, #12141a);
    border: 1.5px solid var(--hw-grip);
    box-sizing: border-box;
    transition: transform 0.08s ease, background 0.08s ease;
}
.hw-resize-grip[data-handle="bottom-right"] { right: 0; bottom: 0; transform: translate(50%, 50%);   cursor: nwse-resize; }
.hw-resize-grip[data-handle="top-left"]     { left: 0;  top: 0;    transform: translate(-50%, -50%); cursor: nwse-resize; }
.hw-resize-grip[data-handle="top-right"]    { right: 0; top: 0;    transform: translate(50%, -50%);  cursor: nesw-resize; }
.hw-resize-grip[data-handle="bottom-left"]  { left: 0;  bottom: 0; transform: translate(-50%, 50%);  cursor: nesw-resize; }

/* Hover: fill the circle and swell slightly (compose with the corner's own
   translate so the dot stays centered on its corner). */
.hw-resize-grip[data-handle="bottom-right"]:hover { background: var(--hw-grip); transform: translate(50%, 50%)   scale(1.25); }
.hw-resize-grip[data-handle="top-left"]:hover     { background: var(--hw-grip); transform: translate(-50%, -50%) scale(1.25); }
.hw-resize-grip[data-handle="top-right"]:hover    { background: var(--hw-grip); transform: translate(50%, -50%)  scale(1.25); }
.hw-resize-grip[data-handle="bottom-left"]:hover  { background: var(--hw-grip); transform: translate(-50%, 50%)  scale(1.25); }

.graph-canvas.box-selecting {
    cursor: crosshair !important;
}

.graph-canvas.box-selecting * {
    cursor: crosshair !important;
}

[data-node-id] {
    z-index: 10;
    pointer-events: auto;
    cursor: grab;
    user-select: none;
}

/* Hover — subtle accent border; distinct from selected glow and active ring */
[data-node-id]:hover {
    cursor: grab;
    outline: 1px solid var(--hw-accent-hover) !important;
    outline-offset: 1px;
}

/* A card's own z-index is its stacking order (UINode). The patch lifts a hovered,
   selected or dragged card above every other; a stage canvas (data-hw-stage) keeps the
   order, so a card dragged behind others stays behind them. */
.graph-canvas:not([data-hw-stage]) [data-node-id].node-selected {
    z-index: var(--hw-z-canvas-selected, 1000000) !important;
}

.graph-canvas:not([data-hw-stage]) [data-node-id]:hover,
.graph-canvas:not([data-hw-stage]) [data-node-id].dragging-node {
    z-index: var(--hw-z-canvas-hover, 1000001) !important;
}

[data-node-id].dragging-node {
    cursor: grabbing !important;
    box-shadow: 0 8px 25px rgba(0, 0, 0, 0.15) !important;
    transform: translateZ(0);
    outline: none !important;
}

[data-node-id]:active {
    cursor: grabbing;
}

/* Selected — soft shadow glow ring; suppress default outline */
[data-node-id].node-selected {
    outline: none !important;
    box-shadow: 0 8px 25px var(--hw-node-shadow),
        0 0 0 2px var(--hw-node-selected) !important;
}

[data-node-id].node-selected:hover {
    outline: none !important;
    box-shadow: 0 12px 35px var(--hw-node-shadow),
        0 0 0 2px var(--hw-node-selected) !important;
}

/* Active — crisp accent ring layered on top; must survive hover and selected */
[data-node-id].node-active {
    outline: 2px solid var(--hw-node-active) !important;
    outline-offset: 2px;
}

[data-node-id].node-active:hover {
    outline: 2px solid var(--hw-node-active) !important;
    outline-offset: 2px;
}

[data-node-id].node-selected.node-active {
    outline: 2px solid var(--hw-node-active) !important;
    outline-offset: 2px;
    box-shadow: 0 8px 25px var(--hw-node-shadow),
        0 0 0 2px var(--hw-node-selected) !important;
}

[data-node-id].node-selected.node-active:hover {
    outline: 2px solid var(--hw-node-active) !important;
    outline-offset: 2px;
    box-shadow: 0 12px 35px var(--hw-node-shadow),
        0 0 0 2px var(--hw-node-selected) !important;
}
</style>

<style>
/* The level mode gate on card content (pointer and keyboard) is AccessGate's
 * (ui/components/access_gate), mounted once per page. */
/* Below edit a pin starts no edge, so it drops the crosshair; !important beats the pin's inline cursor. */
.graph-canvas:not([data-hw-level-mode="edit"]) .ui-node-slot .connection-pin { cursor: default !important; }

/* An Inset's interior takes input only on its operable widgets, in every mode the
 * gate above allows; any other press lands on the host card. Its pins are hidden. */
.graph-canvas [data-hw-inset] *:not(.hw-requires-operate):not(.hw-requires-operate *) {
    pointer-events: none !important;
}
:where(.graph-canvas [data-hw-inset] .hw-requires-operate) { pointer-events: auto; }
/* A stricter (or unknown) stamp nested in an operable widget is inert again: nesting only tightens. */
.graph-canvas [data-hw-inset] .hw-requires-operate .hw-requires:not(.hw-requires-operate):not(.hw-requires-view),
.graph-canvas [data-hw-inset] .hw-requires-operate .hw-requires:not(.hw-requires-operate):not(.hw-requires-view) * {
    pointer-events: none !important;
}
.graph-canvas [data-hw-inset] [data-pin-id] { display: none !important; }

/* Below edit a card selects but does not move: drop the move cursor its container
 * sets inline (and the grab cursor of the rules below); children keep their own. */
.graph-canvas[data-hw-level-mode="view"] [data-node-id],
.graph-canvas[data-hw-level-mode="operate"] [data-node-id] {
    cursor: default !important;
}

/* Global styles for connection pins */
.connection-pin {
    /* Named properties, never `all`: these four are the only ones the rules
     * below animate. Trap — the move handler rewrites pin classes on every
     * mousemove during a wire, and `all` turns each rewrite into a bundle of
     * transitions whose `transitionstart` events bubble to the card, where they
     * are indistinguishable from the magnifier's (see _setupHoverObserver). */
    transition: transform 0.2s ease, filter 0.2s ease, box-shadow 0.2s ease,
        border-color 0.2s ease !important;
    pointer-events: all !important;
    position: relative !important;
    z-index: 10000 !important;

    /* Force the element to be exactly the size of the icon */
    line-height: 1 !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    
    /* Remove any text spacing that extends the box */
    letter-spacing: 0 !important;
    word-spacing: 0 !important;
    
    /* Clip the hover area to the element bounds */
    overflow: hidden !important;
}

/* Pin transforms compose scale with the layout rotation.
 *
 * A vertical LayoutDirection rotates the pin glyph 90deg via --hw-pin-rotate
 * (set inline by render_pin). Every scale below must carry that rotation
 * through, because `transform` is a single property: writing `scale(1.4)`
 * alone silently un-rotates the pin for as long as the state lasts, which is
 * what made pins snap back to horizontal on hover. Same reason the JS
 * magnifier/drag paths write `var(--hw-pin-rotate,) scale(...)` rather than a
 * bare scale. The empty fallback (`,`) resolves to nothing for horizontal
 * layouts, leaving the transform exactly as it was. */
.connection-pin {
    transform: var(--hw-pin-rotate, );
}

/* A node title's info icon shows only while the pointer is over its card. */
.hw-node-docs { opacity: 0; transition: opacity 0.15s; cursor: help; font-size: 16px; }
[data-node-id]:hover .hw-node-docs { opacity: 0.55; }
.hw-node-docs:hover { opacity: 1 !important; }

.connection-pin:hover {
    transform: var(--hw-pin-rotate, ) scale(1.4) !important;
    filter: brightness(1.2) !important;
    z-index: 10001 !important;
}

.connection-pin.connection-valid {
    box-shadow: 0 0 15px var(--hw-success) !important;
    border-color: var(--hw-success) !important;
    z-index: 10002 !important;
}

.connection-pin.connection-invalid {
    transform: var(--hw-pin-rotate, ) scale(0.8) !important;
    box-shadow: 0 0 15px var(--hw-danger) !important;
    border-color: var(--hw-danger) !important;
    z-index: 10002 !important;
    opacity: 0.8 !important;
}

.connection-pin.connection-compatible {
    box-shadow: 0 0 6px color-mix(in srgb, var(--hw-success) 60%, transparent) !important;
    border-color: color-mix(in srgb, var(--hw-success) 80%, transparent) !important;
    /* Carries --hw-pin-rotate, like every other scale in this block — see the
     * comment above it. Dropping it un-rotates every compatible pin on a
     * vertical-layout graph for as long as a wire is open. */
    transform: var(--hw-pin-rotate, ) scale(1.15) !important;
    z-index: 10001 !important;
}

/* A pin shown only while its card is hovered or an edge drag is in progress.
 * Hidden with visibility, never display: the pin keeps its box, so the drag's
 * pin index and the edges anchored to it still read a real rect. */
.connection-pin.hw-pin-reveal {
    visibility: hidden !important;
}

.node-card:hover .connection-pin.hw-pin-reveal,
.graph-canvas.edge-dragging .connection-pin.hw-pin-reveal {
    visibility: visible !important;
}

/* A selected edge glows in its own colour: a blurred copy of its path under it. */
.hw-edge-glow-path {
    stroke-width: calc(var(--hw-edge-width, 2px) + var(--hw-edge-glow-size, 12px) / 2);
    stroke-linecap: round;
    opacity: var(--hw-edge-glow-strength, 60%);
    filter: blur(calc(var(--hw-edge-glow-size, 12px) / 2));
    pointer-events: none;
}

.hw-edge-handles {
    position: absolute;
    top: 0;
    left: 0;
    width: 1px;
    height: 1px;
    overflow: visible;
    pointer-events: none;
    z-index: 1000003;
}

.hw-edge-handle {
    fill: #fff;
    stroke: var(--hw-edge-active);
    stroke-width: 2px;
    pointer-events: none;
}

/* Edge state styles - UIEdge visual feedback */
/* Specific to SVG path elements only */
path.connection-invalid {
    stroke: var(--hw-danger);
    filter: drop-shadow(0 0 4px color-mix(in srgb, var(--hw-danger) 50%, transparent));
}

path.connection-warning {
    filter: drop-shadow(0 0 4px color-mix(in srgb, var(--hw-warning) 50%, transparent));
}

/* Edge appearance. The canvas sets --hw-edge-width,
   --hw-edge-hit-padding and --hw-edge-head on its SVG; a styled edge sets
   --hw-edge-width on its path and hit area and --hw-edge-head-start/-end on
   its path; selected and active add a theme length. A missing pin colour is
   drawn as currentColor. */
.connection-svg {
    color: var(--hw-edge-default);
}

/* A head per end. The arrow class puts the graph's head at the end the wire
   type names; a styled edge overrides either end with an inline var. */
path.hw-edge {
    stroke-width: var(--hw-edge-width, 2px);
    --hw-edge-head-start: none;
    --hw-edge-head-end: var(--hw-edge-head, none);
    marker-start: var(--hw-edge-head-start);
    marker-end: var(--hw-edge-head-end);
}

path.hw-edge.edge-arrow-outlet {
    --hw-edge-head-start: var(--hw-edge-head, none);
    --hw-edge-head-end: none;
}

path.hw-edge.edge-arrow-none {
    --hw-edge-head-end: none;
}

path.hw-edge-hit {
    stroke-width: calc(var(--hw-edge-width, 2px) + var(--hw-edge-hit-padding, 8px));
}

path.hw-edge-preview {
    stroke-width: var(--hw-edge-width, 2px);
}

/* Manual-size axes are user MINIMUMS applied to the host slot (min-width /
   min-height in UINode._apply_size); content needing more space expands the
   node — nothing clips. The card must track the slot both ways, so the skin's
   own clamps (w-full min-w-64 max-w-sm) are released. Flex mechanics (the
   slot is a flex column) rather than percentages: `align-self: stretch` fills
   the cross axis (width) whatever the slot resolves to, `flex: 1 0 auto`
   grows the card into a min-height slot without ever shrinking below its
   content. */
/* --8<-- [start:node-card-manual-resize] */
/* `>`: the slot's own card only, never the cards an Inset draws inside it. */
.ui-node-slot[data-node-props-size-adapt="manual"] > .node-card,
.ui-node-slot[data-node-props-size-adapt="manual_width"] > .node-card {
    align-self: stretch !important;
    width: auto !important;
    min-width: 0 !important;
    max-width: none !important;
}
.ui-node-slot[data-node-props-size-adapt="manual"] > .node-card,
.ui-node-slot[data-node-props-size-adapt="manual_height"] > .node-card {
    flex: 1 0 auto !important;
}
/* --8<-- [end:node-card-manual-resize] */

/* --8<-- [start:widget-container-sizing] */
/* A widget's EXISTENCE no longer implies its visibility (2026-09): NodeDetail
 * is a CSS filter now (see node-detail-css-classes below), so a widget can
 * exist, be built, hold state and receive server pushes while CSS-hidden at
 * a low rank. This block is SIZE only — the max-height ceiling — and applies
 * whether or not the widget is currently shown.
 *
 * History: this used to be a reveal (opacity 0 / max-height 0 by default,
 * restored on .node-selected), then briefly a construction gate (every
 * widget was built only at WIDGETS+ and displayed unconditionally once
 * built). What survives verbatim through both changes is the SIZE contract:
 * the 200px default ceiling and the `overflow: hidden` that enforces it. */
[data-node-id] .widget-container {
    max-height: 200px !important;
    overflow: hidden !important;
}
/* --8<-- [end:widget-container-sizing] */

/* --8<-- [start:node-detail-css-classes] */
/* NodeDetail (ADR 0032, 5-rank CSS-filter redesign, 2026-09) drives visibility
 * the same way LOD does (pan.vue): a resolved value is stamped as a DOM
 * attribute — data-node-props-detail, by UINode._apply_detail_attr — and CSS
 * hides whatever the rank excludes via descendant combinators. Every element
 * below is ALWAYS BUILT; nothing here is a construction gate. See
 * node_skin.py's `_render_*` methods for where each class is written.
 *
 * Ranks, low to high: pins < pins_all < widgets < labels < full. Each rule
 * below hides what a rank does NOT yet include — so `pins` (the floor) hides
 * all four classes, and `full` hides none of them (no rule matches it).
 *
 * `display: none`, matching pan.vue's LOD rules and the perf/detail-via-css
 * probe: takes the elements out of layout and paint, not just opacity, which
 * is what the pan-performance measurement (decision A) actually tested.
 *
 * `!important` is required, not decorative: `.hw-detail-pins_all` lands on
 * the same `ui.icon` element as `.connection-pin`, whose own block above sets
 * `display: inline-flex !important` for hover/z-index reasons unrelated to
 * NodeDetail. A plain `display: none` here loses to that regardless of
 * selector specificity — !important always wins over non-!important — so an
 * unlinked pin kept rendering at PINS with no error and no visible sign the
 * rule had even matched. */
[data-node-props-detail="pins"] .hw-detail-pins_all,
[data-node-props-detail="pins"] .hw-detail-widget,
[data-node-props-detail="pins"] .hw-detail-label,
[data-node-props-detail="pins"] .hw-detail-diagnostic,
[data-node-props-detail="pins_all"] .hw-detail-widget,
[data-node-props-detail="pins_all"] .hw-detail-label,
[data-node-props-detail="pins_all"] .hw-detail-diagnostic,
[data-node-props-detail="widgets"] .hw-detail-label,
[data-node-props-detail="widgets"] .hw-detail-diagnostic,
[data-node-props-detail="labels"] .hw-detail-diagnostic {
    display: none !important;
}
/* --8<-- [end:node-detail-css-classes] */

/* ---- Declared size box (@widget(min_width=, min_height=, max_height=)) ----
   Stamped by haywire/ui/widget/sizing.py through the one render funnel every
   skin calls (BaseSkin.render_widget), so custom skins inherit this without
   cooperating. See docs/components/widgets/widget-canon.md. The markers are
   classes: a Quasar field root (ui.select, ui.input) keeps only class and style
   and moves every other attribute to an inner element. */

/* All four rules below were scoped to `.node-selected` while widget visibility
   was a reveal. They are size declarations, not visibility ones, so they now
   apply to every node whose rank built the widget — see the sizing block
   above. Each rule's VALUE is unchanged; only the selector lost its
   `.node-selected`. */

/* max_height — a definite px ceiling replacing the 200px default, for a widget
   whose CONTENT is unbounded (a long label, a growing list). Must stay a fixed
   px value, never a percentage: a percentage of an auto-height ancestor
   resolves to none, so the ceiling silently stops applying. */
[data-node-id] .widget-container.hw-widget-max-height {
    max-height: var(--hw-widget-max-height) !important;
}

/* min_width alone — inline-axis containment. The width stops coming from
   content (killing the floor, see below) while the height still does, so
   content with an intrinsic aspect ratio keeps growing proportionally as the
   node widens. Full containment would flatten it to a fixed-height box. */
[data-node-id] .widget-container.hw-widget-inline-box {
    contain: inline-size !important;
    contain-intrinsic-width: var(--hw-widget-min-width) !important;
    max-height: var(--hw-widget-max-height, none) !important;
}

/* min_width + min_height — the widget's declared INTRINSIC box. Size containment
   makes the browser size this element as if it had no contents, so its children
   stop contributing to the node's size floor.

   That floor is not computed in Python: the resize gadget writes a min-width /
   min-height onto the host slot and reads offsetWidth/offsetHeight back
   (onResizeGripDown above), so it is whatever CSS intrinsic sizing produces —
   the max-content size of the card subtree. A widget holding an <img> floors
   its node at the image's NATURAL pixel size (1280px for a 720p frame), and no
   percentage can cap it: percentages resolve to auto during intrinsic sizing.
   contain-intrinsic-size substitutes the declared box for that vote, so the
   node shrinks to the box while the widget still grows into a bigger card —
   containment removes content from the calculation, it does not stop the
   element being stretched by its parent.

   Growth needs the ceiling gone, so a boxed widget opts out of the 200px
   default. Declaring max_height too puts the ceiling back (the var resolves)
   at the cost of capping growth there. */
[data-node-id] .widget-container.hw-widget-box {
    contain: size !important;
    contain-intrinsic-size: var(--hw-widget-min-width) var(--hw-widget-min-height) !important;
    max-height: var(--hw-widget-max-height, none) !important;
}

.connection-suggestion {
    opacity: 0.3 !important;
    stroke-width: var(--hw-edge-width, 2px) !important;
    stroke-dasharray: 12 6 !important;
}

.connection-suggestion-nearest {
    opacity: 0.8 !important;
    stroke-dasharray: 8 4 !important;
    stroke-width: calc(var(--hw-edge-width, 2px) + 1px) !important;
}
</style>