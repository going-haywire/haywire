---
serve: product
status: current
doc_template: canonical-example
scope: Read when a port value needs its own control or display — BaseWidget, @widget, build() / bind(), on_model_changed(), lifecycle
see-also:
  - ../datatypes/datatype-canon.md
  - ../../guides/ports.md
  - ../adapters/adapter-canon.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Widget — Canonical Example

## 1. What it solves

A **widget** is the inline UI control rendered inside a port on a node card. It is bound to the port's value: dragging a slider updates the port; setting the port from a worker writes the new value back into the slider. Widgets exist so node authors don't have to think about UI plumbing — declare a port with a widget, and the canvas renders the right control inside the port row.

You author a widget when:

- You have a custom datatype that needs its own input control (a colour type with a colour picker, a three-component vector with three coupled inputs, an enum with a select dropdown).
- You want a richer control than the framework's defaults for an existing type (a Blender-style number drag instead of a plain spinbox).
- You need a whole-value display (a streaming image preview, a formatted label, a swatch) driven from the port value.

A widget is *not* an editor or a panel — those are workspace-level UI components. A widget renders a single **value**, and does so on two surfaces: a port row on a node card, and a settings row in the Properties panel (the panel supplies a `SettingWidgetModel` so the same widget classes serve both).

## 2. How it fits

```text
@widget(description="A knob")     ──► WidgetRegistry  ──►  a port or settings row
class KnobWidget(BaseWidget):                                 renders it when its
    def build(self):                                          stamped widget_key
        knob = ui.knob(value=0)         names this class
        return self.bind(knob)          model → view : on_model_changed() / bind()-ings
                                        view → model : each bind()-ed element
```

Every widget subclasses **[`BaseWidget`](../../reference/api/BaseWidget.md)** and implements **`build()`**, which constructs and returns the NiceGUI root element. Inside `build()` you either:

- call **`bind()`** (the *sugar*) to wire each value-bound element to a model field, or
- override **`on_model_changed()`** (the *floor*) and drive the view yourself for whole-value or non-field widgets.

[`BaseWidget`](../../reference/api/BaseWidget.md) implements the minimal `IWidget` contract. The [`@widget`](../../reference/api/widget.md) decorator attaches `class_identity`, which [`WidgetRegistry`](../../reference/api/WidgetRegistry.md) uses as the lookup key and for hot-reload. A widget declares no datatypes — see §3.

**Boundaries.** What datatypes *are* lives in [components/datatypes](../datatypes/datatype-canon.md). How a port binds a widget at creation time (`as_inlet(widget=...)`) lives in [guides/ports](../../guides/ports.md). The runtime layer that converts values between incompatible *types* on an edge lives in [components/adapters](../adapters/adapter-canon.md) and [architecture/execution/edges](../../architecture/execution/edges/edges-arch.md).

## 3. Important concepts

### The `@widget` decorator

[`@widget(...)`](../../reference/api/widget.md) registers the class with [`WidgetRegistry`](../../reference/api/WidgetRegistry.md) and attaches its identity. It is always invoked with parentheses. Name the class `<Control>Widget` or `<Type>Widget` (see [component naming](../../reference/component-naming.md)).

```python
@widget(description="Fast number input")
class NumberWidget(BaseWidget):
    ...
```

- **A widget declares no types.** Nothing matches widgets to types, and nothing "offers" a widget for a port. Selection is the stamped `widget_key`: a port or field names one class outright, resolved by direct registry lookup ([`get_widget_class(registry_key)`](../../reference/api/get_widget_class.md)), never by inspecting the value or searching for a compatible widget. See [ADR 0017](../../adr/0017-widget-selection-port-contract.md).
- **`class_identity`** — derived from the class and its owning library, exposed as `class_identity.registry_key` (`<library_id>:widget:<registry_id>`). This is the key [`WidgetRegistry`](../../reference/api/WidgetRegistry.md) uses, and the value `config()` embeds for the call site.

### `build()`

Required. Construct and return the NiceGUI root element for the widget. Call `bind()` inline on each value-bound element; because `bind()` returns the element, it composes naturally inside `with ui.row():` / `with ui.column():` layout blocks. `build()` runs once per rendered widget; the base wires up the model subscription and activates bindings after it returns.

**Read app or library state in `build()`, and let the node redraw you.** A widget that shows state it does not bind (a device list, a gate's health, the models on disk) reads it when it is built and subscribes to nothing. When that state changes, the node calls `redraw()`, which builds the widget again wherever it is drawn: the card and the panels showing the node. A bound value follows its model without a rebuild. See the node canon, *`redraw()` rebuilds every view of the node*.

### The `bind()` sugar

`bind()` registers a binding from a model field to a NiceGUI element property and returns the element:

```python
def bind(
    self,
    element,
    *,
    to: str = "value",
    prop: str = "value",
    event: str = "update:modelValue",
    converter: BindingConverter | None = None,
    one_way: bool = False,
) -> Any: ...
```

- **`to`** — the model field path. `to="value"` (the default) binds the *whole* port value, which is the primitive / single-value case. For a composite [`BaseType`](../../reference/api/BaseType.md), navigate component fields: `to="x"`, or a nested path `to="position.x"`.
- **`prop`** — the element property to write. Defaults to `"value"`; a label binds `prop="text"`.
- **`event`** — the NiceGUI event that signals a user-driven change (defaults to `"update:modelValue"`). Set it for elements that emit a different change event.
- **`converter`** — see below; defaults to [`PrimitiveUnwrappingConverter()`](../../reference/api/PrimitiveUnwrappingConverter.md).
- **`one_way=True`** — model → view only. Use for read-only elements (a display label, a derived swatch).

A composite widget calls `bind()` once per component field, each navigating a different `to` path:

```python
def build(self):
    with ui.row().classes("w-full") as root:
        self.bind(ui.number(value=0, label="X").classes("w-full"), to="x")
        self.bind(ui.number(value=0, label="Y").classes("w-full"), to="y")
        self.bind(ui.number(value=0, label="Z").classes("w-full"), to="z")
    return root
```

### The `on_model_changed()` floor

When a widget isn't a flat field map — a whole-value display, a streaming preview — override `on_model_changed(self, value)` and drive the view yourself. It fires on **every** port change and **once at render** with the current value.

```python
def on_model_changed(self, value):
    super().on_model_changed(value)          # keeps any bind()-ings live
    self._swatch.style(f"background:{value.hex}")
```

The `super()` contract is the lever:

- **Call `super().on_model_changed(value)`** to refresh every `bind()`-registered element, then add your own custom sync on top. Use this when you mix `bind()`-ed elements with hand-driven ones.
- **Omit the `super()` call** to take full ownership of model → view sync (a floor-only widget with no `bind()` calls — e.g. an image preview that pushes frames).

### The model, and where its writes go

A widget never sees the port or the setting directly. It sees a **`WidgetModel`** (`haywire.core.types.WidgetModel`), as `self.port`: `id`, `widget_config`, `data` (the [`DataField`](../../reference/api/DataField.md) cell, which carries the change subscription), `get_value()` and `set_value(value)`.

- **The host builds the model, and its writes go through the host's edit route.** A card, the stage, the Ports panel or a settings row hands its [edit route](../../reference/glossary.md) to the widget factory, which builds a routed model: it reads the cell, and each `set_value` goes through that route at the level mode the host needs (`operate` for card and stage widgets, `edit` for panels). The route decides whether the edit is allowed and marks the graph unsaved. A widget writes no access, unsaved or undo code of its own.
- **A refused write shows the model again.** When the route refuses (the level mode is below what the host needs, e.g. a Properties or Ports panel on a locked level, or any write at `view`), the model's `set_value` returns `False` and the widget shows `get_value()` again. The same happens while an edge's value stands in front of the own value, or the field holds no own value. `self.set_value(...)` and every `bind()`-ed element follow this rule, so a widget needs no handling of its own.
- **A port or field declared `operable=False` needs a full editor.** The route then needs level mode `edit` for its writes, even from a card, and the card's widget takes no pointer input on a locked level. The annotation's text is one.
- **A widget rendered with no route is read-only.** Its model refuses every write. A host that builds its own model (a dialog editing a port's default) passes it to the factory, which uses it as given.

### `converter`

A [`BindingConverter`](../../reference/api/BindingConverter.md) translates between the model value and the view value in both directions.

- **[`PrimitiveUnwrappingConverter`](../../reference/api/PrimitiveUnwrappingConverter.md)** is the default. It unwraps a [`PrimitiveType`](../../reference/api/PrimitiveType.md) to its underlying scalar (and handles pooled fields). Pass a default to show something for an unset port:

  ```python
  self.bind(knob, converter=PrimitiveUnwrappingConverter(default_value=0.0))
  ```

- **[`Converters.chain(...)`](../../reference/api/Converters.md#chain)** composes converters left-to-right on the way to the view (and reversed on the way to the model) — e.g. unwrap then clamp:

  ```python
  self.bind(el, converter=Converters.chain(
      Converters.primitive(default_value=0),
      Converters.range(min_value=0, max_value=100, clamp=True),
  ))
  ```

- **[`Converters.range(...)`](../../reference/api/Converters.md#range)** clamps (or rejects) numeric values to a range.
- **Custom [`BindingConverter`](../../reference/api/BindingConverter.md) subclasses** handle anything else — unit conversion, formatting a derived display string. Implement `to_view()` (and `to_model()` for two-way bindings); the default `to_model()` makes the converter read-only.

### `config()` call-site pattern

Every widget exposes the `config()` classmethod (from `IWidget`). `Widget.config(properties={...})` returns a `{"key": <registry_key>, "config": {...}}` dict that you hand to a port:

```python
self.add(FLOAT.as_inlet(
    "amount",
    widget=NumberWidget.config(properties={"min": 0, "max": 100, "step": 0.5}),
))
```

Inside the widget, that config is available as `self._config`; the convention is to read user-facing values from `self._config.get("properties", {})`.

### Declared size: `min_width`, `min_height`, `max_height`

A node's size floor is not computed by Haywire — it is whatever CSS intrinsic sizing produces for the card. The resize gadget writes a `min-width`/`min-height` onto the host slot and reads the resulting size back, so **a widget's content becomes its node's floor**. A widget holding an image at its natural 1280×720 floors its node there: the user can grow the node but not shrink it, and no percentage in the widget's own CSS can cap it (percentages resolve to `auto` during intrinsic sizing).

Declaring a size box on the decorator opts the widget out of that. It is opt-in: a widget that declares nothing sizes from its content. Declare one when content can be wider than a node should be: an image, a long path or status line, a field of chips that should wrap ([`PathWidget`](../../reference/api/PathWidget.md) declares 200px, [`LabelWidget`](../../reference/api/LabelWidget.md) 120px).

```python
@widget(description="Frame viewer", min_width=160)          # inline axis contained
@widget(description="Fixed panel", min_width=160, min_height=90)   # both axes contained
```

| Declaration | Effect | Use for |
| --- | --- | --- |
| `min_width` alone | Width stops coming from content; **height still does**, so aspect-ratio content keeps growing proportionally as the node widens | Image/video viewers, anything with an intrinsic aspect ratio |
| `min_width` + `min_height` | Neither axis comes from content; the widget keeps its declared height however tall the node gets | Fixed-size or internally-scrolling content with no useful aspect |
| `min_height` alone | Ignored, with a warning — CSS has `contain: inline-size` but no block-axis equivalent | — |

The declared numbers are the size the widget claims when nothing constrains it: the node can be resized down to them, and the widget still stretches past them when the card is bigger.

`max_height` is a **separate** knob, and not part of the box: it replaces the framework's default expanded-container ceiling (200px) with your own definite px value, for a widget whose *content* is unbounded (a long label, a growing list). Content past it is clipped by the container's `overflow: hidden`. Keep it a px value — the container's reveal is a `max-height` transition, and a percentage of an auto-height ancestor resolves to `none` and snaps.

All three are overridable per call site: `NumpyViewerWidget.config(min_width=320)`. `None` at the call site removes the class's declaration: `LabelWidget.config(min_width=None)` sizes from the text again. A widget can also derive a default from its own options by overriding `_size_overrides()`: `LabelWidget.config(properties={"wrap": True})` gets `max_height=80` unless the call site gives one.

Mechanically, [`BaseSkin.render_widget`](../../reference/api/BaseSkin.md#render_widget) — the one funnel every skin calls — stamps the resolved values onto the widget's root element as custom properties plus a marker class (`hw-widget-box`, `hw-widget-inline-box`, `hw-widget-max-height`), and `canvas.vue` turns those into `contain` / `contain-intrinsic-size`. Custom skins inherit the behaviour without doing anything. See `haywire/ui/widget/sizing.py`.

The root can be any element, a Quasar field such as `ui.select` included: the stamp is a class and a style, the two things Quasar keeps on a field's root. A widget that calls `classes(replace=...)` on its own root after `build()` removes the marker; add and remove single classes instead.

### `_on_cleanup()` and final cleanup

The base `cleanup()` is **final**: when the page client disconnects it drops the model subscription, deactivates every binding, and *then* calls the `_on_cleanup()` hook. **Never override `cleanup()`.** To release subclass-owned resources (a backend, a timer, an open stream), override `_on_cleanup()`:

```python
def _on_cleanup(self):
    self._backend.stop()
```

This template-method split guarantees base teardown always runs, so a subclass can't accidentally leak the model subscription.

### Delegating to another type's widget

A widget for a *wrapper* type ([`OPTIONAL[T]`](../../reference/api/types.md#optional)) can't know what it is wrapping, and shouldn't. [`OptionalWidget`](../../reference/api/OptionalWidget.md) reads the element type off the cell, looks up **that type's own declared `widget_key`**, and builds it inside itself — so a library shipping a new IType gets [`OPTIONAL[TheirType]`](../../reference/api/types.md#optional) rendered correctly without [`OptionalWidget`](../../reference/api/OptionalWidget.md) changing.

Two mechanics make it work:

```python
element = self.port.data.get_stored_type().element_type_cls   # the wrapped IType
inner_cls = WIDGET_REGISTRY.get(element.class_identity.widget_key)
```

- **Share the cell, adjust only the read.** The inner widget receives a thin `WidgetModel` whose `data` returns the *same* [`DataField`](../../reference/api/DataField.md), so its own `on_changed` subscription and bindings stay live. The only override is `get_value()`, which substitutes a fallback for `None` — a `NumberDrag` has no way to display "nothing", so absence is communicated by *hiding* that widget, never by feeding it `None`. Its `set_value()` forwards to the outer model unchanged, so the inner widget's writes take the outer widget's edit route, and a refusal reaches it as `False`.
- **Forward cleanup.** The outer `_on_cleanup()` must call the inner widget's `cleanup()`; the base class only tears down its own subscription.

A stand-in state should be **framed like the widget it replaces** — `hw-optional-none` reuses the same `--hw-compact-field-h` height and input framing as `NumberDrag`, so the value column doesn't jump when a field is cleared, and differs only in muted italic text plus an always-visible action icon — hover-revealing that icon would hide the only signal the cell is a control. And don't add a control the Setting-row menu already offers: [`OptionalWidget`](../../reference/api/OptionalWidget.md) has no clear button because clearing is reset-shaped, and the menu owns those verbs.

This doesn't breach the stamped-widget contract of [ADR 0017](../../adr/0017-widget-selection-port-contract.md): the row's `widget_key` is still stamped once (to [`OptionalWidget`](../../reference/api/OptionalWidget.md)). Only the *inner* class is resolved at build time, from another stamped key — the same thing [`MenuWidget`](../../reference/api/MenuWidget.md) already does with callable `options`.

### Delegating per item: `ArrayWidget`

`ArrayWidget` (haybale-core) is the list counterpart of [`OptionalWidget`](../../reference/api/OptionalWidget.md): it edits an `ARRAY[T]` value with one row per item, and each row is the item type's own declared widget. It is **opt-in**. `ARRAY` declares no `widget_key`, so a port or setting names it:

```python
options = setting[ARRAY[STRING]](["One", "Two", "Three"], label="Options", widget=ArrayWidget.config())
self.add(ARRAY[FLOAT].as_inlet("weights", default={"value": [1.0]}, widget=ArrayWidget.config()))
```

A compound port's `default` is constructor kwargs (`{"value": [...]}`); a setting's default is the plain list.

- **One index per row.** Each row widget gets a `WidgetModel` that reads item *i* of the list and writes a new list with item *i* replaced, through the list widget's own model, so a row edit takes the same edit route as the list and a refusal reaches the row as `False`. The write coerces through a field of the item type, so an [`INT`](../../reference/api/types.md#int) row stores an `int`. Add, remove and move also build a new list: `ArrayField` stores the list it is handed, so mutating the current one in place would change nothing anyone hears about.
- **A narrow `data`.** A row's `data` presents the list cell as a field of the item type: `type_cls` and `get_stored_type()` are the item type (so [`NumberWidget`](../../reference/api/NumberWidget.md) steps an [`INT`](../../reference/api/types.md#int) row in whole numbers), and `has_linked_value()` / `accepts_own_value()` come from the list cell, so a linked list refuses row edits. Its `on_changed` is the row's own event, fired by `ArrayWidget`; the list cell has exactly one subscriber per `ArrayWidget`. A rebuild therefore never edits the cell's handler list while the cell dispatches, which would make it skip another widget on the same list (the properties panel and the card).
- **Rows rebuild only on a count change** — add, remove, or an outside write such as Reset or undo — as `FillWidget` rebuilds its stops. An edit, or a reorder from elsewhere (undo), keeps the rows, and each re-reads its index, so the field being typed in keeps focus.
- **Reorder by grip.** Each row has a grip; the rows column is a SortableJS list (`make_sortable(handle=...)`, a group of its own per widget) with the same grip-only drag as the Ports panel, so the row's widget stays editable. A drop writes the moved list and then redraws the rows from the model, accepted or refused: SortableJS has already moved the row in the DOM, and each row widget reads a fixed index. The grip carries `data-interactive="true"` so a canvas card never drags the node from it; it must not use the class `drag-handle`, which the canvas reads as the node's own drag handle.
- **`properties.item`** is handed to every row's widget, on top of the item type's own widget config: `ArrayWidget.config(properties={"item": {"commit": True}})` gives text rows in **commit mode** ([`TextWidget`](../../reference/api/TextWidget.md) writes on Enter or blur only).
- **No item widget**, no rows: an item type without a registered widget shows a read-only `"N items"` label.

### Hot-reload

[`WidgetRegistry`](../../reference/api/WidgetRegistry.md) re-registers widget classes when a library reloads. Widgets already mounted in the running UI are **not** swapped (tearing down a connected NiceGUI element is risky); newly-created widgets pick up the new class.

### The imports you need

```python
from haywire.api import (
    BaseWidget,
    BindingConverter,
    Converters,
    PrimitiveUnwrappingConverter,
    widget,
)
```

## 4. Live example from the codebase

Source: `barn/haybale-example/haybale_example/widgets/knob_widget.py`

`KnobWidget` is a [`BaseWidget`](../../reference/api/BaseWidget.md) that binds a `ui.knob` to [`FLOAT`](../../reference/api/types.md#float) or [`INT`](../../reference/api/types.md#int) ports. It shows the common single-value path: `build()` reads `self._config`, constructs the element, and returns it through `self.bind()` with a default-bearing converter.

```python
--8<-- "barn/haybale-example/haybale_example/widgets/knob_widget.py:knob_widget"
```

from: `KnobWidget` — registry_key: `haybale-example:widget:KnobWidget`

Using it from a node's `init()`:

```python
self.add(FLOAT.as_inlet(
    "angle",
    label="Angle",
    widget=KnobWidget.config(properties={"min": 0, "max": 360, "step": 1, "color": "teal"}),
))
```

**Multiple elements.** A widget can bind several elements to one port. For a value with fields, each `bind()` names its field path with `to=` (`"x"`, `"position.x"`); for a worked example that mixes a two-way input with a read-only derived label, see `TemperatureWidget` in `barn/haybale-example/haybale_example/widgets/example_widget.py` — it binds a `ui.number` (custom converter, two-way) alongside a `ui.label` (`prop="text"`, `one_way=True`).

What this example exercises:

| Concept | Where |
|---|---|
| [`@widget(description="...")`](../../reference/api/widget.md) decorator | class decoration |
| [`BaseWidget`](../../reference/api/BaseWidget.md) subclass | `class KnobWidget(BaseWidget)` |
| `build()` returning a NiceGUI element | constructs `ui.knob(...)`, returns it |
| `self.bind(...)` with the default `to="value"` | `self.bind(knob, converter=...)` |
| [`PrimitiveUnwrappingConverter(default_value=0.0)`](../../reference/api/PrimitiveUnwrappingConverter.md) | unwraps the primitive, shows `0.0` when unset |
| `config()` call-site pattern | `KnobWidget.config(properties={...})` above |

For datatype authoring (including the derived primitive types used here), see [components/datatypes](../datatypes/datatype-canon.md). For the port surface (`as_inlet`, `widget=`), see [guides/ports](../../guides/ports.md). For type-pair adapters (used when an outlet of one type connects to an inlet of a different type), see [components/adapters](../adapters/adapter-canon.md).

---

## Quick reference

### Authoring checklist

- [ ] [`@widget(description="...")`](../../reference/api/widget.md) on the class
- [ ] Subclass [`BaseWidget`](../../reference/api/BaseWidget.md)
- [ ] Implement `build()` returning the NiceGUI root element
- [ ] Call `self.bind(element, ...)` for each value-bound element
- [ ] Pass `prop=` / `event=` for elements that don't use `value` / `update:modelValue`
- [ ] Pass `one_way=True` for read-only (display) elements
- [ ] Override `on_model_changed()` (call `super()` to keep `bind()`-ings live) for whole-value / custom sync
- [ ] Override `_on_cleanup()` to release subclass-owned resources — never override `cleanup()`

### Imports

```python
from haywire.api import (
    BaseWidget,
    BindingConverter,
    Converters,
    PrimitiveUnwrappingConverter,
    widget,
)
```

### Common `prop` / `event` pairs

| Element | `prop` | `event` |
|---|---|---|
| `ui.number`, `ui.input`, `ui.select`, `ui.slider`, `ui.switch`, `ui.checkbox` | `value` (default) | `update:modelValue` (default) |
| `ui.knob`, `ui.color_input`, `NumberDrag` (custom) | `value` (default) | `update:modelValue` (default) |
| `ui.label` | `text` | (read-only — pass `one_way=True`) |

### Per-port override at the call site

```python
# Preferred: config() builds the {key, config} dict for you.
self.add(FLOAT.as_inlet(
    "amount",
    widget=NumberWidget.config(properties={"min": 0, "max": 100}),
))

# Lower-level: pass the registry key and config explicitly.
self.add(FLOAT.as_inlet(
    "amount",
    widget_key="my_lib:widget:NumberWidget",
    widget_config={"properties": {"min": 0, "max": 100}},
))
```

The `widget_key` is `<library_id>:widget:<registry_id>`. Register the class once with [`@widget`](../../reference/api/widget.md) and reference it from any node.
