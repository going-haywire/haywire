"""Component Detail lists the examples that place a node, from the library indexes (#489)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_studio.editors.component_docs_editor import ComponentDocsEditor
from haywire.core.di import context as di_context
from haywire.core.volumes import VolumeStore, set_volume_store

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
def elsewhere(tmp_path: Path, project_root: Path) -> Iterator[Path]:
    """Another open project, with an empty volumes file: its Examples volume is ``<it>/examples``."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    root = tmp_path / "project"
    root.mkdir()
    di_context.set_workspace_root(root)
    yield root
    set_volume_store(None)
    di_context.set_workspace_root(project_root)


async def _open(user: User, library_system) -> None:
    @ui.page("/")
    def page() -> None:
        app = SimpleNamespace(node_factory=library_system.get_node_factory(), library_service=library_system)
        context = SimpleNamespace(active_component=PRINT, app=app)
        ComponentDocsEditor(SimpleNamespace()).draw(context, ui.column())  # type: ignore[arg-type]  # a page, no slot

    await user.open("/")


@pytest.mark.anyio
async def test_an_example_that_is_not_here_links_to_the_repository(
    user: User, library_system, elsewhere
) -> None:
    await _open(user, library_system)

    await user.should_see(marker=EXAMPLE_MARKER)
    await user.should_see(marker=f"{EXAMPLE_MARKER}-repository")


@pytest.mark.anyio
async def test_an_example_in_the_examples_volume_is_found_here(
    user: User, library_system, elsewhere
) -> None:
    downloaded = elsewhere / "examples" / "haybale-example"
    downloaded.mkdir(parents=True)
    (downloaded / "path_demo.haywire").write_text("{}")

    await _open(user, library_system)

    await user.should_see(marker=EXAMPLE_MARKER)
    await user.should_not_see(marker=f"{EXAMPLE_MARKER}-repository")
