"""Flow meters on the haystack row: the bar and strip, lazy tooltips, the row hook-up and the setting.

The meter's drawing is tested on a page of NiceGUI's ``user`` fixture: a reading is a value
the test writes, and the user clicks the bar and opens its tooltips. The row's hook-up is
tested on the session's real Haystack editor, beside a graph that really runs: its timer reads
the run's counters and draws them.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_haystack.flow_meter import FlowMeterView, bar_signature, describe, fill_step
from haywire.core.execution.flow_metrics import FlowReading, GroupReading, MeterReading, Severity
from tests.haystack.real_haystack import make_runnable, open_haystack_editor
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _flow(flow_id="f", group="g", severity=Severity.OK, load=0.0, **fields: Any) -> FlowReading:
    values: dict[str, Any] = {
        "flow_id": flow_id,
        "entry_node_id": f"node_{flow_id}",
        "group_id": group,
        "drop_mode": False,
        "load": load,
        "group_load": load,
        "fill": 0.0,
        "frame_rate": 10.0,
        "drop_rate": 0.0,
        "recently_dropped": False,
        "dropped_total": 0,
        "queue_depth": 0,
        "queue_max": 100,
        "severity": severity,
    }
    values.update(fields)
    return FlowReading(**values)


def _reading(*groups: list[FlowReading]) -> MeterReading:
    return MeterReading(
        tuple(GroupReading(g[0].group_id, 0.0, max(f.severity for f in g), tuple(g)) for g in groups)
    )


def _marked(user: Any, mark: str) -> list[Any]:
    return [el for el in user.client.elements.values() if el.props.get("data-hw-mark") == mark]


def _fill(bar: Any) -> Any:
    """The element inside a bar whose height and colour show the load."""
    return bar.default_slot.children[0]


def _tip(bar: Any) -> Any:
    (tip,) = [el for el in bar.descendants() if isinstance(el, ui.tooltip)]
    return tip


def _hover(user: Any, bar: Any) -> str:
    """Open ``bar``'s tooltip as the browser does, and return what it shows."""
    tip = _tip(bar)
    UserInteraction(user, {tip}, None).trigger("beforeShow")  # Quasar's before-show, as NiceGUI names it
    return tip.text


def _click(user: Any, bar: Any) -> None:
    """Click the collapsed bar; its listener takes the click with ``.stop``, so the row behind does not."""
    UserInteraction(user, {bar}, None).trigger("click.stop")


async def _drawn(user: Any) -> FlowMeterView:
    """A meter built on a page, as a running graph's row builds one."""
    views: list[FlowMeterView] = []

    @ui.page("/")
    def _page() -> None:
        with ui.row():
            view = FlowMeterView(lambda node_id: f"name of {node_id}")
            view.build()
            views.append(view)

    await user.open("/")
    return views[0]


# ---------------------------------------------------------------------------
# What a reading draws
# ---------------------------------------------------------------------------


def test_fill_step_rounds_to_ten_steps_and_clamps():
    assert [fill_step(x) for x in (-1, 0, 0.04, 0.05, 0.5, 0.96, 3)] == [0, 0, 0, 0, 5, 10, 10]


def test_a_bar_shows_the_larger_of_flow_and_runner_load():
    flow = _flow(load=0.1, group_load=0.8, severity=Severity.WARN)
    assert bar_signature(flow) == (Severity.WARN, 8)


def test_the_tooltip_describes_a_block_mode_flow():
    text = describe(
        _flow(queue_depth=40, queue_max=100, dropped_total=3, recently_dropped=True), "Audio Event"
    )
    assert "Audio Event" in text
    assert "40/100" in text
    assert "3" in text


def test_the_tooltip_describes_a_drop_mode_flow():
    text = describe(_flow(drop_mode=True, drop_rate=0.25, dropped_total=7), "Camera")
    assert "Camera" in text
    assert "25%" in text
    assert "7" in text


async def test_the_collapsed_bar_follows_the_worst_flow_and_redraws_only_on_change(studio_user):
    view = await _drawn(studio_user)
    (bar,) = _marked(studio_user, "flow-meter")
    fill = _fill(bar)

    view.update(_reading([_flow(severity=Severity.WARN, load=0.7)]))
    assert fill.style["height"] == "70%"
    assert fill.style["background"] == "var(--hw-warning)"

    studio_user.client.outbox.updates.clear()
    view.update(_reading([_flow(severity=Severity.WARN, load=0.72)]))
    assert fill.id not in studio_user.client.outbox.updates, (
        "the same colour and step does not touch the element"
    )

    view.update(_reading([_flow(severity=Severity.ALERT, load=0.95)]))
    assert fill.style["background"] == "var(--hw-danger)"
    assert fill.id in studio_user.client.outbox.updates


async def test_an_empty_reading_draws_an_empty_bar(studio_user):
    view = await _drawn(studio_user)
    view.update(_reading([_flow(severity=Severity.ALERT, load=1.0)]))

    view.update(MeterReading(()))

    (bar,) = _marked(studio_user, "flow-meter")
    assert _fill(bar).style["height"] == "0%"


async def test_the_collapsed_bars_tooltip_describes_the_worst_flow(studio_user):
    """The sampler puts the worst Flow first; the one bar shows it, and so does its tooltip."""
    view = await _drawn(studio_user)
    view.update(_reading([_flow("busy", "B", Severity.ALERT, 0.9)], [_flow("calm", "C", load=0.1)]))
    (bar,) = _marked(studio_user, "flow-meter")

    text = _hover(studio_user, bar)

    assert "name of node_busy" in text
    assert "name of node_calm" not in text


async def test_a_click_opens_the_strip_with_one_bar_per_flow_in_order(studio_user):
    view = await _drawn(studio_user)
    view.update(
        _reading(
            [_flow("b1", "B", Severity.ALERT, 0.95), _flow("b2", "B", Severity.OK, 0.1)],
            [_flow("a1", "A", Severity.OK, 0.2)],
        )
    )
    assert _marked(studio_user, "flow-bar") == [], "nothing is drawn while collapsed"
    (meter,) = _marked(studio_user, "flow-meter")

    _click(studio_user, meter)

    bars = _marked(studio_user, "flow-bar")
    assert len(bars) == 3
    assert _fill(bars[0]).style["background"] == "var(--hw-danger)"
    assert bars[2].style.get("margin-right") == "5px", "a gap separates the groups"
    assert "margin-right" not in bars[0].style
    assert "margin-right" not in bars[1].style
    strip = bars[0].parent_slot.parent
    assert strip.visible is True

    _click(studio_user, meter)

    assert strip.visible is False


async def test_the_open_strip_is_redrawn_only_when_something_changes(studio_user):
    view = await _drawn(studio_user)
    view.update(_reading([_flow("a", load=0.5)]))
    _click(studio_user, _marked(studio_user, "flow-meter")[0])
    (first,) = _marked(studio_user, "flow-bar")

    view.update(_reading([_flow("a", load=0.52)]))
    assert _marked(studio_user, "flow-bar") == [first], "the same step keeps the same elements"

    view.update(_reading([_flow("a", load=0.9, severity=Severity.ALERT)]))
    (second,) = _marked(studio_user, "flow-bar")
    assert second is not first


async def test_a_tooltip_is_written_when_it_opens_not_before(studio_user):
    """A reading arrives twice a second: writing every tooltip each time would flood the browser."""
    view = await _drawn(studio_user)
    view.update(_reading([_flow("a", load=0.5, queue_depth=3)]))
    _click(studio_user, _marked(studio_user, "flow-meter")[0])
    (bar,) = _marked(studio_user, "flow-bar")
    assert _tip(bar).text == ""

    view.update(_reading([_flow("a", load=0.5, queue_depth=9)]))
    assert _tip(bar).text == "", "a new reading sends no tooltip text"

    text = _hover(studio_user, bar)
    assert "9/100" in text
    assert "name of node_a" in text


# ---------------------------------------------------------------------------
# The row of a running graph
# ---------------------------------------------------------------------------


@pytest.fixture
def meters_shown():
    """Set the library's Show flow meters setting for the test; put back after."""
    from haybale_haystack.settings.flow_meter_settings import FlowMeterSettings

    settings = FlowMeterSettings()
    kept = settings.show

    def set_shown(shown: bool) -> None:
        settings.show = shown

    yield set_shown
    settings.show = kept


def _timer(user: Any) -> Any:
    (timer,) = [el for el in user.client.elements.values() if isinstance(el, ui.timer)]
    return timer


def _runnable(haystack: Any, tmp_path: Any, *, running: bool) -> Any:
    entry = haystack.create_new()
    make_runnable(entry)
    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "a.haywire")
    if running:
        assert haystack.start_execution(entry).ok
    return entry


async def test_a_running_graphs_row_gets_a_meter_its_timer_reads(
    studio_user, studio, haystack, meters_shown, tmp_path
):
    meters_shown(True)
    entry = _runnable(haystack, tmp_path, running=True)
    try:
        await open_haystack_editor(studio_user, studio)

        (meter,) = _marked(studio_user, "flow-meter")
        assert _timer(studio_user).active is True
        assert await eventually(lambda: "background" in _fill(meter).style), "a reading of the run is drawn"
    finally:
        haystack.stop_execution(entry)


async def test_a_meters_tooltip_names_the_event_node_that_starts_the_flow(
    studio_user, studio, haystack, meters_shown, tmp_path
):
    meters_shown(True)
    entry = _runnable(haystack, tmp_path, running=True)
    begin = entry.graph.get_node_wrapper(next(iter(entry.graph.node_wrappers)))
    try:
        await open_haystack_editor(studio_user, studio)
        (meter,) = _marked(studio_user, "flow-meter")
        assert await eventually(lambda: "background" in _fill(meter).style), "a reading of the run is drawn"

        assert begin.node.display_label in _hover(studio_user, meter)
    finally:
        haystack.stop_execution(entry)


async def test_a_stopped_graphs_row_has_no_meter_and_its_timer_stays_off(
    studio_user, studio, haystack, meters_shown, tmp_path
):
    meters_shown(True)
    _runnable(haystack, tmp_path, running=False)

    await open_haystack_editor(studio_user, studio)

    assert _marked(studio_user, "flow-meter") == []
    assert _timer(studio_user).active is False


async def test_the_setting_turns_the_meters_off(studio_user, studio, haystack, meters_shown, tmp_path):
    meters_shown(False)
    entry = _runnable(haystack, tmp_path, running=True)
    try:
        await open_haystack_editor(studio_user, studio)

        assert _marked(studio_user, "flow-meter") == []
        assert _timer(studio_user).active is False
    finally:
        haystack.stop_execution(entry)


def _frame_rate(text: str) -> float:
    """The frame rate a Flow's tooltip shows, read from the line ``describe`` writes it on.

    The line is found by describing two readings that differ only in their rate, so the test
    reads the value without pinning the words around it (CS-V6).
    """
    slow, fast = (describe(_flow(frame_rate=rate), "x").splitlines() for rate in (0.0, 7.0))
    (line,) = [i for i, (a, b) in enumerate(zip(slow, fast, strict=True)) if a != b]
    (number,) = re.findall(r"\d+(?:\.\d+)?", text.splitlines()[line])
    return float(number)


async def test_the_meter_reads_the_frames_a_flow_runs_between_two_samples(
    studio_user, studio, haystack, meters_shown, tmp_path
):
    """A Flow's rates are the change between two readings, so the row keeps one sampler per graph.

    The test plays the event source: each Begin Play it dispatches is a frame of the Flow. The
    first reading of a Flow reports it idle; only a later one can show the frames run since.
    """
    from haywire.core.execution.event_source import SystemEventType

    meters_shown(True)
    entry = _runnable(haystack, tmp_path, running=True)
    try:
        await open_haystack_editor(studio_user, studio)
        (meter,) = _marked(studio_user, "flow-meter")
        assert await eventually(lambda: "background" in _fill(meter).style), "the first reading is drawn"
        assert _frame_rate(_hover(studio_user, meter)) == 0.0

        def frames_shown() -> bool:
            entry.interpreter.dispatch_system_event(SystemEventType.BEGIN_PLAY)
            return _frame_rate(_hover(studio_user, meter)) > 0.0

        assert await eventually(frames_shown), "a later reading shows the frames run"
    finally:
        haystack.stop_execution(entry)
