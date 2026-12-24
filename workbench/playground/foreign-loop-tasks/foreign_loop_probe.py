"""A pytest plugin that records the NiceGUI background tasks of another event loop (#599).

NiceGUI 3.18 and 4.0 end a user simulation by waiting for every task in ``background_tasks``'
global set; one created on another event loop that never finishes makes that wait last forever,
and every later user simulation on the worker hangs on it too. NiceGUI 4.1 skips such tasks
(zauberzeug/nicegui#6509), and core requires it. The plugin finds the test that makes one:

- ``*.create.<worker>``: each ``background_tasks.create`` whose task belongs to a loop other than
  the caller's running one, or that is called outside the main thread, with the test and the stack;
- ``*.left.<worker>``: each task still pending after a test's teardown, once.

Both stay empty on a clean run. See README.md for how to run it.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import traceback
from typing import Any

import pytest
from nicegui import background_tasks

_OUT = os.environ["FOREIGN_LOOP_OUT"]
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
_current: dict[str, str | None] = {"test": None}
_reported: set[int] = set()
_create = background_tasks.create


def _write(kind: str, row: dict[str, Any]) -> None:
    with open(f"{_OUT}.{kind}.{_WORKER}", "a") as out:
        out.write(json.dumps(row) + "\n")


def _recording_create(awaitable: Any, *args: Any, **kwargs: Any) -> asyncio.Task:
    task = _create(awaitable, *args, **kwargs)
    try:
        running: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if task.get_loop() is not running or threading.current_thread() is not threading.main_thread():
        _write(
            "create",
            {
                "test": _current["test"],
                "thread": threading.current_thread().name,
                "task": task.get_name(),
                "same_loop": task.get_loop() is running,
                "stack": "".join(traceback.format_stack(limit=12)[-8:-1]),
            },
        )
    return task


background_tasks.create = _recording_create  # type: ignore[assignment]


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    _current["test"] = item.nodeid


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    yield
    tasks = set(background_tasks.running_tasks) | set(background_tasks.lazy_tasks_running.values())
    for task in tasks:
        if task.done() or id(task) in _reported:
            continue
        _reported.add(id(task))
        loop = task.get_loop()
        _write(
            "left",
            {
                "test": item.nodeid,
                "task": task.get_name(),
                "coro": getattr(task.get_coro(), "__qualname__", repr(task.get_coro())),
                "loop_closed": loop.is_closed(),
                "loop_running": loop.is_running(),
            },
        )
