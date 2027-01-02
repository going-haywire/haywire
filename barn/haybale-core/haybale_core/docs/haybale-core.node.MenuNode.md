# Menu

A drop-down that sends the item picked, and shows the item it is fed

A drop-down that sends the text of the item picked.

Edit the items in *Options*; they can also be promoted to an inlet. A text
arriving at *In* is shown and sent on, even one that is not among the options:
the menu lists such a text while it shows it, and drops it from the list once
another item is picked or arrives. Last write wins, so a fed menu is a display.
When the feeding edge goes, the menu keeps its last item.

## Inlets

- **In** · `STRING` — A value to show on the control and send on from Value

## Outlets

- **Value** · `CHOICES` — The value set on the control, or the last one In brought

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
- **Options** (menu) · default `['One', 'Two', 'Three']` — The items the menu offers, in order

## Reference

- Ports: `in` (`haywire-core:type:STRING`), `value` (`haywire-core:type:CHOICES`)
- Settings: `style.label_position`, `style.max_label_width`, `style.label_align`, `style.font`, `style.font_size`, `style.bold`, `style.italic`, `style.label_color`, `style.background`, `style.border`, `menu.options`
