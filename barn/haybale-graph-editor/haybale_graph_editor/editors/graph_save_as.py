"""Shared Save-As dialog for graph containers.

Both GraphEditor and HaystackEditor open the same save-as flow; they
differ only in the save callback. This module owns the common logic:
the starting place, the volume browser in save mode, and the stacked
overwrite-confirm flow.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import ui

from haywire.api import VolumeError, VolumePath, resolve_volume_path, volume_path_of
from haywire.api.workbench import confirm_modal, hui
from haywire.core.workspace import default_save_dir

if TYPE_CHECKING:
    from haybale_graph_editor.protocols import GraphContainer

_SUFFIX = ".haywire"


def _start(entry: GraphContainer, workspace_root: Path) -> VolumePath:
    """Where Save As opens: the graph's own file, or a file named after the graph in the graphs folder."""
    if entry.path is not None:
        found = volume_path_of(entry.path)
        if found is not None:
            return found
    graph_name = getattr(entry.editor.graph, "name", None) or "untitled"
    file_name = graph_name.lower().replace(" ", "_") + _SUFFIX
    target = default_save_dir(workspace_root) / file_name
    # The graphs folder is inside the project, so only a closed project finds no volume.
    return volume_path_of(target) or VolumePath.from_dict({"relative": file_name})


def open_graph_save_as_dialog(
    *,
    app,
    entry: GraphContainer,
    save_fn: Callable[[Path], bool],
    on_success: Callable[[Path], None] | None = None,
    start: VolumePath | None = None,
) -> None:
    """Open the Save-As browser for a graph entry.

    Args:
        app: The project app state (provides workspace_root).
        entry: The graph container to save.
        save_fn: Called with the chosen absolute path. Returns True on success.
            The caller is responsible for the actual save — this function only
            handles the dialog flow and the overwrite-confirm stacking.
        on_success: Optional callback fired with the resolved path after a
            successful save. Use this to update session state, emit signals, etc.
        start: Where the browser opens. When None, the graph's own file, or a file
            named after the graph in the project's graphs folder.
    """
    workspace_root = Path(getattr(app, "workspace_root", str(Path.home())))
    if start is None:
        start = _start(entry, workspace_root)

    def _do_save(save_path: Path) -> None:
        success = save_fn(save_path)
        if not success:
            ui.notify("Save failed — check the path and try again", type="negative")
            return
        ui.notify(f"Saved: {save_path.name}", type="positive", position="top-right")
        if on_success is not None:
            on_success(save_path)

    def _on_pick(picked: VolumePath) -> None:
        try:
            save_path = resolve_volume_path(picked)
        except VolumeError as exc:
            ui.notify(str(exc), type="negative")
            return
        if save_path == entry.path or not save_path.exists():
            _do_save(save_path)
            return
        confirm_modal(
            title="Overwrite file?",
            message=f'"{save_path.name}" already exists. Overwrite it?',
            confirm_label="Overwrite",
            danger=True,
            on_confirm=lambda: _do_save(save_path),
            on_cancel=lambda: open_graph_save_as_dialog(
                app=app, entry=entry, save_fn=save_fn, on_success=on_success, start=picked
            ),
        )

    # The page layout: the element whose handler opens the browser may be a closing popup.
    with ui.context.client.layout:
        hui.volume_browser(
            title="Save Graph As",
            on_pick=_on_pick,
            mode="save",
            extensions=(_SUFFIX,),
            start=start,
            suffix=_SUFFIX,
            confirm_label="Save",
        )
