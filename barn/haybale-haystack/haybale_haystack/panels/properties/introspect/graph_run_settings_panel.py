# barn/haybale-haystack/haybale_haystack/panels/graph_run_settings_panel.py
"""GraphRunSettingsPanel — renders run policy settings for the active graph.

Appears on GraphInspector, showing the GraphRunSettings bag (autorestart, etc.)
for the haystack graph the active graph belongs to: inside a Group, at any depth, that is
the document holding the Group.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from haybale_graph_editor.editors.history_editor import file_container
from haybale_haystack.graph_entry import GraphEntry
from haywire.api.workbench import (
    ActiveGraphMoved,
    BasePanel,
    ExecutionInspectorSurface,
    GraphDataMutated,
    PanelLayout,
    hui,
    panel,
    render_settings,
)

if TYPE_CHECKING:
    from haywire.api.workbench import SessionContext


@panel(
    surface=ExecutionInspectorSurface,
    label="Graph Settings",
    description="Renders the GraphRunSettings for the currently active graph.",
    icon=hui.icon.graph,
    order=20,
    default_open=True,
    redraw_on=(ActiveGraphMoved, GraphDataMutated),
)
class GraphRunSettingsPanel(BasePanel):
    """Renders the GraphRunSettings of the haystack graph the active graph belongs to.

    A Group has no run settings of its own: inside one, at any depth, the panel shows
    those of the graph holding it, under that graph's name.
    """

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        # Inside a Group the active graph is its interior; file_container resolves the document.
        return isinstance(file_container(ctx), GraphEntry)

    def draw(
        self,
        ctx: SessionContext,
        layout: PanelLayout,
    ) -> None:
        entry = file_container(ctx)
        if not isinstance(entry, GraphEntry):
            return

        with layout:
            hui.info_row("Graph", entry.display_name)
            render_settings(ctx, entry.run_settings, route=None)
