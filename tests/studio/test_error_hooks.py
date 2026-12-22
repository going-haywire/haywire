"""The studio's error safety net: what escapes a UI handler, a thread or the event loop is recorded.

``ErrorHooks`` is what the studio installs on startup (``HaywireApp._install_error_hooks``). A
failure in a NiceGUI handler is recorded in the error ledger with the session of the page it
came from and toasted to the user who caused it; a ``Refusal`` that leaks is toasted with its own
message and not recorded, since it is an answer, not a failure (``docs/architecture/errors``).

Everything here is real: a page in NiceGUI's user simulation, a click on it, the session of a
real studio (``tests/graph_editor/real_editor.py``), a thread, the running event loop and a ledger
of the test's own. The hooks are given the session of a page as the studio's app looks it up. What
stands outside the process are the interpreter's own last-resort hooks, which ``install`` chains
to: each is a recorder here, so nothing is printed.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from nicegui import background_tasks, ui
from nicegui.testing import User

from haywire.core.errors import Refusal
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire_studio.error_hooks import ErrorHooks
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """A ledger of the test's own, so the entries it reads are the test's."""
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=10)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def last_resort() -> Iterator[dict[str, list[Any]]]:
    """The interpreter's hooks for a thread's and an uncaught failure, as recorders; put back after."""
    saved = (threading.excepthook, sys.excepthook)
    heard: dict[str, list[Any]] = {"thread": [], "uncaught": []}
    threading.excepthook = heard["thread"].append
    sys.excepthook = lambda *args: heard["uncaught"].append(args)
    yield heard
    threading.excepthook, sys.excepthook = saved


@dataclass
class Page:
    """A page with a button that raises what ``click`` is given, under the installed ``hooks``."""

    click: Callable[[Exception], None]
    hooks: ErrorHooks


@pytest.fixture
async def page(studio_user: User, studio: Any, ledger, last_resort) -> AsyncIterator[Page]:
    """Open the page; its client is the studio's session, as ``HaywireApp`` maps a window to its own."""
    to_raise: list[Exception] = []

    def fail() -> None:
        raise to_raise.pop()

    @ui.page("/")
    def _page() -> None:
        ui.button("Fail", on_click=fail)

    await studio_user.open("/")
    assert studio_user.client is not None
    sessions = {studio_user.client.id: studio.session}
    hooks = ErrorHooks(sessions.get)
    hooks.install()

    def click(exc: Exception) -> None:
        to_raise.append(exc)
        studio_user.find("Fail").click()

    yield Page(click, hooks)
    hooks.uninstall()


async def test_a_ui_failure_is_recorded_with_its_session_and_toasted(
    studio_user, studio, page, ledger
) -> None:
    studio.session.context.principal = "ann"

    page.click(RuntimeError("boom"))

    (entry,) = ledger.query().entries
    assert entry.operation == "UI handler"
    assert entry.details["principal"] == "ann"
    assert entry.details["session_id"] == studio.session.session_id
    assert len(studio_user.notify.messages) == 1


async def test_a_leaked_refusal_is_toasted_with_its_message_and_not_recorded(
    studio_user, page, ledger
) -> None:
    page.click(Refusal("Node is gone"))

    assert ledger.query().total == 0
    assert studio_user.notify.messages == ["Node is gone"]


async def test_a_failure_outside_any_page_is_recorded_and_toasted_to_no_one(
    studio_user, page, ledger
) -> None:
    """A background task belongs to no page: NiceGUI hands its failure to the app's handlers alone."""

    async def failing() -> None:
        raise RuntimeError("boom")

    background_tasks.create(failing())

    assert await eventually(lambda: ledger.query().total == 1)
    assert studio_user.notify.messages == []


async def test_a_refusal_leaked_outside_any_page_is_logged_and_not_recorded(
    studio_user, page, ledger, caplog
) -> None:
    """With no one to toast, the refusal's message goes to the log at INFO."""

    async def refusing() -> None:
        raise Refusal("Node is gone")

    with caplog.at_level(logging.INFO, logger="haywire_studio.error_hooks"):
        background_tasks.create(refusing())
        assert await eventually(
            lambda: any(
                r.levelno == logging.INFO and "Node is gone" in r.getMessage() for r in caplog.records
            )
        )

    assert ledger.query().total == 0
    assert studio_user.notify.messages == []


async def test_once_uninstalled_a_ui_failure_is_no_longer_recorded(page, ledger) -> None:
    page.hooks.uninstall()

    page.click(RuntimeError("boom"))

    assert ledger.query().total == 0


async def test_an_uncaught_failure_is_recorded_and_still_reaches_the_previous_hook(
    page, ledger, last_resort
) -> None:
    """The interpreter calls ``sys.excepthook`` for an exception nothing caught."""
    exc = RuntimeError("x")

    sys.excepthook(RuntimeError, exc, None)

    assert [e.operation for e in ledger.query().entries] == ["Uncaught"]
    assert last_resort["uncaught"] == [(RuntimeError, exc, None)]


async def test_uninstalling_puts_the_previous_process_hooks_back(page, ledger, last_resort) -> None:
    """A second studio in one process, or a test, must not find the first's hooks still chained."""
    page.hooks.uninstall()

    sys.excepthook(RuntimeError, RuntimeError("x"), None)
    thread = threading.Thread(target=lambda: 1 / 0)
    thread.start()
    thread.join()

    assert ledger.query().total == 0
    assert len(last_resort["uncaught"]) == 1
    assert len(last_resort["thread"]) == 1


async def test_a_thread_failure_is_recorded_and_still_reaches_the_previous_hook(
    page, ledger, last_resort
) -> None:
    thread = threading.Thread(target=lambda: 1 / 0)
    thread.start()
    thread.join()

    assert [e.operation for e in ledger.query().entries] == ["Thread"]
    assert len(last_resort["thread"]) == 1


async def test_an_event_loop_failure_is_recorded_and_still_reaches_the_previous_handler(
    ledger, last_resort
) -> None:
    """The handler asyncio calls for, say, a task whose exception nobody retrieved."""
    loop = asyncio.get_running_loop()
    heard: list[dict[str, Any]] = []
    previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, ctx: heard.append(ctx))
    hooks = ErrorHooks(lambda _client: None)
    hooks.install()
    try:
        failure = {"exception": RuntimeError("x"), "message": "x"}
        loop.call_exception_handler(failure)
    finally:
        hooks.uninstall()
        loop.set_exception_handler(previous)

    assert [e.operation for e in ledger.query().entries] == ["Asyncio"]
    assert heard == [failure]


async def test_an_event_loop_report_with_no_exception_is_logged_by_asyncio_and_not_recorded(
    ledger, last_resort, caplog
) -> None:
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    loop.set_exception_handler(None)
    hooks = ErrorHooks(lambda _client: None)
    hooks.install()
    try:
        with caplog.at_level(logging.ERROR, logger="asyncio"):
            loop.call_exception_handler({"message": "only a message"})
    finally:
        hooks.uninstall()
        loop.set_exception_handler(previous)

    assert ledger.query().total == 0
    assert any(r.name == "asyncio" and "only a message" in r.getMessage() for r in caplog.records)


async def test_installing_twice_chains_each_hook_once(page, ledger, last_resort) -> None:
    """``install`` is idempotent (its docstring): a failure is recorded and passed on once."""
    page.hooks.install()

    thread = threading.Thread(target=lambda: 1 / 0)
    thread.start()
    thread.join()

    assert ledger.query().total == 1
    assert len(last_resort["thread"]) == 1


async def test_uninstalling_keeps_a_hook_someone_else_set_since(page, ledger, last_resort) -> None:
    """``uninstall`` restores only what it replaced (its docstring); a later hook stays."""
    theirs: list[Any] = []
    sys.excepthook = lambda *args: theirs.append(args)

    page.hooks.uninstall()
    sys.excepthook(RuntimeError, RuntimeError("x"), None)

    assert len(theirs) == 1
    assert last_resort["uncaught"] == []


async def test_once_uninstalled_an_event_loop_failure_goes_to_the_previous_handler_alone(
    ledger, last_resort
) -> None:
    loop = asyncio.get_running_loop()
    heard: list[dict[str, Any]] = []
    previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, ctx: heard.append(ctx))
    hooks = ErrorHooks(lambda _client: None)
    hooks.install()
    hooks.uninstall()
    try:
        failure = {"exception": RuntimeError("x"), "message": "x"}
        loop.call_exception_handler(failure)
    finally:
        loop.set_exception_handler(previous)

    assert ledger.query().total == 0
    assert heard == [failure]
