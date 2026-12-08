"""The Audio Devices editor: rows with health, admin gating, adding and removing a device."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_audio.editors.devices_editor import AudioDevicesEditor
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.states.devices_state import AudioDevicesState
from haywire.core.access import AccessTier
from tests.audio.test_audio_devices_state import BUILT_IN, BUILTIN, HEADSET, FakeSystem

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
async def test_an_admin_sets_the_device_buffer_of_a_device(user: User, env: Any) -> None:
    h = env()
    h.state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    await _open(user, h)
    user.find(marker="audio-device-edit-Speakers").click()
    field = _one(user, "audio-device-form-buffer", ui.number)
    assert field.value == 300, "a device that names none: the default"
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["Speakers"].buffer_ms is None, "left at the default: nothing saved"
    user.find(marker="audio-device-edit-Speakers").click()
    _one(user, "audio-device-form-buffer", ui.number).set_value(120)
    user.find(marker="audio-device-dialog-save").click()
    assert h.state.devices()["Speakers"] == AudioDevice("Speakers", None, BUILT_IN, 120)


def _dot(h: Any, key: str) -> ui.element:
    return h.marked(f"audio-device-health-{key}")[0]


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
