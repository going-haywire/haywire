"""AudioDevicesEditor — this machine's audio devices and whether each works now (ACTION slot).

Everyone who can view sees the devices; adding, editing and removing one changes this machine, so
it needs ADMIN. Each row's dot tells its device's mode: red, it does not work (the reason shows
below); light green, available; dark green, in use. The editor's icon carries a red dot while a
device does not work, else a dark green one while a device is in use, so both show with the editor
closed.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from nicegui import ui

from haybale_audio.icons import icon as icons
from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import Kind, label
from haybale_audio.manager.device_list import DEFAULT_BUFFER_MS, MAX_BUFFER_MS, AudioDevice
from haybale_audio.manager.health import DeviceHealth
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

NEEDS_ADMIN = "Adding a device changes this machine: it needs an admin."
REVIVE_TIP = (
    "Open, but it delivers or takes no audio. On Linux PipeWire suspends and resumes it; on macOS and "
    "Windows its stream is opened again."
)


@editor(
    label="Audio Devices",
    icon=icons.devices,
    default_slot=SlotName.ACTION,
    requires=AccessTier.VIEW,
    description="This machine's audio devices and whether each works now",
)
class AudioDevicesEditor(BaseEditor):
    """System default and each added device, with its input and output and whether each works now.

    A row shows the device's name, a tag per side (`in`, `out`) and, below, what the sound system
    lists for each side now, whether a node uses it (`in use`), or why it does not work: not
    plugged in, not added on this machine, silent (open, but it delivers or takes no audio), or the
    device list cannot be read. With ADMIN a device can be added, edited and removed, with its
    output's Device Buffer: the audio the device holds ahead, shared by every Device Out on it. The
    refresh button reads the devices again at once.

    A silent side is revived once by itself, and its line offers *Revive* (OPERATE) to try again:
    on Linux the sound server suspends and resumes the device (PipeWire's Pulse layer, ``pactl``),
    on macOS and Windows its stream is opened again. Its line says ``silent, reviving`` meanwhile,
    and why a revive failed.

    System default is a device too, always first: its input and output are the devices the sound
    system chooses now. It is built in, so it cannot be removed or renamed; editing it changes its
    Device Buffer only.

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
            self._dialog_host = root
        self._draw_rows()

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

    def _draw_row(self, name: str, sides: list[tuple[Kind, DeviceHealth]], device: AudioDevice) -> None:
        """A mode dot, the name, a tag per side and the actions; each side's health on a line below.

        System default, built in, can be edited (its Device Buffer) but not removed.
        """
        key = "-".join(name.split())  # a marker is one word
        healthy = all(health.healthy for _, health in sides)
        in_use = healthy and any(health.state == "working" for _, health in sides)
        with ui.column().classes(_LIST_BLOCK).mark(f"audio-device-row-{key}"):
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                dot = ui.element("span").classes("hw-text-success" if healthy else "hw-text-danger")
                light = "" if in_use or not healthy else f"; {_AVAILABLE}"
                dot.style(f"{_DOT}; width: 6px; height: 6px{light}")
                dot.tooltip("in use" if in_use else "available" if healthy else "does not work")
                dot.mark(f"audio-device-health-{key}")
                hui.subject(name).classes("truncate min-w-0")
                for kind, _health in sides:
                    hui.tag(_SIDE[kind])
                ui.space()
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
                with ui.row().classes("w-full items-center gap-1 no-wrap"):
                    hint = hui.hint(text).classes("truncate min-w-0 flex-1")
                    hint.tooltip(f"{health.state}: {health.reason}")
                    if not health.healthy:
                        hint.classes("hw-text-danger")
                    hint.mark(f"audio-device-status-{key}-{kind}")
                    if health.state == "silent" and not health.reviving and self._can_operate():
                        revive = ui.button("Revive", on_click=lambda n=name, k=kind: self._revive(n, k))
                        revive.props("flat dense no-caps").tooltip(REVIVE_TIP)
                        revive.mark(f"audio-device-revive-{key}-{kind}")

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
                    "its Device Buffer can change."
                ).mark("audio-device-form-builtin")
            else:
                for kind in KINDS:

                    def chosen(event: Any, k: Kind = kind) -> None:
                        values[k] = event.value or _NONE
                        for field in buffer_shown:  # the Device Buffer is an output's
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
                    label="Device Buffer (ms)",
                    value=saved_buffer if saved_buffer is not None else DEFAULT_BUFFER_MS,
                    min=0,
                    max=MAX_BUFFER_MS,
                    step=10,
                    precision=0,
                )
                .tooltip(
                    "Audio the output holds ahead, shared by every Device Out on it. It keeps playing "
                    "while the program is busy for less than this, and delays the sound as much; 0 uses "
                    "the device's default. On Linux it is at least two of PipeWire's periods."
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


def _side_options(state: AudioDevicesState, kind: Kind, current: str) -> dict[str, str]:
    """The Input or Output menu: none, each device the sound system lists now, and ``current``."""
    options = {_NONE: "None"}
    for entry in state.entries(kind):
        options.setdefault(entry.name, label(entry, kind, sys.platform))
    if current and current not in options:
        options[current] = f"{current} (not plugged in)"
    return options


def _buffer_ms(value: Any, saved: int | None) -> int | None:
    """The Device Buffer to save from the field's ``value``; ``None`` for the default, as before."""
    if value is None or value == "":
        return saved
    buffer_ms = round(float(value))
    return None if saved is None and buffer_ms == DEFAULT_BUFFER_MS else buffer_ms


def _show(error: ui.label, message: str) -> None:
    error.set_text(message)
    error.set_visibility(True)
