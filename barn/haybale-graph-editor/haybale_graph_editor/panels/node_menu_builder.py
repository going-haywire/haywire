from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.node.factory import NodeFactory
from haywire.core.node.info import NodeInfo
from haywire.ui.elements.flyout import FlyoutSiblings, flyout_category

#: The macro root as ``_build_menu_tree`` titles it, from the ``macros/<library>``
#: path ``MacroRegistry`` stamps on every template.
_MACRO_CATEGORY = "Macros"

#: Marks macro entries wherever they sit beside nodes — the section anchor and
#: each search result.
_MACRO_ICON = "🧩"

#: The most results a search lists.
_MAX_RESULTS = 20

#: Focus the element ``<id>`` as soon as it shows and keeps the focus; gives up after ~1.5 s.
#: ``getHtmlElement`` adds the page's id prefix, which NiceGUI 4 changed from ``c`` to ``ng-``.
_FOCUS_WHEN_SHOWN = """(() => {
    let frames = 0;
    const tick = () => {
        const input = getHtmlElement(%d);
        if (input && input.getClientRects().length) {
            input.focus();
            const field = document.activeElement;
            const end = field && field.value ? field.value.length : 0;
            if (field && field.setSelectionRange) field.setSelectionRange(end, end);
            if (field === input || input.contains(field)) return;
        }
        if (++frames < 90) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
})()"""

#: The scroll bar of the search results (design guide §9.4), as objects: QScrollArea takes
#: no style string, and one breaks the whole popup's rendering.
_SCROLLBAR_PROPS = (
    ":thumb-style=\"{background: 'var(--hw-border-strong)', borderRadius: '4px', width: '4px'}\""
    " :bar-style=\"{background: 'transparent', width: '4px'}\""
)

#: The class of the search result Enter picks (design guide: active row).
_HIGHLIGHT_CLASS = "hw-list-item-active"

#: The accent ring on that result, as on a keyboard focus (design guide 2.5: active markers):
#: the active row's background alone is too faint to follow while typing.
_HIGHLIGHT_STYLE = "box-shadow: inset 0 0 0 2px var(--hw-accent)"


class NodeMenuBuilder:
    """Builds organized, hierarchical menus from node identity information.

    The identity information comes from the NodeFactory; the hierarchy follows
    the menu paths defined in node decorators (e.g., menu='core/basic').
    """

    def __init__(
        self,
        node_factory: NodeFactory,
        on_node_selected: Callable[[NodeInfo], None],
        on_context_click: Callable[[NodeInfo], None] | None = None,
    ):
        self.node_factory = node_factory
        self._on_node_selected = on_node_selected
        self._on_context_click = on_context_click
        self._menu_cache: dict[str, list[NodeInfo]] | None = None
        self._menu_tree_cache: dict | None = None
        # The keyboard search (create_search): its results, their rows, and which one Enter picks.
        self._results: list[NodeInfo] = []
        self._result_rows: list[ui.button] = []
        self._highlight = 0

    def invalidate_cache(self):
        """Invalidate menu caches when nodes are hot-reloaded."""
        self._menu_cache = None
        self._menu_tree_cache = None

    def create_node_menu(
        self,
        recent_nodes: list[str] | None = None,
        show_search: bool = True,
    ) -> ui.column:
        """Create a complete node menu with optional recent nodes and search.

        Args:
            recent_nodes: List of recently used node registry keys to show at top
            show_search: Whether to include search functionality

        Returns:
            ui.column containing the complete menu interface
        """
        with ui.column().classes("w-full gap-1") as menu_container:
            # Search functionality if requested
            if show_search:
                with ui.row().classes("w-full items-center gap-2 flex-nowrap"):
                    hui.input_field(
                        placeholder="Search nodes...",
                        on_change=lambda e: self._handle_search(e.value, menu_container),
                        autofocus=True,
                    ).classes("flex-1 max-w-xs")

                    with (
                        hui.toolbar_button(icon=hui.icon.add, tooltip="Add Node")
                        .props("flat")
                        .classes("hw-text-body hw-list-item-hover text-sm shrink-0")
                    ):
                        # Click-opened menu, raised above the popup and flown to the right.
                        with ui.menu().props(hui.FLYOUT_PROPS).style(hui.FLYOUT_Z):
                            # Top-level flyouts are siblings: opening one closes the rest.
                            top_level: FlyoutSiblings = []

                            # Recent nodes section if provided
                            if recent_nodes:
                                self._add_recent_nodes_section(recent_nodes, top_level)
                                ui.separator()

                            # Build hierarchical category tree
                            self._build_hierarchical_menu(top_level)

                # Container for search results (initially hidden), own line below the row.
                self._search_results = ui.column().classes("w-full gap-1")
                self._search_results.set_visibility(False)

        return menu_container

    def create_category_rows(self) -> None:
        """Draw the node categories as hover-opening rows at the current slot, macros last.

        The rows form one flyout sibling group of their own: opening one category closes
        the others.
        """
        top_level: FlyoutSiblings = []
        self._build_hierarchical_menu(top_level)

    def create_search(self, on_dismiss: Callable[[], None], initial: str = "") -> ui.input:
        """Draw a search field and its results, driven from the keyboard.

        The field takes focus as soon as it shows, with the cursor at the end of *initial*,
        the text it opens with (a ``NodeQuery`` token, say). Typing lists the nodes the query
        finds, best first (see ``NodeFactory.search_nodes``), the first highlighted; Up and
        Down move the highlight, Enter picks it and Escape calls ``on_dismiss``. A click picks
        a result too. A pick calls ``on_node_selected``.

        Returns:
            The search field.
        """
        # A fixed size: the popup keeps itself on screen only when it opens, so it must not
        # grow while the user types; the results scroll inside it, below the field (#488).
        with ui.column().classes("w-96 gap-1"):
            field = hui.input_field(
                value=initial,
                placeholder="Search nodes...",
                on_change=lambda e: self._show_results(e.value or ""),
            ).classes("w-full")
            # Retried each frame until it holds: the popup shows the field a little after it
            # is drawn, and a single timed focus() lands too early in some browsers (Firefox).
            ui.run_javascript(_FOCUS_WHEN_SHOWN % field.id)
            field.on("keydown.down.prevent", lambda: self._move_highlight(1))
            field.on("keydown.up.prevent", lambda: self._move_highlight(-1))
            field.on("keydown.enter.prevent", self._pick_highlighted)
            field.on("keydown.esc", lambda: on_dismiss())
            with ui.scroll_area().classes("w-full h-72 max-h-[60vh]").props(_SCROLLBAR_PROPS):
                self._search_results = ui.column().classes("w-full gap-1")
        self._show_results(initial)
        return field

    def _show_results(self, query: str) -> None:
        """List the nodes ``query`` matches, highlighting the first; a hint while it has no words."""
        self._search_results.clear()
        self._result_rows = []
        self._highlight = 0
        words = query.split()
        self._results = self.node_factory.search_nodes(query)[:_MAX_RESULTS] if words else []
        with self._search_results:
            if not words:
                ui.label("Type to find a node").classes("hw-text-muted text-sm p-2")
                return
            if not self._results:
                ui.label("No nodes found").classes("hw-text-muted text-sm p-2")
                return
            for node_info in self._results:
                self._result_rows.append(self._create_search_result_item(node_info))
        self._set_highlighted(self._result_rows[0], True)

    def _move_highlight(self, step: int) -> None:
        """Move the highlight ``step`` rows down (up when negative), wrapping at either end."""
        if not self._result_rows:
            return
        self._set_highlighted(self._result_rows[self._highlight], False)
        self._highlight = (self._highlight + step) % len(self._result_rows)
        row = self._result_rows[self._highlight]
        self._set_highlighted(row, True)
        ui.run_javascript(f"getHtmlElement({row.id})?.scrollIntoView({{block: 'nearest'}})")

    @staticmethod
    def _set_highlighted(row: ui.button, on: bool) -> None:
        """Mark ``row`` as the result Enter picks, or unmark it."""
        if on:
            row.classes(add=_HIGHLIGHT_CLASS).style(add=_HIGHLIGHT_STYLE)
        else:
            row.classes(remove=_HIGHLIGHT_CLASS).style(remove=_HIGHLIGHT_STYLE)

    def _pick_highlighted(self) -> None:
        """Pick the highlighted result; nothing while there is none."""
        if self._results:
            self._on_node_selected(self._results[self._highlight])

    def _handle_search(self, query: str, container: ui.column):
        """Handle search input changes."""
        if not query.strip():
            # Hide search results, back to the create-node button/flyout.
            self._search_results.set_visibility(False)
            return

        # Show search results.
        self._search_results.set_visibility(True)

        # Update search results
        self._update_search_results(query)

    def _update_search_results(self, query: str):
        """Update search results based on query."""
        # Clear previous results
        self._search_results.clear()

        # Get search results from factory
        results = self.node_factory.search_nodes(query)

        with self._search_results:
            if not results:
                ui.label("No nodes found").classes("hw-text-muted text-sm p-2")
            else:
                # No scroll_area: results are capped at 10, and QScrollArea's
                # internal absolute positioning would block the popup's
                # shrink-to-fit width from seeing the buttons' natural width.
                # The popup card already scrolls (`overflow: auto`) for the
                # rare case content still exceeds 90vh.
                hui.section_label(f"Found {len(results)} node(s)")

                for node_info in results[:20]:  # Limit to 10 results
                    self._create_search_result_item(node_info)

    def _create_search_result_item(self, node_info: NodeInfo) -> ui.button:
        """Create a search result item."""
        library_id = node_info.library.label if node_info.library else "Unknown"
        deprecation_warning = node_info.identity.deprecation_warning

        # Built from our own children rather than QBtn's ``label`` arg: that
        # text lands in a Quasar-owned inner <span> ``.truncate`` can't reach
        # (design-guide §3.5), and its implicit gap to the badge is `ml-auto`
        # — zero once a long name leaves no leftover space to push through.
        btn = ui.button(on_click=lambda ni=node_info: self._on_node_selected(ni))
        btn.props("flat dense align=left no-wrap")
        btn.classes("w-full justify-start px-3 py-1.5 hw-text-body hw-list-item-hover text-sm")
        if self._on_context_click is not None:
            cb = self._on_context_click
            btn.on("contextmenu.prevent", lambda ni=node_info: cb(ni))

        with btn:
            prefix = f"+ {_MACRO_ICON}" if node_info.is_macro else "+"
            ui.label(f"{prefix} {node_info.identity.label}").classes("truncate min-w-0 flex-1 text-left")
            if deprecation_warning:
                ui.icon("warning").classes("text-amber-500 text-sm shrink-0 ml-2")
            ui.badge(library_id).classes("shrink-0 ml-2 text-xs hw-text-dim")

        with btn:
            tip = ui.tooltip().classes("text-xs").props("no-parent-event")
            with tip:
                ui.label(node_info.identity.description or "No description available")
                if node_info.is_macro:
                    ui.label("Macro").classes("hw-text-dim")
                ui.label(f"Library: {library_id}").classes("hw-text-dim")
                if deprecation_warning:
                    with ui.row().classes("items-center gap-1 text-amber-500 mt-1"):
                        ui.icon("warning").classes("text-sm")
                        ui.label(deprecation_warning)
        btn.on("mouseenter", lambda _: tip.run_method("show"))
        btn.on("mouseleave", lambda _: tip.run_method("hide"))
        return btn

    def _add_recent_nodes_section(self, recent_nodes: list[str], siblings: FlyoutSiblings):
        """Add a hover-opening flyout submenu for recently created nodes."""
        if not recent_nodes:
            return

        with flyout_category("⏱️ Recent Nodes", siblings):
            for registry_key in recent_nodes:
                node_info = self.node_factory.get_node_info(registry_key)
                if node_info:
                    self._create_menu_item_for_node(node_info)

    def _build_hierarchical_menu(self, siblings: FlyoutSiblings):
        """Build hierarchical menu using menu paths from node identities.

        Node categories come first, then a separator, then one ``Macros``
        section holding a flyout per library. Macros are lifted out of the
        alphabetical run of categories because they are the user's own
        documents rather than a library's offering.

        ``siblings`` is the open-flyout group for this level: the top-level
        categories share it with the recent-nodes flyout so only one stays open.
        """
        # Get menu structure from factory
        menu_structure = self._get_menu_structure()

        # Build hierarchical tree
        menu_tree = self._build_menu_tree(menu_structure)

        # Lifted out before rendering so it cannot sort in among the node
        # categories; the key is the title-cased form _build_menu_tree stores.
        macro_tree = menu_tree.pop(_MACRO_CATEGORY, None)

        # Create menu UI elements
        self._create_menu_tree_ui(menu_tree, siblings)

        if macro_tree is not None:
            if menu_tree:
                ui.separator()
            self._create_macro_section(macro_tree, siblings)

    def _create_macro_section(self, macro_tree: dict, siblings: FlyoutSiblings):
        """Render the ``Macros`` root and one flyout per library beneath it.

        Drawn without the folder prefix the node categories carry, so the
        section reads as its own thing rather than one more category. A macro
        filed directly under the root (no library) is drawn as a leaf beside
        the library flyouts.
        """
        nodes: list[NodeInfo] = macro_tree.get("_nodes", [])
        libraries: dict = macro_tree.get("_children", {})

        if not nodes and not libraries:
            return

        with flyout_category(f"{_MACRO_ICON} Macros", siblings) as child_siblings:
            for node_info in sorted(nodes, key=lambda x: x.identity.label):
                self._create_menu_item_for_node(node_info)

            if nodes and libraries:
                ui.separator()

            for library_name, library_data in sorted(libraries.items()):
                self._create_category_submenu(library_name, library_data, child_siblings)

    def _get_menu_structure(self) -> dict[str, list[NodeInfo]]:
        """Get menu structure from factory with caching."""
        if self._menu_cache is None:
            self._menu_cache = self.node_factory.get_menu_structure()
        return self._menu_cache

    def _build_menu_tree(self, menu_structure: dict[str, list[NodeInfo]]) -> dict:
        """Build hierarchical tree structure from flat menu paths."""
        if self._menu_tree_cache is not None:
            return self._menu_tree_cache

        tree: dict[str, Any] = {}

        for menu_path, nodes in menu_structure.items():
            if not nodes:
                continue

            # Split menu path (e.g., 'core/basic' -> ['core', 'basic'])
            path_parts = menu_path.split("/")

            # Navigate through tree, creating structure as needed
            current_level = tree
            for i, part in enumerate(path_parts):
                part_title = part.replace("_", " ").title()

                if part_title not in current_level:
                    current_level[part_title] = {
                        "_nodes": [],
                        "_children": {},
                        "_path": "/".join(path_parts[: i + 1]),
                    }

                # If this is the final part, add the nodes
                if i == len(path_parts) - 1:
                    current_level[part_title]["_nodes"].extend(nodes)
                else:
                    current_level = current_level[part_title]["_children"]

        self._menu_tree_cache = tree
        return tree

    def _create_menu_tree_ui(self, menu_tree: dict, siblings: FlyoutSiblings):
        """Render the menu tree as a category list with nested flyout submenus.

        Each category becomes a hover-opening ``flyout_category``; direct nodes
        are clickable menu items, and subcategories recurse into further flyouts.
        ``siblings`` is the shared open-flyout group for this level.
        """
        for category_name, category_data in sorted(menu_tree.items()):
            self._create_category_submenu(category_name, category_data, siblings)

    def _create_category_submenu(self, category_name: str, category_data: dict, siblings: FlyoutSiblings):
        """Render one category as a hover-opening flyout holding its nodes and subcategories."""
        nodes: list[NodeInfo] = category_data.get("_nodes", [])
        children: dict = category_data.get("_children", {})

        if not nodes and not children:
            return

        with flyout_category(f"📁 {category_name}", siblings) as child_siblings:
            # Direct nodes first
            for node_info in sorted(nodes, key=lambda x: x.identity.label):
                self._create_menu_item_for_node(node_info)

            if nodes and children:
                ui.separator()

            # Nested subcategories
            for subcat_name, subcat_data in sorted(children.items()):
                self._create_category_submenu(subcat_name, subcat_data, child_siblings)

    def _create_menu_item_for_node(self, node_info: NodeInfo):
        """Create a clickable menu item for a single node."""
        deprecation_warning = node_info.identity.deprecation_warning

        prefix = f"+ {_MACRO_ICON}" if node_info.is_macro else "+"
        # nowrap, as on a category anchor: the flyout shrink-to-fits its
        # content, so a label free to wrap breaks mid-name instead of widening
        # the menu.
        menu_item = (
            ui.menu_item(
                f"{prefix} {node_info.identity.label}", lambda ni=node_info: self._on_node_selected(ni)
            )
            .props("dense")
            .style("white-space: nowrap")
        )

        if self._on_context_click is not None:
            cb = self._on_context_click
            menu_item.on("contextmenu.prevent", lambda ni=node_info: cb(ni))

        with menu_item:
            if deprecation_warning:
                ui.icon("warning").classes("text-amber-500 text-sm ml-1")

        has_tooltip = node_info.identity.description or node_info.identity.search_tags or deprecation_warning
        if has_tooltip:
            with menu_item:
                tip = ui.tooltip().classes("text-xs").props("no-parent-event")
                with tip:
                    if node_info.identity.description:
                        ui.label(node_info.identity.description)
                    if node_info.identity.search_tags:
                        ui.label(f"Tags: {', '.join(node_info.identity.search_tags)}").classes("hw-text-dim")
                    if deprecation_warning:
                        with ui.row().classes("items-center gap-1 text-amber-500 mt-1"):
                            ui.icon("warning").classes("text-sm")
                            ui.label(deprecation_warning)
            menu_item.on("mouseenter", lambda _: tip.run_method("show"))
            menu_item.on("mouseleave", lambda _: tip.run_method("hide"))

        return menu_item
