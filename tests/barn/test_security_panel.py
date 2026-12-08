"""The Security panel reports the in-force document, and writes nothing."""

from __future__ import annotations

from haywire.core.access import AccessTier


def test_panel_is_admin_gated():
    from haybale_studio.panels.properties.setting.app import SecurityPanel

    assert SecurityPanel.class_identity.requires is AccessTier.ADMIN
