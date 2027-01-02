"""Audio Mixer — sums several audio sources into one block per tick of a clock."""

from __future__ import annotations

import logging
import threading
import time

from haybale_audio.dsp.buffer import CATCH_UP_SECONDS, PullBuffer, Refill
from haybale_audio.dsp.mix import mix
from haybale_audio.emitter import RESYNC_AFTER, STATUS_INTERVAL, post_setting
from haybale_audio.io.device import START_SECONDS
from haybale_audio.manager.dropouts import DROPOUTS, Dropout, DropoutWatch
from haybale_audio.settings.audio_settings import AudioSettings
from haybale_audio.value import AudioBlock
from haywire.api import (
    ADD,
    BOOL,
    FLOAT,
    INT,
    STRING,
    BaseNode,
    ExecutionContext,
    LabelWidget,
    NodeSettings,
    NodeType,
    PortOrigin,
    PortType,
    Promotable,
    StoreStrategy,
    bag,
    node,
    setting,
)

logger = logging.getLogger(__name__)

_PREFIX = "in_"
#: Blocks an input holds between two ticks; about 1 s of 256-frame blocks at 48 kHz.
_INPUT_BLOCKS = 192
#: A wait between two ticks longer than this is logged.
LONG_WAIT = 0.05
#: Seconds between two debug lines of a playing mixer's numbers.
DEBUG_EVERY_S = 5.0
#: An input ran dry while it played: the mix played silence for it.
INPUT_DRY = Dropout(2, "dry", "Dropouts: an input of the Audio Mixer ran dry.")


class MixerSettings(NodeSettings):
    """How each input is buffered. Applies on the next start."""

    prefill = setting[INT](
        8,
        min=1,
        max=64,
        label="Prefill",
        category="Mixer",
        description=(
            "Blocks an input queues before it is mixed: the least it holds. After a wait for a tick "
            "longer than that, the input grows by itself, by Audio's Buffer growth at most."
        ),
        promotable=Promotable.CONFIG,
    )
    status = setting[STRING](
        "Idle",
        label="Status",
        category="Mixer",
        description=(
            "What the mixer does now, in one word: Idle, Playing, or Dropouts while an input runs dry "
            "twice within 10 s. On the card by default; promote it to an outlet to read it in the "
            "graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        promote_default=PortType.CONFIG,
        store=StoreStrategy.NEVER,
    )


@node(
    label="Audio Mixer",
    description="Sums several audio sources into one block per clock tick",
    menu="audio/mix",
    search_tags=["audio", "mixer", "mix", "sum", "gain", "mute", "combine", "bus"],
    node_type=NodeType.CONTROL,
)
class AudioMixerNode(BaseNode):
    """Mixes live sources that run on their own flows.

    Each source has its own input: connect its audio
    output to the open input at the bottom and it gets a `Gain` and a `Mute`; a new open input appears
    below. Removing an input from its pin menu removes its `Gain` and `Mute` with it.

    An input collects every block its source delivers, at the source's own pace, until the next tick.
    Wire an Audio Clock's Audio Event `Block Ready` to `Tick`. `Tick` is the moment to mix one block:
    each tick takes what every input collected and mixes one block per input. The block that triggered
    the tick sets the sample rate and block size of the output; it is not mixed in. The sources are the
    numbered inputs. Inputs at another sample rate or block size are converted, and a source clock that
    differs slightly from the tick clock is absorbed.

    An input is mixed once its prefill is queued, and again after a stall; until then it is silent. The
    sum is not limited, so loud sources can exceed ±1; the output has the most channels of any input, and
    a mono input plays on all of them. An input holds 192 blocks between two ticks (about a second of
    256-sample blocks at 48 kHz); when the ticks stop for longer, the oldest blocks are dropped and the
    log counts them.

    An input's buffer follows the load, as Device Out's does. When Haywire held the mixer, the
    clock's catch-up ticks may reach it before its source's catch-up: the input runs dry once, a
    dropout, then keeps the source's catch-up and plays a block and 20 ms more of silence first. It
    has grown by the wait, and waits as long play clean. A wait in the first second (the device
    opening) does not grow it. It grows by Audio's Buffer growth at most,
    stays grown until no wait as long came for Audio's Drain delay, then drains back to its prefill
    at Audio's Buffer drain; these apply from the next start. A wait over 0.5 s that the clock skips
    (an Audio Clock or a File Player as the tick) is skipped by every input too: a source that keeps
    its backlog, such as Device In, would otherwise play that much later for minutes. A second after
    such a skip, an input its source left more than two blocks below what it held plays silence until
    it holds that again: one short gap after the hold's own, in place of a dropout at the next wait.
    An input that runs dry with no wait (its source stopped) plays again at its prefill.

    The status is one word: Playing, Dropouts (an input ran dry twice within 10 s, and since), or
    Idle. The numbers go to the haybale-audio log: each dropout with the wait, what the input held
    and what it grew to; what a skip dropped, and the silence of a refill after it; and, at debug
    level, every input's numbers.

    Inputs:
        tick: Mix one block (wire it to the clock's Block Ready); the triggering block sets the output
        in_N: An input's audio, collected until the next tick
        gain_N / mute_N: An input's level and mute

    Outputs:
        next: Control flow after a block is mixed
        mixed: The mixed block
    """

    mixer = bag(MixerSettings)

    def init(self) -> None:
        from haybale_audio.types.audio import AUDIO
        from haybale_audio.types.audio_exec import AUDIO_EXEC

        self.add(
            AUDIO_EXEC.as_inlet(
                "tick",
                label="Tick",
                description="Mixes one block; the triggering block sets the output's rate and size",
            )
        )
        self.add(
            ADD[AUDIO].as_inlet(
                id=f"{_PREFIX}0",
                label="In 0",
                description="Connect a source's audio to add an input with its own Gain and Mute",
                on_connect="hb_resolve",
            )
        )
        self.add(AUDIO_EXEC.as_outlet("next", label="Next", description="Fires after each mixed block"))
        self.add(
            AUDIO.as_outlet(
                "mixed", label="Mixed", description="The sum of the unmuted inputs, not limited to ±1"
            )
        )

    def post_init(self) -> None:
        self.hb_lock = threading.Lock()
        self.hb_buffers: dict[int, PullBuffer] = {}
        self.hb_status_at = 0.0
        self.hb_tick_at = 0.0
        self.hb_started = 0.0  # when the first tick came; log lines show the time since
        self.hb_tick_gap = 0.0  # longest wait between two ticks, in seconds
        self.hb_dropped = 0  # blocks the inputs dropped since the start
        self.hb_long_wait = 0.0
        """The wait before the last tick, where it was over ``RESYNC_AFTER``: the clock may skip it."""
        self.hb_skip: tuple[float, float, dict[int, int]] | None = None
        """A skip not yet logged: when, the wait skipped, and each input's ``skipped`` before it."""
        self.hb_refills: dict[int, Refill | None] = {}
        """The refill of each input the log last named."""
        self.hb_grown: dict[int, bool] = {}
        """Whether each input was grown at the last tick."""
        self.hb_debug_at = 0.0
        self.hb_status: str | None = None
        """The status last written, so an unchanged one is not written again."""
        self.hb_audio = AudioSettings()
        """Audio's settings: how far an input grows, and how it drains."""
        self.hb_watch = DropoutWatch(log=False)  # the mixer logs its dropouts with their numbers
        self._upgrade_saved_inputs()

    def hb_resolve(self, port, edge_wrapper) -> None:
        """Turn the open input into an audio input with its pins and add a new open one below it."""
        from haybale_audio.types.audio import AUDIO

        if port.type_cls is None or not issubclass(port.type_cls, ADD):
            return  # already resolved; the callback fires again whenever the edge is re-linked

        index = int(port.id[len(_PREFIX) :])
        self._collecting_input(index)
        owned = {"origin": PortOrigin.RESOLVED, "owner": port.id}
        self.add(
            FLOAT.as_inlet(
                f"gain_{index}",
                label=f"Gain {index}",
                description=f"Factor In {index} is scaled by; 1 leaves it unchanged",
                default=1.0,
                **owned,
            )
        )
        self.add(
            BOOL.as_inlet(
                f"mute_{index}",
                label=f"Mute {index}",
                description=f"Leaves In {index} out of the mix while on",
                default=False,
                **owned,
            )
        )
        # Indices are never reused: a port id is part of the id of every edge attached to it.
        next_index = max(self._indices()) + 1
        self.add(
            ADD[AUDIO].as_inlet(
                id=f"{_PREFIX}{next_index}",
                label=f"In {next_index}",
                description="Connect a source's audio to add an input with its own Gain and Mute",
                on_connect="hb_resolve",
            )
        )

    def on_shutdown(self, context: ExecutionContext) -> None:
        self.hb_reset()

    def on_teardown(self) -> None:
        self.hb_reset()

    def worker(self, context: ExecutionContext) -> str | None:
        if context.control_pin == "tick":
            return self.hb_tick(self._trigger_block(context))
        return None

    def hb_tick(self, clock: AudioBlock) -> str:
        rate, frames = clock.sample_rate, clock.frames
        now = time.monotonic()
        with self.hb_lock:
            waited = now - self.hb_tick_at if self.hb_tick_at else 0.0
            if waited > LONG_WAIT:
                logger.warning(
                    "Audio Mixer: waited %.0f ms for a tick at %.1f s", waited * 1000, now - self.hb_started
                )
            if not self.hb_tick_at:
                self.hb_started = now
            self.hb_tick_at = now
            self.hb_tick_gap = max(self.hb_tick_gap, waited)
            skipped = self._clock_skipped(now, waited, frames / rate)
            # A wait of two blocks or more is a hold. Within the first second it is the start's own:
            # the first block took the device's Line (Device Out's START_SECONDS), which no later wait
            # repeats, so the inputs do not grow by it.
            hold = waited > 2 * frames / rate and now - self.hb_started >= START_SECONDS
            for buffer in self.hb_buffers.values():
                if skipped:  # the wait before the last tick; this tick's own comes after
                    buffer.skip()
                if hold:
                    buffer.note_wait(waited)
            for index in self._inputs():
                batch = self.drain(f"{_PREFIX}{index}")
                if batch.dropped:
                    self.hb_dropped += batch.dropped
                    logger.warning(
                        "Audio Mixer In %d: dropped %d blocks: no tick came to take them",
                        index,
                        batch.dropped,
                    )
                for block in batch:
                    self._buffer(index, block, rate).write(block)
            buffers = dict(self.hb_buffers)
        pulled = {index: buf.read(frames) for index, buf in buffers.items()}
        channels = max((b.channels for b in buffers.values()), default=clock.channels)
        parts = [
            (data, self._gain(index))
            for index, data in pulled.items()
            if data is not None and not self.value(f"mute_{index}")
        ]
        self.out("mixed", AudioBlock(mix(parts, channels, frames), rate))
        self._log_inputs(buffers)
        now = time.monotonic()
        if now - self.hb_status_at >= STATUS_INTERVAL:
            self.hb_status_at = now
            self._report(buffers, now)
        return "next"

    def _clock_skipped(self, now: float, waited: float, block: float) -> bool:
        """Return whether the tick clock skipped the wait before the last tick: this one came at its pace.

        A clock more than ``RESYNC_AFTER`` behind (an Audio Clock, a File Player) skips what it owes
        and ticks at its pace again; a Device In ticks what it owes back to back. Call with
        ``hb_lock`` held.
        """
        long_wait, self.hb_long_wait = self.hb_long_wait, waited if waited > RESYNC_AFTER else 0.0
        if not long_wait or waited < block / 2:
            return False
        self.hb_skip = (now, long_wait, {index: b.skipped for index, b in self.hb_buffers.items()})
        return True

    def _log_inputs(self, buffers: dict[int, PullBuffer]) -> None:
        """Log each input that played again after it ran dry, and each that is back at its prefill."""
        for index, buffer in buffers.items():
            refill = buffer.last_refill
            if refill is not None and refill is not self.hb_refills.get(index):
                self.hb_refills[index] = refill
                if refill.below:
                    logger.warning("Audio Mixer In %d: %s", index, refill_text(buffer, refill))
                elif refill.wait:
                    logger.warning("Audio Mixer In %d: %s", index, dropout_text(buffer, refill))
                else:
                    logger.info(
                        "Audio Mixer In %d: ran dry and plays again at its prefill after %d[ms] of silence",
                        index,
                        _ms(refill.silent, buffer),
                    )
            grown, was = buffer.grown, self.hb_grown.get(index, False)
            self.hb_grown[index] = grown
            if was and not grown:
                logger.info(
                    "Audio Mixer In %d: back at its prefill: %d[ms]", index, _ms(buffer.target, buffer)
                )

    def _report(self, buffers: dict[int, PullBuffer], now: float) -> None:
        """Show the state as one word, log what a skip dropped, and the numbers at debug level."""
        skip = self.hb_skip
        if skip is not None and now - skip[0] >= CATCH_UP_SECONDS:
            self.hb_skip = None
            at, wait, before = skip
            for index, buffer in buffers.items():
                dropped = buffer.skipped - before.get(index, 0)
                if dropped:
                    logger.warning(
                        "Audio Mixer In %d: skipped %d[ms] of its source's catch-up: the tick clock "
                        "skipped a wait of %d[ms]",
                        index,
                        _ms(dropped, buffer),
                        round(wait * 1000),
                    )
        shown = self.hb_watch.look({INPUT_DRY: sum(b.restarts for b in buffers.values())})
        playing = sum(1 for b in buffers.values() if b.playing)
        self._say(DROPOUTS if shown is not None else "Playing" if playing else "Idle")
        if now - self.hb_debug_at >= DEBUG_EVERY_S and logger.isEnabledFor(logging.DEBUG):
            self.hb_debug_at = now
            logger.debug(
                "Audio Mixer: %d of %d inputs playing, dropped %d blocks, longest wait for a tick "
                "%d[ms]; %s",
                playing,
                len(buffers),
                self.hb_dropped,
                round(self.hb_tick_gap * 1000),
                "; ".join(f"In {index} {numbers_text(b)}" for index, b in buffers.items()),
            )

    def _say(self, text: str) -> None:
        """Show ``text`` as the status, from any thread; an unchanged one is not written again."""
        if text != self.hb_status:
            self.hb_status = text
            post_setting(self, self.mixer, "status", text)

    def hb_reset(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        lock = getattr(self, "hb_lock", None)
        if lock is None:
            return
        with lock:
            for index in self._inputs():
                self.drain(f"{_PREFIX}{index}")  # blocks from before the stop must not play after a start
            self.hb_buffers.clear()
            self.hb_tick_at = self.hb_started = 0.0
            self.hb_tick_gap = self.hb_long_wait = 0.0
            self.hb_dropped = 0
            self.hb_skip = None
            self.hb_refills.clear()
            self.hb_grown.clear()
            self.hb_watch.reset()
        if self.hb_status not in (None, "Idle"):
            self._say("Idle")

    def _buffer(self, index: int, first: AudioBlock, rate: int) -> PullBuffer:
        """Return the input's buffer at the output *rate*, created from its first block.

        Call with ``hb_lock`` held.
        """
        buffer = self.hb_buffers.get(index)
        if buffer is None:
            audio = self.hb_audio
            buffer = PullBuffer(
                rate,
                first.channels,
                max(1, round(first.frames * rate / first.sample_rate)),
                int(self.mixer.prefill),
                growth=audio.buffer_growth_ms / 1000,
                drain_speed=audio.buffer_drain_ms_s / 1000,
                drain_delay=float(audio.drain_delay_s),
            )
            self.hb_buffers[index] = buffer
        return buffer

    @staticmethod
    def _trigger_block(context: ExecutionContext) -> AudioBlock:
        """Return the block of the audio event that started this flow."""
        payload = context.trigger.payload if context.trigger else None
        block = payload.get("audio") if isinstance(payload, dict) else None
        if not isinstance(block, AudioBlock):
            raise ValueError("tick needs a flow started by an audio event")
        return block

    def _collecting_input(self, index: int) -> None:
        """Make input *index* one that collects blocks until the next tick, removing its `Write` pin."""
        from haybale_audio.types.audio import AUDIO
        from haybale_core.types import DRAIN

        port_id = f"{_PREFIX}{index}"
        with self.rejig(include=[port_id, f"write_{index}"]):
            self.add(
                DRAIN[AUDIO].as_inlet(
                    id=port_id,
                    label=f"In {index}",
                    description="Audio from one source, collected until the next Tick",
                    origin=PortOrigin.RESOLVED,
                    default={"max_len": _INPUT_BLOCKS},
                )
            )

    def _upgrade_saved_inputs(self) -> None:
        """Bring saved inputs up to date.

        Rebuilds an input that is a plain audio input with a `Write` pin, or holds another size, and
        makes each input own its `Gain` and `Mute`.
        """
        for port in list(self.get_all_ports()):
            if not (port.id.startswith(_PREFIX) and port.origin is PortOrigin.RESOLVED):
                continue
            index = int(port.id[len(_PREFIX) :])
            if not port.queues_values or getattr(port.data, "max_len", None) != _INPUT_BLOCKS:
                self._collecting_input(index)
            for control in (f"gain_{index}", f"mute_{index}"):
                saved = self.ports.get(control)
                if saved is not None and saved.owner is None:
                    # In place: the value, the order and the edges stay as saved.
                    saved.origin = PortOrigin.RESOLVED
                    saved.owner = port.id

    def _gain(self, index: int) -> float:
        gain = self.value(f"gain_{index}")
        return 1.0 if gain is None else float(gain)

    def _indices(self) -> list[int]:
        return [int(p.id[len(_PREFIX) :]) for p in self.get_all_ports() if p.id.startswith(_PREFIX)]

    def _inputs(self) -> list[int]:
        """Return the indices of the connected inputs: those that collect blocks."""
        return [
            int(p.id[len(_PREFIX) :])
            for p in self.get_all_ports()
            if p.id.startswith(_PREFIX) and p.queues_values
        ]


def _ms(frames: int, buffer: PullBuffer) -> int:
    return round(frames * 1000 / buffer.sample_rate)


def dropout_text(buffer: PullBuffer, refill: Refill) -> str:
    """Return a mixer input's dropout after a wait for a tick, for the log.

    ``75[ms] of silence: it ran dry after a wait of 88[ms] for a tick; it held 43[ms]. It grew to
    114[ms]``; with no growth (Audio's Buffer growth 0), that it plays at its prefill again.
    """
    text = (
        f"{_ms(refill.silent, buffer)}[ms] of silence: it ran dry after a wait of "
        f"{_ms(refill.wait, buffer)}[ms] for a tick; it held {_ms(refill.held, buffer)}[ms]."
    )
    if buffer.ceiling <= buffer.target:
        return f"{text} Buffer growth 0: it plays at its prefill of {_ms(refill.kept, buffer)}[ms] again."
    return f"{text} It grew to {_ms(refill.kept, buffer)}[ms]."


def refill_text(buffer: PullBuffer, refill: Refill) -> str:
    """Return a mixer input's refill at the end of a skip's window, for the log.

    ``27[ms] of silence to refill it: a second after the tick clock skipped a wait, it stood 21[ms]
    below its 43[ms]``.
    """
    return (
        f"{_ms(refill.silent, buffer)}[ms] of silence to refill it: a second after the tick clock "
        f"skipped a wait, it stood {_ms(refill.below, buffer)}[ms] below its {_ms(refill.kept, buffer)}[ms]"
    )


def numbers_text(buffer: PullBuffer) -> str:
    """Return a mixer input's numbers for the debug log.

    ``holds 43[ms] held=43[ms] dry=0 skipped=0[ms] refilled=0[ms]``.
    """
    return (
        f"holds {_ms(buffer.depth, buffer)}[ms] held={_ms(buffer.held, buffer)}[ms] "
        f"dry={buffer.restarts} skipped={_ms(buffer.skipped, buffer)}[ms] "
        f"refilled={_ms(buffer.refilled, buffer)}[ms]"
    )
