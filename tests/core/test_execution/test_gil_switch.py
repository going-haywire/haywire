"""The thread switch interval is short while graphs run."""

from __future__ import annotations

import sys

import pytest

from haywire.core.execution import gil_switch


@pytest.fixture(autouse=True)
def _restored():
    # Interpreters that earlier tests never stopped may still hold the interval.
    while gil_switch.running_graphs():
        gil_switch.restore_after_run()
    yield
    while gil_switch.running_graphs():
        gil_switch.restore_after_run()


@pytest.mark.unit
def test_the_first_graph_shortens_and_the_last_restores():
    before = sys.getswitchinterval()
    gil_switch.shorten_for_run()
    assert sys.getswitchinterval() == pytest.approx(gil_switch.RUN_SWITCH_INTERVAL)
    gil_switch.shorten_for_run()
    gil_switch.restore_after_run()
    assert sys.getswitchinterval() == pytest.approx(gil_switch.RUN_SWITCH_INTERVAL), "one graph still runs"
    gil_switch.restore_after_run()
    assert sys.getswitchinterval() == pytest.approx(before)
