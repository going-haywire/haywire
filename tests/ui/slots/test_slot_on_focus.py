"""An editor is told when its tab comes forward and when it goes behind, as a user sees the editor answer.

The studio's real shell is drawn for a real session (``on_slot.py``). The editors are a library of
the test's own: each counts the times it was focused and blurred, and shows the counts in what it
drew, so a test reads them off the page as a user sees them. One editor's ``on_focus`` raises.

The expected values come from the docstrings of ``BaseEditor``: ``on_focus`` is "called when this
wrapper transitions from not-active to active in its slot. Not called when re-selecting the
already-active wrapper", and "runs before draw() on the newly-activated wrapper, so context
mutations here are visible to that draw()"; ``on_blur`` is "called when another wrapper becomes
active in the same slot"; and of ``EditorWrapper.on_focus``: an exception from the editor's
``on_focus`` "is recorded as draw()'s is", in the error ledger.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    click_tab,
    close_button,
    editor_library_in,
    panel_of,
    shown_in,
    tabs_in,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_FOCUS = (
    EDITOR_PRELUDE
    + '''
class _Counting(BaseEditor):
    """Shows how often it was focused and blurred; the label it drew follows each change."""

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.focused = 0
        self.blurred = 0
        self._shown = None

    def _show(self):
        if self._shown is not None:
            self._shown.set_text(f"focused {self.focused} blurred {self.blurred}")

    def on_focus(self, context):
        self.focused += 1
        self._show()

    def on_blur(self, context):
        self.blurred += 1
        self._show()

    def draw(self, context, container):
        with container:
            ui.label(f"drawn after {self.focused}").props("data-mark=drawn")
            self._shown = mark("counts")
        self._show()


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="First")
class First(_Counting):
    pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Second")
class Second(_Counting):
    pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Faulty")
class Faulty(BaseEditor):
    def on_focus(self, context):
        raise RuntimeError("focus failed")

    def draw(self, context, container):
        with container:
            mark("faulty")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Broken")
class Broken(BaseEditor):
    def __init__(self, wrapper):
        raise RuntimeError("cannot build")

    def draw(self, context, container):
        pass
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("on_focus"), {"focus": _FOCUS}
    ) as library:
        yield library


def _reveal(user: Any, studio: Any, editor: Any) -> None:
    with user:
        studio.session.publish(Reveal(editor=editor))


def _counts(user: Any, editor: Any, mark: str = "counts") -> str:
    """What ``editor``'s tab shows of its counts (``counts``), or of the focus its draw saw (``drawn``)."""
    (label,) = [
        el
        for el in panel_of(user, EDIT, binding(editor)).descendants()
        if isinstance(el, ui.label) and el.props.get("data-mark") == mark
    ]
    return label.text


async def _two(user: Any, studio: Any, open_shell: Any, editors: EditorLibrary) -> tuple[Any, Any]:
    """First and Second, each shown once; Second in front."""
    first, second = editors.editor("focus", "First"), editors.editor("focus", "Second")
    await open_shell()
    _reveal(user, studio, first)
    _reveal(user, studio, second)
    return first, second


async def test_an_editor_is_focused_before_it_first_draws(studio_user, studio, open_shell, editors):
    first = editors.editor("focus", "First")
    await open_shell()

    _reveal(studio_user, studio, first)

    assert _counts(studio_user, first, "drawn") == "drawn after 1"
    assert _counts(studio_user, first) == "focused 1 blurred 0"


async def test_an_editor_brought_back_is_focused_again(studio_user, studio, open_shell, editors):
    first, second = await _two(studio_user, studio, open_shell, editors)

    click_tab(studio_user, EDIT, binding(first))

    assert _counts(studio_user, first) == "focused 2 blurred 1"
    assert _counts(studio_user, second) == "focused 1 blurred 1"


async def test_an_editor_already_in_front_is_not_focused_again(studio_user, studio, open_shell, editors):
    _first, second = await _two(studio_user, studio, open_shell, editors)

    _reveal(studio_user, studio, second)
    click_tab(studio_user, EDIT, binding(second))

    assert _counts(studio_user, second) == "focused 1 blurred 0"


async def test_closing_the_tab_in_front_focuses_the_one_that_comes_forward(
    studio_user, studio, open_shell, editors
):
    first, second = await _two(studio_user, studio, open_shell, editors)
    button = close_button(studio_user, EDIT, binding(second))
    assert button is not None

    click(studio_user, button)

    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [binding(first)])
    assert _counts(studio_user, first) == "focused 2 blurred 1"


async def test_an_editor_whose_focus_fails_is_still_shown_and_its_error_is_recorded(
    studio_user, studio, open_shell, editors
):
    """The slot goes on: the editor is drawn, and the next tab still comes forward."""
    faulty, first = editors.editor("focus", "Faulty"), editors.editor("focus", "First")
    key = faulty.class_identity.registry_key
    ledger = get_error_ledger()
    since = ledger.current_seq
    await open_shell()

    _reveal(studio_user, studio, faulty)

    assert shown_in(studio_user, EDIT) == binding(faulty)
    assert [entry.registry_key for entry in ledger.query(since_seq=since, registry_key=key).entries] == [key]
    _reveal(studio_user, studio, first)
    assert shown_in(studio_user, EDIT) == binding(first)


async def test_an_editor_that_failed_to_build_is_not_blurred_when_it_leaves_the_front(
    studio_user, studio, open_shell, editors
):
    """Its tab stays, drawn by a fallback (``render_tab_into``); with no instance, no ``on_blur`` runs."""
    broken, first = editors.editor("focus", "Broken"), editors.editor("focus", "First")
    key = broken.class_identity.registry_key
    ledger = get_error_ledger()
    since = ledger.current_seq
    await open_shell()
    _reveal(studio_user, studio, broken)
    assert binding(broken) in tabs_in(studio_user, EDIT)

    _reveal(studio_user, studio, first)

    assert shown_in(studio_user, EDIT) == binding(first)
    recorded = [entry.operation for entry in ledger.query(since_seq=since, registry_key=key).entries]
    assert "Editor Blur" not in recorded, recorded
