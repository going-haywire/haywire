"""A copy button tells the user whether the copy worked, rather than failing silently.

A ``hui.code_snippet`` is drawn on a page under NiceGUI's user simulation, and the user clicks
its copy button. The browser is the edge: it answers the clipboard script through the user's
``javascript_rules`` (``True`` copied, ``False`` refused, or no answer, which times the call out),
and the notification it is sent is read from the client's outbox, its ``type`` included, since a
test may not tell success from failure by the wording (CS-V6). What the script does in the
browser is ``test_clipboard_script_browser.py``'s.

The expected values come from the docstrings of ``perform_copy`` (the outcome is always reported)
and ``clipboard_script`` (the result is a boolean to report, never an assumption of success), and
from ``.insights/feedback_clipboard_secure_context.md``: a refused copy must not pass silently.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from tests.ui.panel.on_form import draw_form
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

_VALUE = "hw_token_1234"


async def _click_copy(user: User, answer: Any) -> list[dict]:
    """Click the copy button of a snippet of ``_VALUE``; return the notifications the browser is sent.

    ``answer`` is what the browser answers the clipboard script with; ``None`` means no answer.
    """
    if answer is not None:
        # The script carries the value it copies, JSON-encoded.
        user.javascript_rules[re.compile(f"(?s).*{re.escape(json.dumps(_VALUE))}")] = lambda _match: answer
    await draw_form(user, lambda: hui.code_snippet(_VALUE))
    assert user.client is not None
    outbox = user.client.outbox
    sent: list[dict] = []
    enqueue = outbox.enqueue_message

    def record(message_type, data, target_id) -> None:
        if message_type == "notify":
            sent.append(data)
        enqueue(message_type, data, target_id)

    outbox.enqueue_message = record  # type: ignore[method-assign]

    user.find(kind=ui.button).click()

    assert await eventually(lambda: sent), "no notification was sent"
    return sent


async def test_a_copy_the_browser_made_is_reported_as_done(user: User) -> None:
    (note,) = await _click_copy(user, True)

    assert note["message"]
    assert note.get("type") != "negative"


async def test_a_copy_the_browser_refused_is_reported_as_failed(user: User) -> None:
    (note,) = await _click_copy(user, False)

    assert note["message"]
    assert note["type"] == "negative"


async def test_a_browser_that_never_answers_is_reported_as_failed(user: User) -> None:
    """The likeliest real-world failure: the call times out on a slow LAN link (1 s, NiceGUI's default)."""
    (note,) = await _click_copy(user, None)

    assert note["message"]
    assert note["type"] == "negative"
