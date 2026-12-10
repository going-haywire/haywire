"""The Security panel reports the in-force document, and writes nothing."""

from __future__ import annotations

import inspect

from haywire.core.access import AccessTier


def test_panel_is_admin_gated():
    from haybale_studio.panels.properties.setting.app import SecurityPanel

    assert SecurityPanel.class_identity.requires is AccessTier.ADMIN


def test_network_settings_panel_is_gone():
    """The writable panel must not survive alongside the read-only one."""
    import haybale_studio.panels.properties.setting.app as module

    assert not hasattr(module, "NetworkSettingsPanel")


def test_panel_renders_no_security_schema():
    """render_schema on NetworkSettings would put 'port' in front of an admin —
    fine — but any other bag here would be a writable security control.
    """
    from haybale_studio.panels.properties.setting.app import SecurityPanel

    # Security guard kept by #435; no seam shows which settings the panel renders.
    source = inspect.getsource(SecurityPanel)  # noqa: TID251
    assert "FarmhandSettings" not in source
    assert "render_schema(ctx, NetworkSettings" in source


def test_panel_reads_the_in_force_document_not_disk():
    """A disk read here would report a change the running studio has not applied."""
    from haybale_studio.panels.properties.setting.app import SecurityPanel

    # Security guard kept by #435; no seam shows which document the panel reads.
    source = inspect.getsource(SecurityPanel)  # noqa: TID251
    assert "security_document" in source
    assert "load_document" not in source
