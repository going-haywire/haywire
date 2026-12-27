"""The signals a long-lived host subscribes to, over a surface's ``hosts=`` tree (``get_redraw_signals``).

That a host redraws when one of them is published is ``test_redraw_coordinator.py``'s, one level
of nesting deep. Here: what the union holds, two levels down and on a cycle, and what a cycle
reports. The expected values come from:

- ADR 0029, *Redraw*: the union spans every panel of the tree, computed from ``hosts=`` before
  anything renders, "a missing subscription looks exactly like a signal that never fired";
  *Consequences*: a cycle is reported when the second panel registers, never rejected, since that
  would drop a panel by which library loaded first;
- ``PanelRegistry.get_redraw_signals`` (visited-set guarded) and ``_report_cycles`` (a warning
  naming the panel that registers and its surface, and the panel and surface on the other side);
- the panel canon's *Rules*: "the registry reads ``hosts=`` to collect the redraw signals of nested
  panels without drawing anything".

The libraries are written to ``tmp_path`` and scanned by ``PanelRegistry.add_folder``
(``on_panels.write_panel_library``). The cycle is two libraries' panels, each sound alone, as
ADR 0029 has it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest

from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary, drop_panel_libraries, write_panel_library

pytestmark = pytest.mark.integration

_TREE = (
    LIBRARY_PRELUDE
    + """
from dataclasses import dataclass


@dataclass(frozen=True)
class SigTop(Signal):
    pass


@dataclass(frozen=True)
class SigMid(Signal):
    pass


@dataclass(frozen=True)
class SigDeep(Signal):
    pass


@dataclass(frozen=True)
class SigElsewhere(Signal):
    pass


class Props(Surface):
    id = surface_id("props")


class Flyout(Surface):
    id = surface_id("flyout")


class Deep(Surface):
    id = surface_id("deep")


class Elsewhere(Surface):
    id = surface_id("elsewhere")


class Empty(Surface):
    id = surface_id("empty")


@panel(surface=Props, label="Top", redraw_on=(SigTop,))
class Top(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Props, label="Silent")
class Silent(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Props, hosts=(Flyout,), label="Host")
class Host(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Flyout, hosts=(Deep,), label="Mid", redraw_on=(SigMid,))
class Mid(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Deep, label="Bottom", redraw_on=(SigDeep,))
class Bottom(BasePanel):
    def draw(self, ctx, layout): ...


@panel(surface=Elsewhere, label="Other", redraw_on=(SigElsewhere,))
class Other(BasePanel):
    def draw(self, ctx, layout): ...
"""
)

# One library's panel on Up hosts Down; another's on Down hosts Up again: a cycle only together.
_DOWN = (
    LIBRARY_PRELUDE
    + """
from dataclasses import dataclass


@dataclass(frozen=True)
class SigLoop(Signal):
    pass


class Up(Surface):
    id = surface_id("up")


class Down(Surface):
    id = surface_id("down")


@panel(surface=Up, hosts=(Down,), label="Descend")
class Descend(BasePanel):
    def draw(self, ctx, layout): ...
"""
)

_UP = """
from {package}.panels.down import Down, SigLoop, Up
from haywire.ui.panel import BasePanel, panel


@panel(surface=Down, hosts=(Up,), label="Ascend", redraw_on=(SigLoop,))
class Ascend(BasePanel):
    def draw(self, ctx, layout): ...
"""


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Iterator[PanelLibrary]:
    """Props: Top, Silent, Host; Host hosts Flyout (Mid), Mid hosts Deep (Bottom); Other elsewhere."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        written = write_panel_library(tmp_path_factory.mktemp("tree"), monkeypatch, {"tree": _TREE})
        yield written
    drop_panel_libraries(written)


def _names(signals: set[type]) -> set[str]:
    return {signal.__name__ for signal in signals}


def test_a_surfaces_union_holds_what_each_panel_of_its_tree_names_two_levels_down(tree):
    """A panel naming none adds none; a panel on a surface outside the tree adds none either."""
    props = tree.module("tree").Props

    assert _names(tree.registry.get_redraw_signals(props)) == {"SigTop", "SigMid", "SigDeep"}


def test_a_hosted_surfaces_union_holds_only_its_own_subtree(tree):
    flyout = tree.module("tree").Flyout

    assert _names(tree.registry.get_redraw_signals(flyout)) == {"SigMid", "SigDeep"}


def test_a_surface_no_panel_sits_on_has_an_empty_union(tree):
    assert tree.registry.get_redraw_signals(tree.module("tree").Empty) == set()


@dataclass
class Cycle:
    """The two libraries, scanned in turn into one registry, and what the registry warned after each."""

    down: PanelLibrary
    up: PanelLibrary
    after_first: list[str]
    after_second: list[str]


@pytest.fixture
def cycle(panel_library: Callable[..., PanelLibrary], caplog: pytest.LogCaptureFixture) -> Cycle:
    with caplog.at_level(logging.WARNING, logger="haywire.ui.panel.registry"):
        down = panel_library({"down": _DOWN})
        after_first = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        up = panel_library({"up": _UP.format(package=down.identity.module_name)}, registry=down.registry)
    after_second = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    return Cycle(down=down, up=up, after_first=after_first, after_second=after_second)


def test_a_cycle_across_two_libraries_ends_the_walk_with_the_signals_of_both(cycle):
    down = cycle.down

    assert _names(down.registry.get_redraw_signals(down.module("down").Up)) == {"SigLoop"}


def test_a_cycle_is_reported_once_when_its_second_panel_registers_naming_both_panels_and_surfaces(cycle):
    """A message that named one side twice left an author with half of a cross-library loop."""
    down, up = cycle.down, cycle.up
    surfaces = down.module("down")
    assert cycle.after_first == [], "one library alone is sound"

    (warning,) = cycle.after_second

    for fact in (
        up.panel("up", "Ascend").class_identity.registry_key,
        down.panel("down", "Descend").class_identity.registry_key,
        surfaces.Up.id,
        surfaces.Down.id,
    ):
        assert fact in warning


def test_a_cycle_drops_neither_panel(cycle):
    down, up = cycle.down, cycle.up
    surfaces = down.module("down")

    assert down.registry.get_panels(surfaces.Up) == [down.panel("down", "Descend")]
    assert down.registry.get_panels(surfaces.Down) == [up.panel("up", "Ascend")]
