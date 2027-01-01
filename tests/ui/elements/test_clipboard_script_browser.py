"""The clipboard script copies its value as it is, also outside a secure context (a LAN studio over http).

The script ``clipboard_script`` returns is run in Chromium on a plain page. The clipboard is the
edge: ``navigator.clipboard.writeText`` and ``document.execCommand('copy')`` are replaced in the
page by recorders, which note the text that would reach the clipboard (for ``execCommand``, the
selected text of the element that is focused when it is called) and answer as the test says:
``writeText`` resolves, or rejects as a browser does when the page lacks focus or permission.
A secure context is made or taken away by redefining ``window.isSecureContext`` and
``navigator.clipboard``, as a page at ``http://<lan-ip>`` has them.

The expected values come from ``clipboard_script``'s docstring: the Clipboard API in a secure
context, else a hidden ``<textarea>`` and ``execCommand('copy')``; the script evaluates to whether
the copy worked, ``false`` for a write the browser refuses; the text area is taken away whatever
``execCommand`` does; the value is JSON-encoded, so quotes and newlines in a token or a source text
are safe; and from ``.insights/feedback_clipboard_secure_context.md``.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from haywire.ui.elements.elements import clipboard_script

pytestmark = pytest.mark.browser

# Replaces the clipboard's two ways in with recorders; `window.copied` collects what reaches it.
_EDGE = """([secure, answer]) => {
    window.copied = [];
    Object.defineProperty(window, 'isSecureContext', {value: secure, configurable: true});
    if (secure) {
        Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
            writeText: (text) => {
                window.copied.push(['api', text]);
                return answer === 'reject'
                    ? Promise.reject(new DOMException('Document is not focused.', 'NotAllowedError'))
                    : Promise.resolve();
            },
        }});
    } else {
        Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true});
    }
    document.execCommand = (command) => {
        if (answer === 'throw') throw new DOMException('refused', 'SecurityError');
        const el = document.activeElement;
        window.copied.push([command, el.value.slice(el.selectionStart, el.selectionEnd)]);
        return answer;
    };
}"""


def _copy(page: Page, value: str, *, secure: bool, answer: bool | str = True) -> tuple[object, list, int]:
    """Run the script for ``value``; return its result, what reached the clipboard, and the elements left."""
    page.set_content("<html><body><p>page</p></body></html>")
    page.evaluate(_EDGE, [secure, answer])
    before = page.evaluate("() => document.body.querySelectorAll('*').length")
    result = page.evaluate(clipboard_script(value))
    copied = page.evaluate("() => window.copied")
    left = page.evaluate("() => document.body.querySelectorAll('*').length") - before
    return result, copied, left


def test_a_secure_context_copies_through_the_clipboard_api(page: Page) -> None:
    assert _copy(page, "hw_token_1234", secure=True) == (True, [["api", "hw_token_1234"]], 0)


def test_a_write_the_clipboard_api_refuses_evaluates_to_false(page: Page) -> None:
    result, copied, _left = _copy(page, "hw_token_1234", secure=True, answer="reject")

    assert copied == [["api", "hw_token_1234"]]
    assert result is False


def test_outside_a_secure_context_a_hidden_text_area_is_copied_and_taken_away(page: Page) -> None:
    assert _copy(page, "hw_token_1234", secure=False) == (True, [["copy", "hw_token_1234"]], 0)


def test_a_copy_the_browser_refuses_evaluates_to_false(page: Page) -> None:
    result, copied, left = _copy(page, "hw_token_1234", secure=False, answer=False)

    assert result is False
    assert copied == [["copy", "hw_token_1234"]]
    assert left == 0


def test_a_copy_that_raises_evaluates_to_false(page: Page) -> None:
    result, copied, _left = _copy(page, "hw_token_1234", secure=False, answer="throw")

    assert result is False
    assert copied == []


def test_a_copy_that_raises_leaves_no_text_area_in_the_page(page: Page) -> None:
    """The text area holds the value, a token perhaps, so it must not stay in the page."""
    _copy(page, "hw_token_1234", secure=False, answer="throw")

    assert page.evaluate("() => document.querySelectorAll('textarea').length") == 0


@pytest.mark.parametrize("secure", [True, False], ids=["secure", "not secure"])
def test_every_value_reaches_the_clipboard_as_it_is(page: Page, secure: bool) -> None:
    """A token or a source text may hold anything that ends a JavaScript string or a script."""
    values = [
        "with 'single' quotes",
        'with "double" quotes',
        "with\nnewline",
        "with </script> tag",
        "with \\ backslash",
        "with `backtick` and ${template}",
        "",
    ]

    for value in values:
        result, copied, _left = _copy(page, value, secure=secure)
        assert result is True, value
        assert [text for _way, text in copied] == [value]


def test_a_value_that_ends_the_string_runs_nothing(page: Page) -> None:
    value = '"; window.ran = true; //'
    result, copied, _left = _copy(page, value, secure=False)

    assert (result, [text for _way, text in copied]) == (True, [value])
    assert page.evaluate("() => window.ran") is None
