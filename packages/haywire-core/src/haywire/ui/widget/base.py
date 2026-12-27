from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

from nicegui.elements.mixins.disableable_element import DisableableElement

from haywire.core.graph.scheduler import LoopScheduler
from haywire.core.types import WidgetModel
from haywire.ui.utils import anchor_cleanup_to_element, on_event_loop
from haywire.ui.widget.binding import PropertyBinding
from haywire.ui.widget.converters import BindingConverter, BindingMode, PrimitiveUnwrappingConverter
from haywire.ui.widget.interface import IWidget

# design-guide.md §2.11: the manual disabled treatment for elements that
# don't support Quasar :disable. Always applied/removed as a pair via
# style(add=)/style(remove=) — Element.style("") does NOT clear styles.
DISABLED_STYLE = "opacity: 0.5; pointer-events: none;"


class BaseWidget(IWidget, ABC):
    """Base class of a widget: the control that shows and edits one value.

    A widget renders a port's value on a node card, or a setting's in a panel row.
    Implement ``build()``, which returns the NiceGUI root element, and connect the
    value to the view in one of two ways:

    - ``bind()`` each element that shows a value, or a field of it; the binding
      writes the element on every change of the value, and the value on every
      edit of the element.
    - override ``on_model_changed()`` and drive the view yourself, for a display
      of the whole value such as an image preview.

    ``self.port`` is the model the host hands the widget: ``id``,
    ``widget_config``, ``data`` (the field), ``get_value()`` and ``set_value()``.
    Its writes go through the host's edit route, which decides whether the edit
    is allowed and marks the graph unsaved; a refused write returns ``False``,
    and the widget shows the model's value again. A widget rendered without a
    route is read-only. ``self._config`` holds the ``config()`` of the call
    site; the widget's own options are under its ``"properties"`` key.

    When the library reloads, a widget already on screen keeps its old class; one
    built afterwards uses the new class.

    Example::

        @widget(description="A rotary knob")
        class KnobWidget(BaseWidget):
            def build(self):
                props = self._config.get("properties", {})
                knob = ui.knob(value=0, min=props.get("min", 0), max=props.get("max", 1))
                return self.bind(knob, converter=PrimitiveUnwrappingConverter(default_value=0.0))
    """

    def __init__(self, port: WidgetModel):
        self.port = port
        self.port_id: str = port.id
        widget_config = port.widget_config if hasattr(port, "widget_config") and port.widget_config else {}
        self._config: dict[str, Any] = widget_config

        self.ui_element: Any | None = None
        self._bindings: list[PropertyBinding] = []
        self._model_dispatch_cb: Any | None = None
        # The exact DataField the dispatch cb was subscribed to. Captured at
        # render so cleanup unsubscribes from the SAME object — promotion/demotion
        # swaps ``port._data`` underneath us (port.unbind_field recreates the
        # field), so re-reading ``self.port.data`` at cleanup would target the
        # wrong event and raise "x not in list".
        self._dispatch_field: Any | None = None
        # Set while a redraw handed to the loop by a write from another thread waits to run.
        self._redraw_pending: bool = False
        self._redraw_lock = threading.Lock()
        self._cleaned_up: bool = False
        self.logger = logging.getLogger(__name__)

    # ---- FLOOR ----------------------------------------------------------
    @abstractmethod
    def build(self) -> Any:
        """Construct and return the NiceGUI root element for this widget."""
        ...

    def get_value(self) -> Any:
        """Return the current value of the port or setting this widget shows."""
        return self.port.get_value()

    def accepts_write(self) -> bool:
        """Return whether a write from this widget would land now.

        False while an edge's value stands in front of the own value, or while
        the field holds no own value (see ``DataField.accepts_own_value``).
        Whether the edit is allowed at all is the model's to decide: a routed
        model's ``set_value`` returns ``False`` when the host's edit route
        refuses it.
        """
        data = self.port.data
        return not data.has_linked_value() and data.accepts_own_value()

    def set_value(self, value: Any) -> None:
        """Write *value* to the model, unless ``accepts_write()`` refuses.

        A write the model refuses (its ``set_value`` returns ``False``, as a
        routed model does when the edit route refuses) is treated the same
        way: the widget shows the model's value again.
        """
        if not self.accepts_write() or self.port.set_value(value) is False:
            self.on_model_changed(self.port.get_value())

    def _size_overrides(self) -> Mapping[str, Any]:
        """The port's widget_config — i.e. ``config(min_width=320)`` at the call site.

        Supplies the per-call-site half of the declared size box; the class-level
        half and the resolution itself live on :class:`IWidget`.
        """
        return self._config

    def set_enabled(self, enabled: bool) -> None:
        """Enable/disable this widget's rendered root element.

        Display/interaction only — the model stays fully writable; external
        cell changes keep syncing into the view. Prefers Quasar ``:disable``
        (design-guide §2.11) when the root is a NiceGUI DisableableElement;
        container roots fall back to the §2.11 opacity+pointer-events style,
        removed again on re-enable via ``style(remove=...)``. Safe no-op
        before ``render()`` and after ``cleanup()`` (``ui_element is None``),
        and for stand-in elements without ``.style()`` (headless tests).
        """
        el = self.ui_element
        if el is None:
            return
        if isinstance(el, DisableableElement):
            el.set_enabled(enabled)
        elif hasattr(el, "style"):
            if enabled:
                el.style(remove=DISABLED_STYLE)
            else:
                el.style(add=DISABLED_STYLE)

    def on_model_changed(self, value: Any) -> None:
        """Show ``value`` in the view; called on every change of the value and once at render.

        Always called on NiceGUI's event loop, or while no loop runs. A value written
        on another thread (a node's worker) is shown once the loop gets to it; writes
        made before then are shown together, as the value the model holds by then.
        Not called once the widget is cleaned up.

        The default refreshes every ``bind()``-ed element. Override it to drive the
        view yourself, and call ``super().on_model_changed(value)`` first if the
        widget also has ``bind()``-ed elements; without the call, the override
        alone keeps the view in step.

        Args:
            value: The value the model holds now.

        Example::

            def on_model_changed(self, value):
                super().on_model_changed(value)
                self._swatch.style(f"background: {value.hex}")
        """
        for binding in self._bindings:
            binding.sync_to_view()

    # ---- SUGAR ----------------------------------------------------------
    def bind(
        self,
        element: Any,
        *,
        to: str = "value",
        prop: str = "value",
        event: str = "update:modelValue",
        converter: BindingConverter | None = None,
        one_way: bool = False,
    ) -> Any:
        """Bind ``element.prop`` to the model value, or to a field of it.

        Call it in ``build()``, once per element that shows a value. The binding
        writes the element on every change of the value and, unless ``one_way``,
        writes the value back on each ``event`` of the element.

        Args:
            element: The NiceGUI element to bind.
            to: The model field: ``"value"`` for the whole value, or a field path of
                a structured value (``"x"``, ``"position.x"``).
            prop: The element property that shows it; ``"text"`` for a label.
            event: The element event that signals a user's edit.
            converter: Translates between the model value and the view value;
                ``PrimitiveUnwrappingConverter()`` if omitted.
            one_way: Show the value only, for a read-only element.

        Returns:
            ``element``, so the call composes inside ``with ui.row():`` blocks.

        Example::

            def build(self):
                with ui.row() as root:
                    self.bind(ui.number(label="X"), to="x")
                    self.bind(ui.number(label="Y"), to="y")
                return root
        """
        binding = PropertyBinding(
            source_property=to,
            target_property=prop,
            target_event=event,
            converter=converter or PrimitiveUnwrappingConverter(),
            mode=BindingMode.ONE_WAY if one_way else BindingMode.TWO_WAY,
            owner=self,
        )
        binding._pending_element = element  # activated once, in render()
        self._bindings.append(binding)
        return element

    # ---- RENDER + LIFECYCLE (final) -------------------------------------
    def render(self) -> Any:
        """Build the element, activate bindings exactly once, wire dispatch."""
        if self._cleaned_up:
            raise RuntimeError("Cannot render a widget after cleanup()")
        if self.ui_element is None:
            self.ui_element = self.build()

            # Activate each bind()-ed binding once, against its pending element.
            # The widget owns model→view (via _model_dispatch_cb below); each
            # binding owns only view→model, so suppress its self-subscription.
            for binding in self._bindings:
                binding.activate(self.port, binding._pending_element, subscribe_model_to_view=False)
                binding._pending_element = None  # drop the round-trip element reference

            # Single model→view dispatch channel → on_model_changed.
            self._model_dispatch_cb = lambda _: self._dispatch_model_change()
            self._dispatch_field = self.port.data
            self._dispatch_field.on_changed += self._model_dispatch_cb

            # Initial sync.
            self.on_model_changed(self.port.get_value())

            if hasattr(self.ui_element, "client"):
                # On its own element, not the page: a redraw or a page close removes it, and nothing
                # accumulates on the client across redraws.
                anchor_cleanup_to_element(self.ui_element, self.cleanup)

        return self.ui_element

    def _dispatch_model_change(self) -> None:
        """Show the model's value: at once on the loop, else once per pending hop to it."""
        if on_event_loop():
            self.on_model_changed(self.port.get_value())
            return
        # NiceGUI's outbox is not thread-safe: an element updated off the loop races its flush.
        with self._redraw_lock:
            if self._redraw_pending:
                return
            self._redraw_pending = True
        LoopScheduler().schedule(0, self._redraw_on_loop)

    def _redraw_on_loop(self) -> None:
        """Run the pending redraw with the value the model holds now, unless the widget is cleaned up."""
        # Cleared before the read, so a write after it hops again instead of being lost.
        with self._redraw_lock:
            self._redraw_pending = False
        if self._cleaned_up:
            return
        self.on_model_changed(self.port.get_value())

    def cleanup(self) -> None:
        """Release the widget: its subscription to the value, its bindings, then ``_on_cleanup()``.

        Called when the element is removed or the page closes; calling it again does
        nothing. Do not override it: override ``_on_cleanup()`` to release what the
        subclass owns, so this teardown always runs.
        """
        if self._cleaned_up:
            return
        if self._model_dispatch_cb is not None and self._dispatch_field is not None:
            try:
                self._dispatch_field.on_changed -= self._model_dispatch_cb
            except Exception as e:
                self.logger.warning(f"Failed to drop model dispatch: {e}", exc_info=True)
        self._model_dispatch_cb = None
        self._dispatch_field = None

        for binding in self._bindings:
            binding.deactivate()
        self._bindings.clear()

        self._on_cleanup()

        self.ui_element = None
        self._cleaned_up = True

    def _on_cleanup(self) -> None:
        """Release what the subclass owns (a backend, a timer, a widget built inside it).

        ``cleanup()`` calls it last.
        """
        ...
