"""InstallType.is_editable — the single authority for source-write permission."""

from __future__ import annotations

import pytest

from haywire.core.library.install_type import InstallType

pytestmark = pytest.mark.unit


def test_is_editable_covers_every_member():
    # Guards against a new InstallType silently defaulting to "editable" —
    # exactly one member may return True.
    editable = [t for t in InstallType if t.is_editable()]
    assert editable == [InstallType.EDITABLE]
