"""Flow meters on the haystack row: the bar and strip, lazy tooltips, the row hook-up and the setting."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import Client, ui

from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_haystack.editors.haystack_editor import HaystackEditor
from haybale_haystack.flow_meter import FlowMeterView, bar_signature, fill_step
from haybale_haystack.graph_entry import EntryKind
from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.execution.flow_metrics import (
    FlowReading,
    FlowSnapshot,
    GroupReading,
    MeterReading,
    Severity,
)
from haywire.core.session.context import SessionContext
from haywire.core.undo.no_op_history_manager import NoOpHistoryManager
from haywire.ui.editor.wrapper import EditorWrapper
from tests.access_stubs import TierStub

pytestmark = pytest.mark.unit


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


def _noop_page() -> None:
    pass


@pytest.fixture
def client():
    c = Client(cast(Any, _noop_page), request=None)
    with c:
        yield c


def _marked(client: Client, mark: str) -> list[Any]:
    return [el for el in client.elements.values() if el.props.get("data-hw-mark") == mark]


def _view(client: Client) -> FlowMeterView:
    with ui.row():
        view = FlowMeterView(lambda node_id: f"name of {node_id}")
        view.build()
    return view


def test_fill_step_rounds_to_ten_steps_and_clamps():
    assert [fill_step(x) for x in (-1, 0, 0.04, 0.05, 0.5, 0.96, 3)] == [0, 0, 0, 0, 5, 10, 10]


def test_a_bar_shows_the_larger_of_flow_and_runner_load():
    flow = _flow(load=0.1, group_load=0.8, severity=Severity.WARN)
    assert bar_signature(flow) == (Severity.WARN, 8)


def test_the_collapsed_bar_follows_the_worst_flow_and_redraws_only_on_change(client):
    view = _view(client)
    (bar,) = _marked(client, "flow-meter")
    (fill,) = bar.default_slot.children[:1]
    view.update(_reading([_flow(severity=Severity.WARN, load=0.7)]))
    assert fill._style["height"] == "70%"
    assert fill._style["background"] == "var(--hw-warning)"

    client.outbox.updates.clear()
    view.update(_reading([_flow(severity=Severity.WARN, load=0.72)]))
    assert fill.id not in client.outbox.updates, "the same colour and step does not touch the element"

    view.update(_reading([_flow(severity=Severity.ALERT, load=0.95)]))
    assert fill._style["background"] == "var(--hw-danger)"
    assert fill.id in client.outbox.updates


def test_a_click_opens_the_strip_with_one_bar_per_flow_in_order(client):
    view = _view(client)
    view.update(
        _reading(
            [_flow("b1", "B", Severity.ALERT, 0.95), _flow("b2", "B", Severity.OK, 0.1)],
            [_flow("a1", "A", Severity.OK, 0.2)],
        )
    )
    assert _marked(client, "flow-bar") == [], "nothing is drawn while collapsed"
    view._toggle()
    bars = _marked(client, "flow-bar")
    assert len(bars) == 3
    colours = [b.default_slot.children[0]._style["background"] for b in bars]
    assert colours[0] == "var(--hw-danger)"
    assert bars[2]._style.get("margin-right") == "5px", "a gap separates the groups"
    assert "margin-right" not in bars[0]._style
    assert "margin-right" not in bars[1]._style
    view._toggle()
    assert view._strip is not None
    assert view._strip.visible is False


def test_a_tooltip_is_written_when_it_opens_not_before(client):
    view = _view(client)
    view.update(_reading([_flow("a", load=0.5, queue_depth=3)]))
    view._toggle()
    tip = view._tips["a"]
    assert tip.text == ""
    view.update(_reading([_flow("a", load=0.5, queue_depth=9)]))
    assert tip.text == "", "a new reading sends no tooltip text"
    view._write_tip("a")
    assert "queue 9/100" in tip.text
    assert "name of node_a" in tip.text


# --- the row -------------------------------------------------------------------------------------


@dataclass
class _Editor:
    graph: object = None
    history_manager: Any = field(default_factory=NoOpHistoryManager)


class _Interpreter:
    def __init__(self) -> None:
        self.is_executing = True
        self.calls = 0

    def flow_metrics(self) -> list[FlowSnapshot]:
        self.calls += 1
        t = float(self.calls)
        return [
            FlowSnapshot("f1", "node_f1", "g", False, 0, 100, self.calls * 10, int(0.95e9 * t), 0, False, t),
        ]


@pytest.fixture(autouse=True)
def _restore_resolver():
    previous = access_provider()
    yield
    set_access_provider(previous)


def _row_editor(monkeypatch, *, executing: bool, enabled: bool = True):
    from nicegui import core

    monkeypatch.setattr(core, "loop", None)
    set_access_provider(TierStub(lambda name: AccessTier.ADMIN))
    interpreter = _Interpreter()
    node = SimpleNamespace(display_label="Block Ready")
    graph = SimpleNamespace(get_node_wrapper=lambda node_id: SimpleNamespace(node=node))
    entry = SimpleNamespace(
        binding_id="id",
        path=Path("/tmp/a.haywire"),
        unsaved=False,
        graph=graph,
        is_executing=executing,
        interpreter=interpreter if executing else None,
        kind=EntryKind.GRAPH,
        display_name="a",
    )
    hs = MagicMock()
    hs.entries_of_kind = MagicMock(side_effect=lambda kind: [entry] if kind.is_executable() else [])
    hs.get_by_id = MagicMock(return_value=entry)
    gas = GraphAppState()
    context = SessionContext(session_id="s1", app=MagicMock())
    context.principal = "someone"
    app_data = MagicMock()
    app_data.__getitem__.side_effect = lambda key: {HaystackState: hs, GraphAppState: gas}[key]
    context.app_data = app_data
    context.data[EditState].active_graph = None
    editor = HaystackEditor(cast(EditorWrapper, object()))
    monkeypatch.setattr(editor, "_flow_meters_enabled", lambda: enabled)
    return editor, context, interpreter


def _draw(editor: HaystackEditor, context: SessionContext) -> Client:
    client = Client(cast(Any, _noop_page), request=None)
    with client:
        with ui.column():
            editor._list_container = ui.column()
            editor._meter_timer = ui.timer(0.5, lambda: None, active=False)
            editor._render_list(context)
    return client


def test_a_running_graph_row_gets_a_meter_and_starts_the_timer(monkeypatch):
    editor, context, _ = _row_editor(monkeypatch, executing=True)
    client = _draw(editor, context)
    assert len(_marked(client, "flow-meter")) == 1
    assert list(editor._meters) == ["id"]
    assert editor._meter_timer is not None
    assert editor._meter_timer.active is True


def test_a_stopped_graph_row_has_no_meter_and_the_timer_stays_off(monkeypatch):
    editor, context, _ = _row_editor(monkeypatch, executing=False)
    client = _draw(editor, context)
    assert _marked(client, "flow-meter") == []
    assert editor._meter_timer is not None
    assert editor._meter_timer.active is False


def test_the_setting_turns_the_meters_off(monkeypatch):
    editor, context, _ = _row_editor(monkeypatch, executing=True, enabled=False)
    client = _draw(editor, context)
    assert _marked(client, "flow-meter") == []
    assert editor._meter_timer is not None
    assert editor._meter_timer.active is False


def test_a_sample_updates_the_meter_from_the_interpreter(monkeypatch):
    editor, context, interpreter = _row_editor(monkeypatch, executing=True)
    client = _draw(editor, context)
    editor._sample_meters(context)  # primes the sampler
    editor._sample_meters(context)
    (bar,) = _marked(client, "flow-meter")
    fill = bar.default_slot.children[0]
    assert interpreter.calls == 2
    assert fill._style["background"] == "var(--hw-danger)", "a Flow busy 95% of the time is red"


def test_the_flow_name_is_the_event_nodes_label_or_its_id(monkeypatch):
    editor, context, _ = _row_editor(monkeypatch, executing=True)
    entry = context.app_data[HaystackState].get_by_id("id")
    assert editor._flow_name(entry, "node_f1") == "Block Ready"
    entry.graph = SimpleNamespace(get_node_wrapper=lambda node_id: None)
    assert editor._flow_name(entry, "node_f1") == "node_f1"
