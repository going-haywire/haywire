"""An editor's tab through its life: drawn, failing, marked, renamed, closed and reloaded.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editors are
a library of the test's own (``on_editor.py``): ``Doc`` (one tab per document, whose controls mark
it edited, rename it and close it, and which may refuse a close), and editors whose ``draw``,
``on_blur``, ``handle_close_request`` or constructor fails. They are opened by the ``Reveal`` the
session carries and clicked as the browser reports it. A reload rewrites an editor's module and
delivers the library file watcher's event (``reload_editors``). What the editor did is read off the
page, or off the error ledger for a failure.

The expected values come from:

- the docstrings of ``EditorWrapper``: ``draw`` renders "a minimal placeholder pointing the user
  to the error log" when the editor cannot be built, and an exception in ``draw()``, ``on_blur`` or
  ``handle_close_request`` "is recorded in the error ledger"; ``request_close``: if
  ``handle_close_request`` raises, "the close is allowed — better to lose veto than strand the
  user with an unclosable tab"; ``set_dirty``: "Lazy by default — the tab bar reads
  ``state.is_dirty`` on its next render"; ``force_close``: "Programmatic close. Skips the consent
  gate"; ``repayload``: "Update the disambiguator (and optional label) in place";
  ``_on_lifecycle_event``: a reload failure keeps "instance + class reference alive", and a reload
  swaps the class and the next draw builds the new one;
- ``EditorWrapperState.is_dirty``: the framework "clears it automatically on hot-reload class swap";
  ``is_unsaved``: "NOT cleared on hot-reload";
- ``BaseEditor.cleanup``: "Optional cleanup when the editor is permanently removed".
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import failures, reload_editors
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    click_tab,
    close_button,
    editor_library_in,
    has_dirty_marker,
    marks_in,
    panel_of,
    press,
    shown_in,
    tab_of,
    tabs_in,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_LIFE = (
    EDITOR_PRELUDE
    + """
#: What ``Doc.handle_close_request`` answers, the tabs it was asked for, and the tabs cleaned up.
ALLOW = [True]
ASKED = []
CLEANED = []


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Doc")
class Doc(BaseEditor):
    def draw(self, context, container):
        document = self.wrapper.editor_binding_id.split("::", 1)[1]
        with container:
            mark(f"doc:{document}")
            ui.button("edit", on_click=lambda: self.wrapper.set_dirty(True)).props("data-action=edit")
            ui.button(
                "rename", on_click=lambda: self.wrapper.repayload(f"{document}.2", new_label="Renamed")
            ).props("data-action=rename")
            ui.button("gone", on_click=self.wrapper.force_close).props("data-action=gone")

    async def handle_close_request(self):
        ASKED.append(self.wrapper.editor_binding_id)
        return ALLOW[0]

    def cleanup(self):
        CLEANED.append(self.wrapper.editor_binding_id)


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="DrawFails")
class DrawFails(BaseEditor):
    def draw(self, context, container):
        raise RuntimeError("draw failed")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="BlurFails")
class BlurFails(BaseEditor):
    def on_blur(self, context):
        raise RuntimeError("blur failed")

    def draw(self, context, container):
        with container:
            mark("blur-fails")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="AskFails")
class AskFails(BaseEditor):
    async def handle_close_request(self):
        raise RuntimeError("asking failed")

    def draw(self, context, container):
        with container:
            mark("ask-fails")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="BuildFails")
class BuildFails(BaseEditor):
    def __init__(self, wrapper):
        raise RuntimeError("cannot build")

    def draw(self, context, container):
        pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Plain")
class Plain(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("plain")
"""
)

_DRAFT = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Draft")
class Draft(BaseEditor):
    # Shows its version, and how often this editor drew (``data-drawn``).

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.drawn = 0

    def draw(self, context, container):
        self.drawn += 1
        with container:
            mark("{version}")
            ui.label(str(self.drawn)).props("data-drawn")
            ui.button("edit", on_click=lambda: self.wrapper.set_dirty(True, refresh=True)).props(
                "data-action=edit"
            )
            ui.button("new", on_click=lambda: self.wrapper.set_unsaved(True, refresh=True)).props(
                "data-action=new"
            )
"""
)

_LEAKY = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Leaky")
class Leaky(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("{version}")

    def cleanup(self):
        raise RuntimeError("cleanup failed")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("lifecycle"), {"life": _LIFE}) as library:
        yield library


@pytest.fixture(autouse=True)
def life(editors: EditorLibrary) -> Any:
    """The editors' module: ``Doc`` allows its close and was asked nothing, at the start of each test."""
    module = editors.module("life")
    module.ALLOW[0] = True
    module.ASKED.clear()
    module.CLEANED.clear()
    return module


def _cls(editors: EditorLibrary, name: str) -> Any:
    return editors.editor("life", name)


def _reveal(user: Any, studio: Any, editor: Any, document: str | None = None) -> None:
    with user:
        studio.session.publish(Reveal(editor=editor, binding_id=document))


def _close(user: Any, tab: str) -> None:
    button = close_button(user, EDIT, tab)
    assert button is not None, f"{tab} has no close button"
    click(user, button)


def _drawn(panel: ui.element) -> list[str]:
    """How often the editor drawn in ``panel`` drew, as ``Draft`` shows it."""
    return [el.text for el in panel.descendants() if isinstance(el, ui.label) and "data-drawn" in el.props]


def _labels(user: Any, tab: str) -> list[str]:
    return [el.text for el in tab_of(user, EDIT, tab).descendants() if isinstance(el, ui.label)]


# =============================================================================
# An editor that fails
# =============================================================================


async def test_an_editor_whose_draw_fails_keeps_its_tab_and_its_failure_is_recorded(
    studio_user, studio, open_shell, editors
):
    draw_fails = _cls(editors, "DrawFails")
    since = get_error_ledger().current_seq
    await open_shell()

    _reveal(studio_user, studio, draw_fails)

    assert shown_in(studio_user, EDIT) == binding(draw_fails)
    assert len(failures(since, draw_fails)) == 1


async def test_an_editor_whose_blur_fails_still_gives_way_and_its_failure_is_recorded(
    studio_user, studio, open_shell, editors
):
    blur_fails, plain = _cls(editors, "BlurFails"), _cls(editors, "Plain")
    await open_shell()
    _reveal(studio_user, studio, blur_fails)
    since = get_error_ledger().current_seq

    _reveal(studio_user, studio, plain)

    assert shown_in(studio_user, EDIT) == binding(plain)
    assert len(failures(since, blur_fails)) == 1


async def test_an_editor_whose_close_question_fails_is_closed_and_its_failure_is_recorded(
    studio_user, studio, open_shell, editors
):
    ask_fails = _cls(editors, "AskFails")
    await open_shell()
    _reveal(studio_user, studio, ask_fails)
    since = get_error_ledger().current_seq

    _close(studio_user, binding(ask_fails))

    assert await eventually(lambda: binding(ask_fails) not in tabs_in(studio_user, EDIT))
    assert len(failures(since, ask_fails)) == 1


async def test_an_editor_that_cannot_be_built_shows_a_placeholder_naming_it(
    studio_user, studio, open_shell, editors
):
    """The placeholder names the editor by its registry key, so its errors can be found."""
    build_fails = _cls(editors, "BuildFails")
    await open_shell()

    _reveal(studio_user, studio, build_fails)

    assert shown_in(studio_user, EDIT) == binding(build_fails)
    texts = [
        el.text
        for el in panel_of(studio_user, EDIT, binding(build_fails)).descendants()
        if isinstance(el, ui.label)
    ]
    assert [text for text in texts if build_fails.class_identity.registry_key in text]


# =============================================================================
# The tab's marker, label and close
# =============================================================================


async def test_an_edit_marked_without_a_repaint_shows_on_the_tab_at_the_bars_next_draw(
    studio_user, studio, open_shell, editors
):
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a")

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a")), "edit")
    assert not has_dirty_marker(studio_user, EDIT, binding(doc, "a"))

    _reveal(studio_user, studio, doc, "b")
    assert has_dirty_marker(studio_user, EDIT, binding(doc, "a"))


async def test_a_document_renamed_with_a_label_shows_the_label_on_its_tab(
    studio_user, studio, open_shell, editors
):
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a")

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a")), "rename")

    assert tabs_in(studio_user, EDIT)[-1:] == [binding(doc, "a.2")]
    assert _labels(studio_user, binding(doc, "a.2")) == ["Renamed"]


async def test_an_editor_that_closes_its_own_tab_is_not_asked(
    studio_user, studio, open_shell, editors, life
):
    """``force_close`` is for a tab whose data went away: the editor has decided already."""
    doc = _cls(editors, "Doc")
    life.ALLOW[0] = False
    await open_shell()
    _reveal(studio_user, studio, doc, "a")

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a")), "gone")

    assert binding(doc, "a") not in tabs_in(studio_user, EDIT)
    assert life.ASKED == []


async def test_a_closed_tabs_editor_is_cleaned_up_once(studio_user, studio, open_shell, editors, life):
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a")
    _reveal(studio_user, studio, doc, "b")

    _close(studio_user, binding(doc, "a"))

    assert await eventually(lambda: binding(doc, "a") not in tabs_in(studio_user, EDIT))
    assert life.CLEANED == [binding(doc, "a")]


# =============================================================================
# An editor reloaded while its tabs are open
# =============================================================================


async def test_a_reload_draws_the_new_editor_and_clears_an_edit_but_not_a_document_never_saved(
    studio_user, studio, open_shell, editor_library
):
    """The new editor starts with fresh content, but a reload gives a document no file."""
    library = editor_library({"draft": _DRAFT.replace("{version}", "v1")})
    draft = library.editor("draft", "Draft")
    await open_shell()
    for document, action in (("edited", "edit"), ("new", "new")):
        _reveal(studio_user, studio, draft, document)
        press(studio_user, panel_of(studio_user, EDIT, binding(draft, document)), action)
    assert has_dirty_marker(studio_user, EDIT, binding(draft, "edited"))

    with studio_user:
        reload_editors(library, "draft", _DRAFT.replace("{version}", "v2"))

    assert await eventually(lambda: marks_in(panel_of(studio_user, EDIT, binding(draft, "new"))) == ["v2"])
    click_tab(studio_user, EDIT, binding(draft, "edited"))
    assert marks_in(panel_of(studio_user, EDIT, binding(draft, "edited"))) == ["v2"]
    assert not has_dirty_marker(studio_user, EDIT, binding(draft, "edited"))
    assert has_dirty_marker(studio_user, EDIT, binding(draft, "new"))


async def test_a_reload_that_fails_keeps_the_tab_drawing_the_editor_it_had(
    studio_user, studio, open_shell, editor_library
):
    """The same editor draws again, with what it holds: its second draw, not a new editor's first."""
    library = editor_library({"draft": _DRAFT.replace("{version}", "v1")})
    draft = library.editor("draft", "Draft")
    await open_shell()
    _reveal(studio_user, studio, draft, "a")

    with studio_user:
        reload_editors(library, "draft", _DRAFT.replace("{version}", "v2") + "\ndef broken(:\n")

    assert tabs_in(studio_user, EDIT)[-1:] == [binding(draft, "a")]
    panel = panel_of(studio_user, EDIT, binding(draft, "a"))
    assert marks_in(panel) == ["v1"]
    assert await eventually(lambda: _drawn(panel) == ["2"])


async def test_a_reload_of_an_editor_whose_cleanup_fails_still_draws_the_new_one(
    studio_user, studio, open_shell, editor_library
):
    """Characterization: the old editor's failing ``cleanup`` is logged, and the reload goes on."""
    library = editor_library({"leaky": _LEAKY.replace("{version}", "v1")})
    leaky = library.editor("leaky", "Leaky")
    await open_shell()
    _reveal(studio_user, studio, leaky)

    with studio_user:
        reload_editors(library, "leaky", _LEAKY.replace("{version}", "v2"))

    assert await eventually(lambda: marks_in(panel_of(studio_user, EDIT, binding(leaky))) == ["v2"])
