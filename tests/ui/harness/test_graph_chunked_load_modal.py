"""The blocking load overlay must come down when the graph is drawn, not on a timeout.

``_await_client_drawn`` holds the overlay until the browser confirms the edges.
Getting its condition wrong does not fail loudly — it waits out its own 20 s
deadline and then releases, so the only symptom is an overlay that sits there
long after the graph is visible behind it. Two ways that happened:

* counting drawn paths against the graph's edge total, which a culled node makes
  unreachable (#553): the canvas parks an edge whose card is culled and draws it
  once the card is back on screen, so the wait must count parked edges too;
* waiting for an edge batch to arrive after the wait began, when the batch had
  already gone out — the validation scheduler is a daemon timer, so it emits the
  edges DURING the node loop, and the loop's own pass then emits nothing.

The first needs a canvas that culls cards while the edges arrive:
``/graph-chunked-load-parked`` arms culling as its last card mounts, with half the
chain far off screen. ``/graph-chunked-load`` culls nothing.

A wall-clock assertion, which this file otherwise avoids, because the failure IS
a duration: both bugs draw the right graph, just minutes of overlay later.
"""

from __future__ import annotations

import time

import pytest
from playwright.sync_api import Page

from haybale_graph_editor.editors.graph_editor import CHUNKED_LOAD_THRESHOLD
from tests.ui.harness.nav import goto_ready, wait_until

_PATH = "/graph-chunked-load"
_PARKED_PATH = "/graph-chunked-load-parked"

pytestmark = pytest.mark.ui

#: The overlay's own deadline (``_await_client_drawn``). Its clock starts after the
#: navigation this test times from, so an overlay gone in less than this was released
#: by its condition and never by the deadline, however loaded the machine.
_OVERLAY_DEADLINE_S = 20.0

#: The overlay's progress bar: no other element on these pages draws one.
_OVERLAY = ".q-linear-progress"

#: Enough nodes to make a real chunked load out of.
_NODES = 80

#: The smallest graph the editor loads in chunks.
_PARKED_NODES = CHUNKED_LOAD_THRESHOLD

_PARKED_CANVAS = '.graph-canvas[data-testid="parked-canvas"]'


def test_the_canvas_is_handed_back_promptly(page: Page, harness):
    """Timed from the navigation, not from the overlay appearing.

    Deliberately does not wait for the overlay to show first: on a warm server
    this fixture can load faster than Playwright can catch it, and an overlay
    too quick to see is the passing case, not a failure. What is being measured
    is the time to a usable canvas, which is what both bugs blew out.
    """
    started = time.monotonic()
    page.goto(f"{harness}{_PATH}?nodes={_NODES}")
    page.wait_for_selector(_OVERLAY, state="detached", timeout=25_000)
    elapsed = time.monotonic() - started

    assert elapsed < _OVERLAY_DEADLINE_S, (
        f"the load overlay stayed up {elapsed:.1f}s — it is waiting out its deadline, "
        "not waiting for the edges"
    )


def test_the_edges_are_on_screen_when_it_releases(page: Page, harness):
    """The overlay exists to hide a half-drawn canvas; releasing early defeats it."""
    goto_ready(page, f"{harness}{_PATH}?nodes={_NODES}")
    page.wait_for_selector(_OVERLAY, state="detached", timeout=25_000)

    drawn = page.evaluate(
        """() => document.querySelectorAll(
            '.graph-canvas[data-testid="chunked-canvas"] .connection-svg path[data-edge-id]'
        ).length / 2"""
    )

    assert drawn == _NODES - 1


def _open_parked(page: Page, harness) -> float:
    """Open the parked fixture and wait for its overlay to come down; return the seconds since navigation.

    Waits for the canvas to have taken the edge batch as well as for the overlay to be gone:
    before the page has mounted, there is no overlay yet either.
    """
    started = time.monotonic()
    page.goto(f"{harness}{_PARKED_PATH}?nodes={_PARKED_NODES}")
    page.wait_for_function(
        """([overlay, canvas]) => !document.querySelector(overlay)
            && !!document.querySelector(canvas)?.dataset.hwEdgeBatch""",
        arg=[_OVERLAY, _PARKED_CANVAS],
        timeout=25_000,
    )
    return time.monotonic() - started


def _edge_counts(page: Page) -> dict[str, int]:
    """The edges the canvas has drawn and those it parked, as it publishes them for the load's wait."""
    return page.evaluate(
        """(canvas) => {
            const root = document.querySelector(canvas);
            return {drawn: Number(root.dataset.hwEdgeDrawn), parked: Number(root.dataset.hwEdgeParked)};
        }""",
        _PARKED_CANVAS,
    )


def _edges_on_screen(page: Page) -> int:
    """How many edges have a path on the parked fixture's canvas."""
    return page.evaluate(
        """(canvas) => new Set([...document.querySelectorAll(canvas + ' .connection-svg path[data-edge-id]')]
            .map((path) => path.dataset.edgeId)).size""",
        _PARKED_CANVAS,
    )


def test_the_overlay_comes_down_while_edges_wait_for_their_nodes(page: Page, harness):
    """A wait counting only drawn edges never ends while one is parked: the overlay sits out its deadline."""
    elapsed = _open_parked(page, harness)

    counts = _edge_counts(page)
    assert counts["parked"] > 0, f"the fixture parks the edges to its culled cards: {counts}"
    assert counts["drawn"] + counts["parked"] == _PARKED_NODES - 1, counts
    assert elapsed < _OVERLAY_DEADLINE_S, (
        f"the load overlay stayed up {elapsed:.1f}s with {counts['parked']} edges parked: "
        "the wait is not counting parked edges"
    )


def test_parked_edges_are_drawn_once_their_nodes_are_on_screen(page: Page, harness):
    """The overlay comes down with edges parked; they draw once a fit of the view brings their cards back."""
    _open_parked(page, harness)
    assert _edge_counts(page)["parked"] > 0, "the fixture parks the edges to its culled cards"

    page.evaluate(
        """(canvas) => document.querySelector(canvas).closest('.zoom-pan-container')
            ._zoomPanControls.fitToContent()""",
        _PARKED_CANVAS,
    )
    assert wait_until(page, lambda: _edges_on_screen(page) == _PARKED_NODES - 1, timeout=10_000), (
        f"{_edges_on_screen(page)} edges on screen, not {_PARKED_NODES - 1}"
    )
