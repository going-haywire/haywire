"""The active slot lights its bars: the page's stylesheet lights each slot bar the page draws.

The studio's real shell is drawn for a real session (``on_slot.py``); the stylesheet is the one
the page sends the browser (``client.head_html``). Which slot is active is the browser's
(``<html data-hw-active-slot>``, set by the keymap listener), and how the light looks is the
browser's too: ``tests/ui/harness/test_keymap_listener.py`` sees a real bar lighten. Here each
bar a slot draws is checked against the rules that light it, so a bar renamed or a rule dropped
leaves a bar that no longer lights.

The expected values come from the design guide:

- §8.1a: "Every slot has one slot bar on top: the shell's tab bar in EDIT and INFO, the editor's
  ``hui.slot_header`` in ACTION and CONTEXT"; the active slot "lights its slot bar and, in
  ACTION and CONTEXT, its selected rail icon with ``--hw-slot-bar-bg-active``. An editor
  toolbar never lights"; both bars rest on ``var(--hw-bg-surface)``;
- §2.8, the token table: ``--hw-slot-bar-bg-active`` is optional and "falls back to
  ``--hw-bg-elevated``".
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    aside_toggle,
    bar_of,
    binding,
    click_tab,
    editor_library_in,
    slot_element,
)
from tests.ui.widget.on_page import click

pytestmark = pytest.mark.anyio

ACTION, CONTEXT, EDIT, INFO, ASIDE = (
    SlotName.ACTION,
    SlotName.CONTEXT,
    SlotName.EDIT,
    SlotName.INFO,
    SlotName.ASIDE,
)

_LIGHT = "var(--hw-slot-bar-bg-active, var(--hw-bg-elevated))"

_BARS = (
    EDITOR_PRELUDE
    + """
from haywire.api.workbench import hui


@editor(default_slot=SlotName.CONTEXT, label="Facts", order=900)
class Facts(BaseEditor):
    def draw(self, context, container):
        with container, hui.slot_header("Facts"):
            mark("facts-header")


@editor(default_slot=SlotName.ACTION, label="Tools", order=900)
class Tools(BaseEditor):
    def draw(self, context, container):
        with container, hui.slot_header("Tools"):
            mark("tools-header")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Sheet")
class Sheet(BaseEditor):
    def draw(self, context, container):
        with container, hui.editor_toolbar():
            mark("sheet-toolbar")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("active_css"), {"bars": _BARS}
    ) as library:
        yield library


def _page_css(user: Any) -> str:
    """The stylesheets the page sends the browser: each ``ui.add_css`` is an ``addStyle`` in its head."""
    assert user.client is not None
    head, decoder, sheets = user.client.head_html, json.JSONDecoder(), []
    for found in re.finditer(r"addStyle\(", head):
        sheet, _end = decoder.raw_decode(head, found.end())
        sheets.append(sheet)
    return "\n".join(sheets)


def _lit(user: Any, slot: SlotName) -> dict[str, str]:
    """What lights in ``slot`` while it is active: each rule's target in the slot, with its declaration."""
    scope = f'html[data-hw-active-slot="{slot.value}"] [data-hw-slot="{slot.value}"] '
    lit: dict[str, str] = {}
    for selectors, declaration in re.findall(r"([^{}]+)\{([^{}]*)\}", _page_css(user)):
        for selector in selectors.split(","):
            selector = selector.strip()
            if selector.startswith(scope):
                lit[selector.removeprefix(scope)] = declaration.strip()
    return lit


def _lights(user: Any, slot: SlotName, element: Any) -> bool:
    """Whether a rule lights ``element`` itself while ``slot`` is active: a target that is its class."""
    return any(target == f".{name}" for target in _lit(user, slot) for name in element.classes)


def _row_of_mark(user: Any, slot: SlotName, name: str) -> Any:
    """The row an editor drew ``mark(name)`` in: the header or the toolbar it drew."""
    (label,) = [el for el in slot_element(user, slot).descendants() if el.props.get("data-mark") == name]
    assert label.parent_slot is not None
    return label.parent_slot.parent


async def _show(user: Any, studio: Any, editors: EditorLibrary, slot: SlotName) -> None:
    """Show an editor of the file's in ``slot``, so its bars are on the page."""
    if slot is ASIDE:
        click(user, aside_toggle(user))
    elif slot in (ACTION, CONTEXT):
        name = "Tools" if slot is ACTION else "Facts"
        click_tab(user, slot, binding(editors.editor("bars", name)))
    else:
        with user:
            studio.session.publish(Reveal(editor=editors.editor("bars", "Sheet")))


@pytest.mark.integration
@pytest.mark.parametrize("slot", [EDIT, INFO, ASIDE], ids=lambda slot: slot.value)
async def test_the_tab_bar_of_a_tab_slot_lights_while_its_slot_is_active(
    studio_user, studio, open_shell, editors, slot
):
    await open_shell()
    await _show(studio_user, studio, editors, slot)

    bar = bar_of(studio_user, slot)
    assert bar.parent_slot is not None
    assert _lights(studio_user, slot, bar.parent_slot.parent), "the row the tabs sit in"


@pytest.mark.integration
@pytest.mark.parametrize(
    ("slot", "header"), [(ACTION, "tools-header"), (CONTEXT, "facts-header")], ids=["action", "context"]
)
async def test_the_header_of_an_icon_slots_editor_lights_while_its_slot_is_active(
    studio_user, studio, open_shell, editors, slot, header
):
    await open_shell()
    await _show(studio_user, studio, editors, slot)

    assert _lights(studio_user, slot, _row_of_mark(studio_user, slot, header))


@pytest.mark.integration
@pytest.mark.parametrize("slot", [ACTION, CONTEXT], ids=lambda slot: slot.value)
async def test_the_selected_rail_icon_lights_while_its_slot_is_active(
    studio_user, open_shell, editors, slot
):
    """Quasar marks the selected tab ``q-tab--active`` in the browser; the rule lights it inside the rail."""
    await open_shell()

    rail = bar_of(studio_user, slot)
    lit = [target for target in _lit(studio_user, slot) if target.endswith(" .q-tab--active")]

    assert [target for target in lit if target.split()[0].removeprefix(".") in rail.classes]


@pytest.mark.integration
async def test_an_editor_toolbar_never_lights(studio_user, studio, open_shell, editors):
    await open_shell()
    await _show(studio_user, studio, editors, EDIT)

    assert not _lights(studio_user, EDIT, _row_of_mark(studio_user, EDIT, "sheet-toolbar"))


@pytest.mark.integration
@pytest.mark.parametrize("slot", list(SlotName), ids=lambda slot: slot.value)
async def test_the_light_is_the_themes_colour_over_the_bars_own(studio_user, open_shell, editors, slot):
    """The bars carry their resting background inline, so only an ``!important`` rule paints over it."""
    await open_shell()

    lit = _lit(studio_user, slot)

    assert lit
    assert set(lit.values()) == {f"background: {_LIGHT} !important;"}


# =============================================================================
# The themes
# =============================================================================


def _workbench_themes() -> list[type]:
    from haybale_studio.themes.workbench import HaywireDarkTheme, HaywireLightTheme
    from haybale_testing.themes.workbench import TestDarkTheme, TestLightTheme

    return [HaywireDarkTheme, HaywireLightTheme, TestDarkTheme, TestLightTheme]


def _luminance(colour: str) -> float:
    """The relative luminance of a ``#rrggbb`` colour (WCAG 2)."""
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.unit
@pytest.mark.parametrize("theme_cls", _workbench_themes(), ids=lambda cls: cls.__name__)
def test_every_workbench_theme_sets_the_light(theme_cls: type) -> None:
    """A theme switch never removes a token, so one theme's value would stick in a theme without one."""
    assert theme_cls().to_css_vars().get("--hw-slot-bar-bg-active")


@pytest.mark.unit
@pytest.mark.parametrize("theme_cls", _workbench_themes(), ids=lambda cls: cls.__name__)
def test_every_workbench_theme_lights_a_bar_brighter_than_it_rests(theme_cls: type) -> None:
    css_vars = theme_cls().to_css_vars()

    assert _luminance(css_vars["--hw-slot-bar-bg-active"]) > _luminance(css_vars["--hw-bg-surface"])
