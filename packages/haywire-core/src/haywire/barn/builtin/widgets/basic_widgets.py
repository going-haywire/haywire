"""Basic widget implementations for common data types"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from nicegui import run, ui
from nicegui.events import ValueChangeEventArguments

from haywire.barn.builtin.types import INT
from haywire.core.types.utils import resolve_options
from haywire.ui import elements as hui
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.hover_tip import TIP_DESC_ATTR
from haywire.ui.modals import text_modal
from haywire.ui.widget.base import BaseWidget
from haywire.ui.widget.converters import DisplayTextConverter, PrimitiveUnwrappingConverter
from haywire.ui.widget.decorator import widget

log = logging.getLogger(__name__)


@widget(description="Fast number input widget")
class NumberWidget(BaseWidget):
    """Blender-style number input widget for float and int ports.

    Drag horizontally to change the value, click to type, or use
    the arrow buttons that appear on hover.

    Config options (via ``NumberWidget.config(properties={...})``):

    - ``min`` (int | float): Minimum allowed value.
    - ``max`` (int | float): Maximum allowed value.
    - ``step`` (int | float): Step increment for drag / arrows.
    - ``precision`` (int): Decimal places to display (-1 = auto from step).
      Bound to an ``INT`` port, this defaults to ``0`` (no decimal point)
      instead of the usual auto-from-step behaviour; pass ``precision``
      explicitly to override. An ``INT`` port's ``step`` defaults to ``1``.
    - ``prefix`` (str): Text shown before the value (e.g. ``'$'``).
    - ``suffix`` (str): Text shown after the value (e.g. ``'kg'``).
    - ``sensitivity`` (float): Drag sensitivity multiplier (default 1.0).

    Example::

        NumberWidget.config(properties={'min': 0, 'max': 200, 'step': 0.5})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        kwargs: dict[str, Any] = {"value": 0}

        for prop in ["min", "max", "step", "precision", "prefix", "suffix", "sensitivity"]:
            if prop in props:
                kwargs[prop] = props[prop]

        # Int-typed ports render and step in whole numbers unless the caller
        # configured otherwise. NumberDrag's own defaults (step 0.1, precision
        # derived from it) would show "5.0", and an arrow press would emit 14.1,
        # which the INT field truncates back to 14.
        if self.port.data.get_stored_type() is INT:
            kwargs.setdefault("precision", 0)
            kwargs.setdefault("step", 1)

        return self.bind(
            NumberDrag(**kwargs).classes("w-full"),
            converter=PrimitiveUnwrappingConverter(default_value=0.0),
        )


@widget(description="Fast text input widget")
class TextWidget(BaseWidget):
    """Text input widget for string ports.

    An inline single-line input plus an expand-to-modal button: the button pops
    out a full-size ``autogrow`` textarea (``text_modal``) for editing long or
    multi-line values, writing the confirmed text back through the port cell so
    the inline input re-syncs automatically.

    Config options (via ``TextWidget.config(properties={...})``):

    - ``label`` (str): Input label shown above the field.
    - ``placeholder`` (str): Placeholder text shown when the field is empty.
    - ``password`` (bool): If ``True``, input is masked as a password field.
    - ``commit`` (bool): If ``True``, write only on Enter or when the field
      loses focus. While typing, nothing is written. Default ``False``: every
      keystroke is written.

    Example::

        TextWidget.config(properties={'label': 'Name', 'placeholder': 'Enter name...'})
        # A path field whose consumer should never see a half-typed value
        TextWidget.config(properties={'commit': True})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        self._label: str = props.get("label", "")
        self._placeholder: str = props.get("placeholder", "")
        commit = bool(props.get("commit", False))

        # The row is the widget root; the bound input is the model→view target,
        # so binding still drives the input exactly as before. The expand button
        # is chrome beside it (view-only — it writes through set_value on confirm).
        with ui.row().classes("w-full flex-nowrap items-center gap-1") as root:
            self._input = ui.input(
                value="",
                label=self._label,
                placeholder=self._placeholder,
                password=props.get("password", False),
            ).classes("flex-1 min-w-0")
            self.bind(
                self._input,
                # NiceGUI's ``ui.input`` emits ``update:value`` for its value sync (not
                # the ``update:modelValue`` used by custom Vue components like NumberDrag
                # and Quasar passthroughs). Binding to the wrong event silently drops all
                # user edits in-browser, so the keystroke event must match the element.
                event="update:value",
                converter=PrimitiveUnwrappingConverter(default_value=""),
                one_way=commit,
            )
            if commit:
                # The input's own value still follows each keystroke server-side;
                # only these events hand it to the model. ``hw-commit`` is the save key's.
                self._input.on("keydown.enter", self._commit)
                self._input.on("blur", self._commit)
                self._input.on("hw-commit", self._commit)
            ui.button(icon=hui.icon.expand_full, on_click=self._open_modal).props(
                "flat dense size=xs"
            ).tooltip("Edit in full")
        return root

    def _commit(self) -> None:
        """Write the input's text, unless it equals the model's value."""
        text = "" if self._input.value is None else str(self._input.value)
        current = self.get_value()
        if text != ("" if current is None else str(current)):
            self.set_value(text)

    def _open_modal(self) -> None:
        """Open the full-size text editor, seeded from the current value.

        Confirm writes through ``set_value`` (the port cell); the inline input
        re-syncs via the widget's own model→view dispatch — no mirror state.
        """
        value = self.get_value()
        text_modal(
            title=self._label or "Edit text",
            value="" if value is None else str(value),
            placeholder=self._placeholder,
            on_confirm=self.set_value,
        )


@widget(description="checkbox widget")
class CheckboxWidget(BaseWidget):
    """Checkbox widget for boolean ports.

    Config options (via ``CheckboxWidget.config(properties={...})``):

    - ``text`` (str): Label text displayed next to the checkbox.

    Example::

        CheckboxWidget.config(properties={'text': 'Enable feature'})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        return self.bind(
            ui.checkbox(value=False, text=props.get("text", "")).classes("w-full"),
            converter=PrimitiveUnwrappingConverter(default_value=False),
        )


@widget(description="toggle widget")
class ToggleWidget(BaseWidget):
    """Toggle switch widget for boolean ports.

    Config options (via ``ToggleWidget.config(properties={...})``):

    - ``text`` (str): Label text displayed next to the switch.

    Example::

        ToggleWidget.config(properties={'text': 'Active'})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        return self.bind(
            ui.switch(value=False, text=props.get("text", "")).classes("w-full text-xs"),
            converter=PrimitiveUnwrappingConverter(default_value=False),
        )


@widget(description="button widget")
class ButtonWidget(BaseWidget):
    """Push button for boolean ports: a click sets the port to ``True``.

    The button shows as pending while the port is ``True``; whatever consumes
    the press sets it back to ``False``. A click the port refuses changes nothing.

    Config options (via ``ButtonWidget.config(properties={...})``):

    - ``text`` (str): Button label (default: ``"Run"``).
    - ``icon`` (str): Material icon name shown before the label (default: none).

    Example::

        ButtonWidget.config(properties={'text': 'Run', 'icon': 'play_arrow'})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        self._button = ui.button(props.get("text", "Run"), icon=props.get("icon")).classes("w-full text-xs")
        self._button.on("click", self._on_click)
        return self._button

    def _on_click(self) -> None:
        self.set_value(True)

    def on_model_changed(self, value: Any) -> None:
        pending = PrimitiveUnwrappingConverter(default_value=False).to_view(value) is True
        if pending:
            self._button.props("loading")
        else:
            self._button.props(remove="loading")


class _Slider(ui.slider):
    """A ``ui.slider`` that keeps the value the user drags it to.

    With NiceGUI's loopback the server sends back each value the browser reports,
    and QSlider shows a value it receives even mid-drag: a late one becomes the
    value the release commits. Without it the browser keeps its own value; the
    server still sends a value the browser did not report, such as another
    writer's or a refused edit's.
    """

    LOOPBACK = False


@widget(description="slider widget")
class SliderWidget(BaseWidget):
    """Horizontal slider widget for numeric ports.

    Config options (via `SliderWidget.config(properties={...})`):

    - `min` (int | float): Minimum value (default: `0`).
    - `max` (int | float): Maximum value (default: `100`).
    - `step` (int | float): Step increment (default: `1`).

    A drag sets the value as it goes, and on release sets the value the slider shows.
    A port picks the range with `config()`:

    ```python
    SliderWidget.config(properties={'min': -1.0, 'max': 1.0, 'step': 0.01})
    ```
    """

    # True while on_model_changed() shows the model, so the slider's change then is no edit.
    _showing_model = False

    def build(self) -> Any:
        props = self._config.get("properties", {})
        kwargs: dict[str, Any] = {
            "value": 0,
            "min": props.get("min", 0),
            "max": props.get("max", 100),
            "step": props.get("step", 1),
        }

        default = float(props.get("min", 0))
        slider = self.bind(
            _Slider(**kwargs).classes("w-full text-xs").props("label-always"),
            converter=PrimitiveUnwrappingConverter(default_value=default),
            one_way=True,
        )
        # bind() only shows the model: it reads slider.value on each browser update, before the
        # slider's throttle has passed the update on. The model follows slider.value as it
        # changes, and takes the release's value, which QSlider sends only when it differs
        # from the value the drag began at.
        slider.on_value_change(self._on_slider_value)
        slider.on("change", lambda e: self.set_value(e.args))
        return slider

    def _on_slider_value(self, event: ValueChangeEventArguments) -> None:
        if not self._showing_model:
            self.set_value(event.value)

    def on_model_changed(self, value: Any) -> None:
        """Show *value*; a value the slider clamps to its range is shown, not written."""
        self._showing_model = True
        try:
            super().on_model_changed(value)
        finally:
            self._showing_model = False


@widget(description="menu widget")
class MenuWidget(BaseWidget):
    """Dropdown select widget for int and string ports.

    Config options (via ``MenuWidget.config(properties={...})``):

    - ``options`` (list, ``{value: label}`` dict, or callable returning either):
      List of selectable values (required). A callable is invoked at ``build()``
      and again each time the dropdown opens, so the list follows state that
      changes while the widget is shown (e.g. senders found on the network). A
      callable with a positional parameter receives the ``Settings`` bag that
      owns the field (``None`` when there is none), so the list can depend on a
      sibling setting. The current value stays listed across a refresh.
    - ``refresh`` (``True`` or callable): Shows a refresh button beside the
      dropdown. Clicking it runs the query off the UI thread, so it may block
      (e.g. look for senders on the network), and shows its result as the
      options. A callable is called like a callable ``options``; ``True``
      calls ``options`` again. With ``refresh`` the button is the only update:
      opening the dropdown does not re-read ``options``, which is read once at
      ``build()`` and should be fast (e.g. what the last refresh found).
    - ``clearable`` (bool): If ``True``, shows a clear button to reset the selection.
    - ``multiple`` (bool): If ``True``, allows selecting multiple values.
    - ``new_value_mode`` (``"add-unique"``, ``"add"`` or ``"toggle"``): Lets the
      user filter the options by typing and keep typed text that is not an
      option (committed with Enter). A value that is not an option, typed or
      loaded, is shown as an extra option of this widget only; the declared
      options never change.
    - ``list_value`` (bool): If ``True``, a value that is not an option is shown
      as an extra option of this widget only, for as long as it is the value:
      once the value changes, the extra option leaves the list. Suits a menu
      that is fed values it may not list. Ignored with ``multiple`` or
      ``new_value_mode``.

    Example::

        MenuWidget.config(properties={'options': ['Low', 'Medium', 'High']})
        MenuWidget.config(properties={'options': {0: 'Off', 1: 'On'}, 'clearable': True})
        MenuWidget.config(properties={'options': lambda: list_available_skins()})
        # Depends on a sibling setting of the same bag:
        MenuWidget.config(properties={'options': lambda bag: list_sources(bag.backend)})
        # A slow query, run when the user clicks refresh:
        MenuWidget.config(properties={'options': known_sources, 'refresh': find_sources})
        # Suggestions, plus any typed value:
        MenuWidget.config(properties={'options': ['auto', 'cpu'], 'new_value_mode': 'add-unique'})
        # A fed value that is not an option is shown while it is the value:
        MenuWidget.config(properties={'options': ['One', 'Two'], 'list_value': True})
    """

    def build(self) -> Any:
        props = self._config.get("properties", {})
        # The value this widget lists beyond its options, or None.
        self._listed_value: Any = None
        kwargs: dict[str, Any] = {"options": self._resolve_options(), "value": None}

        for prop in ["clearable", "multiple", "new_value_mode"]:
            if prop in props:
                kwargs[prop] = props[prop]

        element = self.bind(ui.select(**kwargs).classes("w-full text-xs"))
        if props.get("refresh"):
            with element.add_slot("append"):
                self._refresh_button = (
                    ui.button(icon="refresh").props("flat dense round size=sm").tooltip("Refresh the list")
                )
            # .stop: the click must not also open the dropdown.
            self._refresh_button.on("click.stop", self._query_options)
        elif callable(props.get("options")):
            element.on("popup-show", self._refresh_options)
        return element

    def _resolve_options(self) -> list | dict:
        options = resolve_options(
            self._config.get("properties", {}).get("options", []), getattr(self.port, "settings", None)
        )
        # A copy: NiceGUI appends typed values to the list it is given, and the declared
        # options are shared by every widget of the port (and saved with a plain port).
        return dict(options) if isinstance(options, dict) else list(options)

    def _refresh_options(self) -> None:
        """Re-read callable options as the dropdown opens."""
        self._show_options(self._resolve_options())

    async def _query_options(self) -> None:
        """Run the ``refresh`` query off the UI thread and show what it returns."""
        button = self._refresh_button
        button.props("loading")
        try:
            options = await run.io_bound(self._run_query)
        except Exception:
            log.warning("MenuWidget refresh failed", exc_info=True)
            return
        finally:
            button.props(remove="loading")
        if options is not None:
            self._show_options(options)

    def _run_query(self) -> list | dict:
        props = self._config.get("properties", {})
        query = props.get("options", []) if props.get("refresh") is True else props["refresh"]
        options = resolve_options(query, getattr(self.port, "settings", None))
        return dict(options) if isinstance(options, dict) else list(options)

    def _show_options(self, options: list | dict) -> None:
        """Show *options*, keeping the current value listed."""
        element = self.ui_element
        if element is None:
            return
        # NiceGUI shows a value its new options lack as empty, though the model still holds it.
        current = element.value if isinstance(element.value, list) else [element.value]
        self._listed_value = None
        for value in current:
            if value is None or value == "" or value in options:
                continue
            if isinstance(options, dict):
                options[value] = value
            else:
                options.append(value)
            self._listed_value = value
        element.set_options(options)

    def on_model_changed(self, value: Any) -> None:
        view = PrimitiveUnwrappingConverter().to_view(value)
        self._show_custom_value(view)
        self._list_current_value(view)
        super().on_model_changed(value)

    def _list_current_value(self, value: Any) -> None:
        """With ``list_value``, list *value* when it is not an option, and drop the value listed before."""
        element = self.ui_element
        props = self._config.get("properties", {})
        if element is None or not props.get("list_value"):
            return
        if props.get("multiple") or props.get("new_value_mode"):
            return
        options = element.options
        listed = self._listed_value
        if listed == value:
            return
        if listed is not None:
            if isinstance(options, dict):
                options.pop(listed, None)
            else:
                options.remove(listed)
            self._listed_value = None
        if value is not None and value != "" and value not in options:
            if isinstance(options, dict):
                options[value] = value
            else:
                options.append(value)
            self._listed_value = value
        elif listed is None:
            return
        element.update()

    def _show_custom_value(self, value: Any) -> None:
        """Add *value* to this widget's options when it accepts typed values and *value* is not one."""
        element = self.ui_element
        props = self._config.get("properties", {})
        if element is None or not props.get("new_value_mode") or props.get("multiple"):
            return
        options = element.options
        if value is None or value == "" or value in options:
            return
        if isinstance(options, dict):
            options[value] = value
        else:
            options.append(value)
        element.update()


#: The tallest a wrapping LabelWidget grows before its text is clipped, in px.
WRAPPED_LABEL_MAX_HEIGHT = 80


@widget(description="Label for display only", min_width=120)
class LabelWidget(BaseWidget):
    """Read-only label widget that displays the port value as text.

    Text and numbers show as they are; any other value, such as a path, shows in
    its text form (`scans:in/a.png`). The text never sets the node's width. On a
    node, hovering it shows the port's name and type with the whole text below.

    By default the text stays on one line: when it is wider than the node it is
    cut with an ellipsis. The node keeps its height however the text changes,
    which suits a status line written while the graph runs.

    Options (in `properties`):

    - `wrap`: `True` breaks the text onto more lines when the node is narrower
      than it. The label grows up to 80 px tall (set `max_height` to change it);
      text past that is clipped. Suits text that rarely changes, such as a
      description or a result: a wrapped text that changes its number of lines
      changes the node's height.

    ```python
    LabelWidget.config()                                  # one line, cut with an ellipsis
    LabelWidget.config(properties={"wrap": True})         # wraps, up to 80 px tall
    LabelWidget.config(properties={"wrap": True}, max_height=160)
    ```
    """

    def build(self) -> Any:
        text_classes = "whitespace-normal break-words" if self._wraps() else "truncate"
        self._text = self.bind(
            ui.label("").classes(f"w-full min-w-0 text-base text-xs {text_classes}"),
            prop="text",
            one_way=True,
            converter=DisplayTextConverter(default_value=""),
        )
        return self._text

    def on_model_changed(self, value: Any) -> None:
        super().on_model_changed(value)
        # The card's port tip on this root shows the whole text as its second line.
        text = DisplayTextConverter().to_view(value)
        if text is None or text == "":
            self._text.props.pop(TIP_DESC_ATTR, None)
        else:
            self._text.props[TIP_DESC_ATTR] = str(text)

    def _wraps(self) -> bool:
        return bool(self._config.get("properties", {}).get("wrap", False))

    def _size_overrides(self) -> Mapping[str, Any]:
        """The call site's size box; a wrapping label without a ``max_height`` gets the default one."""
        overrides = super()._size_overrides()
        if self._wraps() and "max_height" not in overrides:
            return {**overrides, "max_height": WRAPPED_LABEL_MAX_HEIGHT}
        return overrides
