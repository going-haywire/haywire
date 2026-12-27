"""A library's themes in the theme registry: which it registers, under what key, and who is handed which.

The expected values come from:

- ADR 0031: one ``BaseTheme`` class, workbench or node by ``@theme``'s required ``theme_type``;
  the typed accessors filter on it; a theme's key is the standard ``<library>:theme:<id>``;
- ``@theme``'s docstring: ``registry_id`` is the class name and ``label`` the registry id when
  omitted; ``hidden`` keeps a theme out of the theme picker, and it still registers and works;
  a ``theme_type`` other than ``'workbench'`` or ``'node'`` raises ``ValueError``, a class that
  is no ``BaseTheme`` ``TypeError``;
- ``ThemeRegistry``'s docstrings: a library's themes are found by ``add_folder``;
  ``list_visible_*_themes`` are the picker's choices, as ``(registry_key, label)`` pairs.

The library is written to a folder of the file's own and scanned into a ``ThemeRegistry`` by
``add_folder``, as a library registers its themes (``on_theme.py``). It is built once for the
file: its tests only read it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.ui.themes.decorator import theme
from haywire.ui.themes.workbench import BaseTheme
from tests.ui.themes.on_theme import PRELUDE, ThemeLibrary, drop_theme_library, write_theme_library

pytestmark = pytest.mark.integration

_WORKBENCH = (
    PRELUDE
    + """

@theme(theme_type="workbench", label="Dark Night")
class Dark(BaseTheme):
    bg_page = "#111111"


@theme(theme_type="workbench", registry_id="plain-id")
class Plain(BaseTheme):
    bg_page = "#222222"


@theme(theme_type="workbench", label="Backstage", hidden=True)
class Backstage(BaseTheme):
    bg_page = "#333333"


class Undecorated(BaseTheme):
    bg_page = "#444444"
"""
)

_NODES = (
    PRELUDE
    + """

@theme(theme_type="node", label="Deep Ocean")
class Ocean(BaseTheme):
    node_bg = "#0d2137"


@theme(theme_type="node", label="Secret", hidden=True)
class Secret(BaseTheme):
    node_bg = "#555555"
"""
)


@pytest.fixture(scope="module")
def lib(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ThemeLibrary]:
    """Two workbench themes and a hidden one, a node theme and a hidden one, an undecorated class."""
    written = write_theme_library(
        tmp_path_factory.mktemp("themes"), {"workbench": _WORKBENCH, "nodes": _NODES}
    )
    yield written
    drop_theme_library(written)


def test_the_folder_scan_registers_each_theme_under_its_library_and_id_and_no_other_class(lib):
    """``BaseTheme``, which the modules import, and a subclass left undecorated are not themes.

    A theme base a library keeps undecorated is no failure of its module either: the scan reports none.
    """
    assert sorted(lib.registry.list_names()) == sorted(
        lib.key(name) for name in ("Dark", "plain-id", "Backstage", "Ocean", "Secret")
    )
    assert lib.failures == []


@pytest.mark.parametrize(
    ("flavour", "keys"),
    [("workbench", ["Dark", "plain-id", "Backstage"]), ("node", ["Ocean", "Secret"])],
)
def test_each_flavour_lists_its_own_themes_a_hidden_one_too(lib, flavour, keys):
    listed = (
        lib.registry.list_workbench_keys() if flavour == "workbench" else lib.registry.list_node_theme_keys()
    )

    assert listed == sorted(lib.key(name) for name in keys)


def test_the_workbench_picker_offers_each_visible_theme_by_its_label_the_registry_id_without_one(lib):
    assert lib.registry.list_visible_workbench_themes() == sorted(
        [(lib.key("Dark"), "Dark Night"), (lib.key("plain-id"), "plain-id")]
    )


def test_the_node_picker_offers_each_visible_node_theme_by_its_label(lib):
    assert lib.registry.list_visible_node_themes() == [(lib.key("Ocean"), "Deep Ocean")]


@pytest.mark.parametrize(
    ("flavour", "name", "token"), [("workbench", "Dark", "--hw-bg-page"), ("node", "Ocean", "--hw-node-bg")]
)
def test_each_accessor_hands_out_a_theme_of_its_flavour(lib, flavour, name, token):
    get = lib.registry.get_workbench if flavour == "workbench" else lib.registry.get_node_theme
    expected = {"Dark": "#111111", "Ocean": "#0d2137"}[name]

    assert get(lib.key(name)).to_css_vars()[token] == expected


@pytest.mark.parametrize(("flavour", "other"), [("workbench", "Ocean"), ("node", "Dark")])
def test_each_accessor_refuses_the_key_of_a_theme_of_the_other_flavour(lib, flavour, other):
    """A node theme applied as the workbench theme would blank every token it leaves out (theme canon)."""
    get = lib.registry.get_workbench if flavour == "workbench" else lib.registry.get_node_theme

    with pytest.raises(KeyError, match=lib.key(other)):
        get(lib.key(other))


@pytest.mark.parametrize("flavour", ["workbench", "node"])
def test_each_accessor_refuses_a_key_no_theme_has(lib, flavour):
    get = lib.registry.get_workbench if flavour == "workbench" else lib.registry.get_node_theme

    with pytest.raises(KeyError, match=lib.key("Missing")):
        get(lib.key("Missing"))


def test_a_theme_type_other_than_workbench_or_node_is_refused_naming_it():
    with pytest.raises(ValueError, match="bogus"):

        @theme(theme_type="bogus", label="Bad type")
        class _BadType(BaseTheme):
            pass


def test_a_class_that_is_no_base_theme_is_refused():
    with pytest.raises(TypeError, match="_NotATheme"):

        @theme(theme_type="node", label="Not a theme")
        class _NotATheme:
            pass
