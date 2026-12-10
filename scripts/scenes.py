"""The documentation scenes: each one drives a running studio to a state and names what to capture.

A scene builds its model through the studio's Farmhand tools (the calls an agent makes) and sets
the view in the browser by ``data-testid`` alone, never by wording or coordinates
(``tests/README.md``, *Text in tests*). Names a scene supplies itself, such as the graph
``hello`` or the text it prints, are fine to wait on. ``scripts/generate_scenes.py`` starts the
studio, runs every scene in :data:`SCENES` once and writes ``docs/images/scenes/<name>.png``;
a page shows a scene by linking that file. The design: ``workbench/plans/2026-12-06-ui-by-script.md``.

A new scene is a function taking a :class:`Studio` and returning a :class:`Shot`, added to
:data:`SCENES` and linked from a page with alt text that says what the picture shows.

A shot can carry numbered :class:`Callout` marks, drawn in the page just before the capture:
the picture shows the numbers, the page's text says what each one is.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anyio.from_thread import BlockingPortal
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from playwright.sync_api import Browser, Page

from tests.ui.harness.nav import goto_ready, next_frames, wait_for_canvas_settled

#: The browser window every scene is captured in, in CSS pixels; device scale 2 doubles the PNG.
VIEWPORT = {"width": 1280, "height": 800}
DEVICE_SCALE = 2
#: Where the pointer rests before a capture: the status bar, which shows no tooltip.
POINTER_REST = (640, 799)

HAYSTACK_TAB = "slot-tab:haybale-haystack:editor:HaystackEditor"
LOG_TAB = "slot-tab:haybale-studio:editor:TerminalEditor"
GRAPH_EDITOR = "haybale-graph-editor:editor:GraphEditor"

#: The first graph of ``docs/use/first-graph.md``, as its steps leave it.
HELLO_PATH = "graphs/hello.haywire"
HELLO_TEXT = "Hello from my first graph"
#: How long a first drawing may take to send its node sizes.
SIZES_TIMEOUT_S = 10.0

#: A callout's radius and the least gap between it and its target's edge, in CSS pixels.
CALLOUT_RADIUS = 14
CALLOUT_MARGIN = 6
#: The callouts' layer: drawn by a scene only, above every overlay of the studio's ladder
#: (``docs/reference/design-guide.md``, *Z-Index Scale*) and below its tooltip tier.
_CALLOUT_CSS = (
    "position: fixed; display: flex; align-items: center; justify-content: center;"
    f" width: {2 * CALLOUT_RADIUS}px; height: {2 * CALLOUT_RADIUS}px; border-radius: 50%;"
    " background: var(--hw-accent); color: var(--hw-text-on-accent);"
    " box-shadow: 0 0 0 3px var(--hw-bg-page); font-weight: 700; font-size: 15px;"
    " line-height: 1; pointer-events: none; z-index: calc(var(--hw-z-menu-over-menu) + 1);"
)


class SceneError(RuntimeError):
    """A scene step failed: a Farmhand call was refused, or the studio logged an error."""


@dataclass(frozen=True)
class Callout:
    """A numbered mark on what ``target`` (a CSS selector, never by wording) selects.

    ``at`` places the mark in the target's box, as fractions of its width and height from
    its top-left corner; the mark always lies wholly inside the box. A shot numbers its
    callouts 1, 2, … in order.
    """

    target: str
    at: tuple[float, float] = (0.5, 0.5)


@dataclass(frozen=True)
class Shot:
    """What a scene captures: ``selector`` names one element, ``None`` the whole window.

    ``callouts`` are drawn over the page before the capture, numbered in order. ``after``
    runs once the picture is taken, such as stopping a graph the scene started.
    """

    page: Page
    selector: str | None = None
    after: Callable[[], object] | None = None
    callouts: tuple[Callout, ...] = ()


@dataclass(frozen=True)
class Scene:
    """A named scene; its picture is ``<name>.png`` under ``docs/images/scenes/``."""

    name: str
    run: Callable[[Studio], Shot]


class Studio:
    """A running scratch studio, reached through its Farmhand endpoint and a headless Chromium.

    Every call it makes is checked: a refused Farmhand call raises :class:`SceneError`. Each
    page it opens is a fresh browser context with the fixed capture settings.
    """

    def __init__(
        self, url: str, project: Path, portal: BlockingPortal, browser: Browser, stack: ExitStack
    ) -> None:
        self.url = url
        self.project = project
        self._portal = portal
        self._browser = browser
        self._stack = stack
        #: The page opened last, for a picture of where a failed scene stopped.
        self.last_page: Page | None = None
        streams = stack.enter_context(portal.wrap_async_context_manager(streamablehttp_client(f"{url}/mcp")))
        read, write, _ = streams
        self._session = stack.enter_context(portal.wrap_async_context_manager(ClientSession(read, write)))
        portal.call(self._session.initialize)

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        """Call a Farmhand tool and return its JSON result.

        Raises:
            SceneError: the studio refused the call.
        """
        result = self._portal.call(self._session.call_tool, tool, arguments)
        text = result.content[0].text if result.content and hasattr(result.content[0], "text") else "{}"
        if result.isError:
            raise SceneError(f"{tool} {json.dumps(arguments)} was refused: {text}")
        data = json.loads(text)
        return data if isinstance(data, dict) else {"result": data}

    def error_cursor(self) -> int:
        """Return the error ledger's current cursor, to read only what comes after it."""
        return int(self.call("haybale-studio_get_errors", limit=1).get("cursor", 0))

    def errors_since(self, cursor: int) -> list[dict[str, Any]]:
        """Return the error ledger's entries logged after ``cursor``."""
        return list(self.call("haybale-studio_get_errors", since_seq=cursor).get("errors", []))

    def graph_entry(self, binding_id: str) -> dict[str, Any]:
        """Return the Haystack's entry of an open graph (``unsaved``, ``is_executing``, ...).

        Raises:
            SceneError: no graph of that binding id is open.
        """
        for entry in self.call("haybale-haystack_list_graphs").get("open", []):
            if entry["binding_id"] == binding_id:
                return dict(entry)
        raise SceneError(f"no open graph {binding_id}")

    def close_all_graphs(self) -> None:
        """Close every open graph, so a scene's Haystack shows only what the scene opens."""
        for entry in self.call("haybale-haystack_list_graphs").get("open", []):
            self.call("haybale-haystack_close_graph", binding_id=entry["binding_id"])

    def open_page(self) -> Page:
        """Open the studio in a fresh browser context and return the page once the shell is synced."""
        context = self._browser.new_context(
            viewport=VIEWPORT,  # type: ignore[arg-type]  # ViewportSize is a TypedDict of these two keys
            device_scale_factor=DEVICE_SCALE,
            reduced_motion="reduce",
            locale="en-US",
            timezone_id="UTC",
        )
        self._stack.callback(context.close)
        page = context.new_page()
        self.last_page = page
        goto_ready(page, self.url)
        return page


def click(page: Page, test_id: str) -> None:
    """Click the element with ``data-testid`` ``test_id``."""
    page.get_by_test_id(test_id).click()


def select_tab(page: Page, test_id: str) -> None:
    """Show the editor of a slot's tab and wait until it is selected.

    Clicking the tab that is already selected folds its slot away, so the tab is clicked only
    when another one is selected. Which tab a slot selects first follows the order its editors
    were registered in, which differs between machines.
    """
    tab = page.get_by_test_id(test_id)
    if tab.get_attribute("aria-selected") != "true":
        tab.click()
    tab.and_(page.locator('[aria-selected="true"]')).wait_for()


def show_graph(page: Page, binding_id: str) -> None:
    """Open a graph that is in the Haystack in this page's edit slot and wait for its canvas to fit.

    A graph Farmhand opened shows in no browser session until a person opens it from the
    Haystack, so the scene does what the person does.
    """
    select_tab(page, HAYSTACK_TAB)
    click(page, f"haystack-entry:{binding_id}")
    tab = page.get_by_test_id(f"slot-tab:{GRAPH_EDITOR}::{binding_id}")
    tab.and_(page.locator('[aria-selected="true"]')).wait_for()
    page.locator('[data-hw-slot="edit"] [data-hw-fit-done]').first.wait_for()


def settle(page: Page) -> None:
    """Wait until the page holds still: canvas fitted, fonts loaded, pointer parked, two frames run."""
    wait_for_canvas_settled(page)
    page.evaluate("() => document.fonts.ready.then(() => true)")
    page.mouse.move(*POINTER_REST)
    next_frames(page, 2)


def callout_centre(box: tuple[float, float, float, float], at: tuple[float, float]) -> tuple[float, float]:
    """Return where a callout's centre goes in ``box`` (x, y, width, height, CSS pixels).

    The point ``at`` names is moved inward until the whole mark, margin included, lies in
    the box; along an axis too short for the mark, the mark sits in the middle.
    """
    inset = CALLOUT_RADIUS + CALLOUT_MARGIN

    def along(start: float, length: float, fraction: float) -> float:
        if length < 2 * inset:
            return start + length / 2
        return min(max(start + fraction * length, start + inset), start + length - inset)

    x, y, width, height = box
    return along(x, width, at[0]), along(y, height, at[1])


def draw_callouts(page: Page, callouts: tuple[Callout, ...]) -> None:
    """Draw ``callouts`` over the page, numbered 1, 2, … in order.

    Raises:
        SceneError: a callout's target is missing or not shown.
    """
    marks = []
    for number, callout in enumerate(callouts, start=1):
        box = page.locator(callout.target).first.bounding_box()
        if box is None or box["width"] == 0 or box["height"] == 0:
            raise SceneError(f"callout {number}: {callout.target!r} is not shown")
        x, y = callout_centre((box["x"], box["y"], box["width"], box["height"]), callout.at)
        marks.append({"number": number, "left": x - CALLOUT_RADIUS, "top": y - CALLOUT_RADIUS})
    page.evaluate(
        """([marks, css]) => {
            const layer = document.createElement("div");
            layer.dataset.hwCallouts = "";
            for (const mark of marks) {
                const el = document.createElement("div");
                el.style.cssText = css;
                el.style.left = mark.left + "px";
                el.style.top = mark.top + "px";
                el.textContent = String(mark.number);
                layer.appendChild(el);
            }
            document.body.appendChild(layer);
        }""",
        [marks, _CALLOUT_CSS],
    )
    next_frames(page, 2)


def hello_graph(studio: Studio) -> str:
    """Open the first graph of ``docs/use/first-graph.md``, building and saving it on first use.

    Returns:
        The graph's binding id (its absolute path, since it is saved).
    """
    if (studio.project / HELLO_PATH).exists():
        return str(studio.call("haybale-haystack_open_graph", path=HELLO_PATH)["binding_id"])
    binding = studio.call("haybale-haystack_create_graph")["binding_id"]

    def add(key: str) -> str:
        return str(
            studio.call("haybale-graph-editor_add_node", binding_id=binding, registry_key=key)["node_id"]
        )

    begin = add("haybale-core:node:BeginPlayEventNode")
    printer = add("haybale-core:node:PrintNode")
    text = add("haybale-core:node:TextNode")
    connect = "haybale-graph-editor_connect"
    studio.call(
        connect, binding_id=binding, source_node_id=begin, outlet="exec", sink_node_id=printer, inlet="exec"
    )
    studio.call(
        connect,
        binding_id=binding,
        source_node_id=text,
        outlet="value",
        sink_node_id=printer,
        inlet="message",
    )
    studio.call(
        "haybale-graph-editor_operate", binding_id=binding, node_id=text, port_id="value", value=HELLO_TEXT
    )
    studio.call("haybale-graph-editor_arrange", binding_id=binding)
    binding = str(
        studio.call("haybale-haystack_save_graph", binding_id=binding, save_as=HELLO_PATH)["binding_id"]
    )
    record_node_sizes(studio, binding)
    return binding


def record_node_sizes(studio: Studio, binding_id: str) -> None:
    """Show a saved graph once and save it again, so a later picture shows it saved.

    Until #418 is fixed, the first time a browser draws a node the studio stores the node's
    measured size in the graph, which marks the graph unsaved. Once the sizes are saved,
    drawing it again changes nothing.

    Raises:
        SceneError: the sizes did not arrive.
    """
    page = studio.open_page()
    show_graph(page, binding_id)
    settle(page)
    deadline = time.monotonic() + SIZES_TIMEOUT_S
    while not studio.graph_entry(binding_id)["unsaved"]:
        if time.monotonic() > deadline:
            raise SceneError(f"no node size of {binding_id} arrived within {SIZES_TIMEOUT_S} s")
        time.sleep(0.05)
    studio.call("haybale-haystack_save_graph", binding_id=binding_id)
    page.context.close()


def first_graph(studio: Studio) -> Shot:
    """The edit slot with the first graph: Begin Play Event and Text wired to Print."""
    studio.close_all_graphs()
    binding = hello_graph(studio)
    page = studio.open_page()
    show_graph(page, binding)
    return Shot(page, '[data-hw-slot="edit"]')


def first_graph_run(studio: Studio) -> Shot:
    """The Log while the first graph runs, showing the line Print wrote."""
    studio.close_all_graphs()
    binding = hello_graph(studio)
    page = studio.open_page()
    show_graph(page, binding)
    select_tab(page, LOG_TAB)
    studio.call("haybale-haystack_start_graph", binding_id=binding)
    log = page.locator('[data-hw-slot="info"]').get_by_text(HELLO_TEXT)
    log.filter(visible=True).first.wait_for()
    return Shot(
        page,
        '[data-hw-slot="info"]',
        after=lambda: studio.call("haybale-haystack_stop_graph", binding_id=binding),
    )


def studio_tour(studio: Studio) -> Shot:
    """The whole window with the first graph open, its slots numbered for ``docs/use/studio-tour.md``.

    1 the Haystack (ACTION), 2 the graph's canvas (EDIT), 3 Properties (CONTEXT), 4 Errors
    and Log (INFO). Each mark sits where its slot shows nothing it would cover.
    """
    studio.close_all_graphs()
    binding = hello_graph(studio)
    page = studio.open_page()
    show_graph(page, binding)
    return Shot(
        page,
        callouts=(
            Callout('[data-hw-slot="action"]', at=(0.55, 0.38)),
            Callout('[data-hw-slot="edit"] [data-hw-fit-done]', at=(0.08, 0.12)),
            Callout('[data-hw-slot="context"]', at=(0.5, 0.62)),
            Callout('[data-hw-slot="info"]', at=(0.5, 0.25)),
        ),
    )


#: Every scene, in the order the generator runs them.
SCENES: tuple[Scene, ...] = (
    Scene("first-graph", first_graph),
    Scene("first-graph-run", first_graph_run),
    Scene("studio-tour", studio_tour),
)
