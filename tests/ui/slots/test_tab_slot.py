"""The EDIT and INFO slots: a bar of tabs over the editor in front, as the studio's shell draws them.

The studio's real shell is drawn for a real session (``on_slot.py``). Its tabs are opened by the
``Reveal`` and ``Close`` the session carries, and clicked, closed and edited as the browser reports
it. The editors are a library of the test's own, scanned into the session's editor registry once
for the file: a document editor (``Doc``, one tab per document), a second one (``Outline``), a
single tab (``Notes``) and one that may refuse to close (``Guarded``).

The expected values come from:

- ``docs/architecture/studio/app-shell/app-shell-arch.md``: a reveal "finds or adds the tab there,
  makes it active and opens a collapsed, folded or closed slot"; ``Close`` "closes every tab with
  its binding id in this session"; ``OpenBehavior`` says which editor gets a close button;
- the design guide, §9.7: clicking the active INFO tab folds the area and the divider above it,
  clicking any tab while folded unfolds it, the tab bar stays, and there is no fold button;
- the docstrings of ``Slot`` (``reveal``, ``close_binding``, ``repayload``, ``_stamp_bar_item``,
  ``_create_panel``, ``_render_area_contents``: "switching toggles visibility ... rather than
  clearing and re-rendering"), ``TabSlot`` (the dirty marker for "either flag"),
  ``RevealSignal.label`` ("used only when the reveal creates a new tab") and
  ``BaseEditor.handle_close_request`` (a veto keeps the tab);
- ``_panel_names``' comment: a re-keyed tab keeps its panel, since a new name mounts a fresh canvas.

Which tab comes forward when the tab in front closes is a characterization, said so there.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.signals import Close, Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    bar_of,
    binding,
    click_tab,
    close_button,
    editor_library_in,
    has_dirty_marker,
    marks_in,
    panel_of,
    press,
    shown_in,
    slot_element,
    tab_of,
    tabs_in,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, shown, type_text

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT, INFO = SlotName.EDIT, SlotName.INFO

_TABS = (
    EDITOR_PRELUDE
    + '''
#: What ``Guarded.handle_close_request`` answers, and the tabs it was asked for.
ALLOW = [True]
ASKED = []


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Doc")
class Doc(BaseEditor):
    """One tab per document: it draws the document's id, a field, and the controls a document has."""

    def draw(self, context, container):
        document = self.wrapper.editor_binding_id.split("::", 1)[1]
        with container:
            mark(f"doc:{document}")
            ui.input().props("data-field=text")
            ui.button("edit", on_click=lambda: self.wrapper.set_dirty(True, refresh=True)).props(
                "data-action=edit"
            )
            ui.button("new", on_click=lambda: self.wrapper.set_unsaved(True, refresh=True)).props(
                "data-action=new"
            )
            ui.button("save as", on_click=lambda: self.wrapper.repayload(f"{document}.saved")).props(
                "data-action=save-as"
            )


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Outline")
class Outline(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("outline")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Notes")
class Notes(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("notes")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Guarded")
class Guarded(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("guarded")

    async def handle_close_request(self):
        ASKED.append(self.wrapper.editor_binding_id)
        return ALLOW[0]


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Leaky")
class Leaky(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("leaky")

    def cleanup(self):
        raise RuntimeError("cleanup failed")


@editor(default_slot=SlotName.INFO, opens=OpenBehavior.ON_CONTEXT, label="Output")
class Output(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("output")


@editor(default_slot=SlotName.INFO, opens=OpenBehavior.ON_CONTEXT, label="Trace")
class Trace(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("trace")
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


@editor(default_slot=SlotName.EDIT, label="Later", order=2)
class Later(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("later")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("tab_slot"), {"tabs": _TABS}) as library:
        yield library


@pytest.fixture(autouse=True)
def guard(editors: EditorLibrary) -> Any:
    """``Guarded`` allows its close and was asked nothing, at the start of each test."""
    module = editors.module("tabs")
    module.ALLOW[0] = True
    module.ASKED.clear()
    return module


def _cls(editors: EditorLibrary, name: str) -> Any:
    return editors.editor("tabs", name)


def _reveal(
    user: Any, studio: Any, editor: Any, document: str | None = None, label: str | None = None
) -> None:
    """Publish a ``Reveal`` on the session, as a file browser or a menu entry does."""
    with user:
        studio.session.publish(Reveal(editor=editor, binding_id=document, label=label))


def _close(user: Any, slot: SlotName, tab: str) -> None:
    """Click the close button of the tab ``tab``; its handler is a coroutine the page runs."""
    button = close_button(user, slot, tab)
    assert button is not None, f"{tab} has no close button"
    click(user, button)


def _label(user: Any, slot: SlotName, tab: str) -> list[str]:
    return [el.text for el in tab_of(user, slot, tab).descendants() if isinstance(el, ui.label)]


# =============================================================================
# Opening and bringing forward
# =============================================================================


async def test_a_reveal_opens_a_tab_for_its_document_and_shows_it(studio_user, studio, open_shell, editors):
    doc = _cls(editors, "Doc")
    await open_shell()

    _reveal(studio_user, studio, doc, "a.txt", label="a.txt")

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")
    assert marks_in(panel_of(studio_user, EDIT, binding(doc, "a.txt"))) == ["doc:a.txt"]
    assert _label(studio_user, EDIT, binding(doc, "a.txt")) == ["a.txt"]


async def test_a_reveal_of_an_open_document_shows_its_tab_and_opens_no_second(
    studio_user, studio, open_shell, editors
):
    """The label of a reveal names only a tab it creates."""
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt", label="a.txt")
    _reveal(studio_user, studio, doc, "b.txt", label="b.txt")

    _reveal(studio_user, studio, doc, "a.txt", label="renamed")

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt"), binding(doc, "b.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")
    assert _label(studio_user, EDIT, binding(doc, "a.txt")) == ["a.txt"]


async def test_clicking_a_documents_tab_shows_that_document(studio_user, studio, open_shell, editors):
    """Two documents of one editor are two tabs, each known by its document."""
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    _reveal(studio_user, studio, doc, "b.txt")

    click_tab(studio_user, EDIT, binding(doc, "a.txt"))

    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt")
    assert marks_in(panel_of(studio_user, EDIT, binding(doc, "a.txt"))) == ["doc:a.txt"]


async def test_a_tab_never_shown_has_drawn_nothing_until_it_is_shown(
    studio_user, studio, editor_library, open_shell
):
    """A page draws only the editor in front; another draws the first time it comes forward."""
    library = editor_library({"pinned": _PINNED})
    pinned, later = library.editor("pinned", "Pinned"), library.editor("pinned", "Later")
    await open_shell()
    assert shown_in(studio_user, EDIT) == binding(pinned)
    assert marks_in(panel_of(studio_user, EDIT, binding(later))) == []

    click_tab(studio_user, EDIT, binding(later))

    assert marks_in(panel_of(studio_user, EDIT, binding(later))) == ["later"]


async def test_a_tab_brought_back_still_holds_what_the_user_typed(studio_user, studio, open_shell, editors):
    """Switching shows another panel and draws nothing again: a redraw would empty the field."""
    doc, notes = _cls(editors, "Doc"), _cls(editors, "Notes")
    await open_shell()
    _reveal(studio_user, studio, notes)
    _reveal(studio_user, studio, doc, "a.txt")
    (field,) = [
        el
        for el in panel_of(studio_user, EDIT, binding(doc, "a.txt")).descendants()
        if isinstance(el, ui.input)
    ]
    type_text(studio_user, field, "draft")

    click_tab(studio_user, EDIT, binding(notes))
    click_tab(studio_user, EDIT, binding(doc, "a.txt"))

    (field_after,) = [
        el
        for el in panel_of(studio_user, EDIT, binding(doc, "a.txt")).descendants()
        if isinstance(el, ui.input)
    ]
    assert field_after is field
    assert field_after.value == "draft"


async def test_a_slot_with_no_tab_shows_no_editor_and_says_so(studio_user, studio, open_shell, editors):
    await open_shell()

    assert tabs_in(studio_user, EDIT) == []
    assert shown_in(studio_user, EDIT) is None
    (area,) = [el for el in slot_element(studio_user, EDIT).descendants() if isinstance(el, ui.tab_panels)]
    assert [el for el in area.descendants() if isinstance(el, ui.label)], "the area says it holds no editor"


# =============================================================================
# Closing
# =============================================================================


async def test_a_tab_that_always_opens_has_no_close_button(
    studio_user, studio, editor_library, open_shell, editors
):
    """``required`` editors are "always there, never closed"; ``on_context`` and ``on_payload`` close."""
    pinned = editor_library({"pinned": _PINNED}).editor("pinned", "Pinned")
    doc, notes = _cls(editors, "Doc"), _cls(editors, "Notes")
    await open_shell()
    _reveal(studio_user, studio, notes)
    _reveal(studio_user, studio, doc, "a.txt")

    assert close_button(studio_user, EDIT, binding(pinned)) is None
    assert close_button(studio_user, EDIT, binding(notes)) is not None
    assert close_button(studio_user, EDIT, binding(doc, "a.txt")) is not None


@pytest.mark.parametrize(
    ("closed", "forward"),
    [("b.txt", "c.txt"), ("c.txt", "b.txt")],
    ids=["the-next-tab", "the-previous-tab-when-it-was-last"],
)
async def test_closing_the_tab_in_front_brings_its_neighbour_forward(
    studio_user, studio, open_shell, editors, closed: str, forward: str
):
    """A characterization: the tab that takes the closed one's place, or the one before it if none does."""
    doc = _cls(editors, "Doc")
    await open_shell()
    for document in ("a.txt", "b.txt", "c.txt"):
        _reveal(studio_user, studio, doc, document)
    click_tab(studio_user, EDIT, binding(doc, closed))

    _close(studio_user, EDIT, binding(doc, closed))

    assert await eventually(lambda: binding(doc, closed) not in tabs_in(studio_user, EDIT))
    assert shown_in(studio_user, EDIT) == binding(doc, forward)
    assert marks_in(panel_of(studio_user, EDIT, binding(doc, forward))) == [f"doc:{forward}"]


async def test_closing_the_last_tab_leaves_the_slot_showing_no_editor(
    studio_user, studio, open_shell, editors
):
    notes = _cls(editors, "Notes")
    await open_shell()
    _reveal(studio_user, studio, notes)

    _close(studio_user, EDIT, binding(notes))

    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [])
    assert shown_in(studio_user, EDIT) is None


async def test_an_editor_that_refuses_its_close_keeps_its_tab(
    studio_user, studio, open_shell, editors, guard
):
    guarded = _cls(editors, "Guarded")
    guard.ALLOW[0] = False
    await open_shell()
    _reveal(studio_user, studio, guarded)

    _close(studio_user, EDIT, binding(guarded))

    assert await eventually(lambda: guard.ASKED == [binding(guarded)])
    assert tabs_in(studio_user, EDIT) == [binding(guarded)]
    assert shown_in(studio_user, EDIT) == binding(guarded)


async def test_an_editor_that_allows_its_close_is_asked_and_closed(
    studio_user, studio, open_shell, editors, guard
):
    guarded = _cls(editors, "Guarded")
    await open_shell()
    _reveal(studio_user, studio, guarded)

    _close(studio_user, EDIT, binding(guarded))

    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [])
    assert guard.ASKED == [binding(guarded)]


async def test_an_editor_whose_cleanup_fails_still_closes(studio_user, studio, open_shell, editors):
    """Characterization: the failure is logged, and the tab goes as any other does."""
    leaky, notes = _cls(editors, "Leaky"), _cls(editors, "Notes")
    await open_shell()
    _reveal(studio_user, studio, notes)
    _reveal(studio_user, studio, leaky)

    _close(studio_user, EDIT, binding(leaky))

    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [binding(notes)])
    assert shown_in(studio_user, EDIT) == binding(notes)


async def test_close_closes_every_tab_of_its_document_and_no_other(studio_user, studio, open_shell, editors):
    doc, outline = _cls(editors, "Doc"), _cls(editors, "Outline")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    _reveal(studio_user, studio, outline, "a.txt")
    _reveal(studio_user, studio, doc, "b.txt")

    with studio_user:
        studio.session.publish(Close(binding_id="a.txt"))

    assert tabs_in(studio_user, EDIT) == [binding(doc, "b.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "b.txt")


# =============================================================================
# What a tab shows
# =============================================================================


@pytest.mark.parametrize("action", ["edit", "new"], ids=["edited", "never-saved"])
async def test_a_document_with_work_to_lose_shows_the_marker_on_its_tab(
    studio_user, studio, open_shell, editors, action: str
):
    """Edited, or never saved: either way closing it would lose work."""
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    _reveal(studio_user, studio, doc, "b.txt")
    assert not has_dirty_marker(studio_user, EDIT, binding(doc, "b.txt"))

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "b.txt")), action)

    assert has_dirty_marker(studio_user, EDIT, binding(doc, "b.txt"))
    assert not has_dirty_marker(studio_user, EDIT, binding(doc, "a.txt"))


async def test_each_tab_and_its_panel_carry_its_binding_whole(studio_user, studio, open_shell, editors):
    """A scripted client finds a tab by ``slot-tab:<binding>`` (#379); the key listener reads the panel's.

    A document id with a space and quotes stays whole: the props are set as values, not parsed.
    """
    doc = _cls(editors, "Doc")
    document = """my "a" b's.txt"""
    await open_shell()

    _reveal(studio_user, studio, doc, document)

    assert (
        tab_of(studio_user, EDIT, binding(doc, document)).props["data-testid"]
        == f"slot-tab:{binding(doc, document)}"
    )
    panel = panel_of(studio_user, EDIT, binding(doc, document))
    assert panel.props["data-hw-editor"] == doc.class_identity.registry_key


# =============================================================================
# A document saved under another id
# =============================================================================


async def test_a_document_saved_under_another_id_keeps_its_tab_and_its_panel(
    studio_user, studio, open_shell, editors
):
    """The panel keeps its name, so the client keeps what it mounted: a new name mounts a fresh canvas."""
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    panel = panel_of(studio_user, EDIT, binding(doc, "a.txt"))
    name = panel.props["name"]

    press(studio_user, panel, "save-as")

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt.saved")]
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt.saved")
    assert panel_of(studio_user, EDIT, binding(doc, "a.txt.saved")) is panel
    assert panel.props["name"] == name
    assert marks_in(panel) == ["doc:a.txt"]


async def test_a_document_saved_under_another_id_is_shown_and_closed_by_it(
    studio_user, studio, open_shell, editors
):
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt")
    _reveal(studio_user, studio, doc, "b.txt")
    click_tab(studio_user, EDIT, binding(doc, "a.txt"))
    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a.txt")), "save-as")
    click_tab(studio_user, EDIT, binding(doc, "b.txt"))

    click_tab(studio_user, EDIT, binding(doc, "a.txt.saved"))
    assert shown_in(studio_user, EDIT) == binding(doc, "a.txt.saved")

    with studio_user:
        studio.session.publish(Close(binding_id="a.txt.saved"))
    assert tabs_in(studio_user, EDIT) == [binding(doc, "b.txt")]
    assert shown_in(studio_user, EDIT) == binding(doc, "b.txt")
    stale = binding(doc, "a.txt.saved")
    area = slot_element(studio_user, EDIT).descendants()
    left = [el for el in area if el.props.get("data-hw-binding") == stale]
    assert not left, "the closed tab's panel is gone from the page"


async def test_saving_under_the_id_of_another_open_tab_changes_nothing(
    studio_user, studio, open_shell, editors
):
    """Two tabs never share an id: the slot refuses the second."""
    doc = _cls(editors, "Doc")
    await open_shell()
    _reveal(studio_user, studio, doc, "a.txt.saved")
    _reveal(studio_user, studio, doc, "a.txt")

    press(studio_user, panel_of(studio_user, EDIT, binding(doc, "a.txt")), "save-as")

    assert tabs_in(studio_user, EDIT) == [binding(doc, "a.txt.saved"), binding(doc, "a.txt")]


# =============================================================================
# The INFO slot folds
# =============================================================================


def _divider_shown(user: Any) -> bool:
    """Whether the drag divider above the INFO slot is on the page (``hw-area-vdivider``)."""
    assert user.client is not None
    (divider,) = [el for el in user.client.elements.values() if "hw-area-vdivider" in el.classes]
    return shown(divider)


async def _info_with_two_tabs(
    user: Any, studio: Any, open_shell: Any, editors: EditorLibrary
) -> tuple[str, str]:
    output, trace = _cls(editors, "Output"), _cls(editors, "Trace")
    await open_shell()
    _reveal(user, studio, trace)
    _reveal(user, studio, output)
    return binding(output), binding(trace)


async def test_clicking_the_info_tab_in_front_folds_the_area_and_again_unfolds_it(
    studio_user, studio, open_shell, editors
):
    output, _trace = await _info_with_two_tabs(studio_user, studio, open_shell, editors)
    tabs = tabs_in(studio_user, INFO)

    click_tab(studio_user, INFO, output)
    assert shown_in(studio_user, INFO) is None
    assert not _divider_shown(studio_user)
    assert tabs_in(studio_user, INFO) == tabs
    assert shown(bar_of(studio_user, INFO))

    click_tab(studio_user, INFO, output)
    assert shown_in(studio_user, INFO) == output
    assert _divider_shown(studio_user)


async def test_clicking_another_info_tab_shows_it_and_keeps_the_area_open(
    studio_user, studio, open_shell, editors
):
    _output, trace = await _info_with_two_tabs(studio_user, studio, open_shell, editors)

    click_tab(studio_user, INFO, trace)

    assert shown_in(studio_user, INFO) == trace
    assert _divider_shown(studio_user)


async def test_clicking_another_info_tab_while_folded_unfolds_on_it(
    studio_user, studio, open_shell, editors
):
    output, trace = await _info_with_two_tabs(studio_user, studio, open_shell, editors)
    click_tab(studio_user, INFO, output)

    click_tab(studio_user, INFO, trace)

    assert shown_in(studio_user, INFO) == trace
    assert _divider_shown(studio_user)


async def test_a_reveal_into_a_folded_info_slot_unfolds_it(studio_user, studio, open_shell, editors):
    output, _trace = await _info_with_two_tabs(studio_user, studio, open_shell, editors)
    click_tab(studio_user, INFO, output)

    _reveal(studio_user, studio, _cls(editors, "Output"))

    assert shown_in(studio_user, INFO) == output
    assert _divider_shown(studio_user)


async def test_the_info_bar_holds_no_fold_button(studio_user, studio, open_shell, editors):
    """The tab in front is the fold control: the bar's only buttons close tabs."""
    await _info_with_two_tabs(studio_user, studio, open_shell, editors)

    in_bar = [el for el in bar_of(studio_user, INFO).descendants() if isinstance(el, ui.button)]

    assert in_bar
    assert all("hw-tab-close" in el.classes for el in in_bar)
