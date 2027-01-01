"""``hui.count_badge``: a count on a status colour, readable in every theme.

Drawn on a page under NiceGUI's user simulation; the test reads the badge's text, style and props.
The expected values come from the design guide, §8.14a: the fill is ``var(--hw-<tone>)`` and the
text ``var(--hw-bg-page)``, never a Quasar ``color=`` name; ``tone`` is one of ``danger``,
``warning``, ``info`` and ``success``; ``floating=True`` pins it to its parent's top-right corner,
which is Quasar's ``floating`` badge.
"""

from __future__ import annotations

import pytest
from nicegui import ui

from haywire.ui import elements as hui
from tests.ui.panel.on_form import draw_form

pytestmark = pytest.mark.unit


async def _badge(user, **kwargs) -> ui.badge:
    badges: list[ui.badge] = []
    await draw_form(user, lambda: badges.append(hui.count_badge(3, **kwargs)))
    (badge,) = badges
    return badge


@pytest.mark.anyio
@pytest.mark.parametrize("tone", ["danger", "warning", "info", "success"])
async def test_a_badge_shows_its_count_on_the_tones_token_in_the_page_colour(user, tone):
    badge = await _badge(user, tone=tone)

    assert badge.text == "3"
    assert badge.style["background"] == f"var(--hw-{tone})"
    assert badge.style["color"] == "var(--hw-bg-page)"
    assert "color" not in badge.props
    assert "floating" not in badge.props


@pytest.mark.anyio
async def test_a_floating_badge_is_pinned_to_its_parents_corner(user):
    badge = await _badge(user, tone="danger", floating=True)

    assert badge.props["floating"] is True


def test_a_tone_not_in_the_list_is_refused():
    with pytest.raises(ValueError, match="purple"):
        hui.count_badge(1, tone="purple")
