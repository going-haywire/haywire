"""SelectionToolbar: a root surface of its own, hosting SelectionMenu behind the ⋯."""

from __future__ import annotations

from haybale_graph_editor.surfaces import SelectionToolbar


def test_toolbar_surface_polls_like_the_selection_menu(make_ctx_with_selection):
    # poll() is True iff there is a non-empty selection (any node/edge).
    ctx_empty = make_ctx_with_selection(nodes=set(), edges=set())
    ctx_one = make_ctx_with_selection(nodes={"n1"}, edges=set())
    assert SelectionToolbar.poll(ctx_empty) is False
    assert SelectionToolbar.poll(ctx_one) is True
