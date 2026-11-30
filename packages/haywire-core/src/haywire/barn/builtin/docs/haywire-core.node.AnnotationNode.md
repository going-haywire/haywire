# Annotation

A box of text for diagrams; links to other annotations with styled arrows

A note on the canvas, with arrows to other notes.

Double-click the card to write the text in place; the properties panel sets
the font, colors and alignment. Line breaks are kept.

Hover the card to show one open pin on each side. Drag from a pin on any side
to a pin on any side of another annotation: an arrow can leave or arrive at
each of them, and two pins are joined by one arrow at most. The arrow head sits
at the end you dropped on; change the heads, colour, dash and width in the
arrow's edge menu.

A pin you connect stays, and a new open pin appears after it, so a side can
hold any number of arrows. A side's pins are kept centred along it. Deleting
an arrow removes a pin it leaves without one; undoing the delete brings the
pin back. You can also remove a pin from its pin menu.

Arrows between annotations are drawn and saved with the graph but never run.
The node also has a control inlet and outlet that pass control and its
payload straight through, so a note can sit inside a control chain. They are
drawn while linked, or always when *Show Control Pins* is on.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Swinglets

- **Top 0** · `ADD` — Grows a new port from whatever connects to it
- **Right 0** · `ADD` — Grows a new port from whatever connects to it
- **Bottom 0** · `ADD` — Grows a new port from whatever connects to it
- **Left 0** · `ADD` — Grows a new port from whatever connects to it

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Text** (annotation) · default `''` — What the note says; double-click the card to edit it
- **Horizontal Alignment** (annotation) · default `'center'`
- **Vertical Alignment** (annotation) · default `'middle'`
- **Font** (annotation) · default `'sans'`
- **Text Size** (annotation) · default `14` — Size of the text in pixels
- **Bold** (annotation) · default `False`
- **Italic** (annotation) · default `False`
- **Underline** (annotation) · default `False`
- **Text Color** (annotation) · default `''` — Empty uses the theme's text color
- **Highlight Color** (annotation) · default `''` — Marker behind the text; empty draws none
- **Show Control Pins** (annotation) · default `False` — Draw the control pins while they are unlinked

## Reference

- Key: `haywire-core:node:AnnotationNode` · kind: node · class: `AnnotationNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `top_0` (`haywire-core:type:ADD`), `right_0` (`haywire-core:type:ADD`), `bottom_0` (`haywire-core:type:ADD`), `left_0` (`haywire-core:type:ADD`)
- Settings: `annotation.text`, `annotation.h_align`, `annotation.v_align`, `annotation.font`, `annotation.font_size`, `annotation.bold`, `annotation.italic`, `annotation.underline`, `annotation.text_color`, `annotation.highlight_color`, `annotation.show_control_pins`
