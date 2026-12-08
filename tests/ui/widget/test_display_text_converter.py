"""DisplayTextConverter: a label shows text and numbers as they are, anything else in its text form."""

from __future__ import annotations

import pytest

from haywire.core.volumes import VolumePath
from haywire.ui.widget.converters import DisplayTextConverter

pytestmark = pytest.mark.unit


def test_a_path_shows_in_its_text_form():
    path = VolumePath("haywire-core:volume:project", "in/a.png", base="in")
    assert DisplayTextConverter().to_view(path) == str(path)
