---
serve: product
status: placeholder
doc_template: canonical-example
scope: Read when writing a node skin (a node card's visual variant) — mostly a placeholder; holds the card class list a skin must keep
see-also:
  - ../widgets/widget-canon.md
---

# Skin — Canonical Example

*This is a placeholder — the worked example below has not been written yet. One section
is filled in: [The card's class list is a contract](#the-cards-class-list-is-a-contract),
because omitting a class from it fails silently and has already cost real debugging time.*

**Template:** `canonical-example` — when filled in, this file will follow the four-part shape:

1. **What it solves.** Capability statement: "you can do X with this."
2. **How it fits.** Where this component sits in the system; what it depends on; what depends on it.
3. **Important concepts.** The named entities and rules an author needs in their head.
4. **One comprehensive example.** A single worked example exercising every concept above.

**Scope.** Authoring node skins (visual variants of a node's rendering).

## The card's class list is a contract

A skin's `render()` receives a `ui.card` and decides its classes. Some of the classes it
must apply are **not** styling choices — the canvas and pan layers key behaviour off them,
so a card that omits one loses that behaviour with no error, no console warning, and
usually no visible symptom until a user does something specific.

```python
main_card.classes("w-full min-w-64 max-w-sm node-card zoom-pan-lod0 my-skin-card")
```

| Class | Owner | What it buys | Symptom if omitted |
| --- | --- | --- | --- |
| `node-card` | `canvas.vue`, `pan.vue` | Manual-resize clamp release; `pointer-events` / `user-select` restored inside the pan container | Card stops growing partway through a resize drag; text selection and pointer behaviour fall back to the pan container's suppression |
| `zoom-pan-lod0` | `pan.vue` | Hover box-shadow, magnifier transform transition, and the hover tracking that drives `zoom-pan-lod1..3` reveal on descendants | No hover affordance; nested LOD elements may not reveal on hover |
| `drag-handle` | `canvas.vue` | Makes the element (or a child carrying it) the drag grip | Node cannot be dragged by that region |

### `node-card` is a literal token, not a prefix

CSS class selectors match **whole tokens**. `my-skin-card`, `split-node-card`, and
`error-node-card` do *not* match `.node-card` — they are sibling classes, not variants.
Name your skin's own class whatever you like, but apply `node-card` **alongside** it.

The rule that bites is the manual-resize clamp release in `canvas.vue`:

```css
--8<-- "packages/haywire-core/src/haywire/ui/components/graph/canvas.vue:node-card-manual-resize"
```

Manual size axes are user **minimums** written onto the host slot; content needing more
space expands the node, and nothing clips. For the card to track the slot, the skin's own
clamps (`min-w-64 max-w-sm`) have to be released — which is what that rule does, and only
for elements carrying `node-card`.

So a skin without the class renders correctly at rest and **caps at `max-w-sm` (384px)
the moment someone drags the resize grip**, while the slot underneath keeps expanding.
Nothing reports it. If you are debugging "my node stops growing", check the class list
first.

> Related: a node's minimum size is not computed in Python at all — it is whatever CSS
> intrinsic sizing produces from the card subtree. Measuring it in `auto` mode measures
> the clamp rather than the content. See `.insights/feedback_css_containment_node_floor.md`.

### Do not style `.widget-container`

Inline-widget sizing is owned by the framework, not by the skin. `canvas.vue` declares:

```css
--8<-- "packages/haywire-core/src/haywire/ui/components/graph/canvas.vue:widget-container-sizing"
```

A skin's own `max-height` / `overflow` rules on `.widget-container` are silently
outranked by those `!important` declarations. Per-widget ceilings are declared on the
widget instead, through [`@widget(min_width=, min_height=, max_height=)`](../../reference/api/widget.md). See
[widget-canon.md](../widgets/widget-canon.md).

**Visibility is not decided here.** A widget that exists is visible unless CSS hides it;
whether it exists is decided by Node collapse alone (see below) — as of 2026-09, NodeDetail
no longer omits anything from construction either. Until ADR 0032 this block was a
*reveal* — every node built its widgets and only the **selected** one showed them, via
`.node-selected` on the `[data-node-id]` container. If you find a skin or a doc still
describing that, it is stale.

## Respecting the node's detail and collapse

A card's density is not fixed either. Two axes decide how much of a node is drawn, both
resolved per node through the settings tier chain, exactly like `skin` and
`layout_direction`. See [ADR 0032](../../adr/0032-node-detail-and-collapse.md), including
its "Superseded in part (2026-09-02)" section — the table below already reflects it.

| | tiers | what it says | mechanism |
| --- | --- | --- | --- |
| **Node collapse** (`props.collapsed`) | graph < node | fold to title, badges and the pins of *linked* ports | **construction gate** — the folded elements are never built |
| **NodeDetail** (`props.detail`) | framework < graph < node | `PINS` (linked ports) < `PINS_ALL` (+ unlinked) < `WIDGETS` (+ inline widgets) < `LABELS` (+ port labels) < `FULL` (+ diagnostics detail) | **CSS filter** — every element is always built |

### Ask the resolver for collapse; write the class unconditionally for detail

The two axes are no longer symmetric, so they are not asked the same way.

**Node collapse** still gates construction, and you still ask the resolver rather than
reading the prop yourself:

```python
def render(self, main_card: ui.card, wrapper: NodeWrapper, *, on_stage: bool):
    node = wrapper.node
    if self.is_collapsed(wrapper) and not on_stage:     # NodeSkin's resolver
        ports = node.get_folded_ports()                 # linked ports only
        ...                                             # fold path: build less
    else:
        ports = node.get_visible_ports()
        ...
```

`is_collapsed` answers one question, fold or not; it does not carry the detail rank
(see ADR 0032's "Superseded" section for why). It degrades to unfolded rather than
raising, and a skin that must never fold overrides it.

**NodeDetail** never gates construction any more. Every port's label and widget are
always built, and the skin writes the matching `.hw-detail-*` class as a plain,
unconditional string — there is nothing left to branch on:

```python
ui.label(port.label).classes("text-xs zoom-pan-lod2 hw-detail-label")
if port.widget_key is not None and port.should_show_widget():
    self.render_widget(port, wrapper.node_id, classes="widget-container hw-detail-widget")
```

`canvas.vue`'s `[data-node-props-detail]` rule, keyed off the DOM attribute
`UINode._apply_detail_attr` stamps directly from `props.detail`, does the rank-based
hiding — a skin never reads the rank to decide anything. `port.widget_key is not None`
and `port.should_show_widget()` are real absence (this port has no widget at all), not a
density gate, so they still guard construction.

The one exception is the PINS/PINS_ALL split on the pin itself: an unlinked pin carries
`hw-detail-pins_all` when `not pin.is_linked()` — that condition comes from the port, not
from a resolved collapse or detail axis.

### Collapse is a construction gate; NodeDetail is not

Do not build what Node collapse excludes — per [ADR 0006](../../adr/0006-node-render-performance.md)
the cost driver for that axis is element *count*, and hiding with CSS would leave every
folded element built and re-walked by NiceGUI regardless. This is still a hard rule for
**collapse**.

The mirror-image rule holds for **NodeDetail**: do NOT gate its construction. The
measurement that flipped this (`workbench/playground/perf/pan-perf/RESULTS.md`, decision A) found the
per-rank cost was pan-time paint/layout, which `display: none` removes identically to
never building the element — so a construction gate there buys nothing but a slower,
NiceGUI-whole-tree-render card rebuild on every rank change.

This is also what makes NodeDetail's mechanism converge with **LOD**, which is
zoom-driven, lives entirely in CSS, and decides only what is *painted* of what already
exists. The two still do not compose and there is no rank arithmetic between them — keep
tagging elements `zoom-pan-lod1..3` as before, alongside whichever `hw-detail-*` class
applies.

### Ignoring it is safe, and measurable

Nothing enforces this. A skin that never calls `is_collapsed` renders every port unfolded: slower, never broken — the same posture [`render_pin`](../../reference/api/render_pin.md) takes for [`LayoutDirection`](../../reference/api/LayoutDirection.md).
The cost is that graph-level collapse silently does nothing for nodes using that skin, so
a user pulling the lever on a 300-node graph gets a partial result with no explanation.

Some skins ignore collapse **on purpose**: the reroute skin (already smaller than a
folded card would be), the annotation skin (a note is its text), and the error skin (a
failed render must show its failure, so it never folds).
`tests/ui/skin/test_node_skin_is_collapsed.py` holds that exemption list; in-repo skins
not on it must consult the resolver.

## Respecting the node's layout direction

A node's flow direction is **not** fixed left-to-right. [`LayoutDirection`](../../reference/api/LayoutDirection.md) resolves per
node through the framework < graph < node chain, exactly like `skin` does, and takes four
values: `l2r`, `r2l`, `t2b`, `b2t`. The execution engine imposes no directionality — this
is purely how a card is drawn.

### Resolve it per render, never store it

`SkinFactory` caches **one skin instance per registry key**, shared across every node in
every open graph. A skin therefore has no per-node state, and direction must be read off
the wrapper on each render:

```python
def render(self, main_card: ui.card, wrapper: NodeWrapper, *, on_stage: bool):
    layout = self.layout_of(wrapper)          # NodeSkin helper
    ...
```

Standalone skins (those not subclassing `NodeSkin`) call
`resolve_layout_direction(wrapper)` from `haywire.ui.skin.pin_render` directly — or
`resolve_graph_layout_direction(wrapper)` to follow the *graph* while ignoring a per-node
override, which is what `RerouteSkin` does: a dot on a wire should follow the wire.

Both resolvers degrade to `l2r` rather than raising. They run on the render path, so a
stale or unrecognised stored value must never take a card down.

### Pass it to `render_pin` — and let it derive both halves

```python
render_pin(port, node_id, layout=layout, pin_gutter=..., card_padding=..., pin_protrusion=..., on_stage=on_stage)
```

[`render_pin`](../../reference/api/render_pin.md) derives **both** the pin's CSS side and its `data-pin-dir-x/y` vector from
that one argument. Never compute them separately: the vector is what the edge layer reads
to shape its bezier, so a side/vector mismatch draws pins on the correct edge with edges
curving the wrong way, and nothing reports it. `layout` defaults to `l2r`, so a skin that
ignores it keeps the historical behaviour rather than breaking.

`card_padding` must be the padding on the axis **this pin crosses** — the caller picks it,
because only the caller knows which padding its card actually paints. `NodeSkin` exposes
`CARD_H_PADDING` and `CARD_V_PADDING` for the two axes.

> **Trap.** In a vertical layout the card must actually *paint* `padding-top`/
> `padding-bottom` matching what you hand to [`render_pin`](../../reference/api/render_pin.md). Reading the setting without
> applying it seats every pin slightly off its edge — identically on every node, which
> reads as a design choice rather than a bug.

### Vertical layouts are a different layout, not a mirrored one

`r2l` is a true mirror of `l2r`: the same rows, pins on the opposite side. `t2b`/`b2t` are
not. Pins move to the card's top and bottom edges, where there is no room for a label or
an inline widget, so `NodeSkin.render_pin_strip()` lays out **bare pins** and inlet/outlet
values are reached through the properties editor instead. Consequences:

- Port labels and inline widgets do not render for inlets/outlets. The node's
  `NodeDetail` rank still governs config labels.
- Tooltips matter more here — a tooltip is the only thing identifying a pin. They are
  unconditional since ADR 0032, for exactly this reason.
- **Groups are skipped.** A collapsible hierarchy has no meaning in a flat strip, so group
  control ports and everything nested under one are left out of the strip entirely.
- Config ports are unaffected in every direction: they carry no pin, so they have no edge
  to move to and keep rendering in the card body.
- The card's `min-w-64 max-w-sm` clamps size a label+widget content column that a vertical
  card does not have — drop them on that branch.

**A multi-column skin's columns follow the flow direction.** If your skin lays ports out in
side-by-side columns rather than one stack, the inlet column belongs on whichever side
inlets' pins protrude from — so under `r2l` the columns swap along with the pins. Flipping
only the pins strands each pin on the far side of its own label, and edges arriving from
one side cross back over the whole card to reach the column their labels live in. Derive it
from `layout.inlet_side` rather than hardcoding an order.

**Order the strips by edge, not by direction.** Whichever port direction belongs on the
card's *top* edge must be rendered first. Under `t2b` that is the inlets; under `b2t` it is
the outlets. A strip placed at the top of the card while its pins are sided `bottom`
offsets them *downward* — i.e. inward, and the pins render inside the card. Drive it off
`layout.inlet_side == "top"` rather than hardcoding a direction.

**Ghost pins belong in the strips.** The root ghost pins are inline flex items, so their
offset is relative to wherever they sit in the flow. Left in a mid-card header row, a
`top: -16px` moves a ghost 16px further *into* the card instead of out to an edge. In
vertical layouts render each one into the matching edge strip — that strip *is* the card
edge — and give it the same offset a real pin gets (`CARD_V_PADDING + PIN_GUTTER // 2 +
PIN_PROTRUSION`), since the strip's height comes from the real pins, not from the ghost's
smaller box.

**A pin strip must take no part in the card's layout.** Its pins are pushed outside the
border by `position: relative`, which leaves them *in flow* — so an in-flow strip reserves
a whole pin row of empty space inside the card, showing up as a gap between the border and
the node title. Collapsing that with a negative margin is not enough: the strip is still a
flex item, so the card's `row-gap` keeps allocating a slot beside it. `render_pin_strip`
positions the strip **absolutely** against the card's padding box, which removes it from
flex layout entirely while leaving every pin's static position — and therefore
[`render_pin`](../../reference/api/render_pin.md)'s offset — unchanged. Style the card through `NodeSkin.vertical_card_style()`
so it is a containing block and paints the block padding the offsets are measured against.

Icons need no work: the built-in `CONTROL`/[`CALLBACK`](../../reference/api/types.md#callback) glyphs and every library author's
per-type `icon_in`/`icon_out` are drawn pointing left/right, and [`render_pin`](../../reference/api/render_pin.md) rotates the
pin element 90° in vertical layouts rather than requiring a second axis of icon constants.
Rotation is about the centre, so `getBoundingClientRect()` — which the edge layer reads —
is unchanged.

> **The rotation is a custom property, not a `transform`.** [`render_pin`](../../reference/api/render_pin.md) emits
> `--hw-pin-rotate: rotate(90deg)`, and every rule that scales a pin composes it:
> `transform: var(--hw-pin-rotate, ) scale(1.4)`. `transform` is a single property, so a
> rule writing a bare `scale()` *replaces* the rotation rather than adding to it — which
> is what made vertical pins snap back to horizontal while hovered, dragged, or marked as
> an invalid target. If you add a new pin transform anywhere, compose the variable. The
> empty fallback (`var(--hw-pin-rotate, )`) resolves to nothing in horizontal layouts.

### One graph can mix directions

Because direction resolves per node, a `t2b` node can sit beside an `l2r` one and be wired
together. Nothing may assume both ends of an edge share an axis; each end contributes its
own vector. This is also why `NodeSkinSettings` declares geometry for *both* axes
(`card_padding`/`card_padding_block`, `pin_row_height`/`pin_column_width`) rather than one
reinterpreted set — that bag is library-global, so there is no single "current direction"
to reinterpret against.

### A pin on any side

[`render_pin`](../../reference/api/render_pin.md) takes no side argument. To put a pin on a given card edge, pass it the one
[`LayoutDirection`](../../reference/api/LayoutDirection.md) whose `inlet_side` (for an inlet) or `outlet_side` (for an outlet) is that
edge: an outlet on the bottom renders with `TOP_TO_BOTTOM`, an inlet on the right with
`RIGHT_TO_LEFT`. The pin's CSS side and its `data-pin-dir-x/y` then still come from one
source. The builtin `AnnotationSkin` keeps this as a table, `_LAYOUT[side]`, holding the one
layout whose inlet side is that side; its notes carry one swinglet set per side (ids
`{side}_{index}`), and a swinglet is drawn once, on its inlet side. The pins of a side sit
in an absolutely positioned strip on that edge and are centred along it as a group. The
open slot sits in a zero-width wrapper after the last pin (centred when the side has no
pins), and ghost pins get a wrapper of their own, rendered before the strip.

A pin may carry the class `hw-pin-reveal` to stay hidden until its card is hovered or an edge
drag is in progress (the canvas sets `edge-dragging` on its container meanwhile). It is hidden
with `visibility`, so it keeps its box: the drag's pin index still finds it, and a drop near
it commits to it. Never hide a pin with `display: none` — its rect collapses to the viewport
origin, and the index and its edges read that.

## Context menus: `data-hw-menu-surface-id`, and what a skin cannot address

A skin can add its own right-click menu on any element it renders, by writing one DOM
attribute:

```text
data-hw-menu-surface-id="<your-surface-id>"
```

The canvas detects this declaratively (`closest('[data-hw-menu-surface-id]')`, so the
*innermost* annotated ancestor wins if you nest them) and fires a `ContextMenuSurfaceEvent`
carrying the id. Whatever [`Surface`](../../reference/api/Surface.md) your library registered under that id — with panels
registered against it — opens as the menu. **The surface is entirely your library's to
declare and own; the framework does not pre-create anything for an id it hasn't seen.** An
id that resolves to nothing (no registered [`Surface`](../../reference/api/Surface.md) with that `id`) opens nothing at all,
silently, and logs a warning server-side — there is no error rendered on the canvas, so if
your menu never appears, check the server log for "no menu opened" before suspecting the
DOM attribute.

**This is the only menu a skin controls.** The pin, node, edge, and canvas (right-click on
empty space) menus are **structural or framework-declared**, not reachable through this
attribute:

- **Pin menu** — detected structurally from `data-pin-id`, which [`render_pin`](../../reference/api/render_pin.md) emits on
  every pin from every skin. A skin therefore neither opts a pin into having a menu nor can
  suppress the built-in one; that stopped being a skin decision entirely (see ADR-0029,
  "Routing"). Writing `data-hw-menu-surface-id` on a pin element has no effect — the
  structural pin check runs first and wins.
- **Node, edge, canvas menus** — all framework-declared [`Surface`](../../reference/api/Surface.md)s (`NodeInspector`'s
  sibling menus, `EdgeMenu`, `GraphContext`), reached by their own structural/declarative
  paths independent of this attribute.

Use `data-hw-menu-surface-id` for a menu on some *other* element your skin renders — a
custom badge, an inline control, a region of the card that isn't the node or a pin — that
you want right-clickable with commands only your library knows about.

### Ghost pins are excluded from pin detection

The structural pin detector is `[data-pin-id]:not([data-pin-ghost]), [data-port-id]`
— note the exclusion. A ghost pin is a node's fallback anchor for an edge whose port is
missing; it never takes part in a drag. It is not a real port: its id names no entry in
`node.ports`, so a menu opened there would both resolve nothing *and* swallow the click that
would otherwise fall through to the node's own context menu. If you author a skin that emits
ghost pins with `data-pin-ghost` (the convention [`render_pin`](../../reference/api/render_pin.md) itself follows),
right-clicking one correctly falls through past the pin check to whatever is next —
normally the node. Do not expect a ghost pin to carry a menu; it is deliberately excluded,
not an oversight to work around.

## A skin draws, widgets write

A skin writes nothing: it never sets a port value or a setting, never calls `Editor`, and
never redraws a card itself. Every control on a card is a widget, and a widget's writes take
the card's [edit route](../../reference/glossary.md), which checks the level mode, marks the
graph unsaved and records the undo step (see
[ADR 0055](../../adr/0055-every-user-edit-takes-the-edit-route.md)).
`tests/ui/skin/test_skins_write_nothing.py` checks the in-repo skins.

- **A port's widget:** [`BaseSkin.render_widget(port, node_id, classes="")`](../../reference/api/BaseSkin.md#render_widget) draws the port's own
  widget. The fold header is one: the [`FOLD`](../../reference/api/types.md#fold) type declares the [`FoldWidget`](../../reference/api/FoldWidget.md), so the stacked
  skin draws it inside its indented fold row, and the split skin, which draws a fold as an
  ordinary row, draws the same toggle.
- **A setting's widget:** `BaseSkin.render_setting_widget(bag, name, node_id, *, widget_key=None,
  classes="")` draws the widget of a settings field on the card, through the same routed
  model. `widget_key` picks a widget other than the field's own: the annotation skin draws
  [`AnnotationTextWidget`](../../reference/api/AnnotationTextWidget.md) on `annotation.text`, so the Properties panel keeps the plain text widget.
  The skin keeps the look by wrapping the widget in an element whose CSS the widget inherits.
- **Operable or not:** both calls stamp the widget (below), from the route's
  `required_mode`. A port or field declared `operable=False` is stamped `edit`, and the route
  needs level mode `edit` for its writes.

**Skin instances are app-wide singletons.** One instance of each skin draws every card, for
every session and canvas. A skin keeps no per-card or per-session state between renders; what
it needs during one render is keyed by node id, the way `BaseSkin._render` holds the card's
route.

## Pointer input below level mode `edit`

Below the mode an element requires, `AccessGate` takes its pointer input away (see
[ADR 0060](../../adr/0060-the-browser-projects-the-route.md)). One stamp, the classes `hw-requires` and `hw-requires-view|operate|edit` written by
[`stamp_requires`](../../reference/api/stamp_requires.md), says from which level mode an element takes input. It is a class, not an
attribute, because a Quasar field moves every attribute but `class` and `style` off its root:

- **A control** a skin draws must be a widget drawn through [`BaseSkin.render_widget`](../../reference/api/BaseSkin.md#render_widget) or
  [`BaseSkin.render_setting_widget`](../../reference/api/BaseSkin.md#render_setting_widget), which stamp it from the route's `required_mode`: `operate` for
  an operable widget, `edit` for an `operable=False` one. Unmarked card content counts as `edit`
  (fails closed), so a hand-made control on a card is dead below `edit` until stamped with
  [`stamp_requires(el)`](../../reference/api/stamp_requires.md) (`edit` by default; pass [`LevelMode.OPERATE`](../../reference/api/LevelMode.md#operate) for an operable one).
- **A read-only affordance** (a tooltip trigger, an info menu, a badge) is stamped `view` and takes
  input in every level mode. `add_pin_tooltip` stamps a pin that triggers its own tooltip; the
  diagnostics and comment badges [`BaseSkin`](../../reference/api/BaseSkin.md) draws are stamped this way. It must not offer a write.
- **Tooltips on gated content** show only from the mode that operates the content: a trigger
  inside a gated widget is inert below that mode, as the widget is.

Anything else on a card takes no pointer input below `edit`. The gate does not touch the
inside of a marked element, so its own `pointer-events` rules (a disabled widget's `none`)
stay in force.

## The markers: `BaseSkin` draws the badges

A skin never draws the diagnostics badge (errors, warnings, deprecation) or the
comment badge itself. `BaseSkin._render` calls `render_markers(card, wrapper,
on_stage=...)` after `render`, so every card shows them, whichever skin drew it.
The default places both just above the card's top-right corner in the patch, and
draws nothing on the stage. Override `render_markers` to place them elsewhere, or
to draw none (a skin too small for them); draw both or neither, since they share
one hook. Commands a warning calls for live in panels, not on the card: a
previous setup is restored from the node's right-click menu (ADR 0062).

## Stage view: the stage skin and the `on_stage` keyword

A node has a patch skin (`props.skin`) and a stage skin (`props.stage_skin`), each resolved framework < graph < node (`studio_skin` / `studio_stage_skin`, `GraphProperties.default_skin` / `default_stage_skin`); nothing crosses between the two chains. `UINode._render` draws with the stage skin on a stage canvas and the patch skin on a patch canvas, and passes `on_stage=self.channel.stage` through `SkinFactory.render(key, wrapper, *, on_stage=False, ...)` (the error-skin fallback forwards it too). See [ADR 0054](../../adr/0054-the-stage-view.md) and [ADR 0056](../../adr/0056-the-view-picks-the-skin.md).

- [`BaseSkin.render(self, main_card, wrapper, *, on_stage: bool)`](../../reference/api/BaseSkin.md#render) (`packages/haywire-core/src/haywire/ui/skin/base.py`). The keyword is **required**, so a skin outside the repo breaks loudly when it is not updated. A skin that suits both views draws its stage card when it is true; a skin made for the stage alone (tagged `stage-only`) may ignore it.
- [`render_pin(..., on_stage: bool)`](../../reference/api/render_pin.md) (`pin_render.py`) is required too. With `on_stage=True` it returns `None` for a port whose `port.on_stage` is false (its wire type is not an on-stage wire); a skin must tolerate that `None`. A drawn pin on an on-stage wire carries `data-pin-on-stage`; a stage canvas starts an edge drag only from such a pin, and refuses server-side any new edge it would not draw.
- **The default skins on stage** (Stacked, Split, and every `NodeSkin`) ignore three node settings:
  - **Collapse.** The collapse check is `self.is_collapsed(wrapper) and not on_stage`: a node collapsed in the patch is drawn expanded.
  - **Layout direction.** `self.layout_of(wrapper, on_stage=on_stage)` is `LEFT_TO_RIGHT` on stage. Pin side and direction vector both come from it.
  - **Detail.** [`BaseSkin.honours_detail(*, on_stage)`](../../reference/api/BaseSkin.md#honours_detail) (default `True`) says whether the node's Detail setting thins the skin's cards in a view; `NodeSkin` returns `not on_stage`, and `UINode` then stamps full detail on the stage card.
- **The row rule.** On stage a default-skin card draws a row only for a port that renders a widget there (`NodeSkin._shows_widget`): label plus widget, as in the patch. A port without a shown widget draws no label and no row. An on-stage pin without a widget is drawn alone in a bare pin row, so it keeps an anchor. Folds work on stage: the fold header is the fold's widget, so it follows the same row rule, a closed fold hides its children, and the state is the node's one fold state, shared with the patch. The split skin's config band honours fold state and is skipped when none of its configs shows a widget. A custom skin should follow the rule, or its on-stage cards show rows the default skin omits.
- **Ghost pins stay.** `render_ghost_pin` is unchanged, so an edge whose port is missing keeps its anchor on stage.
- Everything else about the card (the class-list contract above, `node-card`, `drag-handle`, the frame) holds on stage as in patch view.

### Tags: which lists offer a skin

[`@skin(tags=[...])`](../../reference/api/skin.md) says what a skin is for; untagged, a skin is `general`. Every skin list is built by [`skin_choices(include=..., exclude=...)`](../../reference/api/skin_choices.md) (`haywire.core.skin.settings`): a listed skin carries every tag in `include` and none in `exclude`.

| Tag | Meaning |
|---|---|
| `general` | For any node. |
| `stage-only` | Meant for a stage; patch lists leave it out. |
| `special` | For one kind of node only, named by a second tag (e.g. `widget-node`); general lists leave it out. |
| `graph-node` | With `special`: for Graph-nodes (Groups and macro placements). Their lists add these to the general ones. |

| List | Include | Exclude |
|---|---|---|
| Patch skin (studio, graph, node) | `general` | `special`, `stage-only` |
| Stage skin (studio, graph, node) | `general` | `special` |
| Graph-node patch skin | `general`, or `special` + `graph-node` | `special` without `graph-node`; `stage-only` |
| Graph-node stage skin | `general`, or `special` + `graph-node` | `special` without `graph-node` |

A skin made for the stage alone is tagged `["general", "stage-only"]`. A skin for one node kind is tagged `["special", "stage-only", "<kind>"]` (drop `stage-only` if it suits the patch too), and that node class overrides its `stage_skin` (or `skin`) field with [`skin_choices(include=["special", "<kind>"], exclude=["general"])`](../../reference/api/skin_choices.md) as its options. The lists decide only what is offered: a write naming any skin is accepted.

**A special skin checks its node.** Being offered only for its node kind does not mean a special skin only ever meets a node that can give it what it needs: a stand-in for a broken node keeps the skin its node had (ADR 0058), and a node's own data can be broken. The skin reads what it needs from the wrapper at every draw and, when it is missing, draws a message in the card naming the cause instead of its face, in `hw-text-danger`. It does not fall back to another skin: the failure is a developer's to fix and must show. Keep the title and pins in the patch, and leave `render_markers` alone, so the node's errors stay reachable.

**Widget nodes** are the worked example. `WidgetNodeSkin` (haybale-core) is tagged `["special", "stage-only", "widget-node"]`, and `BaseWidgetNode.props.stage_skin` takes its options from [`widget_node_stage_skin_choices()`](../../reference/api/widget_node_stage_skin_choices.md), which is [`skin_choices(include=["special", "widget-node"], exclude=["general"])`](../../reference/api/skin_choices.md). A third-party skin for widget nodes joins that list by carrying the same three tags; it needs no change to the nodes. The skin draws only the widget of each outlet the node declares (`port.is_outlet() and port.origin is PortOrigin.DECLARED`), so a setting promoted to a port never shows on the stage face. Its look per node comes from the widget node's `style` settings bag (label typography, card background and border, label position, maximum label width): the node owns the bag and the skin reads it, and a node without one draws the default face.

## The Inset

`InsetSkin` (haybale-graph-editor, tagged `special`, `graph-node`) draws a Graph-node card whose body shows the interior's stage, so a Group or placement works as an operable module. Only the Graph-node skin lists offer it.

- **Faces.** In the patch: the title, then the body, with the card's pins on the layout's edges (pin columns for L2R/R2L, pin strips for T2B/B2T) and its root ghost pins. On a stage: the body alone. Collapsed: the shared folded card. It honours no Detail and draws no port labels, widgets or config ports.
- **Body.** An `InsetView` builds one ordinary `UINode` per staged interior node, with its stage skin, at its raw stage position (`props.get_position(STAGE)`), so stage (0, 0) is the body's top-left. The containers carry `data-hw-inset-node`, never `data-node-id`. The body has a 240 × 160 floor and clips; an empty stage shows a placeholder. A node whose interior does not resolve gets a message instead of the view: "failed to build" for a stand-in, "has no interior" otherwise.
- **Writes.** The cards write through `EditRoute.for_subgraph(definition)`: the host route's level mode, recorded on the host's history.
- **Lifetime.** The host card redraws when an on-stage interior node repaints or the interior's stage membership changes (`GraphNode`), which rebuilds the view; a change to a node off stage leaves it as drawn. The skin hands `view.cleanup` to [`BaseSkin.on_card_cleanup`](../../reference/api/BaseSkin.md#on_card_cleanup), so the old cards are released with the card. A skin that builds anything outliving its draw call does the same.
- **Input.** `canvas.vue` makes everything inside `[data-hw-inset]` inert except stamped (`.hw-requires`) subtrees the mode reaches, and hides its pins, so a press acts on the host card; box select skips the body. The Inset draws no edges.

## Where the default skins live

Stacked (the default skin), Split, Error, their `NodeSkin` base and the `NodeSkinSettings` geometry bag (namespace `ui.node.skin`) ship in **haybale-graph-editor**, the library that draws node cards: `haybale_graph_editor.skins.node_skin.NodeSkin`. A skin that subclasses `NodeSkin` depends on haybale-graph-editor. A skin built on [`BaseSkin`](../../reference/api/BaseSkin.md) (as `WidgetNodeSkin` and the builtin reroute and annotation skins are) depends on haywire-core only. See [ADR 0057](../../adr/0057-the-default-skins-live-in-the-graph-editor.md).

## TODO

- [ ] Write content
- [ ] Document [`@skin(hidden=True)`](../../reference/api/skin.md) — registers a skin normally but excludes it from the skin picker (used by the error/fallback skin, which sets `_is_error=True, hidden=True`). See glossary term **Hidden component**.
- [ ] Verify against codebase
- [ ] Archive source files
