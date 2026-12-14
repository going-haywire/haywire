"""SessionFileMenuProvider — panel-driven file context menu provider.

Inherits popup/panel infrastructure from BaseContextMenuProvider.
Adds: on_file_context intent, FileActions implementation.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from haywire.ui.panel.context_menu_base import BaseContextMenuProvider

if TYPE_CHECKING:
    from haywire.api.workbench import BaseEditor, Surface

logger = logging.getLogger(__name__)


class SessionFileMenuProvider(BaseContextMenuProvider):
    """Panel-driven file-context-menu provider, satisfies FileActions."""

    # ------------------------------------------------------------------
    # Intent
    # ------------------------------------------------------------------

    def on_file_context(self, pos: tuple[float, float], path: Path) -> None:
        """User right-clicked a file at screen position ``pos``: open the file menu."""
        from haybale_studio.surfaces import FileMenu

        self._open_for(FileMenu, pos, path)

    def on_graph_context(self, pos: tuple[float, float], path: Path) -> None:
        """Open what can be done with the graph file ``path`` at ``pos``: the graph-file menu.

        For a list of graphs outside the file browser (Component Detail's and the Library
        Detail's examples), which offers the graph's actions and not the file's.
        """
        from haybale_studio.surfaces import GraphFileMenu

        self._open_for(GraphFileMenu, pos, path)

    def _open_for(self, surface: type[Surface], pos: tuple[float, float], path: Path) -> None:
        """Open ``surface``'s menu at ``pos`` on ``path``, held until the menu closes."""
        from haybale_studio.states.file_browser_state import FileBrowserState

        # Set transient menu state
        self._context.data[FileBrowserState].right_clicked_file = path

        def _on_close() -> None:
            # Q8A: clear right_clicked_file on dismissal
            try:
                self._context.data[FileBrowserState].right_clicked_file = None
            except KeyError:
                pass  # The session is gone: there is no menu state left to clear.

        self._open_menu(surface, pos, on_close=_on_close)

    # ------------------------------------------------------------------
    # FileActions Protocol implementation
    # ------------------------------------------------------------------

    def reveal(
        self,
        editor_cls: type[BaseEditor],
        binding_id: Any,
        label: str,
    ) -> None:
        """Issue a Reveal lifecycle command."""
        from haywire.api.workbench import Reveal

        self._session.publish(Reveal(editor=editor_cls, binding_id=binding_id, label=label))
