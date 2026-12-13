"""Save as Example: save into a project library's example folder and list what would not travel (#505)."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_haystack.editors.save_as_example import example_file_name, open_save_as_example_dialog
from haywire.core.library.examples import ExampleTarget
from haywire.core.volumes import EXAMPLES_KEY, PROJECT_KEY


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.mark.parametrize(
    ("name", "file"),
    [
        ("blur demo", "blur demo.haywire"),
        ("blur.haywire", "blur.haywire"),
        ("../blur", None),
        ("sub/blur", None),
        ("", None),
    ],
)
def test_an_example_name_becomes_a_file_in_the_folder_and_never_a_path(name, file):
    assert example_file_name(name) == file


def _target(tmp_path: Path, library: str = "haybale-x") -> ExampleTarget:
    return ExampleTarget(
        library=library,
        label=library,
        haybale_name=library,
        folder=tmp_path / "examples" / library,
        package_root=tmp_path / "barn" / library,
    )


def _graph_writer(volume: str, relative: str):
    """A save that writes a graph whose node stores ``(volume, relative)``."""

    def save(path: Path) -> bool:
        node = {
            "registry_key": "haybale-x:node:Load",
            "node_data": {"file": {"volume": volume, "relative": relative}},
        }
        path.write_text(json.dumps({"nodes": {"n1": node}, "edges": []}))
        return True

    return save


async def _save(user: User, targets: list[ExampleTarget], save_fn) -> list[Path]:
    saved: list[Path] = []

    @ui.page("/")
    def page() -> None:
        open_save_as_example_dialog(
            targets=targets, graph_name="Blur Demo", save_fn=save_fn, on_success=saved.append
        )

    await user.open("/")
    user.find(marker="save-example-confirm").click()
    return saved


@pytest.mark.anyio
async def test_the_example_is_saved_in_the_library_folder_under_its_name(user: User, tmp_path) -> None:
    target = _target(tmp_path)
    (target.folder / "assets").mkdir(parents=True)
    (target.folder / "assets" / "a.png").write_bytes(b"x")

    saved = await _save(user, [target], _graph_writer(EXAMPLES_KEY, "haybale-x/assets/a.png"))

    assert saved == [target.folder / "Blur Demo.haywire"]
    await user.should_not_see(marker="save-example-problems")


@pytest.mark.anyio
async def test_a_path_that_would_not_travel_is_listed_after_the_save(user: User, tmp_path) -> None:
    target = _target(tmp_path)

    saved = await _save(user, [target], _graph_writer(PROJECT_KEY, "media/clip.mp4"))

    assert saved[0].is_file(), "the file stays"
    await user.should_see(marker="save-example-problems")


@pytest.mark.anyio
async def test_the_library_choice_shows_only_when_the_project_has_several(user: User, tmp_path) -> None:
    @ui.page("/")
    def page() -> None:
        open_save_as_example_dialog(targets=[_target(tmp_path)], graph_name="g", save_fn=lambda _: True)

    await user.open("/")

    await user.should_not_see(marker="save-example-library")


@pytest.mark.anyio
async def test_with_several_libraries_nothing_is_saved_until_one_is_picked(user: User, tmp_path) -> None:
    """A preselected first library took a quick Save into the wrong library (live check round 1)."""
    targets = [_target(tmp_path, "haybale-a"), _target(tmp_path, "haybale-b")]
    saved: list[Path] = []

    @ui.page("/")
    def page() -> None:
        open_save_as_example_dialog(
            targets=targets, graph_name="g", save_fn=_graph_writer(EXAMPLES_KEY, ""), on_success=saved.append
        )

    await user.open("/")
    user.find(marker="save-example-confirm").click()
    assert saved == []

    (library,) = user.find(kind=ui.select, marker="save-example-library").elements
    library.set_value("haybale-b")
    user.find(marker="save-example-confirm").click()

    assert saved == [targets[1].folder / "g.haywire"]


@pytest.mark.anyio
async def test_the_target_is_named_as_the_examples_volume_names_it(user: User, tmp_path) -> None:
    """The example's own files refer to it through the Examples volume; the dialog shows that address."""

    @ui.page("/")
    def page() -> None:
        open_save_as_example_dialog(
            targets=[_target(tmp_path)], graph_name="Blur Demo", save_fn=lambda _p: True
        )

    await user.open("/")

    await user.should_see(marker="save-example-target", content="Examples:haybale-x/Blur Demo.haywire")
