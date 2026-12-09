"""AudioDevicesEditor — this machine's audio devices and whether each works now (ACTION slot).

Everyone who can view sees the devices and their meters; listening, the test tone and revive use a
device, so they need OPERATE; adding, editing and removing one changes this machine, so it needs
ADMIN. Each row's dot tells its device's mode: red, it does not work (the reason shows below); light
green, available; dark green, in use. The editor's icon carries a red dot while a device does not
work, else a dark green one while a device is in use, so both show with the editor closed.

Each row folds out to monitor its device (``_draw_foldout``). The meters' levels travel on a route
of the editor's own (``MeterStream``), never as NiceGUI messages; the row's bar and the fold-out's
numbers are elements, sampled on the editor's timer and touched only when they change.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from nicegui import background_tasks, ui

from haybale_audio.editors.meter_stream import LevelMeter, MeterStream
from haybale_audio.icons import icon as icons
from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import Kind, label
from haybale_audio.io.lines import InputLine
from haybale_audio.io.monitor_users import Listening, ToneUser
from haybale_audio.manager.device_list import DEFAULT_BUFFER_MS, MAX_BUFFER_MS, AudioDevice
from haybale_audio.manager.diagnostics import Diagnostics
from haybale_audio.manager.health import DeviceHealth
from haybale_audio.manager.monitor import ROW_STEPS_DB, RowLevel, SideTap, SideTrouble, side_numbers
from haybale_audio.signals import AudioDevicesChanged
from haybale_audio.states.devices_state import KINDS, AudioDevicesState
from haywire.api import Refusal
from haywire.api.workbench import AccessTier, BaseEditor, SessionContext, SlotName, editor, hui, react_on

logger = logging.getLogger(__name__)

#: A small round dot in the current text colour (the tone's theme class sets the colour).
_DOT = "display: inline-block; border-radius: 50%; background: currentColor; flex-shrink: 0"
#: The dot of an available device: the success colour, lighter (a device in use has it in full).
_AVAILABLE = "opacity: 0.4"
#: Content as wide as the scroll area, so rows truncate instead of overflowing.
_CONTENT_WIDTH = 'content-style="width: 100%" content-active-style="width: 100%"'
#: A list entry of several lines (design guide §8.4): its controls first, its details below.
_LIST_BLOCK = "w-full px-2 py-1.5 gap-0 rounded hw-list-item-hover"
#: The tag of each direction on a row.
_SIDE = {"input": "in", "output": "out"}
#: The Input and Output menus' entry for a device without that side.
_NONE = ""

#: Seconds between the editor's looks at the row bars and the fold-outs' numbers.
SAMPLE_S = 0.5
#: Seconds a listened input whose Line closed is opened again (a revive), before listening stops.
RELISTEN_S = 5.0
#: The row bar: a short track whose fill grows by step, coloured by severity.
_BAR = (
    "width: 24px; height: 6px; flex: none; border-radius: 1px; overflow: hidden; "
    "background: var(--hw-border); display: flex"
)
_SEVERITY = {"ok": "var(--hw-success)", "warn": "var(--hw-warning)", "alert": "var(--hw-danger)"}

NEEDS_ADMIN = "Adding a device changes this machine: it needs an admin."
LISTEN_TIP = (
    "Open the input so its meters show, as a graph would: the device shows in use meanwhile. Nothing "
    "is recorded."
)
TONE_TIP = "Play a short, quiet tone on every channel of the output, with whatever else plays there."
REVIVE_TIP = (
    "Open, but it delivers or takes no audio. On Linux PipeWire suspends and resumes it; on macOS and "
    "Windows its stream is opened again."
)


@dataclass
class _DrawnRow:
    """What the timer updates on a row drawn now."""

    name: str
    kinds: tuple[Kind, ...]
    healthy: bool
    fill: ui.element | None = None
    """The row bar's fill; ``None`` while the row is folded out, or the meters are off."""
    numbers: dict[Kind, ui.label] = field(default_factory=dict)
    """Each side's numbers in the fold-out."""
    states: dict[Kind, str] = field(default_factory=dict)
    """Each side's health state when drawn; a change of health redraws the rows."""


@editor(
    label="Audio Devices",
    icon=icons.devices,
    default_slot=SlotName.ACTION,
    requires=AccessTier.VIEW,
    description="This machine's audio devices, whether each works now, and their levels",
)
class AudioDevicesEditor(BaseEditor):
    """System default and each added device, with its input and output and whether each works now.

    A row shows the device's name, a tag per side (`in`, `out`) and, below, what the sound system
    lists for each side now, whether a node uses it (`in use`), or why it does not work: not
    plugged in, not added on this machine, silent (open, but it delivers or takes no audio), or the
    device list cannot be read. With ADMIN a device can be added, edited and removed, with its
    output's Minimum latency: the least delay heard from every Device Out on it, the device's own
    latency included, which holds raise. The refresh button reads the devices again at once.

    The chevron folds a row out to monitor its device, side by side: one meter per channel with a
    clip mark, the sample rate and channels, then the period, latency and dropouts, and for an
    input the audio it missed (`missed 120 ms`: input the device skipped while the program was
    busy). How many numbers show is Audio's ``Diagnostics`` setting: *Warnings* (the default)
    shows the period, latency and dropouts only within 10 s of a dropout or missed input, *Quiet*
    never, *Verbose* always. *Listen*
    (OPERATE) opens an input no graph uses, so its meters show; *Test tone* (OPERATE) plays a
    short, quiet tone on an output. Folded in, the row shows one bar: its loudest channel, held for
    two seconds, green, amber after a clip or a dropout, red while the device does not work. The
    ``Meters`` setting turns the meters and the bar off; the numbers and the buttons stay.

    A silent side is revived by itself, again at longer intervals while it stays silent, and its
    fold-out offers *Revive* (OPERATE) to try at once: on Linux the sound server suspends and
    resumes the device (PipeWire's Pulse layer, ``pactl``), on macOS and Windows its stream is
    opened again. Its line says ``silent, reviving`` meanwhile, and why a revive failed.

    System default is a device too, always first: its input and output are the devices the sound
    system chooses now. It is built in, so it cannot be removed or renamed; editing it changes its
    Minimum latency only.

    Below, *Used by graphs, not added* lists each name a Device In or Device Out uses that is no
    device here: a graph from another machine, or one saved before its devices were added, which
    names the sound card itself. *Add* adds it under that name, on the device the sound system
    lists under it, so the graph needs no change.
    """

    def __init__(self, wrapper: Any) -> None:
        super().__init__(wrapper)
        self._context: SessionContext | None = None
        self._rows: ui.column | None = None
        self._dialog_host: ui.element | None = None
        self._dialog: ui.dialog | None = None
        self._open: dict[str, bool] = {}
        """Which rows are folded out, by device name; kept across redraws."""
        self._stream: MeterStream | None = None
        """The meters' route, made when a fold-out first shows meters; removed by ``cleanup``."""
        self._slots: dict[tuple[str, Kind], tuple[int, SideTap]] = {}
        """The meters' slot and tap of each folded-out side."""
        self._row_taps: dict[tuple[str, Kind], SideTap] = {}
        """The taps of the row bars."""
        self._levels: dict[str, RowLevel] = {}
        self._trouble = SideTrouble()
        """Which sides dropped out lately: ``Diagnostics.WARNINGS`` shows their numbers."""
        self._bar_drawn: dict[str, tuple[int, str]] = {}
        """What each row bar shows: its step and severity."""
        self._drawn: dict[str, _DrawnRow] = {}
        self._listening: dict[str, tuple[InputLine, Listening]] = {}
        """The inputs this editor listens to, by device name."""
        self._toning: set[str] = set()
        """The devices playing the test tone now."""
        self._opening: set[str] = set()
        """The inputs being opened to listen to."""
        self._lost: dict[str, float] = {}
        """When each listened input was found closed or moved, while it is opened again."""

    @react_on(AudioDevicesChanged)
    def _on_change(self, context: SessionContext, signal: Any) -> None:
        """Refresh the rows and the icon's dot; only the rows, so an open dialog keeps what was typed."""
        self._context = context
        self._draw_rows()
        self.wrapper.refresh_tab_bar()

    def draw_tab(self, context: SessionContext, *, orientation: str) -> None:
        """The icon (and label in a tab slot), with a dot when a device does not work or is in use.

        Red while a device does not work, else dark green while a device is in use.
        """
        name = self.wrapper.label or self.class_identity.label
        try:
            state = context.app_data[AudioDevicesState]
            broken = state.unhealthy()
            in_use = not broken and _any_in_use(state)
        except Exception:
            # Best effort: haybale-audio not ready yet; the icon shows without its dot.
            logger.debug("audio device health unreadable", exc_info=True)
            broken = in_use = False
        with ui.row().classes("items-center gap-1 no-wrap"):
            with ui.element("div").classes("relative inline-flex"):
                if orientation == "vertical":
                    ui.icon(self.class_identity.icon).tooltip(name)
                else:
                    ui.icon(self.class_identity.icon, size="14px")
                if broken:
                    ui.element("span").classes("hw-text-danger absolute").style(
                        f"{_DOT}; width: 7px; height: 7px; top: -1px; right: -2px"
                    ).tooltip("A device does not work").mark("audio-devices-tab-dot")
                elif in_use:
                    ui.element("span").classes("hw-text-success absolute").style(
                        f"{_DOT}; width: 7px; height: 7px; top: -1px; right: -2px"
                    ).tooltip("A device is in use").mark("audio-devices-tab-in-use")
            if orientation != "vertical":
                ui.label(name)

    def draw(self, context: SessionContext, container: ui.element) -> None:
        self._context = context
        container.clear()
        with container:
            with ui.column().classes("w-full h-full gap-0") as root:
                with hui.slot_header("Audio Devices", icon=icons.devices):
                    hui.icon_action(
                        hui.icon.refresh, tooltip="Read the devices again", on_click=self._refresh
                    ).mark("audio-devices-refresh")
                    if self._can_admin():
                        hui.icon_action(
                            hui.icon.add, tooltip="Add a device", on_click=lambda: self._open_form(None)
                        ).mark("audio-devices-add")
                with ui.scroll_area().classes("flex-1 w-full").props(_CONTENT_WIDTH):
                    self._rows = ui.column().classes("w-full gap-0 p-1").mark("audio-devices-rows")
                ui.timer(SAMPLE_S, self._sample)
            self._dialog_host = root
        self._draw_rows()

    def cleanup(self) -> None:
        """Remove the meters' route, close every tap and stop listening.

        Looks nothing up in the state, which may be gone already (a library reload).
        """
        if self._stream is not None:
            self._stream.cleanup()
            self._stream = None
        self._drop_taps(keep_slots=set(), keep_rows=set())
        for name in list(self._listening):
            self._stop_listening(name)

    # -- rows ---------------------------------------------------------------------------

    def _state(self) -> AudioDevicesState:
        assert self._context is not None
        return self._context.app_data[AudioDevicesState]

    def _can_operate(self) -> bool:
        return self._context is not None and bool(self._context.can_access(AccessTier.OPERATE))

    def _can_admin(self) -> bool:
        return self._context is not None and bool(self._context.can_access(AccessTier.ADMIN))

    def _draw_rows(self) -> None:
        if self._rows is None or self._rows.is_deleted:
            return
        self._rows.clear()
        self._drawn = {}
        state = self._state()
        devices = state.devices()
        with self._rows:
            if state.device_list_error is not None:
                hui.error_label(f"device list: {state.device_list_error}").mark("audio-devices-list-error")
            if not state.notices_changes:
                when = (
                    " They are read again every few seconds while no device is in use."
                    if state.reads_again
                    else ""
                )
                hui.hint(
                    f"This sound system does not report devices plugged in or out.{when} Press refresh "
                    "to read them now."
                ).classes("px-2").mark("audio-devices-refresh-hint")
            if state.stale:
                hui.hint(
                    "The devices could not be read again while a sound device is in use: stop it, "
                    "then press refresh."
                ).classes("px-2 hw-text-warning").mark("audio-devices-stale")
            builtin = devices.get(DEFAULT_DEVICE, AudioDevice(DEFAULT_DEVICE))
            added = sorted((n for n in devices if n != DEFAULT_DEVICE), key=str.casefold)
            for device in [builtin, *(devices[n] for n in added)]:
                sides = [
                    (kind, state.health(device.name, kind))
                    for kind in KINDS
                    if device.built_in or device.system_name(kind) is not None
                ]
                self._draw_row(device.name, sides, device)
            unadded = state.unadded()
            if unadded:
                hui.section_label("Used by graphs, not added").classes("px-2 pt-2").mark(
                    "audio-devices-unadded"
                )
                for name, kinds in unadded.items():
                    self._draw_unadded(name, [(kind, state.health(name, kind)) for kind in kinds])
            if not added and not unadded:
                hui.hint(
                    "No devices added yet. Add one to give it a name your graphs use; System default "
                    "needs no setup."
                ).classes("px-2 pt-2").mark("audio-devices-empty")
        meters = self._meters_on()
        self._drop_taps(
            keep_slots={
                (n, k) for n, row in self._drawn.items() if meters and self._is_open(n) for k in row.kinds
            },
            keep_rows={(n, k) for n, row in self._drawn.items() if row.fill is not None for k in row.kinds},
        )
        if not meters and self._stream is not None:
            self._stream.cleanup()  # the meters are off: no route
            self._stream = None
        for name in [n for n in self._listening if not self._may_listen(n)]:
            self._stop_listening(name)
        self._sample()

    def _draw_row(self, name: str, sides: list[tuple[Kind, DeviceHealth]], device: AudioDevice) -> None:
        """A fold-out chevron, a mode dot, the name, a tag per side, the row bar and the actions.

        Each side's health on a line below, then the fold-out when the row is open. System default,
        built in, can be edited (its Minimum latency) but not removed.
        """
        key = "-".join(name.split())  # a marker is one word
        healthy = all(health.healthy for _, health in sides)
        in_use = healthy and any(health.state == "working" for _, health in sides)
        is_open = self._is_open(name)
        row = _DrawnRow(name, tuple(kind for kind, _ in sides), healthy)
        row.states = {kind: health.state for kind, health in sides}
        self._drawn[name] = row
        with ui.column().classes(_LIST_BLOCK).mark(f"audio-device-row-{key}"):
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                hui.icon_action(
                    hui.icon.fold_open if is_open else hui.icon.fold_closed,
                    tooltip="Fold in" if is_open else "Monitor this device",
                    on_click=lambda n=name: self._toggle(n),
                ).mark(f"audio-device-fold-{key}")
                dot = ui.element("span").classes("hw-text-success" if healthy else "hw-text-danger")
                light = "" if in_use or not healthy else f"; {_AVAILABLE}"
                dot.style(f"{_DOT}; width: 6px; height: 6px{light}")
                dot.tooltip("in use" if in_use else "available" if healthy else "does not work")
                dot.mark(f"audio-device-health-{key}")
                hui.subject(name).classes("truncate min-w-0")
                for kind, _health in sides:
                    hui.tag(_SIDE[kind])
                ui.space()
                if not is_open and self._meters_on():
                    with ui.element("div").style(_BAR).mark(f"audio-device-level-{key}") as bar:
                        row.fill = ui.element("div").style("height: 100%; width: 0%")
                    bar.tooltip(
                        "The loudest channel of the last two seconds" if healthy else "It does not work"
                    )
                    self._bar_drawn.pop(name, None)
                if self._can_admin():
                    hui.icon_action(
                        hui.icon.edit, tooltip="Edit", on_click=lambda d=device: self._open_form(d)
                    ).mark(f"audio-device-edit-{key}")
                    if not device.built_in:
                        hui.icon_action(
                            hui.icon.delete,
                            tooltip="Remove",
                            on_click=lambda n=name: self._confirm_delete(n),
                        ).mark(f"audio-device-delete-{key}")
            for kind, health in sides:
                text = f"{_SIDE[kind]} · {'in use · ' if health.state == 'working' else ''}{health.reason}"
                hint = hui.hint(text).classes("truncate w-full")
                hint.tooltip(f"{health.state}: {health.reason}")
                if not health.healthy:
                    hint.classes("hw-text-danger")
                hint.mark(f"audio-device-status-{key}-{kind}")
            if is_open:
                with ui.column().classes("w-full gap-1 pl-6 pt-1").mark(f"audio-device-foldout-{key}"):
                    for kind, health in sides:
                        self._draw_foldout(row, key, kind, health)

    def _draw_foldout(self, row: _DrawnRow, key: str, kind: Kind, health: DeviceHealth) -> None:
        """One side of a folded-out row: its meters, its numbers and what can be done with it."""
        name = row.name
        line = self._state().line_of(name, kind)
        with ui.column().classes("w-full gap-0.5"):
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                hui.tag(_SIDE[kind])
                if self._meters_on():
                    slot = self._slot(name, kind)
                    channels = line.channels if line is not None else 2
                    with ui.element("div").classes("flex-1 min-w-0"):
                        LevelMeter(self._meter_stream(), slot, channels).mark(
                            f"audio-device-meter-{key}-{kind}"
                        )
            numbers = hui.hint("").classes("w-full").mark(f"audio-device-numbers-{key}-{kind}")
            row.numbers[kind] = numbers
            if not self._can_operate():
                return
            with ui.row().classes("items-center gap-1"):
                if kind == "input":
                    if name in self._listening:
                        ui.button(
                            "Stop listening", on_click=lambda n=name: self._stop_listening(n, redraw=True)
                        ).props("flat dense no-caps").mark(f"audio-device-listen-{key}")
                    elif health.state == "closed":
                        ui.button("Listen", on_click=lambda n=name: self._listen(n)).props(
                            "flat dense no-caps"
                        ).tooltip(LISTEN_TIP).mark(f"audio-device-listen-{key}")
                elif health.state in ("closed", "working"):
                    tone = ui.button("Test tone", on_click=lambda n=name: self._test_tone(n))
                    tone.props("flat dense no-caps").tooltip(TONE_TIP).mark(f"audio-device-tone-{key}")
                    if name in self._toning:
                        tone.set_text("Playing…")
                        tone.disable()
                if health.state == "silent" and not health.reviving:
                    revive = ui.button("Revive", on_click=lambda n=name, k=kind: self._revive(n, k))
                    revive.props("flat dense no-caps").tooltip(REVIVE_TIP)
                    revive.mark(f"audio-device-revive-{key}-{kind}")

    # -- monitoring -----------------------------------------------------------------------

    def _is_open(self, name: str) -> bool:
        return self._open.get(name, False)

    def _may_listen(self, name: str) -> bool:
        """Whether listening to ``name`` goes on: its row is drawn, folded out and has an input."""
        row = self._drawn.get(name)
        return row is not None and self._is_open(name) and "input" in row.kinds

    def _toggle(self, name: str) -> None:
        self._open[name] = not self._is_open(name)
        self._draw_rows()

    def _meters_on(self) -> bool:
        """Whether the ``Meters`` setting shows meters; on when it cannot be read."""
        from haybale_audio.settings.audio_settings import AudioSettings  # reload: looked up fresh

        try:
            return bool(AudioSettings().meters)
        except Exception:
            # Best effort: an unreadable setting leaves the meters on, as its default.
            logger.debug("meters setting unreadable", exc_info=True)
            return True

    def _diagnostics(self) -> Diagnostics:
        """How much the fold-outs' numbers say: Audio settings' ``Diagnostics``, else ``WARNINGS``."""
        from haybale_audio.settings.audio_settings import AudioSettings  # reload: looked up fresh

        try:
            return Diagnostics.coerce(AudioSettings().diagnostics)
        except Exception:
            # Best effort: an unreadable setting leaves the default.
            logger.debug("diagnostics setting unreadable", exc_info=True)
            return Diagnostics.WARNINGS

    def _meter_stream(self) -> MeterStream:
        if self._stream is None:
            self._stream = MeterStream()
        return self._stream

    def _slot(self, name: str, kind: Kind) -> int:
        """The meters' slot of a folded-out side; the same across redraws while it stays open."""
        known = self._slots.get((name, kind))
        if known is not None:
            return known[0]
        tap = SideTap(self._state(), name, kind)
        slot = self._meter_stream().add(tap.take)
        self._slots[(name, kind)] = (slot, tap)
        return slot

    def _drop_taps(self, *, keep_slots: set[tuple[str, Kind]], keep_rows: set[tuple[str, Kind]]) -> None:
        """Close the meters' slots and the row bars' taps no longer drawn; make the row taps now drawn."""
        for side in [side for side in self._slots if side not in keep_slots]:
            slot, tap = self._slots.pop(side)
            if self._stream is not None:
                self._stream.remove(slot)
            tap.close()
        for side in [side for side in self._row_taps if side not in keep_rows]:
            self._row_taps.pop(side).close()
        for side in keep_rows:
            if side not in self._row_taps and self._context is not None:
                self._row_taps[side] = SideTap(self._state(), *side)
        for name in [n for n in self._levels if n not in {s[0] for s in keep_rows}]:
            del self._levels[name]

    def _sample(self) -> None:
        """Update the row bars and the fold-outs' numbers; on the editor's timer.

        An element is touched only when what it shows changed, so a quiet editor sends nothing.
        """
        if self._context is None or self._rows is None or self._rows.is_deleted:
            return
        if self._listening and self._follow_listening():
            return  # the rows were redrawn, which sampled them
        state = self._state()
        diagnostics = self._diagnostics()
        for name, row in self._drawn.items():
            if row.fill is not None:
                self._sample_bar(row)
            for kind in row.kinds:  # every side, so a fold-out opened after a dropout knows it
                line = state.line_of(name, kind)
                running = line if line is not None and not line.paused else None
                found = side_numbers(running) if running is not None else None
                trouble = found is not None and self._trouble.look((name, kind), found)
                numbers = row.numbers.get(kind)
                if numbers is None:
                    continue
                if found is not None:
                    text = found.text(full=diagnostics.shows(trouble))
                else:
                    text = _not_open(kind, row.states.get(kind), self._can_operate())
                if numbers.text != text:
                    numbers.set_text(text)

    def _sample_bar(self, row: _DrawnRow) -> None:
        peaks: list[float] = []
        dropouts: dict[object, int] = {}
        for kind in row.kinds:
            tap = self._row_taps.get((row.name, kind))
            if tap is None:
                continue
            taken = tap.take()
            if taken is not None and len(taken):
                peaks.append(float(taken.max()))
            line = tap.line()
            if line is not None:
                dropouts[line] = side_numbers(line).dropouts
        level = self._levels.setdefault(row.name, RowLevel())

        step, trouble = level.update(np.array(peaks, dtype=np.float32) if peaks else None, dropouts)
        severity = "alert" if not row.healthy else "warn" if trouble else "ok"
        if self._bar_drawn.get(row.name) == (step, severity) or row.fill is None or row.fill.is_deleted:
            return
        self._bar_drawn[row.name] = (step, severity)
        # A device that does not work has no level to show: its bar is full and red.
        width = 100 if severity == "alert" else 100 * step // len(ROW_STEPS_DB)
        row.fill.style(f"height: 100%; width: {width}%; background: {_SEVERITY[severity]}")

    async def _listen(self, name: str) -> None:
        """Open the input of ``name`` for this editor; off the event loop, as opening may take a moment.

        The rows may be redrawn while it opens, deleting the button that called: ``client`` keeps
        the page to notify (``.insights/feedback_nicegui_async.md``).
        """
        if not self._can_operate() or name in self._listening or name in self._opening:
            return
        client = ui.context.client
        user = Listening()
        self._opening.add(name)
        try:
            line = await asyncio.to_thread(self._state().listen, name, user)
        except Refusal as exc:
            with client:
                ui.notify(exc.message, type="warning")
            return
        finally:
            self._opening.discard(name)
        if not self._is_open(name) or self._rows is None or self._rows.is_deleted:
            threading.Thread(target=line.remove_user, args=(user,), daemon=True).start()
            return
        self._listening[name] = (line, user)
        self._draw_rows()

    def _follow_listening(self) -> bool:
        """Open a listened input again whose Line closed or that now opens another device.

        A revive on macOS and Windows closes the Line; an unplug closes it too; an edit or System
        default moving points the name at another device. Listening follows, as a Device In does,
        and stops when the input has not opened again within ``RELISTEN_S``. Returns whether that
        redrew the rows.
        """
        state = self._state()
        now = time.monotonic()
        gone: list[str] = []
        for name, (line, _user) in list(self._listening.items()):
            entry = state.entry_for(name, "input")
            if not line.closed and entry is not None and line.key == ("input", entry.name):
                self._lost.pop(name, None)
                continue
            if now - self._lost.setdefault(name, now) > RELISTEN_S:
                gone.append(name)
            elif name not in self._opening:
                background_tasks.create(self._relisten(name), name=f"audio-relisten-{name}")
        for name in gone:
            self._stop_listening(name)
        if gone:
            self._draw_rows()
        return bool(gone)

    async def _relisten(self, name: str) -> None:
        """Leave the listened input's old Line and open the input of ``name`` again; off the event loop."""
        listened = self._listening.get(name)
        if listened is None or name in self._opening:
            return
        old, user = listened
        self._opening.add(name)
        line: InputLine | None = None
        try:
            await asyncio.to_thread(old.remove_user, user)  # a closed Line ignores it
            line = await asyncio.to_thread(self._state().listen, name, user)
        except Refusal:
            # Not open again yet (a revive holds it), or gone: the timer tries again until RELISTEN_S.
            logger.debug("listening to %s: the input did not open again yet", name, exc_info=True)
        finally:
            self._opening.discard(name)
        if line is None:
            return
        if self._listening.get(name) is not listened:  # stopped meanwhile
            threading.Thread(target=line.remove_user, args=(user,), daemon=True).start()
            return
        self._listening[name] = (line, user)
        self._lost.pop(name, None)

    def _stop_listening(self, name: str, *, redraw: bool = False) -> None:
        """Stop listening to ``name``, on a thread of its own: stopping a stream may take a moment."""
        self._lost.pop(name, None)
        listened = self._listening.pop(name, None)
        if listened is not None:
            line, user = listened
            threading.Thread(target=line.remove_user, args=(user,), daemon=True).start()
        if redraw:
            self._draw_rows()

    async def _test_tone(self, name: str) -> None:
        """Play the test tone on the output of ``name``, off the event loop; the button waits meanwhile.

        Its button is redrawn as *Playing…* at once, so ``client`` keeps the page to notify.
        """
        if not self._can_operate() or name in self._toning:
            return
        client = ui.context.client
        self._toning.add(name)
        self._draw_rows()
        try:
            await asyncio.to_thread(self._state().play_test_tone, name, ToneUser())
        except Refusal as exc:
            with client:
                ui.notify(exc.message, type="warning")
        finally:
            self._toning.discard(name)
        self._draw_rows()

    def _draw_unadded(self, name: str, sides: list[tuple[Kind, DeviceHealth]]) -> None:
        """A name a node uses that is no device here: why, and *Add* with that name (ADMIN)."""
        key = "-".join(name.split())
        with ui.column().classes(_LIST_BLOCK).mark(f"audio-device-unadded-{key}"):
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                ui.element("span").classes("hw-text-danger").style(f"{_DOT}; width: 6px; height: 6px")
                hui.subject(name).classes("truncate min-w-0")
                for kind, _health in sides:
                    hui.tag(_SIDE[kind])
                ui.space()
                if self._can_admin():
                    ui.button("Add", on_click=lambda n=name: self._open_form(None, suggested=n)).props(
                        "flat dense no-caps"
                    ).mark(f"audio-device-add-{key}")
            for kind, health in sides:
                hui.hint(f"{_SIDE[kind]} · {health.reason}").classes("truncate w-full hw-text-danger").mark(
                    f"audio-device-unadded-status-{key}-{kind}"
                )

    def _revive(self, name: str, kind: Kind) -> None:
        if not self._can_operate():
            return
        try:
            self._state().revive(name, kind)
        except Refusal as exc:
            ui.notify(exc.message, type="warning")
        self._draw_rows()
        self.wrapper.refresh_tab_bar()

    def _refresh(self) -> None:
        self._state().refresh()
        self._draw_rows()
        self.wrapper.refresh_tab_bar()

    # -- dialogs ------------------------------------------------------------------------

    def _new_dialog(self) -> ui.dialog:
        if self._dialog is not None and not self._dialog.is_deleted:
            self._dialog.delete()
        assert self._dialog_host is not None
        with self._dialog_host:
            self._dialog = ui.dialog().mark("audio-device-dialog")
        return self._dialog

    def _open_form(self, device: AudioDevice | None, *, suggested: str | None = None) -> None:
        """The dialog that adds a device, or edits ``device``: its name, its input and its output.

        ``suggested``, a name a graph uses, is the new device's name, and each side starts on the
        device the sound system lists under that name, if any.
        """
        state = self._state()
        dialog = self._new_dialog()
        values: dict[str, str] = {
            kind: (device.system_name(kind) or _NONE) if device is not None else _NONE for kind in KINDS
        }
        if device is None and suggested is not None:
            for kind in KINDS:
                entry = state.entry_for(suggested, kind)
                values[kind] = entry.name if entry is not None else _NONE
        with dialog, hui.dialog_card("w-[480px] max-w-full"):
            built_in = device is not None and device.built_in
            hui.heading(
                DEFAULT_DEVICE if built_in else "Edit device" if device is not None else "Add a device"
            )
            name = (
                hui.input_field(label="Name", value=device.name if device is not None else suggested or "")
                .props('autocomplete="off"')
                .mark("audio-device-form-name")
            )
            buffer_shown: list[Any] = []
            if built_in:
                name.set_visibility(False)
                hui.hint(
                    "Built in: its input and output are the devices the sound system chooses now. Only "
                    "its Minimum latency can change."
                ).mark("audio-device-form-builtin")
            else:
                for kind in KINDS:

                    def chosen(event: Any, k: Kind = kind) -> None:
                        values[k] = event.value or _NONE
                        for field in buffer_shown:  # the Minimum latency is an output's
                            field.set_visibility(bool(values["output"]))

                    hui.select_field(
                        label="Input" if kind == "input" else "Output",
                        options=_side_options(state, kind, values[kind]),
                        value=values[kind],
                        on_change=chosen,
                    ).classes("w-full").mark(f"audio-device-form-{kind}")
            saved_buffer = device.buffer_ms if device is not None else None
            buffer = (
                hui.number_field(
                    label="Minimum latency (ms)",
                    value=saved_buffer if saved_buffer is not None else DEFAULT_BUFFER_MS,
                    min=0,
                    max=MAX_BUFFER_MS,
                    step=10,
                    precision=0,
                )
                .tooltip(
                    "The least delay of the sound heard, the device's own latency included: each Device "
                    "Out on the output starts with the rest as audio ahead. When the program is busy "
                    "for longer, the sound drops out once and the delay rises to what the program "
                    "needs; 30 s after the last such hold it glides back. 0: as little as the device "
                    "allows. Where the device's own latency and a period take more, that is the least, "
                    "and Device Out's status says so. A change applies at once, with one dropout."
                )
                .mark("audio-device-form-buffer")
            )
            buffer.set_visibility(built_in or bool(values["output"]))
            buffer_shown.append(buffer)
            error = hui.error_label("").classes("whitespace-pre-line").mark("audio-device-dialog-error")
            error.set_visibility(False)

            def save() -> None:
                if not self._can_admin():
                    _show(error, NEEDS_ADMIN)
                    return
                output = values["output"] or None
                changed = AudioDevice(
                    DEFAULT_DEVICE if built_in else str(name.value or "").strip(),
                    None if built_in else values["input"] or None,
                    None if built_in else output,
                    _buffer_ms(buffer.value, saved_buffer) if built_in or output else None,
                )
                try:
                    state.save_device(changed, replaces=device.name if device is not None else None)
                except Refusal as exc:
                    _show(error, exc.message)
                    return
                dialog.close()
                self._draw_rows()
                self.wrapper.refresh_tab_bar()

            with hui.action_row().classes("mt-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat dense")
                hui.confirm_button("Save", on_click=save).mark("audio-device-dialog-save")
        dialog.open()

    def _confirm_delete(self, name: str) -> None:
        dialog = self._new_dialog()
        with dialog, hui.dialog_card("w-[360px] max-w-full"):
            hui.heading(f"Remove device '{name}'?")
            hui.hint("Graphs that use it show it as not added on this machine until it is added again.")
            with hui.action_row().classes("mt-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat dense")
                ui.button("Remove", on_click=lambda: self._delete(dialog, name)).props("flat dense").classes(
                    "hw-text-danger"
                ).mark("audio-device-delete-confirm")
        dialog.open()

    def _delete(self, dialog: ui.dialog, name: str) -> None:
        if self._can_admin():
            self._state().delete_device(name)
        dialog.close()
        self._draw_rows()
        self.wrapper.refresh_tab_bar()


def _any_in_use(state: AudioDevicesState) -> bool:
    """Whether a side of a device (System default or an added one) plays or records now."""
    return any(
        state.health(device.name, kind).state == "working"
        for device in [AudioDevice(DEFAULT_DEVICE), *state.devices().values()]
        for kind in KINDS
        if device.built_in or device.system_name(kind) is not None
    )


def _not_open(kind: Kind, health_state: str | None, can_operate: bool) -> str:
    """The numbers of a side that neither plays nor records: what opens it, when the device can open.

    A device not plugged in or not added opens for nothing here, and has no Listen or Test tone.
    """
    if health_state != "closed":
        return "not open"
    if kind == "input":
        return "not open: Listen opens it" if can_operate else "not open: records while a graph uses it"
    return f"not open: plays while a graph{' or the test tone' if can_operate else ''} uses it"


def _side_options(state: AudioDevicesState, kind: Kind, current: str) -> dict[str, str]:
    """The Input or Output menu: none, each device the sound system lists now, and ``current``."""
    options = {_NONE: "None"}
    for entry in state.entries(kind):
        options.setdefault(entry.name, label(entry, kind, sys.platform))
    if current and current not in options:
        options[current] = f"{current} (not plugged in)"
    return options


def _buffer_ms(value: Any, saved: int | None) -> int | None:
    """The Minimum latency to save from the field's ``value``; ``None`` for the default, as before."""
    if value is None or value == "":
        return saved
    buffer_ms = round(float(value))
    return None if saved is None and buffer_ms == DEFAULT_BUFFER_MS else buffer_ms


def _show(error: ui.label, message: str) -> None:
    error.set_text(message)
    error.set_visibility(True)
