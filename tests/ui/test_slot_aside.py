"""Tests for AsideSlot — the ASIDE column, opened and closed from the top bar.

The column is closed by default, hides with its tab bar, opens on a reveal, and
while closed shows each editor's tab interior next to its top-bar toggle.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui.app.aside_slot import AsideSlot
from haywire.ui.editor.identity import OpenBehavior, SlotName

_ALLOW_ALL_SESSION = SimpleNamespace(context=SimpleNamespace(can_access=lambda required: True))


class _FakeRegistry:
    """The slice of EditorRegistry a slot and its wrappers touch."""

    def __init__(self, by_slot: dict | None = None) -> None:
        self._by_slot = by_slot or {}

    def add_batch_event_subscriber(self, _cb) -> None:
        pass

    def remove_batch_event_subscriber(self, _cb) -> None:
        pass

    def add_event_subscriber(self, _key, _cb) -> None:
        pass

    def remove_event_subscriber(self, _key, _cb) -> None:
        pass

    def get_by_default_slot(self, slot_name) -> dict:
        return self._by_slot.get(slot_name, {})

    def get_by_key(self, _key):
        return None


def _editor_cls(key: str, opens: OpenBehavior = OpenBehavior.ON_CONTEXT) -> type:
    return type(
        f"_E_{key}",
        (),
        {
            "class_identity": SimpleNamespace(
                registry_key=key, label=key, icon="extension", opens=opens, default_slot=SlotName.ASIDE
            )
        },
    )


def _aside(*, visible: bool = False, size: int = 360) -> AsideSlot:
    return AsideSlot(
        session=cast(Any, _ALLOW_ALL_SESSION),
        name=SlotName.ASIDE,
        registry=cast(Any, _FakeRegistry()),
        bar_place="top",
        visible=visible,
        size=size,
    )


def _buttons(box: ui.element) -> list[ui.button]:
    return [e for e in box.descendants() if isinstance(e, ui.button)]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


async def _render(user: User, slot: AsideSlot, keys: tuple[str, ...] = ()) -> ui.row:
    """Render ``slot`` with one binding per key, and its toggle; return the toggle's box."""
    captured: dict[str, ui.row] = {}

    @ui.page("/")
    def page() -> None:
        for key in keys:
            slot.add_binding(editor_key=key, editor_cls=cast(Any, _editor_cls(key)))
        if slot.bindings:
            slot._active = slot.bindings[0]
        with ui.row() as row:
            slot.render(row)
        with ui.row() as toggle_box:
            slot.render_toggle(toggle_box)
        captured["toggle_box"] = toggle_box

    await user.open("/")
    return captured["toggle_box"]


@pytest.mark.unit
def test_open_state_and_width_round_trip_through_the_snapshot() -> None:
    slot = _aside(visible=True, size=420)
    snapshot = slot.to_snapshot()
    assert snapshot["visible"] is True
    assert snapshot["size"] == 420

    restored = _aside()
    restored.populate_from_snapshot(snapshot)
    assert restored.visible is True
    assert restored._size == 420
