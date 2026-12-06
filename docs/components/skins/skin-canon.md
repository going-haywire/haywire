---
serve: product
status: current
doc_template: canonical-example
scope: Read when writing a node skin (a node card's visual variant) — BaseSkin and @skin, the card's class contract, render_pin, tags, the stage
see-also:
  - ../widgets/widget-canon.md
  - ../themes/theme-canon.md
  - ../../reference/glossary.md
---

# Skin — Canonical Example

A **skin** draws a node's card on the canvas: its frame, title, rows and pins. The user
picks a skin per node, per graph or for the studio, once for the patch and once for the
stage. You write one when a kind of node should look different from the default card,
or when your library wants a look of its own. You don't write one to recolour cards,
which is a [theme](../themes/theme-canon.md), or to change a control on a card, which is
a [widget](../widgets/widget-canon.md).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | registers the skin, with the tags that decide which lists offer it | [`@skin`](../../reference/api/skin.md), [`skin_choices`](../../reference/api/skin_choices.md) |
| the class | draws every card that uses it | [`BaseSkin`](../../reference/api/BaseSkin.md) |
| `render()` | the card's classes, content and pins | [`BaseSkin.render`](../../reference/api/BaseSkin.md#render) |
| the pins | one per port that has one, with its side and direction | [`render_pin`](../../reference/api/render_pin.md), [`LayoutDirection`](../../reference/api/LayoutDirection.md) |
| the controls | each port's or setting's widget, writing through the card's route | [`BaseSkin.render_widget`](../../reference/api/BaseSkin.md#render_widget), [`BaseSkin.render_setting_widget`](../../reference/api/BaseSkin.md#render_setting_widget), [`stamp_requires`](../../reference/api/stamp_requires.md) |

A skin built on [`BaseSkin`](../../reference/api/BaseSkin.md) depends on haywire-core
alone. The default skins (Stacked, Split) and their base `NodeSkin`, which resolves
collapse, layout direction and the card's geometry, live in haybale-graph-editor; a skin
that subclasses them depends on that library ([ADR 0057](../../adr/0057-the-default-skins-live-in-the-graph-editor.md)).
How a card is chosen and drawn per view: [ADR 0054](../../adr/0054-the-stage-view.md),
[ADR 0056](../../adr/0056-the-view-picks-the-skin.md).

## Example

```python
--8<-- "barn/haybale-testing/haybale_testing/skins/title_skin.py:title_skin"
```

from: `TitleSkin` — registry_key: `haybale-testing:skin:TitleSkin`

It draws a node as its title, with its pins on the card's edges, always left to right
and never folded. `tests/ui/skin/test_title_skin.py` draws a node with it and checks the
card's classes, the title, and a pin per port on its side.

## Rules

- **Keep `node-card`, `zoom-pan-lod0` and `drag-handle` on the card.** The canvas reads
  them: without `node-card` the card stops growing partway through a resize, without
  `zoom-pan-lod0` it loses its hover and zoom detail, without `drag-handle` the node
  cannot be dragged. Classes match as whole words, so `my-node-card` is not
  `node-card`: add yours beside it.
- **A skin keeps no state per card.** One instance draws every card that uses it, in
  every graph and session. Whatever one render needs is keyed by node id; whatever
  outlives the render is released through
  [`on_card_cleanup`](../../reference/api/BaseSkin.md#on_card_cleanup).
- **Draw controls as widgets.** A skin writes nothing; its controls are widgets drawn
  with `render_widget` or `render_setting_widget`, whose writes check the level mode,
  mark the graph unsaved and record the undo step ([ADR 0055](../../adr/0055-every-user-edit-takes-the-edit-route.md)).
  An element of your own takes no pointer input below level mode `edit` until
  [`stamp_requires`](../../reference/api/stamp_requires.md) marks it; a read-only one
  (a badge, a tooltip trigger) is stamped `view` and offers no write
  ([ADR 0060](../../adr/0060-the-browser-projects-the-route.md)).
- **Paint the padding you pass to `render_pin`.** Each pin is offset against
  `card_padding`; a card that paints another padding seats every pin off its edge by the
  difference, the same on every node, so it looks deliberate.
- **Let `render_pin` decide the side.** It derives the pin's side and the direction its
  edges leave from one `layout`; a side computed elsewhere puts pins on the right edge
  with edges curving the wrong way.
- **A multi-column skin's columns follow the flow.** The inlet column belongs on the
  side inlets' pins sit on, so under right to left the columns swap along with the pins.
- **Collapse decides what is built; Detail only hides.** Build nothing a folded card
  leaves out (the cost is the number of elements, [ADR 0006](../../adr/0006-node-render-performance.md)).
  For Detail, build everything and write the rank classes unconditionally
  ([`honours_detail`](../../reference/api/BaseSkin.md#honours_detail),
  [ADR 0032](../../adr/0032-node-detail-and-collapse.md)).
- **Hide a pin only with `hw-pin-reveal`.** A pin with `display: none` has no box, so the
  edges and the drag read it at the viewport's origin. A CSS rule that transforms a pin
  composes `var(--hw-pin-rotate, )`, or vertical pins turn back while hovered.
- **Leave `.widget-container` alone.** The canvas sizes widget containers with
  `!important` rules that outrank a skin's; a widget declares its own size on
  [`@widget`](../../reference/api/widget.md).
- **On the stage, `render_pin` may return `None`.** It draws only the pins of on-stage
  wires there. Draw a row only for a port that shows a widget on the stage, as the default
  skins do.
- **A menu of your own needs a surface.** `data-hw-menu-surface-id="<id>"` on an element
  opens the [`Surface`](../../reference/api/Surface.md) your library registered under
  that id; the innermost such element wins. An id with no surface opens nothing and only
  logs a warning on the server. Pin, node, edge and canvas menus are the framework's and
  cannot be redirected ([ADR 0029](../../adr/0029-surface-model.md)).
- **A special skin checks its node.** A skin offered for one node kind can still meet a
  stand-in for a broken node ([ADR 0058](../../adr/0058-a-broken-node-keeps-its-data.md)).
  When the node lacks what the skin needs, draw a message naming the cause in the card,
  keep the title and pins, and fall back to no other skin.

Recolouring every card at once: [themes](../themes/theme-canon.md).
