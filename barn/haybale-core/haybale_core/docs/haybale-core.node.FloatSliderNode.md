# Float Slider

A slider that sends a decimal number, and shows the one it is fed

A slider that sends a decimal number from Min to Max.

A value arriving at *In* moves the slider and is sent on. Last write wins, so a
fed slider is a display: dragging it sends a value that lasts until the next one
arrives. When the feeding edge goes, the slider keeps its last value.

*Min*, *Max* and *Step* can be promoted to inlets. Nothing clamps the value: one
outside the range is sent on unchanged.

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
- **Min** (range) · default `0.0` — The slider's left end
- **Max** (range) · default `1.0` — The slider's right end
- **Step** (range) · default `0.01` — The smallest change the slider makes

## Reference

- Key: `haybale-core:node:FloatSliderNode` · kind: node · class: `FloatSliderNode`
- Ports: `in` (`haywire-core:type:FLOAT`), `value` (`haywire-core:type:FLOAT`)
- Settings: `style.label_position`, `style.max_label_width`, `style.label_align`, `style.font`, `style.font_size`, `style.bold`, `style.italic`, `style.label_color`, `style.background`, `style.border`, `range.min`, `range.max`, `range.step`
