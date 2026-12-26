"""The editor registry as a library fills it: the editors of a scanned folder, and what the shell then shows.

A library of the test's own is written to a temporary folder and scanned into the session library
system's editor registry with ``add_folder``, as a library's enable scans its ``editors`` folder,
and taken out with ``remove_folder``, as its disable does (``tests/ui/slots/on_slot.py``). The
registry is read through its public lookups and through the studio's real shell drawn for a real
session (``tests/studio/real_shell.py``).

The expected values come from:

- the docstrings of ``@editor``: it "sets class_identity on the class. Does NOT register the
  class"; ``label`` and ``registry_id`` default to the class name; ``default_slot`` and ``opens``
  take the enum "or its string value", and "an unknown value raises ``ValueError`` at
  class-definition time"; ``order``: "lower = earlier in the bar"; and ``@editor`` "can only be
  applied to BaseEditor subclasses";
- ``reg_key``: a registry key is ``<library>:<kind>:<registry id>``;
- ``EditorRegistry``: it holds "a valid, decorated BaseEditor subclass" (``_class_filter``);
  ``add_event_subscriber`` registers "a callback for lifecycle events of a specific registry_key";
  each event goes to "each event's per-key callbacks";
- ``docs/architecture/studio/app-shell/app-shell-arch.md``: ``required`` editors "come from the
  registry ... each slot adds them when it is built".

That a failing per-key callback does not keep the event from the next one is the code's own
behaviour (``_fan_out`` logs and goes on), written in no doc: a characterization.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui

from haywire.core.access import AccessTier
from haywire.core.registry.lifecycle_event import LifeCycleEventType
from haywire.ui.editor.base import BaseEditor
from haywire.ui.editor.decorator import editor
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    drop_editor_library,
    editor_library_in,
    tab_of,
    tabs_in,
)

pytestmark = pytest.mark.integration

ACTION, EDIT = SlotName.ACTION, SlotName.EDIT

_LISTED = (
    EDITOR_PRELUDE
    + '''
@editor(registry_id="listed", label="Listed", icon="star", default_slot="action", order=2)
class Listed(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("listed")


@editor(default_slot=SlotName.ACTION, order=1)
class Unnamed(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("unnamed")


@editor(default_slot="edit", opens="on_payload", label="Pages")
class Pages(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("pages")


class Undecorated(BaseEditor):
    """A ``BaseEditor`` subclass without ``@editor``: a base for others, never an editor itself."""

    def draw(self, context, container):
        pass


class NotAnEditor:
    """A class of the module that is no editor, though it is named like one."""

    class_identity = None
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("registry"), {"listed": _LISTED}
    ) as library:
        yield library


def _keys(library: EditorLibrary) -> set[str]:
    """The registry keys the registry holds for ``library``'s editors."""
    prefix = f"{library.identity.name}:"
    return {key for key in library.registry.list_names() if key.startswith(prefix)}


def _mine(library: EditorLibrary, tabs: list[str]) -> list[str]:
    prefix = f"{library.identity.name}:"
    return [tab for tab in tabs if tab.startswith(prefix)]


# =============================================================================
# What a scan registers
# =============================================================================


def test_a_scanned_editor_is_found_by_its_library_kind_and_registry_id(editors):
    listed = editors.module("listed").Listed
    key = f"{editors.identity.name}:editor:listed"

    assert editors.registry.get(key) is listed
    assert editors.registry.get_by_key(key) is listed
    assert editors.registry.has(key)


def test_an_editor_with_no_registry_id_is_registered_under_its_class_name(editors):
    assert (
        editors.registry.get(f"{editors.identity.name}:editor:Unnamed") is editors.module("listed").Unnamed
    )


def test_a_scan_registers_the_decorated_editors_and_no_other_class(editors):
    """``Undecorated``, ``NotAnEditor`` and the ``BaseEditor`` the module imports stay out."""
    name = editors.identity.name

    assert _keys(editors) == {f"{name}:editor:listed", f"{name}:editor:Unnamed", f"{name}:editor:Pages"}


def test_a_library_taken_out_leaves_none_of_its_editors(library_system, tmp_path: Path):
    with editor_library_in(library_system, tmp_path, {"listed": _LISTED}) as library:
        assert len(_keys(library)) == 3

        drop_editor_library(library)

        assert _keys(library) == set()
        assert library.registry.get(f"{library.identity.name}:editor:listed") is None


# =============================================================================
# What the shell shows of them
# =============================================================================


@pytest.mark.anyio
async def test_a_slots_required_editors_sit_in_its_bar_by_their_order(studio_user, open_shell, editors):
    """``Listed`` is first in the module and names its slot by a string; ``Unnamed`` has a lower order."""
    module = editors.module("listed")

    await open_shell()

    assert _mine(editors, tabs_in(studio_user, ACTION)) == [binding(module.Unnamed), binding(module.Listed)]


@pytest.mark.anyio
async def test_an_editor_with_no_label_shows_its_class_name(studio_user, open_shell, editors):
    """A rail icon carries its editor's label as its tooltip (``BaseEditor.draw_tab``)."""
    module = editors.module("listed")

    await open_shell()

    (tip,) = [
        el
        for el in tab_of(studio_user, ACTION, binding(module.Unnamed)).descendants()
        if isinstance(el, ui.tooltip)
    ]
    assert tip.text == "Unnamed"


@pytest.mark.anyio
async def test_an_editor_declared_to_open_per_document_by_a_string_gets_a_tab_for_each(
    studio_user, studio, open_shell, editors
):
    from haywire.core.signals import Reveal

    pages = editors.module("listed").Pages
    await open_shell()
    assert _mine(editors, tabs_in(studio_user, EDIT)) == []

    for document in ("a", "b"):
        with studio_user:
            studio.session.publish(Reveal(editor=pages, binding_id=document))

    assert _mine(editors, tabs_in(studio_user, EDIT)) == [binding(pages, "a"), binding(pages, "b")]


# =============================================================================
# A declaration the decorator refuses
# =============================================================================


@pytest.mark.parametrize(
    ("declared", "error"),
    [
        ({"default_slot": "middle"}, ValueError),
        ({"opens": "per_documnt"}, ValueError),
        ({"requires": "root"}, ValueError),
        ({"colour": "red"}, TypeError),
    ],
    ids=["slot", "opens", "requires", "unknown-key"],
)
def test_a_declaration_with_a_value_the_editor_cannot_have_is_refused_when_its_class_is_defined(
    declared: dict[str, str], error: type[Exception]
):
    with pytest.raises(error):

        @editor(**declared)
        class _Declared(BaseEditor):  # pyright: ignore[reportUnusedClass]
            def draw(self, context: Any, container: Any) -> None:  # pragma: no cover - never drawn
                pass


def test_only_an_editor_class_can_be_declared_one():
    with pytest.raises(TypeError, match="NotAnEditor"):

        @editor(default_slot=SlotName.EDIT)
        class NotAnEditor:  # pyright: ignore[reportUnusedClass]
            pass


@pytest.mark.anyio
@pytest.mark.parametrize(("held", "offered"), [(AccessTier.OPERATE, False), (AccessTier.EDIT, True)])
async def test_an_editor_that_declares_no_tier_is_offered_from_edit_up(
    studio_user, studio, open_shell, tier, editors, held: AccessTier, offered: bool
):
    """The canon: an editor "that does not declare ``requires=`` is hidden below ``edit``"."""
    listed = editors.module("listed").Listed
    tier(held)
    studio.session.context.principal = "alice"

    await open_shell()

    assert (binding(listed) in tabs_in(studio_user, ACTION)) is offered


# =============================================================================
# Who hears a key's lifecycle
# =============================================================================


def _take_out_hearing(library: EditorLibrary, subscribers: dict[str, list[Any]]) -> None:
    """Subscribe ``subscribers`` (registry key to callbacks) and take the library out; unsubscribe after."""
    try:
        for key, callbacks in subscribers.items():
            for callback in callbacks:
                library.registry.add_event_subscriber(key, callback)
        drop_editor_library(library)
    finally:
        for key, callbacks in subscribers.items():
            for callback in callbacks:
                library.registry.remove_event_subscriber(key, callback)


def test_a_key_subscriber_hears_its_editor_removed_and_nothing_of_another(library_system, tmp_path: Path):
    heard: list[tuple[str, LifeCycleEventType]] = []
    with editor_library_in(library_system, tmp_path, {"listed": _LISTED}) as library:
        listed = f"{library.identity.name}:editor:listed"

        _take_out_hearing(
            library, {listed: [lambda event: heard.append((event.registry_key, event.event_type))]}
        )

    assert heard == [(listed, LifeCycleEventType.CLASS_REMOVED)]


def test_a_key_subscriber_that_fails_does_not_keep_the_event_from_the_next(library_system, tmp_path: Path):
    """A characterization: the registry logs the failure and goes on."""
    heard: list[str] = []

    def fails(_event: Any) -> None:
        raise RuntimeError("subscriber failed")

    with editor_library_in(library_system, tmp_path, {"listed": _LISTED}) as library:
        listed = f"{library.identity.name}:editor:listed"

        _take_out_hearing(library, {listed: [fails, lambda event: heard.append(event.registry_key)]})

    assert heard == [listed]


def test_a_key_subscriber_taken_off_hears_nothing(library_system, tmp_path: Path):
    heard: list[str] = []

    def hears(event: Any) -> None:
        heard.append(event.registry_key)

    with editor_library_in(library_system, tmp_path, {"listed": _LISTED}) as library:
        listed = f"{library.identity.name}:editor:listed"
        library.registry.add_event_subscriber(listed, hears)
        library.registry.remove_event_subscriber(listed, hears)

        drop_editor_library(library)

    assert heard == []
