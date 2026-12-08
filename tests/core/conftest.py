"""Core module test fixtures.

Additional fixtures specific to core functionality testing.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler


@pytest.fixture
def empty_graph() -> BaseGraph:
    """Provide an empty test graph for unit tests.

    This is a bare graph without library system loaded.
    Use for testing graph structure/API without nodes/edges.

    Uses ``SyncScheduler`` so validation runs inline on each dirty mark —
    tests can assert immediately after a mutation without calling
    ``force_immediate_validation()`` to flush a background timer.
    """
    return BaseGraph(filestem="Test Graph", validation_scheduler=SyncScheduler())
