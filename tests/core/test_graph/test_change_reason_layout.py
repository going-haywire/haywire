"""NODE_LAYOUT_CHANGED repaints AND persists.

The category `is_visual_only` documents via NODE_MOVED: a move repaints, but
position is persisted as props.posX/posY, so an app layer must still mark the
file unsaved. A port reorder is the same shape — it changes only what the card
draws, and it is saved.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.types import ChangeReason

pytestmark = pytest.mark.unit


def test_layout_changed_is_not_visual_only() -> None:
    """is_visual_only() True would tell the app not to mark the file unsaved."""
    assert ChangeReason.NODE_LAYOUT_CHANGED.is_visual_only() is False
