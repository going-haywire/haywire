"""A reveal that names no editor, answered by the editor class that claims it with ``@reveal_on``.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editors and
the reveals they claim are a library of the test's own, scanned into the session's editor registry
once for the file; the test publishes a reveal on the session's bus, as core or another library
publishes ``RevealSource``, and reads the slot's tabs off the page.

``ShowFile`` is claimed by three editors, each of which decides by the file: ``PyViewer`` (``.py``)
and ``MdViewer`` (``.md``), whose hooks point the session's ``active_component`` at the file before
the tab draws, and ``Broken``, whose hook raises. ``ShowNote`` is claimed by ``Notes``, one tab on
demand. ``ShowDraft`` is claimed by ``Drafts``, one tab per document.

A library installed, taken out or reloaded while the page is open is a library of the test's own
too (the ``editor_library`` fixture), reloaded as the file watcher reports it (``reload_editors``).

The expected values come from:

- the docstring of ``@reveal_on``: the shell reads it "off the class ... so it fires whether or not
  an instance exists, and the reveal's find-or-add creates the tab"; the hook returns ``True`` to
  proceed and ``False`` to veto; "Session state written here is visible to the tab's ``draw()``,
  which runs after"; its arguments are "``RevealSignal`` subclasses. Anything else ... raises
  ``TypeError`` at decoration time";
- ``AppShell._dispatch_reveal_signal``: "Only non-vetoing classes are revealed. A raising hook is
  logged and skipped rather than taking the other candidates down with it";
- ``docs/architecture/studio/app-shell/app-shell-arch.md``: a reveal "finds or adds the tab there,
  makes it active", and "is dropped with a warning ... when an ``on_payload`` editor gets no
  binding id"; ``on_context`` is "one, on demand"; and, as #705 asks, an editor class "a library
  installs while the page is open is offered it, one taken out is not, and a reloaded class is
  offered it in place of the old one, without a reload".
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.session.handlers import reveal_on
from haywire.core.signals import Reveal, SelectionMoved
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import reload_editors
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    drop_editor_library,
    editor_library_in,
    marks_in,
    panel_of,
    shown_in,
    tabs_in,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_REVEALS = (
    EDITOR_PRELUDE
    + '''
from dataclasses import dataclass

from haywire.api.workbench import RevealSignal, reveal_on


@dataclass(frozen=True, kw_only=True)
class ShowFile(RevealSignal):
    """Show this file: whichever viewer knows its kind answers."""


@dataclass(frozen=True, kw_only=True)
class ShowNote(RevealSignal):
    pass


@dataclass(frozen=True, kw_only=True)
class ShowDraft(RevealSignal):
    pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Broken")
class Broken(BaseEditor):
    @reveal_on(ShowFile)
    @classmethod
    def claim(cls, context, event):
        raise RuntimeError("hook failed")

    def draw(self, context, container):
        with container:
            mark("broken")


class _Viewer(BaseEditor):
    SUFFIX = ""

    @reveal_on(ShowFile)
    @classmethod
    def claim(cls, context, event):
        if not str(event.binding_id).endswith(cls.SUFFIX):
            return False
        context.active_component = event.binding_id
        return True

    def draw(self, context, container):
        with container:
            mark(f"{self.SUFFIX}:{self.wrapper.editor_binding_id.split('::', 1)[1]}")
            mark(f"seen:{context.active_component}")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="PyViewer")
class PyViewer(_Viewer):
    SUFFIX = ".py"


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="MdViewer")
class MdViewer(_Viewer):
    SUFFIX = ".md"


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Notes")
class Notes(BaseEditor):
    @reveal_on(ShowNote)
    @classmethod
    def claim(cls, context, event):
        return True

    def draw(self, context, container):
        with container:
            mark("notes")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Drafts")
class Drafts(BaseEditor):
    @reveal_on(ShowDraft)
    @classmethod
    def claim(cls, context, event):
        return True

    def draw(self, context, container):
        with container:
            mark("draft")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Plain")
class Plain(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("plain")
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("reveal_on"), {"reveals": _REVEALS}
    ) as library:
        yield library


def _cls(editors: EditorLibrary, name: str) -> Any:
    return editors.editor("reveals", name)


def _publish(user: Any, studio: Any, signal: Any) -> None:
    with user:
        studio.session.publish(signal)


def _mine(editors: EditorLibrary, tabs: list[str]) -> list[str]:
    """The tabs of ``tabs`` that are of the file's editors: the slot also holds the studio's own."""
    prefix = f"{editors.identity.name}:"
    return [tab for tab in tabs if tab.startswith(prefix)]


async def test_a_reveal_naming_no_editor_opens_a_tab_for_the_editor_that_claims_it(
    studio_user, studio, open_shell, editors
):
    """No tab of ``PyViewer`` is open, so it has no instance: only its class can answer."""
    shows = editors.module("reveals")
    py = _cls(editors, "PyViewer")
    await open_shell()
    assert _mine(editors, tabs_in(studio_user, EDIT)) == []

    _publish(studio_user, studio, shows.ShowFile(binding_id="a.py"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(py, "a.py")]
    assert shown_in(studio_user, EDIT) == binding(py, "a.py")


async def test_what_the_hook_writes_to_the_session_is_what_the_tab_draws(
    studio_user, studio, open_shell, editors
):
    shows = editors.module("reveals")
    py = _cls(editors, "PyViewer")
    await open_shell()

    _publish(studio_user, studio, shows.ShowFile(binding_id="a.py"))

    assert marks_in(panel_of(studio_user, EDIT, binding(py, "a.py"))) == [".py:a.py", "seen:a.py"]


async def test_each_claiming_editor_decides_and_only_the_one_that_proceeds_opens(
    studio_user, studio, open_shell, editors
):
    shows = editors.module("reveals")
    md = _cls(editors, "MdViewer")
    await open_shell()

    _publish(studio_user, studio, shows.ShowFile(binding_id="b.md"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(md, "b.md")]


async def test_a_reveal_every_claiming_editor_vetoes_opens_nothing(studio_user, studio, open_shell, editors):
    shows = editors.module("reveals")
    await open_shell()

    _publish(studio_user, studio, shows.ShowFile(binding_id="c.txt"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == []


async def test_a_hook_that_raises_does_not_stop_the_editors_offered_after_it(
    studio_user, studio, open_shell, editors
):
    shows = editors.module("reveals")
    broken, py = _cls(editors, "Broken"), _cls(editors, "PyViewer")
    keys = [key for key in editors.registry.list_names() if key.startswith(f"{editors.identity.name}:")]
    assert keys.index(broken.class_identity.registry_key) < keys.index(py.class_identity.registry_key), (
        "Broken is offered the reveal first"
    )
    await open_shell()

    _publish(studio_user, studio, shows.ShowFile(binding_id="a.py"))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(py, "a.py")]


@pytest.mark.parametrize("how", ["claimed", "named"])
async def test_a_reveal_of_an_editor_whose_one_tab_is_open_brings_it_forward_and_opens_no_second(
    studio_user, studio, open_shell, editors, how: str
):
    """``Notes`` opens ``on_context``, one tab on demand; claimed (``@reveal_on``) or named (``Reveal``)."""
    shows = editors.module("reveals")
    notes, plain = _cls(editors, "Notes"), _cls(editors, "Plain")
    again = shows.ShowNote() if how == "claimed" else Reveal(editor=notes)
    await open_shell()
    _publish(studio_user, studio, again)
    _publish(studio_user, studio, Reveal(editor=plain))
    assert shown_in(studio_user, EDIT) == binding(plain)

    _publish(studio_user, studio, again)

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(notes), binding(plain)]
    assert shown_in(studio_user, EDIT) == binding(notes)


@pytest.mark.parametrize(("document", "opened"), [(None, False), ("d1", True)], ids=["no-id", "an-id"])
async def test_a_claimed_reveal_of_a_per_document_editor_opens_only_with_a_document(
    studio_user, studio, open_shell, editors, document: str | None, opened: bool
):
    shows = editors.module("reveals")
    drafts = _cls(editors, "Drafts")
    await open_shell()

    _publish(studio_user, studio, shows.ShowDraft(binding_id=document))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == ([binding(drafts, document)] if opened else [])


def test_only_a_reveal_signal_can_be_claimed():
    """A signal with no ``binding_id`` or ``label`` cannot describe a reveal: refused as the module loads."""
    with pytest.raises(TypeError, match="SelectionMoved"):

        @reveal_on(SelectionMoved)  # type: ignore[misc]  # a classmethod outside a class body
        @classmethod
        def claim(cls: Any, context: Any, event: Any) -> bool:  # pragma: no cover - never decorated
            return True


# =============================================================================
# A library installed, taken out or reloaded while the page is open
# =============================================================================

_SHOWS = """
from dataclasses import dataclass

from haywire.api.workbench import RevealSignal


@dataclass(frozen=True, kw_only=True)
class ShowLive(RevealSignal):
    pass


HEARD: list[str] = []  # the version of each hook that answered a ShowLive
"""

_LIVE = (
    EDITOR_PRELUDE
    + """
from haywire.api.workbench import reveal_on

from .shows import HEARD, ShowLive


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Live")
class Live(BaseEditor):
    @reveal_on(ShowLive)
    @classmethod
    def claim(cls, context, event):
        HEARD.append("{version}")
        return True

    def draw(self, context, container):
        with container:
            mark("live")
"""
)


def _live(version: str) -> str:
    """The module ``live``: its ``Live`` claims ``ShowLive`` and records ``version`` when it answers."""
    return _LIVE.replace("{version}", version)


async def _rerouted(studio: Any, keymap: Any) -> None:
    """Wait until the shell has followed a registry batch, which it does on the page's loop after the batch.

    The routing shows nothing until a reveal is published; the session's keymap, rebuilt in the
    same callback just before it, is a new object once the shell has followed. ``keymap`` is the
    one from before the batch.
    """
    assert await eventually(lambda: studio.session.context.keymap is not keymap), "the shell followed"


async def test_an_editor_a_library_installs_while_the_page_is_open_answers_its_reveal(
    studio_user, studio, open_shell, editor_library
):
    await open_shell()
    keymap = studio.session.context.keymap

    library = editor_library({"shows": _SHOWS, "live": _live("v1")})
    live = library.editor("live", "Live")
    await _rerouted(studio, keymap)
    _publish(studio_user, studio, library.module("shows").ShowLive(binding_id="a"))

    assert shown_in(studio_user, EDIT) == binding(live, "a")


async def test_the_reveal_of_an_editor_a_library_took_out_opens_no_tab(
    studio_user, studio, open_shell, editor_library
):
    """The signal outlives the editor: another library or core may still publish it."""
    await open_shell()
    keymap = studio.session.context.keymap
    library = editor_library({"shows": _SHOWS, "live": _live("v1")})
    live = library.editor("live", "Live")
    show_live = library.module("shows").ShowLive
    await _rerouted(studio, keymap)
    _publish(studio_user, studio, show_live(binding_id="a"))
    assert binding(live, "a") in tabs_in(studio_user, EDIT), "the editor answered while installed"

    drop_editor_library(library)
    assert await eventually(lambda: binding(live, "a") not in tabs_in(studio_user, EDIT))
    # Before a negative assertion: give the shell's rebuild, queued on the loop, a turn to run.
    await asyncio.sleep(0.05)
    _publish(studio_user, studio, show_live(binding_id="b"))

    assert [tab for tab in tabs_in(studio_user, EDIT) if tab.startswith(f"{library.identity.name}:")] == []


async def test_after_a_reload_only_the_new_class_answers_the_reveal(
    studio_user, studio, open_shell, editor_library
):
    library = editor_library({"shows": _SHOWS, "live": _live("v1")})
    await open_shell()
    heard = library.module("shows").HEARD
    keymap = studio.session.context.keymap

    with studio_user:
        reload_editors(library, "live", _live("v2"))
    await _rerouted(studio, keymap)
    _publish(studio_user, studio, library.module("shows").ShowLive(binding_id="a"))

    assert heard == ["v2"]
    assert binding(library.editor("live", "Live"), "a") in tabs_in(studio_user, EDIT)
