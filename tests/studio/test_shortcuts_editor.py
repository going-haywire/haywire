"""The Shortcuts editor: every editor's shortcuts, grouped per editor, the targeted editor's group open.

As its docstring says: one collapsible group per editor, ordered by label. The group of the editor
that receives key presses (the target) opens and carries an ``active`` tag, and the others close;
targeting an editor without shortcuts, this one included, leaves the groups as they are. A command
that loses its key to another command of the same editor is marked with the command that holds it.

The studio's real shell (``real_shell.py``) holds the editor in its context slot. The keymap is the
session's (``SessionContext.keymap``), set as the shell sets it, here from editor classes of the
test's own, as a library would declare them; the target is reported as the browser's key listener
reports it (``KeymapListener``'s ``hw-target``, which NiceGUI names ``hwTarget``).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction

from haybale_studio.editors.shortcuts_editor import ShortcutsEditor
from haywire.api.workbench import hui
from haywire.core.session.handlers import react_on
from haywire.core.signals import Copy, Delete, EditorCommand, Reveal, Undo
from haywire.core.signals.keys import format_combo
from haywire.ui.components.keymap.keymap_listener import KeymapListener
from haywire.ui.editor.identity import SlotName
from haywire.ui.keymap import Keymap, build_keymap
from tests.studio.real_shell import binding, shown_in, shown_panel

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_GRAPH_KEY = "lib:editors:Graph"
# Its key sorts after the Graph editor's and its label before, so an order by key shows.
_CODE_KEY = "lib:editors:x-code"
_CLASH_KEY = "lib:editors:Clashy"


@dataclass(frozen=True, kw_only=True)
class _FirstK(EditorCommand):
    command_id: ClassVar[str] = "aaa.first_k"
    label: ClassVar[str] = "First K"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+K",)


@dataclass(frozen=True, kw_only=True)
class _SecondK(EditorCommand):
    command_id: ClassVar[str] = "zzz.second_k"
    label: ClassVar[str] = "Second K"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+K",)


def _identity(label: str) -> Any:
    return SimpleNamespace(registry_key=f"test:{label}", label=label)


class _GraphEditor:
    class_identity = _identity("Graph")

    @react_on(Copy)
    def on_copy(self, ctx, signal): ...

    @react_on(Delete)
    def on_delete(self, ctx, signal): ...


class _CodeEditor:
    class_identity = _identity("Code")

    @react_on(Undo)
    def on_undo(self, ctx, signal): ...


class _ClashEditor:
    """Two commands on one key: the first by command id holds it (``build_keymap``)."""

    class_identity = _identity("Clashy")

    @react_on(_FirstK)
    def on_first(self, ctx, signal): ...

    @react_on(_SecondK)
    def on_second(self, ctx, signal): ...


def _keymap() -> Keymap:
    return build_keymap(
        {_GRAPH_KEY: _GraphEditor, _CODE_KEY: _CodeEditor, _CLASH_KEY: _ClashEditor},
        lambda _tier: True,
    )


def _empty_keymap() -> Keymap:
    return build_keymap({}, lambda _tier: True)


async def _open(
    user: User, studio: Any, open_shell: Any, keymap: Keymap | None, target: str | None = None
) -> None:
    """Open the shell, show the Shortcuts editor, give the session ``keymap`` and target ``target``."""
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=ShortcutsEditor))
        studio.session.context.keymap = keymap
    assert shown_in(user, SlotName.CONTEXT) == binding(ShortcutsEditor)
    if target is not None:
        _target(user, target)


def _target(user: User, binding_id: str) -> None:
    """Point key presses at ``binding_id``, as the browser's key listener reports a pointer-down."""
    assert user.client is not None
    (listener,) = [el for el in user.client.elements.values() if isinstance(el, KeymapListener)]
    UserInteraction(user, {listener}, None).trigger("hwTarget", {"binding_id": binding_id})


def _toggle(user: User, label: str, open_: bool) -> None:
    """Open or close the group ``label`` by hand, as the browser reports a click on its header."""
    UserInteraction(user, {groups(user)[label]}, None).trigger("update:modelValue", open_)


def groups(user: User) -> dict[str, ui.expansion]:
    panel = shown_panel(user, SlotName.CONTEXT)
    assert panel is not None
    return {el.text: el for el in panel.descendants() if isinstance(el, ui.expansion)}


def open_groups(user: User) -> list[str]:
    return [label for label, group in groups(user).items() if group.value]


def _texts(root: ui.element, cls: str) -> list[str]:
    return [el.text for el in [root, *root.descendants()] if cls in el.classes and hasattr(el, "text")]


def _tagged_active(group: ui.expansion) -> bool:
    return "active" in [getattr(el, "text", None) for el in group.descendants()]


async def test_one_group_per_editor_ordered_by_label(studio_user, studio, open_shell) -> None:
    await _open(studio_user, studio, open_shell, _keymap())

    assert list(groups(studio_user)) == ["Clashy", "Code", "Graph"]


async def test_the_target_editors_group_is_open_and_tagged_and_the_others_closed(
    studio_user, studio, open_shell
) -> None:
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")

    assert open_groups(studio_user) == ["Graph"]
    assert _tagged_active(groups(studio_user)["Graph"])
    assert not _tagged_active(groups(studio_user)["Code"])


async def test_a_new_target_opens_its_group(studio_user, studio, open_shell) -> None:
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")

    _target(studio_user, _CODE_KEY)

    assert open_groups(studio_user) == ["Code"]


async def test_a_target_without_shortcuts_leaves_the_groups_drawn_as_they_are(
    studio_user, studio, open_shell
) -> None:
    """A pointer-down in this editor targets it: a redraw then would replace the header under the
    pointer and swallow the click, so the groups must be the same elements after.
    """
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")
    before = groups(studio_user)

    _target(studio_user, binding(ShortcutsEditor))

    assert all(groups(studio_user)[label] is group for label, group in before.items())
    assert open_groups(studio_user) == ["Graph"]


async def test_targeting_another_document_of_the_followed_editor_leaves_the_groups_drawn(
    studio_user, studio, open_shell
) -> None:
    """The same editor's group is open already: nothing to redraw (see the test above for why it matters)."""
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")
    before = groups(studio_user)

    _target(studio_user, f"{_GRAPH_KEY}::graph-2")

    assert all(groups(studio_user)[label] is group for label, group in before.items())


async def test_a_group_opened_by_hand_stays_open_across_a_redraw(studio_user, studio, open_shell) -> None:
    """A new keymap (a hot reload) redraws the editor."""
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")

    _toggle(studio_user, "Code", True)
    _toggle(studio_user, "Graph", False)
    with studio_user:
        studio.session.context.keymap = _keymap()

    assert open_groups(studio_user) == ["Code"]


async def test_following_resumes_after_a_target_without_shortcuts(studio_user, studio, open_shell) -> None:
    await _open(studio_user, studio, open_shell, _keymap(), f"{_GRAPH_KEY}::graph-1")

    _target(studio_user, binding(ShortcutsEditor))
    _toggle(studio_user, "Code", True)
    _toggle(studio_user, "Graph", False)
    _target(studio_user, f"{_GRAPH_KEY}::graph-1")

    assert open_groups(studio_user) == ["Graph"]
    assert _tagged_active(groups(studio_user)["Graph"])


async def test_every_combo_of_a_command_is_listed_for_both_platforms(
    studio_user, studio, open_shell
) -> None:
    """``Delete`` declares two keys, ``Delete`` and ``Backspace``."""
    await _open(studio_user, studio, open_shell, _keymap())

    graph = groups(studio_user)["Graph"]
    other, mac = _texts(graph, "hw-keys-other"), _texts(graph, "hw-keys-mac")
    for combo in Delete.default_keys:
        assert format_combo(combo, mac=False) in other
        assert format_combo(combo, mac=True) in mac
    assert format_combo("Mod+C", mac=False) in other


async def test_a_shadowed_command_is_marked_with_the_command_holding_its_key(
    studio_user, studio, open_shell
) -> None:
    await _open(studio_user, studio, open_shell, _keymap())

    (warning,) = _texts(groups(studio_user)["Clashy"], "hw-text-warning")
    assert _FirstK.label in warning


@pytest.mark.parametrize("keymap", [None, _empty_keymap()], ids=["no keymap", "no editor with shortcuts"])
async def test_no_shortcuts_draws_no_groups(studio_user, studio, open_shell, keymap: Keymap | None) -> None:
    """The editor shows its empty state in place of a list.

    The keyboard icon is how this editor draws it (``ShortcutsEditor.draw``); no page names it.
    """
    await _open(studio_user, studio, open_shell, keymap)

    assert groups(studio_user) == {}
    panel = shown_panel(studio_user, SlotName.CONTEXT)
    assert panel is not None
    icons = [el.props.get("name") for el in panel.descendants() if isinstance(el, ui.icon)]
    assert hui.icon.keyboard in icons
