"""A graph's and a node's own node theme follow a reload of their class on an open canvas (#723).

A real graph editor (``tests/graph_editor/real_editor.py``) draws a graph of two nodes. The themes
are a library of the test's own, scanned into the session's theme registry from a folder under
``tmp_path`` and reloaded as the file watcher reports a save (``tests/studio/test_theme_reload.py``,
``_save``). The graph and the first node choose a theme of their own, as the Appearance fields
write it. The browser is outside the process (CS-V3), so a test reads the style of the canvas and
of each card's slot, and records each element the page queues to send the browser, with the thread
that queued it: the client's outbox.

The expected values come from:

- the theme classes the test writes: a token's value is the one its class sets;
- #723 and ``docs/architecture/hot-reload/hot-reload-arch.md``: a reloaded class of a graph's or a
  node's own node theme is applied at once on every open canvas, and a reload of any other theme
  changes nothing there;
- ``.insights/project_widget_written_from_worker_thread.md``: NiceGUI's outbox is changed only
  from the event loop's thread, and the file watcher delivers a reload on a thread of its own.
"""

from __future__ import annotations

import asyncio
import sys
import textwrap
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.library.identity import LibraryIdentity
from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor, open_graph_tabs
from tests.studio.test_theme_reload import _INIT, ThemeLibrary, _node, _save
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_BG = "--hw-node-bg"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def themes(studio, tmp_path) -> Iterator[ThemeLibrary]:
    """Node themes ``GraphOwn``, ``CardOwn`` and ``Unrelated``, none of them the studio's node theme.

    Taken out of the registry again after the test.
    """
    from haywire.ui.themes.registry import ThemeRegistry

    package = f"haybale_ownthemetest_{uuid.uuid4().hex[:12]}"
    package_dir = tmp_path / package
    folder = package_dir / "themes"
    folder.mkdir(parents=True)
    (package_dir / "__init__.py").write_text(_INIT.format(name=package, folder=str(package_dir)))
    (folder / "__init__.py").write_text("")
    for stem, source in {
        "graph_own": _node("GraphOwn", "#a1a1a1"),
        "card_own": _node("CardOwn", "#b2b2b2"),
        "unrelated": _node("Unrelated", "#c3c3c3"),
    }.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    sys.path.insert(0, str(tmp_path))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(package_dir), module_name=package
    )
    registry = studio.library_service.injector.get(ThemeRegistry)
    registry.add_folder(str(folder), identity)
    try:
        yield ThemeLibrary(registry=registry, identity=identity, folder=folder)
    finally:
        registry.remove_folder(str(folder), identity)
        # A copy first: another thread may import while this loops (#733).
        for name in [m for m in list(sys.modules) if m == package or m.startswith(package + ".")]:
            del sys.modules[name]
        sys.path.remove(str(tmp_path))


def _slot(user: Any, node_id: str) -> Any:
    """The element the node's card is drawn in on the canvas on screen, which carries its own theme."""
    card = next(
        (el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == node_id), None
    )
    if card is None:
        return None
    return next((el for el in card.descendants() if "ui-node-slot" in el.classes), None)


async def _themed(user: Any, studio: Any, themes: ThemeLibrary) -> OpenGraph:
    """An editor on two nodes, the graph on ``GraphOwn`` and the first node on ``CardOwn``."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD])
    graph = opened.entry.graph
    graph.force_validation()  # the studio's tick has run since the graph was made
    first, second = opened.nodes
    assert await eventually(lambda: _slot(user, first) is not None and _slot(user, second) is not None)
    graph.props.node_theme = themes.key("GraphOwn")
    graph.get_node_wrapper(first).node.props.node_theme = themes.key("CardOwn")
    assert canvas_of(user).style.get(_BG) == "#a1a1a1", "the canvas carries the graph's theme"
    assert _slot(user, first).style.get(_BG) == "#b2b2b2", "the first card carries its own theme"
    return opened


def _record_updates(user: Any) -> list[tuple[int, int]]:
    """Record from now on each element the page queues to send the browser: ``(element id, thread)``."""
    outbox = user.client.outbox
    updates: list[tuple[int, int]] = []
    enqueue = outbox.enqueue_update

    def enqueue_update(element: Any) -> None:
        updates.append((element.id, threading.get_ident()))
        enqueue(element)

    outbox.enqueue_update = enqueue_update  # recorded on this page's outbox only
    return updates


def _sent(updates: list[tuple[int, int]], element: Any) -> bool:
    return any(el == element.id for el, _thread in updates)


async def test_a_reload_of_the_graphs_theme_class_rewrites_its_canvas(studio_user, studio, themes):
    await _themed(studio_user, studio, themes)

    _save(themes, "graph_own", _node("GraphOwn", "#d4d4d4"))

    assert await eventually(lambda: canvas_of(studio_user).style.get(_BG) == "#d4d4d4")


async def test_a_reload_of_a_nodes_theme_class_rewrites_that_card_and_no_other(studio_user, studio, themes):
    opened = await _themed(studio_user, studio, themes)
    first, second = opened.nodes
    updates = _record_updates(studio_user)

    _save(themes, "card_own", _node("CardOwn", "#e5e5e5"))

    assert await eventually(lambda: _slot(studio_user, first).style.get(_BG) == "#e5e5e5")
    assert not _sent(updates, _slot(studio_user, second)), "the second card, on no theme of its own"
    assert canvas_of(studio_user).style.get(_BG) == "#a1a1a1", "the graph's theme"


async def test_a_reload_of_an_unrelated_theme_changes_nothing_on_the_canvas(studio_user, studio, themes):
    opened = await _themed(studio_user, studio, themes)
    updates = _record_updates(studio_user)

    _save(themes, "unrelated", _node("Unrelated", "#f6f6f6"))

    assert themes.registry.get_node_theme(themes.key("Unrelated")).to_css_vars()[_BG] == "#f6f6f6"
    # Before a negative assertion: give a write the canvas queued on the loop a turn to run.
    await asyncio.sleep(0.05)
    drawn = [canvas_of(studio_user), *(_slot(studio_user, node) for node in opened.nodes)]
    assert [el for el in drawn if _sent(updates, el)] == []


async def test_a_reload_delivered_off_the_loop_is_written_on_the_loops_thread(studio_user, studio, themes):
    """The file watcher delivers a reload on its own thread; NiceGUI's outbox is not safe to change there."""
    opened = await _themed(studio_user, studio, themes)
    first = opened.nodes[0]
    updates = _record_updates(studio_user)

    await asyncio.to_thread(_save, themes, "graph_own", _node("GraphOwn", "#d4d4d4"))
    await asyncio.to_thread(_save, themes, "card_own", _node("CardOwn", "#e5e5e5"))

    assert await eventually(lambda: canvas_of(studio_user).style.get(_BG) == "#d4d4d4")
    assert await eventually(lambda: _slot(studio_user, first).style.get(_BG) == "#e5e5e5")
    written = [
        thread for el, thread in updates if el in (canvas_of(studio_user).id, _slot(studio_user, first).id)
    ]
    assert written, "the canvas and the card were written"
    assert set(written) == {threading.get_ident()}


async def test_a_closed_tabs_canvas_does_nothing_on_a_reload(studio_user, studio, themes):
    """A closed tab's canvas is cleaned up; the theme registry outlives it."""
    tabs = await open_graph_tabs(studio_user, studio, [[]])
    (opened,) = tabs.graphs
    canvas = canvas_of(studio_user)
    opened.entry.graph.props.node_theme = themes.key("GraphOwn")
    assert canvas.style.get(_BG) == "#a1a1a1"
    tabs.close(studio_user, opened)
    assert await eventually(lambda: not tabs.is_open(studio_user, opened))
    updates = _record_updates(studio_user)

    _save(themes, "graph_own", _node("GraphOwn", "#d4d4d4"))

    # Before a negative assertion: give a write the canvas queued on the loop a turn to run.
    await asyncio.sleep(0.05)
    assert not _sent(updates, canvas)
    assert canvas.style.get(_BG) == "#a1a1a1"
