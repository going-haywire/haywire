"""Persistence — free functions for per-haystack TOML I/O."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def tmp_workspace(tmp_path):
    """Create a temporary workspace with haystacks/ and graphs/ subdirectories."""
    (tmp_path / "haystacks").mkdir()
    (tmp_path / "graphs").mkdir()
    return tmp_path


# ---------------------------------------------------------------------------
# dump_haystack
# ---------------------------------------------------------------------------


def test_dump_haystack_writes_toml_at_expected_path(tmp_workspace):
    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import dump_haystack

    g = MagicMock()
    p = tmp_workspace / "graphs" / "test.haywire"
    p.write_text("dummy")
    entry = GraphEntry(graph=g, editor=MagicMock(), path=p, unsaved=False)

    state = MagicMock()
    state.all_entries.return_value = [entry]

    dump_haystack(state, workspace_root=tmp_workspace, name="myset")

    expected = tmp_workspace / "haystacks" / "myset.toml"
    assert expected.exists()
    content = expected.read_text()
    assert "test.haywire" in content


def test_dump_skips_unsaved_entries(tmp_workspace):
    """Entries with path=None (untitled) are excluded from the TOML."""
    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import dump_haystack

    entry_unsaved = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=None, unsaved=True)

    state = MagicMock()
    state.all_entries.return_value = [entry_unsaved]

    dump_haystack(state, workspace_root=tmp_workspace, name="empty")

    import toml

    data = toml.loads((tmp_workspace / "haystacks" / "empty.toml").read_text())
    assert data["graphs"] == []


def test_dump_stores_paths_relative_to_workspace(tmp_workspace):
    """Graph paths in TOML are relative to workspace_root, not absolute."""
    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import dump_haystack

    p = tmp_workspace / "graphs" / "sub.haywire"
    p.write_text("")
    entry = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=p, unsaved=False)

    state = MagicMock()
    state.all_entries.return_value = [entry]

    dump_haystack(state, workspace_root=tmp_workspace, name="relpaths")

    import toml

    data = toml.loads((tmp_workspace / "haystacks" / "relpaths.toml").read_text())
    # Must be relative, not absolute
    assert not Path(data["graphs"][0]["path"]).is_absolute()
    assert data["graphs"][0]["path"] == "graphs/sub.haywire"


# ---------------------------------------------------------------------------
# load_haystack
# ---------------------------------------------------------------------------


def test_load_haystack_skips_missing_graphs(tmp_workspace):
    """Graphs listed in the TOML that no longer exist on disk are skipped."""
    import toml

    from haybale_haystack.persistence import load_haystack

    toml_data = {
        "haystack": {"name": "ghost"},
        "graphs": [{"path": "graphs/ghost.haywire", "execute": False}],
    }
    (tmp_workspace / "haystacks" / "ghost.toml").write_text(toml.dumps(toml_data))

    state = MagicMock()
    result = load_haystack(state, workspace_root=tmp_workspace, name="ghost")
    # open_graph should NOT be called for the missing file
    state.open_graph.assert_not_called()
    assert result is None


def test_load_haystack_starts_execution_when_flag_set(tmp_workspace):
    """Graphs with execute=true have start_execution() called on their entry."""
    import toml

    from haybale_haystack.persistence import load_haystack

    p = tmp_workspace / "graphs" / "exec.haywire"
    p.write_text("")

    toml_data = {
        "haystack": {"name": "execset"},
        "graphs": [{"path": "graphs/exec.haywire", "execute": True}],
    }
    (tmp_workspace / "haystacks" / "execset.toml").write_text(toml.dumps(toml_data))

    state = MagicMock()
    entry_mock = MagicMock()
    state.open_graph.return_value = entry_mock

    load_haystack(state, workspace_root=tmp_workspace, name="execset")
    entry_mock.start_execution.assert_called_once()


# ---------------------------------------------------------------------------
# list_haystacks
# ---------------------------------------------------------------------------


def test_list_haystacks_returns_names(tmp_workspace):
    from haybale_haystack.persistence import list_haystacks

    (tmp_workspace / "haystacks" / "alpha.toml").write_text("")
    (tmp_workspace / "haystacks" / "beta.toml").write_text("")
    (tmp_workspace / "haystacks" / "ignore.txt").write_text("")  # non-toml ignored

    names = list_haystacks(workspace_root=tmp_workspace)
    assert set(names) == {"alpha", "beta"}


# ---------------------------------------------------------------------------
# delete_haystack
# ---------------------------------------------------------------------------


def test_delete_haystack_removes_file(tmp_workspace):
    from haybale_haystack.persistence import delete_haystack

    (tmp_workspace / "haystacks" / "todel.toml").write_text("")
    assert delete_haystack(workspace_root=tmp_workspace, name="todel") is True
    assert not (tmp_workspace / "haystacks" / "todel.toml").exists()


# ---------------------------------------------------------------------------
# rename_haystack
# ---------------------------------------------------------------------------


def test_rename_haystack_updates_name_in_toml(tmp_workspace):
    """The name field inside the TOML is updated to the new name."""
    import toml

    from haybale_haystack.persistence import rename_haystack

    toml_data = {"haystack": {"name": "old"}, "graphs": []}
    (tmp_workspace / "haystacks" / "old.toml").write_text(toml.dumps(toml_data))

    rename_haystack(workspace_root=tmp_workspace, old_name="old", new_name="renamed")

    data = toml.loads((tmp_workspace / "haystacks" / "renamed.toml").read_text())
    assert data["haystack"]["name"] == "renamed"


def test_rename_haystack_returns_false_when_dst_exists(tmp_workspace):
    from haybale_haystack.persistence import rename_haystack

    (tmp_workspace / "haystacks" / "a.toml").write_text("")
    (tmp_workspace / "haystacks" / "b.toml").write_text("")

    assert rename_haystack(workspace_root=tmp_workspace, old_name="a", new_name="b") is False


# ---------------------------------------------------------------------------
# run_settings persistence
# ---------------------------------------------------------------------------


def test_dump_writes_run_table_when_autorestart_set(tmp_workspace):
    import toml

    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import dump_haystack

    p = tmp_workspace / "graphs" / "r.haywire"
    p.write_text("")
    entry = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=p, unsaved=False)
    entry.run_settings.autorestart = True

    state = MagicMock()
    state.all_entries.return_value = [entry]

    dump_haystack(state, workspace_root=tmp_workspace, name="rs")

    data = toml.loads((tmp_workspace / "haystacks" / "rs.toml").read_text())
    # The toml library drops an empty nested table ("promoted": {}) on round-trip.
    assert data["graphs"][0]["run"] == {"values": {"autorestart": True}}


def test_load_restores_autorestart_onto_entry(tmp_workspace):
    """load_haystack applies the [graphs.run] table to entry.run_settings."""
    import toml

    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import load_haystack

    gpath = tmp_workspace / "graphs" / "g.haywire"
    gpath.write_text("")
    toml_doc = {
        "haystack": {"name": "ld"},
        "graphs": [
            {
                "path": "graphs/g.haywire",
                "execute": False,
                "run": {"values": {"autorestart": True}, "promoted": {}},
            }
        ],
    }
    (tmp_workspace / "haystacks" / "ld.toml").write_text(toml.dumps(toml_doc))

    opened = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=gpath, unsaved=False)

    state = MagicMock()
    state.open_graph.return_value = opened

    load_haystack(state, workspace_root=tmp_workspace, name="ld")

    assert opened.run_settings.autorestart is True


def test_load_tolerates_missing_run_table(tmp_workspace):
    """Old haystacks without [graphs.run] load with defaults, no error."""
    import toml

    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import load_haystack

    gpath = tmp_workspace / "graphs" / "g2.haywire"
    gpath.write_text("")
    toml_doc = {
        "haystack": {"name": "old"},
        "graphs": [{"path": "graphs/g2.haywire", "execute": False}],
    }
    (tmp_workspace / "haystacks" / "old.toml").write_text(toml.dumps(toml_doc))

    opened = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=gpath, unsaved=False)
    state = MagicMock()
    state.open_graph.return_value = opened

    load_haystack(state, workspace_root=tmp_workspace, name="old")

    assert opened.run_settings.autorestart is False


def test_load_skips_graph_whose_autostart_fails(tmp_workspace, caplog):
    """A graph marked execute=true that fails to compile is skipped, not fatal,
    and loading continues for the rest.
    """
    import logging

    import toml

    from haybale_haystack.graph_entry import GraphEntry
    from haybale_haystack.persistence import load_haystack
    from haywire.core.execution.compile_result import CompileResult

    g1 = tmp_workspace / "graphs" / "ok.haywire"
    g1.write_text("")
    g2 = tmp_workspace / "graphs" / "bad.haywire"
    g2.write_text("")
    toml_doc = {
        "haystack": {"name": "mix"},
        "graphs": [
            {"path": "graphs/bad.haywire", "execute": True},
            {"path": "graphs/ok.haywire", "execute": False},
        ],
    }
    (tmp_workspace / "haystacks" / "mix.toml").write_text(toml.dumps(toml_doc))

    bad_entry = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=g2, unsaved=False)
    bad_entry.start_execution = MagicMock(  # type: ignore[method-assign]
        return_value=CompileResult(ok=False, error="broken graph")
    )
    ok_entry = GraphEntry(graph=MagicMock(), editor=MagicMock(), path=g1, unsaved=False)

    state = MagicMock()
    # open_graph is called once per listed graph, in file order
    state.open_graph.side_effect = [bad_entry, ok_entry]

    with caplog.at_level(logging.WARNING):
        load_haystack(state, workspace_root=tmp_workspace, name="mix")

    # both graphs were opened; the bad one's failed autostart did not raise
    assert state.open_graph.call_count == 2
    assert any("broken graph" in r.message or "bad.haywire" in r.message for r in caplog.records)
