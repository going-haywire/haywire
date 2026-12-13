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
    from haywire.api.workbench import BaseEditor

logger = logging.getLogger(__name__)


class SessionFileMenuProvider(BaseContextMenuProvider):
    """Panel-driven file-context-menu provider, satisfies FileActions."""

    # ------------------------------------------------------------------
    # Intent
    # ------------------------------------------------------------------

    def on_file_context(self, pos: tuple[float, float], path: Path, *, example: bool = False) -> None:
        """User right-clicked a file at screen position ``pos``.

        ``example`` opens the menu for an example graph, without the entries that open the
        file in an editor (see ``FileBrowserState.right_clicked_example``).
        """
        from haybale_studio.states.file_browser_state import FileBrowserState
        from haybale_studio.surfaces import FileMenu

        # Set transient menu state
        state = self._context.data[FileBrowserState]
        state.right_clicked_example = example
        state.right_clicked_file = path

        def _on_close() -> None:
            # Q8A: clear right_clicked_file on dismissal
            try:
                state = self._context.data[FileBrowserState]
            except KeyError:
                return  # The session is gone: there is no menu state left to clear.
            state.right_clicked_file = None
            state.right_clicked_example = False

        self._open_menu(FileMenu, pos, on_close=_on_close)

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
