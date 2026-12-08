"""Graph identity (graph_id, filestem) and the `meta` settings bag.

Companion to test_prehydration.py: that covers the on-disk migration, this
covers the in-memory contract the migration targets.
"""

from __future__ import annotations

import json

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler


@pytest.fixture
def graph():
    return BaseGraph(filestem="G", validation_scheduler=SyncScheduler())


# ---------------------------------------------------------------------------
# graph_id — transient instance identity
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# filestem — derived, never trusted from the file
# ---------------------------------------------------------------------------


def test_save_stamps_filestem_from_path(graph, tmp_path):
    target = tmp_path / "my_graph.haywire"
    assert graph.save_to_file(str(target))
    assert graph.filestem == "my_graph"


def test_load_stamps_filestem_from_path_not_from_file(graph, tmp_path):
    """A stale stem inside the file must never win over the real filename.

    This is the concrete bug the rule prevents: every shipped fixture stores
    a stale "Untitled N" from creation time.
    """
    source = tmp_path / "real_name.haywire"
    payload = graph.to_dict()
    payload["filestem"] = "Untitled 6"  # the lie
    source.write_text(json.dumps(payload))

    loaded = BaseGraph(filestem="ignored", validation_scheduler=SyncScheduler())
    assert loaded.load_from_file(str(source))
    assert loaded.filestem == "real_name"


# ---------------------------------------------------------------------------
# created_at / modified_at
# ---------------------------------------------------------------------------


def test_created_at_is_stamped_at_construction(graph):
    """Previously never written — it stayed None for a graph's whole life."""
    assert graph.created_at


# ---------------------------------------------------------------------------
# The `meta` bag
# ---------------------------------------------------------------------------


def test_meta_round_trips(graph):
    graph.meta.label = "Face Tracker"
    graph.meta.description = "Tracks faces"
    graph.meta.author = "ann"
    graph.meta.version = "2.1.0"

    loaded = BaseGraph(filestem="other", validation_scheduler=SyncScheduler())
    loaded.load_from_dict(json.loads(json.dumps(graph.to_dict())))

    assert loaded.meta.label == "Face Tracker"
    assert loaded.meta.description == "Tracks faces"
    assert loaded.meta.author == "ann"
    assert loaded.meta.version == "2.1.0"


def test_absent_meta_falls_back_to_defaults(graph):
    """Pre-v2 files carry no `label`; from_dict must supply the default."""
    graph.load_from_dict({"nodes": {}, "edges": {}, "meta": {"values": {"author": "ann"}, "promoted": {}}})
    assert graph.meta.author == "ann"
    assert graph.meta.label == ""
