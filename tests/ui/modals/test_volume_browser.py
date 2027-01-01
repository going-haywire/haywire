"""The volume browser: the volumes beside a folder tree, a filter, and a pick as a volume path.

The browser is opened on a page under NiceGUI's user simulation, over volumes the test adds to the
real volume store (the ambient one ``tests/conftest.py`` puts in ``tmp_path``), each a real folder
there. A user clicks a volume, types in the filter and confirms; a node of the tree is selected as
Quasar's tree reports it, ``update:selected``. The dialog's buttons are found by their place
(``tests/ui/dialog_buttons.py``), never their words.

The expected values come from ``volume_browser``'s docstring: what the line under the title
names, a missing volume greyed, the filter's matches by path or ``.gitignore``-like pattern, its
text kept when another volume is chosen, a click that selects and a confirm that picks, the
``disabled`` files, ``save`` mode's name and ``suffix``, ``empty_text``; and ``folder_tree``'s
``keep_selection`` (a second click keeps the folder selected).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.core.volumes import VolumePath, get_volume_store
from haywire.ui.modals import volume_browser
from tests.ui.dialog_buttons import confirm

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

SCANS = "user:volume:scans"
OTHER = "user:volume:other"
GONE = "user:volume:gone"
LARGE = "user:volume:large"


@pytest.fixture
def volumes(tmp_path: Path) -> Any:
    """Scans (two folders of graphs), Other (one graph) and Gone (its folder missing)."""
    store = get_volume_store()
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
    return {"scans": scans, "other": other}


@pytest.fixture(scope="module")
def large_volume(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder of more folders than one filter search reads, read only; its one graph in the last.

    They sit below the levels the tree reads first, so only the search reads them all.
    """
    root = tmp_path_factory.mktemp("large")
    deep = root / "a" / "b"
    for i in range(5001):
        (deep / f"d{i:04d}").mkdir(parents=True)
    (deep / "zz").mkdir()
    (deep / "zz" / "blur.haywire").write_text("{}")
    return root


async def _open(user: User, **kwargs: Any) -> list[VolumePath]:
    picked: list[VolumePath] = []

    @ui.page("/")
    def page() -> None:
        volume_browser(title="Browse", on_pick=picked.append, **kwargs)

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
    await user.should_see(marker="path-picked-name", content="a.haywire")
    await user.should_see(marker="path-picked", content="Scans:day1")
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


@pytest.mark.parametrize(
    ("text", "listed"),
    [
        ("day2", ["day2/notes.txt", "day2/deep/blur.haywire"]),  # a folder's name in the path
        ("*.txt", ["top.txt", "day2/notes.txt"]),  # a name at any depth
        ("/*.txt", ["top.txt"]),  # only at the top of the volume
        ("*/deep/*.haywire", ["day2/deep/blur.haywire"]),
        ("DAY1/A.*", ["day1/a.haywire"]),  # any case
    ],
)
async def test_the_filter_matches_the_path_or_a_pattern(
    user: User, volumes, text: str, listed: list[str]
) -> None:
    (volumes["scans"] / "top.txt").write_text("x")
    await _open(user, start=VolumePath(SCANS, ""))
    await _tree(user)

    user.find(marker="volume-filter").type(text)

    assert _labels((await _tree(user)).props["nodes"]) == listed


async def test_the_filter_stays_and_searches_the_next_volume(user: User, volumes) -> None:
    """A name is looked for in one volume after another without typing it again."""
    (volumes["other"] / "c.haywire").write_text("{}")
    await _open(user, start=VolumePath(SCANS, ""), extensions=[".haywire"])
    await _tree(user)
    user.find(marker="volume-filter").type("b")
    assert _labels((await _tree(user)).props["nodes"]) == ["day2/deep/blur.haywire"]

    user.find(marker=f"volume-{OTHER}").click()

    assert _labels((await _tree(user)).props["nodes"]) == ["b.haywire"]


async def test_the_empty_text_names_the_search_and_the_volume(user: User, volumes) -> None:
    await _open(user, start=VolumePath(SCANS, ""), extensions=[".haywire"])
    await _tree(user)

    user.find(marker="volume-filter").type("zzz")
    tree = await _tree(user)

    assert tree.props["nodes"] == []
    assert "zzz" in tree.props["no-nodes-label"]
    assert "Scans" in tree.props["no-nodes-label"]


@pytest.mark.parametrize("text", ["", "zzz"])
async def test_a_caller_sets_the_empty_text(user: User, volumes, text: str) -> None:
    await _open(user, start=VolumePath(SCANS, ""), empty_text=lambda volume, typed: f"{volume}|{typed}")
    await _tree(user)

    if text:
        user.find(marker="volume-filter").type(text)

    assert (await _tree(user)).props["no-nodes-label"] == f"Scans|{text}"


@pytest.mark.parametrize(
    ("kwargs", "named"),
    [
        ({"extensions": [".jpg", ".png"]}, ".jpg .png"),
        ({"mode": "save", "suffix": ".haywire"}, ".haywire"),
    ],
    ids=["extensions", "save suffix"],
)
async def test_the_dialog_says_what_it_looks_for(user: User, volumes, kwargs: dict, named: str) -> None:
    await _open(user, start=VolumePath(SCANS, ""), **kwargs)

    await user.should_see(marker="volume-wanted", content=named)


async def test_a_chosen_folder_stays_selected(user: User, volumes) -> None:
    """A folder click also opens it; the folder stays marked as the one picked, a second click too."""
    folder = volumes["scans"] / "day2"
    await _open(user, mode="folder", start=VolumePath(SCANS, ""))
    tree = await _tree(user)

    tree.props["selected"] = str(folder)
    user.find(marker="volume-tree").trigger("update:selected", str(folder))
    assert tree.props["selected"] == str(folder)
    # Quasar deselects a selected node that is clicked again.
    user.find(marker="volume-tree").trigger("update:selected", None)

    assert tree.props["selected"] == str(folder)
    await user.should_see(marker="path-picked-name", content="day2")


async def test_a_search_that_stops_early_says_so(user: User, volumes, large_volume: Path) -> None:
    """A large volume (a home folder) is searched only so far, and the dialog says the list may be short.

    How far, 5,000 folders, is no document's: a characterization, with a volume one past it.
    """
    get_volume_store().add(LARGE, label="Large", description="", location=large_volume)
    await _open(user, start=VolumePath(LARGE, ""), extensions=[".haywire"])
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
