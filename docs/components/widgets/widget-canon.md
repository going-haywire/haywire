---
serve: product
status: current
doc_template: canonical-example
scope: Read when a port value needs its own control or display — BaseWidget, @widget, build() / bind(), on_model_changed(), lifecycle
see-also:
  - ../datatypes/datatype-canon.md
  - ../../guides/ports.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Widget — Canonical Example

A **widget** is the control that shows and edits one value: a port's value inside its
row on a node card, or a setting's value in a panel row. The same widget class serves
both. You write one when a datatype needs its own control (a colour picker, three
coupled inputs for a vector), when an existing type deserves a richer one, or to display
a whole value (an image preview, a formatted status line). You don't write one for a
workspace view, which is an [editor](../editors/editor-canon.md) or a
[panel](../panels/panel-canon.md).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | registers the widget, with an optional size box | [`@widget`](../../reference/api/widget.md) |
| the class | one control for one value | [`BaseWidget`](../../reference/api/BaseWidget.md) |
| `build()` | builds and returns the root element | [`BaseWidget.build`](../../reference/api/BaseWidget.md#build) |
| `bind()` calls | connect each element to the value, or a field of it | [`BaseWidget.bind`](../../reference/api/BaseWidget.md#bind) |
| `on_model_changed()` | drives the view yourself, for a whole-value display | [`BaseWidget.on_model_changed`](../../reference/api/BaseWidget.md#on_model_changed) |
| a converter | translates between the value and what the element shows | [`BindingConverter`](../../reference/api/BindingConverter.md), [`Converters`](../../reference/api/Converters.md), [`PrimitiveUnwrappingConverter`](../../reference/api/PrimitiveUnwrappingConverter.md) |

A widget declares no datatypes: a port or setting names the widget it shows, with
[`config()`](../../reference/api/BaseWidget.md#config) at the call site
([ADR 0017](../../adr/0017-widget-selection-port-contract.md); the port side is in
[ports](../../guides/ports.md)). The host hands the widget a model whose writes go
through the host's edit route, so a widget holds no access, unsaved or undo code of its
own ([ADR 0007](../../adr/0007-widget-unification-basewidget.md)).

## Example

```python
--8<-- "barn/haybale-example/haybale_example/widgets/knob_widget.py:knob_widget"
```

from: `KnobWidget` — registry_key: `haybale-example:widget:KnobWidget`

`tests/ui/widget/test_knob_widget.py` checks that a port's `config()` reaches the knob,
that the knob follows the port, and that turning the knob writes the port.

## Rules

- **Write through the model, never around it.** `bind()`-ed elements and
  `set_value()` go through the host's edit route; writing the field itself skips the
  access check, the unsaved mark and undo.
- **Read other state in `build()`, and let the node redraw you.** A widget that shows
  state it does not bind (a device list, the models on disk) reads it in `build()` and
  subscribes to nothing. When that state changes, the node redraws, which builds the
  widget again wherever it is shown ([nodes](../nodes/node-canon.md)).
- **Ask your node through `self.port.node`.** A port's widget reaches the
  [`NodeWrapper`](../../reference/api/NodeWrapper.md) of the port's node as
  `self.port.node` ([`DataPort.node`](../../reference/api/DataPort.md#node)), and the node
  itself as its `.node`. A setting's widget, and a port no node holds, get `None`. A node
  that has been cleaned up is still returned: check `is_cleaned_up` first.

  ```python
  wrapper = self.port.node
  if wrapper is not None and not wrapper.is_cleaned_up:
      node = wrapper.node  # the node instance: its settings, its methods
  ```
- **Call `super().on_model_changed(value)` when you also `bind()`.** Without it, an
  override stops refreshing the bound elements.
- **`on_model_changed()` always runs on the event loop.** A node's worker writes its
  ports on a thread of its own; the widget is then redrawn once the event loop gets to
  it, with the value the port holds by then, so a worker writing faster than the page
  redraws costs one redraw, not one per write. A write made on the event loop, such as
  a user's edit, is shown before it returns. A widget that has been cleaned up is not
  redrawn. So the method may update elements freely, and needs no lock or hop of its
  own.
- **A control that is dragged keeps the value it shows.** NiceGUI's loopback sends
  every value the browser reports back to it, and a Quasar control shows a value it
  receives even mid-drag, so a late echo becomes the value the release commits. On an
  element that throttles its updates, such as `ui.slider`, turn loopback off with a
  subclass (`LOOPBACK = False`). Write the model when the element's value changes
  (`on_value_change`), except for the changes your own `on_model_changed()` makes:
  [`bind()`](../../reference/api/BaseWidget.md#bind) reads the element's value on each
  browser update, before the throttle has passed the update on, and a write from a
  second throttled listener can drift from the element's value and be sent back.
  [`SliderWidget`](../../reference/api/SliderWidget.md) does both.
- **Override `_on_cleanup()`, never `cleanup()`.** `cleanup()` drops the subscription
  and the bindings before it calls `_on_cleanup()`; an override of `cleanup()` can
  leak them. A widget built inside another widget (as
  [`OptionalWidget`](../../reference/api/OptionalWidget.md) builds the wrapped type's)
  is cleaned up by the outer widget's `_on_cleanup()`.
- **A widget's content is its node's smallest size.** The card sizes from its content,
  so an image at its natural 1280×720 floors its node there, and no percentage in the
  widget's CSS caps it. Declare `min_width` on `@widget` for content wider than a node
  should be; give `max_height` in px, never as a percentage.
- **Keep the classes on the root.** The size box reaches the widget as a class and a
  style on its root element; `classes(replace=...)` on the root after `build()` removes
  it. Add or remove single classes instead.
- **Never the class `drag-handle`.** The card reads it as the node's own drag handle,
  so a grip inside a widget takes another name.
- **A widget on screen keeps its class through a reload.** After a library reloads, a
  widget already shown keeps the old code; the next one built uses the new class.

Declaring the datatype a widget shows: [datatypes](../datatypes/datatype-canon.md).
