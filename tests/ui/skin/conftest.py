"""Fixtures of the skin tests: a node's card drawn on a page as the canvas draws it (``on_card.py``).

``user`` and ``studio`` are the panel folder's (``tests/ui/panel/conftest.py``): a page under
NiceGUI's user simulation whose pages go with the test, and a real session for the tests that
open a graph editor. ``graph`` is a real graph over the session's libraries; ``cards`` draws its
nodes' cards through the studio's ``SkinFactory`` and a ``UINode``, each writing through an edit
route of the graph's level, and tears them down after the test.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any, cast

import pytest
from nicegui.testing import User

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.ui.skin.factory import SkinFactory
from haywire.ui.skin.registry import SkinRegistry
from haywire.ui.widget.registry import WidgetRegistry
from tests.conftest import edit_route
from tests.ui.panel.conftest import anyio_backend, studio, user  # noqa: F401
from tests.ui.skin.on_card import CardPage, SkinLibrary, drop_skin_libraries, write_skin_library


@pytest.fixture
def graph(own_ambient_di: Any, library_system: Any) -> Iterator[BaseGraph]:
    """A graph over the session's libraries, validated as each edit lands.

    The graph builds its nodes through the ambient factories, which ``own_ambient_di`` points at
    the session library system (``tests/README.md``, *Ambient DI in tests*).
    """
    made = BaseGraph(filestem="skin test", validation_scheduler=SyncScheduler())
    yield made
    made.cleanup()


@pytest.fixture
async def cards(user: User, library_system: Any) -> AsyncIterator[CardPage]:  # noqa: F811
    """Draw node cards on a page: ``await cards.draw(wrapper)``; every card is torn down after the test.

    A card writes through an edit route of its graph's level, at level mode ``edit``, as on a
    patch canvas the user may edit.
    """
    editors: dict[int, Editor] = {}

    def route_for(wrapper: Any) -> Any:
        graph = wrapper.graph
        editor = editors.setdefault(id(graph), Editor(graph, library_system.get_node_factory()))
        return edit_route(editor)

    page = CardPage(user=user, factory=library_system.injector.get(SkinFactory), route_for=route_for)
    yield page
    page.teardown()


# Lazily-captured persistent NiceGUI default client (see nicegui_slot_context).
_CLIENT: list = []


def _noop_page() -> None:  # registration target for a headless Client
    pass


@pytest.fixture
def nicegui_slot_context():
    """Keep a valid NiceGUI default slot active for the test body.

    The autouse ``_reset_nicegui_globals`` clears ``Slot.stacks`` after every
    test, so any ``ui.element`` built without an active slot raises "slot stack
    is empty" as soon as no earlier test in the run happens to have left one
    open. Materializing goes through ``Client(...)`` (which passes ``_client=``
    explicitly to its root ``Element``) rather than a bare ``ui.element(...)``,
    which would read ``context.client`` off whatever slot is already on the
    stack and so only work by accident of ordering.

    Mirrors the fixture of the same name in ``tests/ui/widget/conftest.py``;
    kept local because conftest fixtures do not cross sibling directories.
    """
    from nicegui import Client

    if _CLIENT and _CLIENT[0].id not in Client.instances:
        _CLIENT.clear()  # a test's ``discard_pages`` deleted it with the user simulation's pages
    if not _CLIENT:
        _CLIENT.append(Client(cast(Any, _noop_page), request=None))
    with _CLIENT[0]:
        yield


@pytest.fixture
def skin_library(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, library_system: Any
) -> Iterator[Callable[[dict[str, str]], SkinLibrary]]:
    """Write a library's skin modules under ``tmp_path`` and scan them into the studio's skin registry.

    ``skin_library({stem: SKIN_PRELUDE + source})``; see ``on_card.write_skin_library``. The
    library is removed from the registry after the test, as disabling it does, and its modules
    are forgotten.
    """
    registry = library_system.injector.get(SkinRegistry)
    written: list[SkinLibrary] = []

    def write(modules: dict[str, str]) -> SkinLibrary:
        written.append(write_skin_library(tmp_path, monkeypatch, modules, registry))
        return written[-1]

    yield write
    drop_skin_libraries(*written)


@pytest.fixture
def widget_library(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, library_system: Any
) -> Iterator[Callable[[dict[str, str]], SkinLibrary]]:
    """Write a library's widget modules under ``tmp_path`` and scan them into the studio's widget registry.

    ``widget_library({stem: WIDGET_PRELUDE + source})``, as ``skin_library`` does for skins.
    """
    registry = library_system.injector.get(WidgetRegistry)
    written: list[SkinLibrary] = []

    def write(modules: dict[str, str]) -> SkinLibrary:
        written.append(write_skin_library(tmp_path / "widgets", monkeypatch, modules, registry, "widgets"))
        return written[-1]

    yield write
    drop_skin_libraries(*written)
