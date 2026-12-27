"""The panel registry's catalog: a surface's panels in their order, and a library's panels gone with it.

What ``test_panel_registry_class_keyed.py`` covers (routing by ``Surface.id``, the root surfaces,
which classes a scan takes) is not repeated here. The expected values come from:

- ``@panel``'s docstring: ``order`` is the sort priority, lower first, 100 when not given; the
  decorated class must be a ``BasePanel``, or ``TypeError``;
- ``PanelRegistry.get_panels``: the panels on a surface, sorted by ``order``;
- ``PanelRegistry.get_root_surfaces``: read from the panel catalog, so a surface whose library was
  uninstalled is no root ("no ghost tab");
- ``BaseRegistry.remove_folder``: what a library's disable calls to take its classes out.

The libraries are written to ``tmp_path`` and scanned by ``PanelRegistry.add_folder``, as a library's
``panels`` folder is (``on_panels.write_panel_library``, through the folder's ``panel_library``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from haywire.ui.panel import panel
from tests.ui.panel.on_panels import (
    LIBRARY_PRELUDE,
    PanelLibrary,
    ProbeSurface,
    drop_panel_libraries,
    write_panel_library,
)

pytestmark = pytest.mark.integration

# Defined out of their order, so a list in module order is no list in panel order.
_ORDERED = (
    LIBRARY_PRELUDE
    + """
class Menu(Surface):
    id = surface_id("menu")


@panel(surface=Menu, label="Last", order=150)
class Last(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Menu, label="First", order=10)
class First(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Menu, label="Default")
class Default(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Menu, label="Second", order=50)
class Second(BasePanel):
    def draw(self, ctx, layout): ...
"""
)

_HOST = (
    LIBRARY_PRELUDE
    + """
class Props(Surface):
    id = surface_id("props")


@panel(surface=Props, label="Kept")
class Kept(BasePanel):
    def draw(self, ctx, layout): ...
"""
)

# Another library's tab of its own on the host library's surface, and a surface of its own.
_ADDON = """
from {package}.panels.host import Props
from haywire.ui.panel import BasePanel, panel
from haywire.ui.surface import Surface


class AddonTab(Surface):
    id = "{package}:addon_tab"


@panel(surface=Props, label="OnProps")
class OnProps(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=AddonTab, label="OnAddonTab")
class OnAddonTab(BasePanel):
    def draw(self, ctx, layout): ...
"""


@pytest.fixture(scope="module")
def ordered(tmp_path_factory: pytest.TempPathFactory) -> Iterator[PanelLibrary]:
    """A library of four panels on one surface, defined out of their ``order``; only read."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        written = write_panel_library(tmp_path_factory.mktemp("ordered"), monkeypatch, {"menu": _ORDERED})
        yield written
    drop_panel_libraries(written)


def test_a_surface_gives_its_panels_in_their_order_a_panel_without_one_at_100(ordered):
    menu = ordered.module("menu").Menu

    assert [cls.class_identity.label for cls in ordered.registry.get_panels(menu)] == [
        "First",
        "Second",
        "Default",
        "Last",
    ]


def test_a_library_taken_out_takes_its_panels_off_a_surface_it_shares_and_its_own_surface_off_the_roots(
    panel_library: Callable[..., PanelLibrary],
):
    host = panel_library({"host": _HOST})
    addon = panel_library(
        {"addon": _ADDON.format(package=host.identity.module_name)}, registry=host.registry
    )
    props = host.module("host").Props
    addon_tab = addon.module("addon").AddonTab
    assert addon_tab.id in [s.id for s in host.registry.get_root_surfaces()], "the add-on's tab is a root"

    host.registry.remove_folder(str(addon.folder), addon.identity)

    assert host.registry.get_panels(props) == [host.panel("host", "Kept")]
    assert [s.id for s in host.registry.get_root_surfaces()] == [props.id]


def test_a_class_that_is_no_base_panel_is_refused_naming_it():
    with pytest.raises(TypeError, match="NotAPanel"):

        @panel(surface=ProbeSurface, label="Bad")
        class NotAPanel:
            pass
