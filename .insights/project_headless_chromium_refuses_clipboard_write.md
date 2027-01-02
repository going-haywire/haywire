---
name: Headless Chromium refuses a clipboard write without the permission
description: In the browser tier, headless Chromium rejects `navigator.clipboard.writeText()` on localhost unless the test grants `clipboard-write`; a test of a real copy that does not grant it sees the failure notice, and one that passed without it was passing on a script that ignored the result.
type: project
---

A browser test whose click copies through the Clipboard API (the harness page's
`hui.code_snippet`, anything built on `clipboard_script`) runs in a secure context on
localhost, yet headless Chromium rejects the write with `NotAllowedError`: the Playwright
context holds no `clipboard-write` permission. `clipboard_script` awaits the write and
evaluates to `false`, so the page shows the failure notice.

Grant it in the test, for Chromium only: Firefox writes on a click without a permission
and Playwright's Firefox does not know the name.

```python
if browser_name == "chromium":
    page.context.grant_permissions(["clipboard-write"])
```

A copy test that passes without the grant is not testing the write: the script under it
does not wait for the write's answer. See `tests/ui/harness/test_copy_button_browser.py`.
