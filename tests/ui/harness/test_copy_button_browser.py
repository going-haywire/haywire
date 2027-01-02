"""Browser regression for the copy-to-clipboard button (Slice 6, Task 3).

Proves the real click -> JS -> ui.notify() path end-to-end in an actual
browser: mounts a page with ``hui.code_snippet("copy-me")``, clicks its copy
button, and asserts the success notification appears.

Scope note: the harness always runs on localhost, which **is** a secure
context (``navigator.clipboard`` is available), so this test can only exercise
the ``navigator.clipboard.writeText()`` happy path — it does not and cannot
exercise the ``document.execCommand('copy')`` fallback used outside secure
contexts (e.g. a LAN-exposed studio over plain http). That fallback is
covered by tests/ui/elements/test_clipboard_script_browser.py, the outcome's
report by tests/ui/elements/test_copy_button.py, and by manual LAN
verification (Task 4). See .insights/feedback_clipboard_secure_context.md.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

_COPY_BUTTON_PATH = "/copy-button"

pytestmark = pytest.mark.ui


def test_copy_button_click_shows_copied_notification(page: Page, harness, browser_name: str):
    """Clicking the code_snippet copy button shows the success notification.

    localhost is a secure context, so the click drives the real
    navigator.clipboard.writeText() branch of clipboard_script() (not the
    execCommand fallback) through perform_copy()'s async handler.
    """
    if browser_name == "chromium":
        # Headless Chromium refuses a write without the permission a user's browser has.
        page.context.grant_permissions(["clipboard-write"])
    goto_ready(page, f"{harness}{_COPY_BUTTON_PATH}")

    page.get_by_role("button").click()

    expect(page.locator(".q-notification")).to_be_visible()
    expect(page.locator(".q-notification.bg-negative")).to_have_count(0)
