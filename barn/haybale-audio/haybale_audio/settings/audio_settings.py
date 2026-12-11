"""AudioSettings — the audio device manager, and how far and how fast the playback buffers grow.

The manager watches, keeps open and meters this machine's devices. The buffer fields say how far
Device Out's buffer, and each Audio Mixer input's, may grow after Haywire was busy, how long it
stays grown and how fast it drains. How much the audio nodes log is the library's log level
(Properties, Debug, Log Levels).
"""

from __future__ import annotations

from haybale_audio.io.device import (
    DEFAULT_DRAIN_DELAY_SECONDS,
    DEFAULT_DRAIN_SPEED,
    DEFAULT_GROWTH_SECONDS,
)
from haywire.api import BOOL, FLOAT, INT, LibrarySettings, setting, settings

#: The largest buffer growth, in milliseconds: Device In holds 2 s, so no catch-up is longer.
MAX_GROWTH_MS = 2000
#: The fastest drain, in milliseconds a second: 2 % faster, a third of a semitone higher.
MAX_DRAIN_MS_S = 20
#: The longest drain delay, in seconds.
MAX_DRAIN_DELAY_S = 300


@settings(namespace="audio", label="Audio", description="The audio device manager")
class AudioSettings(LibrarySettings):
    """How the devices are watched and metered, and how far and how fast the playback buffers grow.

    ``buffer_growth_ms`` and ``buffer_drain_ms_s`` are defaults: each Device Out follows them until
    it sets its own. ``drain_delay_s`` is the library's alone. Every Audio Mixer input follows all
    three, from its next start.
    """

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

    buffer_growth_ms = setting[INT](
        round(DEFAULT_GROWTH_SECONDS * 1000),
        min=0,
        max=MAX_GROWTH_MS,
        label="Buffer growth (ms)",
        description=(
            "How far a Device Out's buffer may grow above the device's Minimum latency, in "
            "milliseconds. The latency is what you hear: what the buffer holds and the device's own "
            "latency. When Haywire is busy longer than the buffer holds (loading a model, say), the "
            "device runs dry once, a dropout, and the buffer grows by the hold, so holds as long "
            "play clean; it grows by this at most, and the rest of the catch-up is skipped. 0: it "
            "never grows, the latency stays at the minimum and every such hold is a dropout. Applies "
            "at once: a buffer grown beyond a smaller growth is cut, with one dropout. Each Device "
            "Out can set its own. An Audio Mixer input grows the same way above its Prefill, after "
            "a wait for a tick it ran dry in, from its next start."
        ),
        category="Buffer",
    )

    buffer_drain_ms_s = setting[INT](
        round(DEFAULT_DRAIN_SPEED * 1000),
        min=0,
        max=MAX_DRAIN_MS_S,
        label="Buffer drain (ms/s)",
        description=(
            "How fast a grown buffer drains back to the Minimum latency, in milliseconds a second, "
            "once the Drain delay passed without a hold as long. The device plays that much faster "
            "meanwhile, and a little higher, easing in and out: 1 ms/s is 0.1 % (2 cents, which "
            "nobody hears), 5 ms/s 0.5 % (9 cents), 20 ms/s 2 % (34 cents, a third of a semitone). "
            "0: the grown part is cut at once after the Drain delay, with one dropout. Each Device "
            "Out can set its own. An Audio Mixer input drains the same way, from its next start."
        ),
        category="Buffer",
    )

    drain_delay_s = setting[INT](
        round(DEFAULT_DRAIN_DELAY_SECONDS),
        min=0,
        max=MAX_DRAIN_DELAY_S,
        label="Drain delay (s)",
        description=(
            "Seconds a grown buffer stays grown after the last hold as long, before it drains. "
            "Loading models holds Haywire in bursts: a buffer that drained between them would drop "
            "out at the next. 0: it drains at once, and the next hold as long drops out again. "
            "Applies at once to every Device Out, and to an Audio Mixer input from its next start."
        ),
        category="Buffer",
    )
