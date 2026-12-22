"""The Library Overview opens on context: in one tab, which the next library selected reuses.

``LibraryOverviewEditor`` declares ``opens=ON_CONTEXT``, so nothing opens it until a library is
selected in the Library Browser's list. The first selection opens a single tab; selecting another
library shows it in the same tab rather than a second one.

The studio's real shell (``real_shell.py``) holds the Library Browser in its action slot and the
overview in its edit slot. A row is selected as the browser reports a click on it; the libraries
listed are the ones the test library system installs.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_marketplace.editors.library_browser_editor import LibraryBrowserEditor
from haybale_marketplace.editors.library_overview_editor import LibraryOverviewEditor
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, shown_in, shown_panel, tabs_in

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _library_rows(user: Any) -> dict[str, ui.row]:
    """The Library Browser's rows by the label they show (``hui.list_item``: a pointer row and its label)."""
    panel = shown_panel(user, SlotName.ACTION)
    assert panel is not None
    rows: dict[str, ui.row] = {}
    for row in panel.descendants():
        if isinstance(row, ui.row) and "cursor-pointer" in row.classes:
            labels = [
                el.text
                for el in row.descendants()
                if isinstance(el, ui.label) and "hw-list-item-label" in el.classes
            ]
            if labels:
                rows[labels[0]] = row
    return rows


def _overview_shows(user: Any, label: str) -> bool:
    """Whether the edit slot shows ``label``: the overview names the library it is about."""
    panel = shown_panel(user, SlotName.EDIT)
    assert panel is not None
    return any(getattr(el, "text", None) == label for el in panel.descendants())


async def _open_browser(user: Any, studio: Any, open_shell: Any, tier: Any) -> dict[str, ui.row]:
    tier(AccessTier.EDIT)
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=LibraryBrowserEditor))
    assert shown_in(user, SlotName.ACTION) == binding(LibraryBrowserEditor)
    rows = _library_rows(user)
    assert len(rows) >= 2
    return rows


async def test_nothing_opens_the_overview_before_a_library_is_selected(
    studio_user, studio, open_shell, tier
) -> None:
    await _open_browser(studio_user, studio, open_shell, tier)

    assert binding(LibraryOverviewEditor) not in tabs_in(studio_user, SlotName.EDIT)


async def test_a_second_library_selected_reuses_the_overview_tab_the_first_opened(
    studio_user, studio, open_shell, tier
) -> None:
    rows = await _open_browser(studio_user, studio, open_shell, tier)
    (first, first_row), (second, second_row) = list(rows.items())[:2]

    UserInteraction(studio_user, {first_row}, None).click()
    assert tabs_in(studio_user, SlotName.EDIT).count(binding(LibraryOverviewEditor)) == 1
    assert studio.session.context.active_library.row.label == first
    assert _overview_shows(studio_user, first)

    UserInteraction(studio_user, {second_row}, None).click()
    assert tabs_in(studio_user, SlotName.EDIT).count(binding(LibraryOverviewEditor)) == 1
    assert shown_in(studio_user, SlotName.EDIT) == binding(LibraryOverviewEditor)
    assert studio.session.context.active_library.row.label == second
    assert _overview_shows(studio_user, second)
    assert not _overview_shows(studio_user, first)
