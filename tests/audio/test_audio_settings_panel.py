"""AudioSettingsPanel: the Barns panel that makes the Audio settings reachable (#323 slice 2)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def test_draw_renders_the_audio_settings(monkeypatch):
    from haybale_audio.panels import audio_settings_panel as mod

    calls = []
    monkeypatch.setattr(mod, "render_schema", lambda ctx, schema_cls, registry: calls.append(schema_cls))
    panel = mod.AudioSettingsPanel.__new__(mod.AudioSettingsPanel)
    panel.draw(MagicMock(), MagicMock())
    assert calls == [mod.AudioSettings]
