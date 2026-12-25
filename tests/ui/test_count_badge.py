"""``hui.count_badge``: a count on a status colour, readable in every theme.

Drawn on a page under NiceGUI's user simulation; the test reads the badge's text, style and props.
The expected values come from the design guide, §8.14a: the fill is ``var(--hw-<tone>)`` and the
text ``var(--hw-bg-page)``, never a Quasar ``color=`` name; ``tone`` is one of ``danger``,
``warning``, ``info`` and ``success``.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from tests.ui.panel.on_form import draw_form

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A simulated user, who opens the page the element is drawn on."""
    async with user_simulation() as u:
        yield u


@pytest.mark.anyio
@pytest.mark.parametrize("tone", ["danger", "warning", "info", "success"])
async def test_a_badge_shows_its_count_on_the_tones_token_in_the_page_colour(user, tone):
    badges: list[ui.badge] = []
    await draw_form(user, lambda: badges.append(hui.count_badge(3, tone=tone)))
    (badge,) = badges

    assert badge.text == "3"
    assert badge.style["background"] == f"var(--hw-{tone})"
    assert badge.style["color"] == "var(--hw-bg-page)"
    assert "color" not in badge.props


def test_a_tone_not_in_the_list_is_refused():
    with pytest.raises(ValueError, match="purple"):
        hui.count_badge(1, tone="purple")
