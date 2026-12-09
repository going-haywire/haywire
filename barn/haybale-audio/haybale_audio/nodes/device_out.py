"""Device Out — plays the audio blocks of a flow on a sound device."""

from __future__ import annotations

import math
import time
from typing import Any

from haybale_audio.emitter import STATUS_INTERVAL, post_setting
from haybale_audio.io.device import DEFAULT_DEVICE, DeviceOutput, LatencyRise
from haybale_audio.manager.badge import AudioDeviceBadge
from haybale_audio.manager.diagnostics import Diagnostics
from haybale_audio.manager.dropouts import (
    DROPOUTS,
    GRAPH_LATE,
    Dropout,
    DropoutWatch,
    counter_text,
    output_dropouts,
    rate_text,
    silent_status,
)
from haybale_audio.manager.health import DeviceHealth
from haybale_audio.manager.node_devices import (
    device_buffer,
    device_lines,
    device_menu,
    device_to_open,
    refreshed_device_menu,
)
from haybale_audio.settings.audio_settings import AudioSettings
from haybale_audio.value import AudioBlock
from haywire.api import (
    CHOICES,
    EXEC,
    INT,
    STRING,
    BaseNode,
    ExecutionContext,
    LabelWidget,
    NodeSettings,
    NodeType,
    PortType,
    Promotable,
    Refusal,
    StoreStrategy,
    bag,
    node,
    setting,
    shadow,
)


def _saved_device(bag: Any) -> str | None:
    return str(bag.device) if bag is not None else None


class DeviceOutSettings(NodeSettings):
    """Where and how the sound is played. The device applies on the next start."""

    device = setting[CHOICES](
        DEFAULT_DEVICE,
        label="Device",
        category="Output",
        description=(
            "Output device to play on: System default, or a device added in Audio devices, with its "
            "channels and sample rate. The graph saves the device's name, so it finds the device on "
            "another machine once it is added there. On Linux the list is always current. On macOS "
            "and Windows the refresh button reads the devices again, for one plugged in since the "
            "studio started; it works only while no audio node of the studio is running."
        ),
        widget_config={
            "options": lambda bag=None: device_menu("output", _saved_device(bag)),
            "refresh": lambda bag=None: refreshed_device_menu("output", _saved_device(bag)),
        },
        promotable=Promotable.CONFIG,
    )
    status = setting[STRING](
        "Idle",
        label="Status",
        category="Output",
        description=(
            "What the node does now, with one state word first: Listening or Playing, Dropouts, "
            "Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card "
            "by default; promote it to an outlet to read it in the graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        promote_default=PortType.CONFIG,
        store=StoreStrategy.NEVER,
    )
    counters = setting[STRING](
        "",
        label="Counters",
        category="Output",
        description=(
            "What went wrong in playback since it started, as name=count pairs: stalls=0 late=0 "
            "dropped_frames=0 dropped_blocks=0. stalls: restarts after the graph stopped delivering; "
            "late: the times the buffer ran dry while it played (checked 10 times a second); "
            "dropped_frames: frames lost, played as silence when the buffer lacked them or not "
            "queued when it was full; dropped_blocks: blocks dropped while the device was not there. "
            "Promote it to config to show it on the card, or to an outlet to read it in the graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        store=StoreStrategy.NEVER,
    )
    maximum_latency_ms = shadow(
        AudioSettings.maximum_latency_ms,
        description=(
            "The highest latency a hold of Haywire raises this node's latency to, in milliseconds "
            "heard, the device's own included; what would raise it higher is skipped. At or below the "
            "device's Minimum latency, 0 included, the latency stays at the minimum and every hold is "
            "a dropout. Follows Audio settings until set here; applies at once, and a latency above "
            "a lower maximum is cut, with one dropout."
        ),
    )
    return_speed_ms_s = shadow(
        AudioSettings.return_speed_ms_s,
        description=(
            "How fast a raised latency returns to the minimum, in milliseconds a second, once no hold "
            "as long came for 30 s: the device plays that much faster meanwhile (5 ms/s: 0.5 %, "
            "9 cents higher). 0: the excess is cut at once after the 30 s, with one dropout. Follows "
            "Audio settings until set here; applies at once."
        ),
    )
    diagnostics = shadow(
        AudioSettings.diagnostics,
        description=(
            "How much the status says. Quiet: the state alone. Warnings: the channels, the rate and "
            "the latency, with why it rose, only while dropouts show or a hold raised the latency. "
            "Verbose: always. The badge names every dropout's cause at each level. Follows Audio "
            "settings until set here."
        ),
    )


@node(
    label="Device Out",
    description="Plays audio blocks on a sound device",
    menu="audio/io",
    search_tags=["audio", "play", "speaker", "output", "device", "sound"],
    node_type=NodeType.CONTROL,
)
class DeviceOutNode(BaseNode):
    """Plays each block on an output device.

    The first block opens the device at its own sample rate, on all of its channels; blocks are
    converted to it, a mono block plays on both speakers of a stereo device and a stereo block on
    the first two channels of a larger one. Several Device Outs on one device, in one graph or in
    several, play together: each has its own buffer, and the device plays their sum.
    When the last one stops, the device stops playing at once but stays open for the Grace period
    (a setting of Audio), so a graph started again plays at once.

    The Device menu lists System default and the devices added in Audio devices. The graph saves
    the name the device has there, so on another machine it plays on the device added there under
    that name. A graph saved before devices were added names the sound card itself: it still plays
    on it, and the badge says to add it in Audio devices.

    A badge on the node says when its device does not work now: not plugged in, not added on
    this machine, or silent (open, but it takes no audio for 2 s). A silent device is revived by
    itself, again and again at longer intervals while it stays silent, and Audio devices offers
    *Revive*; the badge says while it is reviving, and why a revive failed. It follows the device
    while the graph is open, running or not.

    Each block goes straight into the node's buffer, which the device plays from without Haywire's
    help: while Haywire is busy, the device plays what the buffer holds. The latency follows the
    load. The device's Minimum latency (set where the device is added in Audio devices) is the
    least latency heard, the device's own latency included: playback starts once the buffer holds
    the rest, and at least a device period. When Haywire is busy longer than the buffer holds, the
    device runs dry once (a dropout), the buffer keeps what the graph then delivers at once, and
    the latency has risen to the hold: holds as long play clean. The same glide that brings it
    back absorbs a producer clock that differs slightly from the device clock. A change of the
    Minimum latency applies at once, with one dropout.

    Two settings say how far and how fast; each follows Audio settings until the node sets its own,
    and applies at once:

    - *Maximum latency (ms)*, 500 by default: the highest latency heard a hold raises it to, the
      device's own included. What would raise it higher is skipped. At or below the Minimum
      latency, 0 included, the latency stays at the minimum and every hold is a dropout. A latency
      above a lowered maximum is cut, with one dropout.
    - *Return speed (ms/s)*, 5 by default, up to 20: once no hold as long came for 30 s, the
      latency returns to the minimum at this speed, playing that much faster meanwhile (5 ms/s is
      0.5 % faster, 9 cents higher; it eases in and out). 0 cuts the excess at once after the 30 s,
      with one dropout.

    *Diagnostics* says how much the status shows; it follows Audio settings until set here.
    *Warnings* (the default) shows `Playing` while all is well, and the numbers while something
    is wrong: dropouts, or a latency a hold raised. *Quiet* shows the state alone, *Verbose* the
    numbers always. The numbers are `Playing · 2 ch · 48 kHz · latency 40 ms (minimum 40, maximum
    500)`: the device's channels, its sample rate, the latency now, its minimum and its maximum,
    each counting the device's own latency, so the minimum is the Minimum latency set. Where the
    device's own latency and a period take more, the status says so: `minimum 25: the device takes
    20 ms and the buffer at least 5, more than the 15 set`. A maximum at or below the minimum
    reads `fixed`. While a hold raised it, the status says when, why and until when: `latency
    128 ms (minimum 40, maximum 500): raised at 12:03:10 after the program was busy for 80 ms;
    back to 40 ms within 45 s at 5 ms/s if it doesn't happen again`, or that the graph delivered
    nothing for that long. A hold longer than the maximum says so; at return speed 0 it says when
    the excess is cut. Crackling means the device was not fed in time. When it happens again
    within 10 s, the status says `Dropouts` until 10 s pass without one, and the badge names the
    cause, with its numbers, at every Diagnostics level. A single one is counted (Counters) and
    logged, not shown. The causes:

    - *the graph stops delivering audio*: the flow delivered nothing for a while, and the buffer
      ran empty. The badge gives the longest delay.
    - *the device ran dry*: Haywire was busy longer than the latency. The badge gives the hold and
      the latency; raise the Minimum latency to start where the holds need, or, where the
      Maximum latency keeps it fixed, raise that to let the latency follow.

    While its device is silent the status says `Reviving the device`, or `Not working` when the
    revive failed. Audio devices shows the counts of each device. The Counters setting holds
    the node's own counts as `stalls=0 late=0 dropped_frames=0 dropped_blocks=0`; promote it to
    config to show it on the card, or to an outlet to read it in the graph.

    Where haywire-audiocore has no build for the machine, PortAudio's own buffer holds the
    Minimum latency, in coarse steps.

    A device that goes away, or is not plugged in when the graph starts, does not stop the run:
    the status says what it waits for, the blocks are dropped, and playback carries on
    once the device is back. On Linux a device plugged in is listed at once, without a refresh.

    Inputs:
        write: Queue the block on `audio` (wire it to an Audio Event's Block Ready)
        stop: Close the device; the next `write` opens it again
        audio: The block to play

    Outputs:
        next: Control flow after a block is queued
        depth: Frames queued for the device
    """

    output = bag(DeviceOutSettings)

    def init(self) -> None:
        from haybale_audio.types.audio import AUDIO
        from haybale_audio.types.audio_exec import AUDIO_EXEC

        self.add(AUDIO_EXEC.as_inlet("write", label="Write"))
        self.add(EXEC.as_inlet("stop", label="Stop"))
        self.add(AUDIO.as_inlet("audio", label="Audio", description="Block to play"))
        self.add(AUDIO_EXEC.as_outlet("next", label="Next"))
        self.add(INT.as_outlet("depth", label="Depth"))

    def post_init(self) -> None:
        self.hb_output: DeviceOutput | None = None
        self.hb_status_at = 0.0
        self.hb_counter_line: str | None = None
        """The Counters text last written, so an unchanged one is not written again."""
        self.hb_dropouts = DropoutWatch(what=lambda: f"Device Out '{self.output.device}'")
        self.hb_badge = AudioDeviceBadge(
            self,
            "output",
            lambda: str(self.output.device),
            on_health=self.hb_health_changed,
            counters=self.hb_counters,
        )
        self.hb_badge.start()
        self.output._subscribe_field("device", self.hb_device_changed)

    def on_assembly(self) -> tuple[bool, str | None]:
        self.hb_badge.refresh()
        return True, None

    def hb_device_changed(self, value: Any, old: Any) -> None:
        self.hb_badge.refresh()

    def hb_health_changed(self, health: DeviceHealth) -> None:
        output = getattr(self, "hb_output", None)
        if output is not None and output.waiting is None:
            shown = self.hb_dropouts.shown
            self.hb_say(silent_status(health) or status_text(output, shown, self.hb_diagnostics()))

    def hb_counters(self) -> dict[str, Any] | None:
        output = getattr(self, "hb_output", None)
        return counters(output) if output is not None else None

    def hb_diagnostics(self) -> Diagnostics:
        """How much the status says: the node's own Diagnostics, or Audio settings'."""
        return Diagnostics.coerce(self.output.diagnostics)

    def hb_say(self, text: str) -> None:
        """Show ``text`` as the node's status, from any thread."""
        post_setting(self, self.output, "status", text)

    def on_shutdown(self, context: ExecutionContext) -> None:
        self.hb_close()

    def on_teardown(self) -> None:
        self.hb_close()
        badge = getattr(self, "hb_badge", None)  # post_init() may never have run
        if badge is not None:
            badge.stop()

    def worker(self, context: ExecutionContext, audio: AudioBlock | None = None) -> str | None:
        if context.control_pin == "stop":
            self.hb_close()
            self.hb_say("Stopped")
            return None
        if audio is None:
            raise ValueError("write needs an audio block")
        if self.hb_output is None:
            self.hb_badge.refresh()
            saved = str(self.output.device)
            self.hb_output = DeviceOutput(
                latency=device_buffer(saved),
                lines=device_lines(),
                resolve=lambda: device_to_open("output", saved),
                maximum=self.output.maximum_latency_ms / 1000,
                return_speed=self.output.return_speed_ms_s / 1000,
            )
            self.hb_counter_line = None  # the counts start again: write them on the first report
        try:
            self.hb_output.write(audio)
        except Refusal as exc:  # the device cannot be used: say why on the card, and in the error
            self.hb_close()
            self.hb_say(f"Error: {exc.message}")
            raise
        self.out("depth", self.hb_output.depth)
        now = time.monotonic()
        if now - self.hb_status_at >= STATUS_INTERVAL:
            self.hb_status_at = now
            self.hb_follow_settings(self.hb_output)
            self.hb_report(self.hb_output)
        return "next"

    def hb_follow_settings(self, output: DeviceOutput) -> None:
        """Apply the device's Minimum latency, and the node's maximum and return speed, at once."""
        latency = device_buffer(str(self.output.device))
        if latency != output.latency:
            output.set_latency(latency)
        maximum = self.output.maximum_latency_ms / 1000
        if maximum != output.maximum:
            output.set_maximum(maximum)
        speed = self.output.return_speed_ms_s / 1000
        if speed != output.return_speed:
            output.set_return_speed(speed)

    def hb_report(self, output: DeviceOutput) -> None:
        dropout = self.hb_dropouts.look(output_dropouts(output))
        self.hb_badge.set_hint(dropout_hint(dropout, output) if dropout is not None else None)
        status = status_text(output, dropout, self.hb_diagnostics())
        self.hb_say(silent_status(self.hb_badge.health) or status)
        line = counter_line(output)
        if line != self.hb_counter_line:
            self.hb_counter_line = line
            post_setting(self, self.output, "counters", line)

    def hb_close(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        output = getattr(self, "hb_output", None)
        if output is not None:
            output.close()
            self.hb_output = None
        watch, badge = getattr(self, "hb_dropouts", None), getattr(self, "hb_badge", None)
        if watch is not None and badge is not None:
            watch.reset()
            badge.set_hint(None)


def status_text(
    out: DeviceOutput, dropout: Dropout | None = None, diagnostics: Diagnostics = Diagnostics.VERBOSE
) -> str:
    """Return the status of a playing ``out``: ``Playing · 2 ch · 48 kHz · latency 40 ms (minimum 40, …)``.

    It starts with ``Dropouts`` instead of ``Playing`` while ``dropout`` is shown, and says what it
    waits for while the device is not there. The latency part is ``latency_text``. ``diagnostics``
    leaves the numbers out: ``QUIET`` always, ``WARNINGS`` unless ``dropout`` is shown or the
    latency is ``raised``.
    """
    if out.waiting is not None:
        return f"Waiting for the device: {out.waiting}"
    state = "Playing" if dropout is None else DROPOUTS
    if not diagnostics.shows(trouble=dropout is not None or out.raised):
        return state
    return f"{state} · {out.channels} ch · {rate_text(out.sample_rate)} · {latency_text(out)}"


def latency_text(out: DeviceOutput) -> str:
    """Return the latency of ``out`` now, its bounds, and while a hold raised it, when, why and until when.

    ``latency 88 ms (minimum 30, maximum 500): raised at 12:03:10 after the program was busy for
    80 ms; back to 30 ms within 40 s at 5 ms/s if it doesn't happen again``. Every number counts
    the device's own latency, so the minimum is the Minimum latency set, unless the device's
    latency and a period take more: ``minimum 25: the device takes 20 ms and the buffer at least
    5, more than the 15 set``. A Maximum latency at or below the minimum reads ``fixed``. A hold
    the maximum cut short says so; at return speed 0 the excess is cut once the wait is over.
    """
    device_ms = _device_ms(out)
    minimum = round(out.target_ms + device_ms)
    bound = "fixed" if out.fixed else f"maximum {round(out.maximum * 1000)}"
    least = f"minimum {minimum}{_lifted_text(out, device_ms)}"
    text = f"latency {round(latency_ms(out))} ms ({least}{'; ' if out.lifted else ', '}{bound})"
    rise = out.rise
    if rise is None or not out.raised:
        return text
    at = time.strftime("%H:%M:%S", time.localtime(rise.at))
    back = f"{_back_text(out, minimum)} if it doesn't happen again"
    if rise.over_maximum:
        return f"{text}: at {at} {cause_text(rise)}, longer than the maximum; {back}"
    return f"{text}: raised at {at} after {cause_text(rise)}; {back}"


def _back_text(out: DeviceOutput, minimum: int) -> str:
    """Return how and when the latency of ``out`` returns to ``minimum``: ``back to 30 ms within 40 s``."""
    seconds = out.seconds_back
    if not out.return_speed:
        return f"cut to {minimum} ms in {math.ceil(seconds)} s"
    return f"back to {minimum} ms {_within(seconds)} at {round(out.return_speed * 1000)} ms/s"


def _lifted_text(out: DeviceOutput, device_ms: float) -> str:
    """Return why the minimum of ``out`` is above the Minimum latency set, where it is (``lifted``)."""
    if not out.lifted or out.latency is None:
        return ""
    return (
        f": the device takes {round(device_ms)} ms and the buffer at least {round(out.target_ms)}, "
        f"more than the {round(out.latency * 1000)} set"
    )


def cause_text(rise: LatencyRise) -> str:
    """Return what made the ring run dry: ``the program was busy for 80 ms``, or the graph's delay.

    The program was busy when the interpreter was held for at least half the producer's delay: a
    hold of the whole process. Otherwise the graph itself delivered late.
    """
    if rise.held and rise.held >= rise.gap / 2:
        return f"the program was busy for {rise.held * 1000:.0f} ms"
    if rise.gap:
        return f"the graph delivered nothing for {rise.gap * 1000:.0f} ms"
    return "a dropout"


def dropout_hint(dropout: Dropout, out: DeviceOutput) -> str:
    """Return the badge's hint for ``dropout``, with the numbers of ``out``: its cause, its latency.

    A latency kept ``fixed`` by its Maximum latency names that setting: raising it lets the
    latency follow the holds.
    """
    if dropout is GRAPH_LATE:
        return f"{dropout.hint} Its longest delay: {out.longest_gap * 1000:.0f} ms."
    fixed = " Its Maximum latency keeps the latency fixed: raise it to let it follow." if out.fixed else ""
    rise = out.rise
    if rise is None:
        return f"{dropout.hint}{fixed}"
    bound = "fixed" if out.fixed else f"at most {round(out.maximum * 1000)} ms"
    return f"{dropout.hint}{fixed} Last, {cause_text(rise)} (latency {round(latency_ms(out))} ms, {bound})."


def _device_ms(out: DeviceOutput) -> float:
    line = out.line
    return 1000 * line.device_latency if line is not None else 0.0


def _within(seconds: float) -> str:
    """``within 75 s`` below a minute and a half, in steps of 5 s; ``within 3 minutes`` above."""
    if seconds < 90:
        return f"within {max(5, 5 * math.ceil(seconds / 5))} s"
    return f"within {math.ceil(seconds / 60)} minutes"


def counter_line(out: DeviceOutput) -> str:
    """Return the Counters text of a playing ``out``: ``stalls=0 late=0 dropped_frames=0 ...``."""
    return counter_text(
        {
            "stalls": out.stalls,
            "late": out.late,
            "dropped_frames": out.dropped_frames,
            "dropped_blocks": out.dropped,
        }
    )


def latency_ms(out: DeviceOutput) -> float:
    """Return the milliseconds a block written to ``out`` waits: its ring's fill and the device's latency."""
    return out.queue_ms + _device_ms(out)


def counters(out: DeviceOutput) -> dict[str, Any]:
    """Return what a playing ``out`` counts, for Farmhand: its dropouts since it started, and its queue.

    ``stalls`` are restarts after the flow stopped delivering, ``late`` the looks that found the
    ring had run dry while it played, ``dropped_frames`` the frames lost (silence played where the
    ring lacked them, and frames the full ring did not take), ``dropped_blocks`` the blocks dropped
    while the device was not there.
    """
    return {
        "stalls": out.stalls,
        "late": out.late,
        "dropped_frames": out.dropped_frames,
        "dropped_blocks": out.dropped,
        "queue_ms": round(out.queue_ms, 1),
        "period_frames": out.period_frames,
        "latency_ms": round(latency_ms(out), 1),
        "minimum_latency_ms": round(out.target_ms + _device_ms(out), 1),
        "maximum_latency_ms": round(out.maximum * 1000, 1),
        "fixed": out.fixed,
        "return_speed_ms_s": round(out.return_speed * 1000, 1),
        "raised": out.raised,
        "longest_delay_ms": round(out.longest_gap * 1000, 1),
        "last_hold_ms": round(out.rise.held * 1000, 1) if out.rise is not None else 0.0,
        "channels": out.channels,
        "sample_rate": out.sample_rate,
        "waiting": out.waiting,
    }
