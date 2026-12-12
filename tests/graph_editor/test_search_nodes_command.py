"""Shift+A reaches the graph editor as ``SearchNodes`` (#488)."""

from __future__ import annotations

import pytest

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_graph_editor.signals import SearchNodes
from haywire.core.access import AccessTier
from haywire.ui.keymap import build_keymap

pytestmark = pytest.mark.unit


def test_shift_a_is_bound_to_search_nodes_in_the_graph_editor():
    keymap = build_keymap({"graph": GraphEditor}, lambda tier: True)

    assert keymap.editors["graph"]["Shift+A"].command is SearchNodes
    assert not [clash for clash in keymap.clashes if clash.combo == "Shift+A"]


def test_an_operator_is_denied_the_search():
    """Creating a node needs edit access.

    The key stays bound, so the press reaches the server, which refuses it.
    """
    keymap = build_keymap({"graph": GraphEditor}, lambda tier: tier.rank <= AccessTier.OPERATE.rank)

    assert SearchNodes.command_id in keymap.denied
