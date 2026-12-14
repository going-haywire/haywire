# barn/haybale-haystack/haybale_haystack/panels/file_browser/menu/file.py
"""OpenInHaystackMenuPanel — the graph-file menu's entry that loads a graph into the haystack.

A panel on haybale-studio's ``GraphFileMenu``, which shows in the file browser's menu for a
``.haywire`` file and on its own for the examples of Component Detail and the Library Detail;
the surface decides that the file is a graph. On click, resolves a Haystack entry for the
path via ``ctx.app_data[HaystackState].open_graph(path)``. This only adds the graph to the
haystack list — it does NOT reveal a GraphEditor tab. The user opens it in an editor by
selecting the new entry from the haystack list.

Kept in haybale-haystack, not beside haybale-studio's file-menu panels, because it depends on
HaystackState: haybale-studio does not know the haystack.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from haybale_haystack.states.haystack_state import HaystackState
from haybale_studio.states.file_browser_state import FileBrowserState
from haybale_studio.surfaces import FileActions, GraphFileMenu
from haywire.api.workbench import BasePanel, PanelLayout, hui, panel

if TYPE_CHECKING:
    from haywire.api.workbench import SessionContext


# --8<-- [start:open_in_haystack_menu_panel]
@panel(
    surface=GraphFileMenu,
    label="Load into Haystack",
    description="Load a .haywire graph file into the Haystack (does not open an editor tab).",
    icon=hui.icon.graph,
    order=10,
)
class OpenInHaystackMenuPanel(BasePanel):
    """Load a .haywire graph file into the Haystack (does not open an editor tab)."""

    actions: FileActions

    def draw(
        self,
        ctx: SessionContext,
        layout: PanelLayout,
    ) -> None:
        path = ctx.data[FileBrowserState].right_clicked_file
        if path is None:
            return

        def _do_load() -> None:
            hs = ctx.app_data.get(HaystackState)
            if hs is None:
                return
            hs.open_graph(path)

        with layout:
            hui.menu_row(
                "Load into Haystack",
                icon=hui.icon.graph,
                on_click=_do_load,
            )


# --8<-- [end:open_in_haystack_menu_panel]
