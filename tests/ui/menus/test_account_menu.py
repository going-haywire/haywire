"""The account menu: the ``account_circle`` icon of the studio's TopBar opens a menu of panels.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``), over the
panels the barn's libraries register on ``AccountMenuSurface``. The user clicks the icon and then
an entry, as the browser reports both; a reveal is answered by the shell, and a sign-out is the
script the browser is sent. The principal's tier is the ``tier`` fixture (``tests/ui/conftest.py``), the one
thing of the access check outside the process (the roster, a file under ``~/.haywire``).

An entry is known by what it does, never by its wording (CS-V6): each one is clicked in turn,
the menu opened again for the next.

The expected values come from:

- the panels' docstrings in ``haybale_studio/panels/account/account.py``: the roster entry is
  admin-only, "so a view principal never sees it"; Sign out is "hidden entirely when
  authentication is off"; the activity entry opens the Activity editor for every collaborator
  (view); the developer-mode entry toggles ``developer_mode`` for this session, does not close
  the menu, and swaps its checkmark in place, since "the checkmark is the only feedback a click
  gives";
- ``SessionContext.developer_mode``: off until switched on, and nothing persists;
- ``ActivityEditor``'s docstring: it lives in the INFO slot;
- ``AccountMenuProvider`` and ``AccountActions``: ``logout`` POSTs to ``/logout``; ``reveal``
  publishes a ``Reveal`` and leaves closing to the row;
- the design guide, §8.8b: a command row closes its menu after it ran.

Which panels each tier reaches is classified in ``tests/studio/test_component_access_classification.py``.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest
from nicegui import ui

from haybale_studio.editors.activity_editor import ActivityEditor
from haybale_studio.editors.roster_editor import RosterEditor
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire.ui import elements as hui
from haywire.ui.components.popup import Popup
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, open_studio, shown_in
from tests.ui.widget.on_page import click, send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

#: The script ``AccountMenuProvider.logout`` has the browser run: a POST to ``/logout``.
_LOGOUT = re.compile(r".*fetch\('/logout', \{method: 'POST'\}\)")


@dataclass
class Entry:
    """What clicking one entry of the account menu did."""

    revealed: list[type] = field(default_factory=list)
    signed_out: bool = False
    closed_the_menu: bool = False


@pytest.fixture
async def shell(user, studio) -> AsyncIterator[Callable[[], Awaitable[Any]]]:
    """Open the studio's shell for the session on a page; every shell the page drew is cleaned up after.

    A reload of the page draws a shell of its own (``real_shell.open_studio``), cleaned up with the first.
    """
    drawn: list[Any] = []

    async def open_() -> Any:
        return await open_studio(user, studio, drawn)

    yield open_
    for each in drawn:
        each.cleanup()


def _open_menus(user: Any) -> list[Popup]:
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


def _open_account_menu(user: Any) -> Popup:
    """Click the TopBar's account icon, as the browser reports a click; return the menu it opened."""
    (icon,) = [el for el in user.client.elements.values() if "hw-account-icon" in el.classes]
    send(user, icon, "click", {"clientX": 900, "clientY": 10})
    (menu,) = _open_menus(user)
    return menu


def _entries(menu: Popup) -> list[ui.element]:
    return [el for el in menu.descendants() if "hw-menu-row" in el.classes]


@contextmanager
def _scripts_sent(user: Any) -> Iterator[list[str]]:
    """Record each script the server sends the browser to run, while the block runs.

    The browser is outside the process (CS-V3), so the record is taken where the server hands a
    script to it: the client's ``run_javascript``, which ``ui.run_javascript`` goes through, as
    ``tests/graph_editor/real_editor.record_browser`` does. ``user.javascript_rules`` would see a
    script only once it is emitted, and at NiceGUI 4.1, the floor, not one sent without awaiting.
    """
    client = user.client
    scripts: list[str] = []
    send_to_browser = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        scripts.append(code)
        return send_to_browser(code, timeout=timeout)

    client.run_javascript = run_javascript
    try:
        yield scripts
    finally:
        del client.run_javascript


def _click_each_entry(user: Any, studio: Any) -> list[Entry]:
    """Click each entry of the account menu in turn, opening it again for each; return what each did.

    Every entry's command is synchronous, so what it did is done when its click returns.
    """
    revealed: list[Reveal] = []
    studio.session.subscribe(Reveal, revealed.append)

    entries: list[Entry] = []
    count = len(_entries(_open_account_menu(user)))
    assert count, "the account menu has no entries"
    (menu,) = _open_menus(user)
    with _scripts_sent(user) as sent:
        for index in range(count):
            if not menu.is_open:
                menu = _open_account_menu(user)
            revealed.clear()
            sent.clear()

            click(user, _entries(menu)[index])

            entries.append(
                Entry(
                    revealed=[signal.editor for signal in revealed],
                    signed_out=any(_LOGOUT.match(script) for script in sent),
                    closed_the_menu=not menu.is_open,
                )
            )
            if menu.is_open:
                send(user, menu, "popup-close")  # the browser closes it on a click beside it
    return entries


async def test_the_account_icon_opens_the_account_menu(user, studio, shell):
    await shell()

    menu = _open_account_menu(user)

    assert _entries(menu)


async def test_an_admin_is_offered_the_roster_and_its_entry_opens_it_and_closes_the_menu(
    user, studio, shell, tier
):
    tier(AccessTier.ADMIN)
    await shell()

    (entry,) = [entry for entry in _click_each_entry(user, studio) if RosterEditor in entry.revealed]

    assert entry.closed_the_menu
    assert shown_in(user, RosterEditor.class_identity.default_slot) == binding(RosterEditor)


async def test_a_view_principal_is_offered_no_entry_that_opens_the_roster(user, studio, shell, tier):
    tier(AccessTier.VIEW)
    await shell()

    entries = _click_each_entry(user, studio)

    assert [entry for entry in entries if RosterEditor in entry.revealed] == []


async def test_a_signed_in_principal_signs_out_through_the_logout_route(user, studio, shell, tier):
    """The cookie is ``HttpOnly``, so only the server can clear it: the browser POSTs to ``/logout``."""
    tier(AccessTier.VIEW)
    studio.session.context.principal = "alice"  # as the studio's page handler sets it from the cookie
    await shell()

    (entry,) = [entry for entry in _click_each_entry(user, studio) if entry.signed_out]

    assert entry.closed_the_menu


async def test_with_authentication_off_no_entry_signs_out(user, studio, shell):
    """With no principal (authentication off) there is no session to end."""
    await shell()

    entries = _click_each_entry(user, studio)

    assert [entry for entry in entries if entry.signed_out] == []


async def test_a_view_principal_is_offered_the_agent_activity_and_its_entry_opens_it_in_the_info_slot(
    user, studio, shell, tier
):
    tier(AccessTier.VIEW)
    await shell()

    (entry,) = [entry for entry in _click_each_entry(user, studio) if ActivityEditor in entry.revealed]

    assert entry.closed_the_menu
    assert shown_in(user, SlotName.INFO) == binding(ActivityEditor)


_CHECKMARKS = {hui.icon.checked, hui.icon.unchecked}


def _developer_mode_entry(menu: Popup) -> ui.element:
    """The entry that shows a checkmark: the developer-mode toggle, the menu's one entry with a state."""
    (entry,) = [row for row in _entries(menu) if _checkmark(row) is not None]
    return entry


def _checkmark(row: ui.element) -> str | None:
    """The checkmark ``row`` shows, checked or unchecked, or ``None`` when it shows none."""
    marks = [str(el.props.get("name")) for el in row.descendants() if isinstance(el, ui.icon)]
    shown = [mark for mark in marks if mark in _CHECKMARKS]
    return shown[0] if shown else None


async def test_developer_mode_starts_off_and_its_entry_shows_it_unchecked(user, studio, shell, tier):
    tier(AccessTier.VIEW)
    await shell()

    entry = _developer_mode_entry(_open_account_menu(user))

    assert studio.session.context.developer_mode is False
    assert _checkmark(entry) == hui.icon.unchecked


async def test_a_click_on_developer_mode_turns_it_on_and_checks_its_entry_in_the_menu_left_open(
    user, studio, shell, tier
):
    """The row on screen is redrawn by nothing, so its icon must move under the pointer."""
    tier(AccessTier.VIEW)
    await shell()
    menu = _open_account_menu(user)
    entry = _developer_mode_entry(menu)

    click(user, entry)

    assert studio.session.context.developer_mode is True
    assert menu.is_open
    assert _checkmark(entry) == hui.icon.checked


async def test_a_second_click_turns_developer_mode_off_again_and_unchecks_its_entry(
    user, studio, shell, tier
):
    """The second click reads the session, not the state the entry was drawn with."""
    tier(AccessTier.VIEW)
    await shell()
    entry = _developer_mode_entry(_open_account_menu(user))

    click(user, entry)
    click(user, entry)

    assert studio.session.context.developer_mode is False
    assert _checkmark(entry) == hui.icon.unchecked


async def test_the_menu_opened_again_shows_the_mode_the_last_click_left(user, studio, shell, tier):
    tier(AccessTier.VIEW)
    await shell()
    menu = _open_account_menu(user)
    click(user, _developer_mode_entry(menu))
    send(user, menu, "popup-close")  # the browser closes it on a click beside it
    assert not _open_menus(user)

    again = _open_account_menu(user)

    assert _checkmark(_developer_mode_entry(again)) == hui.icon.checked
