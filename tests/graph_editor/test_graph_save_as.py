"""Save As: the volume browser in save mode, starting at the graph, with an overwrite confirm."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.editors.graph_save_as import open_graph_save_as_dialog
from haywire.core.di import context
from tests.ui.dialog_buttons import confirm

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """An open project with a graphs folder; ``own_ambient_di`` puts the previous one back."""
    (tmp_path / "graphs").mkdir()
    context.set_workspace_root(tmp_path)
    return tmp_path


async def _open(user: User, project: Path, path: Path | None = None) -> list[Path]:
    saved: list[Path] = []
    entry = SimpleNamespace(path=path, editor=SimpleNamespace(graph=SimpleNamespace(name="My Graph")))

    def save(target: Path) -> bool:
        saved.append(target)
        return True

    @ui.page("/")
    def page() -> None:
        open_graph_save_as_dialog(
            app=SimpleNamespace(workspace_root=str(project)), entry=cast(Any, entry), save_fn=save
        )

    await user.open("/")
    return saved


async def test_a_new_graph_is_saved_in_the_graphs_folder_under_its_name(user: User, project: Path) -> None:
    saved = await _open(user, project)

    assert cast(Any, user.find(marker="path-save-name").elements.pop()).value == "my_graph.haywire"
    await confirm(user)

    assert saved == [project / "graphs" / "my_graph.haywire"]


async def test_another_existing_file_is_overwritten_only_after_a_confirm(user: User, project: Path) -> None:
    (project / "graphs" / "taken.haywire").write_text("{}")
    saved = await _open(user, project)

    cast(Any, user.find(marker="path-save-name").elements.pop()).value = "taken"
    await confirm(user)
    assert saved == []
    await confirm(user)

    assert saved == [project / "graphs" / "taken.haywire"]


async def test_saving_over_the_graphs_own_file_asks_nothing(user: User, project: Path) -> None:
    own = project / "graphs" / "mine.haywire"
    own.write_text("{}")
    saved = await _open(user, project, path=own)

    await confirm(user)

    assert saved == [own]
