"""The workspace layout: what a slot saves of itself, and what a page opened later shows of it.

The studio's real shell is drawn for a real session (``on_slot.py``). The layout is saved through
the session's real ``WorkspaceManager`` into the project's ``.haywire/workspace_state.json`` and
read back by a page opened for a new session (``open_page``), as a window opened later reads it.
The editors are a library of the test's own: a document editor (``Doc``) and two INFO tabs.

The expected values come from:

- ADR 0110: one workspace layout per project, saved on purpose;
- ``docs/architecture/studio/app-shell/app-shell-arch.md``: ``required`` editors are "always
  there, never closed";
- the docstrings of ``Slot.to_snapshot`` (``required`` editors and bindings with no file behind
  them are left out), ``Slot.populate_from_snapshot`` (``required`` editors are always injected,
  unknown keys are skipped, a stale ``active_key`` falls back to the first tab), ``Slot.set_size``
  (the drag's size is kept, so the next update sends it) and ``AppShell._on_slot_resize`` (a
  malformed report is ignored);
- ``RevealSignal.label``: a tab's label.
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
    click_tab,
    close_button,
    drag_resize,
    editor_library_in,
    panel_of,
    press,
    save_layout,
    saved_layout,
    shown_in,
    sized_box,
    tab_of,
    tabs_in,
    write_layout,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, send, shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ACTION, CONTEXT, EDIT, INFO, ASIDE = (
    SlotName.ACTION,
    SlotName.CONTEXT,
    SlotName.EDIT,
    SlotName.INFO,
    SlotName.ASIDE,
)

_LAYOUT = (
    EDITOR_PRELUDE
    + '''
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Doc")
class Doc(BaseEditor):
    """One tab per document, with the controls that mark it edited or new."""

    def draw(self, context, container):
        with container:
            mark("doc")
            ui.button("edit", on_click=lambda: self.wrapper.set_dirty(True, refresh=True)).props(
                "data-action=edit"
            )
            ui.button("new", on_click=lambda: self.wrapper.set_unsaved(True, refresh=True)).props(
                "data-action=new"
            )


@editor(default_slot=SlotName.INFO, opens=OpenBehavior.ON_CONTEXT, label="Output")
class Output(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("output")
'''
)

_PINNED = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, label="Pinned", order=1)
class Pinned(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("pinned")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("layout"), {"layout": _LAYOUT}
    ) as library:
        yield library


def _doc(editors: EditorLibrary) -> Any:
    return editors.editor("layout", "Doc")


def _reveal(
    user: Any, studio: Any, editor: Any, document: str | None = None, label: str | None = None
) -> None:
    """Publish a ``Reveal`` on the session, as a file browser or a menu entry does."""
    with user:
        studio.session.publish(Reveal(editor=editor, binding_id=document, label=label))


def _label(user: Any, slot: SlotName, tab: str) -> list[str]:
    return [el.text for el in tab_of(user, slot, tab).descendants() if isinstance(el, ui.label)]


def _saved(root: Any, slot: SlotName) -> dict[str, Any]:
    return saved_layout(root)[slot.value]


# =============================================================================
# Saving
# =============================================================================


async def test_a_saved_layout_holds_each_document_with_its_label_and_the_tab_in_front(
    studio_user, studio, open_shell, editors, tmp_path
):
    doc = _doc(editors)
    shell = await open_shell()
    _reveal(studio_user, studio, doc, "a.txt", label="A")
    _reveal(studio_user, studio, doc, "b.txt", label="B")

    save_layout(studio, shell)

    saved = _saved(tmp_path, EDIT)
    assert [(entry["binding_id"], entry["label"]) for entry in saved["editors"]] == [
        ("a.txt", "A"),
        ("b.txt", "B"),
    ]
    assert {entry["key"] for entry in saved["editors"]} == {doc.class_identity.registry_key}
    assert saved["active_key"] == binding(doc, "b.txt")


async def test_a_saved_layout_leaves_out_a_required_editor(
    studio_user, studio, editor_library, open_shell, editors, tmp_path
):
    """A ``required`` editor is injected on every page; the layout has nothing to keep of it."""
    pinned = editor_library({"pinned": _PINNED}).editor("pinned", "Pinned")
    shell = await open_shell()
    _reveal(studio_user, studio, _doc(editors), "a.txt")
    assert binding(pinned) in tabs_in(studio_user, EDIT)

    save_layout(studio, shell)

    assert [entry["key"] for entry in _saved(tmp_path, EDIT)["editors"]] == [
        _doc(editors).class_identity.registry_key
    ]


@pytest.mark.parametrize(("action", "kept"), [("edit", True), ("new", False)])
async def test_a_saved_layout_keeps_an_edited_document_and_leaves_out_one_never_saved(
    studio_user, studio, open_shell, editors, tmp_path, action, kept
):
    """A document never saved has no file to reopen; an edited one still has its file."""
    doc = _doc(editors)
    shell = await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a.txt")), action)
    save_layout(studio, shell)

    assert bool(_saved(tmp_path, EDIT)["editors"]) is kept


async def test_a_layout_saved_after_the_last_tab_closed_has_no_tab_in_front(
    studio_user, studio, open_shell, editors, tmp_path
):
    doc = _doc(editors)
    shell = await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    button = close_button(studio_user, EDIT, binding(doc, "a.txt"))
    assert button is not None
    click(studio_user, button)  # its handler is a coroutine the page runs
    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [])

    save_layout(studio, shell)

    assert _saved(tmp_path, EDIT)["active_key"] is None


# =============================================================================
# Opening a page later
# =============================================================================


async def test_a_page_opened_later_shows_the_saved_documents_their_labels_and_the_tab_in_front(
    studio_user, studio, open_shell, open_page, editors
):
    doc = _doc(editors)
    shell = await open_shell()
    _reveal(studio_user, studio, doc, "a.txt", label="A")
    _reveal(studio_user, studio, doc, "b.txt", label="B")
    click_tab(studio_user, EDIT, binding(doc, "a.txt"))
    save_layout(studio, shell)

    await open_page()

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt"), binding(doc, "b.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")
    assert _label(studio_user, EDIT, binding(doc, "b.txt")) == ["B"]


async def test_a_page_opened_later_always_has_the_required_editors(
    studio_user, editor_library, open_page, editors, tmp_path
):
    pinned = editor_library({"pinned": _PINNED}).editor("pinned", "Pinned")
    doc = _doc(editors)
    write_layout(
        tmp_path,
        {
            "edit": {
                "active_key": binding(doc, "a.txt"),
                "editors": [{"key": binding(doc), "binding_id": "a.txt"}],
            }
        },
    )

    await open_page()

    assert tabs_in(studio_user, EDIT) == [binding(pinned), binding(doc, "a.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")


async def test_a_page_opened_later_skips_an_editor_no_library_has_any_more(
    studio_user, open_page, editors, tmp_path
):
    doc = _doc(editors)
    write_layout(
        tmp_path,
        {
            "edit": {
                "editors": [
                    {"key": "haybale_gone.editor.Gone", "binding_id": "x.txt"},
                    {"key": binding(doc), "binding_id": "a.txt"},
                ]
            }
        },
    )

    await open_page()

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt")]


async def test_a_page_opened_later_shows_the_first_tab_when_the_saved_one_is_gone(
    studio_user, open_page, editors, tmp_path
):
    doc = _doc(editors)
    write_layout(
        tmp_path,
        {
            "edit": {
                "active_key": binding(doc, "gone.txt"),
                "editors": [
                    {"key": binding(doc), "binding_id": "a.txt"},
                    {"key": binding(doc), "binding_id": "b.txt"},
                ],
            }
        },
    )

    await open_page()

    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")


async def _fold_info(user: Any, studio: Any, editors: EditorLibrary) -> None:
    output = editors.editor("layout", "Output")
    _reveal(user, studio, output)
    click_tab(user, INFO, binding(output))


async def _collapse_context(user: Any, studio: Any, editors: EditorLibrary) -> None:
    active = shown_in(user, CONTEXT)
    assert active is not None
    click_tab(user, CONTEXT, active)


@pytest.mark.parametrize(
    ("slot", "close"), [(INFO, _fold_info), (CONTEXT, _collapse_context)], ids=["info", "context"]
)
async def test_a_folded_area_stays_folded_on_a_page_opened_later(
    studio_user, studio, open_shell, open_page, editors, slot, close
):
    shell = await open_shell()
    await close(studio_user, studio, editors)
    assert shown_in(studio_user, slot) is None
    save_layout(studio, shell)

    await open_page()

    assert shown_in(studio_user, slot) is None
    assert tabs_in(studio_user, slot), "the bar stays"


async def test_an_open_aside_stays_open_on_a_page_opened_later(
    studio_user, studio, open_shell, open_page, editors
):
    """The aside starts closed; a layout saved with it open opens it."""
    shell = await open_shell()
    click(studio_user, aside_toggle(studio_user))
    save_layout(studio, shell)

    await open_page()

    assert shown(sized_box(studio_user, ASIDE))


# =============================================================================
# Resizing
# =============================================================================

_SIZED = [(ACTION, "width"), (CONTEXT, "width"), (INFO, "height"), (ASIDE, "width")]


@pytest.mark.parametrize(("slot", "axis"), _SIZED, ids=[slot.value for slot, _ in _SIZED])
async def test_a_dragged_size_is_kept_and_saved(
    studio_user, studio, open_shell, editors, tmp_path, slot, axis
):
    """The browser has sized the box; the page keeps the size, so the next update sends it."""
    shell = await open_shell()

    drag_resize(studio_user, slot, 437)
    save_layout(studio, shell)

    assert sized_box(studio_user, slot).style[axis] == "437px"
    assert _saved(tmp_path, slot)["size"] == 437


@pytest.mark.parametrize(("slot", "axis"), _SIZED, ids=[slot.value for slot, _ in _SIZED])
async def test_a_saved_size_is_the_size_of_a_page_opened_later(
    studio_user, editors, open_page, tmp_path, slot, axis
):
    write_layout(
        tmp_path,
        {slot.value: {"size": 437, "editors": [{"key": binding(editors.editor("layout", "Output"))}]}},
    )

    await open_page()

    assert sized_box(studio_user, slot).style[axis] == "437px"


async def test_a_resize_report_whose_size_is_not_a_number_changes_no_size(
    studio_user, studio, open_shell, editors, tmp_path
):
    """The drag script reports ``{slot, size: int}``; anything else is malformed and ignored.

    A report the handler cannot read at all (no mapping, no size, an unknown slot) ends in an
    error NiceGUI's event dispatch catches, so the sizes stay either way; a size written as digits
    is the malformed report the handler could still take.
    """
    shell = await open_shell()
    save_layout(studio, shell)
    before = _saved(tmp_path, INFO)["size"]

    assert studio_user.client is not None
    send(studio_user, studio_user.client.layout, "hw-slot-resize", {"slot": INFO.value, "size": "437"})
    save_layout(studio, shell)

    assert _saved(tmp_path, INFO)["size"] == before
    assert sized_box(studio_user, INFO).style["height"] == f"{before}px"
