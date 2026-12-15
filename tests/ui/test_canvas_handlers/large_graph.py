"""A large graph opened in a real graph editor, as a click on its tab opens it: in chunks, behind an overlay.

A graph of at least ``CHUNKED_LOAD_THRESHOLD`` nodes mounts its cards in the background, a node at a
time, behind a blocking load overlay; its edges go to the browser in one batch once the last card
is mounted, and the overlay waits until the browser confirms it drew them. Tests drive that load
on a real editor (``tests/graph_editor/real_editor.py``) and read what a user sees (the overlay,
its progress bar, the cards) and what the server sent the browser.

The browser is the one thing outside the process: :class:`LargeLoad` answers the server's
"have you drawn the edges?" as the canvas would, recording each question.

    load = await open_large_graph(studio_user, studio)
    load.click_its_tab()
    await load.finished()
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from nicegui import ui
from nicegui.testing import User

from haybale_graph_editor.editors.graph_editor import CHUNKED_LOAD_THRESHOLD
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import (
    BrowserLog,
    GraphTabs,
    OpenGraph,
    canvases_of,
    open_graph_tabs,
    record_browser,
)
from tests.ui.user_wait import eventually

ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result
PRINT = "haybale-testing:node:PrintProbeNode"  # no data ports

#: The question the server asks the canvas once the edge batch is out: how many edges it accounted for.
_EDGES_DRAWN = re.compile(r"(?s).*const want = (\d+);")


@dataclass
class Ask:
    """One "have you drawn the edges?" the server asked the browser."""

    edges: int  # how many edges the server waits for
    overlay_open: bool  # whether the overlay was up when the question reached the browser
    batches_before: int  # how many edge batches the browser had been sent by then
    script: str  # the question as the browser receives it


@dataclass
class Sent:
    """One method the server ran in the browser, with how many cards the large graph's canvas held then."""

    method: str
    event_type: str | None  # a sync event's type, for ``handleSyncEvent``
    cards: int


@dataclass
class LargeLoad:
    """A large graph in a tab not yet shown, ready to be loaded by a click on its tab."""

    user: User
    tabs: GraphTabs
    opened: OpenGraph  # the large graph; its editor exists once its tab is clicked
    log: BrowserLog
    asks: list[Ask] = field(default_factory=list)
    sent: list[Sent] = field(default_factory=list)  # from the click on, in order
    opened_overlay: Popup | None = None  # set by the click

    def click_its_tab(self) -> None:
        """Show the large graph: the slot draws its editor, which starts the load and opens the overlay."""
        before = set(self._popups())
        self.tabs.focus(self.user, self.opened)
        new = [p for p in self._popups() if p not in before and _progress_of(p) is not None]
        self.opened_overlay = new[0] if new else None

    @property
    def overlay(self) -> Popup:
        """The load overlay the click opened."""
        assert self.opened_overlay is not None, "the click opened a load overlay"
        return self.opened_overlay

    @property
    def bar(self) -> Any:
        """The overlay's progress bar (``ui.linear_progress``)."""
        return _progress_of(self.overlay)

    async def finished(self) -> None:
        """Wait until the load has handed the canvas back: the overlay is down."""
        assert await eventually(lambda: not self.overlay.is_open, timeout_s=15.0), "the overlay came down"

    def cards(self) -> list[str]:
        """The node id of each card on the large graph's canvas, in DOM order; none without a canvas."""
        canvases = canvases_of(self.user, self.opened)
        if not canvases:
            return []
        (canvas,) = canvases
        return [
            el.props["data-node-id"] for el in canvas.default_slot.children if "data-node-id" in el.props
        ]

    def edge_batches(self) -> list[list[str]]:
        """The edge ids of each batch of edges the server sent the browser, in order."""
        return [[edge["edge_id"] for edge in batch["edges"]] for batch in self.log.of_type("syncAllEdges")]

    def _popups(self) -> list[Popup]:
        assert self.user.client is not None
        return [el for el in self.user.client.elements.values() if isinstance(el, Popup)]


def _progress_of(popup: Popup) -> Any:
    return next((el for el in popup.descendants() if isinstance(el, ui.linear_progress)), None)


async def open_large_graph(
    user: User,
    studio: Any,
    *,
    key: str = ADD,
    count: int = CHUNKED_LOAD_THRESHOLD,
    chained: bool = True,
    prepare: Callable[[OpenGraph], None] | None = None,
) -> LargeLoad:
    """Open a small graph's tab, with a large one of ``count`` ``key`` nodes in a tab beside it, not shown.

    With ``chained``, each node's ``result`` feeds the next node's ``value_a``; ``prepare`` then
    changes the large graph further. The large graph is left unvalidated, as a graph opened from
    its file is until the studio's next tick.
    """
    tabs = await open_graph_tabs(user, studio, [[PRINT], [key] * count])
    opened = tabs.graphs[1]
    if chained:
        for source, sink in zip(opened.nodes, opened.nodes[1:], strict=False):
            assert opened.entry.editor.create_edge(source, "result", sink, "value_a")
    if prepare is not None:
        prepare(opened)
    load = LargeLoad(user=user, tabs=tabs, opened=opened, log=record_browser(user))
    _count_cards_per_call(load)

    def answer(match: re.Match[str]) -> dict[str, Any]:
        edges = int(match.group(1))
        open_now = load.opened_overlay is not None and load.opened_overlay.is_open
        batches = len(load.edge_batches())
        ask = Ask(edges=edges, overlay_open=open_now, batches_before=batches, script=match.string)
        load.asks.append(ask)
        return {"drawn": edges, "parked": 0, "timedOut": False}

    user.javascript_rules[_EDGES_DRAWN] = answer
    return load


def _count_cards_per_call(load: LargeLoad) -> None:
    """Note in ``load.sent`` each method the server runs in the browser, where the call is made.

    Taken where ``record_browser`` takes it, the client's ``run_javascript``: at the call, before
    the message leaves, so the count is the cards the canvas held when the server decided to send.
    """
    client = load.user.client
    assert client is not None
    send = client.run_javascript
    count = len(load.log.calls)

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        nonlocal count
        result = send(code, timeout=timeout)
        for _element, method, args in load.log.calls[count:]:
            event_type = args[0].get("event_type") if method == "handleSyncEvent" and args else None
            load.sent.append(Sent(method=method, event_type=event_type, cards=len(load.cards())))
        count = len(load.log.calls)
        return result

    client.run_javascript = run_javascript  # type: ignore[method-assign]


def browser_answers(user: User, answer: Callable[[int], dict[str, Any]]) -> None:
    """Answer the edge-draw question with ``answer(edges waited for)`` instead of "all drawn"."""
    user.javascript_rules[_EDGES_DRAWN] = lambda match: answer(int(match.group(1)))


def when_the_bar_reaches(load: LargeLoad, share: float, action: Callable[[], None]) -> asyncio.Task[None]:
    """Run ``action`` once, between two node mounts, when the bar first shows at least ``share``.

    The load yields to the event loop after each node, so other work (the studio's validation
    tick, a message from the browser, the user closing the tab) runs between two mounts. Await
    the task returned: an assertion in ``action`` fails the test only through it.
    """

    async def watch() -> None:
        while load.bar.value < share:
            await asyncio.sleep(0)
        action()

    return asyncio.get_running_loop().create_task(watch())
