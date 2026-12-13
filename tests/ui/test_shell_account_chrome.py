"""Account chrome — the identity label, the presence row."""

from __future__ import annotations

import pytest

from haywire.core.access import AccessTier


def test_identity_text_names_the_principal_and_tier():
    from haywire.ui.app.shell import identity_text

    text = identity_text("alice", AccessTier.ADMIN)
    assert "alice" in text
    assert "admin" in text


def test_identity_text_is_empty_when_auth_is_off():
    from haywire.ui.app.shell import identity_text

    assert identity_text(None, AccessTier.ADMIN) == ""


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(5, "just now"), (65, "1m ago"), (3700, "1h ago")],
)
def test_last_seen_text(seconds, expected):
    from haywire.ui.app.shell import last_seen_text

    assert last_seen_text(seconds) == expected
