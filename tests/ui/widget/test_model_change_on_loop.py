"""A port written from a worker thread redraws its widget on NiceGUI's event loop (#456).

NiceGUI's outbox is not thread-safe: an element updated from another thread changes the
outbox's dictionary while the loop iterates it, and the loop raises
(``.insights/project_widget_written_from_worker_thread.md``). A node's worker writes its
ports on its own thread, so the widget's ``on_model_changed`` must run on the loop.

A test that holds the loop while a worker writes runs the worker and joins it in the
test body, which runs on the loop: nothing the writes hand to the loop runs until the
test yields.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.basic_widgets import LabelWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import draw, only, root

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


class _CountedLabel(LabelWidget):
    """A label that counts its ``on_model_changed`` calls."""

    def __init__(self, port: DataPort) -> None:
        super().__init__(port)
        self.shown: list[Any] = []

    def on_model_changed(self, value: Any) -> None:
        super().on_model_changed(value)
        self.shown.append(value)


def _port() -> DataPort:
    port = DataPort(
        registry_id="status",
        registry_key=STRING.class_identity.registry_key,
        label="Status",
        id="status",
        type_cls=STRING,
        port_type=PortType.CONFIG,
    )
    port.set_value("idle")
    return port


def _record_update_threads(widget: Any) -> list[int]:
    """Record from now on the thread each update of the widget's page is queued from."""
    outbox = root(widget).client.outbox
    threads: list[int] = []
    enqueue = outbox.enqueue_update

    def enqueue_update(element: Any) -> None:
        threads.append(threading.get_ident())
        enqueue(element)

    outbox.enqueue_update = enqueue_update  # type: ignore[method-assign]  # recorded on this outbox only
    return threads


def _on_worker_thread(write: Callable[[], None]) -> None:
    """Run ``write`` on a thread of its own and wait for it, holding the loop meanwhile."""
    worker = threading.Thread(target=write)
    worker.start()
    worker.join()


async def test_a_write_from_a_worker_thread_updates_the_page_on_the_loop(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: _CountedLabel(port))
    threads = _record_update_threads(widget)

    _on_worker_thread(lambda: port.set_value("running"))

    assert await eventually(lambda: only(widget, ui.label).text == "running")
    assert threads, "the label was updated"
    assert set(threads) == {threading.get_ident()}


async def test_a_write_on_the_loop_updates_the_widget_before_it_returns(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: _CountedLabel(port))
    threads = _record_update_threads(widget)

    port.set_value("running")

    assert only(widget, ui.label).text == "running"
    assert threads, "the label was updated"
    assert set(threads) == {threading.get_ident()}


async def test_fast_writes_from_a_thread_show_the_latest_value_once(user: User) -> None:
    """A worker writing faster than the loop runs costs one redraw, of the last value, not one per write."""
    port = _port()
    widget = await draw(user, lambda: _CountedLabel(port))
    drawn = len(widget.shown)

    def write_many() -> None:
        for i in range(200):
            port.set_value(f"block {i}")

    _on_worker_thread(write_many)

    assert await eventually(lambda: only(widget, ui.label).text == "block 199")
    assert widget.shown[drawn:] == ["block 199"]


async def test_a_widget_cleaned_up_before_its_redraw_runs_draws_nothing(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: _CountedLabel(port))
    drawn = len(widget.shown)

    _on_worker_thread(lambda: port.set_value("running"))
    with root(widget).client:
        root(widget).delete()  # the card redrawn: its old widget is cleaned up
    # Nothing to wait for: the redraw the write handed to the loop is due within a tick.
    await asyncio.sleep(0.2)

    assert widget.shown[drawn:] == []
