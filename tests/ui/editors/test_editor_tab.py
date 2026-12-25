"""What an editor's tab, or its icon in a rail, shows: the editor's own drawing, or the framework's.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editors are
a library of the test's own, scanned into the session's editor registry once for the file: ones that
keep ``BaseEditor.draw_tab``'s default, one whose ``draw_tab`` fails and one that cannot be built,
each in a tab slot (EDIT) and a rail (CONTEXT). A tab's look is read off the page: its icon's
``name``, its labels' text and its tooltip's.

The expected values come from:

- ``BaseEditor.draw_tab``: horizontal (a tab slot) draws the class's icon and then the label,
  ``self.wrapper.label or self.class_identity.label``; vertical (an icon slot) draws the icon with
  the class's label as its tooltip;
- ``EditorWrapper.render_tab_into``: "When the wrapper has no usable instance ... a minimal
  class-derived fallback is rendered (icon for vertical / icon and label for horizontal) so a
  broken tab stays visible and closeable. An exception from the editor's ``draw_tab`` is recorded
  as ``draw``'s is, and the same fallback is drawn";
- ``RevealSignal.label``: the label of the tab a reveal creates.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import failures
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    close_button,
    editor_library_in,
    tab_of,
    tabs_in,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT, CONTEXT = SlotName.EDIT, SlotName.CONTEXT

_TABS = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Sheet", icon="grid_on")
class Sheet(BaseEditor):
    def draw(self, context, container):
        pass


@editor(default_slot=SlotName.CONTEXT, label="Facts", icon="info", order=901)
class Facts(BaseEditor):
    def draw(self, context, container):
        pass


class _TabFails(BaseEditor):
    def draw_tab(self, context, *, orientation):
        raise RuntimeError("tab failed")

    def draw(self, context, container):
        pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Faulty", icon="bug_report")
class Faulty(_TabFails):
    pass


@editor(default_slot=SlotName.CONTEXT, label="FaultyRail", icon="bug_report", order=902)
class FaultyRail(_TabFails):
    pass


class _BuildFails(BaseEditor):
    def __init__(self, wrapper):
        raise RuntimeError("cannot build")

    def draw(self, context, container):
        pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Unbuilt", icon="block")
class Unbuilt(_BuildFails):
    pass


@editor(default_slot=SlotName.CONTEXT, label="UnbuiltRail", icon="block", order=903)
class UnbuiltRail(_BuildFails):
    pass
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("tabs"), {"tabs": _TABS}) as library:
        yield library


def _cls(editors: EditorLibrary, name: str) -> Any:
    return editors.editor("tabs", name)


def _look(user: Any, slot: SlotName, tab: str) -> list[tuple[str, str]]:
    """What the tab ``tab`` shows, in page order: an icon by its name, a label or tooltip by its text."""
    shown: list[tuple[str, str]] = []
    for el in tab_of(user, slot, tab).descendants():
        if isinstance(el, ui.icon):
            shown.append(("icon", str(el.props.get("name"))))
        elif isinstance(el, ui.tooltip):
            shown.append(("tooltip", el.text))
        elif isinstance(el, ui.label):
            shown.append(("label", el.text))
    return shown


def _without_close(look: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """``look`` without the close button's icon, which the slot draws around the editor's interior."""
    return [item for item in look if item != ("icon", "close")]


async def _reveal(user: Any, studio: Any, editor: Any, document: str, label: str | None = None) -> None:
    with user:
        studio.session.publish(Reveal(editor=editor, binding_id=document, label=label))


@pytest.mark.parametrize(
    ("label", "shown"), [("a.csv", "a.csv"), (None, "Sheet")], ids=["its-own", "the-class"]
)
async def test_a_tab_shows_its_editors_icon_then_its_label(
    studio_user, studio, open_shell, editors, label: str | None, shown: str
):
    """A reveal names the tab it creates; without a name, the tab takes the editor's."""
    sheet = _cls(editors, "Sheet")
    await open_shell()

    await _reveal(studio_user, studio, sheet, "a", label)

    assert _without_close(_look(studio_user, EDIT, binding(sheet, "a"))) == [
        ("icon", "grid_on"),
        ("label", shown),
    ]


async def test_a_rail_icon_shows_its_editors_icon_with_its_label_as_tooltip(
    studio_user, open_shell, editors
):
    facts = _cls(editors, "Facts")

    await open_shell()

    assert _look(studio_user, CONTEXT, binding(facts)) == [("icon", "info"), ("tooltip", "Facts")]


async def test_a_tab_whose_drawing_fails_shows_its_editors_icon_and_label_and_is_recorded(
    studio_user, studio, open_shell, editors
):
    faulty = _cls(editors, "Faulty")
    await open_shell()
    since = get_error_ledger().current_seq

    await _reveal(studio_user, studio, faulty, "a", "a.log")

    look = _look(studio_user, EDIT, binding(faulty, "a"))
    assert _without_close(look) == [("icon", "bug_report"), ("label", "a.log")]
    assert failures(since, faulty)


async def test_a_rail_icon_whose_drawing_fails_shows_its_editors_icon_with_its_label(
    studio_user, open_shell, editors
):
    faulty = _cls(editors, "FaultyRail")

    await open_shell()

    assert _look(studio_user, CONTEXT, binding(faulty)) == [
        ("icon", "bug_report"),
        ("tooltip", "FaultyRail"),
    ]


@pytest.mark.parametrize(
    ("label", "shown"), [("b.log", "b.log"), (None, "Unbuilt")], ids=["its-own", "the-class"]
)
async def test_the_tab_of_an_editor_that_cannot_be_built_shows_its_icon_and_label(
    studio_user, studio, open_shell, editors, label: str | None, shown: str
):
    unbuilt = _cls(editors, "Unbuilt")
    await open_shell()

    await _reveal(studio_user, studio, unbuilt, "b", label)

    assert _without_close(_look(studio_user, EDIT, binding(unbuilt, "b"))) == [
        ("icon", "block"),
        ("label", shown),
    ]


async def test_the_tab_of_an_editor_that_cannot_be_built_closes_on_its_close_button(
    studio_user, studio, open_shell, editors
):
    """A broken tab "stays visible and closeable": with no editor, there is no one to ask."""
    unbuilt = _cls(editors, "Unbuilt")
    await open_shell()
    await _reveal(studio_user, studio, unbuilt, "b")
    button = close_button(studio_user, EDIT, binding(unbuilt, "b"))
    assert button is not None

    click(studio_user, button)

    assert await eventually(lambda: binding(unbuilt, "b") not in tabs_in(studio_user, EDIT))


async def test_the_rail_icon_of_an_editor_that_cannot_be_built_shows_its_icon_with_its_label(
    studio_user, open_shell, editors
):
    unbuilt = _cls(editors, "UnbuiltRail")

    await open_shell()

    assert _look(studio_user, CONTEXT, binding(unbuilt)) == [("icon", "block"), ("tooltip", "UnbuiltRail")]
