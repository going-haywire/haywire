"""ProgressWidget: an empty bar while idle, a sweep while busy without a fraction, a fill with one.

The expected states are the widget's docstring: the text above the bar names what the node is
doing, and only while it is busy.
"""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import PROGRESS
from haywire.barn.builtin.widgets.progress_widget import ProgressWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, inside, only

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port() -> DataPort:
    return DataPort(
        registry_id="progress",
        registry_key=PROGRESS.class_identity.registry_key,
        label="Progress",
        id="progress",
        type_cls=PROGRESS,
        port_type=PortType.CONFIG,
    )


def _fill(widget: ProgressWidget) -> ui.element:
    (fill,) = [el for el in inside(widget, ui.element) if "hw-progress-fill" in el.classes]
    return fill


def _text(widget: ProgressWidget) -> str:
    return only(widget, ui.label).text.strip()


async def test_idle_shows_an_empty_bar_and_no_text(user: User) -> None:
    widget = await draw(user, lambda: ProgressWidget(_port()))

    assert _fill(widget).style["width"] == "0%"
    assert "hw-progress-sweep" not in _fill(widget).classes
    assert _text(widget) == ""


async def test_busy_without_a_fraction_sweeps_and_names_the_work(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: ProgressWidget(port))

    port.set_value(PROGRESS(active=True, label="inferring"))

    assert "hw-progress-sweep" in _fill(widget).classes
    assert _text(widget) == "inferring"


async def test_a_fraction_fills_the_bar_that_far(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: ProgressWidget(port))
    port.set_value(PROGRESS(active=True, label="tiles"))

    port.set_value(PROGRESS(active=True, fraction=0.4, label="tiles"))

    assert _fill(widget).style["width"] == "40.0%"
    assert "hw-progress-sweep" not in _fill(widget).classes


async def test_back_to_idle_empties_the_bar_and_clears_the_text(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: ProgressWidget(port))
    port.set_value(PROGRESS(active=True, label="inferring"))

    port.set_value(PROGRESS(label="stale"))

    assert _fill(widget).style["width"] == "0%"
    assert "hw-progress-sweep" not in _fill(widget).classes
    assert _text(widget) == ""
