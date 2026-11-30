"""Lines: one open stream per sound device and direction, shared by every node that uses the device.

A Line opens with its first user and closes after the last one leaves, plus the grace period,
so a graph restart keeps the device open. It opens all of the device's channels at the device's
own rate (the sound server's, through JACK); each user picks its channels, converts and
reblocks for itself, on its own thread.

- ``OutputLine``: a thread of its own feeds the device with the sum of every user's audio
  (``OutputUser.pull``), so two Device Outs on one device play together.
- ``InputLine``: the device's callback copies each block once and hands that copy to every user
  (``InputUser.put``); a thread of its own watches the stream.

Each Line's thread reports the Line ``silent`` once the device takes or delivers no audio for
``NO_AUDIO_SECONDS``, and ``working`` again when it does. A Line whose stream the sound system
ends (the device unplugged, the server stopped) closes, and a closed Line never opens again:
its users take a Line again (``Lines.take_output``, ``Lines.take_input``) once the device is back.
"""

from __future__ import annotations

import logging
import statistics
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Protocol

import numpy as np

from haybale_audio.io.devices import Kind
from haybale_audio.io.streams import InputBackend, InputStream, OutputBackend, OutputStream
from haywire.api import Refusal

logger = logging.getLogger(__name__)

#: Frames written to the device at a time.
CHUNK_FRAMES = 256
#: Frames of each block an input Line asks the device for; its users reblock to their own size.
LINE_BLOCK = 256
#: Seconds the feeding thread sleeps while it waits for room on the device, or for audio the device
#: buffer can still bridge.
WAIT_SECONDS = 0.002
#: Seconds between an input Line's looks at its stream.
WATCH_SECONDS = 0.1
#: Device periods the measured period is the median of.
PERIOD_SAMPLES = 32
#: Seconds a running device may deliver, or take, no audio before its Line is silent.
NO_AUDIO_SECONDS = 2.0

#: A Line's key: its direction and the device it opened (a name, an index, ``None`` the default).
LineKey = tuple[Kind, str | int | None]


class DeviceAbsent(Refusal):
    """The device a user names is not there now: it waits, and takes a Line once it is back."""


class LineClosed(RuntimeError):
    """The Line closed before the user was counted; ``Lines`` opens a new one."""


class OutputUser(Protocol):
    """What an ``OutputLine`` asks each of its users, on the Line's thread."""

    def pull(self, frames: int) -> np.ndarray | None:
        """Return the user's next (channels, ``frames``) float32; ``None`` for none.

        It has at most the Line's channels; the Line adds it to the first ones.
        """
        ...

    def late(self, frames: int) -> bool:
        """Whether the user plays and its next ``frames`` are late: the Line waits while the device can.

        Never for a user that does not play: waiting for it would starve the others.
        """
        ...

    @property
    def playing(self) -> bool:
        """Whether the user plays now, rather than silence on purpose (before its prefill, after a stall)."""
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
    leave starts the grace period (``grace_s``, read then); a user that comes within it keeps the
    stream. ``on_changed`` is called, without a lock held, when the Line opens, goes silent or
    works again, and closes; ``on_closed`` once, when it closes, before its stream is closed.
    """

    kind: Kind

    def __init__(self, key: LineKey, grace_s: Callable[[], float]) -> None:
        self.key = key
        self.device = key[1]
        self._grace_s = grace_s
        self._lock = threading.Lock()
        self._users: tuple[object, ...] = ()
        self._timer: threading.Timer | None = None
        self._closed = False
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

        Raises:
            LineClosed: The Line closed meanwhile.
        """
        with self._lock:
            if self._closed:
                raise LineClosed(self.what)
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if user not in self._users:
                self._users = (*self._users, user)

    def remove_user(self, user: object) -> None:
        """Stop counting ``user``; the last one starts the grace period. An unknown user is ignored."""
        close_now = False
        with self._lock:
            if user not in self._users:
                return
            self._users = tuple(u for u in self._users if u is not user)
            if not self._users and not self._closed:
                grace = max(0.0, float(self._grace_s()))
                if grace == 0:
                    close_now = True
                else:
                    self._timer = threading.Timer(grace, self._close_if_unused)
                    self._timer.daemon = True
                    self._timer.start()
        if close_now:
            self._close_if_unused()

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
        self._close_stream()
        self._notify()

    def _close_stream(self) -> None:
        raise NotImplementedError

    def _set_silent(self, silent: bool) -> None:
        if silent != self.silent:
            self.silent = silent
            self._notify()

    def _notify(self) -> None:
        if self.on_changed is not None:
            self.on_changed(self)

    def _start_thread(self, target: Callable[[], None], name: str) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=target, name=name, daemon=True)
        self._thread.start()


class OutputLine(Line):
    """An output stream fed with the sum of its users' audio.

    A thread feeds the device by blocking writes of ``CHUNK_FRAMES``, so the device's own buffer
    (``latency``, the Device Buffer) keeps playing while the rest of the program holds the
    interpreter. While some user's audio is late and the device still holds more than two chunks,
    the thread waits rather than play silence. It measures the device's period, the frames it
    takes at once, in ``period_frames``.

    With ``threaded=False`` nothing feeds the device: the caller pulls audio with ``render``.
    """

    kind: Kind = "output"

    def __init__(
        self,
        key: LineKey,
        backend: OutputBackend,
        grace_s: Callable[[], float],
        latency: float | None = None,
        threaded: bool = True,
    ) -> None:
        super().__init__(key, grace_s)
        self._backend = backend
        self.latency = latency
        """The device buffer asked for, in seconds; ``None`` for the device's default."""
        self._threaded = threaded
        self._stream: OutputStream | None = None
        self.device_frames = 0
        """Frames the device's own buffer holds."""
        self.late_writes = 0
        """Writes after which the device had run dry while a user played."""
        self._periods: deque[int] = deque(maxlen=PERIOD_SAMPLES)
        self._failed_pulls: set[int] = set()
        self._render_lock = threading.Lock()
        """Held while the Line renders, and while a leaving user's last chunk is taken."""
        self._leaving: set[int] = set()
        """The users (by id) whose last chunk is taken: rendering skips them until they are gone."""
        self._tails: list[np.ndarray] = []
        """The last chunks of the users that left, faded out, still to be played."""

    @property
    def period_frames(self) -> int:
        """Frames the device takes at once, as measured; 0 until measured."""
        periods = list(self._periods)
        return int(statistics.median(periods)) if periods else 0

    def open(self) -> None:
        rate, channels = self._backend.device_info(self.device)
        self.sample_rate, self.channels = rate, max(1, channels)
        stream = self._backend.open(self.device, rate, self.channels, self.latency)
        self._stream = stream
        self.device_frames = stream.buffer_frames
        stream.start()
        if self._threaded:
            self._start_thread(lambda: self._feed(stream), "audio-out-line")

    def render(self, frames: int) -> np.ndarray:
        """Return the next (``frames``, channels) for the device: every user's audio, summed.

        The last chunk of a user that left plays once, faded out (``remove_user``).
        """
        out = np.zeros((self.channels, frames), dtype=np.float32)
        with self._render_lock:
            for user in self._users:
                if id(user) in self._leaving:
                    continue
                data = self._pull(user, frames)
                if data is not None:
                    out[: data.shape[0]] += data
            tails, self._tails = self._tails, []
        for tail in tails:
            out[: tail.shape[0], : tail.shape[1]] += tail[:, :frames]
        return np.ascontiguousarray(out.T)

    def remove_user(self, user: object) -> None:
        """Stop counting ``user``, after taking its next chunk, faded out, for the device to play.

        A user stopping mid-sound would otherwise drop the sum to silence at once: a click.
        """
        if self._threaded:
            with self._render_lock:
                if user in self._users:
                    self._leaving.add(id(user))
                    tail = self._pull(user, CHUNK_FRAMES)
                    if tail is not None and tail.shape[1]:
                        tail = tail * np.linspace(1.0, 0.0, tail.shape[1], dtype=np.float32)
                        self._tails.append(tail)
        # Outside the render lock: the last user's leaving may close the Line, which joins its thread.
        super().remove_user(user)
        self._leaving.discard(id(user))

    def _pull(self, user: object, frames: int) -> np.ndarray | None:
        try:
            return user.pull(frames)  # type: ignore[attr-defined]  # users are OutputUsers
        except Exception:
            # Boundary: the Line's thread. One user's failure must not silence the others.
            if id(user) not in self._failed_pulls:
                self._failed_pulls.add(id(user))
                logger.exception("a user of %s failed; later failures are not logged", self.what)
            return None

    def _late(self, frames: int) -> bool:
        return any(user.late(frames) for user in self._users)  # type: ignore[attr-defined]

    def _playing(self) -> bool:
        return any(user.playing for user in self._users)  # type: ignore[attr-defined]

    def _feed(self, stream: OutputStream) -> None:
        try:
            size = stream.buffer_frames
            room: int | None = None  # the device's room when last looked at
            capacity = 0  # the most room seen: the device empty
            taken_at = time.monotonic()  # when the device last took audio
            while not self._stop.is_set():
                if stream.failure is not None:
                    self.failure = stream.failure
                    break
                available = stream.write_available
                capacity = max(capacity, available)
                if room is not None and available > room:
                    taken_at = time.monotonic()
                    self._set_silent(False)
                    if room < CHUNK_FRAMES or available < capacity:
                        # The device took this much at once, from full or leaving some: one period.
                        # When it took all it had, it may have had less than a period, which measures
                        # nothing.
                        self._periods.append(available - room)
                room = available
                # The device can bridge the wait while it holds more than a period and a chunk: it
                # takes a whole period at once, and plays zeros for whatever it lacks.
                bridged = size - available > max(2 * CHUNK_FRAMES, self.period_frames + CHUNK_FRAMES)
                if available < CHUNK_FRAMES or (bridged and self._late(CHUNK_FRAMES)):
                    # No room yet, or the audio is late but the device still has some: wait rather than
                    # play silence. The thread waits here rather than in a blocking write, which would
                    # hide how much the device takes at once.
                    if available < CHUNK_FRAMES and time.monotonic() - taken_at > NO_AUDIO_SECONDS:
                        self._set_silent(True)
                    self._stop.wait(WAIT_SECONDS)
                    continue
                # The device running dry is late only while audio plays: before a prefill is queued, and
                # after a stall, it plays silence on purpose.
                if stream.write(self.render(CHUNK_FRAMES)) and self._playing():
                    self.late_writes += 1
                room = stream.write_available
        except Exception as exc:
            # Boundary: the Line's thread. The Line closes, and its users wait for the device.
            logger.warning("Playing on %s failed: %s", self.what, exc)
            self.failure = f"playing failed: {exc}"
        if self.failure is not None:
            logger.info("Playing on %s ended: %s", self.what, self.failure)
            self.close()

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.stop()
            stream.close()
        except Exception:
            # Teardown: a stream whose device is gone may not close cleanly; it is dropped.
            logger.debug("closing %s failed", self.what, exc_info=True)


class InputLine(Line):
    """An input stream whose blocks every user gets, copied once on the device's thread.

    The callback only records the time and the overflow, copies the block and puts the copy in
    each user's queue: it never waits on the rest of the program.
    """

    kind: Kind = "input"

    def __init__(self, key: LineKey, backend: InputBackend, grace_s: Callable[[], float]) -> None:
        super().__init__(key, grace_s)
        self._backend = backend
        self._stream: InputStream | None = None
        self._audio_at = 0.0
        self.overflows = 0
        """Times the device itself lost input because the program held the interpreter too long."""
        self.block_frames = 0
        """Frames of the last block the device delivered."""

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback; 0 once closed."""
        stream = self._stream
        return float(stream.latency) if stream is not None else 0.0

    def open(self) -> None:
        rate, channels = self._backend.device_info(self.device)
        self.sample_rate, self.channels = rate, max(1, channels)
        stream = self._backend.open(self.device, rate, self.channels, LINE_BLOCK, self._on_audio)
        self._stream = stream
        self._audio_at = time.monotonic()
        stream.start()
        self._start_thread(lambda: self._watch(stream), "audio-in-line")

    def _on_audio(self, data: np.ndarray, overflowed: bool) -> None:
        # The device's thread, at every block: one copy, and a put per user that never waits.
        self._audio_at = time.monotonic()
        if overflowed:
            self.overflows += 1
        self.block_frames = data.shape[0]
        users = self._users
        if users:
            planar = data.T.copy()
            for user in users:
                user.put(planar)  # type: ignore[attr-defined]  # users are InputUsers

    def _watch(self, stream: InputStream) -> None:
        while not self._stop.wait(WATCH_SECONDS):
            if stream.failure is not None:
                self.failure = stream.failure
                logger.info("Recording from %s ended: %s", self.what, self.failure)
                self.close()
                return
            self._set_silent(time.monotonic() - self._audio_at > NO_AUDIO_SECONDS)

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.stop()
            stream.close()
        except Exception:
            # Teardown: a stream whose device is gone may not close cleanly; it is dropped.
            logger.debug("closing %s failed", self.what, exc_info=True)


class Lines:
    """The open Lines, one per device and direction; users take and give them back.

    ``generation`` counts the changes that may let a waiting user take a Line (``changed``): a
    device listed again, a Line closed.

    Args:
        output_backend: Returns the backend output Lines open their streams with.
        input_backend: Returns the backend input Lines open their streams with.
        grace_s: Seconds a Line stays open after its last user left.
        on_changed: Called, without a lock held, when a Line opens, goes silent or works again, or
            closes.
        threaded: Whether output Lines feed their devices (``False``: the caller renders).
    """

    def __init__(
        self,
        output_backend: Callable[[], OutputBackend],
        input_backend: Callable[[], InputBackend],
        grace_s: Callable[[], float] = lambda: 0.0,
        on_changed: Callable[[], None] | None = None,
        threaded: bool = True,
    ) -> None:
        self._output_backend = output_backend
        self._input_backend = input_backend
        self._grace_s = grace_s
        self._on_changed = on_changed
        self._threaded = threaded
        self._lock = threading.RLock()
        self._lines: dict[LineKey, Line] = {}
        self._shut = False
        self.generation = 0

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
            return OutputLine(
                ("output", device), self._output_backend(), self._grace_s, latency, self._threaded
            )

        line = self._take(("output", device), user, make)
        assert isinstance(line, OutputLine)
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
            self._on_changed()
