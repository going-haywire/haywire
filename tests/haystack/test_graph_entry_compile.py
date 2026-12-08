"""GraphEntry.compile() / start() split."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from haybale_haystack import graph_entry as graph_entry_module


def _make_entry():
    from haybale_haystack.graph_entry import GraphEntry

    return GraphEntry(graph=MagicMock(), editor=MagicMock())


def test_compile_failure_returns_error_and_clears_interpreter():
    entry = _make_entry()
    fake_interp = MagicMock()
    fake_interp.load_graph.side_effect = RuntimeError("Graph validation failed: boom")
    with (
        patch.object(graph_entry_module, "Interpreter", return_value=fake_interp),
        patch.object(graph_entry_module, "get_library_state_container", return_value=MagicMock()),
    ):
        result = entry.compile()

    assert result.ok is False
    assert "boom" in (result.error or "")
    # a failed compile must not leave a half-loaded interpreter behind
    assert entry.interpreter is None


def test_compile_refused_while_previous_run_abandoned():
    entry = _make_entry()
    entry.graph.filestem = "Cameras"
    stuck = MagicMock()
    stuck.is_executing = True
    stuck.has_abandoned_runners.return_value = True
    entry.interpreter = stuck
    entry.stop_execution()
    assert entry.interpreter is None

    fresh = MagicMock()
    with (
        patch.object(graph_entry_module, "Interpreter", return_value=fresh),
        patch.object(graph_entry_module, "get_library_state_container", return_value=MagicMock()),
    ):
        refused = entry.compile()
        assert refused.ok is False
        assert entry.display_name in (refused.error or "")
        fresh.load_graph.assert_not_called()

        stuck.has_abandoned_runners.return_value = False
        result = entry.compile()
    assert result.ok is True
    assert entry.interpreter is fresh
