"""A node's card drawn on a page as the canvas draws it, and read back as the browser gets it (CS-V2, V3).

The canvas draws each node's card through a ``UINode`` in a positioned container, over the
studio's ``SkinFactory`` and the level's ``EditRoute`` (``VisualLayerHandler.add_node_visual``);
a stage view's card is a ``UINode`` on the ``STAGE`` channel. ``CardPage.draw`` does the same on
a page under NiceGUI's user simulation, for a node of a real graph, and returns a :class:`Card`:
what the browser receives (the elements, their classes, styles and ``data-*`` props), and the
``UINode`` that drew it.

    async def test_x(cards, graph):
        wrapper = make_node(graph, ADD)
        card = await cards.draw(wrapper)
        assert {"value_a", "value_b", "result"} <= set(card.pin_ids())

The browser is the one thing outside the process: nothing here is a double. The ``cards``
fixture (this folder's ``conftest.py``) tears every drawn card down after the test, as the
canvas does when a graph closes, so no card stays subscribed to the session's factory.
"""

from __future__ import annotations

import shutil
import sys
import textwrap
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import EllipsisType, ModuleType
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.types import ChangeReason
from haywire.core.node.layout import PATCH, STAGE
from haywire.core.node.node_wrapper import NodeWrapper
from haywire.ui.skin.factory import SkinFactory

PIN = "data-pin-id"  # every pin, a ghost included, carries its port id (a ghost: its own)
GHOST = "data-pin-ghost"  # a ghost pin, the root of a vertical card's strip


@dataclass
class Card:
    """One node's card as drawn: its container on the page, and the ``UINode`` that drew it."""

    ui_node: Any  # haybale_graph_editor.editors.graph_canvas.ui_node.UINode
    container: ui.element  # the positioned element the canvas gives each node

    @property
    def wrapper(self) -> NodeWrapper:
        return self.ui_node.wrapper

    def elements(self) -> list[ui.element]:
        """Every element inside the card's container, in page order."""
        return list(self.container.descendants())

    def with_prop(self, name: str, value: Any = ...) -> list[ui.element]:
        """The elements carrying prop ``name`` (with ``value``, if given), in page order."""
        return [
            el for el in self.elements() if name in el.props and (value is ... or el.props[name] == value)
        ]

    def frame(self) -> ui.element:
        """The card itself: the one element carrying ``node-card``, the class the canvas keys on."""
        (frame,) = [el for el in self.elements() if "node-card" in el.classes]
        return frame

    def pins(self) -> list[ui.element]:
        """Every real pin, in page order: a ghost carries no data type."""
        return [el for el in self.with_prop(PIN) if "data-pin-data-type" in el.props]

    def pin_ids(self) -> list[str]:
        """The port id of each real pin, in page order."""
        return [str(el.props[PIN]) for el in self.pins()]

    def ghosts(self) -> list[ui.element]:
        """Every ghost pin."""
        return self.with_prop(GHOST)

    def labels(self) -> list[str]:
        """The text of every label on the card, in page order."""
        return [el.text for el in self.elements() if isinstance(el, ui.label)]

    def with_class(self, css_class: str) -> list[ui.element]:
        """The elements carrying ``css_class``, in page order."""
        return [el for el in self.elements() if css_class in el.classes]

    def widgets(self) -> dict[str, Any]:
        """The widgets the card drew, by port id (``setting:<storage key>`` for a setting's)."""
        drawn = self.ui_node.current_ui_card
        return dict(drawn.widget_instances) if drawn is not None else {}

    def widget(self, port_id: str) -> Any:
        """The widget the card drew for port ``port_id``, or ``None``, through the ``UINode``'s accessor."""
        return self.ui_node.get_widget_instance(port_id)

    def redraw(self) -> None:
        """Redraw the card in place, as the canvas does on a change to one of its node's redraw fields."""
        self.ui_node.refresh(ChangeReason.NODE_REDRAW_REQUESTED)


@dataclass
class CardPage:
    """Draws cards on pages of the user simulation; every card it drew is torn down by :meth:`teardown`."""

    user: User
    factory: SkinFactory  # the studio's, unless a test draws with a factory of its own
    route_for: Any  # callable(wrapper) -> the EditRoute a card of that node writes through
    drawn: list[Card] = field(default_factory=list)

    async def draw(
        self,
        wrapper: NodeWrapper,
        *,
        stage: bool = False,
        route: EditRoute | None | EllipsisType = ...,
        factory: SkinFactory | None = None,
    ) -> Card:
        """Draw ``wrapper``'s card on a page; ``stage`` draws it for a stage view.

        The card writes through ``route``: by default the route of its graph's level, as on the
        canvas; ``None`` draws it as an inset card of a host with no route, which writes nothing.
        """
        (card,) = await self.draw_all([wrapper], stage=stage, route=route, factory=factory)
        return card

    async def draw_views(self, wrapper: NodeWrapper) -> tuple[Card, Card]:
        """Draw ``wrapper``'s patch card and its stage card, side by side on one page."""
        patch, stage = await self._draw([(wrapper, False), (wrapper, True)], ..., None)
        return patch, stage

    async def draw_all(
        self,
        wrappers: Sequence[NodeWrapper],
        *,
        stage: bool = False,
        route: EditRoute | None | EllipsisType = ...,
        factory: SkinFactory | None = None,
    ) -> list[Card]:
        """Draw a card for each of ``wrappers`` on one page, in order."""
        return await self._draw([(w, stage) for w in wrappers], route, factory)

    async def _draw(
        self,
        specs: Sequence[tuple[NodeWrapper, bool]],
        route: EditRoute | None | EllipsisType,
        factory: SkinFactory | None,
    ) -> list[Card]:
        from haybale_graph_editor.editors.graph_canvas.ui_node import UINode

        made: list[Card] = []

        @ui.page("/")
        def _page() -> None:
            made.clear()
            for wrapper, on_stage in specs:
                card_route = self.route_for(wrapper) if route is ... else route
                with (
                    ui.element("div")
                    .classes("absolute")
                    .props(f'id="{wrapper.node_id}" data-node-id="{wrapper.node_id}"') as container
                ):
                    ui_node = UINode(
                        container,
                        wrapper,
                        factory or self.factory,
                        card_route,
                        channel=STAGE if on_stage else PATCH,
                    )
                    ui_node.refresh(ChangeReason.NODE_ADDED)
                made.append(Card(ui_node=ui_node, container=container))

        await self.user.open("/")
        self.drawn.extend(made)
        return list(made)

    def teardown(self) -> None:
        """Release every card drawn, as the canvas does for each card when its graph closes."""
        for card in self.drawn:
            card.ui_node.teardown_subscriptions()
        self.drawn.clear()


async def on_page[T](user: User, make: Callable[[], T]) -> T:
    """Run ``make`` inside a page the user opens, as ``render`` runs inside a card; return its result.

    For what a skin draws without a card around it: a pin (``render_pin``), a stamped element.
    """
    made: list[T] = []

    @ui.page("/")
    def _page() -> None:
        made.append(make())

    await user.open("/")
    return made[-1]


def is_inside(outer: ui.element, element: ui.element) -> bool:
    """Whether ``element`` sits somewhere inside ``outer``."""
    parent = element.parent_slot.parent if element.parent_slot is not None else None
    while parent is not None:
        if parent is outer:
            return True
        parent = parent.parent_slot.parent if parent.parent_slot is not None else None
    return False


# =============================================================================
# A library of skins (or widgets), scanned from its folder
# =============================================================================

SKIN_PRELUDE = """\
from nicegui import ui

from haywire.api import BaseSkin, render_pin, skin
"""

WIDGET_PRELUDE = """\
from nicegui import ui

from haywire.api import BaseWidget, widget
"""


@dataclass
class SkinLibrary:
    """A library's components in a studio registry, scanned from the modules of one folder (``skins``)."""

    registry: Any  # haywire.ui.skin.registry.SkinRegistry
    identity: Any  # haywire.core.library.identity.LibraryIdentity
    folder: Path  # the ``skins`` folder
    removed: bool = False

    def module(self, name: str) -> ModuleType:
        """The imported module of the folder's file ``<name>.py``."""
        return sys.modules[f"{self.identity.module_name}.{self.folder.name}.{name}"]

    def key(self, module: str, name: str) -> str:
        """The registry key of the registered class ``name`` of the folder's module ``module``."""
        cls = getattr(self.module(module), name)
        key = str(cls.class_identity.registry_key)
        assert self.registry.get(key) is cls, f"{name} is not registered"
        return key

    def change(self, stem: str, source: str) -> None:
        """Rewrite the folder's file ``<stem>.py`` and report it as the library's file watcher does."""
        from haywire.core.registry.events import FileChangeEvent, FileEventType

        path = self.folder / f"{stem}.py"
        path.write_text(textwrap.dedent(source))
        # A rewrite of the same size in the same second would pass for the cached bytecode; an
        # editor's save seconds later never meets it.
        shutil.rmtree(self.folder / "__pycache__", ignore_errors=True)
        self.registry.event_dispatcher(
            FileChangeEvent(
                file_path=str(path),
                event_type=FileEventType.MODIFIED,
                library_identity=self.identity,
                timestamp=time.time(),
            )
        )

    def remove(self) -> None:
        """Remove the library's skins from the registry, as disabling the library does."""
        if not self.removed:
            self.registry.remove_folder(str(self.folder), self.identity)
            self.removed = True


def write_skin_library(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    modules: dict[str, str],
    registry: Any,
    folder_name: str = "skins",
) -> SkinLibrary:
    """Write ``modules`` (file stem to source) as a library's ``skins`` folder under ``root``; scan it.

    The package has a name of its own, so its modules never meet another test's in ``sys.modules``,
    and its registry keys never meet another library's. ``folder_name`` and ``registry`` name
    another component's folder and registry (``widgets``, the ``WidgetRegistry``).
    """
    from haywire.core.library.identity import LibraryIdentity

    package = f"haybale_skintest_{uuid.uuid4().hex[:12]}"
    folder = root / package / folder_name
    folder.mkdir(parents=True)
    # A ``Library`` with an identity makes the package a library: its classes take its name in their
    # registry keys (``derive_library_identity``), not the shared ``__system__``.
    (root / package / "__init__.py").write_text(
        "from haywire.core.library.identity import LibraryIdentity\n\n\n"
        "class Library:\n"
        f"    class_identity = LibraryIdentity(name={package!r}, label={package!r}, "
        f"folder_path={str(root / package)!r}, module_name={package!r})\n"
    )
    (folder / "__init__.py").write_text("")
    for stem, source in modules.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    monkeypatch.syspath_prepend(str(root))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(root / package), module_name=package
    )
    registry.add_folder(str(folder), identity)
    return SkinLibrary(registry=registry, identity=identity, folder=folder)


def drop_skin_libraries(*libraries: SkinLibrary) -> None:
    """Remove ``libraries`` from their registry and forget their modules."""
    for library in libraries:
        library.remove()
    prefixes = tuple(lib.identity.module_name for lib in libraries)
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for name in [m for m in list(sys.modules) if prefixes and m.startswith(prefixes)]:
        del sys.modules[name]
