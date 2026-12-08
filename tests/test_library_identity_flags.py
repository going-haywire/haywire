"""Tests for the post-change reload declaration on LibraryIdentity."""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.library.identity import LibraryIdentity, LibraryReloadAction


def _make_identity(**overrides) -> LibraryIdentity:
    """Build a LibraryIdentity with minimal-but-complete required fields."""
    base = dict(
        label="test",
        version="1.0.0",
        folder_path="/tmp/test",
        module_name="test_module",
        name="test",
    )
    base.update(overrides)
    return LibraryIdentity(**cast(Any, base))


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("none", LibraryReloadAction.NONE),
        ("refresh", LibraryReloadAction.REFRESH),
        ("restart", LibraryReloadAction.RESTART),
        ("RESTART", LibraryReloadAction.RESTART),
        ("  refresh  ", LibraryReloadAction.REFRESH),
    ],
)
def test_on_reload_coerces_the_on_disk_string_form(raw: str, expected: LibraryReloadAction):
    """Authors write on_reload="restart" so the decorator source needs no import."""
    identity = _make_identity(on_reload=raw)
    assert identity.reload_action is expected


@pytest.mark.unit
def test_on_reload_rejects_an_unknown_value():
    """A typo must fail at import, not degrade silently to NONE."""
    with pytest.raises(ValueError, match="reboot"):
        _make_identity(on_reload="reboot")
