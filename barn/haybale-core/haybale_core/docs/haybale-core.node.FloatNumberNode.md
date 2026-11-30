# Float Number

A number box that sends a decimal number, and shows the one it is fed

A number box that sends a decimal number: drag it, or click and type.

A value arriving at *In* shows in the box and is sent on. Last write wins, so a
fed box is a display: a value typed into it lasts until the next one arrives.
When the feeding edge goes, the box keeps its last value.

*Min* and *Max* are unbounded until set. They and *Step* can be promoted to
inlets. Nothing clamps the value: one outside the range is sent on unchanged.

## Inlets

- **In** · `FLOAT` — Decimal number

## Outlets

- **Value** · `FLOAT` — Decimal number

## Settings

- **Label Position** (style) · default `'left'` — Where the label sits: left of the control, above it, or not at all
- **Max Label Width** (style) · default `None` — The widest the label gets when it is on the left: it takes half the row up to this width. None is 9rem, as in the properties panel
- **Label Alignment** (style) · default `'left'`
- **Font** (style) · default `'sans'`
- **Text Size** (style) · default `14` — Size of the label in pixels
- **Bold** (style) · default `False`
- **Italic** (style) · default `False`
- **Label Color** (style) · default `''` — Empty uses the theme's text color
- **Background** (style) · default `''` — Fill behind the label and control; empty draws none
- **Border** (style) · default `False` — Draw the theme's node border around the card
- **Min** (range) · default `None` — The lowest value; none is unbounded
- **Max** (range) · default `None` — The highest value; none is unbounded
- **Step** (range) · default `0.1` — How much one drag step or arrow changes it

## Reference

- Key: `haybale-core:node:FloatNumberNode` · kind: node · class: `FloatNumberNode`
- Ports: `in` (`haywire-core:type:FLOAT`), `value` (`haywire-core:type:FLOAT`)
- Settings: `style.label_position`, `style.max_label_width`, `style.label_align`, `style.font`, `style.font_size`, `style.bold`, `style.italic`, `style.label_color`, `style.background`, `style.border`, `range.min`, `range.max`, `range.step`
