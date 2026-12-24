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
from haywire.core.volumes import VolumeStore, set_volume_store

pytestmark = pytest.mark.integration


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An open project: its Examples volume is ``<it>/examples``."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    root = tmp_path / "project"
    root.mkdir()
    # monkeypatch puts the worker's root back after the test, whatever it was (#410).
    monkeypatch.setattr(di_context, "_workspace_root", root)
    yield root
    set_volume_store(None)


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


# ── The Examples tab (#506) ──────────────────────────────────────────────────


def _graph(path: str, label: str, description: str = ""):
    from haywire.core.library.examples import ExampleGraph

    return ExampleGraph(path=path, label=label, description=description)


def _shipped():
    from haywire.core.library.index import IndexFile
    from tests.marketstall.fake_remote import index

    return IndexFile.from_json(index())  # faces.haywire, "Mask the faces"


@pytest.mark.unit
def test_an_installed_library_lists_what_its_release_ships_and_what_is_here(tmp_path) -> None:
    """A graph only in the index has no file (an inert row); one here has its file. By label."""
    from haybale_marketplace.editors._overview_examples import installed_examples
    from haywire.core.library.examples import LocalExample

    own = LocalExample("haybale-remote", tmp_path / "own.haywire", _graph("own.haywire", "My own"))

    entries = installed_examples(_shipped(), [own])

    assert [(entry.label, entry.file) for entry in entries] == [
        ("Mask the faces", None),
        ("My own", tmp_path / "own.haywire"),
    ]


@pytest.mark.unit
def test_a_downloaded_example_is_listed_from_its_file(tmp_path) -> None:
    """What is here is what loads: its title, as edited, wins over the index's."""
    from haybale_marketplace.editors._overview_examples import installed_examples
    from haywire.core.library.examples import LocalExample

    edited = LocalExample(
        "haybale-remote", tmp_path / "faces.haywire", _graph("faces.haywire", "Faces, edited")
    )

    (entry,) = installed_examples(_shipped(), [edited])

    assert (entry.label, entry.file) == ("Faces, edited", tmp_path / "faces.haywire")


@pytest.mark.unit
def test_a_library_not_installed_lists_its_index_examples_without_files() -> None:
    from haybale_marketplace.editors._overview_examples import remote_examples

    (entry,) = remote_examples(_shipped())

    assert (entry.path, entry.label, entry.file) == ("faces.haywire", "Mask the faces", None)
    assert remote_examples(None) == []


async def _open_rows(user: User, entries, opened: list) -> None:
    from haybale_marketplace.editors._overview_examples import render_example_rows

    @ui.page("/")
    def page() -> None:
        render_example_rows(entries, lambda file, args: opened.append(file))

    await user.open("/")


@pytest.mark.anyio
async def test_an_example_here_opens_its_file_menu_and_one_elsewhere_is_inert(user: User, tmp_path) -> None:
    """Until the examples are downloaded there is nothing to load: the row does nothing (#506)."""
    from haybale_marketplace.editors._overview_examples import ExampleEntry

    opened: list[Path] = []
    here = ExampleEntry("own.haywire", "My own", "", tmp_path / "own.haywire")
    elsewhere = ExampleEntry("faces.haywire", "Mask the faces", "Finds faces.")
    await _open_rows(user, [here, elsewhere], opened)
    await user.should_see("faces.haywire")  # a row names its file

    user.find(marker="library-example-faces.haywire").click()
    assert opened == []
    user.find(marker="library-example-own.haywire").click()
    assert opened == [tmp_path / "own.haywire"]
