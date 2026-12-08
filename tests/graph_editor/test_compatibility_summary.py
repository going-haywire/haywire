"""The visual layer can summarise compatibility findings for the on-open notice."""

from __future__ import annotations

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import (
    summarize_compatibility,
)


@pytest.mark.unit
class TestSummarizeCompatibility:
    def test_combines_both(self):
        msg = summarize_compatibility(node_warning_count=2, library_messages=["lib change"])
        assert msg is not None
        assert "2" in msg
        assert "lib change" in msg
