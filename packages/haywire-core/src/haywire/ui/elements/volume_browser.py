"""The volume browser: one dialog that picks a file or folder inside any volume, or a place to save."""

from __future__ import annotations

import os
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Literal

from nicegui import ui

from haywire.core.volumes import VolumeError, VolumePath, VolumeStatus, list_volumes, volume_location
from haywire.ui.elements import elements as hui
from haywire.ui.elements.folder_tree import DEFAULT_EXCLUDE_DIRS, FolderTreeModel, folder_tree
from haywire.ui.elements.path_fit import fitted_path

__all__ = ["BrowseMode", "volume_browser"]

BrowseMode = Literal["file", "folder", "save"]
"""``file`` picks an existing file, ``folder`` a folder, ``save`` a folder and a typed file name."""

#: Most matches the filter lists; a volume can hold far more files than a dialog can show.
_MAX_MATCHES = 200


def volume_browser(
    *,
    title: str,
    on_pick: Callable[[VolumePath], None],
    mode: BrowseMode = "file",
    extensions: Collection[str] = (),
    start: VolumePath | None = None,
    disabled: Collection[Path] = (),
    suffix: str = "",
    confirm_label: str = "Select",
) -> ui.dialog:
    """Open a dialog that picks a location inside a volume, and return it.

    The dialog is made in the current NiceGUI context (wrap the call in ``with`` to give it
    a parent) and deletes itself once it has closed.

    The volumes are listed beside the folder tree of the chosen one; a volume whose folder
    is missing is listed greyed. The filter field lists the files (folders in ``folder``
    mode) whose name contains its text, anywhere in the volume. Below, the picked path
    (``Examples:haybale-x/blur.haywire``) and where it is on this machine.

    Args:
        title: The dialog's heading.
        on_pick: Called with the picked path; the dialog then closes.
        mode: ``file`` picks a file on click; ``folder`` and ``save`` pick on confirm,
            ``save`` with the typed file name.
        extensions: File endings such as ``".png"`` the tree shows; empty shows every file.
        start: Where the dialog opens: the volume, and the folder or file to show (in
            ``save`` mode its name fills the name field). ``None`` opens the first volume.
        disabled: Absolute paths of files shown greyed, which cannot be picked.
        suffix: In ``save`` mode, added to a typed name that does not end with it.
        confirm_label: The confirm button's label in ``folder`` and ``save`` mode.

    Example::

        volume_browser(title="Load Graph", on_pick=open_graph, extensions=[".haywire"],
                       start=VolumePath(PROJECT_KEY, "graphs"), disabled=open_paths)
        volume_browser(title="Save Graph As", mode="save", suffix=".haywire",
                       start=VolumePath(PROJECT_KEY, "graphs/untitled.haywire"), on_pick=save)
    """
    browser = _VolumeBrowser(
        title=title,
        on_pick=on_pick,
        mode=mode,
        extensions=frozenset(extensions),
        start=start,
        disabled=frozenset(disabled),
        suffix=suffix,
        confirm_label=confirm_label,
    )
    browser.dialog.on("hide", browser.dialog.delete)
    browser.dialog.open()
    return browser.dialog


class _VolumeBrowser:
    """The state and the elements of one open :func:`volume_browser` dialog."""

    def __init__(
        self,
        *,
        title: str,
        on_pick: Callable[[VolumePath], None],
        mode: BrowseMode,
        extensions: frozenset[str],
        start: VolumePath | None,
        disabled: frozenset[Path],
        suffix: str,
        confirm_label: str,
    ) -> None:
        self._on_pick = on_pick
        self._mode = mode
        self._extensions = extensions
        self._disabled = disabled
        self._suffix = suffix
        self._volumes = list_volumes()
        usable = [status for status in self._volumes if _root(status) is not None]
        start_volume = start.volume if start is not None else None
        if start_volume is None or not any(status.key == start_volume for status in usable):
            start_volume = usable[0].key if usable else None
        self._volume: str | None = start_volume
        self._folder = ""
        start_name = ""
        if start is not None and start.volume == start_volume:
            self._folder, start_name = self._split_start(start.relative)
        self._model: FolderTreeModel | None = None
        self._tree: ui.tree | None = None

        with ui.dialog() as self.dialog, hui.dialog_card("w-[680px] max-w-full"):
            hui.heading(title)
            with ui.row().classes("w-full flex-nowrap gap-2 items-stretch"):
                self._volume_list = ui.column().classes("w-44 flex-shrink-0 gap-0").mark("volume-list")
                with ui.column().classes("flex-1 min-w-0 gap-1"):
                    self._filter = (
                        hui.input_field(placeholder="Filter by name", clearable=True)
                        .classes("w-full")
                        .mark("volume-filter")
                    )
                    self._filter.on_value_change(lambda _e: self._show_tree())
                    self._tree_box = ui.scroll_area().classes("w-full h-72")
            with ui.row().classes("w-full flex-nowrap items-center gap-1"):
                hui.hint("Selected:")
                self._picked = hui.hint("").classes("font-mono truncate").mark("path-picked")
            self._where = fitted_path(text="").classes("text-xs w-full hw-text-muted").mark("volume-where")
            self._name = hui.input_field(label="File name", value=start_name).mark("path-save-name")
            self._name.set_visibility(mode == "save")
            if mode == "file":
                with hui.action_row():
                    ui.button("Cancel", on_click=self.dialog.close).props("flat dense")
            else:
                hui.dialog_actions(
                    on_confirm=self._confirm, on_cancel=self.dialog.close, confirm_label=confirm_label
                )
        self._draw_volumes()
        self._model = self._new_model()
        self._show_tree()
        self._expand_to(self._folder)
        self._show_picked()

    # ---- volumes ---------------------------------------------------------

    def _draw_volumes(self) -> None:
        self._volume_list.clear()
        with self._volume_list:
            for status in self._volumes:
                usable = _root(status) is not None
                row = hui.list_item(
                    status.label,
                    sublabel=status.owner if usable else f"{status.owner} · folder missing",
                    on_click=(lambda key=status.key: self._choose_volume(key)) if usable else None,
                    active=status.key == self._volume,
                ).mark(f"volume-{status.key}")
                if not usable:
                    row.style("opacity: 0.4; pointer-events: none")

    def _choose_volume(self, key: str) -> None:
        if key == self._volume:
            return
        self._volume = key
        self._folder = ""
        self._model = self._new_model()
        self._filter.value = ""
        self._draw_volumes()
        self._show_tree()
        self._show_picked()

    # ---- tree and filter -------------------------------------------------

    def _new_model(self) -> FolderTreeModel | None:
        root = self._root()
        if root is None:
            return None
        return FolderTreeModel(
            root,
            show_files=self._mode != "folder",
            extensions=self._extensions,
            exclude_dirs=DEFAULT_EXCLUDE_DIRS,
            disabled=self._disabled,
        )

    def _show_tree(self) -> None:
        """Draw the volume's folder tree, or the matches of the filter text as a flat list."""
        self._tree_box.clear()
        root = self._root()
        if self._model is None or root is None:
            return
        with self._tree_box:
            # A new tree for each drawing: folder_tree keeps its model to load deeper folders.
            self._tree = folder_tree(self._model, on_select=self._on_select)
        text = (self._filter.value or "").strip().lower()
        if text:
            self._tree.props["nodes"] = [self._match_node(root, path) for path in self._matches(root, text)]
            self._tree.update()

    def _match_node(self, root: Path, path: Path) -> dict:
        node: dict = {"id": str(path), "label": path.relative_to(root).as_posix()}
        if self._disabled and path.resolve() in self._disabled:
            node["disabled"] = True
        return node

    def _matches(self, root: Path, text: str) -> list[Path]:
        """The files (folders in ``folder`` mode) below *root* whose name contains *text*, by path."""
        found: list[Path] = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in DEFAULT_EXCLUDE_DIRS)
            names = dirs if self._mode == "folder" else sorted(files)
            for name in names:
                if text not in name.lower() or name.startswith("."):
                    continue
                if (
                    self._mode != "folder"
                    and self._extensions
                    and Path(name).suffix.lower() not in {ext.lower() for ext in self._extensions}
                ):
                    continue
                found.append(Path(folder) / name)
                if len(found) >= _MAX_MATCHES:
                    return found
        return found

    def _expand_to(self, folder: str) -> None:
        """Open the tree down to *folder*, a path inside the volume."""
        root = self._root()
        if root is None or self._tree is None or not folder:
            return
        parts = folder.split("/")
        self._tree.props["expanded"] = [str(root.joinpath(*parts[: i + 1])) for i in range(len(parts))]
        self._tree.update()

    # ---- picking ---------------------------------------------------------

    def _on_select(self, path: Path) -> None:
        root = self._root()
        if root is None or (self._disabled and path.resolve() in self._disabled):
            return
        relative = path.relative_to(root).as_posix()
        relative = "" if relative == "." else relative
        if self._mode == "file":
            if path.is_file():
                self._pick(relative)
            return
        if path.is_file():
            self._name.value = path.name
            relative = path.parent.relative_to(root).as_posix()
            relative = "" if relative == "." else relative
        self._folder = relative
        self._show_picked()

    def _confirm(self) -> None:
        if self._mode != "save":
            self._pick(self._folder)
            return
        name = (self._name.value or "").strip()
        if not name or "/" in name or "\\" in name:
            return
        if self._suffix and not name.endswith(self._suffix):
            name += self._suffix
        self._pick(f"{self._folder}/{name}" if self._folder else name)

    def _pick(self, relative: str) -> None:
        if self._volume is None:
            return
        self.dialog.close()
        self._on_pick(VolumePath(self._volume, relative))

    def _show_picked(self) -> None:
        label = next((status.label for status in self._volumes if status.key == self._volume), "")
        self._picked.text = f"{label}:{self._folder or '/'}"
        root = self._root()
        if root is None:
            self._where.set_text("")
        else:
            self._where.set_path(root / self._folder if self._folder else root)

    def _root(self) -> Path | None:
        status = next((status for status in self._volumes if status.key == self._volume), None)
        return _root(status) if status is not None else None

    def _split_start(self, relative: str) -> tuple[str, str]:
        """The folder to show for a start path, and the file name it names (``save`` mode)."""
        root = self._root()
        relative = relative.strip("/")
        if root is None or not relative:
            return "", ""
        if (root / relative).is_dir():
            return relative, ""
        parent, _sep, name = relative.rpartition("/")
        return parent, name if self._mode == "save" else ""


def _root(status: VolumeStatus) -> Path | None:
    """The volume's folder, or ``None`` when it has none here or it is missing."""
    if status.location is None:
        return None
    try:
        location = volume_location(status.key)
    except VolumeError:
        return None
    return location if location.is_dir() else None
