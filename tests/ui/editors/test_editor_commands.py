"""A keyboard command reaches only the tab it is addressed to, and only at the tier it requires.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editor is
a library's of the test's own (``Sheet``, one tab per document), scanned into the session's editor
registry once for the file. It shows each command its handler got, and can refuse commands while
locked. A command is published on the session's bus, as a menu or another editor publishes it, or
reported by the page's key listener, as a key press is. The principal's tier is the studio folder's
``tier`` fixture, with a principal signed in on the session.

The expected values come from ADR 0050: "``EditorWrapper`` drops an ``EditorCommand`` whose
``binding_id`` is not its own ``editor_binding_id``, or whose ``requires`` tier the session's
principal does not hold. ``requires`` defaults to ``edit``; ``Copy`` and ``SelectAll`` are
``view``"; and "only ``EditorWrapper``'s handler subscriptions are filtered", so a signal that is
no command reaches every tab. ``BaseEditor.accepts_command``: called "after the session's access
tier has already admitted the command ... override to refuse commands the editor's current state
does not allow".
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.access.tier import AccessTier
from haywire.core.signals import Copy, Delete, Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import press_key, text_in
from tests.ui.slots.on_slot import EDITOR_PRELUDE, EditorLibrary, binding, editor_library_in, panel_of, press

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_COMMANDS = (
    EDITOR_PRELUDE
    + '''
from dataclasses import dataclass

from haywire.api.workbench import Copy, Delete, Signal, react_on


@dataclass(frozen=True)
class Tick(Signal):
    """A signal that is no command."""


@editor(
    default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Sheet", requires=AccessTier.VIEW
)
class Sheet(BaseEditor):
    """Shows the commands it got; refuses them while locked, and otherwise takes what an editor takes."""

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.got = []
        self.locked = False
        self._got = None

    def draw(self, context, container):
        with container:
            self._got = ui.label("").props("data-mark=got")
            ui.button("lock", on_click=self._toggle).props("data-action=lock")

    def _toggle(self):
        self.locked = not self.locked

    def accepts_command(self, context, command):
        return not self.locked and super().accepts_command(context, command)

    @react_on(Copy, Delete, Tick)
    def on_signal(self, ctx, signal):
        self.got.append(type(signal).__name__)
        self._got.set_text(" ".join(self.got))
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editor, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("commands"), {"commands": _COMMANDS}
    ) as library:
        yield library


@pytest.fixture
def principal(studio: Any, tier: Any) -> Any:
    """Sign ``alice`` in on the session, as the page handler does from her cookie: ``principal(tier)``."""

    def sign_in(held: AccessTier) -> None:
        tier(held)
        studio.session.context.principal = "alice"

    return sign_in


async def _two_sheets(user: Any, studio: Any, open_shell: Any, editors: EditorLibrary) -> tuple[str, str]:
    """Open the shell with two documents of ``Sheet``, ``a`` and ``b``; return their tabs."""
    sheet = editors.editor("commands", "Sheet")
    await open_shell()
    for document in ("a", "b"):
        with user:
            studio.session.publish(Reveal(editor=sheet, binding_id=document))
    return binding(sheet, "a"), binding(sheet, "b")


def _publish(user: Any, studio: Any, signal: Any) -> None:
    with user:
        studio.session.publish(signal)


def _got(user: Any, tab: str) -> str:
    return text_in(user, EDIT, tab, "got")


async def test_a_command_reaches_only_the_tab_it_is_addressed_to(studio_user, studio, open_shell, editors):
    a, b = await _two_sheets(studio_user, studio, open_shell, editors)

    _publish(studio_user, studio, Copy(binding_id=a))

    assert (_got(studio_user, a), _got(studio_user, b)) == ("Copy", "")


@pytest.mark.parametrize(
    ("held", "command", "delivered"),
    [
        (AccessTier.VIEW, Delete, False),
        (AccessTier.EDIT, Delete, True),
        (AccessTier.VIEW, Copy, True),
    ],
    ids=["below-its-tier", "at-its-tier", "a-view-command"],
)
async def test_a_command_reaches_its_tab_only_at_the_tier_it_requires(
    studio_user, studio, open_shell, editors, principal, held: AccessTier, command: Any, delivered: bool
):
    """``Delete`` requires ``edit`` (the default), ``Copy`` only ``view``."""
    principal(held)
    a, _b = await _two_sheets(studio_user, studio, open_shell, editors)

    _publish(studio_user, studio, command(binding_id=a))

    assert _got(studio_user, a) == (command.__name__ if delivered else "")


async def test_a_signal_that_is_no_command_reaches_every_tab_whatever_the_tier(
    studio_user, studio, open_shell, editors, principal
):
    principal(AccessTier.VIEW)
    a, b = await _two_sheets(studio_user, studio, open_shell, editors)

    _publish(studio_user, studio, editors.module("commands").Tick())

    assert (_got(studio_user, a), _got(studio_user, b)) == ("Tick", "Tick")


async def test_an_editor_that_refuses_a_command_does_not_get_it(studio_user, studio, open_shell, editors):
    a, _b = await _two_sheets(studio_user, studio, open_shell, editors)
    press(studio_user, panel_of(studio_user, EDIT, a), "lock")

    _publish(studio_user, studio, Copy(binding_id=a))
    assert _got(studio_user, a) == ""

    press(studio_user, panel_of(studio_user, EDIT, a), "lock")
    _publish(studio_user, studio, Copy(binding_id=a))
    assert _got(studio_user, a) == "Copy"


async def test_a_key_press_reaches_the_tab_it_was_aimed_at(studio_user, studio, open_shell, editors):
    """The editor claims ``Copy``'s keys by its handler; the press names the tab last clicked in."""
    a, b = await _two_sheets(studio_user, studio, open_shell, editors)

    press_key(studio_user, Copy.command_id, b)

    assert (_got(studio_user, a), _got(studio_user, b)) == ("", "Copy")
