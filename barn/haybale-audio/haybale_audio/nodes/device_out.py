"""Device Out — plays the audio blocks of a flow on a sound device."""

from __future__ import annotations

import time
from typing import Any

from haybale_audio.emitter import STATUS_INTERVAL, set_status
from haybale_audio.io.device import DEFAULT_DEVICE, DeviceOutput
from haybale_audio.manager.badge import AudioDeviceBadge
from haybale_audio.manager.node_devices import device_menu, device_to_open, refreshed_device_menu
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
    Promotable,
    Refusal,
    StoreStrategy,
    bag,
    node,
    setting,
)


def _saved_device(bag: Any) -> str | None:
    return str(bag.device) if bag is not None else None


class DeviceOutSettings(NodeSettings):
    """Where and how the sound is played. Applies on the next start."""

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
    buffer_ms = setting[INT](
        300,
        min=0,
        max=1000,
        label="Device Buffer (ms)",
        category="Output",
        description=(
            "Audio the sound device holds ahead. It keeps playing when the program is busy for "
            "less than this, for example while a large graph loads, and delays the sound as much; 0 "
            "uses the device's default. On Linux it is at least two of PipeWire's periods: 43 ms at "
            "1024 frames and 48 kHz."
        ),
        promotable=Promotable.CONFIG,
    )
    prefill = setting[INT](
        8,
        min=1,
        max=64,
        label="Prefill",
        category="Output",
        description=(
            "Blocks queued before playback starts and kept queued. More blocks ride out longer "
            "stalls of the flow, with more delay. With the device's buffer they must hold one device "
            "period and about 20 ms more; the status says when they don't."
        ),
        promotable=Promotable.CONFIG,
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

    The first block opens the device at its own sample rate;
    blocks are converted to it, and a mono block plays on both speakers of a stereo device.

    The Device menu lists System default and the devices added in Audio devices. The graph saves
    the name the device has there, so on another machine it plays on the device added there under
    that name. A graph saved before devices were added names the sound card itself: it still plays
    on it, and the badge says to add it in Audio devices.

    A badge on the node says when its device does not work now: not plugged in, or not added on
    this machine. It follows the device while the graph is open, running or not.

    Playback starts once the prefill is queued and restarts after a stall. A producer clock that
    differs slightly from the device clock is absorbed by adjusting the conversion ratio.

    Crackling means the computer was too busy to feed the device in time. The status shows the
    queue in ms and the device's period, the frames it takes at once, as measured, then two counters:
    `stalls` are times the flow did not deliver blocks fast enough (raise Prefill), `late` are times
    the sound device ran dry because the program was busy longer than the Device Buffer (raise it).

    The device takes a whole period at once, so the queue and the Device Buffer must hold one period
    and about 20 ms of the flow's jitter, or playback stalls on every period; the status then ends in
    `raise Prefill`. On Linux the Device Buffer is at least two of PipeWire's periods, which holds it.

    A device that takes no audio for 2 s, or goes away, stops playback with an error on the status
    that says what to try. On Linux a device plugged in is listed at once, without a refresh.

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
        self.add(
            STRING.as_config(
                "status",
                default="Idle",
                label="Status",
                widget=LabelWidget.config(),
                store_strategy=StoreStrategy.NEVER,
            )
        )
        self.add(AUDIO_EXEC.as_outlet("next", label="Next"))
        self.add(INT.as_outlet("depth", label="Depth"))

    def post_init(self) -> None:
        self.hb_output: DeviceOutput | None = None
        self.hb_status_at = 0.0
        self.hb_badge = AudioDeviceBadge(self, "output", lambda: str(self.output.device))
        self.hb_badge.start()
        self.output._subscribe_field("device", self.hb_device_changed)

    def on_assembly(self) -> tuple[bool, str | None]:
        self.hb_badge.refresh()
        return True, None

    def hb_device_changed(self, value: Any, old: Any) -> None:
        self.hb_badge.refresh()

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
            set_status(self, "Stopped")
            return None
        if audio is None:
            raise ValueError("write needs an audio block")
        if self.hb_output is None:
            self.hb_badge.refresh()
            try:
                name = device_to_open("output", str(self.output.device))
            except Refusal as exc:
                set_status(self, f"Error: {exc.message}")
                raise
            self.hb_output = DeviceOutput(
                name,
                int(self.output.prefill),
                latency=int(self.output.buffer_ms) / 1000 or None,
            )
        try:
            self.hb_output.write(audio)
        except Refusal as exc:  # the device did not open: say why on the card, and in the error
            self.hb_close()
            set_status(self, f"Error: {exc.message}")
            raise
        if self.hb_output.error is not None:
            error = self.hb_output.error
            self.hb_close()
            if isinstance(error, Refusal):  # the device went silent or away: say so, as on open
                set_status(self, f"Error: {error.message}")
                raise error
            raise RuntimeError(f"the sound device failed: {error}") from error
        self.out("depth", self.hb_output.depth)
        now = time.monotonic()
        if now - self.hb_status_at >= STATUS_INTERVAL:
            self.hb_status_at = now
            set_status(self, status_text(self.hb_output))
        return "next"

    def hb_close(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        output = getattr(self, "hb_output", None)
        if output is not None:
            output.close()
            self.hb_output = None


def status_text(out: DeviceOutput) -> str:
    """Return the status line of a playing ``out``: its queue and period, and what went wrong."""
    period = str(out.period_frames) if out.period_frames else "–"
    text = (
        f"Playing {out.channels} ch at {out.sample_rate} Hz, queue {out.queue_ms:.0f} ms, period {period}, "
        f"stalls {out.underruns}, late {out.late_writes}, dropped {out.overruns}"
    )
    return f"{text} — raise Prefill" if out.queue_short else text
