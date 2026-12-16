"""A large graph loads in chunks: a card at a time, the edges in one batch once the cards exist.

Opening a large graph mounts its cards in the background, yielding to the event loop after each,
so the server keeps serving every other session while the graph fills in. Its edges go to the
browser in one batch after the last card, and the load waits until the browser confirms it drew
them. A real graph editor loads a graph of ``CHUNKED_LOAD_THRESHOLD`` adders, each feeding the next,
when its tab is clicked (``large_graph.py``); the test reads the cards, the overlay's bar, and what
the server sent the browser.

What the overlay looks like and when it comes down is ``test_graph_load_modal.py``'s and
``test_chunked_sync_modal_teardown.py``'s. That the browser's side of the edge-draw wait ends once
the edges are drawn, not on its deadline, is the browser test
``tests/ui/harness/test_graph_chunked_load_modal.py``'s.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from haywire.ui.components.graph.event_definitions import CanvasMountedEvent
from tests.graph_editor.real_editor import browser_sends, canvas_of
from tests.graph_editor.test_graph_editor_views import _browser_reports_viewport, _zoom_moves
from tests.ui.test_canvas_handlers.large_graph import (
    PRINT,
    LargeLoad,
    browser_answers,
    open_large_graph,
    when_the_bar_reaches,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_VISUAL_LAYER_LOGGER = "haybale_graph_editor.editors.graph_canvas.handlers.visual_layer"


def _edge_ids(load: LargeLoad) -> set[str]:
    return set(load.opened.entry.graph.edge_wrappers)


def _validate(load: LargeLoad) -> Any:
    """The studio's validation tick, which the canvas follows: a file's graph is validated as it loads."""
    return load.opened.entry.graph.force_validation


def _canvas_mounted(load: LargeLoad) -> Any:
    """The browser's canvas component mounting again, as a re-keyed tab panel makes it."""
    return lambda: browser_sends(load.user, CanvasMountedEvent(), load.opened)


@pytest.mark.parametrize("mid_load", [None, _validate], ids=["undisturbed", "validated mid-load"])
async def test_every_node_gets_one_card(studio_user, studio, mid_load):
    """A validation mid-load mounts the cards not mounted yet; the load must not mount them again."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    if mid_load is not None:
        tick = when_the_bar_reaches(load, 0.3, mid_load(load))

    await load.finished()

    if mid_load is not None:
        await tick  # the validation ran during the load, and raised nothing
    assert sorted(load.cards()) == sorted(load.opened.nodes)


async def test_other_work_runs_between_two_card_mounts(studio_user, studio):
    """The load yields after each card, so another task sees the bar at every step.

    A load that mounted every card before its first await would block every other session for
    the whole graph; it would show this task the bar at its start and its end only.
    """
    load = await open_large_graph(studio_user, studio)
    seen: list[float] = []

    async def other_work() -> None:
        while load.overlay.is_open:
            seen.append(load.bar.value)
            await asyncio.sleep(0)

    load.click_its_tab()
    other = asyncio.get_running_loop().create_task(other_work())
    await load.finished()
    await other

    count = len(load.opened.nodes)  # the other task first runs once the first card is mounted
    assert sorted(set(seen)) == [mounted / count for mounted in range(1, count + 1)]


@pytest.mark.parametrize(
    "mid_load", [None, _validate, _canvas_mounted], ids=["undisturbed", "validated", "canvas re-mounted"]
)
async def test_the_edges_go_to_the_browser_once_in_one_batch(studio_user, studio, mid_load):
    """Sent mid-load, an edge would reach a canvas whose pins do not exist yet.

    The studio's validation and a re-mounted canvas both send edges outside a load; during one,
    the load's own batch is the only one.
    """
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    disturbed = when_the_bar_reaches(load, 0.3, mid_load(load)) if mid_load is not None else None

    await load.finished()

    if disturbed is not None:
        await disturbed
    (batch,) = load.edge_batches()
    assert sorted(batch) == sorted(_edge_ids(load))
    (sent,) = [sent for sent in load.sent if sent.event_type == "syncAllEdges"]
    assert sent.cards == len(load.opened.nodes), "the batch left once every card was on the canvas"


@pytest.mark.parametrize("change", ["added", "removed"])
async def test_an_edge_changed_mid_load_is_sent_as_it_is_when_the_cards_are_done(
    studio_user, studio, change
):
    """The batch holds the edges the graph has after the last card, and the load waits for exactly those."""
    load = await open_large_graph(studio_user, studio)
    graph, editor = load.opened.entry.graph, load.opened.entry.editor
    first, second = load.opened.nodes[:2]

    def edit() -> None:
        if change == "added":
            assert editor.create_edge(first, "result", second, "value_b")
        else:
            gone = next(e.edge_id for e in graph.edge_wrappers.values() if e.sink_node_id == second)
            assert editor.remove_elements([], [gone])

    load.click_its_tab()
    edited = when_the_bar_reaches(load, 0.3, edit)
    await load.finished()

    await edited
    (batch,) = load.edge_batches()
    assert sorted(batch) == sorted(_edge_ids(load))
    (ask,) = load.asks
    assert ask.edges == len(batch)


async def test_the_load_waits_for_the_browser_to_draw_the_edges(studio_user, studio):
    """The batch leaves as a message; the overlay stays up until the browser has drawn what it holds."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()

    await load.finished()

    (ask,) = load.asks
    assert ask.edges == len(_edge_ids(load))
    assert ask.batches_before == 1, "the browser is asked after the batch went out"
    assert ask.overlay_open, "the overlay is still up when the browser is asked"


async def test_the_edge_draw_question_is_about_the_canvas_being_loaded(studio_user, studio):
    """The browser counts the edges of the canvas the question's selector finds.

    The page holds two canvases, one per tab. The question names the loaded one by its selector:
    the canvas element's own id never reaches the DOM, and a question that finds no canvas is
    answered at once, releasing the overlay before the edges are drawn.
    """
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()

    await load.finished()

    (ask,) = load.asks
    assert canvas_of(studio_user, load.opened).dom_selector in ask.script


async def test_a_graph_without_edges_asks_the_browser_nothing(studio_user, studio):
    load = await open_large_graph(studio_user, studio, key=PRINT, chained=False)
    load.click_its_tab()

    await load.finished()

    assert load.asks == []
    assert load.edge_batches() == []


async def test_the_view_is_fitted_after_the_last_card_and_before_the_edges(studio_user, studio):
    """The viewport is placed over cards that exist, and the edges draw into it."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()

    await load.finished()

    order = [sent.event_type or sent.method for sent in load.sent]
    (fit,) = [sent for sent in load.sent if sent.method == "fitToContent"]
    assert fit.cards == len(load.opened.nodes)
    assert order.index("fitToContent") < order.index("syncAllEdges")


async def test_a_large_graph_fits_first_to_where_its_nodes_were_saved(studio_user, studio):
    """Its cards arrive in chunks; fitting their saved positions first lands each card in view.

    The nodes sit in a row from (10, 10), 200 apart; the box holds the last node's whole card.
    """
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    canvas = canvas_of(studio_user, load.opened)

    _browser_reports_viewport(studio_user, canvas, 1.0, 0.0, 0.0)  # the canvas has mounted

    (rect,) = [args for method, args in _zoom_moves(load.log, canvas) if method == "fitToRect"]
    last = load.opened.entry.graph.get_node_wrapper(load.opened.nodes[-1]).node.props.get_position()
    assert rect[:2] == [10.0, 10.0]
    assert rect[2] > last[0]
    assert rect[3] > last[1]


async def test_a_canvas_mounted_again_gets_every_edge_again_and_keeps_its_cards(studio_user, studio):
    """A re-keyed tab panel rebuilds the canvas component: the cards (server-side) stay, the edges not."""
    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    await load.finished()
    (canvas,) = [canvas_of(studio_user, load.opened)]
    cards_before = list(canvas.default_slot.children)

    browser_sends(studio_user, CanvasMountedEvent(), load.opened)

    first, again = load.edge_batches()
    assert sorted(again) == sorted(first) == sorted(_edge_ids(load))
    assert list(canvas.default_slot.children) == cards_before


async def test_a_canvas_without_edges_mounted_again_is_sent_nothing(studio_user, studio):
    load = await open_large_graph(studio_user, studio, key=PRINT, chained=False)
    load.click_its_tab()
    await load.finished()
    sent = len(load.sent)

    browser_sends(studio_user, CanvasMountedEvent(), load.opened)

    assert [s.event_type for s in load.sent[sent:] if s.event_type == "syncAllEdges"] == []


async def test_a_browser_out_of_time_drawing_the_edges_is_logged_and_hands_the_canvas_back(
    studio_user, studio, caplog
):
    """The browser stops waiting after its own deadline; the load reports it and finishes."""
    load = await open_large_graph(studio_user, studio)
    browser_answers(studio_user, lambda edges: {"drawn": 0, "parked": 0, "timedOut": True})
    load.click_its_tab()

    with caplog.at_level(logging.WARNING, logger=_VISUAL_LAYER_LOGGER):
        await load.finished()

    assert [r for r in caplog.records if r.name == _VISUAL_LAYER_LOGGER and r.levelno == logging.WARNING]
