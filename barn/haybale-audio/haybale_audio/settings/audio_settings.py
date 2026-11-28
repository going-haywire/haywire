"""AudioSettings — how the audio device manager watches this machine's devices."""

from __future__ import annotations

from haywire.api import FLOAT, LibrarySettings, setting, settings


@settings(namespace="audio", label="Audio", description="The audio device manager")
class AudioSettings(LibrarySettings):
    """How often the audio device manager looks for devices plugged in or unplugged."""

    device_watch_s = setting[FLOAT](
        1.0,
        min=0.2,
        max=10.0,
        label="Device watch",
        description=(
            "Seconds between checks of the sound devices, so the Audio Devices editor notices one "
            "being unplugged or plugged back in. On Linux the sound server reports a change at "
            "once; a check also notices a sound server that started or stopped. The refresh "
            "button checks at once."
        ),
        category="Devices",
    )
