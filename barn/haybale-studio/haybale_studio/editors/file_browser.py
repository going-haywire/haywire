"""LazyFileBrowserEditor — eager-then-lazy project file tree.

Hybrid strategy: walk three levels eagerly (so most navigation is instant),
then plant a "Click to load children" sentinel under any folder that still
has unloaded contents. Clicking the sentinel walks another three levels
from that folder and splices the result back into the tree. Every walk runs
in a worker thread (``draw_folder_tree``), with a spinner while the first
one does, so a large project never stalls the page.

This avoids two pain points:
- The eager browser's hard depth limit (folders past depth 8 are invisible).
- A pure on-expand lazy browser, which trips a q-tree quirk where an
  already-expanded subtree's children don't re-render after a prop update,
  leaving the user staring at a stale Loading… placeholder.

Trade-offs:
- Symlinked directories are treated as leaves (not followed) so we don't
  need explicit cycle bookkeeping.
- Excluded directory names (.git, node_modules, …) never get a sentinel —
  they appear as empty folders, intentionally.
- Refresh re-walks from the workspace root and resets all sentinels.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import background_tasks, ui

from haywire.api.workbench import AccessTier, BaseEditor, SlotName, editor, hui
from haywire.ui.elements.folder_tree import DEFAULT_EXCLUDE_DIRS

if TYPE_CHECKING:
    from nicegui.element import Element

    from haywire.api.workbench import SessionContext


@editor(
    label="Files",
    icon=hui.icon.folder,
    default_slot=SlotName.ACTION,
    description=(
        "Project file tree, eager-then-lazy: three levels are loaded up"
        " front, then 'Click to load children' sentinels appear at deeper"
        " folders so the user can pull in three more levels on demand."
    ),
    order=10,
    requires=AccessTier.ADMIN,
)
class LazyFileBrowserEditor(BaseEditor):
    """File tree that loads three levels at a time on demand.

    Needs ``admin``, as the File Viewer and the Code Editor it opens do (docs/guides/security.md §9).
    """

    _EXCLUDE_DIRS: frozenset = DEFAULT_EXCLUDE_DIRS

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self._root_path: Path | None = None
        self._tree_container = None
        self._tree: ui.tree | None = None
        self._model: hui.FolderTreeModel | None = None
        # Lazily-constructed per-session file context-menu provider.
        self._menu_provider = None
        # Each read of the project gets the next number; an overtaken read draws nothing.
        self._generation = 0

    # ------------------------------------------------------------------
    # render
    # ------------------------------------------------------------------

    # Tree connector-line styling lives in the framework shell as the reusable
    # `.hw-tree` class (see haywire.ui.app.shell._static_css). The tree opts in
    # by adding `hw-tree` to its classes below — no per-editor CSS injection,
    # so it survives a browser refresh and avoids the Vue-mount race that the
    # old per-draw() ui.add_css() caused.

    def draw(self, context: SessionContext, container: Element) -> None:
        app = context.app
        if app and hasattr(app, "workspace_root"):
            self._root_path = Path(app.workspace_root)

        with container:
            with ui.column().classes("w-full h-full gap-0"):
                name = self._root_path.name if self._root_path else "No project"
                with hui.slot_header(name, icon=hui.icon.folder_open):
                    # Burger menu — matches the Marketplace header pattern.
                    with (
                        ui.button(icon="more_vert")
                        .props("flat round dense size=sm")
                        .classes("flex-shrink-0")
                    ):
                        with ui.menu():
                            ui.menu_item(
                                "Refresh",
                                on_click=lambda: self._refresh(context),
                            )

                with ui.scroll_area().classes("flex-1 w-full"):
                    self._tree_container = ui.column().classes("w-full p-1 gap-0")
                    self._render_tree(context)

    def _render_tree(self, context: SessionContext) -> None:
        if self._tree_container is None:
            return
        self._tree_container.clear()
        self._model = None
        self._tree = None
        self._generation += 1

        if self._root_path is None or not self._root_path.exists():
            with self._tree_container:
                hui.hint("No project loaded").classes("p-2")
            return
        background_tasks.create(
            self._draw_tree(context, self._root_path, self._generation), name="files-read"
        )

    async def _draw_tree(self, context: SessionContext, root: Path, generation: int) -> None:
        """Read the project in a worker thread, with a spinner meanwhile, then draw its tree."""
        if self._tree_container is None:
            return
        drawn = await hui.draw_folder_tree(
            self._tree_container,
            lambda: hui.FolderTreeModel(root, exclude_dirs=self._EXCLUDE_DIRS),
            reading=f"Reading {root.name}…",
            on_select=lambda path: self._on_select(path, context),
            empty_label="Project folder is empty",
            current=lambda: generation == self._generation,
        )
        if drawn is None:
            return
        self._model, self._tree = drawn
        with self._tree_container:
            # Wire right-click on individual tree nodes.  Quasar's q-tree
            # doesn't expose a per-node contextmenu signal, and emitting from
            # inside a scoped slot with `$emit('node-context', …)` doesn't
            # reliably bubble out of the q-tree component.  Instead we:
            #   1. Tag each node's header `<div>` in the default-header slot
            #      with `data-file-key` (the node id, i.e. the path string).
            #   2. Attach a single `contextmenu` listener to the q-tree's
            #      outer element with a JS arg-extractor that walks
            #      `event.target.closest('[data-file-key]')` to find which
            #      row was clicked, plus reads clientX/clientY.
            self._tree.add_slot(
                "default-header",
                """
                <div :data-file-key="props.key" style="display:contents">
                    {{ props.node.label }}
                </div>
                """,
            )
            self._tree.on(
                "contextmenu",
                lambda e: self._on_node_context(
                    e.args.get("key") if isinstance(e.args, dict) else None,
                    float(e.args.get("x", 0)) if isinstance(e.args, dict) else 0.0,
                    float(e.args.get("y", 0)) if isinstance(e.args, dict) else 0.0,
                    context,
                ),
                js_handler="""(event) => {
                    event.preventDefault();
                    const el = event.target.closest('[data-file-key]');
                    if (!el) return;
                    emit({
                        key: el.getAttribute('data-file-key'),
                        x: event.clientX,
                        y: event.clientY,
                    });
                }""",
            )

    # ------------------------------------------------------------------
    # event handlers
    # ------------------------------------------------------------------

    def _ensure_menu_provider(self, context: SessionContext):
        """Lazily construct and cache the file context-menu provider for this session."""
        if self._menu_provider is None:
            from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider

            panel_registry = context.app.panel_registry
            self._menu_provider = SessionFileMenuProvider(
                context=context,
                session=context.session,
                panel_registry=panel_registry,
            )
        return self._menu_provider

    def _on_node_context(
        self,
        node_id: str | None,
        screen_x: float,
        screen_y: float,
        context: SessionContext,
    ) -> None:
        """User right-clicked a tree node — open the file context menu.

        Only on a file of the tree this editor drew, which lists the project root alone: the
        key comes from the browser, and a path it names that the tree does not hold opens
        nothing. This guards against accidents, not malice (docs/guides/security.md §9, §11).
        """
        if not node_id or self._model is None or self._model.node(node_id) is None:
            return  # a sentinel, a path the tree does not hold, or no tree drawn yet
        path = Path(node_id)
        if not path.is_file():
            return  # Folders don't get a context menu yet
        provider = self._ensure_menu_provider(context)
        provider.on_file_context(pos=(screen_x, screen_y), path=path)

    def _on_select(self, path: Path, context: SessionContext) -> None:
        """Left-click handler.

        Files: select the file (assigning ``active_file`` emits the
        synthetic ``SessionContext.active_file`` signal on the session
        bus). No editor opens — that's right-click's job via the file
        context menu. Folder expansion and sentinel loading are handled
        by ``folder_tree``.
        """
        if not path.is_file():
            return
        # Editors that follow ``active_file`` (e.g. NodeSourceEditor's "follow
        # active file" mode) react via the signal_field descriptor.
        context.active_file = path

    def _refresh(self, context: SessionContext) -> None:
        """Drop all caches and rebuild from the workspace root down."""
        self._render_tree(context)
