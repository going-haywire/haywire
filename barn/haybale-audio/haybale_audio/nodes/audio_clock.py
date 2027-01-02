"""Audio Clock — emits a silent block at a steady rate, to pace a mixer or any audio flow."""

from __future__ import annotations

from haybale_audio.emitter import BlockPump, deliver_to_subscribers, post_setting
from haybale_audio.value import AudioBlock
from haywire.api import (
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
    StoreStrategy,
    bag,
    node,
    setting,
)


class ClockSettings(NodeSettings):
    """The block rate the clock keeps. Applies on the next start."""

    sample_rate = setting[INT](
        48000,
        min=8000,
        max=192000,
        label="Sample Rate",
        category="Clock",
        description="Samples per second of the blocks.",
        promotable=Promotable.CONFIG,
    )
    block_size = setting[INT](
        256,
        min=16,
        max=8192,
        label="Block Size",
        category="Clock",
        description="Samples per block. 256 at 48 kHz is a block every 5.3 ms.",
        promotable=Promotable.CONFIG,
    )
    status = setting[STRING](
        "Idle",
        label="Status",
        category="Clock",
        description=(
            "What the clock does now: Idle, Running with the length of its blocks, No subscriber, "
            "Stopped, or Error. On the card by default; promote it to an outlet to read it in the "
            "graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        promote_default=PortType.CONFIG,
        store=StoreStrategy.NEVER,
    )


@node(
    label="Audio Clock",
    description="Emits a silent audio block at a steady rate",
    menu="audio/source",
    search_tags=["audio", "clock", "tick", "timer", "master", "pace", "emit"],
    node_type=NodeType.CONTROL,
)
class AudioClockNode(BaseNode):
    """Emits one silent single-channel block per period to every Audio Event listening.

    The blocks carry no sound: the clock is a metronome, and the Audio Event it feeds runs its flow
    once per beat.

    `Sample Rate` and `Block Size` set the period. 256 samples at 48 kHz is a block every 5.3 ms;
    smaller blocks lower the delay and raise the number of events per second.

    Use cases:

    - Pace a mixer. Wire the clock to an Audio Event and that event to an Audio Mixer, with
      `Block Ready` going to `Tick`. The mixer then makes one block per beat,
      in the clock's sample rate and block size, whatever the rates and block sizes of its inputs.
    - Keep an output fed. The mixer makes a block on every beat, silent while no input plays, so a
      Device Out behind it gets a steady stream and never waits for a source to start.
    - Give a flow a steady beat. A flow that makes its own sound, or a test signal, can hang on
      the clock's Audio Event.

    A single source straight into a Device Out or a Recorder needs no clock: the File Player and
    every other source paces itself.

    Inputs:
        start / stop: Begin or end the ticks
        callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

    Outputs:
        started / stopped: Control flow after the matching input
    """

    clock = bag(ClockSettings)

    def init(self) -> None:
        from haybale_audio.types.callback import AUDIO_CALLBACK
        from haybale_core.types import POOLED

        self.add(
            EXEC.as_inlet(
                "start",
                label="Start",
                description="Starts the beat; with no subscriber it only sets the status",
            )
        )
        self.add(EXEC.as_inlet("stop", label="Stop", description="Stops the beat"))
        self.add(
            POOLED[AUDIO_CALLBACK].as_inlet(
                "callbacks",
                label="Subscribers",
                description="Connect the Listen outlet of each Audio Event to pace",
            )
        )
        self.add(
            EXEC.as_outlet(
                "started",
                label="Started",
                description="Fires when the beat starts, also when already running",
            )
        )
        self.add(EXEC.as_outlet("stopped", label="Stopped", description="Fires after Stop"))

    def post_init(self) -> None:
        self.hb_pump: BlockPump | None = None

    def on_shutdown(self, context: ExecutionContext) -> None:
        self.hb_stop()

    def on_teardown(self) -> None:
        self.hb_stop()

    def worker(self, context: ExecutionContext) -> str | None:
        if context.control_pin == "start":
            return self.hb_start(context)
        if context.control_pin == "stop":
            self.hb_stop()
            post_setting(self, self.clock, "status", "Stopped")
            return "stopped"
        return None

    def hb_start(self, context: ExecutionContext) -> str | None:
        if self.hb_pump is not None and self.hb_pump.running:
            return "started"
        if not (self.value("callbacks") or {}):
            post_setting(self, self.clock, "status", "No subscriber")
            return None
        silence = AudioBlock.silence(1, int(self.clock.block_size), int(self.clock.sample_rate))
        self.hb_pump = BlockPump(
            produce=lambda: silence,
            deliver=lambda block, number, seconds: deliver_to_subscribers(
                context, self.value("callbacks"), block, number, seconds
            ),
            on_end=lambda error: post_setting(
                self, self.clock, "status", f"Error: {error}" if error else "Stopped"
            ),
        )
        self.hb_pump.start()
        post_setting(self, self.clock, "status", f"Running {silence.duration * 1000:.1f} ms blocks")
        return "started"

    def hb_stop(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        pump = getattr(self, "hb_pump", None)
        if pump is not None:
            pump.stop()
            self.hb_pump = None
