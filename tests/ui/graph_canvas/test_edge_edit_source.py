"""The edge menu's Edit Source: the adapters behind an edge, offered from admin on (#657).

``EditEdgeMenuPanel`` draws an Edit Source submenu with one row per adapter in the edge's chain;
each row opens the adapter's source in the Component Source editor, which needs admin
(``docs/guides/security.md`` §9). Below admin the submenu is not drawn: its rows would open
nothing.

A real graph editor (``tests/graph_editor/real_editor.py``) holds two probe nodes joined from an
int outlet to a float inlet, which the test library's adapter converts. The menu opens as the
browser's right-click on the edge does; rows are found by their icons (CS-V6).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from tests.graph_editor.real_editor import open_graph_editor
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row
from tests.graph_editor.test_structure_edits import _edge_menu

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PROBE = "haybale-testing:node:EdgeLinkProbeNode"


def _adapted(entry: Any) -> None:
    """Join the first probe's int outlet to the second's float inlet: an edge with an adapter."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "int_outlet", b, "float_inlet")


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
async def test_an_edges_edit_source_is_offered_from_admin_on(studio_user, studio, tier, held, offered):
    tier(held)
    opened = await open_graph_editor(studio_user, studio, nodes=[_PROBE, _PROBE], prepare=_adapted)
    (edge,) = opened.entry.graph.edge_wrappers.values()
    assert edge.edge.chain_adapter_keys, "the edge converts through an adapter"

    menu = await _edge_menu(studio_user, opened)

    adapter_rows = [el for el in menu.descendants() if _is_row(el) and _icon_of(el) == hui.icon.adapter]
    assert bool(adapter_rows) is offered
