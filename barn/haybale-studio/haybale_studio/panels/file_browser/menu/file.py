"""Context menu panels for file actions in haybale-studio.

Three panels register against ``surface=FileMenu`` and appear in the
FileBrowser's right-click menu:

  - GraphFileSectionPanel       — for a graph file, the graph-file menu's entries
                                  (``GraphFileMenu``) on top.
  - OpenInCodeEditorMenuPanel   — text-editable extensions; reveals CodeEditor.
  - OpenInFileViewerMenuPanel   — any other file (catch-all); reveals FileViewerEditor.

The two editor panels poll on the right-clicked file's extension, set
``active_file`` on click (which synthetically emits
``SessionContext.active_file`` on the bus so editors that follow
active_file keep working), then call
``actions.reveal(editor_cls, binding_id, label)``.

What can be done with a graph lives on ``GraphFileMenu``, not here: other lists of
graphs (Component Detail's examples) open that menu on its own, without the file's
editors. haybale-haystack's OpenInHaystackMenuPanel is one of its panels, kept in
that library because it depends on HaystackState.

Each panel here needs ``admin``, as the Files editor and the editors they open do: the
file editors are for whoever changes the project's code (docs/guides/security.md §9).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from haybale_studio.states.file_browser_state import FileBrowserState
from haybale_studio.surfaces import FileActions, FileMenu, GraphFileMenu
from haywire.api.workbench import AccessTier, BasePanel, PanelLayout, hui, panel

if TYPE_CHECKING:
    from haywire.api.workbench import SessionContext


@panel(
    surface=FileMenu,
    hosts=(GraphFileMenu,),
    label="Graph",
    description="For a graph file, what can be done with the graph (Load into Haystack, …), on top.",
    icon=hui.icon.graph,
    order=10,
    requires=AccessTier.ADMIN,
)
class GraphFileSectionPanel(BasePanel):
    """For a graph file, what can be done with the graph (Load into Haystack, …), on top.

    A hosting panel: it draws ``GraphFileMenu``'s panels in place and nothing of its own,
    and that surface decides whether the file is a graph. It needs ``admin``, as the
    Files editor it is drawn in does; each of its panels names its own tier as well.
    """

    actions: FileActions

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        with layout:
            self.render_surface(GraphFileMenu, ctx)


@panel(
    surface=FileMenu,
    label="Open in Code Editor",
    description="Open an editable text file in the CodeEditor.",
    icon=hui.icon.edit,
    order=20,
    requires=AccessTier.ADMIN,
)
class OpenInCodeEditorMenuPanel(BasePanel):
    """Open an editable text file in the CodeEditor."""

    actions: FileActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_studio.editors.code_editor import EDITABLE_EXTS

        f = ctx.data[FileBrowserState].right_clicked_file
        return f is not None and f.suffix.lower() in EDITABLE_EXTS

    def draw(
        self,
        ctx: SessionContext,
        layout: PanelLayout,
    ) -> None:
        from haybale_studio.editors.code_editor import CodeEditor

        path = ctx.data[FileBrowserState].right_clicked_file
        if path is None:
            return

        def _do_open() -> None:
            session = ctx.session
            if session is None:
                return
            # Assigning emits SessionContext.active_file synthetically.
            ctx.active_file = path
            self.actions.reveal(CodeEditor, binding_id=str(path), label=path.name)

        with layout:
            hui.menu_row(
                "Open in Code Editor",
                icon=hui.icon.edit,
                on_click=_do_open,
            )


@panel(
    surface=FileMenu,
    label="Open in File Viewer",
    description="Open any file in the read-only FileViewerEditor (catch-all fallback).",
    icon=hui.icon.library_component,
    order=30,
    requires=AccessTier.ADMIN,
)
class OpenInFileViewerMenuPanel(BasePanel):
    """Open any file in the read-only FileViewerEditor (catch-all fallback)."""

    actions: FileActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        f = ctx.data[FileBrowserState].right_clicked_file
        return isinstance(f, Path) and f.is_file()

    def draw(
        self,
        ctx: SessionContext,
        layout: PanelLayout,
    ) -> None:
        from haybale_studio.editors.file_viewer import FileViewerEditor

        path = ctx.data[FileBrowserState].right_clicked_file
        if path is None:
            return

        def _do_open() -> None:
            session = ctx.session
            if session is None:
                return
            # Assigning emits SessionContext.active_file synthetically.
            ctx.active_file = path
            self.actions.reveal(FileViewerEditor, binding_id=str(path), label=path.name)

        with layout:
            hui.menu_row(
                "Open in File Viewer",
                icon=hui.icon.library_component,
                on_click=_do_open,
            )
