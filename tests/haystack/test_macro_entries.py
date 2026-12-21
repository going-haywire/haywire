"""A macro document open for editing beside the haystack.

It is open in memory, editable and saveable like a graph, but it is no member of the haystack
(ADR 0037; *EntryKind* in the glossary): no haystack file lists it and it cannot be run. What
follows for the haystack's file and its dirty mark is tested in ``test_persistence.py`` and
``test_haystack_state.py``, and the refused save-as in ``test_update_macro.py``. The documents are
real files under ``tmp_path``, in the session's real haystack.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_haystack.graph_entry import EntryKind
from haywire.core.access import LevelMode
from haywire.core.graph.edit_route import EditRoute
from tests.haystack.real_haystack import ADD, graph_file, saved

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def macro(haystack, tmp_path) -> Any:
    """``Blur``, one node, open as a macro document."""
    return haystack.open_macro(graph_file(tmp_path / "macros" / "Blur.hwm", [ADD]))


def test_graphs_and_macros_are_listed_apart(haystack, macro, tmp_path):
    """The Haystack editor draws one list of each."""
    graph = haystack.open_graph(graph_file(tmp_path / "graphs" / "g.haywire"))

    assert haystack.entries_of_kind(EntryKind.GRAPH) == [graph]
    assert haystack.entries_of_kind(EntryKind.MACRO) == [macro]


def test_opening_an_open_macro_again_keeps_its_edits(haystack, macro):
    """Two windows share one entry: a second Edit Macro… must not reload the file over the first's edits."""
    macro.editor.create_wrapper(ADD, position=(300.0, 0.0))

    again = haystack.open_macro(macro.path)

    assert again is macro
    assert len(again.graph.node_wrappers) == 2


def test_a_macro_does_not_run_and_the_refusal_names_it(haystack, macro):
    """A macro holds no event node, so a bare "nothing ran" would not say why."""
    result = haystack.start_execution(macro)

    assert result.ok is False
    assert "Blur" in (result.error or "")
    assert macro.is_executing is False


def test_saving_a_macro_writes_its_edits_to_its_file(haystack, macro):
    macro.editor.create_wrapper(ADD, position=(300.0, 0.0))
    assert macro.unsaved is True

    assert haystack.save_graph(macro) is True

    assert macro.unsaved is False
    haystack.remove_entry(macro)
    assert len(haystack.open_macro(macro.path).graph.node_wrappers) == 2


# ---------------------------------------------------------------------------
# A save ends a value-edit merge run
# ---------------------------------------------------------------------------


def _typing(entry: Any) -> Any:
    """Write the first node's ``value_a`` as its widget does; consecutive writes are one undo step."""
    route = EditRoute(lambda: entry.editor, lambda: LevelMode.EDIT)
    node_id = next(iter(entry.graph.node_wrappers))

    def write(value: float) -> None:
        assert route.set_port(node_id, "value_a", value, minimum=LevelMode.EDIT)

    return write


def _value(entry: Any) -> float:
    return next(iter(entry.graph.node_wrappers.values())).node.ports["value_a"].data.get_own_value()


async def test_an_undo_after_a_save_goes_back_to_what_was_saved(studio_user, haystack, tmp_path):
    """The file holds the value at the save: the next edit is a step of its own, not more of the last."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    write = _typing(entry)
    write(2.0)
    write(5.0)

    assert haystack.save_graph(entry) is True
    write(8.0)
    entry.editor.undo()

    assert _value(entry) == 5.0


async def test_a_save_that_failed_does_not_end_the_step(studio_user, haystack, tmp_path):
    """Nothing was written, so there is no saved state for an undo to go back to."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire", [ADD])
    before = _value(entry)
    write = _typing(entry)
    write(2.0)
    write(5.0)
    (tmp_path / "a file").write_text("")

    assert haystack.save_graph(entry, save_as=tmp_path / "a file" / "g.haywire") is False
    write(8.0)
    entry.editor.undo()

    assert _value(entry) == before
