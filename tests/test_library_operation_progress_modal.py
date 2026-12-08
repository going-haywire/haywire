"""Smoke tests for LibraryOperationProgressModal.finish() terminal-state branching.

These exercise the visibility / label / callback wiring rather than full DOM
rendering. The modal is constructed inside a NiceGUI page context using the
nicegui ``user_simulation`` helper directly (avoiding the user_plugin's
``main_file`` requirement, which is geared at full-app tests).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.library.identity import LibraryReloadAction
from haywire.ui.modals.install_progress_modal import (
    LibraryOperationProgressModal,
    PostInstallHints,
    library_operation_progress_modal,
)


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on the asyncio backend."""
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """Provide a NiceGUI ``User`` simulator without requiring a main_file."""
    async with user_simulation() as u:
        yield u


def _click_listeners(button: ui.button) -> list:
    """Return the click ``EventListener`` objects registered on ``button``.

    NiceGUI stores listeners on ``Element._event_listeners`` keyed by listener
    id; each listener exposes ``.type`` as camelCase (``'click'`` for click).
    Used to regression-test the handler-stacking bug: the old construction-
    time ``on_click=popup.close`` plus a ``finish()``-time ``.on('click', …)``
    would yield TWO click listeners; the fixed version yields exactly ONE.
    """
    return [listener for listener in button._event_listeners.values() if listener.type == "click"]


@pytest.mark.unit
@pytest.mark.anyio
async def test_finish_restart_registers_exactly_one_click_handler(user: User) -> None:
    """The restart terminal state's dismiss button gets exactly one handler.

    Regression guard: the old code wired ``on_click=popup.close`` at button
    construction, so adding a second handler via ``.on()`` in ``finish()``
    produced TWO listeners and the button did both things at once.
    """
    captured: dict[str, LibraryOperationProgressModal] = {}

    @ui.page("/")
    def page() -> None:
        modal = library_operation_progress_modal(title="Installing test…")
        modal.finish(hints=PostInstallHints(LibraryReloadAction.RESTART))
        captured["modal"] = modal

    await user.open("/")
    modal = captured["modal"]

    listeners = _click_listeners(modal._done_row[1])
    assert len(listeners) == 1, (
        f"Expected exactly 1 click listener on the dismiss button "
        f"(handler stacking would yield 2), got {len(listeners)}."
    )


@pytest.mark.unit
@pytest.mark.anyio
async def test_finish_done_registers_exactly_one_click_handler(user: User) -> None:
    """No-flags 'Done' button must register exactly one click handler that
    closes the popup. Regression-guards the implicit-else branch that used
    to rely on the construction-time ``on_click=popup.close``.
    """
    captured: dict[str, LibraryOperationProgressModal] = {}

    @ui.page("/")
    def page() -> None:
        modal = library_operation_progress_modal(title="Installing test…")
        modal.finish(hints=PostInstallHints())
        captured["modal"] = modal

    await user.open("/")
    modal = captured["modal"]

    listeners = _click_listeners(modal._done_row[1])
    assert len(listeners) == 1, (
        f"Expected exactly 1 click listener on the Done button, got {len(listeners)}."
    )
