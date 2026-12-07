from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from nicegui import events, ui

from haywire.ui.components.debug_overlay.debug_overlay import DebugOverlay
from haywire.ui.components.minimap.minimap import MinimapCanvas
from haywire.ui.components.zoom.settings import EditorPanZoomSettings

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Viewport:
    """Where a canvas is looking: zoom, plus the pan offset in container pixels.

    The pair a caller needs to put a canvas back where it was — ``zoom`` then
    ``pan_x`` / ``pan_y``, matching ``set_zoom`` and ``set_pan``.
    """

    zoom: float
    pan_x: float
    pan_y: float
    width: float | None = None
    height: float | None = None
    """The container's size in pixels when the client reported it; ``None`` if it did not."""


class ZoomPanContainer(ui.element, component="pan.vue"):
    """A Vue-based zoom and pan container for NiceGUI.

    Features:
    - Mouse wheel zoom in/out
    - Click and drag to pan
    - Trackpad pinch to zoom, two-finger swipe to pan
    - Zoom to fit functionality
    - Configurable via EditorPanZoomSettings (live-updates on setting change)

    The viewport is owned by the Vue side; Python holds only the last SETTLED
    value, refreshed once per gesture and read through ``get_viewport()``.
    Anything that wants the viewport live is client-side and should read the
    ``zoom-pan-state`` CustomEvent instead, as the minimap and the debug
    overlay do.

    Readiness marks, for scripted clients (browser tests, documentation scenes): the
    container's root carries ``data-hw-fit-pending`` from the start and gains
    ``data-hw-fit-done`` once the client's first viewport report has been answered, two
    frames after the ``_on_ready`` callback's moves (``fitToContent`` fits two frames
    after it is called). A canvas with no ``_on_ready`` is marked after that first report
    alone. ``tests/ui/harness/nav.py``'s ``wait_for_canvas_settled`` waits for the mark.
    A chunked graph load fits once more when its last chunk is mounted, after the mark.
    """

    def __init__(
        self,
        initial_zoom: float = 1.0,
        **kwargs,
    ) -> None:
        """Initialize the ZoomPanContainer.

        Args:
            initial_zoom: Initial zoom level (default: 1.0)
        """
        self._pz_settings = EditorPanZoomSettings()

        # Generate unique ID for this container
        self.container_id = f"zoom-pan-{uuid.uuid4().hex[:8]}"

        # Called once when the Vue component first mounts (first transform-changed event).
        self._on_ready: Callable | None = None

        # Whether the first viewport report has been answered and data-hw-fit-done queued.
        self._fit_marked = False

        # Minimap instance — created in _setup_container after DOM is ready
        self.minimap: MinimapCanvas | None = None

        # Debug/performance overlay — created in _setup_container after DOM is ready
        self.debug_overlay: DebugOverlay | None = None

        # Last SETTLED viewport, one update per gesture (see pan.vue's
        # _updateTransformDirect). Held so it can be read synchronously — a
        # client round-trip is not available on the paths that would want it
        # most, such as disconnect or shutdown. None until the client has
        # reported once; see get_viewport.
        self._viewport: Viewport | None = None

        super().__init__(**kwargs)

        # Setup the container structure
        self._setup_container()

        # Set initial Vue component props from settings
        self._props["container-id"] = self.container_id
        self._props["initial-zoom"] = initial_zoom
        self._apply_settings_props()

        # Set up Python event handlers
        self.on("transform-changed", self._handle_transform_changed)

        # Subscribe to settings changes — fires via _on_global_change in Settings base
        self._pz_settings._subscribe(self._on_setting_changed)

    def _apply_settings_props(self) -> None:
        """Push current settings values to Vue props."""
        pz = self._pz_settings
        self._props["max-zoom"] = pz.max_zoom
        self._props["min-zoom"] = pz.min_zoom
        self._props["zoom-sensitivity"] = pz.zoom_sensitivity
        self._props["pan-sensitivity"] = pz.pan_sensitivity
        self._props["cull-enabled"] = pz.cull_enabled
        self._props["cull-min-nodes"] = pz.cull_min_nodes
        self._props["cull-min-zoom"] = pz.cull_min_zoom

    def _on_setting_changed(self, name: str, value, old) -> None:
        """Propagate a pan/zoom settings change to the Vue component immediately."""
        prop_map = {
            "max_zoom": "max-zoom",
            "min_zoom": "min-zoom",
            "zoom_sensitivity": "zoom-sensitivity",
            "pan_sensitivity": "pan-sensitivity",
            "cull_enabled": "cull-enabled",
            "cull_min_nodes": "cull-min-nodes",
            "cull_min_zoom": "cull-min-zoom",
        }
        if name in prop_map:
            self._props[prop_map[name]] = value
            self.update()

    def _setup_container(self) -> None:
        """Setup the basic container structure."""
        self.classes("zoom-pan-container")
        self.style("position: relative; overflow: hidden; width: 100%; height: 100%;")
        # Set the unique ID
        self.props(f'id="{self.container_id}"')
        # Readiness mark: data-hw-fit-done joins it once the first fit has run (see the class docstring).
        self.props("data-hw-fit-pending")

        # Create the content container that will be transformed
        with self:
            self.content_container = ui.element("div").classes("zoom-pan-content")
            self.content_container.style(
                "position: absolute; "
                "transform-origin: 0 0; "
                "transition: transform 0.2s ease-out; "
                "width: max-content; "
                "height: max-content; "
                "min-width: 100%; "
                "min-height: 100%;"
            )

        # Minimap is placed in the 'overlay' slot of ZoomPanContainer — a sibling of
        # .zoom-pan-content so it is not affected by the pan/zoom transform, but is
        # still a DOM child of the container div (required for position: absolute).
        with self.add_slot("overlay"):
            self.minimap = MinimapCanvas(zoom_container=self)
            self.debug_overlay = DebugOverlay(zoom_container=self)

    def _handle_transform_changed(self, e: events.GenericEventArguments) -> None:
        """Handle zoom change events from Vue component."""
        try:
            self._viewport = Viewport(
                zoom=float(e.args["zoom"]),
                pan_x=float(e.args["panX"]),
                pan_y=float(e.args["panY"]),
                width=float(e.args["width"]) if e.args.get("width") else None,
                height=float(e.args["height"]) if e.args.get("height") else None,
            )
            if self._on_ready is not None:
                cb_name = self._on_ready.__name__ if hasattr(self._on_ready, "__name__") else self._on_ready
                _log.info(f"[ZoomPan] _on_ready firing, cb={cb_name}")
                cb = self._on_ready
                self._on_ready = None
                cb()
                _log.info("[ZoomPan] _on_ready cb returned")
            if not self._fit_marked:
                self._fit_marked = True
                # Queued after the callback's moves, so it runs after them on the client.
                self.run_method("markFitDone")
        except Exception as ex:
            _log.warning(f"ZoomPanContainer._handle_transform_changed: {ex}")

    def get_viewport(self) -> Viewport | None:
        """Where the canvas is currently looking, or ``None`` if it has not said yet.

        Reads the last value the client reported — one per settled gesture, so
        it is at most a gesture behind and never mid-drag. It is deliberately
        synchronous: the callers this exists for (persisting a viewport on tab
        close, on disconnect, at shutdown) cannot await a round trip to a
        browser that may already be gone.

        ``None`` is a real answer, not an error, and callers must handle it.
        The client reports on its FIRST transform — which for a graph is the
        centre-on-open fit — so a ``None`` means no canvas ever mounted (a tab
        built but never shown, a client that dropped during load). Substituting
        a default here would be worse than saying nothing: persisting a zoom of
        1.0 at pan (0, 0) for a graph the user never looked at would, on
        restore, drop them somewhere the content isn't.

        To put a canvas back, feed it to ``set_zoom`` then ``set_pan``.
        """
        return self._viewport

    def get_viewport_centre(self) -> tuple[float, float] | None:
        """The content-space point at the middle of the last-reported viewport, or ``None``.

        ``None`` while the client has not reported a viewport or the container's size.
        Content space is the space nodes are positioned in, as ``center_on`` takes it.

        Example::

            container.get_viewport_centre()   # (3750.0, 3750.0) after center_on(3750, 3750)
        """
        v = self._viewport
        if v is None or not v.width or not v.height or not v.zoom:
            return None
        return (v.width / 2 - v.pan_x) / v.zoom, (v.height / 2 - v.pan_y) / v.zoom

    def set_canvas_size(self, width: int, height: int) -> None:
        """Push new canvas dimensions to the Vue zoom/pan container and minimap."""
        self._props["canvasWidth"] = width
        self._props["canvasHeight"] = height
        self.update()
        if self.minimap:
            self.minimap.set_canvas_size(width, height)

    def zoom_in(self) -> None:
        """Zoom in programmatically."""
        self.run_method("zoomIn")

    def zoom_out(self) -> None:
        """Zoom out programmatically."""
        self.run_method("zoomOut")

    def reset_view(self) -> None:
        """Reset zoom and pan to initial values."""
        self.run_method("resetView")

    def fit_to_content(self) -> None:
        """Automatically fit the content to the container."""
        self.run_method("fitToContent")

    def fit_to_rect(self, min_x: float, min_y: float, max_x: float, max_y: float) -> None:
        """Zoom and pan so the given content-space rectangle fills the viewport.

        Uses the same padding and zoom limits as :meth:`center_on_content`. Does
        nothing while the container is not on screen (it measures zero).
        """
        self.run_method("fitToRect", min_x, min_y, max_x, max_y)

    def center_on_content(self) -> None:
        """Fit all content into view. Must be called after Vue component is mounted."""
        _log.info("[ZoomPan] center_on_content → run_method('fitToContent')")
        self.run_method("fitToContent")

    def set_zoom(self, zoom: float, center_x: float | None = None, center_y: float | None = None) -> None:
        """Set zoom level programmatically."""
        if center_x is not None and center_y is not None:
            self.run_method("setZoom", zoom, center_x, center_y)
        else:
            self.run_method("setZoom", zoom)

    def set_pan(self, x: float, y: float) -> None:
        """Set pan position programmatically."""
        self.run_method("setPan", x, y)

    def center_on(self, content_x: float, content_y: float) -> None:
        """Pan so that the given content-space point is centered in the viewport.

        Must be called after the Vue component is mounted (_on_ready or later).
        Does nothing while the container is not on screen (it measures zero).
        """
        self.run_method("centerOn", content_x, content_y)

    def __enter__(self):
        """Context manager entry - enter the content container if it exists, otherwise self."""
        if hasattr(self, "content_container") and self.content_container:
            return self.content_container.__enter__()
        else:
            return super().__enter__()

    # Canonical context-manager signature; NiceGUI's Element.__exit__ uses *_.
    def __exit__(self, exc_type, exc_value, traceback):  # ty: ignore[invalid-method-override]
        """Context manager exit."""
        if hasattr(self, "content_container") and self.content_container:
            return self.content_container.__exit__(exc_type, exc_value, traceback)
        else:
            return super().__exit__(exc_type, exc_value, traceback)
