"""The studio's readiness marks: the shell's ``data-hw-synced`` and a canvas's ``data-hw-fit-done``.

Scripted clients (these tests, the documentation scenes) wait for them instead of for time or
network idle. The shell stamps ``<body>`` last in its build, as harness pages do; every canvas
marks its root once its first fit has run. Asserted in a browser: the order of the server's
messages and of the client's frames is the browser's.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

pytestmark = pytest.mark.ui

# Records the content layer's transform at the moment each canvas gains data-hw-fit-done.
# A MutationObserver callback runs before the next frame, so it sees the frame the mark was set in.
_RECORD_TRANSFORM_AT_MARK = """
window.__hwTransformAtMark = [];
new MutationObserver((records) => {
    for (const r of records) {
        if (r.attributeName !== 'data-hw-fit-done') continue;
        const content = r.target.querySelector('.zoom-pan-content');
        window.__hwTransformAtMark.push(content ? content.style.transform : null);
    }
}).observe(document, { attributes: true, attributeFilter: ['data-hw-fit-done'], subtree: true });
"""

_UNFITTED = "translate(0px, 0px) scale(1)"


def test_the_shell_stamps_its_page_synced(page: Page, harness):
    """``goto_ready`` returns on the real shell: the route stamps nothing, the shell does."""
    goto_ready(page, f"{harness}/shell")

    expect(page.locator('[data-hw-slot="action"]')).to_be_visible()
    expect(page.locator('[data-hw-slot="edit"]')).to_be_visible()


def test_a_graph_editor_canvas_marks_its_fit_done_after_the_fit(page: Page, harness):
    """A real GraphEditor's canvas carries the pending mark, then the done mark, set after its fit."""
    page.add_init_script(_RECORD_TRANSFORM_AT_MARK)
    goto_ready(page, f"{harness}/graph-slot")

    canvas = page.locator(".zoom-pan-container[data-hw-fit-pending]")
    expect(canvas).to_have_attribute("data-hw-fit-done", "1")
    transforms = page.evaluate("() => window.__hwTransformAtMark")
    assert len(transforms) == 1
    assert transforms[0] not in (None, "", _UNFITTED)


def test_a_canvas_without_a_fit_is_marked_after_its_first_report(page: Page, harness):
    """A canvas whose page skips the fit still gets the mark, so a wait for it never hangs."""
    goto_ready(page, f"{harness}/graph-detail-culled")

    expect(page.locator(".zoom-pan-container")).to_have_attribute("data-hw-fit-done", "1")
    wait_for_canvas_settled(page)
