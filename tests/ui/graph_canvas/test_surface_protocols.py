"""Each surface's ``provides`` Protocol is runtime_checkable and states its own contract.

``render_surface`` validates a *chosen* host with ``isinstance``; it never
chooses one structurally. A Protocol that is not ``@runtime_checkable`` would
raise ``TypeError`` there — deep in a flyout, with no useful frame — which is
why ``Surface.__init_subclass__`` rejects one at class-definition time.
"""

from __future__ import annotations

from haybale_graph_editor.surfaces import (
    SelectionActions,
)
from tests.protocol_stubs import protocol_verbs


def test_both_hosts_of_selection_menu_satisfy_its_protocol():
    """SelectionMenu has TWO hosts: the context-menu provider and the toolbar,
    whose ⋯ renders the same surface.

    ``render_surface`` isinstance-checks the host against ``provides``, so a
    verb added to ``SelectionActions`` and implemented on only one of them does
    not fail at the missing row — it fails the whole menu, at the other host.
    The toolbar delegates rather than reimplements, so keeping up is one line
    per verb; forgetting it is silent until someone opens that ⋯.
    """
    from haybale_graph_editor.editors.graph_canvas.handlers.context_menu import (
        SessionContextMenuProvider,
    )
    from haybale_graph_editor.editors.graph_canvas.handlers.selection_toolbar import (
        SelectionToolbarProvider,
    )

    verbs = protocol_verbs(SelectionActions)
    assert verbs, "SelectionActions declares no verbs — this test would be vacuous"

    for host in (SessionContextMenuProvider, SelectionToolbarProvider):
        missing = sorted(v for v in verbs if not hasattr(host, v))
        assert not missing, (
            f"{host.__name__} does not implement {missing} from SelectionActions — "
            f"every host of SelectionMenu must satisfy it or the menu fails to render"
        )
