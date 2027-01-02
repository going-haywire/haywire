"""The eager-then-lazy ``FolderTreeModel`` over a real folder in ``tmp_path``, and its tree on a page.

The expected values come from the docstrings of ``haywire.ui.elements.folder_tree`` (``batch_depth``
levels up front, three by default, and a sentinel under every folder that still has unloaded
contents; symlinked folders are leaves; excluded names and dot-entries but ``.haywire`` are
skipped), of ``FolderTreeModel`` (``extensions`` matched ignoring case; ``rebuild`` resets every
sentinel; ``expand_sentinel`` returns whether children were loaded) and of ``folder_tree`` (the
next levels are read in a worker thread). The file system is the edge: a folder that cannot be
read is a real one with its permissions taken away, and a slow read is held at ``Path.iterdir``.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from haywire.ui.elements.folder_tree import FolderTreeModel
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.unit


def _deep(root: Path) -> Path:
    leaf = root / "a" / "b" / "c" / "d" / "e"
    leaf.mkdir(parents=True)
    (leaf / "deep.txt").write_text("x")
    (root / "top.txt").write_text("x")
    return leaf


def _find(nodes: list[dict], label: str) -> dict:
    return next(n for n in nodes if n["label"] == label)


def test_three_levels_eager_then_sentinel(tmp_path: Path) -> None:
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    a = _find(model.nodes, "a")
    b = _find(a["children"], "b")
    c = _find(b["children"], "c")
    assert len(c["children"]) == 1
    sentinel = c["children"][0]
    assert model.is_sentinel(sentinel["id"])
    assert not model.is_sentinel(c["id"])
    assert model.has_sentinel_child(c["id"])


def test_expand_sentinel_loads_three_more_levels(tmp_path: Path) -> None:
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    c_id = str(tmp_path / "a" / "b" / "c")
    assert model.expand_sentinel(c_id) is True
    c = model.node(c_id)
    assert c is not None
    d = _find(c["children"], "d")
    e = _find(d["children"], "e")
    assert [n["label"] for n in e["children"]] == ["deep.txt"]
    # Already loaded: expanding again reloads the same subtree and still reports success.
    assert model.expand_sentinel(c_id) is True
    assert model.node(str(tmp_path / "a" / "b" / "c" / "d" / "e")) is not None


def test_expand_unknown_or_non_dir_returns_false(tmp_path: Path) -> None:
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    assert model.expand_sentinel(str(tmp_path / "nope")) is False
    assert model.expand_sentinel(str(tmp_path / "top.txt")) is False
    assert model.node(str(tmp_path / "nope")) is None


def test_show_files_false_lists_only_folders(tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "inner.txt").write_text("x")
    (tmp_path / "file.txt").write_text("x")
    model = FolderTreeModel(tmp_path, show_files=False)
    assert [n["label"] for n in model.nodes] == ["dir"]
    assert model.nodes[0]["children"] == []


def test_excluded_and_dot_dirs_skipped_haywire_kept(tmp_path: Path) -> None:
    for name in ("node_modules", ".git", ".hidden", ".haywire", "keep"):
        (tmp_path / name).mkdir()
    (tmp_path / ".dotfile").write_text("x")
    model = FolderTreeModel(tmp_path, exclude_dirs=frozenset({"node_modules", ".git"}))
    assert sorted(n["label"] for n in model.nodes) == [".haywire", "keep"]


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_dir_is_leaf(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "f.txt").write_text("x")
    (tmp_path / "link").symlink_to(target, target_is_directory=True)
    model = FolderTreeModel(tmp_path)
    link = _find(model.nodes, "link")
    assert "children" not in link


def _can_list(folder: Path) -> bool:
    try:
        next(folder.iterdir(), None)
    except PermissionError:
        return False
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_a_folder_that_cannot_be_read_has_no_children(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "inner.txt").write_text("x")
    locked.chmod(0)
    try:
        if _can_list(locked):
            pytest.skip(
                "the folder can still be listed with mode 0: run as root, or the file system ignores modes"
            )
        model = FolderTreeModel(tmp_path)
    finally:
        locked.chmod(0o755)

    assert _find(model.nodes, "locked")["children"] == []


def test_rebuild_resets_sentinels(tmp_path: Path) -> None:
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    c_id = str(tmp_path / "a" / "b" / "c")
    model.expand_sentinel(c_id)
    model.rebuild()
    c = model.node(c_id)
    assert c is not None
    assert model.is_sentinel(c["children"][0]["id"])


def test_extensions_limit_files_ignoring_case(tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "inner.png").write_text("x")
    (tmp_path / "a.PNG").write_text("x")
    (tmp_path / "b.txt").write_text("x")
    model = FolderTreeModel(tmp_path, extensions=frozenset({".png"}))
    assert [n["label"] for n in model.nodes] == ["dir", "a.PNG"]
    assert [n["label"] for n in model.nodes[0]["children"]] == ["inner.png"]


@pytest.mark.anyio
async def test_a_deeper_folder_is_read_while_the_page_goes_on(
    user: User, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next levels are read in a worker thread: the expand returns before the read ends.

    The read of the folder is held at the file system, as a slow disk holds it.
    """
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    c = tmp_path / "a" / "b" / "c"
    gate = threading.Event()
    iterdir = Path.iterdir

    def held(self: Path):
        if self == c:
            gate.wait(timeout=10)
        return iterdir(self)

    monkeypatch.setattr(Path, "iterdir", held)

    @ui.page("/")
    def page() -> None:
        hui.folder_tree(model, on_select=lambda _path: None)

    await user.open("/")
    c_id = str(c)

    tree = user.find(kind=ui.tree)
    (shown,) = tree.elements
    before = _sentinel_label(shown, model, c_id)
    tree.trigger("update:expanded", [c_id])

    # While the read is held, the page goes on: the tree is sent its sentinel marked as loading.
    assert await eventually(lambda: _sentinel_label(shown, model, c_id) not in (before, None))
    gate.set()

    assert await eventually(lambda: not model.has_sentinel_child(c_id))


def _sentinel_label(tree: ui.tree, model: FolderTreeModel, folder_id: str) -> str | None:
    """The label of the sentinel under ``folder_id`` in the nodes the tree was last sent, if it has one."""
    stack = list(tree.props["nodes"])
    while stack:
        node = stack.pop()
        if node["id"] == folder_id:
            children = node.get("children") or []
            sentinels = [child for child in children if model.is_sentinel(child["id"])]
            return sentinels[0]["label"] if sentinels else None
        stack.extend(node.get("children") or [])
    return None


@pytest.mark.anyio
async def test_a_click_on_a_sentinel_loads_its_folder(user: User, tmp_path: Path) -> None:
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    c_id = str(tmp_path / "a" / "b" / "c")
    picked: list[Path] = []

    @ui.page("/")
    def page() -> None:
        hui.folder_tree(model, on_select=picked.append)

    await user.open("/")
    (sentinel,) = model.node(c_id)["children"]  # type: ignore[index]

    user.find(kind=ui.tree).trigger("update:selected", sentinel["id"])

    assert await eventually(lambda: not model.has_sentinel_child(c_id))
    assert [n["label"] for n in model.node(c_id)["children"]] == ["d"]  # type: ignore[index]
    assert picked == []
