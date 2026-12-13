---
name: An icon's glyph in an inner span takes the panel's text colour
description: Some browsers wrap a ligature icon's text in a <span>; the blanket .hw-panel * colour rule then paints the glyph body-white whatever colour the q-icon has
type: project
---
Quasar renders a ligature icon as `<i class="q-icon material-icons">warning</i>`, but in some
browsers (seen in Firefox, likely an extension or built-in translation) the text ends up in an
inner `<span aria-hidden="true">`. The shell's blanket rule `.hw-panel *:not(...) { color:
var(--hw-text-body) }` matches that span directly, so the glyph is white even though the `<i>`
computes the intended colour (`hw-text-warning`, an inline `!important`, a Quasar `color` prop).

**Symptom:** a coloured icon shows white in one browser only; DevTools shows the right colour on
the `<i>`, and an inner `<span>` around the glyph.

**Guard:** `STATIC_CSS` in `haywire/ui/app/shell.py` has `.q-icon > span { color: inherit
!important; }`; `tests/ui/harness/test_icon_colour.py` checks it. A headless Chromium page does
not reproduce the span on its own: the test inserts it.
