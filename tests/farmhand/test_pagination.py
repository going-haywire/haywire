"""Unit tests for the Farmhand truncation-note helper."""

from __future__ import annotations

import pytest

from haywire.core.farmhand import truncation_note

pytestmark = pytest.mark.unit


def test_note_when_offset_page_even_if_it_reaches_the_end():
    # A non-zero offset always warns: the caller is looking at a slice, and the
    # items before `offset` are not in this payload.
    note = truncation_note(shown=100, total=200, offset=100)
    assert "showing 101-200 of 200" in note
