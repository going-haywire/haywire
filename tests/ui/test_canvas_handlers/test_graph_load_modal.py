"""The overlay a large graph loads behind: up before the first card, out of the user's reach, counting.

While a large graph mounts, its canvas holds some cards and no edges, and the server's registries
are still being written; the overlay makes the canvas unreachable for that whole window. A real
graph editor loads a large graph when its tab is clicked (``large_graph.py``); the test reads the
overlay as the browser is told to draw it. When it comes down is
``test_chunked_sync_modal_teardown.py``'s.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from tests.ui.test_canvas_handlers.large_graph import PRINT, browser_answers, open_large_graph

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _press_escape(user: Any) -> None:
    """Press Escape, as the browser reports it to every keyboard listener on the page."""
    assert user.client is not None
    listeners = [el for el in user.client.elements.values() if isinstance(el, ui.keyboard)]
    key = {"key": "Escape", "code": "Escape", "location": 0, "repeat": False}
    modifiers = {"altKey": False, "ctrlKey": False, "metaKey": False, "shiftKey": False}
    for listener in listeners:
        UserInteraction(user, {listener}, None).trigger("key", {"action": "keydown", **key, **modifiers})


async def test_the_overlay_is_up_before_the_first_card_mounts(studio_user, studio):
    load = await open_large_graph(studio_user, studio)

    load.click_its_tab()

    assert load.overlay.is_open
    assert load.cards() == []


async def test_the_overlay_offers_the_user_no_way_out(studio_user, studio):
    """No close button, no click beside it, no Escape: each would hand the user a half-built canvas."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()

    _press_escape(studio_user)

    assert load.overlay.is_open
    assert load.overlay.props["closable"] is False
    assert load.overlay.props["backdrop-click-close"] is False


async def test_the_canvas_stays_visible_behind_the_overlay(studio_user, studio):
    """The cards fill in behind it, so it does not dim them; it still takes every click."""
    load = await open_large_graph(studio_user, studio)

    load.click_its_tab()

    assert load.overlay.props["backdrop-color"] == "transparent"


async def test_the_bar_counts_the_nodes_the_load_mounts(studio_user, studio):
    """A node added as the load starts is mounted too, and counted: the bar still ends at its last card."""
    load = await open_large_graph(studio_user, studio)
    seen: list[float] = []

    async def watch() -> None:
        while load.overlay.is_open:
            seen.append(load.bar.value)
            await asyncio.sleep(0)

    load.click_its_tab()
    assert load.opened.entry.editor.create_wrapper(PRINT, position=(10.0, 400.0)) is not None
    watching = asyncio.get_running_loop().create_task(watch())
    await load.finished()
    await watching

    count = len(load.opened.entry.graph.node_wrappers)
    assert count == len(load.cards())
    assert sorted(set(seen)) == [mounted / count for mounted in range(1, count + 1)]


async def test_while_the_browser_draws_the_edges_the_bar_shows_no_count(studio_user, studio):
    """The cards are all mounted; what is left is one message the browser draws, with no count to show."""
    load = await open_large_graph(studio_user, studio)
    counting: list[bool] = []

    def answer(edges: int) -> dict[str, Any]:
        counting.append("indeterminate" not in load.bar.props)
        return {"drawn": edges, "parked": 0, "timedOut": False}

    browser_answers(studio_user, answer)
    load.click_its_tab()
    await load.finished()

    assert counting == [False]


async def test_a_graph_without_edges_keeps_its_count_to_the_end(studio_user, studio):
    load = await open_large_graph(studio_user, studio, key=PRINT, chained=False)
    load.click_its_tab()
    bar = load.bar

    await load.finished()

    assert bar.value == 1.0
    assert "indeterminate" not in bar.props
