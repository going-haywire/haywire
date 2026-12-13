"""The volume browser: one dialog that picks a file or folder inside any volume, or a place to save."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Literal

from nicegui import background_tasks, run, ui

from haywire.core.volumes import VolumeError, VolumePath, VolumeStatus, list_volumes, volume_location
from haywire.ui.elements import elements as hui
from haywire.ui.elements.folder_tree import (
    DEFAULT_EXCLUDE_DIRS,
    FolderTreeModel,
    draw_folder_tree,
    reading_spinner,
)
from haywire.ui.elements.path_fit import fitted_path

__all__ = ["BrowseMode", "volume_browser"]

BrowseMode = Literal["file", "folder", "save"]
"""``file`` picks an existing file, ``folder`` a folder, ``save`` a folder and a typed file name."""

#: Most matches the filter lists; a volume can hold far more files than a dialog can show.
_MAX_MATCHES = 200

#: Most folders one filter search reads; a home folder can hold millions of them.
_MAX_FOLDERS = 5000

#: Levels of folders the tree reads at once: few enough that a large volume opens quickly.
_BATCH_DEPTH = 2

#: Seconds the filter waits after the last key before it searches.
_FILTER_PAUSE_S = 0.25

_DEFAULT_CONFIRM = {"file": "Open", "folder": "Select", "save": "Save"}

# NiceGUI pads a scroll area's content; flush, the volume list starts level with the filter.
_FLUSH = 'content-style="padding: 0; width: 100%" content-active-style="padding: 0; width: 100%"'

_WILDCARDS = frozenset("*?[")

# Drags the dialog card by its title: the pointer, kept inside the window, moves the card
# by a translate. The card is made anew each time the dialog opens, so it opens centred.
_DRAG_BY_TITLE = """(e) => {
  if (e.button !== 0) return;
  const card = e.target.closest('.q-card');
  if (!card) return;
  e.preventDefault();
  const dx0 = Number(card.dataset.hwDx) || 0, dy0 = Number(card.dataset.hwDy) || 0;
  const x0 = e.clientX, y0 = e.clientY;
  const move = (m) => {
    const x = Math.min(Math.max(m.clientX, 0), window.innerWidth);
    const y = Math.min(Math.max(m.clientY, 0), window.innerHeight);
    card.dataset.hwDx = dx0 + x - x0;
    card.dataset.hwDy = dy0 + y - y0;
    card.style.transform = `translate(${card.dataset.hwDx}px, ${card.dataset.hwDy}px)`;
  };
  const up = () => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', up);
  };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
}"""

EmptyText = Callable[[str, str], str]
"""What the tree says when it lists nothing: called with the volume's label and the filter text."""


def volume_browser(
    *,
    title: str,
    on_pick: Callable[[VolumePath], None],
    mode: BrowseMode = "file",
    extensions: Collection[str] = (),
    start: VolumePath | None = None,
    disabled: Collection[Path] = (),
    suffix: str = "",
    confirm_label: str | None = None,
    empty_text: EmptyText | None = None,
) -> ui.dialog:
    """Open a dialog that picks a location inside a volume, and return it.

    The dialog is made in the current NiceGUI context (wrap the call in ``with`` to give it
    a parent) and deletes itself once it has closed. It is dragged by its title.

    Under the title, a line says what is picked (*A .haywire file*, *A folder*). The volumes
    are listed beside the folder tree of the chosen one; a volume whose folder is missing is
    listed greyed. The filter field lists the files (folders in ``folder`` mode) whose path
    inside the volume contains its text, or matches it as a pattern (``*.png``,
    ``*/results/*.png``, ``/top/*``, as in a ``.gitignore``), up to a number of folders read;
    its text stays when another volume is chosen, which is then searched. A click selects; below, the folder
    of the selection (``Examples:haybale-x``) and where it is on this machine, then its name,
    larger; the confirm button picks it. Folders are read in a worker thread, with a spinner
    while they are.

    Args:
        title: The dialog's heading.
        on_pick: Called with the picked path; the dialog then closes.
        mode: ``file`` picks a file, ``folder`` a folder, ``save`` a folder and the typed
            file name.
        extensions: File endings such as ``".png"`` the tree shows; empty shows every file.
        start: Where the dialog opens: the volume, and the folder or file to show (a file is
            selected; in ``save`` mode its name fills the name field). ``None`` opens the
            first volume.
        disabled: Absolute paths of files shown greyed, which cannot be picked.
        suffix: In ``save`` mode, added to a typed name that does not end with it.
        confirm_label: The confirm button's label; by default *Open*, *Select* or *Save*
            by mode.
        empty_text: What the tree says when it lists nothing, given the volume's label and
            the filter text (empty when there is none). By default it names what is looked
            for, the filter text and the volume.

    Example::

        volume_browser(title="Load Graph", on_pick=open_graph, extensions=[".haywire"],
                       start=VolumePath(PROJECT_KEY, "graphs"), disabled=open_paths)
        volume_browser(title="Save Graph As", mode="save", suffix=".haywire",
                       start=VolumePath(PROJECT_KEY, "graphs/untitled.haywire"), on_pick=save)
        volume_browser(title="Scan", on_pick=load, extensions=[".tif"],
                       empty_text=lambda volume, text: f"No scan in {volume} yet.")
    """
    browser = _VolumeBrowser(
        title=title,
        on_pick=on_pick,
        mode=mode,
        extensions=tuple(extensions),
        start=start,
        disabled=frozenset(disabled),
        suffix=suffix,
        confirm_label=confirm_label or _DEFAULT_CONFIRM[mode],
        empty_text=empty_text,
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
        extensions: tuple[str, ...],
        start: VolumePath | None,
        disabled: frozenset[Path],
        suffix: str,
        confirm_label: str,
        empty_text: EmptyText | None,
    ) -> None:
        self._on_pick = on_pick
        self._mode = mode
        self._extensions = frozenset(extensions)
        # The endings in the caller's order, as the dialog names them (".jpg .png").
        self._endings = " ".join(dict.fromkeys(extensions))
        self._disabled = disabled
        self._suffix = suffix
        self._empty_text = empty_text or self._default_empty_text
        self._volumes = list_volumes()
        usable = [status for status in self._volumes if _root(status) is not None]
        start_volume = start.volume if start is not None else None
        if start_volume is None or not any(status.key == start_volume for status in usable):
            start_volume = usable[0].key if usable else None
        self._volume: str | None = start_volume
        self._folder = ""
        self._file = ""  # the selected file in ``file`` mode, a path inside the volume
        start_name = ""
        if start is not None and start.volume == start_volume:
            self._folder, start_name = self._split_start(start.relative)
            if mode == "file" and start_name:
                self._file = f"{self._folder}/{start_name}" if self._folder else start_name
        self._model: FolderTreeModel | None = None
        self._tree: ui.tree | None = None
        # Each read of the volume gets the next number; a read whose number is no longer
        # current was overtaken (another volume chosen, more typed) and draws nothing.
        self._generation = 0

        with ui.dialog() as self.dialog, hui.dialog_card("w-[720px] max-w-full"):
            title_label = hui.heading(title).classes("cursor-move select-none").mark("volume-title")
            title_label.on("pointerdown", js_handler=_DRAG_BY_TITLE)
            hui.hint(self._wanted()).classes("-mt-2").mark("volume-wanted")
            # One height for both columns, so the tree reaches as far down as the volumes.
            with (
                ui.row().classes("w-full flex-nowrap gap-2 items-stretch").style("height: min(60vh, 26rem)")
            ):
                with ui.scroll_area().classes("w-48 flex-shrink-0 h-full").props(_FLUSH):
                    self._volume_list = ui.column().classes("w-full gap-0").mark("volume-list")
                with ui.column().classes("flex-1 min-w-0 h-full gap-1 flex-nowrap"):
                    self._filter = (
                        hui.input_field(placeholder=self._filter_placeholder(), clearable=True)
                        .classes("w-full")
                        .mark("volume-filter")
                    )
                    self._filter.on_value_change(self._on_filter)
                    self._tree_box = ui.scroll_area().classes("w-full flex-1 min-h-0").props(_FLUSH)
                    self._note = hui.hint("").mark("volume-note")
            with ui.row().classes("w-full flex-nowrap items-center gap-1"):
                hui.hint("Selected:")
                self._picked = hui.hint("").classes("font-mono truncate").mark("path-picked")
            self._where = fitted_path(text="").classes("text-xs w-full hw-text-muted").mark("volume-where")
            # The name as large as the save mode's name field, under the two small paths.
            self._chosen = hui.label("").classes("w-full").mark("path-picked-name")
            self._chosen.set_visibility(mode != "save")
            self._name = hui.input_field(label="File name", value=start_name).mark("path-save-name")
            self._name.set_visibility(mode == "save")
            self._confirm_button = hui.dialog_actions(
                on_confirm=self._confirm, on_cancel=self.dialog.close, confirm_label=confirm_label
            ).mark("volume-confirm")
        self._draw_volumes()
        self._show_picked()
        self._read(expand_to=self._folder)

    # ---- what is looked for ----------------------------------------------

    def _wanted(self) -> str:
        """The line under the title: what the dialog picks."""
        if self._mode == "folder":
            return "A folder"
        if self._mode == "save":
            endings = self._suffix or self._endings
            return f"A folder and a file name ({endings})" if endings else "A folder and a file name"
        if len(self._extensions) == 1:
            return f"A {self._endings} file"
        return f"A file: {self._endings}" if self._endings else "Any file"

    def _listed(self) -> str:
        """What the tree and the filter list: ``folders``, ``.haywire files`` or ``files``."""
        if self._mode == "folder":
            return "folders"
        return f"{self._endings} files" if self._endings else "files"

    def _filter_placeholder(self) -> str:
        if self._mode == "folder":
            example = "*/results"
        else:
            example = f"*{next(iter(self._endings.split()), '.png')}"
        return f"Filter {self._listed()} by name, path or pattern ({example})"

    def _default_empty_text(self, volume: str, text: str) -> str:
        if text:
            return f"No {self._listed()} match “{text}” in {volume}."
        return f"No {self._listed()} in {volume}."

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
        """Show another volume; the filter text stays, so the same name is searched there."""
        if key == self._volume:
            return
        self._volume = key
        self._folder = ""
        self._file = ""
        self._model = None
        self._draw_volumes()
        self._show_picked()
        self._read()

    # ---- tree and filter -------------------------------------------------

    def _new_model(self, root: Path) -> FolderTreeModel:
        return FolderTreeModel(
            root,
            show_files=self._mode != "folder",
            extensions=self._extensions,
            exclude_dirs=DEFAULT_EXCLUDE_DIRS,
            disabled=self._disabled,
            batch_depth=_BATCH_DEPTH,
        )

    def _on_filter(self, _event: object) -> None:
        self._read(pause=_FILTER_PAUSE_S)

    def _text(self) -> str:
        return (self._filter.value or "").strip()

    def _read(self, *, pause: float = 0.0, expand_to: str = "") -> None:
        """Show a spinner, then the volume's tree or the filter's matches once read in a worker thread."""
        self._generation += 1
        generation = self._generation
        self._tree = None
        self._tree_box.clear()
        self._note.set_text("")
        root = self._root()
        if root is None:
            return
        with self._tree_box:
            reading_spinner(f"Reading {self._label()}…").mark("volume-reading")
        background_tasks.create(
            self._read_then_draw(generation, root, pause, expand_to), name="volume-browser-read"
        )

    async def _read_then_draw(self, generation: int, root: Path, pause: float, expand_to: str) -> None:
        if pause:
            await asyncio.sleep(pause)
        if generation != self._generation:
            return
        text = self._text()
        if text:
            await self._draw_matches(generation, root, text)
            return
        model = self._model if self._model is not None and self._model.root == root else None
        drawn = await draw_folder_tree(
            self._tree_box,
            (lambda: model) if model is not None else (lambda: self._new_model(root)),
            reading=f"Reading {self._label()}…",
            on_select=self._on_select,
            keep_selection=True,
            selected=self._selected_path(),
            empty_label=self._empty_text(self._label(), ""),
            current=lambda: generation == self._generation,
        )
        if drawn is None:
            return
        self._model, tree = drawn
        self._tree = tree.mark("volume-tree")
        self._expand_to(expand_to)

    async def _draw_matches(self, generation: int, root: Path, text: str) -> None:
        """Draw the filter's matches as a flat list, with a note when the search stopped early."""
        found = await run.io_bound(self._matches, root, text.lower(), lambda: generation == self._generation)
        if found is None or generation != self._generation or self._tree_box.is_deleted:
            return  # io_bound gives None only while the app shuts down
        matches, complete = found
        selected = self._selected_path()
        self._tree_box.clear()
        with self._tree_box:
            tree = (
                ui.tree(
                    [self._match_node(root, path) for path in matches],
                    label_key="label",
                    node_key="id",
                    on_select=lambda e: self._on_match_select(e.value),
                )
                .props("dense no-transition")
                .classes("w-full text-sm hw-tree")
                .mark("volume-tree")
            )
            tree.props["no-nodes-label"] = self._empty_text(self._label(), text)
            if selected is not None and selected in matches:
                tree.props["selected"] = str(selected)
            self._tree = tree
        if not complete:
            limit = (
                f"the first {_MAX_MATCHES} matches"
                if len(matches) >= _MAX_MATCHES
                else f"what the first {_MAX_FOLDERS} folders hold"
            )
            self._note.set_text(f"Showing {limit}; type more of the name to narrow it.")

    def _on_match_select(self, value: str | None) -> None:
        """Select a match; a second click on the selected one keeps it selected."""
        if value:
            self._on_select(Path(value))
            return
        selected = self._selected_path()
        if self._tree is not None and selected is not None:
            self._tree.props["selected"] = str(selected)
            self._tree.update()

    def _match_node(self, root: Path, path: Path) -> dict:
        node: dict = {"id": str(path), "label": path.relative_to(root).as_posix()}
        if self._disabled and path.resolve() in self._disabled:
            node["disabled"] = True
        return node

    def _matches(self, root: Path, text: str, current: Callable[[], bool]) -> tuple[list[Path], bool]:
        """The files (folders in ``folder`` mode) below *root* that *text* matches (:func:`_matcher`).

        Runs in a worker thread. Returns the matches and whether every folder was read: the
        search stops at ``_MAX_MATCHES`` matches, after ``_MAX_FOLDERS`` folders, or once
        *current* says a newer read overtook it.
        """
        extensions = {ext.lower() for ext in self._extensions}
        matches = _matcher(text)
        found: list[Path] = []
        for count, (folder, dirs, files) in enumerate(os.walk(root)):
            if count >= _MAX_FOLDERS or not current():
                return found, False
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in DEFAULT_EXCLUDE_DIRS)
            inside = Path(folder).relative_to(root).as_posix()
            prefix = "" if inside == "." else f"{inside.lower()}/"
            names = dirs if self._mode == "folder" else sorted(files)
            for name in names:
                if name.startswith(".") or not matches(prefix + name.lower()):
                    continue
                if self._mode != "folder" and extensions and Path(name).suffix.lower() not in extensions:
                    continue
                found.append(Path(folder) / name)
                if len(found) >= _MAX_MATCHES:
                    return found, False
        return found, True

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
                self._file = relative
                self._show_picked()
            return
        if path.is_file():
            self._name.value = path.name
            relative = path.parent.relative_to(root).as_posix()
            relative = "" if relative == "." else relative
        self._folder = relative
        self._show_picked()

    def _confirm(self) -> None:
        if self._mode == "file":
            if self._file:
                self._pick(self._file)
            return
        if self._mode == "folder":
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

    def _selected_path(self) -> Path | None:
        """The selected file (``file`` mode) or folder, on this machine; ``None`` before one is."""
        root = self._root()
        selected = self._file if self._mode == "file" else self._folder
        return root / selected if root is not None and selected else None

    def _show_picked(self) -> None:
        """Show the selection: its folder (volume path, then on this machine), then its name, larger.

        In ``file`` mode nothing is selected until a file is clicked; in ``save`` mode the
        name is the field. The volume itself, chosen in ``folder`` mode, is named by its label.
        """
        if self._mode == "file":
            folder, _sep, name = self._file.rpartition("/")
            if not self._file:
                folder = self._folder
        elif self._mode == "folder":
            folder, _sep, name = self._folder.rpartition("/")
            name = name or self._label()
        else:
            folder, name = self._folder, ""
        root = self._root()
        self._picked.text = f"{self._label()}:{folder or '/'}"
        if root is None:
            self._where.set_text("")
        else:
            self._where.set_path(root / folder if folder else root)
        self._chosen.set_text(name or "No file selected")
        tone = "hw-text-body" if name else "hw-text-muted"
        self._chosen.classes(replace=f"text-sm truncate w-full {tone}")
        self._confirm_button.set_enabled(self._mode != "file" or bool(self._file))

    def _label(self) -> str:
        return next((status.label for status in self._volumes if status.key == self._volume), "")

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
        if self._mode == "file" and not (root / relative).is_file():
            return parent, ""
        return parent, name


def _matcher(text: str) -> Callable[[str], bool]:
    """Whether a path inside the volume (POSIX, lower case) matches the filter *text*.

    Text without a wildcard matches a path that contains it. Text with one is a pattern
    for the whole path, as in a ``.gitignore``: ``*`` and ``?`` stay inside one name,
    ``**`` spans folders, ``[ab]`` is one of the characters. It may begin in any folder,
    or only at the top of the volume when it starts with ``/``.

    Example::

        _matcher("audio")("barn/haybale_audio/a.md")          # True: contained
        _matcher("*.png")("scans/day1/a.png")                 # True: a name at any depth
        _matcher("*/results/*.png")("x/results/a.png")        # True
        _matcher("/*.png")("scans/a.png")                     # False: only at the top
    """
    text = text.lower()
    if not _WILDCARDS & set(text):
        return lambda path: text in path
    anchored = text.startswith("/")
    pattern = _glob_regex(text.strip("/"))
    compiled = re.compile(pattern if anchored else f"(?:.*/)?{pattern}")
    return lambda path: compiled.fullmatch(path) is not None


def _glob_regex(pattern: str) -> str:
    """The regular expression of a glob *pattern*, with ``*`` and ``?`` inside one name."""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        char = pattern[i]
        end = pattern.find("]", i + 2) if char == "[" else -1
        if char == "*":
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        elif end != -1:
            body = pattern[i + 1 : end]
            negate = body.startswith("!")
            body = re.escape(body[1:] if negate else body).replace("\\-", "-")
            out.append(f"[{'^' if negate else ''}{body}]")
            i = end + 1
            continue
        else:
            out.append(re.escape(char))
        i += 1
    return "".join(out)


def _root(status: VolumeStatus) -> Path | None:
    """The volume's folder, or ``None`` when it has none here or it is missing."""
    if status.location is None:
        return None
    try:
        location = volume_location(status.key)
    except VolumeError:
        return None
    return location if location.is_dir() else None
