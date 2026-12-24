"""The examples on this machine that place a node, read from the files on disk (#489, #505)."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from haywire.core.di import context as di_context
from haywire.core.library.example_download import STAMP_FILE
from haywire.core.volumes import VolumeStore, set_volume_store

pytestmark = pytest.mark.integration

PRINT = "haybale-core:node:PrintNode"


@pytest.fixture
def elsewhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Another open project, whose libraries are all installed: its Examples volume is ``<it>/examples``."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    root = tmp_path / "project"
    root.mkdir()
    # monkeypatch puts the worker's root back after the test, whatever it was (#410).
    monkeypatch.setattr(di_context, "_workspace_root", root)
    yield root
    set_volume_store(None)


@pytest.fixture
def here(tmp_path: Path, project_root: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """This repository open as the project: every barn library is the project's own."""
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    # monkeypatch puts the worker's root back after the test, whatever it was (#410).
    monkeypatch.setattr(di_context, "_workspace_root", project_root)
    yield project_root
    set_volume_store(None)


def _download(project: Path, project_root: Path, library: str = "haybale-example") -> Path:
    """Copy haybale-example's examples into *project*'s Examples volume as *library*'s folder."""
    folder = project / "examples" / library
    shutil.copytree(project_root / "examples" / "haybale-example", folder)
    return folder


def _stamp(folder: Path, version: str) -> None:
    (folder / STAMP_FILE).write_text(
        json.dumps({"schema": 1, "library": "haybale-example", "version": version})
    )


def test_a_project_library_lists_its_own_examples_from_its_examples_path(library_system, here):
    """In its author's project, haybale-example's example places Core's Print node."""
    examples = library_system.get_node_factory().examples_using(PRINT)

    example = next(
        e for e in examples if e.library == "haybale-example" and e.graph.path == "path_demo.haywire"
    )
    assert example.graph.uses[PRINT] == ["exec", "message"]
    assert example.file.is_file()


def test_an_example_that_is_not_on_this_machine_is_not_listed(library_system, elsewhere):
    assert library_system.get_node_factory().examples_using(PRINT) == []


def test_a_downloaded_example_is_listed_from_the_examples_volume(library_system, elsewhere, project_root):
    folder = _download(elsewhere, project_root)

    examples = library_system.get_node_factory().examples_using(PRINT)

    assert [(e.library, e.file) for e in examples] == [("haybale-example", folder / "path_demo.haywire")]
    assert examples[0].newer_version == ""


def test_a_download_newer_than_the_installed_library_says_its_release(
    library_system, elsewhere, project_root
):
    _stamp(_download(elsewhere, project_root), "999.0.0")

    (example,) = library_system.get_node_factory().examples_using(PRINT)

    assert example.newer_version == "999.0.0"


def test_the_folder_of_a_library_that_is_not_installed_is_not_read(library_system, elsewhere, project_root):
    _download(elsewhere, project_root, library="haybale-not-installed")

    assert library_system.get_node_factory().examples_using(PRINT) == []


def test_a_node_no_example_places_lists_none(library_system, here):
    assert library_system.get_node_factory().examples_using("haybale-example:node:FillDemoNode") == []


def _identity(library_system, library_id: str):
    return library_system.get_library_registry().get_library_identity(library_id)


def test_a_library_lists_every_graph_of_its_download(library_system, elsewhere, project_root):
    """The Library Detail's Examples tab: what this library has here, whatever node it places (#506)."""
    folder = _download(elsewhere, project_root)

    examples = library_system.get_node_factory().library_examples(
        _identity(library_system, "haybale-example")
    )

    assert [example.file for example in examples] == sorted(folder.glob("*.haywire"))


def test_a_library_without_a_download_has_no_examples_here(library_system, elsewhere):
    assert (
        library_system.get_node_factory().library_examples(_identity(library_system, "haybale-example"))
        == []
    )
