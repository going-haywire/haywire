"""The load overlay never outlives the load that opened it.

A large graph loads behind an overlay the user cannot dismiss (``test_graph_load_modal.py``), so
if it survived a load that ended early the user would be stranded before a locked canvas. A load
ends when the graph is drawn, or when its tab is closed mid-load, which stops it. A real graph
editor loads a large graph when its tab is clicked (``large_graph.py``); the test reads the overlay
and what the server sent the browser.

A load cannot end by raising: the loader catches every error itself and lets the load finish.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.ui.test_canvas_handlers.large_graph import LargeLoad, open_large_graph, when_the_bar_reaches
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _on_the_page(load: LargeLoad) -> bool:
    assert load.user.client is not None
    return load.overlay.id in load.user.client.elements


def _the_browser_cannot_close(load: LargeLoad) -> None:
    """From now on, telling the browser to close the overlay raises, as it does for a browser gone."""
    client = load.user.client
    assert client is not None
    send = client.run_javascript
    close = f'runMethod({load.overlay.id}, "close"'

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        if close in code:
            raise RuntimeError("the browser is gone")
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript  # type: ignore[method-assign]


async def _closed_mid_load(user: Any, studio: Any) -> LargeLoad:
    """Load a large graph and close its tab once a third of its cards are mounted."""
    load = await open_large_graph(user, studio)
    load.click_its_tab()
    closed = when_the_bar_reaches(load, 0.3, lambda: load.tabs.close(user, load.opened))
    assert await eventually(closed.done)
    closed.result()  # the close raised nothing
    assert await eventually(lambda: not load.tabs.is_open(user, load.opened)), "the tab closed"
    return load


async def test_the_overlay_leaves_the_page_once_the_graph_is_drawn(studio_user, studio):
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    assert load.overlay.is_open

    await load.finished()

    assert not _on_the_page(load), "the overlay is deleted, not only hidden"


async def test_the_overlay_leaves_the_page_when_the_browser_cannot_close_it(studio_user, studio):
    """A failed close still deletes the overlay, or the page keeps an overlay nobody can dismiss (#552)."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    _the_browser_cannot_close(load)

    await load.finished()

    assert not _on_the_page(load)


async def test_closing_the_tab_mid_load_takes_the_overlay_down(studio_user, studio):
    """The overlay sits on the page, not in the editor, so it outlives the tab unless the load closes it."""
    load = await _closed_mid_load(studio_user, studio)

    await load.finished()

    assert not _on_the_page(load)


async def test_a_load_stopped_by_closing_its_tab_fits_no_view_and_sends_no_edges(studio_user, studio):
    """Closing the tab stops the load: no view is fitted to half a graph, no edge sent to a gone canvas."""
    load = await _closed_mid_load(studio_user, studio)

    await load.finished()

    sent = [s.event_type or s.method for s in load.sent]
    assert "fitToContent" not in sent
    assert "syncAllEdges" not in sent
    assert load.asks == []
