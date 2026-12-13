"""FileBrowserState — per-session state for the FileBrowser editor.

Holds transient context for the right-click context menu. Contracts:

  - ``right_clicked_file`` is set by SessionFileMenuProvider when the
    user right-clicks a file in the tree.
  - Cleared back to None when the menu closes (any dismissal path).
  - Panels on FileMenu may read this in their poll() to
    decide whether they appear in the menu (e.g. extension-based
    filtering).
  - ``right_clicked_example`` is True while the menu is open for an example
    graph (from Component Detail or the Library Detail's Examples tab), whose
    raw file means nothing to a user: the panels that open a file in an editor
    leave themselves out then.

Mirrors the EditState.active_port / active_edge pattern: pure menu
state, NOT a persistent selection. ``active_file`` (which IS
persistent) lives on SessionContext, not here.
"""

from __future__ import annotations

from pathlib import Path

from haywire.api.workbench import SessionState, signal_field, state


@state(label="File Browser State", description="Per-session state for the FileBrowser editor.")
class FileBrowserState(SessionState):
    """Per-session state for the FileBrowser editor."""

    right_clicked_file: Path | None = signal_field(None)
    right_clicked_example: bool = signal_field(False)
