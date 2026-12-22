---
name: NiceGUI's user simulation drops each page's module from sys.modules
description: Ending, user_simulation pops from sys.modules the module (and its parent packages) of every page route outside tests.*, so a later patch by string path patches a fresh copy and the code under test runs unpatched
type: project
---

When a `user_simulation` ends (the `user` fixture, or `user_simulation(main_file=...)`),
NiceGUI's `nicegui_reset_globals` pops from `sys.modules` the module of every `@ui.page`
registered during it whose `__module__` does not start with `tests.`, and each of that module's
parent packages (`nicegui/testing/general.py`).

A page from production code, such as the studio's own (`HaywireApp.create_ui` in
`haywire_studio.app`), therefore leaves `haywire_studio` and `haywire_studio.app` out of
`sys.modules`. A later test's `patch("haywire_studio.app.run_app")` imports a second copy and
patches it, while the functions the test imported at the top of its file still read the first
copy's globals: the real code runs where a mock was expected. The symptom is a test that passes
alone and fails after the page's test in the same worker; `test_no_browser_flag` called the
real `run_app` and NiceGUI refused (`Cannot add middleware after an application has started`).

**How to apply:** a test that draws a page defined outside `tests.` keeps the entries the
simulation pops and puts them back when it ends, as the `window` fixture of
`tests/studio/test_app/test_client_lifecycle.py` does. A page defined in a test module
(`tests/studio/real_shell.py`) is not popped.
