"""A reveal that names no editor, answered by the editor class that claims it with ``@reveal_on``.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editors and
the reveals they claim are a library of the test's own, scanned into the session's editor registry
once for the file; the test publishes a reveal on the session's bus, as core or another library
publishes ``RevealSource``, and reads the slot's tabs off the page.

``ShowFile`` is claimed by three editors, each of which decides by the file: ``PyViewer`` (``.py``)
and ``MdViewer`` (``.md``), whose hooks point the session's ``active_component`` at the file before
the tab draws, and ``Broken``, whose hook raises. ``ShowNote`` is claimed by ``Notes``, one tab on
demand. ``ShowDraft`` is claimed by ``Drafts``, one tab per document.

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
  binding id"; ``on_context`` is "one, on demand".
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.session.handlers import reveal_on
from haywire.core.signals import Reveal, SelectionMoved
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    editor_library_in,
    marks_in,
    panel_of,
    shown_in,
    tabs_in,
)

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
