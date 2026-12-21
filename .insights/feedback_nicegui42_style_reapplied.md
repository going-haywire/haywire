# NiceGUI 4.2 puts an element's server style back on every re-render

**Symptom.** A value the browser writes into an element's style falls back to the
server's at the next render. A node dragged on the canvas jumps back to where it started
for a moment when the drop ends, then lands where it was dropped once the server's
position update arrives (about 50 ms later). A slot resized by its sash goes back to its
first width for good. No error, and no server message for the element when it happens.

**Cause.** NiceGUI 4.2.0 ([zauberzeug/nicegui#6584](https://github.com/zauberzeug/nicegui/pull/6584))
passes an element's style to Vue as its reactive object instead of a string, to keep
semicolons inside CSS values. Vue copies a reactive style object on every render, and for
an object style it writes *every* key onto the DOM on each patch; for a string it writes
only when the string changed. That is Vue's design, not a NiceGUI bug: Vue's one exception
keeps a `<textarea>`'s hand-resized `width`/`height`. So a value the browser wrote under a
key the server's `.style()` also set (`left`/`top`/`cursor` of a card, a slot's `width`, a
CSS variable) is overwritten with the server's last value. 3.x and 4.0–4.1 passed the
string and wrote nothing while it was unchanged. A render needs no message for the element
itself: any reactive change in the component that renders it is enough.

**Fix.** Where the browser writes a key the server's style also has, it writes the value
into the element's entry in NiceGUI's store too, raw (`Vue.toRaw(mounted_app.elements[id].style)`)
so the write causes no render; a render then writes the same value. The server's next
update of the element replaces the entry and stays the authority. Done in `canvas.vue`
(`_setCardStyle`), the shell's sash script (`setSize`) and haybale-image's viewer
(`setWidthFloor`) in #493. An element whose DOM id is not NiceGUI's (`ng-<id>`) is found
by `props.id`; within a canvas, among its own children, as two canvases can share a node
id. A key the server never sets needs none of this.

**Check.** In the browser, watch the element's `style` attribute with a MutationObserver
around the gesture: a write back to the old value with no `update` message for the element
on `window.socket` is this trap.
