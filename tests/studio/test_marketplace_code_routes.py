"""The Marketplace's ways into the project's code are offered from admin on (#657).

The Library Browser's *Edit marketplace file…* opens the Code Editor; a component row of the
Library Detail offers *Open source*, which opens the Component Source editor. Both editors need
admin (``docs/guides/security.md`` §9), so below admin neither control is drawn: it would open
nothing.

The studio's real shell (``real_shell.py``) holds the Library Browser in its action slot and the
Library Detail in its edit slot; the libraries listed are the ones the test library system
installs. A control is found by its icon (CS-V6).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_marketplace.editors.library_browser_editor import LibraryBrowserEditor
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import shown_panel
from tests.studio.test_library_overview_on_context import _library_rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_BOUNDARY = [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)]


def _buttons(panel: Any, icon: str) -> list[Any]:
    """The buttons of ``panel`` that show ``icon``."""
    return [el for el in panel.descendants() if isinstance(el, ui.button) and el.props.get("icon") == icon]


async def _open_browser(user: Any, studio: Any, open_shell: Any) -> Any:
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=LibraryBrowserEditor))
    panel = shown_panel(user, SlotName.ACTION)
    assert panel is not None
    return panel


@pytest.mark.parametrize(("held", "offered"), _BOUNDARY)
async def test_the_library_browser_offers_the_marketplace_file_from_admin_on(
    studio_user, studio, open_shell, tier, held, offered
) -> None:
    tier(held)

    panel = await _open_browser(studio_user, studio, open_shell)

    assert bool(_buttons(panel, hui.icon.edit_document)) is offered


@pytest.mark.parametrize(("held", "offered"), _BOUNDARY)
async def test_the_library_detail_offers_a_components_source_from_admin_on(
    studio_user, studio, open_shell, tier, held, offered
) -> None:
    """Its rows still offer the component's docs, which need no more than viewing."""
    tier(held)
    await _open_browser(studio_user, studio, open_shell)
    UserInteraction(studio_user, {next(iter(_library_rows(studio_user).values()))}, None).click()

    def detail() -> Any:
        return shown_panel(studio_user, SlotName.EDIT)

    # The docs button every component row has: the rows are drawn.
    assert await eventually(
        lambda: detail() is not None and bool(_buttons(detail(), hui.icon.library_component))
    )
    assert bool(_buttons(detail(), hui.icon.node_source)) is offered
