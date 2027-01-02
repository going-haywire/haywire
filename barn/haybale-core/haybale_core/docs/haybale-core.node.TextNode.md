# Text

A text field that sends its text on Enter, and shows the text it is fed

A text field that sends its text when you press Enter or leave the field.

Nothing is sent while you type, so a consumer never sees a half-typed value. A
text arriving at *In* shows in the field and is sent on. Last write wins, so a
fed field is a display. When the feeding edge goes, the field keeps its last text.

## Inlets

- **In** · `STRING` — A value to show on the control and send on from Value

## Outlets

- **Value** · `STRING` — The value set on the control, or the last one In brought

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

## Reference

- Ports: `in` (`haywire-core:type:STRING`), `value` (`haywire-core:type:STRING`)
- Settings: `style.label_position`, `style.max_label_width`, `style.label_align`, `style.font`, `style.font_size`, `style.bold`, `style.italic`, `style.label_color`, `style.background`, `style.border`
