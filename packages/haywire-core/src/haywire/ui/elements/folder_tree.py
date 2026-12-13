"""Eager-then-lazy folder tree.

``FolderTreeModel`` walks a folder ``batch_depth`` levels deep up front (three
by default) and plants a "Click to load children" sentinel under every folder
that still has unloaded contents; expanding the sentinel loads ``batch_depth``
more levels. ``folder_tree`` renders a model as a ``ui.tree`` and loads those
levels in a worker thread; ``draw_folder_tree`` reads the first levels in one
too, with a spinner meanwhile, so a large folder never stalls the page.

Symlinked directories are leaves (never followed). Excluded directory names
and dot-entries (except ``.haywire``) are skipped.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path

from nicegui import background_tasks, run, ui

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset(
    {"__pycache__", ".venv", "venv", "node_modules", "dist", "build", ".git"}
)
"""Directory names a project-style tree skips: caches, virtualenvs, build output, VCS."""

# Suffix of the id of a folder's "load more" sentinel child.
_LOAD_MORE_ID = "__load_more__"
_SENTINEL_SEP = "::"
_LOAD_MORE_LABEL = "Click to load children"
_LOADING_LABEL = "Loading…"


class FolderTreeModel:
    """Q-tree node dicts for a folder, loaded ``batch_depth`` levels at a time.

    ``nodes`` holds q-tree node dicts (``id`` is the absolute path string,
    ``label`` the entry name). Folders past the batch depth carry a single
    sentinel child until ``expand_sentinel`` loads them. ``extensions``
    (``".png"``-style, matched ignoring case) limits the files shown; empty
    shows every file. A file in ``disabled`` (absolute paths, compared with
    symlinks resolved) is shown greyed and cannot be selected.

    Example::

        model = FolderTreeModel(Path("/project"), show_files=False)
        images = FolderTreeModel(Path("/scans"), extensions=frozenset({".png", ".jpg"}))
        model.expand_sentinel("/project/a/b/c")  # load the next batch
    """

    def __init__(
        self,
        root: Path,
        *,
        show_files: bool = True,
        exclude_dirs: frozenset[str] = frozenset(),
        extensions: frozenset[str] = frozenset(),
        batch_depth: int = 3,
        disabled: frozenset[Path] = frozenset(),
    ) -> None:
        self.root = root
        self.disabled = frozenset(path.resolve() for path in disabled)
        self.show_files = show_files
        self.exclude_dirs = exclude_dirs
        self.extensions = frozenset(ext.lower() for ext in extensions)
        self.batch_depth = batch_depth
        self.nodes: list[dict] = []
        self._by_id: dict[str, dict] = {}
        self.rebuild()

    def rebuild(self) -> None:
        """Re-walk from the root and reset every sentinel."""
        self._by_id.clear()
        self.nodes = self._build_subtree(self.root, depth=0)
        self._index_nodes(self.nodes)

    def is_sentinel(self, node_id: str) -> bool:
        """Return whether ``node_id`` is a "load more" sentinel."""
        return node_id.endswith(_LOAD_MORE_ID)

    def node(self, node_id: str) -> dict | None:
        """Return the node dict for ``node_id``, or ``None`` when unknown (sentinels are not indexed)."""
        return self._by_id.get(node_id)

    def has_sentinel_child(self, node_id: str) -> bool:
        """Return whether the node's children are still an unloaded sentinel."""
        node = self._by_id.get(node_id)
        if node is None:
            return False
        return any(self.is_sentinel(child["id"]) for child in node.get("children") or [])

    def expand_sentinel(self, node_id: str) -> bool:
        """Load ``batch_depth`` more levels under folder ``node_id``; return whether children were loaded."""
        children = self.read_children(node_id)
        if children is None:
            return False
        self.attach(node_id, children)
        return True

    def read_children(self, node_id: str) -> list[dict] | None:
        """Read ``batch_depth`` levels under folder ``node_id`` without changing the model.

        Safe in a worker thread while the page reads the model; :meth:`attach` puts the
        result in. ``None`` when ``node_id`` is unknown or no longer a folder.
        """
        if node_id not in self._by_id or not Path(node_id).is_dir():
            return None
        return self._build_subtree(Path(node_id), depth=0)

    def attach(self, node_id: str, children: list[dict]) -> None:
        """Make *children*, from :meth:`read_children`, the children of folder ``node_id``."""
        node = self._by_id.get(node_id)
        if node is None:
            return
        node["children"] = children
        self._index_nodes(children)

    def mark_loading(self, node_id: str) -> None:
        """Label the sentinel of folder ``node_id`` as loading, while its children are read."""
        node = self._by_id.get(node_id)
        for child in (node or {}).get("children") or []:
            if self.is_sentinel(child["id"]):
                child["label"] = _LOADING_LABEL

    @staticmethod
    def sentinel_parent_id(sentinel_id: str) -> str:
        """Return the folder id a sentinel id belongs to."""
        return sentinel_id[: -(len(_SENTINEL_SEP) + len(_LOAD_MORE_ID))]

    def _skipped(self, entry: Path) -> bool:
        if entry.name.startswith(".") and entry.name != ".haywire":
            return True
        is_dir = entry.is_dir()
        if is_dir:
            return entry.name in self.exclude_dirs
        if not self.show_files:
            return True
        return bool(self.extensions) and entry.suffix.lower() not in self.extensions

    def _build_subtree(self, path: Path, depth: int) -> list[dict]:
        items: list[dict] = []
        try:
            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except (PermissionError, OSError):
            return items
        for entry in entries:
            if self._skipped(entry):
                continue
            node: dict = {"id": str(entry), "label": entry.name}
            if self.disabled and entry.resolve() in self.disabled:
                node["disabled"] = True
            if entry.is_dir() and not entry.is_symlink():
                if depth + 1 < self.batch_depth:
                    node["children"] = self._build_subtree(entry, depth + 1)
                else:
                    node["children"] = self._sentinel_for(entry)
            items.append(node)
        return items

    def _sentinel_for(self, path: Path) -> list[dict]:
        """Return a single "load more" child for ``path``, or [] when nothing visible is inside."""
        try:
            for entry in path.iterdir():
                if self._skipped(entry):
                    continue
                return [
                    {
                        "id": f"{path}{_SENTINEL_SEP}{_LOAD_MORE_ID}",
                        "label": _LOAD_MORE_LABEL,
                    }
                ]
        except (PermissionError, OSError):
            pass
        return []

    def _index_nodes(self, nodes: list[dict]) -> None:
        for node in nodes:
            if self.is_sentinel(node["id"]):
                continue
            self._by_id[node["id"]] = node
            self._index_nodes(node.get("children") or [])


def folder_tree(
    model: FolderTreeModel,
    *,
    on_select: Callable[[Path], None],
    keep_selection: bool = False,
    selected: Path | None = None,
    empty_label: str | None = None,
) -> ui.tree:
    """Render ``model`` as a ``ui.tree`` and return it.

    Clicking a sentinel, or expanding a folder whose only child is a sentinel,
    loads the next batch in a worker thread; the sentinel reads *Loading…*
    meanwhile. Clicking a folder toggles its expansion. ``on_select`` receives
    the path of every clicked file or folder (never a sentinel).

    Args:
        model: The folder's nodes.
        on_select: Called with each clicked file or folder.
        keep_selection: Keep the last clicked file or folder selected, a folder
            too, and a second click on it too: for a list that picks one. By
            default a folder click only opens or closes it.
        selected: The file or folder shown selected at first.
        empty_label: What the tree says when it has no entries; the tree's
            ``no-nodes-label`` prop, which a caller may change later.
    """
    tree: ui.tree
    loading: set[str] = set()
    # The selected node, which keep_selection holds on to.
    last: list[str] = [str(selected)] if selected is not None else []

    def push_nodes(parent_id: str) -> None:
        # Vue/Quasar prop diff is reference-based, so push a fresh deep copy. Quasar resets
        # its expansion on a full nodes replacement; re-apply the expanded ids plus the parent.
        previously_expanded = list(tree.props.get("expanded", []) or [])
        tree.props["nodes"] = copy.deepcopy(model.nodes)
        keep = [eid for eid in previously_expanded if not model.is_sentinel(eid)]
        if parent_id not in keep:
            keep.append(parent_id)
        tree.props["expanded"] = keep
        tree.update()

    async def load(parent_id: str) -> None:
        if parent_id in loading:
            return
        loading.add(parent_id)
        try:
            model.mark_loading(parent_id)
            push_nodes(parent_id)
            children = await run.io_bound(model.read_children, parent_id)
            if tree.is_deleted:
                return
            model.attach(parent_id, children or [])
            push_nodes(parent_id)
        finally:
            loading.discard(parent_id)

    def expand(parent_id: str) -> None:
        background_tasks.create(load(parent_id), name="folder-tree-load")

    def handle_expand(expanded_ids: list[str]) -> None:
        for node_id in expanded_ids or []:
            if not model.is_sentinel(node_id) and model.has_sentinel_child(node_id):
                expand(node_id)

    def handle_select(node_id: str | None) -> None:
        if not node_id:
            # Quasar deselects a selected node when it is clicked again.
            if not (keep_selection and last):
                return
            node_id = last[0]
            tree.props["selected"] = node_id
            tree.update()
        if model.is_sentinel(node_id):
            tree.deselect()
            expand(model.sentinel_parent_id(node_id))
            return
        path = Path(node_id)
        if not path.is_file():
            expanded = tree.props.get("expanded", [])
            if node_id in expanded:
                tree.collapse([node_id])
            else:
                tree.expand([node_id])
            if not keep_selection:
                tree.deselect()
        if keep_selection:
            last[:] = [node_id]
        on_select(path)

    tree = (
        ui.tree(
            copy.deepcopy(model.nodes),
            label_key="label",
            node_key="id",
            on_select=lambda e: handle_select(e.value),
            # on_expand makes `expanded` a controlled prop, so the server tracks
            # arrow-driven expansion; without it the first sentinel click re-applies a
            # stale (empty) set and collapses the whole tree.
            on_expand=lambda e: handle_expand(e.value),
        )
        .props("dense no-transition")
        .classes("w-full text-sm hw-tree")
    )
    if selected is not None:
        tree.props["selected"] = str(selected)
    if empty_label is not None:
        tree.props["no-nodes-label"] = empty_label
    return tree


def reading_spinner(text: str) -> ui.column:
    """The spinner a box shows while a folder is read (design guide §8.22), with *text* under it."""
    with ui.column().classes("w-full items-center gap-2 py-6") as box:
        ui.spinner(size="24px").classes("hw-text-dim")
        ui.label(text).classes("hw-hint")
    return box


async def draw_folder_tree(
    box: ui.element,
    read: Callable[[], FolderTreeModel],
    *,
    reading: str,
    on_select: Callable[[Path], None],
    keep_selection: bool = False,
    selected: Path | None = None,
    empty_label: str | None = None,
    current: Callable[[], bool] = lambda: True,
) -> tuple[FolderTreeModel, ui.tree] | None:
    """Show a spinner in *box*, read the model in a worker thread, then draw its tree in *box*.

    The page stays responsive while a large folder is read. Returns the model and its
    tree, or ``None`` when *box* was deleted meanwhile or *current* says a newer read
    overtook this one (the box is then left to that read).

    Args:
        box: The element the spinner, then the tree, replaces the contents of.
        read: Builds the model; runs in a worker thread. A caller that keeps a model
            may return it again.
        reading: The text under the spinner, such as ``"Reading Project…"``.
        on_select, keep_selection, selected, empty_label: As for :func:`folder_tree`.
        current: Whether this read is still wanted, asked once the model is read.

    Example::

        await draw_folder_tree(box, lambda: FolderTreeModel(root), reading="Reading the project…",
                               on_select=show)
    """
    box.clear()
    with box:
        reading_spinner(reading)
    model = await run.io_bound(read)
    # io_bound gives None only while the app shuts down.
    if model is None or box.is_deleted or not current():
        return None
    box.clear()
    with box:
        tree = folder_tree(
            model,
            on_select=on_select,
            keep_selection=keep_selection,
            selected=selected,
            empty_label=empty_label,
        )
    return model, tree
