"""Persistence: a named haystack's file, written from the open graphs and read back into them.

``dump_haystack`` and ``load_haystack`` run on the session's real haystack (``conftest.py``),
holding real graphs saved under ``tmp_path``, the project folder; the test reads the file they
write, and the graphs they open. Listing, renaming and deleting haystack files take only the
project folder.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import pytest
import toml

from haybale_haystack.persistence import (
    delete_haystack,
    dump_haystack,
    list_haystacks,
    load_haystack,
    rename_haystack,
)
from haywire.core.volumes import EXAMPLES_KEY, PROJECT_KEY, get_volume_store
from tests.haystack.real_haystack import graph_file, make_runnable, saved

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).parent / "fixtures"


def _written(root: Path, name: str) -> dict[str, Any]:
    return toml.loads((root / "haystacks" / f"{name}.toml").read_text())


def _write(root: Path, name: str, data: dict[str, Any]) -> None:
    (root / "haystacks").mkdir(exist_ok=True)
    (root / "haystacks" / f"{name}.toml").write_text(toml.dumps(data))


def _open_paths(haystack: Any) -> list[Path]:
    return [entry.path for entry in haystack.all_entries()]


def _close_all(haystack: Any) -> None:
    for entry in haystack.all_entries():
        haystack.remove_entry(entry)


# ---------------------------------------------------------------------------
# Writing a haystack
# ---------------------------------------------------------------------------


def test_a_haystack_is_written_to_its_name_in_the_haystacks_folder(haystack, tmp_path):
    """The folder is made on the first save of a project."""
    saved(haystack, tmp_path / "graphs" / "test.haywire")

    target = dump_haystack(haystack, tmp_path, "myset")

    assert target == tmp_path / "haystacks" / "myset.toml"
    assert [g["path"] for g in _written(tmp_path, "myset")["graphs"]] == ["graphs/test.haywire"]


def test_an_untitled_graph_is_left_out(haystack, tmp_path):
    """It has no file to reopen."""
    haystack.create_new()

    dump_haystack(haystack, tmp_path, "empty")

    assert _written(tmp_path, "empty")["graphs"] == []


def test_a_macro_open_beside_the_haystack_is_left_out(haystack, tmp_path):
    haystack.open_macro(graph_file(tmp_path / "macros" / "Blur.hwm"))

    dump_haystack(haystack, tmp_path, "macros")

    assert _written(tmp_path, "macros")["graphs"] == []


@pytest.mark.parametrize("running", [True, False])
def test_each_graph_is_written_with_whether_it_runs(haystack, tmp_path, running):
    entry = haystack.create_new()
    make_runnable(entry)
    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "running.haywire")
    if running:
        assert haystack.start_execution(entry).ok
    try:
        dump_haystack(haystack, tmp_path, "exec")
    finally:
        haystack.stop_execution(entry)

    (graph,) = _written(tmp_path, "exec")["graphs"]
    assert graph["execute"] is running


def test_the_active_graph_is_written_inside_its_volume(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "active.haywire")

    dump_haystack(haystack, tmp_path, "withactive", active_path=entry.path)

    meta = _written(tmp_path, "withactive")["haystack"]
    assert (meta["active_volume"], meta["active_graph"]) == (PROJECT_KEY, "graphs/active.haywire")


def test_no_active_graph_writes_none(haystack, tmp_path):
    dump_haystack(haystack, tmp_path, "noactive")

    meta = _written(tmp_path, "noactive")["haystack"]
    assert "active_graph" not in meta
    assert "active_volume" not in meta


def test_a_graph_is_written_with_the_volume_that_holds_it(haystack, tmp_path):
    haystack.open_graph(graph_file(tmp_path / "graphs" / "a.haywire"))
    example = haystack.open_graph(graph_file(tmp_path / "examples" / "haybale-x" / "b.haywire"))

    dump_haystack(haystack, tmp_path, "two", active_path=example.path)

    data = _written(tmp_path, "two")
    assert [(g["volume"], g["path"]) for g in data["graphs"]] == [
        (PROJECT_KEY, "graphs/a.haywire"),
        (EXAMPLES_KEY, "haybale-x/b.haywire"),
    ]
    assert (data["haystack"]["active_volume"], data["haystack"]["active_graph"]) == (
        EXAMPLES_KEY,
        "haybale-x/b.haywire",
    )


def test_a_graph_outside_every_volume_keeps_its_absolute_path(haystack, tmp_path, tmp_path_factory):
    """It opens only on this machine, but it opens again."""
    outside = graph_file(tmp_path_factory.mktemp("loose") / "d.haywire")
    haystack.open_graph(outside)
    dump_haystack(haystack, tmp_path, "loose")

    (graph,) = _written(tmp_path, "loose")["graphs"]
    assert graph["path"] == str(outside)
    assert "volume" not in graph
    _close_all(haystack)
    load_haystack(haystack, tmp_path, "loose")
    assert _open_paths(haystack) == [outside]


def test_autorestart_is_written_with_its_graph(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "r.haywire")
    entry.run_settings.autorestart = True

    dump_haystack(haystack, tmp_path, "rs")

    # The toml library drops an empty nested table ("promoted": {}) on the round trip.
    assert _written(tmp_path, "rs")["graphs"][0]["run"] == {"values": {"autorestart": True}}


def test_a_graph_on_its_default_run_settings_has_no_run_table(haystack, tmp_path):
    saved(haystack, tmp_path / "graphs" / "d.haywire")

    dump_haystack(haystack, tmp_path, "dd")

    assert "run" not in _written(tmp_path, "dd")["graphs"][0]


# ---------------------------------------------------------------------------
# Reading a haystack
# ---------------------------------------------------------------------------


def test_a_missing_haystack_opens_nothing(haystack, tmp_path):
    assert load_haystack(haystack, tmp_path, "nonexistent") is None
    assert haystack.all_entries() == []


def test_a_haystack_opens_the_graphs_it_lists_and_names_the_active_one(haystack, tmp_path):
    first = saved(haystack, tmp_path / "graphs" / "first.haywire")
    second = saved(haystack, tmp_path / "graphs" / "act.haywire")
    dump_haystack(haystack, tmp_path, "withact", active_path=second.path)
    _close_all(haystack)

    active = load_haystack(haystack, tmp_path, "withact")

    assert _open_paths(haystack) == [first.path, second.path]
    assert active == second.path


def test_a_graph_whose_file_is_gone_is_skipped(haystack, tmp_path):
    present = graph_file(tmp_path / "graphs" / "real.haywire")
    _write(
        tmp_path,
        "ghost",
        {
            "haystack": {"name": "ghost"},
            "graphs": [
                {"path": "graphs/ghost.haywire", "execute": False},
                {"path": "graphs/real.haywire", "execute": False},
            ],
        },
    )

    assert load_haystack(haystack, tmp_path, "ghost") is None

    assert _open_paths(haystack) == [present]


def test_a_graph_listed_as_running_runs_again(haystack, tmp_path):
    entry = haystack.create_new()
    make_runnable(entry)
    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "exec.haywire")
    assert haystack.start_execution(entry).ok
    dump_haystack(haystack, tmp_path, "execset")
    _close_all(haystack)

    load_haystack(haystack, tmp_path, "execset")

    (reopened,) = haystack.all_entries()
    try:
        assert reopened.is_executing is True
    finally:
        haystack.stop_execution(reopened)


def test_a_graph_that_fails_to_start_is_skipped_and_the_rest_still_open(
    haystack, tmp_path, caplog, monkeypatch
):
    """A graph marked to run whose compile fails is reported, not fatal; the graphs after it open."""
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    bad = haystack.create_new()
    make_runnable(bad)
    haystack.save_graph(bad, save_as=tmp_path / "graphs" / "bad.haywire")
    assert haystack.start_execution(bad).ok
    ok = saved(haystack, tmp_path / "graphs" / "ok.haywire")
    dump_haystack(haystack, tmp_path, "mix")
    _close_all(haystack)
    # The probe stands for a node whose device is gone: it reports itself not ready to assemble.
    monkeypatch.setattr(ControlPayloadProbeNode, "on_assembly", lambda self: (False, "missing its device"))

    with caplog.at_level(logging.WARNING):
        load_haystack(haystack, tmp_path, "mix")

    assert _open_paths(haystack) == [bad.path, ok.path]
    assert not any(entry.is_executing for entry in haystack.all_entries())
    assert any("bad.haywire" in r.message for r in caplog.records if r.levelno == logging.WARNING)


def test_a_run_table_that_cannot_be_read_leaves_the_rest_of_the_haystack_to_open(haystack, tmp_path):
    """A run table in the flat format before promotion (a hand-edited file) is reported, not fatal."""
    first = graph_file(tmp_path / "graphs" / "flat.haywire")
    second = graph_file(tmp_path / "graphs" / "next.haywire")
    _write(
        tmp_path,
        "flat",
        {
            "haystack": {"name": "flat"},
            "graphs": [
                {"path": "graphs/flat.haywire", "execute": False, "run": {"autorestart": True}},
                {"path": "graphs/next.haywire", "execute": False},
            ],
        },
    )

    load_haystack(haystack, tmp_path, "flat")

    assert _open_paths(haystack) == [first, second]


def test_autorestart_is_read_back_onto_its_graph(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire")
    entry.run_settings.autorestart = True
    dump_haystack(haystack, tmp_path, "ld")
    _close_all(haystack)

    load_haystack(haystack, tmp_path, "ld")

    (reopened,) = haystack.all_entries()
    assert reopened.run_settings.autorestart is True


def test_a_run_setting_this_version_does_not_know_is_ignored(haystack, tmp_path):
    """A haystack saved by a newer studio still opens, with the settings this one knows."""
    graph_file(tmp_path / "graphs" / "g3.haywire")
    run = {"values": {"autorestart": True, "future_flag": "x"}}
    _write(
        tmp_path,
        "newer",
        {
            "haystack": {"name": "newer"},
            "graphs": [{"path": "graphs/g3.haywire", "execute": False, "run": run}],
        },
    )

    load_haystack(haystack, tmp_path, "newer")

    (reopened,) = haystack.all_entries()
    assert reopened.run_settings.autorestart is True


def test_a_haystack_written_before_run_settings_opens_with_the_defaults(haystack, tmp_path):
    graph_file(tmp_path / "graphs" / "g2.haywire")
    _write(
        tmp_path,
        "old",
        {"haystack": {"name": "old"}, "graphs": [{"path": "graphs/g2.haywire", "execute": False}]},
    )

    load_haystack(haystack, tmp_path, "old")

    (reopened,) = haystack.all_entries()
    assert reopened.run_settings.autorestart is False


def test_a_haystack_written_before_volumes_opens_its_graphs_and_active_graph(haystack, tmp_path):
    """Old haystacks hold project-relative paths with no volume (#507): they load unchanged."""
    (tmp_path / "haystacks").mkdir()
    shutil.copy(FIXTURES / "before_volumes.toml", tmp_path / "haystacks" / "before_volumes.toml")
    webcam = graph_file(tmp_path / "graphs" / "webcam.haywire")
    loop = graph_file(tmp_path / "graphs" / "sub" / "loop.haywire")

    active = load_haystack(haystack, tmp_path, "before_volumes")

    assert _open_paths(haystack) == [webcam, loop]
    assert active == loop
    assert haystack.get_by_path(loop).run_settings.autorestart is True


def test_a_graph_in_a_user_volume_opens_again_after_a_save(haystack, tmp_path, tmp_path_factory):
    shared = tmp_path_factory.mktemp("shared")
    get_volume_store().add("user:volume:shared", label="Shared", description="", location=shared)
    graph = haystack.open_graph(graph_file(shared / "set" / "c.haywire"))
    dump_haystack(haystack, tmp_path, "shared", active_path=graph.path)
    _close_all(haystack)

    active = load_haystack(haystack, tmp_path, "shared")

    assert _open_paths(haystack) == [graph.path]
    assert active == graph.path


def test_a_graph_whose_volume_is_not_here_is_skipped(haystack, tmp_path):
    present = graph_file(tmp_path / "graphs" / "e.haywire")
    _write(
        tmp_path,
        "gone",
        {
            "haystack": {"name": "gone", "active_volume": "user:volume:gone", "active_graph": "f.haywire"},
            "graphs": [
                {"volume": "user:volume:gone", "path": "f.haywire", "execute": False},
                {"volume": PROJECT_KEY, "path": "graphs/e.haywire", "execute": False},
            ],
        },
    )

    active = load_haystack(haystack, tmp_path, "gone")

    assert _open_paths(haystack) == [present]
    assert active is None


# ---------------------------------------------------------------------------
# Listing, deleting and renaming haystack files
# ---------------------------------------------------------------------------


def test_the_haystacks_listed_are_the_toml_files_of_the_folder(tmp_path):
    (tmp_path / "haystacks").mkdir()
    for name in ("alpha.toml", "beta.toml", "ignore.txt"):
        (tmp_path / "haystacks" / name).write_text("")

    assert list_haystacks(workspace_root=tmp_path) == ["alpha", "beta"]


def test_a_project_without_a_haystacks_folder_lists_none(tmp_path):
    assert list_haystacks(workspace_root=tmp_path) == []


def test_deleting_a_haystack_removes_its_file(tmp_path):
    _write(tmp_path, "todel", {})

    assert delete_haystack(workspace_root=tmp_path, name="todel") is True
    assert not (tmp_path / "haystacks" / "todel.toml").exists()


def test_deleting_a_missing_haystack_reports_it(tmp_path):
    assert delete_haystack(workspace_root=tmp_path, name="nope") is False


def test_renaming_a_haystack_moves_its_file_and_the_name_inside(tmp_path):
    _write(tmp_path, "old", {"haystack": {"name": "old"}, "graphs": []})

    assert rename_haystack(workspace_root=tmp_path, old_name="old", new_name="renamed") is True

    assert not (tmp_path / "haystacks" / "old.toml").exists()
    assert _written(tmp_path, "renamed")["haystack"]["name"] == "renamed"


def test_renaming_a_missing_haystack_is_refused(tmp_path):
    assert rename_haystack(workspace_root=tmp_path, old_name="ghost", new_name="x") is False


def test_renaming_onto_another_haystack_is_refused(tmp_path):
    _write(tmp_path, "a", {"haystack": {"name": "a"}})
    _write(tmp_path, "b", {"haystack": {"name": "b"}})

    assert rename_haystack(workspace_root=tmp_path, old_name="a", new_name="b") is False

    assert _written(tmp_path, "a")["haystack"]["name"] == "a"
    assert _written(tmp_path, "b")["haystack"]["name"] == "b"
