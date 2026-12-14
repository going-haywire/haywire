"""OpenInHaystackMenuPanel — the graph-file menu's entry that loads a graph into the haystack."""

from __future__ import annotations


def test_panel_decorator_metadata():
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel as OpenInHaystackPanel
    from haybale_studio.surfaces import FileActions, GraphFileMenu

    # The @panel decorator stores metadata on class_identity
    ident = OpenInHaystackPanel.class_identity
    assert ident.surface is GraphFileMenu
    assert ident.hosts == ()
    # The verbs the panel calls come from its surface's contract, which the
    # host is checked against — a library adding a panel to another library's
    # surface needs no change there.
    assert GraphFileMenu.provides is FileActions
