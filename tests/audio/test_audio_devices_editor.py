"""The Audio Devices editor: rows with health, admin gating, adding and removing a device."""

from __future__ import annotations

import threading
from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import numpy as np
import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_audio.editors.devices_editor import AudioDevicesEditor
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.states.devices_state import AudioDevicesState
from haybale_audio.value import AudioBlock
from haywire.core.access import AccessTier
from tests.audio.test_audio_devices_state import BUILT_IN, BUILTIN, HEADSET, FakeSystem
from tests.audio.test_device_out import Speaker

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


class _Harness:
    def __init__(self, tmp_path: Path, tier: AccessTier) -> None:
        self.tier = tier
        self.system = FakeSystem(BUILT_IN, HEADSET)
        self.state = AudioDevicesState()
        self.state.system = lambda: self.system
        self.state.list_path = lambda: tmp_path / "audio-devices.toml"
        self.state.watch_s = lambda: 60.0
        self.ctx = SimpleNamespace(
            data={},
            app_data={AudioDevicesState: self.state},
            principal="alice",
            can_access=lambda required: self.tier.satisfies(required),
        )
        self.wrapper = MagicMock()
        self.wrapper.label = None
        self.editor = AudioDevicesEditor(self.wrapper)
        self.container: ui.element | None = None
        self.tab: ui.element | None = None

    def mount(self) -> None:
        self.container = ui.column()
        self.tab = ui.row()
        self.redraw()

    def redraw(self) -> None:
        assert self.container is not None
        assert self.tab is not None
        self.container.clear()
        self.editor.draw(cast(Any, self.ctx), self.container)
        self.tab.clear()
        with self.tab:
            self.editor.draw_tab(cast(Any, self.ctx), orientation="vertical")

    def marked(self, mark: str, root: ui.element | None = None) -> list[ui.element]:
        root = root or self.container
        assert root is not None
        return [el for el in root.descendants() if mark in el._markers]

    def text(self, mark: str) -> str:
        return cast(ui.label, self.marked(mark)[0]).text


@pytest.fixture
def env(tmp_path: Path) -> Any:
    harnesses: list[_Harness] = []

    def make(tier: AccessTier = AccessTier.ADMIN) -> _Harness:
        harnesses.append(_Harness(tmp_path, tier))
        return harnesses[-1]

    yield make
    for harness in harnesses:
        harness.editor.cleanup()
        harness.state.on_disable()


async def _open(user: User, harness: _Harness) -> None:
    @ui.page("/")
    def page() -> None:
        harness.mount()

    await user.open("/")


def _one(user: User, marker: str, kind: type[Any]) -> Any:
    """The one element ``marker`` marks on the page; a dialog is not inside the editor's container."""
    elements = [el for el in user.find(marker=marker).elements if isinstance(el, kind)]
    assert len(elements) == 1, marker
    return elements[0]


def test_identity() -> None:
    identity = AudioDevicesEditor.class_identity
    assert identity.requires is AccessTier.VIEW
    assert identity.default_slot == "action"


@pytest.mark.anyio
async def test_system_default_is_a_row_with_both_sides_and_needs_no_setup(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    await _open(user, h)
    assert h.marked("audio-device-row-System-default")
    assert BUILT_IN in h.text("audio-device-status-System-default-input")
    assert BUILT_IN in h.text("audio-device-status-System-default-output")
    assert h.marked("audio-devices-empty")
    assert not h.marked("audio-device-edit-System-default"), "System default cannot be edited or removed"


@pytest.mark.anyio
async def test_each_added_device_shows_its_sides_and_their_health(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    h.state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    await _open(user, h)
    assert HEADSET in h.text("audio-device-status-Headset-output")
    assert "USB Microphone Mono" in h.text("audio-device-status-Mic-input")
    assert not h.marked("audio-device-status-Mic-output"), "Mic has no output"
    assert "hw-text-danger" in h.marked("audio-device-status-Mic-input")[0].classes
    assert "hw-text-danger" not in h.marked("audio-device-status-Headset-input")[0].classes


@pytest.mark.anyio
async def test_the_icon_has_a_dot_only_while_a_device_does_not_work(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    h.state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    await _open(user, h)
    assert h.marked("audio-devices-tab-dot", h.tab)
    h.system.devices.append("USB Microphone Mono")
    h.state.refresh()
    h.redraw()
    assert not h.marked("audio-devices-tab-dot", h.tab)


@pytest.mark.anyio
async def test_adding_editing_and_removing_need_admin(user: User, env: Any) -> None:
    h = env(AccessTier.EDIT)
    h.state.save_device(AudioDevice("Mic", input=HEADSET))
    await _open(user, h)
    assert h.marked("audio-devices-refresh")
    assert not h.marked("audio-devices-add")
    assert not h.marked("audio-device-edit-Mic")
    assert not h.marked("audio-device-delete-Mic")


@pytest.mark.anyio
async def test_an_admin_adds_a_device_from_what_the_sound_system_lists(user: User, env: Any) -> None:
    h = env()
    await _open(user, h)
    user.find(marker="audio-devices-add").click()
    user.find(marker="audio-device-form-name").type("Headset")
    select = _one(user, "audio-device-form-input", ui.select)
    assert HEADSET in select.options
    select.set_value(HEADSET)
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices() == {**BUILTIN, "Headset": AudioDevice("Headset", HEADSET, None)}
    assert h.marked("audio-device-row-Headset")


@pytest.mark.anyio
async def test_an_admin_sets_the_minimum_latency_of_a_device(user: User, env: Any) -> None:
    h = env()
    h.state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    await _open(user, h)
    user.find(marker="audio-device-edit-Speakers").click()
    field = _one(user, "audio-device-form-buffer", ui.number)
    assert field.value == 50, "a device that names none: the default"
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["Speakers"].buffer_ms is None, "left at the default: nothing saved"
    user.find(marker="audio-device-edit-Speakers").click()
    _one(user, "audio-device-form-buffer", ui.number).set_value(120)
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["Speakers"] == AudioDevice("Speakers", None, BUILT_IN, 120)


@pytest.mark.anyio
async def test_system_default_can_be_edited_for_its_minimum_latency_but_not_removed(
    user: User, env: Any
) -> None:
    h = env()
    await _open(user, h)
    assert h.marked("audio-device-edit-System-default")
    assert not h.marked("audio-device-delete-System-default")
    user.find(marker="audio-device-edit-System-default").click()
    assert user.find(marker="audio-device-form-builtin").elements
    await user.should_not_see(marker="audio-device-form-output")  # its sides are the system's
    _one(user, "audio-device-form-buffer", ui.number).set_value(150)
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["System default"].buffer_ms == 150


@pytest.mark.anyio
async def test_the_minimum_latency_shows_only_with_an_output(user: User, env: Any) -> None:
    h = env()
    h.state.save_device(AudioDevice("Mic", input=HEADSET))
    await _open(user, h)
    user.find(marker="audio-device-edit-Mic").click()
    dialog = h.editor._dialog
    assert dialog is not None
    (field,) = [el for el in dialog.descendants() if "audio-device-form-buffer" in el._markers]
    assert not field.visible, "an input has no Minimum latency"
    _one(user, "audio-device-form-output", ui.select).set_value(BUILT_IN)
    assert field.visible
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["Mic"].output == BUILT_IN


@pytest.mark.anyio
async def test_a_device_in_use_says_so(user: User, env: Any) -> None:
    from haybale_audio.io.device import DeviceOutput
    from tests.audio.test_device_out import FakeBackend

    h = env(AccessTier.VIEW)
    h.system.output = FakeBackend()
    h.state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    await _open(user, h)
    assert "in use" not in h.text("audio-device-status-Speakers-output")
    out = DeviceOutput(lines=h.state.lines, resolve=lambda: h.state.resolve("Speakers", "output"))
    out.write(AudioBlock.silence(2, 256, 48000))
    h.redraw()
    assert h.text("audio-device-status-Speakers-output").startswith("out · in use · ")
    out.close()


def _dot(h: Any, key: str) -> ui.element:
    return h.marked(f"audio-device-health-{key}")[0]


@pytest.mark.anyio
async def test_a_dot_tells_each_mode_and_the_icon_shows_a_device_in_use(user: User, env: Any) -> None:
    from haybale_audio.io.device import DeviceOutput
    from tests.audio.test_device_out import FakeBackend

    h = env(AccessTier.VIEW)
    h.system.output = FakeBackend()
    h.state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    h.state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    await _open(user, h)
    assert "hw-text-danger" in _dot(h, "Mic").classes, "does not work: red"
    available = _dot(h, "Speakers")
    assert "hw-text-success" in available.classes
    assert "opacity" in available._style, "available: light green"
    assert h.marked("audio-devices-tab-dot", h.tab), "a device that does not work comes first"
    assert not h.marked("audio-devices-tab-in-use", h.tab)

    h.system.devices.append("USB Microphone Mono")
    h.state.refresh()
    out = DeviceOutput(lines=h.state.lines, resolve=lambda: h.state.resolve("Speakers", "output"))
    out.write(AudioBlock.silence(2, 256, 48000))
    h.redraw()
    in_use = _dot(h, "Speakers")
    assert "hw-text-success" in in_use.classes
    assert "opacity" not in in_use._style, "in use: dark green"
    assert "opacity" in _dot(h, "Mic")._style, "Mic is available now"
    assert not h.marked("audio-devices-tab-dot", h.tab)
    assert h.marked("audio-devices-tab-in-use", h.tab)

    out.close()
    h.redraw()
    assert not h.marked("audio-devices-tab-in-use", h.tab)


@pytest.mark.anyio
async def test_a_refused_device_says_why_and_saves_nothing(user: User, env: Any) -> None:
    h = env()
    await _open(user, h)
    user.find(marker="audio-devices-add").click()
    user.find(marker="audio-device-form-name").type("Mic")
    user.find(marker="audio-device-dialog-save").click()
    error = _one(user, "audio-device-dialog-error", ui.label)
    assert error.visible, "a device needs an input or an output"
    assert error.text
    assert h.state.devices() == BUILTIN


@pytest.mark.anyio
async def test_save_rechecks_admin_at_the_click(user: User, env: Any) -> None:
    h = env()
    await _open(user, h)
    user.find(marker="audio-devices-add").click()
    user.find(marker="audio-device-form-name").type("Headset")
    _one(user, "audio-device-form-input", ui.select).set_value(HEADSET)
    h.tier = AccessTier.EDIT  # demoted while the dialog is open
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices() == BUILTIN


@pytest.mark.anyio
async def test_an_admin_removes_a_device(user: User, env: Any) -> None:
    h = env()
    h.state.save_device(AudioDevice("Mic", input=HEADSET))
    await _open(user, h)
    user.find(marker="audio-device-delete-Mic").click()
    user.find(marker="audio-device-delete-confirm").click()
    assert h.state.devices() == BUILTIN
    assert not h.marked("audio-device-row-Mic")


@pytest.mark.anyio
async def test_a_sound_system_without_a_watch_asks_for_refresh(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    await _open(user, h)
    assert h.marked("audio-devices-refresh-hint"), "no watch running: refresh reads the devices"
    h.state._watching = True
    h.redraw()
    assert not h.marked("audio-devices-refresh-hint")


@pytest.mark.anyio
async def test_refresh_reads_the_devices_again(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    h.state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    await _open(user, h)
    h.system.devices.append("USB Microphone Mono")
    user.find(marker="audio-devices-refresh").click()
    assert "hw-text-danger" not in h.marked("audio-device-status-Mic-input")[0].classes


class _User:
    """Stands in for a node's badge: something that uses a device name."""


@pytest.mark.anyio
async def test_a_machine_name_a_graph_uses_is_offered_for_adding_under_that_name(
    user: User, env: Any
) -> None:
    h = env()
    node = _User()
    h.state.note_use(node, HEADSET, "input")
    await _open(user, h)
    key = "-".join(HEADSET.split())
    assert "not added in Audio devices" in h.text(f"audio-device-unadded-status-{key}-input")
    user.find(marker=f"audio-device-add-{key}").click()
    assert _one(user, "audio-device-form-name", ui.input).value == HEADSET
    assert _one(user, "audio-device-form-input", ui.select).value == HEADSET
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()[HEADSET].input == HEADSET
    assert h.state.unadded() == {}
    assert not h.marked(f"audio-device-unadded-{key}")


@pytest.mark.anyio
async def test_names_in_use_offer_add_only_to_an_admin(user: User, env: Any) -> None:
    h = env(AccessTier.EDIT)
    node = _User()
    h.state.note_use(node, "Desk mic", "output")
    await _open(user, h)
    assert "not added on this machine" in h.text("audio-device-unadded-status-Desk-mic-output")
    assert not h.marked("audio-device-add-Desk-mic")


def _silent_input(h: Any, monkeypatch: pytest.MonkeyPatch, revive: bool | Exception) -> Any:
    """A Device In on the Headset that delivers nothing: silent after 0.2 s; ``revive`` is the fake's."""
    import importlib

    from haybale_audio.io.device import DeviceInput
    from tests.audio.test_device_in import FakeInputBackend

    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    monkeypatch.setattr(importlib.import_module("haybale_audio.states.devices_state"), "REVIVE_WAIT_S", 0.3)
    h.system.input = FakeInputBackend()
    h.system.revive_result = revive
    h.state.save_device(AudioDevice("Headset", input=HEADSET))
    device = DeviceInput(lines=h.state.lines, resolve=lambda: h.state.resolve("Headset", "input"))
    device.open()
    return device


@pytest.mark.anyio
async def test_a_silent_device_offers_revive_to_operators(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from haywire.api import Refusal
    from tests.wait import wait_until

    h = env(AccessTier.OPERATE)
    device = _silent_input(h, monkeypatch, Refusal("pactl is not installed"))
    try:
        await _open(user, h)
        user.find(marker="audio-device-fold-Headset").click()  # Revive is in the fold-out
        assert wait_until(lambda: "revive failed" in h.state.health("Headset", "input").reason)
        h.redraw()
        assert "silent, revive failed: pactl is not installed" in h.text("audio-device-status-Headset-input")
        assert len(h.marked("audio-device-revive-Headset-input")) == 1
        gate = threading.Event()
        h.system.on_revive = lambda kind, name: gate.wait(5.0)  # the revive runs until the test opens it
        h.system.revive_result = True  # revived, but it stays silent
        user.find(marker="audio-device-revive-Headset-input").click()
        assert wait_until(lambda: len(h.system.revived) == 2), "the button revives again"
        assert h.state.health("Headset", "input").reviving
        h.redraw()
        assert h.text("audio-device-status-Headset-input").endswith(": silent, reviving")
        assert not h.marked("audio-device-revive-Headset-input"), "no second revive while one runs"
        gate.set()
        assert wait_until(lambda: "still delivers no audio" in h.state.health("Headset", "input").reason)
    finally:
        device.close()


@pytest.mark.anyio
async def test_a_viewer_sees_the_revive_but_cannot_start_one(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from haywire.api import Refusal
    from tests.wait import wait_until

    h = env(AccessTier.VIEW)
    device = _silent_input(h, monkeypatch, Refusal("pactl is not installed"))
    try:
        await _open(user, h)
        user.find(marker="audio-device-fold-Headset").click()
        assert wait_until(lambda: "revive failed" in h.state.health("Headset", "input").reason)
        h.redraw()
        assert h.marked("audio-device-foldout-Headset")
        assert "revive failed" in h.text("audio-device-status-Headset-input")
        assert not h.marked("audio-device-revive-Headset-input")
    finally:
        device.close()


# -- the monitoring fold-out ------------------------------------------------------------------


async def _until(check: Any, timeout_s: float = 10.0) -> bool:
    """Wait for ``check`` while the event loop runs the editor's handlers (``wait_until`` would block it)."""
    import asyncio
    import time

    deadline = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(0.01)
    return True


def _with_streams(h: Any) -> tuple[Any, Any]:
    """Give the fake system backends that open, so Listen and the test tone have a Line to take."""
    from tests.audio.test_device_in import FakeInputBackend
    from tests.audio.test_device_out import FakeBackend

    h.system.input, h.system.output = FakeInputBackend(), FakeBackend()
    h.state.grace_s = lambda: 0.0
    return h.system.input, h.system.output


@pytest.mark.anyio
async def test_a_folded_out_row_shows_a_meter_and_the_numbers_of_each_side(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _open(user, h)
    assert h.marked("audio-device-level-Headset"), "folded in: the row bar"
    assert not h.marked("audio-device-foldout-Headset")
    user.find(marker="audio-device-fold-Headset").click()
    assert h.marked("audio-device-foldout-Headset")
    assert not h.marked("audio-device-level-Headset"), "folded out, the meters replace the bar"
    for kind in ("input", "output"):
        assert h.marked(f"audio-device-meter-Headset-{kind}")
        assert h.text(f"audio-device-numbers-Headset-{kind}").startswith("not open")
    assert not h.marked("audio-device-listen-Headset"), "a viewer cannot listen"
    assert not h.marked("audio-device-tone-Headset"), "nor play the test tone"
    h.redraw()
    assert h.marked("audio-device-foldout-Headset"), "the fold-out stays open across redraws"
    user.find(marker="audio-device-fold-Headset").click()
    assert not h.marked("audio-device-foldout-Headset")


@pytest.mark.anyio
async def test_the_meters_route_streams_the_slots_of_open_fold_outs_only(user: User, env: Any) -> None:
    from nicegui import app

    h = env(AccessTier.VIEW)
    await _open(user, h)
    assert h.editor._stream is None, "no route before a fold-out shows meters"
    user.find(marker="audio-device-fold-System-default").click()
    stream = h.editor._stream
    assert stream is not None
    assert len(stream.slots) == 2, "one slot per side"
    user.find(marker="audio-device-fold-System-default").click()
    assert stream.slots == []
    h.editor.cleanup()
    assert not any(getattr(r, "path", None) == stream.endpoint for r in app.routes), "removed by cleanup"


@pytest.mark.anyio
async def test_an_operator_listens_to_an_input_no_graph_uses(user: User, env: Any) -> None:
    h = env(AccessTier.OPERATE)
    backend, _ = _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _open(user, h)
    user.find(marker="audio-device-fold-Headset").click()
    user.find(marker="audio-device-listen-Headset").click()
    assert await _until(lambda: h.state.line_of("Headset", "input") is not None), "listening opens the input"
    assert await _until(lambda: "Headset" in h.editor._listening)
    h.redraw()
    assert _button_text(h, "audio-device-listen-Headset") == "Stop listening"
    backend.stream.feed(0.5)
    h.editor._sample()
    assert "48 kHz · 2 ch" in h.text("audio-device-numbers-Headset-input")
    user.find(marker="audio-device-fold-Headset").click()  # folding in stops listening
    assert await _until(lambda: h.state.line_of("Headset", "input") is None)
    assert not h.editor._listening


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("diagnostics", "while_fine", "after_a_dropout"),
    [("quiet", 2, 2), ("warnings", 2, 5), ("verbose", 5, 5)],
)
async def test_diagnostics_decides_when_a_fold_out_shows_its_numbers(
    user: User,
    env: Any,
    monkeypatch: pytest.MonkeyPatch,
    diagnostics: str,
    while_fine: int,
    after_a_dropout: int,
) -> None:
    """#446: the period, latency and dropouts cluttered every fold-out while nothing was wrong.

    The counts are the numbers the line shows: rate and channels; then period, latency, dropouts.
    """
    import re

    from haybale_audio.manager.diagnostics import Diagnostics

    h = env(AccessTier.OPERATE)
    backend, _ = _with_streams(h)
    monkeypatch.setattr(AudioDevicesEditor, "_diagnostics", lambda self: Diagnostics(diagnostics))
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _listening(user, h)
    backend.stream.feed(0.5)
    h.editor._sample()
    assert len(re.findall(r"\d+", h.text("audio-device-numbers-Headset-input"))) == while_fine
    backend.stream.feed(0.5, overflowed=True)
    h.editor._sample()
    assert len(re.findall(r"\d+", h.text("audio-device-numbers-Headset-input"))) == after_a_dropout


def _button_text(h: Any, marker: str) -> str:
    return cast(ui.button, h.marked(marker)[0]).text  # the listen and tone markers are on buttons


async def _listening(user: User, h: Any) -> Any:
    """Fold out the Headset and listen to its input; return the Line listened to."""
    await _open(user, h)
    user.find(marker="audio-device-fold-Headset").click()
    user.find(marker="audio-device-listen-Headset").click()
    assert await _until(lambda: "Headset" in h.editor._listening)
    return h.editor._listening["Headset"][0]


def _listened(h: Any) -> Any:
    listened = h.editor._listening.get("Headset")
    return listened[0] if listened is not None else None


@pytest.mark.anyio
async def test_listening_opens_the_input_again_when_its_line_closes(user: User, env: Any) -> None:
    """A revive on macOS and Windows closes the Line and lets its users open it again."""
    h = env(AccessTier.OPERATE)
    _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    line = await _listening(user, h)
    h.state.lines.reopen(line)
    assert line.closed
    h.editor._sample()
    assert await _until(lambda: _listened(h) is not line), "listening takes the new Line"
    assert not _listened(h).closed
    assert h.state.line_of("Headset", "input") is _listened(h)
    h.redraw()
    assert _button_text(h, "audio-device-listen-Headset") == "Stop listening"


@pytest.mark.anyio
async def test_listening_stops_when_its_input_is_unplugged(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib

    monkeypatch.setattr(importlib.import_module("haybale_audio.editors.devices_editor"), "RELISTEN_S", 0.0)
    h = env(AccessTier.OPERATE)
    _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    line = await _listening(user, h)
    h.system.unplug(HEADSET)
    h.state.refresh()

    def sampled() -> bool:
        h.editor._sample()
        return not h.editor._listening

    assert await _until(sampled), "it did not open again: listening stops"
    assert await _until(lambda: line.closed), "and leaves the old Line"
    assert not h.marked("audio-device-listen-Headset"), "no Listen for a device not plugged in"
    assert h.text("audio-device-numbers-Headset-input") == "not open", "nor a word of it"


@pytest.mark.anyio
async def test_listening_follows_an_edit_of_the_device_and_stops_without_an_input(
    user: User, env: Any
) -> None:
    h = env(AccessTier.ADMIN)
    _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    line = await _listening(user, h)
    h.state.save_device(AudioDevice("Headset", input=BUILT_IN, output=HEADSET), replaces="Headset")
    h.editor._draw_rows()  # as the change does
    assert await _until(lambda: _listened(h) is not line), "the name now opens another input"
    assert await _until(lambda: line.closed), "the old one is left"
    moved = _listened(h)
    assert moved.key == ("input", h.state.resolve("Headset", "input"))
    h.state.save_device(AudioDevice("Headset", output=HEADSET), replaces="Headset")
    h.editor._draw_rows()
    assert not h.editor._listening, "no input to listen to"
    assert await _until(lambda: moved.closed)


@pytest.mark.anyio
async def test_cleanup_removes_the_route_and_stops_listening_with_the_state_gone(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nicegui import app

    h = env(AccessTier.OPERATE)
    _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    line = await _listening(user, h)
    stream = h.editor._stream
    assert stream is not None

    def gone() -> Any:
        raise KeyError("AudioDevicesState")  # a library reload took it

    monkeypatch.setattr(h.editor, "_state", gone)
    h.editor.cleanup()
    assert not any(getattr(r, "path", None) == stream.endpoint for r in app.routes)
    assert await _until(lambda: line.closed)


@pytest.mark.anyio
async def test_the_row_bar_of_a_device_that_does_not_work_is_full_and_red(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    h.system.unplug(HEADSET)
    h.state.refresh()
    await _open(user, h)
    fill = h.marked("audio-device-level-Headset")[0].default_slot.children[0]
    h.editor._sample()
    assert fill.style["width"] == "100%"
    assert fill.style["background"] == "var(--hw-danger)"


@pytest.mark.anyio
async def test_turning_the_meters_off_releases_an_open_fold_out(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nicegui import app

    h = env(AccessTier.VIEW)
    await _open(user, h)
    user.find(marker="audio-device-fold-System-default").click()
    stream = h.editor._stream
    assert stream is not None
    monkeypatch.setattr(AudioDevicesEditor, "_meters_on", lambda self: False)
    h.editor._draw_rows()
    assert not h.editor._slots, "no taps"
    assert h.editor._stream is None
    assert not any(getattr(r, "path", None) == stream.endpoint for r in app.routes), "no route"
    assert h.marked("audio-device-foldout-System-default"), "the fold-out stays, without meters"


@pytest.mark.anyio
async def test_an_operator_plays_the_test_tone_on_an_output(user: User, env: Any) -> None:
    h = env(AccessTier.OPERATE)
    _, backend = _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _open(user, h)
    user.find(marker="audio-device-fold-Headset").click()
    assert backend.stream is None, "never without a click"
    with Speaker(backend) as speaker:
        user.find(marker="audio-device-tone-Headset").click()
        assert await _until(lambda: any(np.abs(period).max() > 0.05 for period in list(speaker.played)))
        assert await _until(lambda: not h.editor._toning), "the tone ends by itself"
    assert await _until(lambda: h.state.line_of("Headset", "output") is None), "and leaves the Line"


@pytest.mark.anyio
async def test_the_meters_setting_off_leaves_the_numbers_and_the_buttons(
    user: User, env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = env(AccessTier.OPERATE)
    _with_streams(h)
    monkeypatch.setattr(AudioDevicesEditor, "_meters_on", lambda self: False)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _open(user, h)
    assert not h.marked("audio-device-level-Headset")
    user.find(marker="audio-device-fold-Headset").click()
    assert not h.marked("audio-device-meter-Headset-input")
    assert h.editor._stream is None, "no route at all"
    assert h.marked("audio-device-numbers-Headset-input")
    assert h.marked("audio-device-listen-Headset")
    assert h.marked("audio-device-tone-Headset")


@pytest.mark.anyio
async def test_a_test_tone_on_a_device_not_plugged_in_says_why(user: User, env: Any) -> None:
    h = env(AccessTier.OPERATE)
    _with_streams(h)
    h.state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    await _open(user, h)
    user.find(marker="audio-device-fold-Headset").click()
    h.system.unplug(HEADSET)  # after the fold-out drew its button
    h.state.refresh()  # the watch thread lists again in its own time; the click must not race it
    user.find(marker="audio-device-tone-Headset").click()
    await user.should_see("not plugged in")
    assert not h.editor._toning
