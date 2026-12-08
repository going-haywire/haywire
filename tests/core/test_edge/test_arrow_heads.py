"""The arrow-head vocabulary: one table for the canvas markers and the picker."""

from __future__ import annotations

import pytest

from haywire.core.edge.arrow_heads import NO_ARROW_HEAD, get_arrow_head

pytestmark = pytest.mark.unit


def test_lookup_answers_none_for_no_head_and_unknown_names():
    assert get_arrow_head(NO_ARROW_HEAD) is None
    assert get_arrow_head("not-a-head") is None
    assert get_arrow_head(None) is None
    head = get_arrow_head("open")
    assert head is not None and head.label == "Open arrow"  # noqa: PT018
