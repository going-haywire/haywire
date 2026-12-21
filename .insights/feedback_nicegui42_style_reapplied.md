# NiceGUI 4.2 puts an element's server style back on every re-render

**Symptom.** A node dragged on the canvas jumps back to where it started for a moment
when the drop ends, then lands where it was dropped once the server's position update
arrives (about 50 ms later). The browser tests that measure the card right after the drop
(`test_a_note_drags_by_its_text`, `test_gadget_follows_node_drag`) fail; under 3.18, 4.0
and 4.1 they pass. No error, and no server message for the card when it jumps.

**Cause.** NiceGUI 4.2.0 ([zauberzeug/nicegui#6584](https://github.com/zauberzeug/nicegui/pull/6584))
passes an element's style to Vue as its reactive object instead of a string. Vue copies a
reactive style object on every render, so every re-render of the tree around the element
counts as a style change, and Vue writes *every* key of the server's style onto the DOM
again. A value the browser wrote itself under a key the server also set (`left`/`top` of
a dragged card, a `cursor`) is overwritten with the server's last value. With the string
in 3.x and 4.0–4.1, Vue compared the strings and wrote nothing while the server style was
unchanged. A re-render needs no message for the element itself: a reactive change in its
parent component (the canvas ending a drag) is enough.

**Fix.** Open (#493). A key the browser writes must not also be a key the server's
`.style()` set on the same element, or the browser must write its value into the element's
entry in NiceGUI's element store as well, so a re-render puts back the same value.

**Check.** In the browser, watch the element's `style` attribute with a MutationObserver
around the gesture: a write back to the old value with no `update` message for the element
on `window.socket` is this trap.
