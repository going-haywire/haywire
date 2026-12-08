"""``hui.key_hint`` and ``hui.icon_action(command=...)`` — a command's shortcut, shown where offered."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import ClassVar

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.signals import EditorCommand
from haywire.ui import elements as hui


@dataclass(frozen=True, kw_only=True)
class _Unbound(EditorCommand):
    command_id: ClassVar[str] = "test.unbound"
    label: ClassVar[str] = "Unbound"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.mark.unit
@pytest.mark.anyio
async def test_key_hint_of_an_unbound_command_renders_nothing(user: User) -> None:
    captured: dict[str, ui.element] = {}

    @ui.page("/")
    def page() -> None:
        with ui.row() as host:
            hui.key_hint(_Unbound)
        captured["host"] = host

    await user.open("/")

    assert list(captured["host"].descendants()) == []
