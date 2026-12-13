"""The volume browser: the volumes beside a folder tree, a filter, and a pick as a volume path."""

from __future__ import annotations

import importlib
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.volumes import VolumePath, VolumeStore, set_volume_store
from haywire.ui import elements as hui
from tests.ui.dialog_buttons import confirm

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

SCANS = "user:volume:scans"
OTHER = "user:volume:other"
GONE = "user:volume:gone"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def volumes(tmp_path: Path) -> Any:
    """Scans (two folders of graphs), Other (one graph) and Gone (its folder missing)."""
    store = VolumeStore(tmp_path / "volumes.toml")
    set_volume_store(store)
    scans = tmp_path / "scans"
    (scans / "day1").mkdir(parents=True)
    (scans / "day1" / "a.haywire").write_text("{}")
    (scans / "day2" / "deep").mkdir(parents=True)
    (scans / "day2" / "deep" / "blur.haywire").write_text("{}")
    (scans / "day2" / "notes.txt").write_text("x")
    other = tmp_path / "other"
    other.mkdir()
    (other / "b.haywire").write_text("{}")
    store.add(SCANS, label="Scans", description="", location=scans)
    store.add(OTHER, label="Other", description="", location=other)
    store.add(GONE, label="Gone", description="", location=tmp_path / "gone")
    yield {"scans": scans, "other": other}
    set_volume_store(None)


async def _open(user: User, **kwargs: Any) -> list[VolumePath]:
    picked: list[VolumePath] = []

    @ui.page("/")
    def page() -> None:
        hui.volume_browser(title="Browse", on_pick=picked.append, **kwargs)

    await user.open("/")
    return picked


async def _tree(user: User) -> ui.tree:
    """The tree once the volume has been read: it is drawn after a worker thread reads the folders."""
    await user.should_see(marker="volume-tree", retries=100)
    return cast(ui.tree, user.find(marker="volume-tree").elements.pop())


def _labels(nodes: list[dict]) -> list[str]:
    out: list[str] = []
    for node in nodes:
        out.append(node["label"])
        out.extend(_labels(node.get("children") or []))
    return out


async def _select(user: User, path: Path) -> None:
    (await _tree(user)).props["selected"] = str(path)
    user.find(marker="volume-tree").trigger("update:selected", str(path))


async def test_a_file_is_selected_first_and_picked_with_open(user: User, volumes) -> None:
    picked = await _open(user, start=VolumePath(SCANS, ""))

    await _select(user, volumes["scans"] / "day1" / "a.haywire")
    await user.should_see(marker="path-picked", content="Scans:day1/a.haywire")
    assert picked == []
    await confirm(user)

    assert picked == [VolumePath(SCANS, "day1/a.haywire")]


async def test_open_picks_nothing_before_a_file_is_selected(user: User, volumes) -> None:
    picked = await _open(user, start=VolumePath(SCANS, ""))
    await _tree(user)

    await confirm(user)

    assert picked == []


async def test_a_start_file_is_already_selected(user: User, volumes) -> None:
    picked = await _open(user, start=VolumePath(SCANS, "day1/a.haywire"))
    await _tree(user)

    await confirm(user)

    assert picked == [VolumePath(SCANS, "day1/a.haywire")]


async def test_a_pick_in_another_volume_names_that_volume(user: User, volumes) -> None:
    picked = await _open(user, start=VolumePath(SCANS, ""), extensions=[".haywire"])
    await _tree(user)

    user.find(marker=f"volume-{OTHER}").click()
    assert _labels((await _tree(user)).props["nodes"]) == ["b.haywire"]
    await _select(user, volumes["other"] / "b.haywire")
    await confirm(user)

    assert picked == [VolumePath(OTHER, "b.haywire")]


async def test_a_volume_whose_folder_is_missing_cannot_be_chosen(user: User, volumes) -> None:
    await _open(user, start=VolumePath(SCANS, ""))
    await _tree(user)

    user.find(marker=f"volume-{GONE}").click()

    assert "day1" in _labels((await _tree(user)).props["nodes"])


async def test_the_filter_lists_matches_anywhere_in_the_volume(user: User, volumes) -> None:
    picked = await _open(user, start=VolumePath(SCANS, ""), extensions=[".haywire"])
    await _tree(user)

    user.find(marker="volume-filter").type("blur")
    assert _labels((await _tree(user)).props["nodes"]) == ["day2/deep/blur.haywire"]
    await _select(user, volumes["scans"] / "day2" / "deep" / "blur.haywire")
    await confirm(user)

    assert picked == [VolumePath(SCANS, "day2/deep/blur.haywire")]


async def test_a_search_that_stops_early_says_so(user: User, volumes, monkeypatch) -> None:
    """A large volume (a home folder) is searched only so far, and the dialog says the list may be short."""
    # The package exports the function under the module's name: fetch the module itself.
    monkeypatch.setattr(importlib.import_module("haywire.ui.elements.volume_browser"), "_MAX_FOLDERS", 1)
    await _open(user, start=VolumePath(SCANS, ""), extensions=[".haywire"])
    await _tree(user)

    user.find(marker="volume-filter").type("blur")
    assert _labels((await _tree(user)).props["nodes"]) == []

    note = cast(Any, user.find(marker="volume-note").elements.pop())
    assert note.text


async def test_a_disabled_file_is_greyed_and_cannot_be_picked(user: User, volumes) -> None:
    graph = volumes["scans"] / "day1" / "a.haywire"
    picked = await _open(user, start=VolumePath(SCANS, ""), disabled=[graph])

    node = (await _tree(user)).props["nodes"][0]["children"][0]
    assert (node["label"], node.get("disabled")) == ("a.haywire", True)
    await _select(user, graph)
    await confirm(user)

    assert picked == []


async def test_save_opens_at_the_start_and_adds_the_suffix(user: User, volumes) -> None:
    picked = await _open(user, mode="save", suffix=".haywire", start=VolumePath(SCANS, "day1/old.haywire"))

    name = cast(Any, user.find(marker="path-save-name").elements.pop())
    assert name.value == "old.haywire"
    name.value = "new"
    await confirm(user)

    assert picked == [VolumePath(SCANS, "day1/new.haywire")]


async def test_folder_mode_lists_matching_folders(user: User, volumes) -> None:
    picked = await _open(user, mode="folder", start=VolumePath(SCANS, ""))
    await _tree(user)

    user.find(marker="volume-filter").type("deep")
    assert _labels((await _tree(user)).props["nodes"]) == ["day2/deep"]
    await _select(user, volumes["scans"] / "day2" / "deep")
    await confirm(user)

    assert picked == [VolumePath(SCANS, "day2/deep")]
