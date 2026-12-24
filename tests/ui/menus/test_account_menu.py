"""The account menu: the ``account_circle`` icon of the studio's TopBar opens a menu of panels.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``), over the
panels the barn's libraries register on ``AccountMenuSurface``. The user clicks the icon and then
an entry, as the browser reports both; a reveal is answered by the shell, and a sign-out is the
script the browser is sent. The principal's tier is the panel folder's ``tier`` fixture, the one
thing of the access check outside the process (the roster, a file under ``~/.haywire``).

An entry is known by what it does, never by its wording (CS-V6): each one is clicked in turn,
the menu opened again for the next.

The expected values come from:

- the panels' docstrings in ``haybale_studio/panels/account/account.py``: the roster entry is
  admin-only, "so a view principal never sees it"; Sign out is "hidden entirely when
  authentication is off";
- ``AccountMenuProvider`` and ``AccountActions``: ``logout`` POSTs to ``/logout``; ``reveal``
  publishes a ``Reveal`` and leaves closing to the row;
- the design guide, §8.8b: a command row closes its menu after it ran.

Which panels each tier reaches is classified in ``tests/studio/test_component_access_classification.py``.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from nicegui import ui

from haybale_studio.editors.roster_editor import RosterEditor
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire.ui.components.popup import Popup
from tests.studio.real_shell import binding, open_studio, shown_in
from tests.ui.user_wait import eventually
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
    """Open the studio's shell for the session on a page; it is cleaned up after the test."""
    opened: list[Any] = []

    async def open_() -> Any:
        opened.append(await open_studio(user, studio))
        return opened[-1]

    yield open_
    for drawn in opened:
        drawn.cleanup()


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


async def _browser_ran_what_was_sent(user: Any) -> None:
    """Wait until the browser has been sent every script so far: a marker sent now arrives after them."""
    arrived: list[str] = []
    marker = f"/* hw-test-marker {id(arrived)} */"
    user.javascript_rules[re.compile(re.escape(marker))] = arrived.append
    with user.client:
        ui.run_javascript(marker)
    await eventually(lambda: arrived)
    assert arrived, "the browser was sent nothing"


async def _click_each_entry(user: Any, studio: Any) -> list[Entry]:
    """Click each entry of the account menu in turn, opening it again for each; return what each did."""
    revealed: list[Reveal] = []
    scripts: list[str] = []
    studio.session.subscribe(Reveal, revealed.append)
    user.javascript_rules[_LOGOUT] = lambda match: scripts.append(match.group(0))

    entries: list[Entry] = []
    count = len(_entries(_open_account_menu(user)))
    assert count, "the account menu has no entries"
    (menu,) = _open_menus(user)
    for index in range(count):
        if not menu.is_open:
            menu = _open_account_menu(user)
        revealed.clear()
        scripts.clear()

        click(user, _entries(menu)[index])
        await _browser_ran_what_was_sent(user)

        entries.append(
            Entry(
                revealed=[signal.editor for signal in revealed],
                signed_out=bool(scripts),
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

    (entry,) = [entry for entry in await _click_each_entry(user, studio) if RosterEditor in entry.revealed]

    assert entry.closed_the_menu
    assert shown_in(user, RosterEditor.class_identity.default_slot) == binding(RosterEditor)


async def test_a_view_principal_is_offered_no_entry_that_opens_the_roster(user, studio, shell, tier):
    tier(AccessTier.VIEW)
    await shell()

    entries = await _click_each_entry(user, studio)

    assert [entry for entry in entries if RosterEditor in entry.revealed] == []


async def test_a_signed_in_principal_signs_out_through_the_logout_route(user, studio, shell, tier):
    """The cookie is ``HttpOnly``, so only the server can clear it: the browser POSTs to ``/logout``."""
    tier(AccessTier.VIEW)
    studio.session.context.principal = "alice"  # as the studio's page handler sets it from the cookie
    await shell()

    (entry,) = [entry for entry in await _click_each_entry(user, studio) if entry.signed_out]

    assert entry.closed_the_menu


async def test_with_authentication_off_no_entry_signs_out(user, studio, shell):
    """With no principal (authentication off) there is no session to end."""
    await shell()

    entries = await _click_each_entry(user, studio)

    assert [entry for entry in entries if entry.signed_out] == []
