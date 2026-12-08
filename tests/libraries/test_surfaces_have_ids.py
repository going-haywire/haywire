# tests/libraries/test_surfaces_have_ids.py
"""Every Surface in the in-tree libraries declares an id and registers under it."""

from __future__ import annotations


def test_edge_split_get_panels_are_disjoint_and_neither_is_empty():
    """The id split above is necessary but not sufficient: this is the split
    that actually matters — EdgeInspector (the properties tab) and EdgeMenu
    (the right-click menu) must show DIFFERENT panels, or the whole point of
    splitting EdgeFocus in two is defeated. Registers the real, in-tree panel
    classes for both surfaces (not synthetic test doubles) and checks
    get_panels() against a fresh registry, since @panel does not
    self-register.
    """
    from haybale_graph_editor.panels.graph.menu.edge.edge import (
        DeleteEdgeMenuPanel,
        EdgeErrorsMenuPanel,
        EdgeWarningsMenuPanel,
        InsertRerouteMenuPanel,
        ReconnectEdgeMenuPanel,
    )
    from haybale_graph_editor.panels.properties.introspect.edge import (
        EdgeErrorsPanel,
        EdgePathPanel,
        EdgeStatsPanel,
        EdgeWarningsPanel,
    )
    from haybale_graph_editor.surfaces import EdgeInspector, EdgeMenu
    from haywire.core.library.identity import LibraryIdentity
    from haywire.ui.panel.registry import PanelRegistry

    identity = LibraryIdentity(
        label="Graph Editor Test",
        version="0.0.1",
        folder_path="/tmp/edge-split-test",
        module_name="haybale_graph_editor",
        name="graph_editor",
    )

    registry = PanelRegistry()
    menu_panels = (
        EdgeErrorsMenuPanel,
        EdgeWarningsMenuPanel,
        InsertRerouteMenuPanel,
        DeleteEdgeMenuPanel,
        ReconnectEdgeMenuPanel,
    )
    inspector_panels = (EdgeErrorsPanel, EdgeWarningsPanel, EdgeStatsPanel, EdgePathPanel)
    for menu_cls in menu_panels:
        registry._register_class(menu_cls, identity)
    for inspector_cls in inspector_panels:
        registry._register_class(inspector_cls, identity)

    menu_result = registry.get_panels(EdgeMenu)
    inspector_result = registry.get_panels(EdgeInspector)

    assert menu_result, "EdgeMenu must have at least one panel"
    assert inspector_result, "EdgeInspector must have at least one panel"
    assert set(menu_result).isdisjoint(inspector_result), (
        "EdgeMenu and EdgeInspector must show disjoint panel sets — the whole "
        "point of splitting EdgeFocus into inspector/menu halves"
    )
    assert set(menu_result) == set(menu_panels)
    assert set(inspector_result) == set(inspector_panels)


def _make_ctx_with_edit_stub():
    """Build a stand-in SessionContext-shaped object whose ``data[EditState]``
    yields a stub with bare field values matching the post-migration
    signal_field API (production code reads ``edit.selected_nodes``, not
    ``edit.selected_nodes.value``).

    Bypasses the LibraryStateContainer class-identity check (the test's
    ``EditState`` reference may be a different class object than the one
    ``SelectionMenu.poll`` resolves to after library hot-reload).
    """
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    edit_stub = SimpleNamespace(
        active_graph=None,
        active_graph_path=None,
        active_node=None,
        active_edge=None,
        active_port=None,
        selected_nodes=set(),
        selected_edges=set(),
        clipboard=None,
    )
    data = MagicMock()
    data.__getitem__.return_value = edit_stub

    return SimpleNamespace(
        active_graph=None,
        active_graph_path=None,
        active_node=None,
        active_edge=None,
        active_port=None,
        selected_nodes=set(),
        selected_edges=set(),
        clipboard=None,
        data=data,
        app=MagicMock(),
        session_id="t",
    ), edit_stub


def test_selection_menu_polls_true_when_nodes_selected():
    from haybale_graph_editor.surfaces import SelectionMenu

    ctx, edit_stub = _make_ctx_with_edit_stub()
    assert SelectionMenu.poll(ctx) is False  # nothing selected

    edit_stub.selected_nodes = {"node-1"}
    assert SelectionMenu.poll(ctx) is True
