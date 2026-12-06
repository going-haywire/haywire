"""AudioSettings — how the audio device manager watches, keeps open and meters this machine's devices."""

from __future__ import annotations

from haywire.api import BOOL, FLOAT, LibrarySettings, setting, settings


@settings(namespace="audio", label="Audio", description="The audio device manager")
class AudioSettings(LibrarySettings):
    """How often the devices are checked, how long a device stays open, and whether it is metered."""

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

    python_callbacks = setting[BOOL](
        False,
        label="Python callbacks",
        description=(
            "Record and play through Python callbacks instead of the C callbacks of "
            "haywire-audiocore. The C callbacks keep recording while Haywire is busy, for up to 2 s, "
            "and keep playing what the Device Buffer holds; Python's lose that input and can run "
            "dry. On for a comparison, or when the C callbacks misbehave; Device In's and Device "
            "Out's Counters say which ones a device uses (callback=C or callback=Python). Applies "
            "when a device opens. The C callbacks run on macOS, Windows and Linux without JACK."
        ),
        category="Devices",
    )

    meters = setting[BOOL](
        True,
        label="Meters",
        description=(
            "Show level meters in the Audio Devices editor: a bar on each device's row, and one meter "
            "per channel in its fold-out, streamed to the browser only while a fold-out is open. Off, "
            "the fold-out keeps its numbers and buttons. Applies when the editor draws its rows again."
        ),
        category="Monitoring",
    )
