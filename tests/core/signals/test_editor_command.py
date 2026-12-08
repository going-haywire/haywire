"""EditorCommand base and the core editor-command vocabulary."""

from __future__ import annotations

import pytest

from haywire.core.access.tier import AccessTier
from haywire.core.signals.keys import normalize_combo
from haywire.core.signals.signal import EditorCommand
from haywire.core.signals.vocabulary import (
    Copy,
    Cut,
    Delete,
    Duplicate,
    Paste,
    Redo,
    SelectAll,
    Undo,
)

COMMANDS = [Copy, Cut, Paste, Duplicate, Delete, Undo, Redo, SelectAll]


@pytest.mark.parametrize("cmd", COMMANDS)
def test_default_keys_are_normalized(cmd):
    for key in cmd.default_keys:
        assert key == normalize_combo(key)


def test_a_command_requires_edit_by_default():
    assert EditorCommand.requires is AccessTier.EDIT


def test_the_graph_editor_keymap_binds_toggle_stage_view_without_conflict():
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haywire.core.signals.vocabulary import ToggleStageView
    from haywire.ui.keymap import build_keymap

    keymap = build_keymap({"graph": GraphEditor}, lambda tier: True)

    assert ToggleStageView in keymap.editor_commands("graph")
    assert (keymap.reserved, keymap.invalid, keymap.duplicate_ids) == ((), (), ())
