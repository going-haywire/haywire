"""The macro kind is wired into the maps every kind-generic consumer reads."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_macros_scan_after_nodes():
    """Containment reads node classes, so NodeRegistry (70) must be populated first."""
    from haywire.core.library.base import BaseLibrary

    priority = BaseLibrary._REGISTRY_SCAN_PRIORITY
    assert priority["MacroRegistry"] == 75
    assert priority["NodeRegistry"] < priority["MacroRegistry"]
