"""Farmhand activity tracking — the record store, and what the presence row reads off it."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from haywire.core.farmhand.activity import HISTORY_LIMIT, PAYLOAD_CHAR_CAP, ActivityTracker

pytestmark = pytest.mark.unit


@pytest.fixture
def tracker():
    return ActivityTracker()


# -- store mechanics ---------------------------------------------------------


def test_a_finished_call_stops_being_current_and_becomes_last(tracker):
    token = tracker.start("builder", "haybale-graph-editor_add_node")
    tracker.finish(token)

    assert tracker.current("builder") is None
    last = tracker.last("builder")
    assert last is not None
    assert last.tool == "haybale-graph-editor_add_node"
    assert last.ok is True
    assert last.running is False


def test_a_failed_call_records_its_error(tracker):
    token = tracker.start("builder", "haybale-haystack_save_graph")
    tracker.finish(token, ok=False, error="[save_failed] disk full")

    last = tracker.last("builder")
    assert last is not None
    assert last.ok is False
    assert last.error == "[save_failed] disk full"


def test_finishing_one_of_two_concurrent_calls_leaves_the_other_running(tracker):
    first = tracker.start("builder", "first")
    tracker.start("builder", "second")
    tracker.finish(first)

    current = tracker.current("builder")
    assert current is not None
    assert current.tool == "second"


def test_finish_with_an_unknown_token_is_ignored(tracker):
    # Called from an `except` block that is about to re-raise the real error —
    # a bookkeeping slip must not become a second exception.
    tracker.finish(9999)
    assert tracker.recent() == []


def test_finish_if_running_closes_an_open_call_and_reports_that_it_did(tracker):
    token = tracker.start("builder", "haybale-studio_verify_component")

    assert tracker.finish_if_running(token) is True
    last = tracker.last("builder")
    assert last is not None
    assert last.ok is False
    assert last.error == "cancelled"


def test_history_is_capped_and_newest_first(tracker):
    for index in range(HISTORY_LIMIT + 10):
        tracker.finish(tracker.start("builder", f"tool_{index}"))

    recent = tracker.recent()
    assert len(recent) == HISTORY_LIMIT
    assert recent[0].tool == f"tool_{HISTORY_LIMIT + 9}"


# -- what the presence row surfaces -----------------------------------------


@pytest.fixture
def seen_builder():
    """Put agent 'builder' in the presence window, and clean up after."""
    import time

    from haywire.core.access.presence import agents_seen

    agents_seen().clear()
    agents_seen()["builder"] = time.monotonic()
    yield
    agents_seen().clear()


@pytest.fixture
def clean_tracker():
    """The presence row reads the process-wide tracker; isolate it per test."""
    from haywire.core.farmhand.activity import get_activity_tracker

    get_activity_tracker().clear()
    yield get_activity_tracker()
    get_activity_tracker().clear()


def _empty_manager():
    manager = MagicMock()
    manager.active_sessions = {}
    return manager


def _agent_entry():
    from haywire.core.access.presence import collect_presence

    entries = collect_presence(_empty_manager())
    return next(e for e in entries if e.name == "builder")


def test_agent_mid_call_shows_the_running_tool(seen_builder, clean_tracker):
    clean_tracker.start("builder", "haybale-graph-editor_add_node")

    entry = _agent_entry()
    assert entry.running_tool == "haybale-graph-editor_add_node"


def test_agent_after_a_call_shows_it_as_last_not_running(seen_builder, clean_tracker):
    clean_tracker.finish(clean_tracker.start("builder", "haybale-graph-editor_add_node"))

    entry = _agent_entry()
    assert entry.running_tool == ""
    assert entry.last_tool == "haybale-graph-editor_add_node"
    assert entry.last_ok is True


def test_agent_after_a_failed_call_reports_it_failed(seen_builder, clean_tracker):
    token = clean_tracker.start("builder", "haybale-haystack_save_graph")
    clean_tracker.finish(token, ok=False, error="[save_failed] nope")

    entry = _agent_entry()
    assert entry.last_tool == "haybale-haystack_save_graph"
    assert entry.last_ok is False


# -- running_calls (what the activity editor lists) --------------------------


def test_running_calls_lists_every_in_flight_call_newest_first(tracker):
    tracker.start("builder", "first")
    tracker.start("other", "second")

    running = tracker.running_calls()
    assert [r.tool for r in running] == ["second", "first"]


def test_running_calls_drops_finished_calls(tracker):
    token = tracker.start("builder", "done")
    tracker.start("builder", "still_going")
    tracker.finish(token)

    assert [r.tool for r in tracker.running_calls()] == ["still_going"]


# -- arguments/result capture (2026-08-18 expansion) --------------------------


def test_a_finished_call_carries_its_serialized_result(tracker):
    token = tracker.start("builder", "echo", {"text": "hi"})
    tracker.finish(token, result={"echo": "hi"})

    last = tracker.last("builder")
    assert json.loads(last.arguments) == {"text": "hi"}
    assert json.loads(last.result) == {"echo": "hi"}


def test_long_arguments_are_truncated_to_the_char_cap(tracker):
    tracker.start("builder", "big_tool", {"blob": "a" * (PAYLOAD_CHAR_CAP * 2)})

    arguments = tracker.current("builder").arguments
    assert len(arguments) == PAYLOAD_CHAR_CAP + len("...[truncated]")
    assert arguments.endswith("...[truncated]")


# -- clear_history vs clear (UI Clear button scope) ---------------------------


def test_clear_history_drops_finished_calls_but_not_running_ones(tracker):
    still_running = tracker.start("builder", "still_going")
    tracker.finish(tracker.start("builder", "done"))

    tracker.clear_history()

    assert tracker.recent() == []
    assert tracker.current("builder") is not None
    assert tracker.current("builder").tool == "still_going"
    # The running call can still be finished normally after a history clear.
    tracker.finish(still_running)
    assert tracker.last("builder").tool == "still_going"


# -- resize_history (ActivitySettings.history_size) ---------------------------


def test_resize_history_keeps_the_most_recent_entries(tracker):
    for index in range(5):
        tracker.finish(tracker.start("builder", f"tool_{index}"))

    tracker.resize_history(2)

    recent = tracker.recent()
    assert [r.tool for r in recent] == ["tool_4", "tool_3"]


# -- persisted audit log (opt-in, per-project JSONL) --------------------------


@pytest.fixture
def workspace_root(tmp_path):
    """Snapshot/restore the ambient workspace_root global around a test."""
    import haywire.core.di.context as ctx_mod

    original = ctx_mod._workspace_root
    ctx_mod.set_workspace_root(tmp_path)
    yield tmp_path
    ctx_mod._workspace_root = original


@pytest.fixture
def activity_settings():
    """A fresh ActivitySettings for each test — log_path defaults to off."""
    from haywire.core.farmhand.settings import ActivitySettings

    settings = ActivitySettings()
    settings.log_path = ""
    yield settings
    settings.log_path = ""


def test_no_log_path_configured_writes_nothing(tracker, workspace_root, activity_settings):
    tracker.finish(tracker.start("builder", "echo", {"text": "hi"}))

    assert list(workspace_root.iterdir()) == []


def test_configuring_a_log_path_writes_one_jsonl_line_per_finished_call(
    tracker, workspace_root, activity_settings
):
    activity_settings.log_path = ".haywire/activity.jsonl"

    tracker.finish(tracker.start("builder", "echo", {"text": "hi"}), result={"echo": "hi"})

    log_file = workspace_root / ".haywire" / "activity.jsonl"
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["principal"] == "builder"
    assert entry["tool"] == "echo"
    assert entry["ok"] is True
    assert json.loads(entry["arguments"]) == {"text": "hi"}
    assert json.loads(entry["result"]) == {"echo": "hi"}


def test_the_log_file_is_append_only_in_finish_order(tracker, workspace_root, activity_settings):
    activity_settings.log_path = "activity.jsonl"

    tracker.finish(tracker.start("builder", "first"))
    tracker.finish(tracker.start("builder", "second"))

    lines = (workspace_root / "activity.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["tool"] == "first"
    assert json.loads(lines[1])["tool"] == "second"


def test_clearing_history_does_not_touch_the_persisted_log(tracker, workspace_root, activity_settings):
    activity_settings.log_path = "activity.jsonl"

    tracker.finish(tracker.start("builder", "echo"))
    tracker.clear_history()

    log_file = workspace_root / "activity.jsonl"
    assert len(log_file.read_text(encoding="utf-8").splitlines()) == 1
    assert tracker.recent() == []


def test_a_failed_persisted_write_does_not_raise_or_break_finish(tracker, workspace_root, activity_settings):
    # Point the log at a path that can't be created (a file where a directory
    # needs to go) — the write must be swallowed, not raised.
    blocker = workspace_root / "blocked"
    blocker.write_text("not a directory")
    activity_settings.log_path = "blocked/activity.jsonl"

    token = tracker.start("builder", "echo")
    tracker.finish(token, result={"ok": True})  # must not raise

    assert tracker.last("builder").tool == "echo"
