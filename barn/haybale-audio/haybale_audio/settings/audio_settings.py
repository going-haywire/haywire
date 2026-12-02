"""AudioSettings — how the audio device manager watches this machine's devices and keeps them open."""

from __future__ import annotations

from haywire.api import FLOAT, LibrarySettings, setting, settings


@settings(namespace="audio", label="Audio", description="The audio device manager")
class AudioSettings(LibrarySettings):
    """How often the audio device manager checks the devices, and how long a device stays open."""

    device_watch_s = setting[FLOAT](
        1.0,
        min=0.2,
        max=10.0,
        label="Device watch",
        description=(
            "Seconds between checks of the sound devices, so the Audio Devices editor notices one "
            "being unplugged or plugged back in. On Linux the sound server reports a change at "
            "once; a check also notices a sound server that started or stopped. On macOS and "
            "Windows a check reads the devices again only while no sound device is open. The "
            "refresh button checks at once."
        ),
        category="Devices",
    )

    grace_period_s = setting[FLOAT](
        2.0,
        min=0.0,
        max=30.0,
        label="Grace period",
        description=(
            "Seconds a sound device stays open after the last node using it stopped, so a graph "
            "that starts again plays and records at once, without opening the device again. The "
            "device stops playing and recording when the last node stops."
        ),
        category="Devices",
    )
