"""AudioSettings — the audio device manager, how Device Out's latency follows the load, how much nodes say.

The manager watches, keeps open and meters this machine's devices; the latency fields say how far
and how fast Device Out's latency follows the load; ``diagnostics`` how much the nodes' status says.
"""

from __future__ import annotations

from haybale_audio.io.device import DEFAULT_MAXIMUM_SECONDS, DEFAULT_RETURN_SPEED, OUTPUT_RING_SECONDS
from haybale_audio.manager.diagnostics import Diagnostics, diagnostics_options
from haywire.api import BOOL, CHOICES, FLOAT, INT, LibrarySettings, setting, settings

#: The fastest return speed, in milliseconds a second: 2 % faster, a third of a semitone higher.
MAX_RETURN_SPEED_MS_S = 20


@settings(namespace="audio", label="Audio", description="The audio device manager")
class AudioSettings(LibrarySettings):
    """How the devices are watched and metered, how Device Out's latency follows the load, what nodes say.

    The latency fields and ``diagnostics`` are defaults: each Device Out (and Device In, for
    ``diagnostics``) follows them until it sets its own.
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

    maximum_latency_ms = setting[INT](
        round(DEFAULT_MAXIMUM_SECONDS * 1000),
        min=0,
        max=round(OUTPUT_RING_SECONDS * 1000),
        label="Maximum latency (ms)",
        description=(
            "The highest latency a Device Out's latency rises to, in milliseconds heard, the device's "
            "own latency included, as the Minimum latency counts it. When Haywire is busy longer than "
            "the buffer holds (loading a model, say), the device runs dry once, a dropout, and the "
            "latency rises to the hold, so holds as long play clean; what would raise it above this "
            "is skipped. At or below the device's Minimum latency, 0 included, the latency stays at "
            "the minimum and every such hold is a dropout. A change applies at once: a latency above "
            "the new maximum is cut, with one dropout. Each Device Out can set its own."
        ),
        category="Latency",
    )

    return_speed_ms_s = setting[INT](
        round(DEFAULT_RETURN_SPEED * 1000),
        min=0,
        max=MAX_RETURN_SPEED_MS_S,
        label="Return speed (ms/s)",
        description=(
            "How fast a raised latency returns to the Minimum latency, in milliseconds a second, once "
            "no hold as long came for 30 s. The device plays that much faster meanwhile, and a little "
            "higher: 1 ms/s is 0.1 % (2 cents, which nobody hears), 5 ms/s 0.5 % (9 cents), 20 ms/s 2 % "
            "(34 cents, a third of a semitone). 0: the excess is cut at once after the 30 s, with one "
            "dropout. Each Device Out can set its own."
        ),
        category="Latency",
    )

    diagnostics = setting[CHOICES](
        Diagnostics.WARNINGS.value,
        label="Diagnostics",
        description=(
            "How much Device In's and Device Out's status, and the numbers in the Audio Devices "
            "editor, say. Quiet: the state alone (Playing, Listening, Dropouts). Warnings: the "
            "numbers (the latency and why it rose, the dropouts, the device's period) only while "
            "something is wrong: dropouts within the last 10 s, or a latency the load raised. "
            "Verbose: the numbers always. The badge on a node names every dropout's cause at each "
            "level. Each Device In and Device Out can set its own."
        ),
        widget_config={"options": diagnostics_options()},
        category="Monitoring",
    )
