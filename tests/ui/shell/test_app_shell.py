"""What the shell does besides its slots: closing a document everywhere, Save, the gate, a tier change.

The studio's real shell is drawn for a real session (``on_shell.py``). The editors are a library's of
the test's own, scanned into the session's editor registry once for the file. A ``Close`` or a
``BroadcastClose`` is published on a session's bus, a ``RosterChanged`` by a peer of the studio's
dispatcher that is no browser session (``other_peer``), as the roster's writers publish it. The
principal and their tier are the conftest's ``principal``. A test reads what the page shows: the
tabs of a bar, the top bar's Save, the gate's level mode, the notices, and a reload's new page.

Where a slot opens, shows and closes a tab is the slot folder's (``tests/ui/slots/``); a reveal is the
editor folder's (``tests/ui/editors/test_reveal_on.py``).

The expected values come from ``docs/architecture/studio/app-shell/app-shell-arch.md``: "``Close``
closes every tab with its binding id in this session; ``BroadcastClose`` does so in every
session"; the top bar's "*Save workspace layout* (edit access)" and "the file changes when someone
with edit access saves the layout"; the access gate "blocks input in the page below the session's
level mode"; "When the roster changes the principal's tier, the page tells them and reloads"; "The
shell's subscriptions end with its page". And from ADR 0110: one layout per project, "A new page
opens with the last saved one", and "The file changes only when someone with edit access chooses
*Save workspace layout*". And from the docstrings of ``AppShell._close_payload``
("across all slots"), ``_save_workspace_layout`` (a principal below edit is told that saving needs
edit access), ``_mount_access_gate`` (it keeps the gate on ``SessionContext.level_mode``) and
``_on_roster_changed`` ("Notify and reload this page when the roster changed its principal's tier;
otherwise do nothing"), and ``_TIER_RELOAD_DELAY_S``: the notice "stays readable before the page
reloads".
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui import Client

from haywire.core.access import LevelMode
from haywire.core.access.tier import AccessTier
from haywire.core.signals import BroadcastClose, Close, Reveal, RosterChanged
from haywire.ui.components.access_gate import AccessGate
from haywire.ui.editor.identity import SlotName
from tests.ui.shell.on_shell import gate_mode, notices, save_button
from tests.ui.slots.conftest import open_page  # noqa: F401
from tests.ui.slots.on_slot import EDITOR_PRELUDE, EditorLibrary, binding, editor_library_in, tabs_in
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT, INFO = SlotName.EDIT, SlotName.INFO

# The shell leaves the "access changed" notice readable this long, at least, before it reloads the page.
_READABLE_S = 1.0

_DOCUMENTS = (
    EDITOR_PRELUDE
    + '''

@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Doc", requires=AccessTier.VIEW)
class Doc(BaseEditor):
    """A document's editor, one tab per document."""

    def draw(self, context, container):
        with container:
            mark("doc")


@editor(default_slot=SlotName.INFO, opens=OpenBehavior.ON_PAYLOAD, label="Outline", requires=AccessTier.VIEW)
class Outline(BaseEditor):
    """A document's outline, in another slot, one tab per document."""

    def draw(self, context, container):
        with container:
            mark("outline")
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("shell"), {"documents": _DOCUMENTS}
    ) as library:
        yield library


def _mine(editors: EditorLibrary, tabs: list[str]) -> list[str]:
    """The tabs of ``tabs`` that are of the file's editors: the slots also hold the studio's own."""
    prefix = f"{editors.identity.name}:"
    return [tab for tab in tabs if tab.startswith(prefix)]


def _open(user: Any, studio: Any, editors: EditorLibrary, *tabs: tuple[str, str]) -> None:
    """Reveal each ``(editor, document)`` of ``tabs`` on the session."""
    for name, document in tabs:
        with user:
            studio.session.publish(Reveal(editor=editors.editor("documents", name), binding_id=document))


# =============================================================================
# Closing a document
# =============================================================================


async def test_close_closes_its_documents_tabs_in_every_slot(studio_user, studio, shell_page, editors):
    doc, outline = editors.editor("documents", "Doc"), editors.editor("documents", "Outline")
    await shell_page()
    _open(studio_user, studio, editors, ("Doc", "a.txt"), ("Doc", "b.txt"), ("Outline", "a.txt"))
    assert _mine(editors, tabs_in(studio_user, INFO)) == [binding(outline, "a.txt")]

    with studio_user:
        studio.session.publish(Close(binding_id="a.txt"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(doc, "b.txt")]
    assert _mine(editors, tabs_in(studio_user, INFO)) == []


@pytest.mark.parametrize(("command", "closes"), [(BroadcastClose, True), (Close, False)])
async def test_only_a_broadcast_close_from_another_session_closes_this_pages_tabs(
    studio_user, studio, shell_page, editors, command: type[Close], closes: bool
):
    """A thing gone for everyone closes in every window; a ``Close`` is its own session's."""
    doc = editors.editor("documents", "Doc")
    await shell_page()
    _open(studio_user, studio, editors, ("Doc", "a.txt"))
    other_window = studio.new_session()

    with studio_user:
        other_window.publish(command(binding_id="a.txt"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == ([] if closes else [binding(doc, "a.txt")])


# =============================================================================
# Saving the layout
# =============================================================================


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.VIEW, False), (AccessTier.EDIT, True)])
async def test_save_is_offered_from_edit_up(
    studio_user, shell_page, principal, held: AccessTier, offered: bool
):
    """The layout file is one per project: a session below edit would drop the editors it cannot see."""
    principal(held)

    await shell_page()

    assert (save_button(studio_user) is not None) == offered


async def test_a_save_clicked_after_a_demotion_writes_no_layout_and_says_so(
    studio_user, shell_page, principal, tmp_path: Path
):
    """The page was drawn at edit; the click comes before the roster change reloads it."""
    principal(AccessTier.EDIT)
    await shell_page()
    button = save_button(studio_user)
    assert button is not None
    before = len(notices(studio_user))

    principal(AccessTier.VIEW)
    click(studio_user, button)

    assert len(notices(studio_user)) == before + 1
    assert not (tmp_path / ".haywire" / "workspace_state.json").exists()


async def test_a_save_clicked_at_edit_writes_the_layout_a_page_opened_later_opens_with(
    studio_user,
    studio,
    shell_page,
    open_page,  # noqa: F811
    editors,
    principal,
):
    """The page opened later is a new session's, which reads the layout from the project's file."""
    doc = editors.editor("documents", "Doc")
    principal(AccessTier.EDIT)
    await shell_page()
    _open(studio_user, studio, editors, ("Doc", "a.txt"))
    button = save_button(studio_user)
    assert button is not None

    click(studio_user, button)
    await open_page()

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(doc, "a.txt")]


# =============================================================================
# The access gate
# =============================================================================


async def test_the_gate_starts_in_the_sessions_level_mode_and_follows_it(studio_user, studio, shell_page):
    studio.session.context.level_mode = LevelMode.OPERATE
    await shell_page()
    assert gate_mode(studio_user) == LevelMode.OPERATE.value

    studio.session.context.level_mode = LevelMode.EDIT

    assert gate_mode(studio_user) == LevelMode.EDIT.value


# =============================================================================
# A roster change
# =============================================================================


async def test_a_roster_change_of_the_principals_tier_tells_them_then_reloads_the_page_at_the_new_tier(
    studio_user, shell_page, principal, other_peer
):
    """The notice comes first; the page reloads once it has been readable a while, and is drawn for view.

    The clock is read, not waited on: the test waits for the new page, then checks how long it took.
    """
    principal(AccessTier.EDIT)
    await shell_page()
    first_page = studio_user.client
    before = len(notices(studio_user))

    principal(AccessTier.VIEW)
    published = time.monotonic()
    other_peer.publish(RosterChanged())

    assert len(notices(studio_user)) == before + 1
    assert await eventually(lambda: studio_user.client is not first_page)
    assert time.monotonic() - published >= _READABLE_S
    assert save_button(studio_user) is None


async def test_a_roster_change_that_leaves_the_principals_tier_does_nothing(
    studio_user, shell_page, principal, other_peer
):
    """The notice is shown in the handler itself, before the reload is scheduled: no notice, no reload."""
    principal(AccessTier.EDIT)
    await shell_page()
    before = len(notices(studio_user))

    other_peer.publish(RosterChanged())

    assert len(notices(studio_user)) == before


# =============================================================================
# The page closed
# =============================================================================


async def test_a_closed_pages_gate_follows_the_level_mode_no_more(studio_user, studio, shell_page):
    studio.session.context.level_mode = LevelMode.OPERATE
    shell = await shell_page()

    shell.cleanup()
    studio.session.context.level_mode = LevelMode.EDIT

    assert gate_mode(studio_user) == LevelMode.OPERATE.value


async def test_a_closed_pages_shell_hears_no_roster_change(studio_user, shell_page, principal, other_peer):
    principal(AccessTier.EDIT)
    shell = await shell_page()
    before = len(notices(studio_user))

    shell.cleanup()
    principal(AccessTier.VIEW)
    other_peer.publish(RosterChanged())

    assert len(notices(studio_user)) == before


@pytest.fixture
def pages_whose_shells_end(studio_user, studio) -> Iterator[list[Client]]:
    """The pages a test names; once ``open_shell`` cleaned up, no page's gate follows the level mode.

    The gate's subscription is its shell's (``AppShell._mount_access_gate``): a shell nobody cleaned
    up still moves it. A test takes this fixture before ``open_shell``, so that it is torn down
    after ``open_shell``, and it takes ``studio_user`` so that the pages are still there.
    """
    pages: list[Client] = []
    yield pages
    assert pages, "the test named no page"
    drawn = {page.id: _gate_of(page).props["sessionMode"] for page in pages}
    current = studio.session.context.level_mode
    studio.session.context.level_mode = next(mode for mode in LevelMode if mode is not current)

    assert {page.id: _gate_of(page).props["sessionMode"] for page in pages} == drawn


def _gate_of(page: Client) -> AccessGate:
    (gate,) = [el for el in page.elements.values() if isinstance(el, AccessGate)]
    return gate


async def test_a_tier_change_reload_leaves_the_shell_of_neither_page_subscribed(
    pages_whose_shells_end, studio_user, studio, open_shell, principal, other_peer
):
    """The page before the reload is still in the user simulation, and its shell with it (#715).

    In the studio, ``HaywireApp.on_client_deleted`` cleans a page's shell up once its browser left
    it; here ``open_shell`` cleans up each shell its page drew, the reload's too.
    """
    studio.session.context.level_mode = LevelMode.EDIT
    principal(AccessTier.EDIT)
    await open_shell()
    first_page = studio_user.client

    principal(AccessTier.VIEW)
    other_peer.publish(RosterChanged())
    assert await eventually(lambda: studio_user.client is not first_page)

    pages_whose_shells_end.extend([first_page, studio_user.client])
