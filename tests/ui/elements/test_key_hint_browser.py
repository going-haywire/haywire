"""The shell's stylesheet shows the one spelling of a shortcut that matches the platform.

``hui.key_hint`` draws both spellings, ``⌘C`` in a ``.hw-keys-mac`` span and ``Ctrl+C`` in a
``.hw-keys-other`` span, and the shell CSS hides the one that does not match the
``data-hw-platform`` flag the keymap listener sets on ``<html>`` (``key_hint``'s docstring; the
design guide, §8.23). The flag's values, ``mac`` and ``other``, are the listener's
(``keymap_listener.vue``). The test serves the studio's ``STATIC_CSS`` on a plain page in Chromium
and reads which span the browser shows.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from haywire.ui.app.shell import STATIC_CSS

pytestmark = pytest.mark.browser

_HINT = (
    '<span class="contents"><span class="hw-keys-mac">⌘C</span>'
    '<span class="hw-keys-other">Ctrl+C</span></span>'
)


@pytest.mark.parametrize(
    ("flag", "shown"),
    [("mac", "⌘C"), ("other", "Ctrl+C"), (None, "Ctrl+C")],
    ids=["mac", "other", "before the listener sets it"],
)
def test_the_spelling_of_the_platform_is_the_one_shown(page: Page, flag: str | None, shown: str) -> None:
    attr = f' data-hw-platform="{flag}"' if flag else ""
    page.set_content(f"<html{attr}><head><style>{STATIC_CSS}</style></head><body>{_HINT}</body></html>")

    visible = page.evaluate(
        "() => [...document.querySelectorAll('.hw-keys-mac, .hw-keys-other')]"
        ".filter(el => getComputedStyle(el).display !== 'none').map(el => el.textContent)"
    )

    assert visible == [shown]
