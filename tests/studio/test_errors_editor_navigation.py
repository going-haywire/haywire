"""From an error in the Errors editor to what it names: its component's source, its file, its node.

Each row of the Errors editor has a right-click menu; an error that names a component, a source
file or a node in a graph offers to show it, and its details popup offers to open its file. The
component source viewer and the code editor both need admin, so below admin neither is offered
(``docs/guides/security.md`` §9, #657). Showing a node needs no more than viewing.

The errors are recorded in the process's real error ledger and deleted after the test; the
Errors editor is the one in the info slot of the studio's real shell (``real_shell.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_graph_editor.states.edit_state import EditState
from haybale_studio.editors.code_editor import CodeEditor
from haybale_studio.editors.component_source_editor import ComponentSourceEditor
from haybale_studio.editors.errors_editor import ErrorsEditor
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.errors.haywire_exception import HaywireException
from haywire.core.errors.ledger import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.components.popup.popup import Popup
from haywire.ui.editor.identity import SlotName
from tests.haystack.real_haystack import ADD, saved
from tests.studio.real_shell import binding, shown_in, shown_panel, tabs_in
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def logged() -> Iterator[Callable[..., HaywireException]]:
    """Record an error in the ledger: ``logged(registry_key=..., filename=..., ...)``; deleted after.

    Each has a message of its own, so the ledger merges it with no other.
    """
    recorded: list[HaywireException] = []

    def record(registry_key: str | None = None, **locator: Any) -> HaywireException:
        error = HaywireException.create(f"failed {uuid.uuid4().hex}", registry_key=registry_key)
        if locator:
            error.enrich(**locator)
        get_error_ledger().record(error)
        recorded.append(error)
        return error

    yield record
    for error in recorded:
        get_error_ledger().delete(error.ledger_seq)


async def _errors_editor(user: Any, studio: Any, open_shell: Any) -> Any:
    """Open the studio and bring its Errors editor into view; return the panel it is drawn in."""
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=ErrorsEditor))
    assert await eventually(lambda: shown_in(user, SlotName.INFO) == binding(ErrorsEditor))
    return shown_panel(user, SlotName.INFO)


def _menu(panel: Any, error: HaywireException) -> list[Any]:
    """The items of the right-click menu on ``error``'s row, in the order drawn (CS-V6: not by their words).

    Show details comes first and Mark seen and Delete last; between them, what the error offers to show.
    """
    (row,) = [
        el
        for el in panel.descendants()
        if isinstance(el, ui.row)
        and any(isinstance(c, ui.label) and c.text == error.message for c in el.descendants())
    ]
    (menu,) = [el for el in row.descendants() if isinstance(el, ui.context_menu)]
    return [el for el in menu.descendants() if isinstance(el, ui.menu_item)]


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _shown_file(path: Any) -> str:
    return binding(CodeEditor, str(path))


async def test_open_component_shows_the_components_source(studio_user, studio, open_shell, logged):
    error = logged(registry_key=ADD)
    panel = await _errors_editor(studio_user, studio, open_shell)

    _details, open_component, *_triage = _menu(panel, error)
    _click(studio_user, open_component)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentSourceEditor)
    )
    assert studio.session.context.active_component == ADD
    (source,) = [
        el
        for el in shown_panel(studio_user, SlotName.CONTEXT).descendants()
        if isinstance(el, ui.codemirror)
    ]
    assert "class AddFloatProbeNode" in source.value


async def test_open_file_opens_it_in_the_code_editor(studio_user, studio, open_shell, logged, tmp_path):
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")
    error = logged(filename=str(path), line_number=1)
    panel = await _errors_editor(studio_user, studio, open_shell)

    _details, open_file, *_triage = _menu(panel, error)
    _click(studio_user, open_file)

    assert await eventually(lambda: tabs_in(studio_user, SlotName.EDIT) == [_shown_file(path)])
    assert studio.session.context.active_file == path


async def test_reveal_in_graph_selects_the_errors_node(
    studio_user, studio, haystack, open_shell, logged, tmp_path
):
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD, ADD])
    _first, node = entry.graph.node_wrappers
    error = logged(graph_id=entry.graph.graph_id, node_id=node)
    panel = await _errors_editor(studio_user, studio, open_shell)

    _details, reveal, *_triage = _menu(panel, error)
    _click(studio_user, reveal)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.EDIT) == binding(GraphEditor, entry.binding_id)
    )
    edit_state = studio.session.context.data[EditState]
    assert await eventually(
        lambda: edit_state.active_node is not None and edit_state.active_node.node_id == node
    )


@pytest.mark.parametrize(
    ("given", "offered"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)], ids=["edit", "admin"]
)
async def test_open_file_and_component_are_offered_from_admin(
    studio_user, studio, open_shell, logged, tier, tmp_path, given, offered
):
    """Both open an editor that needs admin (#657): below it, the items would open nothing."""
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")
    error = logged(registry_key=ADD, filename=str(path), line_number=1)
    tier(given)

    panel = await _errors_editor(studio_user, studio, open_shell)

    # The two open items come on top of the three every row has.
    assert len(_menu(panel, error)) == (5 if offered else 3)


def _popup_buttons(user: Any, icon: str) -> list[Any]:
    """The open details popup's buttons showing ``icon``."""
    (popup,) = [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]
    return [el for el in popup.descendants() if isinstance(el, ui.button) and el.props.get("icon") == icon]


def _open_in_studio(user: Any) -> list[Any]:
    """The details popup's button that opens its file in the studio (the source icon), if it has one."""
    return _popup_buttons(user, hui.icon.node_source)


def _with_source(logged: Any, path: Any) -> HaywireException:
    """An error raised on line 1 of ``path``, with the source around it, as a node's failure is logged.

    The popup draws the file's row, and its buttons, under the source.
    """
    path.write_text("x = 1\n", encoding="utf-8")
    return logged(filename=str(path), line_number=1, source_context=[(1, "x = 1")])


async def test_the_details_open_the_errors_file_in_the_studio(
    studio_user, studio, open_shell, logged, tmp_path
):
    path = tmp_path / "thing.py"
    error = _with_source(logged, path)
    panel = await _errors_editor(studio_user, studio, open_shell)
    show_details, *_rest = _menu(panel, error)
    _click(studio_user, show_details)

    (open_in_studio,) = _open_in_studio(studio_user)
    _click(studio_user, open_in_studio)

    assert await eventually(lambda: tabs_in(studio_user, SlotName.EDIT) == [_shown_file(path)])


async def test_below_admin_the_details_do_not_offer_the_studio(
    studio_user, studio, open_shell, logged, tier, tmp_path
):
    """The Code Editor needs admin (#657); its other buttons still show the file's row."""
    path = tmp_path / "thing.py"
    error = _with_source(logged, path)
    tier(AccessTier.EDIT)
    panel = await _errors_editor(studio_user, studio, open_shell)
    show_details, *_rest = _menu(panel, error)

    _click(studio_user, show_details)

    assert _popup_buttons(studio_user, hui.icon.copy), "the popup shows the file's row"
    assert _open_in_studio(studio_user) == []
