"""Library settings panel for the Audio library, on the ``BarnsSurface`` surface."""

from __future__ import annotations

from typing import TYPE_CHECKING

from haybale_audio.icons import icon as icons
from haybale_audio.settings.audio_settings import AudioSettings
from haywire.api.workbench import BarnsSurface, BasePanel, PanelLayout, panel, render_schema

if TYPE_CHECKING:
    from haywire.api.workbench import SessionContext


@panel(
    surface=BarnsSurface,
    label="Audio",
    description="How the sound devices are watched, kept open and metered, and how far and how fast "
    "Device Out's buffer grows and drains.",
    icon=icons.devices,
    order=10,
    default_open=False,
)
class AudioSettingsPanel(BasePanel):
    """Audio's settings: device watch, grace period, meters, Buffer growth, Buffer drain, Drain delay."""

    def draw(self, ctx: SessionContext, layout: PanelLayout) -> None:
        registry = ctx.app.library_service.get_settings_registry()
        render_schema(ctx, AudioSettings, registry)
