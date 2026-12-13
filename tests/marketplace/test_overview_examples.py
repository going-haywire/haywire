"""The Library Detail's Examples row offers what the library's folder of the Examples volume needs (#505)."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_marketplace.editors._overview_examples import render_examples_row
from haywire.core.di import context as di_context
from haywire.core.library.example_download import STAMP_FILE
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.volumes import (
    EXAMPLES_KEY,
    VolumeStore,
    get_volume_store,
    set_volume_store,
    volume_location,
)
from haywire.core.volumes.settings import EXAMPLES_LOCATION_KEY
from tests.ui.dialog_buttons import confirm

pytestmark = pytest.mark.integration


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def project(tmp_path: Path, project_root: Path) -> Iterator[Path]:
    """An open project: its Examples volume is ``<it>/examples``."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    root = tmp_path / "project"
    root.mkdir()
    di_context.set_workspace_root(root)
    yield root
    set_volume_store(None)
    di_context.set_workspace_root(project_root)


def _library(tmp_path: Path, files: list[dict] | None = None) -> Path:
    module = tmp_path / "lib" / "haybale_x"
    (module / "docs").mkdir(parents=True)
    index = {
        "schema": 1,
        "library": "haybale-x",
        "version": "1.2.0",
        "source": {
            "origin": "https://github.com/acme/repo",
            "ref": "v1.2.0",
            "examples": "examples/haybale-x/",
        },
        "files": [{"path": "demo.haywire", "size": 2}] if files is None else files,
    }
    (module / "docs" / "index.json").write_text(json.dumps(index))
    return module


async def _open(user: User, module: Path) -> None:
    @ui.page("/")
    def page() -> None:
        render_examples_row(str(module), lambda: None)

    await user.open("/")


def _fill(project: Path, version: str | None) -> None:
    """Put a folder for haybale-x in the Examples volume, stamped with *version* (none: the author's own)."""
    folder = project / "examples" / "haybale-x"
    folder.mkdir(parents=True)
    (folder / "demo.haywire").write_text("{}")
    if version is not None:
        (folder / STAMP_FILE).write_text(
            json.dumps({"schema": 1, "library": "haybale-x", "version": version})
        )


@pytest.mark.anyio
async def test_a_library_whose_examples_are_not_here_offers_the_download(
    user: User, project, tmp_path
) -> None:
    await _open(user, _library(tmp_path))

    await user.should_see(marker="library-examples-download")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("stamped", "marker"),
    [
        ("1.1.0", "library-examples-update"),
        ("1.2.0", "library-examples-current"),
        ("1.3.0", "library-examples-newer"),
        (None, "library-examples-own"),
    ],
)
async def test_the_row_offers_what_the_folder_needs(user: User, project, tmp_path, stamped, marker) -> None:
    _fill(project, stamped)

    await _open(user, _library(tmp_path))

    await user.should_see(marker=marker)
    await user.should_not_see(marker="library-examples-download")


@pytest.mark.anyio
async def test_a_library_without_example_files_has_no_row(user: User, project, tmp_path) -> None:
    await _open(user, _library(tmp_path, files=[]))

    await user.should_not_see(marker="library-examples")


@pytest.mark.anyio
async def test_a_folder_picked_for_the_examples_volume_moves_it_for_the_project(
    user: User, project, tmp_path, test_injector
) -> None:
    store = get_volume_store()
    shared = tmp_path / "shared"
    (shared / "examples").mkdir(parents=True)
    store.add("user:volume:shared", label="Shared", description="", location=shared)
    registry = test_injector.get(SettingsRegistry)  # the registry VolumeSettings writes to
    await _open(user, _library(tmp_path))

    try:
        user.find(marker="library-examples-location").click()
        user.find(marker="volume-user:volume:shared").click()
        user.find(kind=ui.tree).trigger("update:selected", str(shared / "examples"))
        await confirm(user)

        assert volume_location(EXAMPLES_KEY) == shared / "examples"
    finally:
        registry.reset_global(EXAMPLES_LOCATION_KEY)
