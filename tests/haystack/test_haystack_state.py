"""HaystackState: the open graphs of a project, and the haystack file that lists them.

Every test runs on the session's real haystack (``conftest.py``'s ``haystack``): its graphs are
real graphs, written to and read from real files under ``tmp_path``, and what it announces is
what a session receives (``heard``). Edits are made through the graph's editor, as the canvas
makes them, so the haystack sees each one through the graph's own validation.

A test that needs edits batched into one validation pass runs under ``studio_user``, whose
event loop debounces validation as the studio's does; elsewhere each mark validates at once.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import toml

from haywire.core.graph.types import ChangeReason
from tests.haystack.real_haystack import ADD, Heard, graph_file, make_runnable, saved

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _graphs(studio: Any) -> Any:
    """The session's graph registry (``GraphAppState``), through which the graph editor finds a graph."""
    from haybale_graph_editor.states.graph_app_state import GraphAppState

    return studio.session.context.app_data[GraphAppState]


def _last_haystack_name() -> str:
    from haybale_haystack.settings.haystack_settings import HaystackSettings

    return HaystackSettings().last_haystack_name


# ---------------------------------------------------------------------------
# The open graphs
# ---------------------------------------------------------------------------


def test_a_new_studio_holds_no_graph_and_nothing_to_save(haystack):
    assert haystack.all_entries() == []
    assert haystack.has_unsaved() is False
    assert haystack.is_haystack_dirty is False


def test_each_new_graph_is_untitled_and_takes_the_next_number(haystack):
    first = haystack.create_new()
    second = haystack.create_new()

    number = int(first.display_name.removeprefix("Untitled "))
    assert second.display_name == f"Untitled {number + 1}"
    assert first.path is None
    assert haystack.all_entries() == [first, second]
    assert haystack.get_by_id(first.binding_id) is first
    assert haystack.get_by_id(second.binding_id) is second


def test_a_new_graph_is_announced_to_every_session(studio, haystack, heard):
    """Every way a graph is added announces it here, so no caller has to (a peer window lists it too)."""
    other = Heard.listening(studio.new_session())

    haystack.create_new()

    assert heard.kinds() == ["GraphDataMutated"]
    assert other.kinds() == ["GraphDataMutated"]


def test_a_new_graph_is_one_the_graph_editor_can_find(studio, haystack):
    entry = haystack.create_new()

    assert _graphs(studio).get(entry.binding_id) is entry


def test_an_unknown_id_finds_no_graph(haystack):
    haystack.create_new()

    assert haystack.get_by_id("nonexistent") is None


def test_opening_a_file_loads_its_nodes_with_nothing_to_save(studio, haystack, tmp_path):
    path = graph_file(tmp_path / "graphs" / "g.haywire", [ADD, ADD])

    entry = haystack.open_graph(path)

    assert entry.path == path
    assert len(entry.graph.node_wrappers) == 2
    assert entry.unsaved is False
    assert haystack.get_by_path(path) is entry
    assert _graphs(studio).get(entry.binding_id) is entry


async def test_a_file_opened_while_the_studio_runs_starts_with_nothing_to_save(
    studio_user, haystack, tmp_path
):
    """The load's validation is flushed before the haystack listens, or loading would mark the graph unsaved.

    Under the studio's event loop that validation waits for its debounce; flushing it here
    would reach the haystack if the open had left it queued.
    """
    path = graph_file(tmp_path / "graphs" / "g.haywire", [ADD, ADD])

    entry = haystack.open_graph(path)
    entry.graph.force_validation()

    assert entry.unsaved is False


def test_opening_an_open_file_again_keeps_its_edits(haystack, tmp_path):
    """Two windows share one entry: a second open must not reload the file over the first's edits."""
    path = graph_file(tmp_path / "graphs" / "g.haywire", [ADD])
    entry = haystack.open_graph(path)
    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))

    again = haystack.open_graph(path)

    assert again is entry
    assert len(again.graph.node_wrappers) == 2
    assert haystack.all_entries() == [entry]


def test_closing_a_graph_takes_it_out_and_leaves_its_file(studio, haystack, tmp_path):
    entry = haystack.open_graph(graph_file(tmp_path / "graphs" / "g.haywire"))
    binding_id = entry.binding_id

    assert haystack.remove_entry(entry) is True

    assert haystack.get_by_id(binding_id) is None
    assert _graphs(studio).get(binding_id) is None
    assert entry.path is not None
    assert entry.path.exists()


def test_closing_a_graph_twice_reports_the_second_as_unknown(haystack):
    entry = haystack.create_new()
    haystack.remove_entry(entry)

    assert haystack.remove_entry(entry) is False


def test_closing_a_graph_releases_the_nodes_its_undo_history_deleted(haystack):
    """The history holds the nodes deleted from the graph; the graph's own cleanup never sees them.

    The deleted node takes an edge with it, which the history releases too; an edge wrapper has no
    public mark of that, so only the node's is asserted.
    """
    entry = haystack.create_new()
    deleted = entry.editor.create_wrapper(ADD, position=(0.0, 0.0))
    kept = entry.editor.create_wrapper(ADD, position=(300.0, 0.0))
    assert deleted is not None
    assert kept is not None
    assert entry.editor.create_edge(deleted.node_id, "result", kept.node_id, "value_a")
    assert entry.editor.remove_elements([deleted.node_id], [])

    haystack.remove_entry(entry)

    assert deleted.is_cleaned_up is True


def test_closing_a_running_graph_stops_it(haystack):
    entry = haystack.create_new()
    make_runnable(entry)
    assert haystack.start_execution(entry).ok

    haystack.remove_entry(entry)

    assert entry.is_executing is False


# ---------------------------------------------------------------------------
# Saving a graph
# ---------------------------------------------------------------------------


def test_an_untitled_graph_counts_as_unsaved(haystack):
    entry = haystack.create_new()

    assert haystack.has_unsaved() is True
    assert haystack.unsaved_entries() == [entry]


def test_a_saved_graph_with_no_edits_has_nothing_to_save(haystack, tmp_path):
    saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])

    assert haystack.has_unsaved() is False
    assert haystack.unsaved_entries() == []


async def test_a_save_right_after_an_edit_leaves_the_graph_saved(studio_user, haystack, tmp_path):
    """An edit's validation still queued at the save, run after it, marked the saved graph unsaved (#418)."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))
    assert entry.unsaved is False, "the edit's validation waits for its debounce"

    assert haystack.save_graph(entry)
    entry.graph.force_validation()  # what the debounce runs a moment later

    assert entry.unsaved is False


def test_an_untitled_graph_is_not_saved_without_a_path(haystack):
    entry = haystack.create_new()

    assert haystack.save_graph(entry) is False
    assert entry.path is None


def test_a_failed_save_as_leaves_the_untitled_graph_as_it_was(haystack, tmp_path):
    """Nothing was written, so the row must not show the new name nor the graph a new stamp (#571)."""
    entry = haystack.create_new()
    untitled = entry.display_name
    stamp = entry.graph.modified_at
    target = tmp_path / "graphs" / "renamed.haywire"
    target.mkdir(parents=True)  # a folder where the file should go: the write cannot replace it

    assert haystack.save_graph(entry, save_as=target) is False

    assert entry.path is None
    assert entry.display_name == untitled
    assert entry.graph.modified_at == stamp


def test_save_as_writes_the_graph_and_files_it_under_its_path(studio, haystack, tmp_path):
    entry = haystack.create_new()
    entry.editor.create_wrapper(ADD, position=(0.0, 0.0))
    untitled_id = entry.binding_id
    target = tmp_path / "graphs" / "renamed.haywire"

    assert haystack.save_graph(entry, save_as=target) is True

    assert entry.path == target
    assert entry.unsaved is False
    assert haystack.get_by_id(untitled_id) is None
    assert haystack.get_by_path(target) is entry
    assert _graphs(studio).get(untitled_id) is None
    assert _graphs(studio).get(entry.binding_id) is entry
    haystack.remove_entry(entry)
    assert len(haystack.open_graph(target).graph.node_wrappers) == 1


def test_a_save_is_announced_as_a_save(haystack, heard, tmp_path):
    """Panels that show a file's age follow ``GraphSaved`` alone, not every edit.

    Nothing depends on which of the two signals comes first, so the test does not say.
    """
    entry = haystack.create_new()
    heard.clear()

    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "g.haywire")

    assert sorted(heard.kinds()) == ["GraphDataMutated", "GraphSaved"]


# ---------------------------------------------------------------------------
# Renaming a graph
# ---------------------------------------------------------------------------


def test_a_rename_keeps_the_edits_unsaved_and_the_file_holds_the_last_save(haystack, tmp_path):
    """A rename writes nothing: marking the graph saved let a close drop its edits unwarned (#570)."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))
    assert entry.unsaved is True

    assert haystack.rename_graph(entry, "renamed") is True

    renamed = tmp_path / "graphs" / "renamed.haywire"
    assert entry.path == renamed
    assert entry.unsaved is True
    assert haystack.unsaved_entries() == [entry]
    assert len(entry.graph.node_wrappers) == 2
    haystack.remove_entry(entry)
    assert len(haystack.open_graph(renamed).graph.node_wrappers) == 1


def test_a_rename_of_a_saved_graph_leaves_nothing_to_save(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])

    assert haystack.rename_graph(entry, "renamed") is True

    assert entry.path == tmp_path / "graphs" / "renamed.haywire"
    assert entry.unsaved is False
    assert haystack.has_unsaved() is False


# ---------------------------------------------------------------------------
# What an edit marks and announces
# ---------------------------------------------------------------------------


def test_an_edit_marks_the_graph_unsaved_and_is_announced(haystack, heard, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    heard.clear()

    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))

    assert entry.unsaved is True
    assert heard.kinds() == ["GraphDataMutated"]


def _wired(entry: Any) -> str:
    """Wire the graph's first ADD into its second; return the edge's id."""
    first, second = list(entry.graph.node_wrappers)
    assert entry.editor.create_edge(first, "result", second, "value_a")
    (edge_id,) = entry.graph.edge_wrappers
    return edge_id


@pytest.mark.parametrize("what", ["node", "edge"])
def test_a_repaint_leaves_the_graph_saved_and_announces_nothing(haystack, heard, tmp_path, what):
    """A repaint saves nothing: announcing it as data rebuilt the properties editor mid-keystroke.

    Regression: editing a node's colour marked it for redraw, and the broadcast destroyed the
    colour input being typed into, and marked the graph unsaved for a change no save records.
    """
    entry = haystack.create_new()
    entry.editor.create_wrapper(ADD, position=(0.0, 0.0))
    entry.editor.create_wrapper(ADD, position=(300.0, 0.0))
    edge_id = _wired(entry)
    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "g.haywire")
    heard.clear()

    if what == "node":
        entry.graph.request_node_redraw(next(iter(entry.graph.node_wrappers)))
    else:
        entry.graph.request_edge_redraw(edge_id)

    assert entry.unsaved is False
    assert heard.kinds() == []


def test_a_move_marks_the_graph_unsaved(haystack, heard, tmp_path):
    """A move repaints too, but the position is saved: ignoring it would drop a drag from the next save."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    heard.clear()

    entry.editor.move_nodes_to({next(iter(entry.graph.node_wrappers)): {"x": 120.0, "y": 80.0}})

    assert entry.unsaved is True
    assert heard.kinds() == ["GraphDataMutated"]


def test_a_move_of_a_graph_already_unsaved_is_still_announced(haystack, heard):
    """Peers redraw the moved card from the announcement, whether or not the graph was saved."""
    entry = haystack.create_new()
    entry.editor.create_wrapper(ADD, position=(0.0, 0.0))
    assert entry.unsaved is True
    heard.clear()

    entry.editor.move_nodes_to({next(iter(entry.graph.node_wrappers)): {"x": 120.0, "y": 80.0}})

    assert heard.kinds() == ["GraphDataMutated"]


async def test_a_repaint_in_the_same_pass_as_an_edit_does_not_hide_it(
    studio_user, haystack, heard, tmp_path
):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    heard.clear()

    entry.graph.request_node_redraw(next(iter(entry.graph.node_wrappers)))
    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))
    entry.graph.force_validation()

    assert entry.unsaved is True
    assert heard.kinds() == ["GraphDataMutated"]


def _set_a(entry: Any, value: float, run: object) -> None:
    """Write the first node's ``value_a`` as one tick of a widget's run of writes (``run`` its token)."""
    assert entry.editor.set_property(
        next(iter(entry.graph.node_wrappers)), "value_a", value, merge_owner=run
    )


def test_a_value_edit_announces_only_that_the_graph_is_unsaved(haystack, heard, tmp_path):
    """The panel being typed into rebuilds on ``GraphDataMutated``, so a value edit must not send it."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    heard.clear()

    _set_a(entry, 2.0, object())

    assert entry.unsaved is True
    assert heard.kinds() == ["GraphUnsavedChanged"]


def test_a_structural_edit_after_a_value_edit_is_announced_as_data(haystack, heard, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    _set_a(entry, 2.0, object())
    heard.clear()

    entry.editor.create_wrapper(ADD, position=(400.0, 0.0))

    assert heard.kinds() == ["GraphDataMutated"]


def test_a_drag_amending_one_step_is_announced_once(haystack, heard, tmp_path):
    """A slider drag amends one undo step: Undo stays as it was, so no tick after the first is news."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    drag = object()
    heard.clear()

    for value in (1.0, 2.0, 3.0):
        _set_a(entry, value, drag)

    assert heard.kinds() == ["GraphUnsavedChanged"]


def test_a_value_edit_after_an_undo_is_announced(haystack, heard, tmp_path):
    """Undo then a new step turns Redo off and Undo on: the header's buttons must hear it."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    _set_a(entry, 2.0, object())
    assert entry.editor.undo()
    heard.clear()

    _set_a(entry, 3.0, object())

    assert entry.editor.can_redo() is False
    assert heard.kinds() == ["GraphUnsavedChanged"]


async def test_an_undo_that_changed_nothing_still_counts_for_the_next_announcement(
    studio_user, haystack, heard, tmp_path
):
    """Set, set back, Undo, set: the undone step restores the value already in place.

    No validation runs between the Undo and the next write, and Undo and Redo read as they did
    before it; only the history's undo count tells the haystack the header has to hear it.
    """
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    entry.editor.history_manager.clear()
    run = object()
    _set_a(entry, 2.0, run)
    _set_a(entry, 0.0, run)  # amends the step back to the value it started from
    entry.graph.force_validation()
    heard.clear()

    assert entry.editor.undo()
    _set_a(entry, 2.0, object())
    entry.graph.force_validation()

    assert heard.kinds() == ["GraphUnsavedChanged"]


async def test_a_value_edit_in_the_same_pass_as_a_repaint_is_a_value_edit(
    studio_user, haystack, heard, tmp_path
):
    """The repaint is ignored, so the pass is still only a value edit: nothing new to announce."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    drag = object()
    _set_a(entry, 2.0, drag)
    entry.graph.force_validation()
    heard.clear()

    _set_a(entry, 3.0, drag)
    entry.graph.request_node_redraw(next(iter(entry.graph.node_wrappers)))
    entry.graph.force_validation()

    assert heard.kinds() == []


class TestIsVisualOnly:
    """The predicate behind the unsaved and announcement decision.

    Membership is a judgement about what a save records, not about repainting, so it is
    pinned here rather than left to the reader of the reason list.
    """

    @pytest.mark.parametrize(
        "reason", [ChangeReason.NODE_REDRAW_REQUESTED, ChangeReason.EDGE_REDRAW_REQUESTED]
    )
    def test_repaints_are_visual_only(self, reason):
        assert reason.is_visual_only()

    @pytest.mark.parametrize(
        "reason",
        [
            ChangeReason.NODE_MOVED,  # position IS persisted
            ChangeReason.NODE_ADDED,
            ChangeReason.NODE_REMOVED,
            ChangeReason.NODE_HOT_RELOADED,
            ChangeReason.NODE_VALIDATION_REQUESTED,
            ChangeReason.EDGE_ADDED,
            ChangeReason.EDGE_REMOVED,
        ],
    )
    def test_data_changes_are_not_visual_only(self, reason):
        assert not reason.is_visual_only()


# ---------------------------------------------------------------------------
# Running a graph
# ---------------------------------------------------------------------------


def test_a_graph_started_through_the_haystack_runs(haystack):
    entry = haystack.create_new()
    make_runnable(entry)

    result = haystack.start_execution(entry)
    try:
        assert result.ok
        assert entry.is_executing is True
    finally:
        haystack.stop_execution(entry)

    assert entry.is_executing is False


# ---------------------------------------------------------------------------
# The haystack file
# ---------------------------------------------------------------------------


def test_saving_the_haystack_writes_its_graphs_and_remembers_its_name(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire")

    written = haystack.save_haystack("session1", active_path=entry.path)

    assert written == tmp_path / "haystacks" / "session1.toml"
    data = toml.loads(written.read_text())
    assert [g["path"] for g in data["graphs"]] == ["graphs/g.haywire"]
    assert data["haystack"]["active_graph"] == "graphs/g.haywire"
    assert _last_haystack_name() == "session1"


def test_loading_a_haystack_opens_its_graphs_and_remembers_its_name(haystack, tmp_path):
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    haystack.save_haystack("session1", active_path=entry.path)
    haystack.save_haystack("other")
    haystack.remove_entry(entry)

    active = haystack.load_haystack("session1")

    assert active == tmp_path / "graphs" / "g.haywire"
    (reopened,) = haystack.all_entries()
    assert reopened.path == active
    assert len(reopened.graph.node_wrappers) == 1
    assert _last_haystack_name() == "session1"


def test_a_missing_haystack_opens_nothing_and_is_not_remembered(haystack, tmp_path):
    """The name is what the next startup reopens: a missing file must not replace the last good one."""
    saved(haystack, tmp_path / "graphs" / "g.haywire")
    haystack.save_haystack("previous")

    assert haystack.load_haystack("nonexistent") is None

    assert _last_haystack_name() == "previous"


def test_renaming_the_open_haystack_is_followed_and_announced(studio, haystack, tmp_path):
    """The next startup reopens the haystack by the name it was given last; a peer window shows it."""
    saved(haystack, tmp_path / "graphs" / "g.haywire")
    haystack.save_haystack("old")
    peer = Heard.listening(studio.new_session())

    assert haystack.rename_haystack("old", "new") is True

    assert haystack.list_haystacks() == ["new"]
    assert _last_haystack_name() == "new"
    assert peer.kinds() == ["GraphDataMutated"]


def test_renaming_another_haystack_leaves_the_open_one_remembered(haystack):
    haystack.save_haystack("other")
    haystack.save_haystack("open")

    assert haystack.rename_haystack("other", "renamed") is True

    assert _last_haystack_name() == "open"


def test_a_rename_onto_an_existing_haystack_changes_and_announces_nothing(haystack, heard):
    haystack.save_haystack("other")
    haystack.save_haystack("open")
    heard.clear()

    assert haystack.rename_haystack("open", "other") is False

    assert _last_haystack_name() == "open"
    assert heard.kinds() == []


def test_a_project_that_never_saved_a_haystack_remembers_none(studio, haystack):
    """So its Haystack editor names none, and a new studio looks for none to reopen."""
    assert haystack.save_haystack("saved")
    assert _last_haystack_name() == "saved"

    studio.library_service.get_settings_registry().reset_global("haystack.last_haystack_name")

    assert _last_haystack_name() == ""


def test_a_new_studio_reopens_the_last_haystack(library_system, haystack, tmp_path):
    """Startup rehydrates from the haystack saved last, with nothing left to save in it."""
    from haybale_haystack.states.haystack_state import HaystackState
    from tests.graph_editor.real_editor import studio_session

    saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    haystack.save_haystack("session1")

    restart = studio_session(library_system, tmp_path)
    studio = next(restart)
    try:
        reopened = studio.session.context.app_data[HaystackState]
        (entry,) = reopened.all_entries()
        assert entry.path == tmp_path / "graphs" / "g.haywire"
        assert reopened.is_haystack_dirty is False
    finally:
        next(restart, None)


# ---------------------------------------------------------------------------
# The haystack's dirty mark: the open set differs from its file
# ---------------------------------------------------------------------------


@pytest.fixture
def clean(haystack, tmp_path) -> Any:
    """A haystack holding one saved, runnable graph, just written to its file: nothing differs."""
    entry = haystack.create_new()
    make_runnable(entry)
    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "g.haywire")
    haystack.save_haystack("h")
    assert haystack.is_haystack_dirty is False
    yield entry
    haystack.stop_execution(entry)


def _stop_a_saved_run(haystack: Any, entry: Any, _tmp: Path) -> None:
    """Start ``entry`` and save the set with it running, then stop it."""
    assert haystack.start_execution(entry).ok
    haystack.save_haystack("h")
    haystack.stop_execution(entry)


_CHANGES_THE_SET: dict[str, Callable[[Any, Any, Path], object]] = {
    "a new graph": lambda haystack, entry, tmp: haystack.create_new(),
    "a graph opened": lambda haystack, entry, tmp: haystack.open_graph(
        graph_file(tmp / "graphs" / "b.haywire")
    ),
    "a graph closed": lambda haystack, entry, tmp: haystack.remove_entry(entry),
    "a graph renamed": lambda haystack, entry, tmp: haystack.rename_graph(entry, "renamed"),
    "a graph saved elsewhere": lambda haystack, entry, tmp: haystack.save_graph(
        entry, save_as=tmp / "graphs" / "moved.haywire"
    ),
    "a graph started": lambda haystack, entry, tmp: haystack.start_execution(entry),
    "a graph stopped": _stop_a_saved_run,
}


@pytest.mark.parametrize("change", list(_CHANGES_THE_SET))
def test_a_change_to_the_set_marks_the_haystack_dirty(haystack, clean, tmp_path, change):
    """The file lists each graph's path and whether it runs: each of these changes what it would say."""
    _CHANGES_THE_SET[change](haystack, clean, tmp_path)

    assert haystack.is_haystack_dirty is True


def test_a_save_in_place_leaves_the_haystack_clean(haystack, clean):
    """The file lists paths, not contents: saving a graph where it is changes nothing it says."""
    clean.editor.create_wrapper(ADD, position=(600.0, 0.0))

    assert haystack.save_graph(clean) is True

    assert haystack.is_haystack_dirty is False


def test_a_macro_opened_and_closed_beside_the_haystack_leaves_it_clean(haystack, clean, tmp_path):
    """A macro document is open beside the set, not in it: no haystack file lists it."""
    macro = haystack.open_macro(graph_file(tmp_path / "macros" / "Blur.hwm", [ADD]))
    assert haystack.is_haystack_dirty is False

    haystack.remove_entry(macro)

    assert haystack.is_haystack_dirty is False


def test_a_refused_start_leaves_the_haystack_clean(haystack, clean, tmp_path):
    """Nothing started, so whether each graph runs is still what the file says (#571)."""
    macro = haystack.open_macro(graph_file(tmp_path / "macros" / "Blur.hwm", [ADD]))

    assert haystack.start_execution(macro).ok is False

    assert haystack.is_haystack_dirty is False


def test_saving_the_haystack_makes_it_clean(haystack, tmp_path):
    haystack.create_new()
    assert haystack.is_haystack_dirty is True

    haystack.save_haystack("h")

    assert haystack.is_haystack_dirty is False


def test_loading_a_haystack_makes_it_clean(haystack, tmp_path):
    """Each graph the load opens dirties the set; after the load the set is the file, by definition."""
    saved(haystack, tmp_path / "graphs" / "g.haywire")
    haystack.save_haystack("h")
    haystack.create_new()

    haystack.load_haystack("h")

    assert haystack.is_haystack_dirty is False
