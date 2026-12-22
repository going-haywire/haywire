"""The Haystack editor's actions need the principal's tier: view lists, operate runs, edit does the rest.

The editor draws a control only for a tier that may use it, and each control checks the tier
again when it is clicked: authority is read live on every action, so a principal demoted while
the editor is drawn is refused at the next click (``SessionContext.can_access``, ADR 0027). A
macro document is a file in its library, so saving one needs admin (``docs/guides/security.md``).

The editor is the session's own, drawn in its slot on a page (``tests/haystack/real_haystack.py``),
over the session's real haystack and real files under ``tmp_path``; the tier is the access
provider's answer (``tier``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.ui.components.popup.popup import Popup
from tests.haystack.real_haystack import ADD, graph_file, make_runnable, open_haystack_editor, saved
from tests.ui.dialog_buttons import confirm
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _buttons(within: Any, icon: str) -> list[Any]:
    return [el for el in within.descendants() if isinstance(el, ui.button) and el.props.get("icon") == icon]


def _row(panel: Any, entry: Any) -> Any:
    test_id = f"haystack-entry:{entry.binding_id}"
    (row,) = [el for el in panel.descendants() if el.props.get("data-testid") == test_id]
    return row


def _header(panel: Any) -> Any:
    """The editor's header: the element above the list that holds the haystack's menu button."""
    (rows,) = [el for el in panel.descendants() if isinstance(el, ui.scroll_area)]
    assert rows.parent_slot is not None
    column = rows.parent_slot.parent
    return column.default_slot.children[0]


def _menu_items(button: Any) -> list[Any]:
    """The items of the menu ``button`` opens, in the order drawn (CS-V6: not by their words)."""
    return [el for el in button.descendants() if isinstance(el, ui.menu_item)]


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _open_popups(user: Any) -> list[Popup]:
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


def _refusals(user: Any) -> list[str]:
    return list(user.notify.messages)


# ---------------------------------------------------------------------------
# What each tier is shown
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "shown"), [(AccessTier.OPERATE, False), (AccessTier.EDIT, True)], ids=["operate", "edit"]
)
async def test_the_controls_that_edit_are_drawn_from_edit(studio_user, studio, haystack, tier, given, shown):
    """Operate is the highest tier below edit: the boundary. The unsaved mark stays at every tier."""
    entry = haystack.create_new()  # never saved, and the haystack has changed
    tier(given)

    panel = await open_haystack_editor(studio_user, studio)

    header, row = _header(panel), _row(panel, entry)
    assert bool(_buttons(header, hui.icon.save)) is shown
    assert bool(_buttons(header, "more_vert")) is shown
    assert bool(_buttons(row, hui.icon.save)) is shown
    assert bool(_buttons(row, "more_vert")) is shown
    assert bool(_buttons(panel, "add")) is shown
    assert [el for el in row.descendants() if "bg-amber-400" in el.classes], (
        "the row still shows it is unsaved"
    )


@pytest.mark.parametrize(
    ("given", "shown"), [(AccessTier.VIEW, False), (AccessTier.OPERATE, True)], ids=["view", "operate"]
)
async def test_start_is_drawn_from_operate(studio_user, studio, haystack, tmp_path, tier, given, shown):
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire")
    make_runnable(entry)
    tier(given)

    panel = await open_haystack_editor(studio_user, studio)

    assert bool(_buttons(_row(panel, entry), hui.icon.execution_start)) is shown


async def test_operate_starts_and_stops_a_graph_from_its_row(studio_user, studio, haystack, tmp_path, tier):
    """Start and stop, from operate.

    That a running graph's row has no menu is a characterization test: it is what the editor
    draws, and no page states it.
    """
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire")
    make_runnable(entry)
    tier(AccessTier.OPERATE)
    panel = await open_haystack_editor(studio_user, studio)

    (start,) = _buttons(_row(panel, entry), hui.icon.execution_start)
    _click(studio_user, start)
    try:
        assert entry.is_executing
        assert await eventually(lambda: _buttons(_row(panel, entry), hui.icon.execution_stop))
        assert not _buttons(_row(panel, entry), "more_vert"), "a running graph's row has no menu"

        (stop,) = _buttons(_row(panel, entry), hui.icon.execution_stop)
        _click(studio_user, stop)

        assert not entry.is_executing
    finally:
        entry.stop_execution()


# ---------------------------------------------------------------------------
# A control drawn for a tier the principal has since lost
# ---------------------------------------------------------------------------


def _row_save(user: Any, panel: Any, entry: Any) -> None:
    (save,) = _buttons(_row(panel, entry), hui.icon.save)
    _click(user, save)


def _row_menu(position: int) -> Callable[[Any, Any, Any], None]:
    """Click the item at ``position`` of the row's menu: Save, Save as, Save as Example, Rename, Remove."""

    def click(user: Any, panel: Any, entry: Any) -> None:
        (more,) = _buttons(_row(panel, entry), "more_vert")
        _click(user, _menu_items(more)[position])

    return click


def _add_menu(position: int) -> Callable[[Any, Any, Any], None]:
    """Click the item at ``position`` of the add bar's menu: New Graph, Load Graph."""

    def click(user: Any, panel: Any, _entry: Any) -> None:
        (add,) = _buttons(panel, "add")
        _click(user, _menu_items(add)[position])

    return click


def _header_save(user: Any, panel: Any, _entry: Any) -> None:
    (save,) = _buttons(_header(panel), hui.icon.save)
    _click(user, save)


def _header_menu(position: int) -> Callable[[Any, Any, Any], None]:
    """Click the item at ``position`` of the haystack's menu: Save As, Load, Rename."""

    def click(user: Any, panel: Any, _entry: Any) -> None:
        (more,) = _buttons(_header(panel), "more_vert")
        _click(user, _menu_items(more)[position])

    return click


_EDIT_CONTROLS = {
    "row-save": _row_save,
    "row-menu-save": _row_menu(0),
    "row-menu-save-as": _row_menu(1),
    "row-menu-save-as-example": _row_menu(2),
    "row-menu-rename": _row_menu(3),
    "row-menu-remove": _row_menu(4),
    "new-graph": _add_menu(0),
    "load-graph": _add_menu(1),
    "haystack-save": _header_save,
    "haystack-save-as": _header_menu(0),
    "haystack-load": _header_menu(1),
    "haystack-rename": _header_menu(2),
}


@pytest.fixture
async def drawn_for_edit(studio_user, studio, haystack, tmp_path) -> tuple[Any, Any]:
    """``(panel, entry)``: the editor drawn for an editor, over a loaded haystack ``hs1`` with changes.

    The entry is a saved graph with an unsaved edit, so its row shows every control there is.
    """
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD])
    haystack.save_haystack("hs1")
    haystack.save_haystack("hs2")  # Load lists what there is to load
    haystack.load_haystack("hs1")
    (node_id,) = entry.graph.node_wrappers
    assert entry.editor.set_property(node_id, "value_a", 3.0)
    haystack.create_new()  # the haystack has changed since it was saved
    assert await eventually(lambda: entry.unsaved)
    assert haystack.is_haystack_dirty
    panel = await open_haystack_editor(studio_user, studio)
    return panel, entry


@pytest.mark.parametrize("control", list(_EDIT_CONTROLS.values()), ids=list(_EDIT_CONTROLS))
async def test_a_control_drawn_for_edit_refuses_once_edit_is_lost(
    studio_user, haystack, tmp_path, tier, drawn_for_edit, control
):
    """Each control checks the tier itself: the one drawn before the demotion does nothing but say why."""
    panel, entry = drawn_for_edit
    on_disk = entry.path.read_text(encoding="utf-8")
    entries = haystack.all_entries()
    tier(AccessTier.OPERATE)

    control(studio_user, panel, entry)

    assert await eventually(lambda: _refusals(studio_user))
    (refusal,) = _refusals(studio_user)
    assert AccessTier.EDIT.value in refusal
    assert _open_popups(studio_user) == [], "no dialog opens"
    assert haystack.all_entries() == entries
    assert entry.unsaved
    assert entry.path.read_text(encoding="utf-8") == on_disk
    assert haystack.is_haystack_dirty
    assert sorted(haystack.list_haystacks()) == ["hs1", "hs2"]


@pytest.fixture
async def drawn_for_operate(studio_user, studio, haystack, tmp_path, tier) -> tuple[Any, Any]:
    """``(panel, entry)``: a runnable saved graph, in the editor drawn for an operator."""
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire")
    make_runnable(entry)
    tier(AccessTier.OPERATE)
    panel = await open_haystack_editor(studio_user, studio)
    return panel, entry


async def test_a_start_drawn_for_operate_refuses_once_operate_is_lost(studio_user, tier, drawn_for_operate):
    panel, entry = drawn_for_operate
    tier(AccessTier.VIEW)

    (start,) = _buttons(_row(panel, entry), hui.icon.execution_start)
    _click(studio_user, start)

    (refusal,) = _refusals(studio_user)
    assert AccessTier.OPERATE.value in refusal
    assert not entry.is_executing


async def test_a_stop_drawn_for_operate_refuses_once_operate_is_lost(
    studio_user, haystack, tier, drawn_for_operate
):
    panel, entry = drawn_for_operate
    (start,) = _buttons(_row(panel, entry), hui.icon.execution_start)
    _click(studio_user, start)
    try:
        assert await eventually(lambda: _buttons(_row(panel, entry), hui.icon.execution_stop))
        tier(AccessTier.VIEW)

        (stop,) = _buttons(_row(panel, entry), hui.icon.execution_stop)
        _click(studio_user, stop)

        (refusal,) = _refusals(studio_user)
        assert AccessTier.OPERATE.value in refusal
        assert entry.is_executing
    finally:
        entry.stop_execution()


# ---------------------------------------------------------------------------
# A macro document
# ---------------------------------------------------------------------------


@pytest.fixture
def edited_macro(haystack, tmp_path) -> tuple[Any, str]:
    """``(entry, text on disk)``: ``Blur``, open as a macro document, with a node added."""
    macro = haystack.open_macro(graph_file(tmp_path / "macros" / "Blur.hwm", [ADD]))
    on_disk = macro.path.read_text(encoding="utf-8")
    assert macro.editor.create_wrapper(ADD, position=(300.0, 0.0)) is not None
    assert macro.unsaved
    return macro, on_disk


async def test_an_editor_below_admin_is_refused_saving_a_macro(studio_user, studio, tier, edited_macro):
    macro, on_disk = edited_macro
    tier(AccessTier.EDIT)
    panel = await open_haystack_editor(studio_user, studio)

    _row_save(studio_user, panel, macro)

    (refusal,) = _refusals(studio_user)
    assert AccessTier.ADMIN.value in refusal
    assert macro.path.read_text(encoding="utf-8") == on_disk
    assert macro.unsaved


async def test_an_admin_saves_a_macro(studio_user, studio, tier, edited_macro):
    macro, on_disk = edited_macro
    tier(AccessTier.ADMIN)
    panel = await open_haystack_editor(studio_user, studio)

    _row_save(studio_user, panel, macro)

    assert macro.path.read_text(encoding="utf-8") != on_disk
    assert not macro.unsaved


# ---------------------------------------------------------------------------
# An editor saves
# ---------------------------------------------------------------------------


async def test_an_editor_saves_a_graph_as_a_new_file(studio_user, studio, haystack, tmp_path, tier):
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire")
    tier(AccessTier.EDIT)
    panel = await open_haystack_editor(studio_user, studio)

    _row_menu(1)(studio_user, panel, entry)
    (name,) = studio_user.find(marker="path-save-name").elements
    name.value = "b"
    await confirm(studio_user)

    assert (tmp_path / "graphs" / "b.haywire").is_file()
    assert entry.path == tmp_path / "graphs" / "b.haywire"


async def test_an_editor_saves_the_loaded_haystack_in_place(studio_user, studio, haystack, tmp_path, tier):
    from haybale_haystack import persistence

    saved(haystack, tmp_path / "graphs" / "a.haywire")
    haystack.save_haystack("hs1")
    before = persistence.haystack_path(tmp_path, "hs1").read_text(encoding="utf-8")
    saved(haystack, tmp_path / "graphs" / "b.haywire")
    assert haystack.is_haystack_dirty
    tier(AccessTier.EDIT)
    panel = await open_haystack_editor(studio_user, studio)

    _header_save(studio_user, panel, None)

    assert not haystack.is_haystack_dirty
    assert persistence.haystack_path(tmp_path, "hs1").read_text(encoding="utf-8") != before
    assert haystack.list_haystacks() == ["hs1"]


async def test_an_editor_saves_the_haystack_under_a_new_name(studio_user, studio, haystack, tmp_path, tier):
    saved(haystack, tmp_path / "graphs" / "a.haywire")
    tier(AccessTier.EDIT)
    panel = await open_haystack_editor(studio_user, studio)

    _header_menu(0)(studio_user, panel, None)
    (popup,) = _open_popups(studio_user)
    (name,) = [el for el in popup.descendants() if isinstance(el, ui.input)]
    name.value = "evening"
    await confirm(studio_user)

    assert haystack.list_haystacks() == ["evening"]
    assert not haystack.is_haystack_dirty
