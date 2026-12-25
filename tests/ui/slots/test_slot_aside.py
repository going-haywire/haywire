"""The ASIDE slot: a column of tabs between EDIT and CONTEXT, opened and closed from the top bar.

The studio's real shell is drawn for a real session (``on_slot.py``); its top-bar toggle and the
editors next to it are clicked as the browser reports it. The editors are a library of the test's
own, scanned into the session's editor registry once for the file: two always there (``Pad`` and
``Badge``, which repaints its tab when told to) and one opened by a reveal (``Later``).

The expected values come from:

- ``docs/architecture/studio/app-shell/app-shell-arch.md``: ASIDE "is a tab slot whose whole
  column leaves the page while closed; it starts closed and opens from its top-bar toggle or a
  reveal";
- the design guide, §9: "no rail: closed, the whole column leaves the layout and the TopBar's
  Aside toggle opens it again";
- the docstrings of ``AsideSlot.render_toggle`` ("lit while ASIDE is open"; while closed "each
  editor's vertical tab interior sits next to the toggle; clicking one opens ASIDE on that
  editor") and ``EditorWrapper.refresh_tab_bar`` (it repaints the tab's interior now).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    aside_toggle,
    binding,
    editor_library_in,
    marks_in,
    shown_in,
    sized_box,
    slot_element,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ASIDE = SlotName.ASIDE

_ASIDE = (
    EDITOR_PRELUDE
    + '''
from dataclasses import dataclass

from haywire.api.workbench import Signal, react_on

#: What ``Badge`` shows on its tab.
COUNT = [0]


@dataclass(frozen=True, kw_only=True)
class Bumped(Signal):
    """``COUNT`` changed."""


@editor(default_slot=SlotName.ASIDE, label="Pad", order=900)
class Pad(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("pad")

    def draw_tab(self, context, *, orientation):
        mark("pad-tab")


@editor(default_slot=SlotName.ASIDE, label="Badge", order=901)
class Badge(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("badge")

    def draw_tab(self, context, *, orientation):
        mark(f"badge-tab:{COUNT[0]}")

    @react_on(Bumped)
    def _on_bumped(self, context, signal):
        self.wrapper.refresh_tab_bar()


@editor(default_slot=SlotName.ASIDE, opens=OpenBehavior.ON_CONTEXT, label="Later")
class Later(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("later")
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("aside"), {"aside": _ASIDE}) as library:
        library.module("aside").COUNT[0] = 0
        yield library


def _column(user: Any) -> ui.element:
    """The ASIDE column, its tab bar over its area: the box the drag-resize sizes."""
    return sized_box(user, ASIDE)


def _lit(user: Any) -> bool:
    return "hw-shell-toolbar-btn-active" in aside_toggle(user).classes


def _beside_toggle(user: Any) -> list[ui.button]:
    """The buttons next to the toggle, in the top bar, the toggle left out."""
    toggle = aside_toggle(user)
    assert toggle.parent_slot is not None
    row = toggle.parent_slot.parent
    return [el for el in row.descendants() if isinstance(el, ui.button) and el is not toggle]


def _button_of(user: Any, tab_mark: str) -> ui.button:
    """The button next to the toggle that holds the tab interior marked ``tab_mark``."""
    (button,) = [button for button in _beside_toggle(user) if tab_mark in marks_in(button)]
    return button


def _divider_shown(user: Any) -> bool:
    assert user.client is not None
    (divider,) = [el for el in user.client.elements.values() if "hw-area-divider-aside" in el.classes]
    return shown(divider)


async def test_the_aside_starts_closed_with_its_column_off_the_page(studio_user, open_shell, editors):
    await open_shell()

    assert not shown(_column(studio_user))
    assert not _divider_shown(studio_user)
    assert not _lit(studio_user)
    # The keymap and the active-slot CSS find the slot by its stamp, inside the column.
    assert slot_element(studio_user, ASIDE) in _column(studio_user).descendants()


async def test_the_toggle_opens_and_closes_the_whole_column(studio_user, open_shell, editors):
    await open_shell()

    click(studio_user, aside_toggle(studio_user))
    assert shown(_column(studio_user))
    assert _divider_shown(studio_user)
    assert _lit(studio_user)

    click(studio_user, aside_toggle(studio_user))
    assert not shown(_column(studio_user))
    assert not _divider_shown(studio_user)
    assert not _lit(studio_user)


async def test_while_closed_each_editor_sits_next_to_the_toggle(studio_user, open_shell, editors):
    await open_shell()

    beside = [mark for button in _beside_toggle(studio_user) for mark in marks_in(button)]
    assert {"pad-tab", "badge-tab:0"} <= set(beside)

    click(studio_user, aside_toggle(studio_user))
    assert _beside_toggle(studio_user) == [], "open, the toggle is alone"


async def test_an_editor_next_to_the_closed_toggle_opens_the_aside_on_it(studio_user, open_shell, editors):
    badge = binding(editors.editor("aside", "Badge"))
    await open_shell()

    click(studio_user, _button_of(studio_user, "badge-tab:0"))

    assert shown(_column(studio_user))
    assert shown_in(studio_user, ASIDE) == badge
    assert _lit(studio_user)


async def test_an_editor_repainting_its_tab_repaints_it_next_to_the_closed_toggle(
    studio, studio_user, open_shell, editors
):
    module = editors.module("aside")
    await open_shell()
    assert _button_of(studio_user, "badge-tab:0")

    module.COUNT[0] = 1
    try:
        studio.session.publish(module.Bumped())

        assert await eventually(
            lambda: [b for b in _beside_toggle(studio_user) if "badge-tab:1" in marks_in(b)]
        )
        assert not [b for b in _beside_toggle(studio_user) if "badge-tab:0" in marks_in(b)]
    finally:
        module.COUNT[0] = 0


async def test_a_reveal_opens_a_closed_aside_on_its_editor(studio, studio_user, open_shell, editors):
    later = editors.editor("aside", "Later")
    await open_shell()

    studio.session.publish(Reveal(editor=later))

    assert await eventually(lambda: shown_in(studio_user, ASIDE) == binding(later))
    assert shown(_column(studio_user))
    assert _lit(studio_user)
