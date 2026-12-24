"""The panel registry finds a library's panels and routes on ``Surface.id``, never on the surface class.

The expected behaviour is ``PanelRegistry``'s docstrings and ADR 0009 (a surface's id is its stable
key): ``hosts=`` holds classes captured when a panel was decorated, and a surface's library may
reload on its own, handing out a new class object with the same id. So:

- ``get_panels(surface)`` gives the panels whose surface has that id, a reloaded class's too, and
  no other surface's;
- ``get_root_surfaces()`` gives each surface some panel sits on once, leaving out a surface some
  panel hosts; a menu surface, which declares no ``presentation``, is a root too;
- a library's folder scan registers each class decorated with ``@panel``, and no other class the
  module defines: a subclass of ``BasePanel`` left undecorated, another kind of component (a node),
  and a plain class. (The scan never looks at a class the module imports, ``BasePanel`` among
  them.)

The library is written to ``tmp_path`` and scanned by ``PanelRegistry.add_folder``, as a library's
``panels`` folder is (``on_panels.write_panel_library``). It is built once for the file, since its
tests only read it; the test that reloads a module writes a library of its own.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterator
from typing import Any

import pytest

from haywire.ui.panel import BasePanel
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary, drop_panel_libraries, write_panel_library

pytestmark = pytest.mark.integration

_SURFACES = (
    LIBRARY_PRELUDE
    + """
@runtime_checkable
class Verbs(Protocol):
    def speak(self) -> None: ...


class One(Surface):
    id = surface_id("one")


class Two(Surface):
    id = surface_id("two")


class Hosted(Surface):
    id = surface_id("hosted")


class Menu(Surface):
    id = surface_id("menu")
    provides = Verbs


class Unused(Surface):
    id = surface_id("unused")
"""
)

_PANELS = """
from haywire.api import BaseNode, NodeType, node
from haywire.ui.panel import BasePanel, panel

from .surfaces import Hosted, Menu, One, Two


@panel(surface=One, label="A1")
class A1(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=One, label="Also1")
class Also1(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Two, label="A2")
class A2(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=One, hosts=(Hosted,), label="B1")
class B1(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Hosted, label="Nested")
class Nested(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Menu, label="Speak")
class Speak(BasePanel):
    actions: object

    def draw(self, ctx, layout): ...


class Undecorated(BasePanel):
    def draw(self, ctx, layout): ...


class NotAPanel:
    pass


@node(label="Stray", node_type=NodeType.DATA)
class StrayNode(BaseNode):  # another kind of component, defined beside the panels
    def init(self): ...
"""


@pytest.fixture(scope="module")
def lib(tmp_path_factory: pytest.TempPathFactory) -> Iterator[PanelLibrary]:
    """The library: its surfaces in one module, its panels in another, scanned from its folder."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        written = write_panel_library(
            tmp_path_factory.mktemp("registry"), monkeypatch, {"surfaces": _SURFACES, "panels": _PANELS}
        )
        yield written
    drop_panel_libraries(written)


def _surface(lib: PanelLibrary, name: str) -> Any:
    return getattr(lib.module("surfaces"), name)


def _panels(lib: PanelLibrary, *names: str) -> list[type[BasePanel]]:
    return [lib.panel("panels", name) for name in names]


def _ids(surfaces: list[Any]) -> list[str]:
    return [s.id for s in surfaces]


def test_a_surface_gives_its_own_panels_and_no_other_surfaces(lib):
    on_one = lib.registry.get_panels(_surface(lib, "One"))

    assert set(on_one) == set(_panels(lib, "A1", "Also1", "B1"))
    assert lib.registry.get_panels(_surface(lib, "Two")) == _panels(lib, "A2")


def test_a_surface_no_panel_sits_on_gives_none(lib):
    assert lib.registry.get_panels(_surface(lib, "Unused")) == []


def test_a_reloaded_surface_gives_the_panels_of_the_class_it_replaced(panel_library):
    """A hot reload of the surfaces' module hands out a new ``One``; the panels still name the old one."""
    own = panel_library({"surfaces": _SURFACES, "panels": _PANELS})  # a library of its own: it reloads
    before = _surface(own, "One")
    reloaded = importlib.reload(own.module("surfaces")).One
    assert reloaded is not before

    assert set(own.registry.get_panels(reloaded)) == set(_panels(own, "A1", "Also1", "B1"))


def test_a_surface_several_panels_sit_on_is_one_root(lib):
    assert _ids(lib.registry.get_root_surfaces()).count(_surface(lib, "One").id) == 1


def test_a_hosted_surface_is_no_root(lib):
    roots = _ids(lib.registry.get_root_surfaces())

    assert _surface(lib, "One").id in roots
    assert _surface(lib, "Hosted").id not in roots


def test_a_menu_surface_is_a_root_though_it_declares_no_presentation(lib):
    """Which roots the properties strip shows is its own filter on ``presentation``, not the registry's."""
    menu = _surface(lib, "Menu")
    assert menu.presentation is None

    assert menu.id in _ids(lib.registry.get_root_surfaces())


def test_the_folder_scan_registers_each_decorated_panel_and_no_other_class(lib):
    """Regression: a scan that refused decorated subclasses skipped every panel at startup, silently."""
    module = lib.module("panels")
    decorated = ["A1", "Also1", "A2", "B1", "Nested", "Speak"]

    assert sorted(lib.registry.list_names()) == sorted(
        getattr(module, name).class_identity.registry_key for name in decorated
    )
