"""Component Detail lists the examples on this machine that place a node (#489, #505)."""

from __future__ import annotations

import json
import shutil
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_studio.editors.component_docs_editor import ComponentDocsEditor
from haywire.core.di import context as di_context
from haywire.core.library.example_download import STAMP_FILE
from haywire.core.volumes import VolumeStore, set_volume_store
from haywire.ui.hover_tip import TIP_DESC_ATTR

pytestmark = pytest.mark.integration

PRINT = "haybale-core:node:PrintNode"
EXAMPLE_MARKER = "example-haybale-example-path_demo.haywire"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def elsewhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Another open project, with an empty volumes file: its Examples volume is ``<it>/examples``."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    root = tmp_path / "project"
    root.mkdir()
    # monkeypatch puts the worker's root back after the test, whatever it was (#410).
    monkeypatch.setattr(di_context, "_workspace_root", root)
    yield root
    set_volume_store(None)


async def _open(user: User, library_system) -> None:
    @ui.page("/")
    def page() -> None:
        app = SimpleNamespace(node_factory=library_system.get_node_factory(), library_service=library_system)
        context = SimpleNamespace(active_component=PRINT, app=app)
        ComponentDocsEditor(SimpleNamespace()).draw(context, ui.column())  # type: ignore[arg-type]  # a page, no slot

    await user.open("/")


@pytest.mark.anyio
async def test_an_example_that_is_not_on_this_machine_is_not_listed(
    user: User, library_system, elsewhere
) -> None:
    await _open(user, library_system)

    await user.should_not_see(marker=EXAMPLE_MARKER)


@pytest.mark.anyio
async def test_a_downloaded_example_is_listed(user: User, library_system, elsewhere, project_root) -> None:
    shutil.copytree(
        project_root / "examples" / "haybale-example", elsewhere / "examples" / "haybale-example"
    )

    await _open(user, library_system)

    await user.should_see(marker=EXAMPLE_MARKER)
    await user.should_not_see(marker="example-newer")


@pytest.mark.anyio
async def test_an_example_of_a_newer_release_says_so(
    user: User, library_system, elsewhere, project_root
) -> None:
    folder = elsewhere / "examples" / "haybale-example"
    shutil.copytree(project_root / "examples" / "haybale-example", folder)
    (folder / STAMP_FILE).write_text(
        json.dumps({"schema": 1, "library": "haybale-example", "version": "999.0.0"})
    )

    await _open(user, library_system)

    await user.should_see(marker="example-newer")


@pytest.mark.anyio
async def test_the_hover_tip_carries_the_description_and_the_wired_ports(
    user: User, library_system, elsewhere, project_root
) -> None:
    folder = elsewhere / "examples" / "haybale-example"
    shutil.copytree(project_root / "examples" / "haybale-example", folder)
    description = json.loads((folder / "path_demo.haywire").read_text())["meta"]["values"]["description"]

    await _open(user, library_system)

    (row,) = user.find(marker=EXAMPLE_MARKER).elements
    tip = row.props[TIP_DESC_ATTR]
    assert description in tip
    assert "exec, message" in tip
