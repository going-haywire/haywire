# barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py
"""The canvas right-click menu, as a small tree of surfaces.

``GraphContextPanel`` owns the arrangement — an icon shortcut row along the
top edge and a prime area below — and renders both region surfaces into the
*same* popup. It implements none of ``GraphActions`` itself
(``SessionContextMenuProvider`` does), so it **pipes**: ``render_surface``
passes ``self.actions`` down without being told, and a panel two levels below
reaches the provider without either panel naming it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from nicegui import ui

from haybale_graph_editor.panels.node_menu_builder import NodeMenuBuilder
from haybale_graph_editor.signals import SearchNodes
from haybale_graph_editor.surfaces import (
    GraphActions,
    GraphContext,
    GraphContextBody,
    GraphMoreActions,
    GraphToolBar,
    NodeSearch,
)
from haywire.api.workbench import AccessTier, BasePanel, PanelLayout, Paste, hui, panel
from haywire.core.node.info import NodeInfo

if TYPE_CHECKING:
    from haywire.api.workbench import SessionContext


# --8<-- [start:graph_context_panel]
@panel(
    surface=GraphContext,
    hosts=(GraphToolBar, GraphContextBody),
    label="Graph Context",
    description="Layout-only root of the canvas menu: shortcut row, then prime area.",
    icon=hui.icon.canvas,
    order=0,
)
class GraphContextPanel(BasePanel):
    """Layout-only root of the canvas menu: shortcut row, then prime area."""

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            _close_on_escape()
            with ui.row().classes("items-center justify-end gap-1 w-full"):
                self.render_surface(GraphToolBar, ctx)
            with ui.column().classes("w-full"):
                self.render_surface(GraphContextBody, ctx)


# --8<-- [end:graph_context_panel]


@panel(
    surface=GraphToolBar,
    label="Paste",
    description="Paste at the click position, as an icon shortcut.",
    icon=hui.icon.paste,
    order=10,
)
class PastePanel(BasePanel):
    """Paste at the click position, as an icon shortcut.

    Declares no ``poll``: the OS clipboard is not readable synchronously at
    poll time, so the shortcut is always shown and the handler reports
    "Nothing to paste". There is deliberately no ``ctx.app.clipboard``
    predicate to gate on.
    """

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.icon_action(
                hui.icon.paste, tooltip="Paste", on_click=self.actions.paste_at_click, command=Paste
            )


@panel(
    surface=GraphToolBar,
    label="Focus on Graph",
    description="Fit the viewport to show every node in the graph, as an icon shortcut.",
    icon=hui.icon.focus_graph,
    order=20,
)
class FocusGraphPanel(BasePanel):
    """Fit the viewport to show every node in the graph, as an icon shortcut."""

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.icon_action(
                hui.icon.focus_graph,
                tooltip="Focus on Graph",
                on_click=self.actions.focus_on_graph,
            )


@panel(
    surface=GraphToolBar,
    label="Trim Canvas",
    description="Centre every node on a canvas trimmed to them, then fit the view, as an icon shortcut.",
    icon=hui.icon.trim_canvas,
    order=25,
)
class TrimCanvasPanel(BasePanel):
    """Centre every node on a canvas trimmed to them, then fit the view, as an icon shortcut.

    The nodes move as one undo step, leaving a margin the size of the shorter side of the box
    around them on every side.
    """

    actions: GraphActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_graph_editor.states.edit_state import EditState

        graph = ctx.data[EditState].active_graph
        return graph is not None and len(graph.node_wrappers) >= 1

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.icon_action(
                hui.icon.trim_canvas,
                tooltip="Trim Canvas",
                on_click=self.actions.trim_canvas,
            )


@panel(
    surface=GraphToolBar,
    label="Search Nodes",
    description="Open the node search at the click position, as an icon shortcut.",
    icon=hui.icon.node_search,
    order=5,
)
class SearchNodesToolbarPanel(BasePanel):
    """Open the node search at the click position, as an icon shortcut.

    The menu gives way to the search, which takes over a connection being dragged.
    """

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.icon_action(
                hui.icon.node_search,
                tooltip="Search Nodes",
                on_click=self.actions.open_node_search,
                command=SearchNodes,
            )


@panel(
    surface=GraphToolBar,
    label="New Node",
    description="Open the New Node wizard, as an icon shortcut.",
    icon=hui.icon.node_new,
    order=30,
    requires=AccessTier.ADMIN,
)
class NewNodeToolbarPanel(BasePanel):
    """Open the New Node wizard, as an icon shortcut.

    The wizard writes a new node class into a library, from a template or a
    copy of an existing node. Place later puts the node at this click.
    """

    actions: GraphActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_graph_editor.states.edit_state import EditState

        return ctx.data[EditState].active_graph is not None

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.icon_action(
                hui.icon.node_new,
                tooltip="New Node…",
                on_click=self.actions.open_new_node_wizard,
            )


# --8<-- [start:graph_more_panel]
@panel(
    surface=GraphToolBar,
    hosts=(GraphMoreActions,),
    label="More Actions",
    description='The "…" — a panel that is itself a host.',
    icon="more_horiz",
    order=999,
)
class GraphMorePanel(BasePanel):
    """The "…" — a panel that is itself a host.

    The provider travels one hop further by the pipe default, so a panel
    landing on ``GraphMoreActions`` reaches it through three hops without any
    of them being an inherited tree edge.

    An empty flyout greys this row retroactively: ``GraphMoreActions`` is an
    extension point, and its resting state is having nothing on it.
    """

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            with hui.dropdown("more_horiz", tooltip="More actions", closes=True):
                self.render_surface(GraphMoreActions, ctx)


# --8<-- [end:graph_more_panel]


@panel(
    surface=GraphContextBody,
    label="Create Node",
    description="The node categories, each a row that opens its nodes.",
    icon=hui.icon.add,
    order=0,
)
class CreateNodeMenuPanel(BasePanel):
    """The node categories, each a row that opens its nodes.

    Picking a node creates it at the click. Searching is the ``NodeSearch`` popup's
    (Shift+A, or the toolbar's search icon).
    """

    actions: GraphActions

    def draw(
        self,
        ctx: SessionContext,
        layout: PanelLayout,
    ) -> None:
        node_factory = ctx.app.node_factory
        if node_factory is None:
            with layout:
                hui.error_label("No node factory available.")
            return

        # The node rows are not menu rows, so they close the menu themselves.
        dismiss = hui.menu_dismiss()

        with layout:
            _node_menu_builder(self.actions, ctx, dismiss).create_category_rows()


@panel(
    surface=NodeSearch,
    label="Search Nodes",
    description="A search field whose results create a node at the search's position.",
    icon=hui.icon.node_search,
    order=0,
)
class NodeSearchPanel(BasePanel):
    """A search field whose results create a node at the search's position.

    The field has focus when the popup opens. Up and Down move through the results,
    Enter creates the highlighted node, Escape closes the search.
    """

    actions: GraphActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        node_factory = ctx.app.node_factory
        if node_factory is None:
            with layout:
                hui.error_label("No node factory available.")
            return

        dismiss = hui.menu_dismiss()
        # During a drag the search opens with the token that keeps the nodes the drag wires to.
        pending = self.actions.pending_connection() or {}
        token = _drag_token(
            pending.get("pin_dir", ""), pending.get("type") or [pending.get("data_type") or ""]
        )

        with layout:
            _close_on_escape()
            _node_menu_builder(self.actions, ctx, dismiss).create_search(
                on_dismiss=dismiss, initial=f"{token} " if token else ""
            )


def _drag_token(dragged_direction: str, chain: list[str]) -> str:
    """The search token that keeps the nodes a dragged wire fits (see ``NodeQuery``), or ``""``.

    ``in:T`` for a dragged outlet or swinglet, ``out:T`` for a dragged inlet, ``T`` the type
    the drag's values travel as, by registry id with its elements in brackets
    (``ARRAY[FILE_PATH]``). Empty when the drag carries no type.
    """
    ids = [key.rsplit(":", 1)[-1] for key in chain if key]
    prefix = {"outlet": "in", "swinglet": "in", "inlet": "out"}.get(dragged_direction)
    if not ids or prefix is None:
        return ""
    return f"{prefix}:{'['.join(ids)}{']' * (len(ids) - 1)}"


def _close_on_escape() -> None:
    """Close the menu being drawn on Escape, wherever the focus is.

    Closing resumes a connection drag the canvas paused for the menu, which the canvas
    leaves to the menu (#488). A focused text field handles its own Escape.
    """
    dismiss = hui.menu_dismiss()
    ui.keyboard(lambda e: dismiss() if e.key.name == "Escape" and e.action.keydown else None)


def _node_menu_builder(
    actions: GraphActions, ctx: SessionContext, dismiss: Callable[[], None]
) -> NodeMenuBuilder:
    """A builder whose pick creates the node at the click and closes the menu.

    A right-click on a node from a library makes it the session's active component.
    """

    def _on_node_selected(node_info: NodeInfo) -> None:
        actions.create_node_at_click(node_info.identity.registry_key)
        dismiss()

    def _on_context_click(node_info: NodeInfo) -> None:
        if node_info.library is not None:
            # Assigning emits SessionContext.active_component synthetically.
            ctx.active_component = node_info.identity.registry_key

    return NodeMenuBuilder(
        ctx.app.node_factory,
        on_node_selected=_on_node_selected,
        on_context_click=_on_context_click,
    )


@panel(
    surface=GraphMoreActions,
    label="Reset Node Detail",
    description="Make every node in the graph follow the graph's detail rank again.",
    icon=hui.icon.reset,
    order=10,
)
class ResetNodeCardsMenuPanel(BasePanel):
    """Make every node in the graph follow the graph's detail rank again.

    The graph tier is only as useful as its reach, and "unset tracks, set
    ignores" means it loses reach every time a user re-ranks one node by hand.
    This is the way back — the graph-wide counterpart to the selection-scoped
    reset on the node menu (ADR 0032). Collapse is out of scope: it is no
    longer inherited from the graph, so a node's own collapse state has
    nothing to reset back to.

    It lives behind the "…" rather than in the prime area because it is a
    correction, not a routine command: reached when the graph-level detail
    stops covering everything, which is rare and puzzling enough to be worth
    hunting for.
    """

    actions: GraphActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_graph_editor.states.edit_state import EditState

        return ctx.data[EditState].active_graph is not None

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.menu_row(
                "Reset Node Detail",
                icon=hui.icon.reset,
                tooltip=(
                    "Clear every node's own detail rank, so all of them follow this graph's setting again"
                ),
                on_click=self._reset,
            )

    def _reset(self) -> None:
        """Report the count.

        A reset that finds nothing to clear looks broken
        otherwise, and "nothing to clear" is the common case.
        """
        from nicegui import ui as _ui

        cleared = self.actions.clear_node_card_overrides()
        if cleared:
            _ui.notify(f"{cleared} node(s) now follow the graph", type="positive")
        else:
            _ui.notify("Every node already follows the graph", type="info")


@panel(
    surface=GraphMoreActions,
    label="Arrange All",
    description="Lay out every node in the graph as one undo step.",
    icon=hui.icon.arrange_all,
    order=20,
)
class ArrangeAllMenuPanel(BasePanel):
    """Lay out every node in the graph as one undo step.

    Each part of the graph not connected to the rest becomes a band of its own; locked nodes
    stay where they are.
    """

    actions: GraphActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_graph_editor.states.edit_state import EditState

        graph = ctx.data[EditState].active_graph
        return graph is not None and len(graph.node_wrappers) >= 2

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            hui.menu_row("Arrange All", icon=hui.icon.arrange_all, on_click=self.actions.arrange_graph)
