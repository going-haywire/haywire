# NiceGUI 4 renamed the page's element ids: `c<id>` became `ng-<id>`

**Symptom.** A field that should take focus when a popup opens never does, in every
browser, while the tests pass. Typing goes nowhere until the user clicks into the field.
No error anywhere: `document.getElementById("c123")` simply returns `null`, and `?.focus()`
swallows it. Found in the live check of the node search (#488); `hui.input_field(autofocus=True)`
had been dead the same way since the studio moved to NiceGUI 4.

**Cause.** NiceGUI renders an element's id into the DOM with a prefix: `c` in 3.x,
`ng-` in 4.x (`HTML_ID_PREFIX` in `nicegui.js`). Core declared `nicegui>=3.18.0` until #493,
so a checkout's environment and the test harness ran 3.18 while the umbrella's studio ran
4.0; core now requires `nicegui>=4`, but a library repository pinning an older floor can
still run 3.x. Code that builds the DOM id by hand works in one and not the other.

**Fix.** Never spell the prefix. In JavaScript, find an element by its NiceGUI id with
`getHtmlElement(<id>)`, which adds the right prefix in both versions; from Python,
`element.run_method(...)` or `getHtmlElement({element.id})` inside `ui.run_javascript`.

**Check.** `grep -rn 'getElementById("c\|#c{' packages barn` should find nothing. The
NiceGUI version a studio runs is in its page's static paths (`/_nicegui/<version>/`).
