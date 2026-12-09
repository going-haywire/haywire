"""Device Out — plays the audio blocks of a flow on a sound device."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from haybale_audio.emitter import STATUS_INTERVAL, post_setting
from haybale_audio.io.device import DEFAULT_DEVICE, DeviceOutput, LatencyRise
from haybale_audio.manager.badge import AudioDeviceBadge
from haybale_audio.manager.dropouts import (
    DROPOUTS,
    GRAPH_LATE,
    HOLD_S,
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

logger = logging.getLogger(__name__)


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
    buffer_growth_ms = shadow(
        AudioSettings.buffer_growth_ms,
        description=(
            "How far this node's buffer may grow above the device's Minimum latency, in "
            "milliseconds, after Haywire was busy longer than the buffer holds; the rest of the "
            "catch-up is skipped. 0: it never grows, the latency stays at the minimum and every such "
            "hold is a dropout. Follows Audio settings until set here; applies at once, and a buffer "
            "grown beyond a smaller growth is cut, with one dropout."
        ),
    )
    buffer_drain_ms_s = shadow(
        AudioSettings.buffer_drain_ms_s,
        description=(
            "How fast a grown buffer drains back to the minimum, in milliseconds a second, once "
            "Audio's Drain delay passed without a hold as long: the device plays that much faster "
            "meanwhile (5 ms/s: 0.5 %, 9 cents higher). 0: the grown part is cut at once, with one "
            "dropout. Follows Audio settings until set here; applies at once."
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
    help: while Haywire is busy, the device plays what the buffer holds. The latency is what you
    hear: what the buffer holds and the device's own latency. The device's Minimum latency (set
    where the device is added in Audio devices) is the least latency: playback starts once the
    buffer holds it less the device's own, and at least a device period. A change of it applies at
    once, with one dropout.

    The buffer follows the load. When Haywire is busy longer than the buffer holds, the device runs
    dry once (a dropout), the buffer keeps what the graph then delivers at once, and it has grown by
    the hold: holds as long play clean. Three settings say how far and how fast; they apply at once:

    - *Buffer growth (ms)*, 500 by default, up to 2000: how far the buffer may grow above the
      minimum. The rest of a longer catch-up is skipped. 0: it never grows, the latency stays at
      the minimum and every such hold is a dropout. A buffer grown beyond a smaller growth is cut,
      with one dropout. Follows Audio settings until set here.
    - *Buffer drain (ms/s)*, 5 by default, up to 20: once no hold as long came for the Drain delay,
      the grown buffer drains back to the minimum at this speed, the device playing that much
      faster meanwhile (5 ms/s is 0.5 % faster, 9 cents higher; it eases in and out). 0 cuts the
      grown part at once, with one dropout. The same steering absorbs a producer clock that
      differs slightly from the device clock. Follows Audio settings until set here.
    - *Drain delay (s)*, 30 by default: Audio's alone, for every Device Out.

    The status says what the node does, in one word: `Playing`, `Dropouts`, or what it waits for.
    It changes only when that does. The numbers (the latency, why and how far the buffer grew,
    when it drains) go to the log, naming the node and its device, at the level Audio's log level
    lets through (Properties, Debug, Log Levels): dropouts as warnings, playback starting and the
    buffer growing and draining as info, the numbers every 5 s as debug. Crackling means the
    device was not fed in time. When it happens again within 10 s, the status says `Dropouts`
    until 10 s pass without one, and the badge names the cause and what to change. A single one
    is counted (Counters) and logged, not shown. The causes:

    - *the graph stops delivering audio*: the flow delivered nothing for a while, and the buffer
      ran empty.
    - *the device ran dry*: Haywire was busy longer than the latency. Raise the Minimum latency to
      start where the holds need, or, where the Buffer growth is 0, raise that to let the buffer
      grow.

    While its device is silent the status says `Reviving the device`, or `Not working` when the
    revive failed. Audio devices shows the counts of each device. The Counters setting holds
    the node's own counts as `stalls=0 late=0 dropped_frames=0 dropped_blocks=0`; promote it to
    config to show it on the card, or to an outlet to read it in the graph. It changes only when a
    count does.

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
        self.hb_status: str | None = None
        """The status last written, so an unchanged one is not written again."""
        self.hb_counter_line: str | None = None
        """The Counters text last written, so an unchanged one is not written again."""
        self.hb_audio = AudioSettings()
        """Audio's settings: the Drain delay is the library's alone."""
        self.hb_dropouts = DropoutWatch(what=self.hb_what, log=False)  # PlaybackLog logs them, with numbers
        self.hb_log = PlaybackLog(self.hb_what)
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
            self.hb_say(silent_status(health) or status_text(output, self.hb_dropouts.shown))

    def hb_counters(self) -> dict[str, Any] | None:
        output = getattr(self, "hb_output", None)
        return counters(output) if output is not None else None

    def hb_what(self) -> str:
        """Name the node and its device for the log: ``Device Out 'Mic-2Hole' on 'BlackHole 2ch'``."""
        output = getattr(self, "hb_output", None)
        return playback_name(str(self.output.device), output)

    def hb_say(self, text: str) -> None:
        """Show ``text`` as the node's status, from any thread; an unchanged one is not written again."""
        if text == getattr(self, "hb_status", None):
            return
        self.hb_status = text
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
                growth=self.output.buffer_growth_ms / 1000,
                drain_speed=self.output.buffer_drain_ms_s / 1000,
                drain_delay=float(self.hb_audio.drain_delay_s),
            )
            self.hb_counter_line = None  # the counts start again: write them on the first report
            self.hb_log.reset()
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
        """Apply the device's Minimum latency, the node's growth and drain, Audio's Drain delay, at once."""
        latency = device_buffer(str(self.output.device))
        if latency != output.latency:
            output.set_latency(latency)
        growth = self.output.buffer_growth_ms / 1000
        if growth != output.growth:
            output.set_growth(growth)
        speed = self.output.buffer_drain_ms_s / 1000
        if speed != output.drain_speed:
            output.set_drain_speed(speed)
        delay = float(self.hb_audio.drain_delay_s)
        if delay != output.drain_delay:
            output.set_drain_delay(delay)

    def hb_report(self, output: DeviceOutput) -> None:
        dropout = self.hb_dropouts.look(output_dropouts(output))
        self.hb_badge.set_hint(dropout_hint(dropout, output) if dropout is not None else None)
        self.hb_say(silent_status(self.hb_badge.health) or status_text(output, dropout))
        line = counter_line(output)
        if line != self.hb_counter_line:
            self.hb_counter_line = line
            post_setting(self, self.output, "counters", line)
        self.hb_log.look(output, dropout)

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


def status_text(out: DeviceOutput, dropout: Dropout | None = None) -> str:
    """Return the status of a playing ``out``, one word: ``Playing``; ``Dropouts`` while ``dropout`` shows.

    While the device is not there it says what it waits for. The numbers go to the log
    (``PlaybackLog``), not the status: it changes only when the state does.
    """
    if out.waiting is not None:
        return f"Waiting for the device: {out.waiting}"
    return "Playing" if dropout is None else DROPOUTS


def playback_name(device: str, out: DeviceOutput | None) -> str:
    """Name a Device Out and its device for the log: ``Device Out 'Mic-2Hole' on 'BlackHole 2ch'``.

    ``device`` is the node's Device setting; the sound system's name of the device follows where
    it differs, once the device is open.
    """
    line = out.line if out is not None else None
    system = line.device if line is not None else None
    if system is None or str(system) == device:
        return f"Device Out '{device}'"
    return f"Device Out '{device}' on '{system}'"


#: Seconds between two debug lines of a playing Device Out's numbers.
DEBUG_EVERY_S = 5.0
#: Seconds between two warnings of single dropouts; those between are summed into the next.
DROPOUT_LINE_S = 1.0


@dataclass
class _Burst:
    """The dropouts since the first that is not yet summed up: what the summary says when they end."""

    started: float
    dropouts: int = 0
    stalls: int = 0
    silent_frames: int = 0
    longest_hold: float = 0.0
    least_buffer: float = math.inf
    most_buffer: float = 0.0


class PlaybackLog:
    """Logs what a Device Out's buffer does, naming the node and its device; its status keeps one word.

    Warnings: each dropout, at most one line every ``DROPOUT_LINE_S`` (those between are summed
    into the next), relating it to the buffer: the silence played, the hold that caused it and
    what the buffer held then, and how far the buffer grew; a stall, which the buffer cannot
    help; and when the dropouts end (``DropoutWatch`` shows none any more), a summary with the
    Minimum latency or Buffer growth that would have played them clean. Info: playback starts,
    the buffer's drain once it grew, and the latency back at its least. Debug: the numbers every
    ``DEBUG_EVERY_S``, with how much the buffer has to spare over the longest recent hold. Which
    of them reach the log is the library's log level (Properties, Debug, Log Levels); the state is
    followed at every level, so a level raised while it plays logs no stale change.

    Args:
        what: Returns the node and its device as the log names them (``playback_name``).
        clock: Returns the time in seconds.
    """

    def __init__(self, what: Callable[[], str], clock: Callable[[], float] = time.monotonic) -> None:
        self._what = what
        self._clock = clock
        self.reset()

    def reset(self) -> None:
        """Forget what was logged: the node takes its device again, and its counts start from 0."""
        self._playing = False
        self._grown = False
        self._rise: LatencyRise | None = None
        self._late = self._stalls = self._silent = 0
        self._pending_late = self._pending_stalls = self._pending_silent = 0
        self._line_at = -math.inf
        self._debug_at = -math.inf
        self._shown: Dropout | None = None
        self._burst: _Burst | None = None

    def look(self, out: DeviceOutput, shown: Dropout | None = None) -> None:
        """Log what changed since the last look at ``out``; ``shown``: the cause the node shows now."""
        now = self._clock()
        self._note_dropouts(out, now)
        self._log_dropouts(out, now, force=shown is None and self._shown is not None)
        if shown is None and self._shown is not None:
            self._log_summary(out)
        elif shown is None and self._burst is not None and now - self._line_at >= HOLD_S:
            self._burst = None  # single dropouts, logged one by one: nothing to sum up
        self._shown = shown
        playing, grown, rise = out.playing, out.grown, out.rise
        started, back = playing and not self._playing, playing and self._grown and not grown
        grew = grown and rise is not None and rise is not self._rise
        self._playing, self._grown = playing, grown
        if grew:
            self._rise = rise
        if started and logger.isEnabledFor(logging.INFO):
            logger.info("%s: playing %s", self._what(), playing_text(out))
        if grew and logger.isEnabledFor(logging.INFO):
            logger.info("%s: %s", self._what(), drain_text(out))
        if back and logger.isEnabledFor(logging.INFO):
            logger.info("%s: back at its least latency, %s", self._what(), latency_text(out))
        if playing and now - self._debug_at >= DEBUG_EVERY_S and logger.isEnabledFor(logging.DEBUG):
            self._debug_at = now
            logger.debug("%s: %s", self._what(), numbers_text(out))

    def _note_dropouts(self, out: DeviceOutput, now: float) -> None:
        late, stalls, silent = out.late, out.stalls, out.silent_frames
        # Counts that went down restarted with the device: what they hold now is new.
        new_late = late - self._late if late >= self._late else late
        new_stalls = stalls - self._stalls if stalls >= self._stalls else stalls
        new_silent = silent - self._silent if silent >= self._silent else silent
        self._late, self._stalls, self._silent = late, stalls, silent
        if not (new_late or new_stalls):
            return
        self._pending_late += new_late
        self._pending_stalls += new_stalls
        self._pending_silent += new_silent
        burst = self._burst = self._burst or _Burst(started=now)
        burst.dropouts += new_late
        burst.stalls += new_stalls
        burst.silent_frames += new_silent
        delay = out.last_delay
        if delay is not None:
            burst.longest_hold = max(burst.longest_hold, delay.gap)
            burst.least_buffer = min(burst.least_buffer, delay.buffer)
            burst.most_buffer = max(burst.most_buffer, delay.buffer)

    def _log_dropouts(self, out: DeviceOutput, now: float, *, force: bool) -> None:
        if not (self._pending_late or self._pending_stalls):
            return
        if not force and now - self._line_at < DROPOUT_LINE_S:
            return
        self._line_at = now
        late, stalls, silent = self._pending_late, self._pending_stalls, self._pending_silent
        self._pending_late = self._pending_stalls = self._pending_silent = 0
        if logger.isEnabledFor(logging.WARNING):
            logger.warning("%s: %s", self._what(), dropout_text(out, late, stalls, silent))

    def _log_summary(self, out: DeviceOutput) -> None:
        burst, self._burst = self._burst, None
        if burst is not None and logger.isEnabledFor(logging.WARNING):
            logger.warning("%s: %s", self._what(), summary_text(out, burst, self._clock() - burst.started))


def _ms(frames: int, out: DeviceOutput) -> int:
    return round(frames * 1000 / out.sample_rate) if out.sample_rate else 0


def dropout_text(out: DeviceOutput, late: int, stalls: int, silent_frames: int) -> str:
    """Return a warning's text for the dropouts since the last one, related to the buffer.

    ``dropout, 270 ms of silence: the program was busy for 300 ms and the buffer held 30 ms. It
    grew to 330 ms: holds up to that play clean.`` Several are summed: ``3 dropouts, …; the last:``.
    A stall says the graph stopped, which no buffer helps.
    """
    if stalls and not late:
        delay = out.last_delay
        nothing = f" for {delay.gap * 1000:.0f} ms" if delay is not None else ""
        return (
            f"stalled: the graph delivered nothing{nothing} and the buffer ran empty; it plays again "
            "once audio comes. No buffer helps: the graph stopped"
        )
    what = "dropout" if late == 1 else f"{late} dropouts"
    silence = f"{what}, {_ms(silent_frames, out)} ms of silence"
    delay = out.last_delay
    if delay is None:
        return f"{silence}, with no hold noted: the graph delivers too slowly, or the device took more"
    last = "" if late == 1 else "the last: "
    cause = f"{last}{cause_text(delay)} and the buffer held {delay.buffer * 1000:.0f} ms"
    if out.fixed:
        grew = (
            f"The buffer may not grow (Buffer growth 0): every hold longer than "
            f"{delay.buffer * 1000:.0f} ms drops out."
        )
    elif delay.over_growth:
        most = round(out.target_ms + out.growth * 1000)
        grew = (
            f"It grew by its growth of {round(out.growth * 1000)} ms: holds longer than about {most} ms "
            "still drop out."
        )
    else:
        grew = f"It grew to {round(out.queue_ms)} ms: holds up to that play clean."
    return f"{silence}: {cause}. {grew}"


def summary_text(out: DeviceOutput, burst: _Burst, seconds: float) -> str:
    """Return the warning when dropouts end: how many, how much silence, and what would have avoided them.

    ``dropouts ended: 4 in 12 s, 2310 ms of silence; the longest hold 1907 ms, the buffer 50 to 550
    ms. A Minimum latency of about 1950 ms would have played them clean; a Buffer growth of about
    1930 ms would have kept up after the first.``
    """
    parts = []
    if burst.dropouts:
        parts.append(f"{burst.dropouts} dropout{'' if burst.dropouts == 1 else 's'}")
    if burst.stalls:
        parts.append(f"{burst.stalls} stall{'' if burst.stalls == 1 else 's'}")
    head = (
        f"dropouts ended: {' and '.join(parts)} in {math.ceil(seconds)} s, "
        f"{_ms(burst.silent_frames, out)} ms of silence"
    )
    if not burst.longest_hold:
        return head
    least = 0.0 if math.isinf(burst.least_buffer) else burst.least_buffer
    head += (
        f"; the longest hold {burst.longest_hold * 1000:.0f} ms, the buffer "
        f"{least * 1000:.0f} to {burst.most_buffer * 1000:.0f} ms"
    )
    if not burst.dropouts:
        return f"{head}. The graph stopped delivering: no buffer helps."
    needed = burst.longest_hold * 1000 + out.floor_ms
    minimum = f"A Minimum latency of about {round(needed + _device_ms(out))} ms would have played them clean"
    if out.growth * 1000 >= needed:
        return f"{head}. {minimum}."
    return (
        f"{head}. {minimum}; a Buffer growth of about {round(needed)} ms would have kept up after the first."
    )


def playing_text(out: DeviceOutput) -> str:
    """Return how ``out`` plays, for the log: its format, its latency, how its buffer grows and drains."""
    if out.fixed:
        growth = "buffer growth 0: the latency stays at the minimum, every hold a dropout"
    else:
        speed = "cut" if not out.drain_speed else f"drains at {round(out.drain_speed * 1000)} ms/s"
        growth = (
            f"the buffer grows by up to {round(out.growth * 1000)} ms after a hold and {speed} "
            f"{round(out.drain_delay)} s after the last"
        )
    return f"{out.channels} ch at {rate_text(out.sample_rate)}, {latency_text(out)}; {growth}"


def latency_text(out: DeviceOutput) -> str:
    """Return the latency of ``out`` now and at least: ``latency 88 ms (minimum 30)``.

    Both count the device's own latency, so the minimum is the Minimum latency set, unless the
    device's latency and a period take more: ``minimum 25: the device takes 20 ms and the buffer
    at least 5, more than the 15 set``.
    """
    device_ms = _device_ms(out)
    minimum = round(out.target_ms + device_ms)
    return f"latency {round(latency_ms(out))} ms (minimum {minimum}{_lifted_text(out, device_ms)})"


def drain_text(out: DeviceOutput) -> str:
    """Return how the grown buffer of ``out`` drains, for the log, once it grew.

    ``the buffer holds 330 ms: latency 353 ms (minimum 50); it drains at 5 ms/s from 12:03:40,
    back by 12:04:41, if no hold as long comes``. At drain speed 0: ``it is cut at 12:03:40``.
    """
    rise = out.rise
    start = (rise.at if rise is not None else time.time()) + out.drain_delay
    drain_at = time.strftime("%H:%M:%S", time.localtime(start))
    if not out.drain_speed:
        drains = f"it is cut at {drain_at}"
    else:
        back = time.strftime("%H:%M:%S", time.localtime(time.time() + out.seconds_back))
        drains = f"it drains at {round(out.drain_speed * 1000)} ms/s from {drain_at}, back by {back},"
    return (
        f"the buffer holds {round(out.queue_ms)} ms: {latency_text(out)}; {drains} if no hold as long comes"
    )


def numbers_text(out: DeviceOutput) -> str:
    """Return the numbers of a playing ``out`` for a debug line, with the buffer's spare over the holds.

    ``latency 61 ms (minimum 50), buffer 38 ms (grown 0 of 500), the longest hold of the last 30 s
    12 ms (26 ms to spare), period 512, stalls=0 late=0 dropped_frames=0 dropped_blocks=0``.
    """
    grown = max(0.0, out.queue_ms - out.target_ms) if out.grown else 0.0  # not the jitter of steady play
    hold = out.longest_recent_delay * 1000
    spare = out.queue_ms - hold
    margin = f"{round(spare)} ms to spare" if spare >= 0 else f"{round(-spare)} ms short"
    return (
        f"{latency_text(out)}, buffer {round(out.queue_ms)} ms (grown {round(grown)} of "
        f"{round(out.growth * 1000)}), the longest hold of the last {round(out.drain_delay)} s "
        f"{round(hold)} ms ({margin}), period {out.period_frames}, {counter_line(out)}"
    )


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
    """Return the badge's hint for ``dropout``: its cause and what to change, without numbers.

    A buffer that may not grow (``fixed``) names the Buffer growth: raising it lets the buffer
    keep a hold's catch-up. The numbers go to the log (``dropout_text``).
    """
    if dropout is not GRAPH_LATE and out.fixed:
        return f"{dropout.hint} Its Buffer growth is 0: raise it to let the buffer grow."
    return dropout.hint


def _device_ms(out: DeviceOutput) -> float:
    line = out.line
    return 1000 * line.device_latency if line is not None else 0.0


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
    """Return what a playing ``out`` counts, for Farmhand: its dropouts since it started, and its buffer.

    ``stalls`` are restarts after the flow stopped delivering, ``late`` the looks that found the
    ring had run dry while it played, ``dropped_frames`` the frames lost (silence played where the
    ring lacked them, and the part of a catch-up beyond the growth), ``dropped_blocks`` the blocks
    dropped while the device was not there.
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
        "buffer_growth_ms": round(out.growth * 1000, 1),
        "buffer_drain_ms_s": round(out.drain_speed * 1000, 1),
        "drain_delay_s": out.drain_delay,
        "grown": out.grown,
        "longest_delay_ms": round(out.longest_gap * 1000, 1),
        "last_hold_ms": round(out.rise.held * 1000, 1) if out.rise is not None else 0.0,
        "channels": out.channels,
        "sample_rate": out.sample_rate,
        "waiting": out.waiting,
    }
