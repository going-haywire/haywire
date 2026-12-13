"""Tests for the eager-then-lazy FolderTreeModel and its tree."""

from __future__ import annotations

import sys
import threading
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from haywire.ui.elements.folder_tree import FolderTreeModel
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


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
    assert sentinel["id"] == f"{tmp_path / 'a' / 'b' / 'c'}::__load_more__"
    assert not model.is_sentinel(c["id"])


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


def test_permission_error_yields_no_children(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "locked").mkdir()
    real_iterdir = Path.iterdir

    def fake_iterdir(self: Path):
        if self.name == "locked":
            raise PermissionError("denied")
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", fake_iterdir)
    model = FolderTreeModel(tmp_path)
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
    """The next levels are read in a worker thread: the expand returns before the read ends."""
    _deep(tmp_path)
    model = FolderTreeModel(tmp_path)
    gate = threading.Event()
    read = model.read_children

    def held(node_id: str) -> list[dict] | None:
        gate.wait(timeout=10)
        return read(node_id)

    monkeypatch.setattr(model, "read_children", held)

    @ui.page("/")
    def page() -> None:
        hui.folder_tree(model, on_select=lambda _path: None)

    await user.open("/")
    c_id = str(tmp_path / "a" / "b" / "c")

    user.find(kind=ui.tree).trigger("update:expanded", [c_id])
    assert model.has_sentinel_child(c_id)
    gate.set()

    assert await eventually(lambda: not model.has_sentinel_child(c_id))
