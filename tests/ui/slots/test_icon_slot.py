"""The ACTION and CONTEXT slots: a rail of icons beside the editor in front.

As the studio's shell draws them.

The studio's real shell is drawn for a real session (``on_slot.py``); its icons are clicked as the
browser reports a click. The editors are a library of the test's own, one on the ACTION rail and
two on the CONTEXT rail, after the barn's (their ``order`` is the highest), scanned into the
session's editor registry once for the file.

The expected values come from:

- ``docs/architecture/studio/app-shell/app-shell-arch.md``: "ACTION (left) and CONTEXT (right)
  are icon slots: a bar of icons, one editor shown, the active icon collapses the area", and a
  reveal "opens a collapsed ... slot";
- the docstring of ``IconSlot``: clicking the active icon collapses the area, clicking any icon
  while collapsed re-expands it on that editor, there is no fold-toggle button, the bar stays while
  the area is hidden, and a reveal into a collapsed slot expands it "even when that editor was
  already the active one" (``Slot.reveal``); ``bar_place`` puts the ACTION rail before its area
  and the CONTEXT rail after it, with its indicator flipped to the side that faces the area;
- the design guide, §9.5: a divider is on the page only while the slot beside it is open (the
  shell's drag script, "dividers are only present in the DOM when their slot is visible");
- ``Slot._stamp_bar_item``: a rail icon's test id is ``slot-tab:<binding>`` (#379);
- ``BaseEditor.draw_tab`` and ``EditorWrapper.render_tab_into``: the editor draws its icon's
  interior, vertical in a rail.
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
    bar_of,
    binding,
    click_tab,
    editor_library_in,
    marks_in,
    panel_of,
    shown_in,
    slot_element,
    tab_of,
    tabs_in,
)
from tests.ui.widget.on_page import shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ACTION, CONTEXT = SlotName.ACTION, SlotName.CONTEXT

_RAILS = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.ACTION, label="Tools", icon="build", order=900)
class Tools(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("tools")


@editor(default_slot=SlotName.CONTEXT, label="Facts", icon="info", order=900)
class Facts(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("facts")


@editor(default_slot=SlotName.CONTEXT, label="Notes", icon="notes", order=901)
class Notes(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("notes")

    def draw_tab(self, context, *, orientation):
        mark(f"notes-icon:{orientation}")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("icon_slot"), {"rails": _RAILS}
    ) as library:
        yield library


def _tabs(editors: EditorLibrary) -> tuple[str, str, str]:
    """The bindings of Tools (ACTION), Facts and Notes (CONTEXT)."""
    return tuple(binding(editors.editor("rails", name)) for name in ("Tools", "Facts", "Notes"))  # type: ignore[return-value]


async def _on_facts(user: Any, open_shell: Any, editors: EditorLibrary) -> tuple[str, str]:
    """Open the shell and click the Facts icon, so CONTEXT shows Facts; return Facts' and Notes' bindings."""
    _tools, facts, notes = _tabs(editors)
    await open_shell()
    click_tab(user, CONTEXT, facts)
    assert shown_in(user, CONTEXT) == facts
    return facts, notes


def _divider_shown(user: Any, side: str) -> bool:
    """Whether the drag divider beside the ACTION (``left``) or CONTEXT (``right``) slot is on the page."""
    assert user.client is not None
    (divider,) = [el for el in user.client.elements.values() if f"hw-area-divider-{side}" in el.classes]
    return shown(divider)


async def test_each_editor_of_a_rail_has_an_icon_that_names_its_binding(studio_user, open_shell, editors):
    tools, facts, notes = _tabs(editors)
    await open_shell()

    assert tabs_in(studio_user, ACTION)[-1:] == [tools]
    assert tabs_in(studio_user, CONTEXT)[-2:] == [facts, notes]
    assert tab_of(studio_user, CONTEXT, facts).props["data-testid"] == f"slot-tab:{facts}"


async def test_an_editor_draws_its_own_icon(studio_user, open_shell, editors):
    _tools, _facts, notes = _tabs(editors)
    await open_shell()

    assert marks_in(tab_of(studio_user, CONTEXT, notes)) == ["notes-icon:vertical"]


async def test_the_action_rail_sits_before_its_area_and_the_context_rail_after_it(
    studio_user, open_shell, editors
):
    """The area is the box the drag script sizes, ``hw-slot-<slot>``; the rail holds the icons."""
    await open_shell()

    for slot, rail_first in ((ACTION, True), (CONTEXT, False)):
        row = slot_element(studio_user, slot)
        children = list(row)
        area = [child for child in children if child.props.get("id") == f"hw-slot-{slot.value}"]
        rail = [child for child in children if bar_of(studio_user, slot) in child.descendants()]
        assert len(area) == 1
        assert len(rail) == 1
        assert (children.index(rail[0]) < children.index(area[0])) is rail_first, slot


async def test_the_context_rails_indicator_faces_its_area(studio_user, open_shell, editors):
    """Quasar draws a vertical bar's indicator on its right edge; ``switch-indicator`` moves it left."""
    await open_shell()

    assert "switch-indicator" not in bar_of(studio_user, ACTION).props
    assert "switch-indicator" in bar_of(studio_user, CONTEXT).props


async def test_clicking_an_icon_shows_its_editor(studio_user, open_shell, editors):
    facts, notes = await _on_facts(studio_user, open_shell, editors)

    click_tab(studio_user, CONTEXT, notes)

    assert shown_in(studio_user, CONTEXT) == notes
    assert marks_in(panel_of(studio_user, CONTEXT, notes)) == ["notes"]
    assert _divider_shown(studio_user, "right")


async def test_clicking_the_icon_in_front_collapses_the_area_and_keeps_the_rail(
    studio_user, open_shell, editors
):
    facts, notes = await _on_facts(studio_user, open_shell, editors)

    click_tab(studio_user, CONTEXT, facts)

    assert shown_in(studio_user, CONTEXT) is None
    assert not _divider_shown(studio_user, "right")
    assert shown(bar_of(studio_user, CONTEXT))
    assert tabs_in(studio_user, CONTEXT)[-2:] == [facts, notes]


async def test_clicking_the_icon_in_front_of_a_collapsed_area_expands_it(studio_user, open_shell, editors):
    facts, _notes = await _on_facts(studio_user, open_shell, editors)
    click_tab(studio_user, CONTEXT, facts)

    click_tab(studio_user, CONTEXT, facts)

    assert shown_in(studio_user, CONTEXT) == facts
    assert _divider_shown(studio_user, "right")


async def test_clicking_another_icon_of_a_collapsed_area_expands_it_on_that_editor(
    studio_user, open_shell, editors
):
    facts, notes = await _on_facts(studio_user, open_shell, editors)
    click_tab(studio_user, CONTEXT, facts)

    click_tab(studio_user, CONTEXT, notes)

    assert shown_in(studio_user, CONTEXT) == notes
    assert _divider_shown(studio_user, "right")


async def test_the_action_rail_collapses_its_area_and_its_divider_too(studio_user, open_shell, editors):
    tools, _facts, _notes = _tabs(editors)
    await open_shell()
    click_tab(studio_user, ACTION, tools)
    assert shown_in(studio_user, ACTION) == tools

    click_tab(studio_user, ACTION, tools)

    assert shown_in(studio_user, ACTION) is None
    assert not _divider_shown(studio_user, "left")


async def test_a_reveal_of_the_editor_in_front_of_a_collapsed_area_expands_it(
    studio_user, studio, open_shell, editors
):
    facts, _notes = await _on_facts(studio_user, open_shell, editors)
    click_tab(studio_user, CONTEXT, facts)

    with studio_user:
        studio.session.publish(Reveal(editor=editors.editor("rails", "Facts")))

    assert shown_in(studio_user, CONTEXT) == facts
    assert _divider_shown(studio_user, "right")


async def test_a_rail_draws_no_fold_button(studio_user, open_shell, editors):
    """Collapse and expand are the icons' own: the rail holds the icons alone."""
    await open_shell()

    for slot in (ACTION, CONTEXT):
        holder = bar_of(studio_user, slot).parent_slot
        assert holder is not None
        rail = holder.parent
        assert not [el for el in rail.descendants() if isinstance(el, ui.button)], slot
