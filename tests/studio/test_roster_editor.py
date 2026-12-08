"""RosterEditor and the account menu panels."""

from __future__ import annotations

from haywire.core.access import AccessTier


def test_roster_editor_requires_admin():
    from haybale_studio.editors.roster_editor import RosterEditor

    assert RosterEditor.class_identity.requires is AccessTier.ADMIN


def test_logout_panel_hidden_when_authentication_is_off():
    """With no principal there is nothing to log out of — the menu stays empty."""
    from unittest.mock import MagicMock

    from haybale_studio.panels.account.account import LogoutPanel

    ctx = MagicMock()
    ctx.principal = None
    assert LogoutPanel.poll(ctx) is False

    ctx.principal = "alice"
    assert LogoutPanel.poll(ctx) is True


def test_set_tier_refuses_to_change_the_acting_principals_own_tier():
    """A logged-in admin must not be able to demote themselves from the roster UI."""
    from unittest.mock import MagicMock, patch

    from haybale_studio.editors.roster_editor import RosterEditor

    editor = RosterEditor(MagicMock())
    with (
        patch("haybale_studio.editors.roster_editor.set_tier") as mock_set_tier,
        patch("haybale_studio.editors.roster_editor.ui.notify"),
    ):
        editor._set_tier("alice", "view", acting_as="alice")

    mock_set_tier.assert_not_called()
