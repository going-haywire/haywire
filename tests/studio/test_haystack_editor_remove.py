"""Remove on a graph's row in the Haystack editor: it asks first, then takes the graph out of the haystack.

The graph's file stays on disk, its tab closes in every window, and a graph that was active is
active no more. The row's menu and the confirm dialog are clicked in the studio's real shell
(``real_shell.py``), over the session's real haystack and real files under ``tmp_path``.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_graph_editor.states.edit_state import EditState
from haybale_haystack.editors.haystack_editor import HaystackEditor
from haywire.core.signals import BroadcastClose, Reveal
from haywire.ui.components.popup.popup import Popup
from haywire.ui.editor.identity import SlotName
from tests.haystack.real_haystack import ADD, make_runnable, saved
from tests.studio.real_shell import binding, shown_in, shown_panel, tabs_in
from tests.ui.dialog_buttons import confirm, dismiss
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_HAYSTACK = binding(HaystackEditor)


async def _haystack_editor(user: Any, studio: Any, open_shell: Any) -> Any:
    """Open the studio, bring its Haystack editor into view, and return the panel it is drawn in."""
    await open_shell()
    studio.session.publish(Reveal(editor=HaystackEditor))
    assert await eventually(lambda: shown_in(user, SlotName.ACTION) == _HAYSTACK)
    return shown_panel(user, SlotName.ACTION)


def _row(panel: Any, entry: Any) -> Any:
    test_id = f"haystack-entry:{entry.binding_id}"
    (row,) = [el for el in panel.descendants() if el.props.get("data-testid") == test_id]
    return row


def _remove_item(panel: Any, entry: Any) -> Any:
    """The last item of the row's menu, Remove (CS-V6: found by its place, not its words)."""
    (more,) = [
        el
        for el in _row(panel, entry).descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == "more_vert"
    ]
    return [el for el in more.descendants() if isinstance(el, ui.menu_item)][-1]


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _open_popups(user: Any) -> list[Popup]:
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


async def _open_tab(user: Any, panel: Any, entry: Any) -> None:
    """Click the graph's row, as a user opens it: its tab in the edit area is shown, and it is active."""
    _click(user, _row(panel, entry))
    assert await eventually(lambda: shown_in(user, SlotName.EDIT) == binding(GraphEditor, entry.binding_id))


@pytest.fixture
def clean(haystack, tmp_path) -> Any:
    """A graph saved to ``graphs/a.haywire``, with nothing left to save."""
    return saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD])


@pytest.fixture(params=["clean", "unsaved-changes", "never-saved"])
async def any_graph(request, haystack, tmp_path) -> Any:
    """A graph of each kind the dialog asks about: saved, saved with changes since, never saved."""
    if request.param == "never-saved":
        return haystack.create_new()
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD])
    if request.param == "unsaved-changes":
        (node_id,) = entry.graph.node_wrappers
        assert entry.editor.set_property(node_id, "value_a", 3.0)
        assert await eventually(lambda: entry.unsaved)
    return entry


async def test_remove_asks_first_and_a_dismissal_keeps_the_graph(
    studio_user, studio, haystack, open_shell, any_graph
):
    """Even a saved graph asks: the user may have clicked the wrong row."""
    panel = await _haystack_editor(studio_user, studio, open_shell)

    _click(studio_user, _remove_item(panel, any_graph))

    assert len(_open_popups(studio_user)) == 1
    assert any_graph in haystack.all_entries()
    await dismiss(studio_user)
    assert any_graph in haystack.all_entries()


async def test_a_confirmed_remove_takes_the_graph_out_and_leaves_its_file(
    studio_user, studio, haystack, open_shell, clean
):
    on_disk = clean.path.read_text(encoding="utf-8")
    panel = await _haystack_editor(studio_user, studio, open_shell)

    _click(studio_user, _remove_item(panel, clean))
    await confirm(studio_user)

    assert clean not in haystack.all_entries()
    assert clean.path.read_text(encoding="utf-8") == on_disk
    assert await eventually(
        lambda: not [
            el
            for el in panel.descendants()
            if el.props.get("data-testid") == f"haystack-entry:{clean.binding_id}"
        ]
    )


async def test_removing_a_graph_closes_its_tab_in_every_window(studio_user, studio, open_shell, clean):
    """A tab on a graph the haystack no longer holds would edit a document nobody can save."""
    other_window: list[Any] = []
    studio.new_session().subscribe(BroadcastClose, other_window.append)
    panel = await _haystack_editor(studio_user, studio, open_shell)
    await _open_tab(studio_user, panel, clean)
    assert binding(GraphEditor, clean.binding_id) in tabs_in(studio_user, SlotName.EDIT)

    _click(studio_user, _remove_item(panel, clean))
    await confirm(studio_user)

    assert await eventually(
        lambda: binding(GraphEditor, clean.binding_id) not in tabs_in(studio_user, SlotName.EDIT)
    )
    assert [signal.binding_id for signal in other_window] == [clean.binding_id]


async def test_removing_the_active_graph_leaves_no_graph_active(studio_user, studio, open_shell, clean):
    """Every editor that follows the active graph would otherwise keep drawing the removed one."""
    panel = await _haystack_editor(studio_user, studio, open_shell)
    await _open_tab(studio_user, panel, clean)
    edit_state = studio.session.context.data[EditState]
    assert edit_state.active_graph is clean.graph

    _click(studio_user, _remove_item(panel, clean))
    await confirm(studio_user)

    assert edit_state.active_graph is None
    assert edit_state.active_graph_path is None


async def test_removing_another_graph_keeps_the_active_one(
    studio_user, studio, haystack, tmp_path, open_shell, clean
):
    other = saved(haystack, tmp_path / "graphs" / "b.haywire")
    panel = await _haystack_editor(studio_user, studio, open_shell)
    await _open_tab(studio_user, panel, clean)

    _click(studio_user, _remove_item(panel, other))
    await confirm(studio_user)

    assert other not in haystack.all_entries()
    assert studio.session.context.data[EditState].active_graph is clean.graph


# ---------------------------------------------------------------------------
# A menu drawn before the graph changed
#
# Between a start elsewhere (another window, an agent) and the redraw its caller announces after
# it, the browser can still send a click on the row's menu as it was drawn. The test makes that
# moment by starting through the haystack, which announces nothing itself. The click is refused,
# and nothing asks. A graph removed elsewhere takes its row with it at once: its menu can't be
# clicked any more.
# ---------------------------------------------------------------------------


async def test_a_graph_started_since_its_menu_was_drawn_is_not_removed(
    studio_user, studio, haystack, open_shell, clean
):
    """Removing a running graph would leave its run going with no row to stop it from."""
    make_runnable(clean)
    panel = await _haystack_editor(studio_user, studio, open_shell)
    remove = _remove_item(panel, clean)
    assert haystack.start_execution(clean).ok
    try:
        _click(studio_user, remove)

        assert studio_user.notify.messages
        assert _open_popups(studio_user) == []
        assert clean in haystack.all_entries()
    finally:
        clean.stop_execution()
