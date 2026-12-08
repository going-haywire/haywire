"""GraphEntry — dataclass tests."""

from __future__ import annotations

from unittest.mock import MagicMock


def test_binding_id_uses_graph_id_for_unsaved():
    """An unsaved entry is addressed by its graph's transient instance id.

    Safe precisely because an untitled graph has no file: no restart can
    restore it, so the binding never needs to outlive the process.
    """
    from haybale_haystack.graph_entry import GraphEntry

    graph = MagicMock()
    graph.graph_id = "3f2b1a00-dead-4beef-0000-000000000001"
    entry = GraphEntry(graph=graph, editor=MagicMock(), path=None, unsaved=True)
    assert entry.binding_id == graph.graph_id


def test_graph_entry_run_settings_are_per_instance():
    """Two entries must not share one GraphRunSettings instance."""
    from haybale_haystack.graph_entry import GraphEntry

    a = GraphEntry(graph=MagicMock(), editor=MagicMock())
    b = GraphEntry(graph=MagicMock(), editor=MagicMock())
    a.run_settings.autorestart = True
    assert b.run_settings.autorestart is False
