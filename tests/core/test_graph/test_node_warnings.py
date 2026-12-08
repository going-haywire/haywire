"""NodeWrapperState carries advisory warnings, separate from errors."""

from __future__ import annotations

import pytest

from haywire.core.node.node_warning import NodeWarning
from haywire.core.node.node_wrapper import NodeWrapperState


@pytest.mark.unit
class TestNodeWrapperStateWarnings:
    def test_warnings_do_not_affect_validity(self):
        # A warning must NOT make a node invalid (advisory only).
        state = NodeWrapperState(
            is_registered=True,
            is_imported=True,
            is_instantiated=True,
            is_initialized=True,
            is_structural=True,
            has_test_passed=True,
        )
        assert state.is_valid() is True
        state.add_warning(NodeWarning("x", None, "compatibility"))
        assert state.is_valid() is True
