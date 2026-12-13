"""The Files editor: the project's folder tree, read in a worker thread."""

from __future__ import annotations

import threading
from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_studio.editors.file_browser import LazyFileBrowserEditor
from haywire.ui import elements as hui
from haywire.ui.elements.folder_tree import FolderTreeModel

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


async def test_the_project_is_read_while_the_page_goes_on(
    user: User, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page is served while the project is read; the tree follows once it is."""
    (tmp_path / "graphs").mkdir()
    (tmp_path / "graphs" / "a.haywire").write_text("{}")
    gate = threading.Event()

    class HeldModel(FolderTreeModel):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            gate.wait(timeout=10)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(hui, "FolderTreeModel", HeldModel)

    @ui.page("/")
    def page() -> None:
        context = SimpleNamespace(app=SimpleNamespace(workspace_root=tmp_path))
        LazyFileBrowserEditor(cast(Any, None)).draw(cast(Any, context), ui.column())

    await user.open("/")
    await user.should_not_see(kind=ui.tree)
    gate.set()

    await user.should_see(kind=ui.tree, retries=100)
    tree = cast(ui.tree, user.find(kind=ui.tree).elements.pop())
    assert [node["label"] for node in tree.props["nodes"]] == ["graphs"]
