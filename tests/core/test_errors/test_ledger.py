"""Unit tests for the bounded, sequence-numbered error ledger."""

from __future__ import annotations

import pytest

from haywire.core.errors.haywire_exception import HaywireException
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.library.identity import LibraryIdentity

pytestmark = pytest.mark.unit


def _identity(lib_id: str = "testing") -> LibraryIdentity:
    return LibraryIdentity(
        label=lib_id,
        version="0.1",
        folder_path="/tmp/fake",
        module_name=lib_id,
        name=lib_id,
    )


@pytest.fixture
def ledger():
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


def _exc(msg: str, **kwargs) -> HaywireException:
    return HaywireException.create(msg, **kwargs)


def test_record_assigns_monotonic_sequence(ledger):
    first = ledger.record(_exc("one"))
    second = ledger.record(_exc("two"))
    assert second == first + 1
    assert ledger.current_seq == second


def test_query_returns_entries_with_cursor(ledger):
    ledger.record(_exc("boom", registry_key="haybale-testing:node:foo"))
    page = ledger.query()
    assert page.total == 1
    assert page.cursor == ledger.current_seq
    entry = page.entries[0]
    assert entry.message == "boom"
    assert entry.registry_key == "haybale-testing:node:foo"
    assert entry.ledger_seq == ledger.current_seq


def test_query_since_seq_excludes_older(ledger):
    ledger.record(_exc("old"))
    marker = ledger.current_seq
    ledger.record(_exc("new"))
    page = ledger.query(since_seq=marker)
    assert page.total == 1
    assert page.entries[0].message == "new"


def test_query_filters_by_library_and_registry_key(ledger):
    ledger.record(_exc("a", library_identity=_identity("testing")))
    ledger.record(_exc("b", registry_key="other:node:bar"))
    assert ledger.query(library="testing").total == 1
    assert ledger.query(registry_key="other:node:bar").total == 1
    assert ledger.query(library="nope").total == 0


def test_bounded_drops_oldest(ledger):
    for i in range(8):  # max_entries=5
        ledger.record(_exc(f"e{i}", operation=f"op{i}"))
    page = ledger.query(limit=100)
    assert page.total == 5
    assert page.entries[0].message == "e3"  # oldest surviving
    # Sequence numbers keep climbing even though entries drop.
    assert ledger.current_seq == 8


def test_query_pagination(ledger):
    for i in range(5):
        ledger.record(_exc(f"e{i}", operation=f"op{i}"))
    page = ledger.query(limit=2, offset=2)
    assert page.total == 5
    assert [e.message for e in page.entries] == ["e2", "e3"]


def test_log_registers_in_ambient_ledger(ledger):
    exc = _exc("logged error")
    exc.log()
    assert ledger.query().total == 1
    assert ledger.query().entries[0].message == "logged error"


def test_log_without_ledger_does_not_crash():
    previous = get_error_ledger()
    set_error_ledger(None)
    try:
        _exc("no ledger").log()  # must not raise
    finally:
        set_error_ledger(previous)


# ----------------------------------------------------------------------
# Listener hook (record() notifies zero-arg listeners after the lock)
# ----------------------------------------------------------------------


def test_listener_fires_on_record(ledger):
    calls = []
    ledger.add_listener(lambda: calls.append(ledger.current_seq))
    ledger.record(_exc("one"))
    ledger.record(_exc("two"))
    # Fired once per record, and after the seq bump (listener re-reads state).
    assert calls == [1, 2]


def test_listener_not_fired_on_query_or_clear(ledger):
    calls = []
    ledger.add_listener(lambda: calls.append(1))
    ledger.record(_exc("one"))
    ledger.query()
    ledger.clear()
    assert calls == [1]  # only the record()


def test_remove_listener_stops_notifications(ledger):
    calls = []

    def cb():
        calls.append(1)

    ledger.add_listener(cb)
    ledger.record(_exc("one"))
    ledger.remove_listener(cb)
    ledger.record(_exc("two"))
    assert calls == [1]


def test_remove_unknown_listener_is_noop(ledger):
    ledger.remove_listener(lambda: None)  # must not raise


def test_add_listener_is_idempotent(ledger):
    calls = []

    def cb():
        calls.append(1)

    ledger.add_listener(cb)
    ledger.add_listener(cb)  # second add ignored
    ledger.record(_exc("one"))
    assert calls == [1]


def test_raising_listener_does_not_break_record_or_other_listeners(ledger):
    calls = []
    ledger.add_listener(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    ledger.add_listener(lambda: calls.append(1))
    # record() must return the seq and still fire the healthy listener.
    seq = ledger.record(_exc("one"))
    assert seq == 1
    assert calls == [1]


def test_fresh_ledger_has_no_listeners():
    # Listeners are instance state — a new ErrorLedger starts clean, so a
    # bridge listener wired onto one ledger can't leak into the next test.
    fresh = ErrorLedger()
    calls = []
    ErrorLedger().add_listener(lambda: calls.append(1))  # onto a DIFFERENT object
    fresh.record(_exc("one"))
    assert calls == []


# ----------------------------------------------------------------------
# Seen-state lifecycle + deletion
# ----------------------------------------------------------------------


def test_new_entries_are_unseen(ledger):
    ledger.record(_exc("one"))
    assert ledger.query().entries[0].seen is False


def test_mark_seen_and_unseen(ledger):
    seq = ledger.record(_exc("one"))
    ledger.mark_seen(seq)
    assert ledger.query().entries[0].seen is True
    ledger.mark_unseen(seq)
    assert ledger.query().entries[0].seen is False


def test_mark_seen_unknown_seq_is_noop(ledger):
    ledger.record(_exc("one"))
    ledger.mark_seen(999)  # must not raise
    assert ledger.query().entries[0].seen is False


def test_mark_all_seen(ledger):
    for i in range(3):
        ledger.record(_exc(f"e{i}", operation=f"op{i}"))
    ledger.mark_all_seen()
    assert all(e.seen for e in ledger.query().entries)


def test_delete_removes_entry_but_keeps_cursor(ledger):
    ledger.record(_exc("one"))
    seq2 = ledger.record(_exc("two"))
    ledger.record(_exc("three"))
    ledger.delete(seq2)
    page = ledger.query(limit=100)
    assert [e.message for e in page.entries] == ["one", "three"]
    # current_seq (cursor) is untouched — since_seq polling stays correct.
    assert page.cursor == 3
    assert ledger.current_seq == 3


def test_delete_unknown_seq_is_noop(ledger):
    ledger.record(_exc("one"))
    ledger.delete(999)  # must not raise
    assert ledger.query().total == 1


def test_since_seq_polling_is_delete_safe(ledger):
    ledger.record(_exc("one"))  # seq 1
    seq2 = ledger.record(_exc("two"))  # seq 2
    ledger.record(_exc("three"))  # seq 3
    ledger.delete(seq2)
    # A farmhand client that last saw seq 1 polls since_seq=1: the deleted
    # entry is simply absent, exactly like an evicted one.
    page = ledger.query(since_seq=1, limit=100)
    assert [e.message for e in page.entries] == ["three"]
    assert page.cursor == 3


# ----------------------------------------------------------------------
# Object storage + idempotent record()
# ----------------------------------------------------------------------


def test_ledger_stores_the_live_exception_object(ledger):
    exc = _exc("live")
    ledger.record(exc)
    # The very same object is returned by query — not a snapshot copy.
    assert ledger.query().entries[0] is exc


def test_record_stamps_ledger_seq_and_seen(ledger):
    exc = _exc("stamp me")
    assert exc.ledger_seq == 0  # never recorded
    seq = ledger.record(exc)
    assert exc.ledger_seq == seq
    assert exc.seen is False


def test_record_is_idempotent(ledger):
    exc = _exc("once")
    first = ledger.record(exc)
    # Re-recording the SAME object is a no-op: same seq, no duplicate append.
    second = ledger.record(exc)
    assert second == first
    assert ledger.query().total == 1
    assert ledger.current_seq == 1  # no seq bump on the re-record


def test_idempotent_record_does_not_fire_listeners(ledger):
    calls = []
    ledger.add_listener(lambda: calls.append(1))
    exc = _exc("once")
    ledger.record(exc)
    ledger.record(exc)  # idempotent — must not notify again
    assert calls == [1]


# ----------------------------------------------------------------------
# first_retained_seq (retained-window marker for farmhand clients)
# ----------------------------------------------------------------------


def test_first_retained_seq_empty_is_zero(ledger):
    assert ledger.query().first_retained_seq == 0


def test_first_retained_seq_tracks_min_surviving(ledger):
    ledger.record(_exc("one"))  # seq 1
    ledger.record(_exc("two"))  # seq 2
    assert ledger.query().first_retained_seq == 1
    ledger.delete(1)
    assert ledger.query().first_retained_seq == 2


def test_first_retained_seq_after_eviction():
    # max_entries=2: recording a 3rd evicts seq 1, so first retained is 2.
    previous = get_error_ledger()
    small = ErrorLedger(max_entries=2)
    set_error_ledger(small)
    try:
        for i in range(3):
            small.record(_exc(f"e{i}", operation=f"op{i}"))
        page = small.query()
        assert page.first_retained_seq == 2
        assert page.cursor == 3
    finally:
        set_error_ledger(previous)


def _err(message: str) -> HaywireException:
    return HaywireException.create(message, operation="execute", node_id="n1")


def test_a_repeat_while_unseen_bumps_the_entry(ledger):
    first, again = _err("Node 3 failed"), _err("Node 7 failed")
    seq = ledger.record(first)
    assert ledger.record(again) == seq
    assert again.ledger_seq == seq
    assert ledger.query().total == 1
    assert first.count == 2
    assert first.last_seen_at == again.timestamp
    assert ledger.record(again) == seq
    assert first.count == 2


def test_a_repeat_after_seen_starts_a_new_entry(ledger):
    ledger.mark_seen(ledger.record(_err("x")))
    ledger.record(_err("x"))
    assert ledger.query().total == 2


def test_a_repeat_after_delete_starts_a_new_entry(ledger):
    ledger.delete(ledger.record(_err("x")))
    ledger.record(_err("x"))
    assert ledger.query().total == 1
    assert ledger.query().entries[0].count == 1


def test_a_merge_notifies_no_listener_and_keeps_the_cursor(ledger):
    fired = []
    ledger.add_listener(lambda: fired.append(1))
    ledger.record(_err("x"))
    cursor = ledger.current_seq
    ledger.record(_err("x"))
    assert len(fired) == 1
    assert ledger.current_seq == cursor


def test_a_different_category_does_not_merge(ledger):
    ledger.record(HaywireException.create("x", category="A", operation="execute"))
    ledger.record(HaywireException.create("x", category="B", operation="execute"))
    assert ledger.query().total == 2


def test_concurrent_repeats_from_threads_all_count(ledger):
    import threading

    def work():
        for _ in range(50):
            ledger.record(_err("same"))

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    page = ledger.query()
    assert page.total == 1
    assert page.entries[0].count == 400


def test_to_dict_carries_count_and_last_seen_at(ledger):
    first = _err("x")
    ledger.record(first)
    ledger.record(_err("x"))
    data = first.to_dict()
    assert data["count"] == 2
    assert data["last_seen_at"] is not None


# ── console output of repeats ───────────────────────────────────────────────


def _levels(caplog: pytest.LogCaptureFixture, name: str) -> list[int]:
    return [record.levelno for record in caplog.records if record.name == name]


def test_record_marks_only_a_merged_exception(ledger):
    first, again = _err("x"), _err("x")
    ledger.record(first)
    ledger.record(again)
    assert first.ledger_merged is False
    assert again.ledger_merged is True


def test_a_repeat_while_unseen_logs_one_debug_line_not_the_report(ledger, caplog):
    import logging

    log = logging.getLogger("ledger-repeat")
    with caplog.at_level(logging.DEBUG, logger="ledger-repeat"):
        _err("x").log(log)
        _err("x").log(log)
    assert _levels(caplog, "ledger-repeat") == [logging.ERROR, logging.DEBUG]


def test_a_repeat_after_seen_logs_the_report_again(ledger, caplog):
    import logging

    log = logging.getLogger("ledger-repeat")
    with caplog.at_level(logging.DEBUG, logger="ledger-repeat"):
        ledger.mark_seen(_err("x").log(log).ledger_seq)
        _err("x").log(log)
    assert _levels(caplog, "ledger-repeat") == [logging.ERROR, logging.ERROR]


def test_a_failing_ledger_still_logs_the_report(ledger, caplog, monkeypatch):
    import logging

    def _boom(exc):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(ledger, "record", _boom)
    log = logging.getLogger("ledger-repeat")
    with caplog.at_level(logging.DEBUG, logger="ledger-repeat"):
        _err("x").log(log)
    assert _levels(caplog, "ledger-repeat") == [logging.ERROR]


# ── one raised exception, one entry ─────────────────────────────────────────


def _wrapped(raised: Exception, operation: str) -> HaywireException:
    return HaywireException.from_exception(raised, message=f"{operation} failed", operation=operation)


def _raise_once() -> Exception:
    try:
        raise SyntaxError("expected ':'")
    except SyntaxError as e:
        return e


def test_two_boundaries_wrapping_one_exception_make_one_entry(ledger):
    raised = _raise_once()
    first = _wrapped(raised, "Registry Hotreload File Module Reload")
    second = _wrapped(raised, "Registry Hotreload Callback")

    seq = ledger.record(first)
    assert ledger.record(second) == seq
    assert ledger.query().total == 1
    assert first.count == 1
    assert second.ledger_merged is True


def test_the_same_occurrence_adds_nothing_after_it_was_seen(ledger):
    raised = _raise_once()
    ledger.mark_seen(ledger.record(_wrapped(raised, "first")))
    ledger.record(_wrapped(raised, "second"))
    assert ledger.query().total == 1


def test_a_second_boundary_logs_one_debug_line(ledger, caplog):
    import logging

    raised = _raise_once()
    log = logging.getLogger("ledger-repeat")
    with caplog.at_level(logging.DEBUG, logger="ledger-repeat"):
        _wrapped(raised, "first").log(log)
        _wrapped(raised, "second").log(log)
    assert _levels(caplog, "ledger-repeat") == [logging.ERROR, logging.DEBUG]
