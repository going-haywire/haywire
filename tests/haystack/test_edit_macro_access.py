"""Edit Macro… on a placement: it opens the macro's document, and needs the admin tier.

The document's Save writes into a library, so below ``admin`` the row is hidden and the click
refuses as well (``docs/guides/security.md``). The verb is clicked in the selection menu of a real
graph editor over a placement of ``Blur``, a real macro file (``test_update_macro.py``'s ``blur``).
The selection toolbar's ⋯ draws the same menu with the toolbar as its host; the opening is clicked
there too.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.graph_editor.test_group_verbs import _macro_submenu
from tests.graph_editor.test_layout_submenu import _click, _menu
from tests.graph_editor.test_selection_toolbar_provider import _rows, _toolbar
from tests.haystack.test_update_macro import _NOT_INSTALLED, _document, _registered, blur  # noqa: F401
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def _on_a_placement(
    user: Any, studio: Any, macro: Any, host: Callable[..., Awaitable[Any]] = _menu
) -> tuple[OpenGraph, list[Any]]:
    """An editor over a placement of ``macro``; the rows of the Macro submenu ``host`` opens.

    ``host`` selects the placement and returns what draws the menu: the right-click menu
    (``_menu``) or the selection toolbar (``_toolbar``). Edit Macro… (10) comes first; Edit
    Instance, offered from ``edit``, after it.
    """
    opened = await open_graph_editor(user, studio, nodes=[macro.key])
    opened.entry.graph.force_validation()
    submenu = _macro_submenu(await host(user, *opened.nodes))
    assert submenu is not None
    return opened, _rows(submenu, hui.icon.macro)


def _reveals(opened: OpenGraph) -> list[Reveal]:
    revealed: list[Reveal] = []
    opened.session.subscribe(Reveal, revealed.append)
    return revealed


@pytest.mark.parametrize("host", [_menu, _toolbar], ids=["menu", "toolbar"])
async def test_an_admin_opens_the_macros_document_in_a_tab_of_its_own(
    studio_user,
    studio,
    haystack,
    blur,  # noqa: F811
    host,
):
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haybale_haystack.graph_entry import EntryKind

    opened, (edit_macro, _edit_instance) = await _on_a_placement(studio_user, studio, blur, host)
    revealed = _reveals(opened)

    _click(studio_user, edit_macro)

    assert await eventually(lambda: revealed)
    (document,) = haystack.entries_of_kind(EntryKind.MACRO)
    assert document.path == blur.path
    assert document.unsaved is False
    (reveal,) = revealed
    assert (reveal.editor, reveal.binding_id) == (GraphEditor, document.binding_id)


async def test_below_admin_the_row_is_not_offered(studio_user, studio, blur, tier):  # noqa: F811
    tier(AccessTier.EDIT)

    _opened, rows = await _on_a_placement(studio_user, studio, blur)

    assert len(rows) == 1  # Edit Instance, which writes nothing into the library


async def test_the_click_is_refused_when_admin_is_lost_while_the_menu_is_open(
    studio_user,
    studio,
    haystack,
    blur,  # noqa: F811
    tier,
):
    _opened, (edit_macro, _edit_instance) = await _on_a_placement(studio_user, studio, blur)
    tier(AccessTier.EDIT)

    _click(studio_user, edit_macro)

    assert await eventually(lambda: len(studio_user.notify.messages) == 1)
    assert AccessTier.ADMIN.value in studio_user.notify.messages[0]
    assert haystack.get_by_path(blur.path) is None


async def test_a_macro_whose_library_cannot_be_edited_in_place_is_refused_with_the_reason(
    studio_user, studio, haystack, library_system, graph_with_library_system, tmp_path
):
    """An editor whose Save would go nowhere is worse than none."""
    from haywire.core.macro.source import macro_edit_refusal

    document = _document(graph_with_library_system)
    with _registered(tmp_path / "elsewhere", _NOT_INSTALLED, document, library_system) as macro:
        _opened, (edit_macro, _edit_instance) = await _on_a_placement(studio_user, studio, macro)

        _click(studio_user, edit_macro)

        assert await eventually(lambda: len(studio_user.notify.messages) == 1)
        assert studio_user.notify.messages == [macro_edit_refusal(macro.key, library_system)]
        assert haystack.get_by_path(macro.path) is None


async def test_a_macro_whose_file_is_gone_is_refused(studio_user, studio, haystack, blur):  # noqa: F811
    """Opening it would show an empty document whose Save writes the macro back empty."""
    _opened, (edit_macro, _edit_instance) = await _on_a_placement(studio_user, studio, blur)
    blur.path.unlink()

    _click(studio_user, edit_macro)

    assert await eventually(lambda: len(studio_user.notify.messages) == 1)
    assert blur.key in studio_user.notify.messages[0]
    assert haystack.get_by_path(blur.path) is None
