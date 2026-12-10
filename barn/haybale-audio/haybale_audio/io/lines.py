"""Lines: one open stream per sound device and direction, shared by every node that uses the device.

A Line opens with its first user and closes after the last one leaves, plus the grace period,
so a graph restart keeps the device open. The last user to leave stops the stream at once, and
the next one starts it again: through the grace period the device is open but takes and delivers
nothing, so no callback of the stream needs the interpreter while the program holds it for long
(a run's stop collects all garbage). It opens all of the device's channels at the device's
own rate (the sound server's, through JACK); each user picks its channels, converts and
reblocks for itself, on its own thread.

- ``OutputLine``: each user writes into a ring of its own (``OutputLine.ring``), and the stream's
  callback plays the sum of the rings, so two Device Outs on one device play together. The ring is
  the only buffer between a user and the device. A thread of the Line's own only watches: the
  stream, and each user's ring (``OutputUser.look``).
- ``InputLine``: the device's callback, or the stream's reader thread where the callback is C's
  (``rt_streams``), copies each block once and hands that copy to every user
  (``InputUser.put``); a thread of its own watches the stream. When an output Line opens on the
  same device, the input Line opens its own stream again if it stops (Core Audio stops a running
  input whose device buffer the output changes, #343).

Each Line's thread reports the Line ``silent`` once the device takes or delivers no audio for
``NO_AUDIO_SECONDS``, and ``working`` again when it does. A Line whose stream the sound system
ends (the device unplugged, the server stopped) closes, and a closed Line never opens again:
its users take a Line again (``Lines.take_output``, ``Lines.take_input``) once the device is back.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

import numpy as np

from haybale_audio.io.devices import Kind
from haybale_audio.io.hold_watch import HoldWatch
from haybale_audio.io.meter import PeakMeter
from haybale_audio.io.streams import InputBackend, InputStream, OutputBackend, OutputRing, OutputStream
from haywire.api import Refusal

logger = logging.getLogger(__name__)

#: Frames of each block an input Line asks the device for; its users reblock to their own size.
LINE_BLOCK = 256
#: Seconds between a Line's looks at its stream, and an output Line's at its users' rings. The C
#: callback cannot call into Python, so Python looks: a ring that ran dry raises a flag that stays
#: up until read and its silence is counted in C, so a slower look misses no dropout but merges
#: those between two looks; a stall shows after ``STALL_LOOKS`` looks (0.2 s); the rate
#: controller, with its 20 s time constant, steers well on 10 readings a second; a failed device
#: is noticed within one look. 10 wake-ups a second per open device cost next to nothing (#446).
WATCH_SECONDS = 0.1
#: Seconds a running device may deliver, or take, no audio before its Line is silent.
NO_AUDIO_SECONDS = 2.0
#: Seconds an input Line watches for its stream stopping after an output opened on its device.
OUTPUT_OPENED_WATCH_SECONDS = 1.0
#: Seconds without input, in that watch, after which the input has stopped and is opened again.
STOPPED_SECONDS = 0.25

#: A Line's key: its direction and the device it opened (a name, an index, ``None`` the default).
LineKey = tuple[Kind, str | int | None]


class DeviceAbsent(Refusal):
    """The device a user names is not there now: it waits, and takes a Line once it is back."""


class LineClosed(RuntimeError):
    """The Line closed before the user was counted; ``Lines`` opens a new one."""


class OutputUser(Protocol):
    """What an ``OutputLine`` asks each of its users, on the Line's watch thread."""

    def look(self) -> int:
        """Read the user's ring (``OutputRing.counts``); return its new dropouts since the last look.

        Every ``WATCH_SECONDS``, while the Line plays; it must not wait on the user's writer.
        """
        ...


class InputUser(Protocol):
    """What an ``InputLine`` hands each block to, on the device's thread."""

    def put(self, data: np.ndarray) -> None:
        """Take ``data`` (channels, frames), shared with the other users: never change it, never wait."""
        ...


def device_text(kind: Kind, device: str | int | None) -> str:
    """Name the ``kind`` device for a message: ``the default input device``, ``the output device 'X'``."""
    return f"the default {kind} device" if device is None else f"the {kind} device '{device}'"


def silence_advice(kind: Kind) -> str:
    """Say what to try for a ``kind`` device that runs but delivers or takes no audio."""
    if sys.platform.startswith("linux"):
        node = "source" if kind == "input" else "sink"
        return (
            "Is it plugged in? PipeWire sometimes leaves a USB device silent after it is plugged in "
            f"again: suspend and resume it (pactl suspend-{node} <name> 1, then 0; pactl list "
            f"{node}s short names it), or switch the card's profile off and on again (pavucontrol, "
            "Configuration)."
        )
    return "Is it plugged in, and not taken by another program?"


class Line:
    """One open stream of a device in one direction, counted by its users.

    ``open`` opens the stream; ``Lines`` calls it once, before the first user. The last user to
    leave stops the stream (``paused``) and starts the grace period (``grace_s``, read then); a
    user that comes within it starts the stream again. ``on_changed`` is called, without a lock
    held, when the Line opens, pauses, plays again, first runs, goes silent or works again, and
    closes;
    ``on_closed`` once, when it closes, before its stream is closed.
    """

    kind: Kind

    def __init__(self, key: LineKey, grace_s: Callable[[], float]) -> None:
        self.key = key
        self.device = key[1]
        self._grace_s = grace_s
        self._lock = threading.Lock()
        self._transition = threading.RLock()
        """Held while a user is counted and the stream stops or starts for it, and while the stream
        closes, so neither crosses the other. Taken before ``_lock``, never with ``Lines``' lock."""
        self._users: tuple[object, ...] = ()
        self._timer: threading.Timer | None = None
        self._closed = False
        self.paused = False
        """Whether the stream is stopped for the grace period: no user, the device takes or delivers
        nothing."""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.sample_rate = 0
        """The stream's sample rate: the device's own, or the sound server's."""
        self.channels = 0
        """Every channel the device has in this direction."""
        self.failure: str | None = None
        """Why the sound system ended the stream, once it has."""
        self.silent = False
        """Whether the device has delivered or taken no audio for ``NO_AUDIO_SECONDS``."""
        self.cycled = False
        """Whether the device has delivered or taken audio since the Line opened: a Line that just
        opened is not yet ``silent``, but not shown to work either."""
        self.meter = PeakMeter(1)
        """Each channel's peak of what the Line records or plays, for the Audio Devices editor's
        meters; made for the device's channels when the Line opens."""
        self.on_changed: Callable[[Line], None] | None = None
        self.on_closed: Callable[[Line], None] | None = None

    @property
    def closed(self) -> bool:
        """True once the Line closed; it never opens again."""
        return self._closed

    @property
    def users(self) -> int:
        return len(self._users)

    @property
    def what(self) -> str:
        """The device, as messages name it."""
        return device_text(self.kind, self.device)

    @property
    def lost_text(self) -> str:
        """Say why a closed Line's users lost the device: ``Lost the input device 'X': ….``."""
        return f"Lost {self.what}: {self.failure or 'it closed'}."

    def open(self) -> None:
        """Open and start the stream.

        Raises:
            Refusal: The device does not open (the sound system says why).
        """
        raise NotImplementedError

    def add_user(self, user: object) -> None:
        """Count ``user``; it is handed audio (or asked for it) from now on.

        The first user after a pause starts the stream again.

        Raises:
            LineClosed: The Line closed meanwhile, or its stream did not start again (the device
                went away in the grace period, or the sound server stopped).
        """
        failed: Exception | None = None
        resumed = False
        with self._transition:
            with self._lock:
                if self._closed:
                    raise LineClosed(self.what)
                if self._timer is not None:
                    self._timer.cancel()
                    self._timer = None
                if user not in self._users:
                    self._users = (*self._users, user)
            if self.paused:
                try:
                    self._resume()
                    self.paused, resumed = False, True
                except Exception as exc:
                    # Boundary: the sound system. The Line closes; the user takes a new one.
                    logger.info("%s did not start again: %s", self.what, exc)
                    self.failure = f"it did not start again: {exc}"
                    failed = exc
        if failed is not None:
            self.close()
            raise LineClosed(self.what) from failed
        if resumed:
            self._notify()

    def remove_user(self, user: object) -> None:
        """Stop counting ``user``. An unknown user is ignored.

        The last one stops the stream at once and starts the grace period; without one the Line
        closes at once.
        """
        close_now = paused = False
        with self._transition:
            with self._lock:
                if user not in self._users:
                    return
                self._users = tuple(u for u in self._users if u is not user)
                last = not self._users and not self._closed
                if last:
                    grace = max(0.0, float(self._grace_s()))
                    if grace == 0:
                        close_now = True
                    else:
                        self._timer = threading.Timer(grace, self._close_if_unused)
                        self._timer.daemon = True
                        self._timer.start()
            if last and not close_now:
                try:
                    self._pause()
                    self.paused = paused = True
                except Exception as exc:
                    # Boundary: the sound system. A stream that does not stop is closed instead.
                    logger.info("%s did not stop: %s", self.what, exc)
                    close_now = True
        if close_now:
            self._close_if_unused()
        elif paused:
            self._notify()

    def close(self) -> None:
        """Close at once, whatever the users (the state is disabled, or the stream ended)."""
        self._finish(only_if_unused=False)

    def _close_if_unused(self) -> None:
        self._finish(only_if_unused=True)

    def _finish(self, *, only_if_unused: bool) -> None:
        with self._lock:
            if self._closed or (only_if_unused and self._users):
                return
            self._closed = True
            self._users = ()
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        # Forgotten first, so a user arriving while the stream closes gets a new Line.
        if self.on_closed is not None:
            self.on_closed(self)
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._transition:
            self._close_stream()
        self._notify()

    def _pause(self) -> None:
        """Stop the stream for the grace period; the device keeps no audio of before."""
        raise NotImplementedError

    def _resume(self) -> None:
        """Start the stream stopped by ``_pause`` again."""
        raise NotImplementedError

    def _close_stream(self) -> None:
        raise NotImplementedError

    def _set_silent(self, silent: bool) -> None:
        if silent != self.silent:
            self.silent = silent
            self._notify()

    def _notify(self) -> None:
        if self.on_changed is not None:
            self.on_changed(self)

    def _ran(self) -> None:
        """The device delivered or took audio: it works, and has run since the Line opened."""
        first, self.cycled = not self.cycled, True
        if self.silent:
            self._set_silent(False)
        elif first:
            self._notify()

    def _start_thread(self, target: Callable[[], None], name: str) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=target, name=name, daemon=True)
        self._thread.start()


class OutputLine(Line):
    """An output stream that plays the sum of its users' rings.

    Each user takes a ring of its own (``ring``), fills it, and has it played (``play``); the
    stream's callback adds up the rings at every device period, on the device's thread. A thread
    of the Line's own looks at the stream every ``WATCH_SECONDS``: whether the sound system ended
    it, whether the device takes audio, and each user's ring (``OutputUser.look``), whose dropouts
    it counts in ``dropouts``. Users note what they write in the Line's ``meter``.
    """

    kind: Kind = "output"

    def __init__(
        self,
        key: LineKey,
        backend: OutputBackend,
        grace_s: Callable[[], float],
        latency: float | None = None,
    ) -> None:
        super().__init__(key, grace_s)
        self._backend = backend
        self.latency = latency
        """The Minimum latency asked for, in seconds; ``None`` for as little as the device allows."""
        self._stream: OutputStream | None = None
        self.dropouts = 0
        """Times a user's ring ran dry while it played, since the Line opened."""
        self._failed_looks: set[int] = set()
        self._audio_at = 0.0
        """When the device last took audio (monotonic)."""

    @property
    def period_frames(self) -> int:
        """Frames of the device's last period; 0 until it played one, and once closed."""
        stream = self._stream
        return stream.period_frames if stream is not None else 0

    @property
    def device_latency(self) -> float:
        """Seconds from the rings to the device's output; 0 once closed."""
        stream = self._stream
        return stream.latency if stream is not None else 0.0

    @property
    def holds_buffer(self) -> bool:
        """Whether the stream holds the Minimum latency beyond the rings (``OutputStream.holds_buffer``)."""
        stream = self._stream
        return stream is not None and stream.holds_buffer

    def open(self) -> None:
        rate, channels = self._backend.device_info(self.device)
        self.sample_rate, self.channels = rate, max(1, channels)
        self.meter = PeakMeter(self.channels)
        stream = self._backend.open(self.device, rate, self.channels, self.latency)
        self._stream = stream
        self._audio_at = time.monotonic()
        stream.start()
        logger.info(
            "Opened %s: %d ch at %g kHz, its own latency %.1f ms",
            self.what,
            self.channels,
            rate / 1000,
            1000 * stream.latency,
        )
        self._start_thread(lambda: self._watch(stream), "audio-out-line")

    def ring(self, frames: int) -> OutputRing:
        """Return a new ring of ``frames`` frames of the Line's channels for a user; it plays after ``play``.

        Raises:
            LineClosed: The Line closed.
            MemoryError: The ring cannot be made.
        """
        with self._transition:
            stream = self._stream
            if stream is None or self._closed:
                raise LineClosed(self.what)
            return stream.ring(frames)

    def play(self, ring: OutputRing) -> None:
        """Add ``ring`` to the sum the device plays, from its next period on.

        Raises:
            RuntimeError: The device plays as many rings as it can.
        """
        with self._transition:
            stream = self._stream
            if stream is not None:
                stream.play(ring)

    def pause(self, ring: OutputRing) -> None:
        """Take ``ring`` out of the sum and empty it; ``play`` adds it again."""
        with self._transition:
            stream = self._stream
            if stream is not None:
                stream.pause(ring)

    def drop(self, ring: OutputRing) -> None:
        """Take ``ring`` out of the sum for good; a closed Line has dropped it already."""
        with self._transition:
            stream = self._stream
            if stream is not None:
                stream.drop(ring)

    def _watch(self, stream: OutputStream) -> None:
        delivered = stream.delivered
        while not self._stop.wait(WATCH_SECONDS):
            if stream.failure is not None:
                self.failure = stream.failure
                logger.info("Playing on %s ended: %s", self.what, self.failure)
                self.close()
                return
            if self.paused:
                delivered = stream.delivered
                self._audio_at = time.monotonic()
                continue  # paused, the device takes nothing on purpose
            now = time.monotonic()
            taken = stream.delivered
            if taken > delivered:
                self._audio_at = now
                self._ran()
            elif now - self._audio_at > NO_AUDIO_SECONDS:
                self._set_silent(True)
            delivered = taken
            self._look_at_users()

    def _look_at_users(self) -> None:
        for user in self._users:
            try:
                self.dropouts += user.look()  # type: ignore[attr-defined]  # users are OutputUsers
            except Exception:
                # Boundary: the Line's watch. One user's failure must not stop the watch.
                if id(user) not in self._failed_looks:
                    self._failed_looks.add(id(user))
                    logger.exception("a user of %s failed; later failures are not logged", self.what)

    def _pause(self) -> None:
        stream = self._stream
        if stream is not None:
            stream.stop()

    def _resume(self) -> None:
        stream = self._stream
        if stream is None:
            raise LineClosed(self.what)
        stream.start()

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            if not self.paused:
                stream.stop()
            stream.close()
        except Exception:
            # Teardown: a stream whose device is gone may not close cleanly; it is dropped.
            logger.debug("closing %s failed", self.what, exc_info=True)


class InputLine(Line):
    """An input stream whose blocks every user gets, copied once on the device's thread.

    The callback only records the time and the lost input, copies the block, folds the copy's peaks
    into the meter and puts the copy in each user's queue: it never waits on the rest of the
    program.
    """

    kind: Kind = "input"

    def __init__(self, key: LineKey, backend: InputBackend, grace_s: Callable[[], float]) -> None:
        super().__init__(key, grace_s)
        self._backend = backend
        self._stream: InputStream | None = None
        self._audio_at = 0.0
        self.overflows = 0
        """Times the device itself lost input because the program held the interpreter too long."""
        self.missed_frames = 0
        """Input frames the device never delivered, counted by the sound system from its clock."""
        self.gaps = 0
        """Times the device skipped input (``missed_frames``)."""
        self.block_frames = 0
        """Frames of the last block the device delivered."""
        self._blocks = 0
        self._watch_stop_until = 0.0
        """Until when (monotonic) the stream is opened again if it stops: an output just opened."""
        self._gap_from: float | None = None
        """When the stream opened again in place last delivered; its next block counts the gap."""
        self._delivered: int | None = None
        """The stream's ``delivered`` at the watch's last look, where the callback is C's."""
        self.c_callback = False
        """Whether the stream's callback is C's (``rt_streams``) rather than Python's."""

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback; 0 once closed."""
        stream = self._stream
        return float(stream.latency) if stream is not None else 0.0

    def open(self) -> None:
        rate, channels = self._backend.device_info(self.device)
        self.sample_rate, self.channels = rate, max(1, channels)
        self.meter = PeakMeter(self.channels)
        stream = self._backend.open(self.device, rate, self.channels, LINE_BLOCK, self._on_audio)
        self._stream = stream
        self.c_callback = stream.delivered is not None
        self._audio_at = time.monotonic()
        stream.start()
        logger.info(
            "Opened %s: %d ch at %g kHz, its own latency %.1f ms, %s callback",
            self.what,
            self.channels,
            rate / 1000,
            1000 * float(stream.latency),
            "C" if self.c_callback else "Python",
        )
        self._start_thread(self._watch, "audio-in-line")

    def output_opened(self) -> None:
        """An output Line opened on this device: open the stream again if it stops in the next moment.

        Core Audio stops a running input when a second stream on its device sets another device
        buffer size (AUHAL -50); only a new stream delivers again. The watch opens it again in
        place, for the same users, once the input has been quiet for ``STOPPED_SECONDS`` within
        ``OUTPUT_OPENED_WATCH_SECONDS``.
        """
        self._watch_stop_until = time.monotonic() + OUTPUT_OPENED_WATCH_SECONDS

    def _on_audio(self, data: np.ndarray, overflowed: bool, missed: int) -> None:
        # The device's thread, at every block: one copy, and a put per user that never waits.
        now = time.monotonic()
        gap_from, self._gap_from = self._gap_from, None
        if gap_from is not None and self.sample_rate:
            # The first block of a stream opened again in place: what the device delivered nothing
            # for, less this block's own frames, is input lost.
            missed += max(0, round((now - gap_from) * self.sample_rate) - data.shape[0])
        self._audio_at = now
        self._blocks += 1
        if overflowed:
            self.overflows += 1
        if missed:
            self.missed_frames += missed
            self.gaps += 1
        self.block_frames = data.shape[0]
        users = self._users
        if users:
            planar = data.T.copy()
            self.meter.note(planar)
            for user in users:
                user.put(planar)  # type: ignore[attr-defined]  # users are InputUsers

    def _watch(self) -> None:
        while not self._stop.wait(WATCH_SECONDS):
            stream = self._stream
            if stream is not None and stream.failure is not None:
                self.failure = stream.failure
                logger.info("Recording from %s ended: %s", self.what, self.failure)
                self.close()
                return
            if self.paused:
                continue  # paused, the device delivers nothing on purpose
            now = time.monotonic()
            self._note_delivered(stream, now)
            quiet = now - self._audio_at
            if now < self._watch_stop_until and quiet > STOPPED_SECONDS:
                self._watch_stop_until = 0.0
                if not self._open_again():
                    return
                continue
            if quiet > NO_AUDIO_SECONDS:
                self._set_silent(True)
            elif self._blocks:
                self._ran()

    def _note_delivered(self, stream: InputStream | None, now: float) -> None:
        """Count the device as delivering while its C callback's count grows.

        The count grows while the rest of the program holds the interpreter, when no block reaches
        Python: a long hold is not a silent device.
        """
        delivered = stream.delivered if stream is not None else None
        if delivered is None:
            return
        if self._delivered is not None and delivered > self._delivered:
            self._audio_at = now
        self._delivered = delivered

    def _open_again(self) -> bool:
        """Open the stream again in place, for the same users; ``False`` when it failed and closed."""
        logger.info(
            "%s stopped when an output opened on it: it is opened again",
            self.what[0].upper() + self.what[1:],
        )
        try:
            with self._transition:
                if self._closed or self.paused:
                    return True
                old, self._stream = self._stream, None
                if old is not None:
                    try:
                        old.stop()
                        old.close()
                    except Exception:
                        # Teardown: a stopped stream may not close cleanly; it is dropped.
                        logger.debug("closing %s failed", self.what, exc_info=True)
                self._gap_from = self._audio_at
                stream = self._backend.open(
                    self.device, self.sample_rate, self.channels, LINE_BLOCK, self._on_audio
                )
                self._stream = stream
                self.c_callback = stream.delivered is not None
                stream.start()
        except Exception as exc:
            # Boundary: the sound system. The Line closes, and its users wait for the device.
            logger.warning("Opening %s again failed: %s", self.what, exc)
            self.failure = f"it did not open again: {exc}"
            self.close()
            return False
        return True

    def _pause(self) -> None:
        stream = self._stream
        if stream is not None:
            stream.stop()

    def _resume(self) -> None:
        stream = self._stream
        if stream is None:
            raise LineClosed(self.what)
        self._audio_at = time.monotonic()
        stream.start()

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            if not self.paused:
                stream.stop()
            stream.close()
        except Exception:
            # Teardown: a stream whose device is gone may not close cleanly; it is dropped.
            logger.debug("closing %s failed", self.what, exc_info=True)


class Lines:
    """The open Lines, one per device and direction; users take and give them back.

    ``generation`` counts the changes that may let a waiting user take a Line (``changed``): a
    device listed again, a Line closed. ``reopen`` closes a Line and holds its users back while
    the device is read again (a revive under PortAudio).

    Args:
        output_backend: Returns the backend output Lines open their streams with.
        input_backend: Returns the backend input Lines open their streams with.
        grace_s: Seconds a Line stays open after its last user left.
        on_changed: Called with the Line, without a lock held, when a Line opens, first runs, goes
            silent or works again, or closes.
    """

    def __init__(
        self,
        output_backend: Callable[[], OutputBackend],
        input_backend: Callable[[], InputBackend],
        grace_s: Callable[[], float] = lambda: 0.0,
        on_changed: Callable[[Line], None] | None = None,
    ) -> None:
        self._output_backend = output_backend
        self._input_backend = input_backend
        self._grace_s = grace_s
        self._on_changed = on_changed
        self._lock = threading.RLock()
        self._lines: dict[LineKey, Line] = {}
        self._shut = False
        self._held: set[LineKey] = set()
        """Lines being opened again (``reopen``): their users wait meanwhile."""
        self.generation = 0
        self.hold_watch = HoldWatch()
        """Tells whether the program held the interpreter; each playing output user acquires it."""

    def get(self, kind: Kind, device: str | int | None) -> Line | None:
        """The open Line of ``device`` in ``kind``, or ``None``; never waits for a Line being opened."""
        line = self._lines.get((kind, device))
        return line if line is not None and not line.closed else None

    def open_lines(self) -> list[Line]:
        """Every Line open now, or in its grace period."""
        return [line for line in list(self._lines.values()) if not line.closed]

    def when_idle(self, action: Callable[[], bool]) -> bool:
        """Run ``action`` while no Line is open, and none opens; return its result, or ``False``."""
        with self._lock:
            if self.open_lines():
                return False
            return action()

    def take_output(
        self, device: str | int | None, user: OutputUser, latency: float | None = None
    ) -> OutputLine:
        """Count ``user`` on the output Line of ``device``, opened now if none is; ``latency`` opens it.

        Raises:
            Refusal: The device does not open.
        """

        def make() -> Line:
            return OutputLine(("output", device), self._output_backend(), self._grace_s, latency)

        before = self.get("output", device)
        line = self._take(("output", device), user, make)
        assert isinstance(line, OutputLine)
        recording = self.get("input", device)
        if line is not before and isinstance(recording, InputLine):
            recording.output_opened()
        return line

    def take_input(self, device: str | int | None, user: InputUser) -> InputLine:
        """Count ``user`` on the input Line of ``device``, opened now if none is.

        Raises:
            Refusal: The device does not open.
        """

        def make() -> Line:
            return InputLine(("input", device), self._input_backend(), self._grace_s)

        line = self._take(("input", device), user, make)
        assert isinstance(line, InputLine)
        return line

    def changed(self) -> None:
        """Note a change that may let a waiting user take a Line."""
        self.generation += 1

    def reopen(self, line: Line, between: Callable[[], object] = lambda: None) -> None:
        """Close ``line`` so its users open the device again, running ``between`` once it closed.

        Until ``between`` returns, a user that takes the Line of the same device and direction waits
        (``DeviceAbsent``), and takes it again after (``generation``). ``line.failure`` says why
        its users lost it.
        """
        with self._lock:
            self._held.add(line.key)
        try:
            line.close()
            between()
        finally:
            with self._lock:
                self._held.discard(line.key)
            self.changed()

    def close_all(self) -> None:
        """Close every Line, and open none from now on: a user that takes one waits (``DeviceAbsent``)."""
        with self._lock:
            self._shut = True
        for line in self.open_lines():
            line.close()

    def _take(self, key: LineKey, user: object, make: Callable[[], Line]) -> Line:
        opened = False
        with self._lock:
            if self._shut:
                raise DeviceAbsent("The audio devices are closed: the library is being reloaded or stopped.")
            if key in self._held:
                what = device_text(*key)
                raise DeviceAbsent(f"{what[0].upper()}{what[1:]} is being opened again.")
            while True:
                line = self._lines.get(key)
                if line is None or line.closed:
                    line = make()
                    try:
                        line.open()
                    except BaseException:
                        line._close_stream()  # a stream that opened, then failed to start
                        raise
                    line.on_closed = self._forget
                    line.on_changed = self._line_changed
                    self._lines[key] = line
                    opened = True
                try:
                    line.add_user(user)
                    break
                except LineClosed:
                    continue  # closed on its own thread meanwhile: open a new one
        if opened:
            self._line_changed(line)
        return line

    def _forget(self, line: Line) -> None:
        with self._lock:
            if self._lines.get(line.key) is line:
                del self._lines[line.key]
        self.changed()

    def _line_changed(self, line: Line) -> None:
        if self._on_changed is not None:
            self._on_changed(line)
