"""The shell's keyboard shortcuts: the keymap it gives the page's key listener, and what a press does.

The studio's real shell is drawn for a real session (``on_shell.py``). The editors are a library's of
the test's own: ``Clip`` claims ``Copy`` and ``Paste`` and shows each command it got, with its text and
position. A key press is the key listener's report (``hw-command``), a pointer-down its ``hw-target``,
as batch 8's ``tests/ui/editors/test_editor_commands.py`` sends one. A library that is installed,
taken out or reloaded while the page is open goes through the session's editor registry; a reload
from another thread is the library file watcher's (the process edge). A test reads what the page
shows: the keymap the listener was given, what the editor drew, the notices, and the error ledger.

Which tab a command reaches and at which tier is the editor folder's (``test_editor_commands.py``);
how a keymap is built from the editors' subscriptions is ``build_keymap``'s
(``tests/ui/keymap/``).

The expected values come from:

- the signals guide's table of editor commands (``Copy`` on ``Mod+C``; ``Paste`` on ``Mod+V``, "from
  the browser's ``paste`` event; carries ``text``") and "a key whose command needs a tier the
  principal lacks does not reach the browser either: the studio shows '‹Label› needs ‹tier›
  access' instead";
- ADR 0050: "A browser-reserved combo (``Mod+W`` ...) is never bound ... Each problem is logged once
  per process to the error ledger"; "The target is mirrored to ``SessionContext.target_binding_id``";
  "The AppShell rebuilds the keymap after a hot-reload";
- ``app-shell-arch.md``: "The keymap is rebuilt whenever an editor class is added, removed or
  reloaded", and "The shell's subscriptions end with its page";
- the docstrings of ``EditorCommand.position`` ("in the editor's own coordinates, if known ...
  ``None`` otherwise"), ``KeymapListener`` (``position`` "is ``[x, y]`` ... else ``None``") and
  ``AppShell._mount_keymap_listener`` ("A registry batch arriving off the event loop is rebuilt on the
  loop the page was built on").
"""

from __future__ import annotations

import asyncio
import dataclasses
import secrets
import string
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.access.tier import AccessTier
from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Copy, Paste, Reveal
from haywire.ui.components.keymap import KeymapListener
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import open_studio
from tests.ui.editors.on_editor import reload_editors, text_in
from tests.ui.shell.on_shell import aim, client_keymap, notices, send_key
from tests.ui.slots.on_slot import EDITOR_PRELUDE, EditorLibrary, binding, editor_library_in
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_CLIP = (
    EDITOR_PRELUDE
    + '''
from haywire.api.workbench import Copy, Paste, react_on


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Clip", requires=AccessTier.VIEW)
class Clip(BaseEditor):
    """Shows each command it got: its name, then for a paste its text and position."""

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.got = []
        self._got = None

    def draw(self, context, container):
        with container:
            self._got = ui.label("").props("data-mark=got")

    @react_on(Copy, Paste)
    def on_command(self, ctx, command):
        if isinstance(command, Paste):
            self.got.append(f"Paste|{command.text}|{command.position}")
        else:
            self.got.append(type(command).__name__)
        self._got.set_text(" ".join(self.got))
'''
)


def _commands_source(command_id: str, claims: bool = True) -> str:
    """A module whose editor ``Rotor`` claims ``<command_id>.rotate`` on ``Mod+R`` and a browser-reserved
    ``Mod+W`` command; with ``claims=False`` it claims nothing.

    The command ids are the test's own, so the ledger's warning for ``Mod+W`` is new in the process.
    """
    handler = (
        """
    @react_on(Rotate, CloseAll)
    def on_command(self, ctx, command):
        pass
"""
        if claims
        else ""
    )
    return (
        EDITOR_PRELUDE
        + f'''
from dataclasses import dataclass
from typing import ClassVar

from haywire.api.workbench import EditorCommand, react_on


@dataclass(frozen=True, kw_only=True)
class Rotate(EditorCommand):
    command_id: ClassVar[str] = "{command_id}.rotate"
    label: ClassVar[str] = "Rotate"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+R",)


@dataclass(frozen=True, kw_only=True)
class CloseAll(EditorCommand):
    command_id: ClassVar[str] = "{command_id}.close_all"
    label: ClassVar[str] = "Close all"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+W",)


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Rotor", requires=AccessTier.VIEW)
class Rotor(BaseEditor):
    def draw(self, context, container):
        pass
{handler}'''
    )


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's ``Clip``, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("keymap"), {"clip": _CLIP}) as library:
        yield library


async def _clip_tab(user: Any, studio: Any, open_shell: Any, editors: EditorLibrary) -> str:
    """Open the shell with ``Clip``'s tab in front; return its tab."""
    clip = editors.editor("clip", "Clip")
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=clip))
    return binding(clip)


def _got(user: Any, tab: str) -> str:
    return text_in(user, EDIT, tab, "got")


def _command_id() -> str:
    """A fresh command id of letters only.

    The ledger's fingerprint turns each run of digits into ``#``, so two ids that differ only in
    their digits would merge into one entry, recorded before the test looked (#733).
    """
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(9))


def _keys_of(user: Any, editor: Any) -> dict[str, str]:
    """The combos the page's keymap binds in ``editor``'s tabs, to the command ids they press."""
    return client_keymap(user)["editors"].get(editor.class_identity.registry_key, {})


def _ledger_entries_naming(since: int, text: str) -> list[Any]:
    return [entry for entry in get_error_ledger().query(since_seq=since).entries if text in entry.message]


# =============================================================================
# The keymap the page is given
# =============================================================================


async def test_the_page_is_given_the_keys_of_the_commands_its_editors_claim(
    studio_user, studio, open_shell, editors
):
    """``Paste`` is also listed as the ``paste`` event's: its data comes from the browser's paste."""
    await _clip_tab(studio_user, studio, open_shell, editors)

    assert _keys_of(studio_user, editors.editor("clip", "Clip")) == {
        "Mod+C": Copy.command_id,
        "Mod+V": Paste.command_id,
    }
    assert client_keymap(studio_user)["native"][Paste.command_id] == "paste"


async def test_the_keymap_follows_the_editors_a_library_installs_and_takes_out(
    studio_user, open_shell, library_system, tmp_path
):
    """The shell rebuilds it on the page's loop, so the page shows it a turn of the loop later."""
    await open_shell()
    command_id = _command_id()

    with editor_library_in(
        library_system, tmp_path / "rotor", {"rotor": _commands_source(command_id)}
    ) as library:
        rotor = library.editor("rotor", "Rotor")
        assert await eventually(lambda: _keys_of(studio_user, rotor) == {"Mod+R": f"{command_id}.rotate"})

    assert await eventually(lambda: _keys_of(studio_user, rotor) == {})


async def test_a_reload_reported_off_the_loop_rebuilds_the_keymap_on_the_loop(
    studio_user, open_shell, editor_library
):
    """The watcher reports on its own thread; the keymap's elements belong to the page's loop.

    Which thread rebuilt it shows in the thread the new keymap's problem (its ``Mod+W``) is recorded on.
    Two hops keep it on the loop: the editor registry hands a batch from another thread out on the
    loop (#325), and the shell rebuilds on the loop whatever thread the batch reaches it on.
    """
    command_id = _command_id()
    library = editor_library({"rotor": _commands_source(command_id, claims=False)})
    await open_shell()
    assert _keys_of(studio_user, library.editor("rotor", "Rotor")) == {}
    ledger = get_error_ledger()
    since = ledger.current_seq
    recorded_on: dict[int, int] = {}

    def record_thread() -> None:
        recorded_on[ledger.current_seq] = threading.get_ident()

    ledger.add_listener(record_thread)
    try:
        await asyncio.to_thread(reload_editors, library, "rotor", _commands_source(command_id))
        assert await eventually(lambda: _ledger_entries_naming(since, f"{command_id}.close_all"))
    finally:
        ledger.remove_listener(record_thread)

    (problem,) = _ledger_entries_naming(since, f"{command_id}.close_all")
    assert recorded_on[problem.ledger_seq] == threading.get_ident()
    assert _keys_of(studio_user, library.editor("rotor", "Rotor")) == {"Mod+R": f"{command_id}.rotate"}


async def _two_windows(user: Any, studio: Any, shells: list[Any]) -> tuple[Any, Any]:
    """Draw the shell of the session, then of a second session of the studio, as a second window opens.

    The user shows the second page; the first page's client and shell stay, as another window's do.
    """
    first = await open_studio(user, studio, shells)
    first_page = user.client
    await open_studio(user, dataclasses.replace(studio, session=studio.new_session()), shells)
    return first, first_page


async def test_a_keymap_problem_is_recorded_once_however_many_pages_build_the_keymap(
    studio_user, studio, library_system, tmp_path
):
    """Two windows, two sessions: each page builds its keymap from the same editors.

    The ledger merges a repeat of an unseen entry: the entry's ``count`` is how often it was recorded.
    """
    shells: list[Any] = []
    try:
        await _two_windows(studio_user, studio, shells)
        command_id = _command_id()
        since = get_error_ledger().current_seq

        with editor_library_in(
            library_system, tmp_path / "rotor", {"rotor": _commands_source(command_id)}
        ) as library:
            rotor = library.editor("rotor", "Rotor")
            assert await eventually(lambda: _keys_of(studio_user, rotor))
            (problem,) = _ledger_entries_naming(since, f"{command_id}.close_all")
            assert "Mod+W" in problem.message
            assert problem.count == 1
    finally:
        for shell in shells:
            shell.cleanup()


async def test_a_closed_pages_keymap_follows_the_registry_no_more(
    studio_user, studio, library_system, tmp_path
):
    """The window left open gets the new keys first; the closed one's keymap has stayed as it was."""
    shells: list[Any] = []
    try:
        closed, closed_page = await _two_windows(studio_user, studio, shells)
        closed.cleanup()
        command_id = _command_id()

        with editor_library_in(
            library_system, tmp_path / "rotor", {"rotor": _commands_source(command_id)}
        ) as library:
            rotor = library.editor("rotor", "Rotor")
            assert await eventually(lambda: _keys_of(studio_user, rotor))
            (listener,) = [el for el in closed_page.elements.values() if isinstance(el, KeymapListener)]
            assert rotor.class_identity.registry_key not in listener.props["keymap"]["editors"]
    finally:
        for shell in shells:
            shell.cleanup()


# =============================================================================
# A key press
# =============================================================================


async def test_a_paste_reaches_its_tab_with_the_text_and_position_the_listener_reported(
    studio_user, studio, open_shell, editors
):
    tab = await _clip_tab(studio_user, studio, open_shell, editors)

    send_key(studio_user, Paste.command_id, tab, position=[3, 4.5], text="pasted")

    assert _got(studio_user, tab) == "Paste|pasted|(3.0, 4.5)"


@pytest.mark.parametrize(
    "position",
    ["12", [1], ["a", "b"], [True, 2]],
    ids=["not-a-list", "one-number", "not-numbers", "a-truth-value"],
)
async def test_a_position_that_is_not_two_numbers_reaches_the_editor_as_none(
    studio_user, studio, open_shell, editors, position: Any
):
    tab = await _clip_tab(studio_user, studio, open_shell, editors)

    send_key(studio_user, Paste.command_id, tab, position=position, text="pasted")

    assert _got(studio_user, tab) == "Paste|pasted|None"


async def test_a_press_of_a_command_the_keymap_does_not_hold_reaches_no_tab(
    studio_user, studio, open_shell, editors
):
    """The press after it shows the tab still takes the commands it holds."""
    tab = await _clip_tab(studio_user, studio, open_shell, editors)

    send_key(studio_user, "no_such_command", tab)
    send_key(studio_user, Copy.command_id, tab)

    assert _got(studio_user, tab) == "Copy"


async def test_a_key_the_principals_tier_lacks_is_refused_with_a_notice_naming_command_and_tier(
    studio_user, studio, open_shell, editors, principal
):
    """``Paste`` needs ``edit``; the ``Copy`` after it shows the tab takes what ``view`` may do."""
    principal(AccessTier.VIEW)
    tab = await _clip_tab(studio_user, studio, open_shell, editors)
    before = len(notices(studio_user))

    send_key(studio_user, Paste.command_id, tab, text="pasted")
    send_key(studio_user, Copy.command_id, tab)

    assert _got(studio_user, tab) == "Copy"
    (notice,) = notices(studio_user)[before:]
    assert Paste.label in notice
    assert AccessTier.EDIT.value in notice


async def test_a_pointer_down_in_a_tab_makes_it_the_sessions_target(
    studio_user, studio, open_shell, editors
):
    tab = await _clip_tab(studio_user, studio, open_shell, editors)

    aim(studio_user, tab)

    assert studio.session.context.target_binding_id == tab
