"""ModelsSettingsPanel: Barns panel rendering ModelsSettings."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def test_draw_renders_models_settings_schema(monkeypatch):
    from haybale_models.panels import models_settings_panel as mod

    calls = []
    monkeypatch.setattr(mod, "render_schema", lambda ctx, schema_cls, registry: calls.append(schema_cls))
    panel = mod.ModelsSettingsPanel.__new__(mod.ModelsSettingsPanel)
    panel.draw(MagicMock(), MagicMock())
    assert calls == [mod.ModelsSettings]
