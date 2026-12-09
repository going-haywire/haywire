"""Device In — records a sound device's input as audio blocks."""

from __future__ import annotations

import time
from typing import Any

from haybale_audio.emitter import (
    STATUS_INTERVAL,
    BlockPump,
    deliver_to_subscribers,
    post_setting,
)
from haybale_audio.io.device import (
    DEFAULT_DEVICE,
    ChannelChoice,
    DeviceInput,
    channel_text,
)
from haybale_audio.manager.badge import AudioDeviceBadge
from haybale_audio.manager.diagnostics import Diagnostics
from haybale_audio.manager.dropouts import (
    DROPOUTS,
    Dropout,
    DropoutWatch,
    counter_text,
    input_dropouts,
    rate_text,
    silent_status,
)
from haybale_audio.manager.health import DeviceHealth
from haybale_audio.manager.node_devices import (
    device_lines,
    device_menu,
    device_to_open,
    input_channels,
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
    report_failure,
    setting,
    shadow,
)

_DEVICE_RATE = "Device default"
_DEVICE_CHANNELS = "All device channels"
#: Most counts the Channels menu suggests one by one; larger ones go up in powers of two.
_LISTED_COUNTS = 8


def _saved_device(bag: Any) -> str | None:
    return str(bag.device) if bag is not None else None


def channel_options(bag: Any = None) -> dict[str, str]:
    """Return the Channels menu for the device ``bag`` names: all, the first ones, and pairs."""
    count = input_channels(_saved_device(bag))
    options = {_DEVICE_CHANNELS: f"All ({count})" if count else "All"}
    counts = [n for n in range(1, min(count, _LISTED_COUNTS) + 1)]
    counts += [n for n in (16, 32, 64, 128) if n < count] + ([count] if count > _LISTED_COUNTS else [])
    for n in counts or [1, 2]:
        options[str(n)] = f"{n} (ch 1)" if n == 1 else f"{n} (ch 1–{n})"
    for first in range(3, min(count, _LISTED_COUNTS), 2):
        options[f"{first}-{first + 1}"] = f"{first}-{first + 1} (ch {first}–{first + 1})"
    return options


class DeviceInSettings(NodeSettings):
    """Where and how the sound is recorded. Applies on the next start."""

    device = setting[CHOICES](
        DEFAULT_DEVICE,
        label="Device",
        category="Input",
        description=(
            "Input device to record from: System default, or a device added in Audio devices, with "
            "the channels it delivers and its sample rate. The graph saves the device's name, so it "
            "finds the device on another machine once it is added there. On Linux the list is always "
            "current. On macOS and Windows the refresh button reads the devices again, for one "
            "plugged in since the studio started; it works only while no audio node of the studio "
            "is running."
        ),
        widget_config={
            "options": lambda bag=None: device_menu("input", _saved_device(bag)),
            "refresh": lambda bag=None: refreshed_device_menu("input", _saved_device(bag)),
        },
        promotable=Promotable.CONFIG,
    )
    channels = setting[CHOICES](
        _DEVICE_CHANNELS,
        label="Channels",
        category="Input",
        description=(
            "Channels to record. A number records that many from the first: 2 is channels 1 and 2. "
            "Type a range or a list for others, counted from 1: 4-8, or 1,3. A count above the "
            "device's records all of them; channels it doesn't have are an error."
        ),
        widget_config={"options": channel_options, "new_value_mode": "add-unique"},
        promotable=Promotable.CONFIG,
    )
    sample_rate = setting[CHOICES](
        _DEVICE_RATE,
        label="Sample Rate",
        category="Input",
        description=(
            "Samples per second. The device's own rate needs no conversion; another is converted "
            "from it. On Linux every device runs at PipeWire's rate."
        ),
        widget_config={"options": [_DEVICE_RATE, "44100", "48000", "96000"]},
        promotable=Promotable.CONFIG,
    )
    block_size = setting[INT](
        256,
        min=16,
        max=8192,
        label="Block Size",
        category="Input",
        description=(
            "Samples per block, whatever the device delivers at once. 256 at 48 kHz is a block every 5.3 ms."
        ),
        promotable=Promotable.CONFIG,
    )
    status = setting[STRING](
        "Idle",
        label="Status",
        category="Input",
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
        category="Input",
        description=(
            "What the recording lost since it started, as name=count pairs: lost=0 overflow=0 "
            "missed_ms=0 callback=C. lost: blocks dropped because the graph ran behind; overflow: the "
            "times the device lost input while Haywire was busy; missed_ms: the input it skipped by "
            "its own clock, or that Haywire held up longer than the C callback's 2 s; callback: C "
            "where haywire-audiocore's callbacks record, Python otherwise (JACK, or PortAudio's "
            "blocking stream where the C library has no build). Promote it to config to show it on "
            "the card, or to an outlet to read it in the graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        store=StoreStrategy.NEVER,
    )
    diagnostics = shadow(
        AudioSettings.diagnostics,
        description=(
            "How much the status says. Quiet: the state alone. Warnings: the channels, the rate and "
            "the device's latency only while dropouts show. Verbose: always. The badge names every "
            "dropout's cause at each level. Follows Audio settings until set here."
        ),
    )


@node(
    label="Device In",
    description="Records a sound device's input as audio blocks",
    menu="audio/source",
    search_tags=["audio", "record", "microphone", "mic", "input", "device", "sound", "line in", "emit"],
    node_type=NodeType.CONTROL,
)
class DeviceInNode(BaseNode):
    """Records from an input device and delivers its blocks to every Audio Event listening.

    The device is a microphone or an audio interface; the blocks come at the pace of its own clock.
    The Device menu lists System default and the devices added in Audio devices, each with the
    channels it delivers and its sample rate. The graph saves the name the device has there, so on
    another machine it records from the device added there under that name. A graph saved before
    devices were added names the sound card itself: it still records from it, and the badge says
    to add it in Audio devices.

    A badge on the node says when its device does not work now: not plugged in, not added on
    this machine, or silent (open, but it delivers no audio for 2 s). A silent device is revived
    by itself, again and again at longer intervals while it stays silent, and Audio devices offers
    *Revive*; the badge says while it is reviving, and why a revive failed. It follows the device
    while the graph is open, running or not.

    Several Device Ins on one device, in one graph or in several, share the device: each records
    its own channels at its own rate and block size. When the last one stops, the device stops
    recording at once but stays open for the Grace period (a setting of Audio), so a graph started
    again records at once.

    A device that goes away, or is not plugged in when the graph starts, does not stop the run:
    the status says what it waits for, and recording carries on once the device is back.

    On Linux the devices are reached through PipeWire's JACK layer (pipewire-jack): a device
    plugged in is listed at once, without a refresh, and every device runs at PipeWire's sample
    rate. A Sample Rate other than the device's is converted.

    Channels picks what to record: a number records that many from the first (`2` is channels 1
    and 2), and a range or a list names others, counted from 1 (`4-8`, `1,3`). The status then says
    `ch 4–8 of 8`.

    The status shows what is recorded: `Listening · 2 ch · 48 kHz · 5 ms`, with the channels, the
    sample rate and the device's input latency. How much of it shows is *Diagnostics*, which
    follows Audio settings until set here: *Warnings* (the default) shows `Listening` alone while
    all is well and the numbers while input is lost, *Quiet* the state alone, *Verbose* the numbers
    always. When input is lost again within 10 s, it says `Dropouts` until 10 s pass without
    loss, and the badge names the cause and what to change, at every Diagnostics level. A single
    loss is counted (Counters) and logged, not shown. The causes:

    - *the graph can't keep up*: the flow ran behind the device for more than half a second.
      Make the graph lighter.
    - *Haywire was busy*: the device lost or skipped input while the program was busy. There is
      no setting for it.

    While its device is silent the status says `Reviving the device`, or `Not working` when the
    revive failed. Audio devices shows the counts of each device. The Counters setting holds
    the node's own counts as `lost=0 overflow=0 missed_ms=0 callback=C`, the last saying which
    callbacks record: C ones, which keep recording while Haywire is busy, or Python ones, through
    JACK or where the C library has no build. Promote it to config to show it on the card, or to
    an outlet to read it in the graph.

    Wired to a Device Out, the two devices run on two clocks that differ slightly; Device Out
    absorbs the difference.

    Inputs:
        start / stop: Begin or end recording
        callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

    Outputs:
        started / stopped: Control flow after the matching input
    """

    recording = bag(DeviceInSettings)

    def init(self) -> None:
        from haybale_audio.types.callback import AUDIO_CALLBACK
        from haybale_core.types import POOLED

        self.add(EXEC.as_inlet("start", label="Start"))
        self.add(EXEC.as_inlet("stop", label="Stop"))
        self.add(
            POOLED[AUDIO_CALLBACK].as_inlet(
                "callbacks", label="Subscribers", description="Connect to an Audio Event node."
            )
        )
        self.add(EXEC.as_outlet("started", label="Started"))
        self.add(EXEC.as_outlet("stopped", label="Stopped"))

    def post_init(self) -> None:
        self.hb_input: DeviceInput | None = None
        self.hb_pump: BlockPump | None = None
        self.hb_status_at = 0.0
        self.hb_counter_line: str | None = None
        """The Counters text last written, so an unchanged one is not written again."""
        self.hb_dropouts = DropoutWatch(what=lambda: f"Device In '{self.recording.device}'")
        self.hb_badge = AudioDeviceBadge(
            self,
            "input",
            lambda: str(self.recording.device),
            on_health=self.hb_health_changed,
            counters=self.hb_counters,
        )
        self.hb_badge.start()
        self.recording._subscribe_field("device", self.hb_device_changed)

    def on_assembly(self) -> tuple[bool, str | None]:
        self.hb_badge.refresh()
        return True, None

    def hb_device_changed(self, value: Any, old: Any) -> None:
        self.hb_badge.refresh()

    def hb_health_changed(self, health: DeviceHealth) -> None:
        # A silent device delivers no blocks, which would report it: say it here.
        device = getattr(self, "hb_input", None)
        if device is not None and device.waiting is None:
            shown = self.hb_dropouts.shown
            self.hb_say(silent_status(health) or status_text(device, shown, self.hb_diagnostics()))

    def hb_counters(self) -> dict[str, Any] | None:
        device = getattr(self, "hb_input", None)
        return counters(device) if device is not None else None

    def hb_diagnostics(self) -> Diagnostics:
        """How much the status says: the node's own Diagnostics, or Audio settings'."""
        return Diagnostics.coerce(self.recording.diagnostics)

    def hb_say(self, text: str) -> None:
        """Show ``text`` as the node's status, from any thread."""
        post_setting(self, self.recording, "status", text)

    def on_shutdown(self, context: ExecutionContext) -> None:
        self.hb_stop()

    def on_teardown(self) -> None:
        self.hb_stop()
        badge = getattr(self, "hb_badge", None)  # post_init() may never have run
        if badge is not None:
            badge.stop()

    def worker(self, context: ExecutionContext) -> str | None:
        if context.control_pin == "start":
            return self.hb_start(context)
        if context.control_pin == "stop":
            self.hb_stop()
            self.hb_say("Stopped")
            return "stopped"
        return None

    def hb_start(self, context: ExecutionContext) -> str | None:
        if self.hb_pump is not None and self.hb_pump.running:
            return "started"
        self.hb_stop()  # a recording that ended on its own may still hold its device
        self.hb_badge.refresh()
        if not (self.value("callbacks") or {}):
            self.hb_say("No subscriber: connect an Audio Event")
            return None
        try:
            channels = parse_channels(str(self.recording.channels))
        except Refusal as exc:
            self.hb_say(f"Error: {exc.message}")
            raise
        saved = str(self.recording.device)
        device = DeviceInput(
            sample_rate=_number(str(self.recording.sample_rate)),
            channels=channels,
            block_size=int(self.recording.block_size),
            lines=device_lines(),
            resolve=lambda: device_to_open("input", saved),
            on_wait=lambda reason: self.hb_say(f"Waiting for the device: {reason}"),
        )
        self.hb_input = device  # set first: a Line taken, then failing, is still given back
        self.hb_counter_line = None  # the counts start again: write them on the first report
        try:
            device.open()
        except Refusal as exc:  # the device cannot be used: say why on the card, and in the error
            self.hb_stop()
            self.hb_say(f"Error: {exc.message}")
            raise

        def deliver(block: AudioBlock, number: int, seconds: float) -> None:
            deliver_to_subscribers(context, self.value("callbacks"), block, number, seconds)
            self.hb_report(device)

        self.hb_pump = BlockPump(
            produce=device.read,
            deliver=deliver,
            on_end=lambda error: self.hb_on_end(device, error),
            paced=False,
        )
        self.hb_pump.start()
        if device.waiting is None:
            self.hb_say(status_text(device, None, self.hb_diagnostics()))
        return "started"

    def hb_report(self, device: DeviceInput) -> None:
        now = time.monotonic()
        if now - self.hb_status_at < STATUS_INTERVAL:
            return
        self.hb_status_at = now
        dropout = self.hb_dropouts.look(input_dropouts(device))
        self.hb_badge.set_hint(dropout.hint if dropout is not None else None)
        status = status_text(device, dropout, self.hb_diagnostics())
        self.hb_say(silent_status(self.hb_badge.health) or status)
        line = counter_line(device)
        if line != self.hb_counter_line:
            self.hb_counter_line = line
            post_setting(self, self.recording, "counters", line)

    def hb_on_end(self, device: DeviceInput, error: Exception | None) -> None:
        # The pump's thread, when the recording of ``device`` ends on its own: free the device now.
        if error is None:
            return
        device.close()
        self.hb_say(f"Error: {error}")
        # A device that went silent or away is a Refusal: shown in the error list all the same.
        report_failure(
            error, operation="Record from a sound device", refusals_fail=True, node_id=self.node_id
        )

    def hb_stop(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        device = getattr(self, "hb_input", None)
        if device is not None:
            device.close()  # ends the pump's wait for the next block
            self.hb_input = None
        pump = getattr(self, "hb_pump", None)
        if pump is not None:
            pump.stop()
            self.hb_pump = None
        watch, badge = getattr(self, "hb_dropouts", None), getattr(self, "hb_badge", None)
        if watch is not None and badge is not None:
            watch.reset()
            badge.set_hint(None)


def status_text(
    device: DeviceInput, dropout: Dropout | None = None, diagnostics: Diagnostics = Diagnostics.VERBOSE
) -> str:
    """Return the status of a recording ``device``: ``Listening · 2 ch · 48 kHz · 5 ms``.

    It starts with ``Dropouts`` instead of ``Listening`` while ``dropout`` is shown. ``diagnostics``
    leaves the numbers out: ``QUIET`` always, ``WARNINGS`` unless ``dropout`` is shown.
    """
    state = "Listening" if dropout is None else DROPOUTS
    if not diagnostics.shows(trouble=dropout is not None):
        return state
    latency_ms = device.latency * 1000
    return f"{state} · {_recorded(device)} · {rate_text(device.sample_rate)} · {latency_ms:.0f} ms"


def counters(device: DeviceInput) -> dict[str, Any]:
    """Return what a recording ``device`` counts, for Farmhand: its losses since it started, and its format.

    ``lost`` are blocks dropped because the flow ran behind, ``overflow`` the times the device lost
    input while the program was busy, ``missed_ms`` the input it skipped by its own clock.
    """
    return {
        "lost": device.lost,
        "overflow": device.overflows,
        "missed_ms": round(device.missed_seconds * 1000),
        "latency_ms": round(device.latency * 1000, 1),
        "channels": device.channels,
        "sample_rate": device.sample_rate,
        "block_size": device.block_size,
        "callback": callback_text(device),
        "waiting": device.waiting,
    }


def counter_line(device: DeviceInput) -> str:
    """Return the Counters text of a recording ``device``: ``lost=0 overflow=0 missed_ms=0 callback=C``."""
    counts: dict[str, int | str] = {
        "lost": device.lost,
        "overflow": device.overflows,
        "missed_ms": round(device.missed_seconds * 1000),
    }
    path = callback_text(device)
    if path is not None:
        counts["callback"] = path
    return counter_text(counts)


def callback_text(device: DeviceInput) -> str | None:
    """Say which callbacks record ``device``: ``C`` or ``Python``; ``None`` while it does not."""
    c_callback = device.c_callback
    if c_callback is None:
        return None
    return "C" if c_callback else "Python"


def _recorded(device: DeviceInput) -> str:
    """Say which channels ``device`` records: ``2 ch``, or ``ch 4–8 of 8`` for channels named."""
    if device.selected is None:
        return f"{device.channels} ch"
    return f"ch {channel_text(device.selected)} of {device.device_channels}"


def parse_channels(text: str) -> ChannelChoice:
    """Read the Channels setting: ``None`` for all, a count for the first ones, or the channels named.

    A bare number is a count (``2`` is channels 1 and 2); ranges and lists name channels counted
    from 1 (``4-8``, ``1,3``), returned counted from 0.

    Raises:
        Refusal: Text that is neither.
    """
    text = text.strip()
    if not text or text == _DEVICE_CHANNELS or text.lower().startswith("all"):
        return None
    if text.isdigit() and int(text) > 0:
        return int(text)
    channels: list[int] = []
    for part in text.replace("–", "-").replace(" ", "").split(","):
        first, dash, last = part.partition("-")
        last = last if dash else first
        if not (first.isdigit() and last.isdigit() and 1 <= int(first) <= int(last)):
            raise Refusal(
                f"Channels '{text}' names no channels: write a count (2), a range (4-8) or a list "
                f"(1,3), counted from 1."
            )
        channels += range(int(first) - 1, int(last))
    return tuple(channels)


def _number(text: str) -> int | None:
    """Return the number a choice names; ``None`` for the device's own value."""
    text = text.strip()
    return int(text) if text.isdigit() else None
