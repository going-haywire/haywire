"""``hui.key_hint`` and ``hui.icon_action(command=...)``: a command's shortcut, shown where it is offered.

Drawn on a page under NiceGUI's user simulation; the test reads the text and classes of what was
drawn, and the stylesheet the shell serves.

The expected values come from the design guide: §8.8b (``Copy``'s suffix is ``⌘C`` / ``Ctrl+C``;
an icon action's tooltip gains ``(Ctrl+C)``, the non-macOS spelling on every platform) and the
popup chrome rules (§8.23: a shortcut is drawn in both spellings and the shell's CSS shows the
one for the platform); and from the docstrings of ``key_hint`` (nothing is drawn for a command
with no default keys) and ``icon_action``.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import ClassVar

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.signals import Copy, EditorCommand
from haywire.ui import elements as hui
from haywire.ui.app.shell import STATIC_CSS
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A simulated user, who opens the page the element is drawn on."""
    async with user_simulation() as u:
        yield u


@dataclass(frozen=True, kw_only=True)
class _Unbound(EditorCommand):
    """A command with no default keys."""

    command_id: ClassVar[str] = "test.unbound"
    label: ClassVar[str] = "Unbound"


def _with(box: ui.element, marker: str) -> list[ui.element]:
    return [el for el in box.descendants() if marker in el.classes]


async def test_a_key_hint_draws_both_platform_spellings(user):
    form = await draw_form(user, lambda: hui.key_hint(Copy))

    assert [getattr(el, "text", None) for el in _with(form.box, "hw-keys-mac")] == ["⌘C"]
    assert [getattr(el, "text", None) for el in _with(form.box, "hw-keys-other")] == ["Ctrl+C"]


async def test_a_key_hint_is_a_dim_monospace_suffix_at_the_right(user):
    """``ml-auto`` right-aligns it in the row it is drawn in."""
    form = await draw_form(user, lambda: hui.key_hint(Copy))
    spans = _with(form.box, "hw-keys-mac") + _with(form.box, "hw-keys-other")
    assert len(spans) == 2

    for span in spans:
        assert {"text-xs", "hw-text-dim", "ml-auto", "font-mono"} <= set(span.classes)


async def test_a_key_hint_of_a_command_with_no_keys_draws_nothing(user):
    form = await draw_form(user, lambda: hui.key_hint(_Unbound))

    assert list(form.box.descendants()) == []


async def test_an_icon_action_appends_the_shortcut_to_its_tooltip(user):
    buttons: list[ui.button] = []
    await draw_form(
        user, lambda: buttons.append(hui.icon_action(hui.icon.copy, tooltip="Copy", command=Copy))
    )
    (button,) = buttons

    tips = [
        el.text
        for el in user.client.elements.values()
        if isinstance(el, ui.tooltip) and el.props.get("target") == f"#{button.html_id}"
    ]
    assert tips == ["Copy (Ctrl+C)"]


def test_the_shell_shows_only_the_spelling_of_the_platform():
    assert (
        'html[data-hw-platform="mac"] .hw-keys-other, html:not([data-hw-platform="mac"]) .hw-keys-mac'
        " { display: none; }"
    ) in STATIC_CSS
