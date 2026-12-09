"""What Device In and Device Out show about their audio: the dropout watch and the merged badge."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from haybale_audio.manager.badge import DEVICE_WARNING, AudioDeviceBadge
from haybale_audio.manager.dropouts import (
    BUSY,
    DEVICE_DRY,
    GRAPH_BEHIND,
    GRAPH_LATE,
    DropoutWatch,
    counter_text,
    rate_text,
    silent_status,
)
from haybale_audio.manager.health import DeviceHealth
from haywire.api import NodeWarning

pytestmark = pytest.mark.unit


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_a_cause_shows_once_it_repeats_and_for_the_hold_time_after_its_last_dropout() -> None:
    clock = _Clock()
    watch = DropoutWatch(hold_s=10.0, clock=clock)
    assert watch.look({DEVICE_DRY: 0, GRAPH_LATE: 0}) is None
    clock.now += 1
    assert watch.look({DEVICE_DRY: 1, GRAPH_LATE: 0}) is None, "a single dropout is not shown"
    clock.now += 5
    assert watch.look({DEVICE_DRY: 2, GRAPH_LATE: 0}) is DEVICE_DRY, "again within the hold time"
    clock.now += 9.5
    assert watch.look({DEVICE_DRY: 2, GRAPH_LATE: 0}) is DEVICE_DRY, "held"
    clock.now += 1
    assert watch.look({DEVICE_DRY: 2, GRAPH_LATE: 0}) is None, "clean for the hold time"


def test_single_dropouts_further_apart_than_the_hold_time_are_never_shown(caplog) -> None:
    clock = _Clock()
    watch = DropoutWatch(hold_s=10.0, clock=clock, what=lambda: "Device In 'Mic'")
    caplog.set_level("WARNING", logger="haybale_audio.manager.dropouts")
    for count in range(1, 4):
        clock.now += 30
        assert watch.look({BUSY: count}) is None
    assert caplog.text.count("Device In 'Mic': a single dropout (busy), not shown (busy ") == 3
    assert "dropouts start" not in caplog.text


def test_a_dropout_warning_carries_the_numbers_behind_it(caplog) -> None:
    """#446: the numbers left the node's status for the log; the warning names them."""
    clock = _Clock()
    watch = DropoutWatch(clock=clock, detail=lambda: "Longest delay 350 ms.")
    caplog.set_level("WARNING", logger="haybale_audio.manager.dropouts")
    watch.look({DEVICE_DRY: 0})
    clock.now += 1
    watch.look({DEVICE_DRY: 1})
    clock.now += 1
    watch.look({DEVICE_DRY: 2})
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 2, "the single dropout, then the burst"
    assert all("350" in line for line in lines)


def test_a_shown_cause_is_held_by_each_further_dropout() -> None:
    clock = _Clock()
    watch = DropoutWatch(hold_s=10.0, clock=clock)
    watch.look({DEVICE_DRY: 1})
    clock.now += 1
    assert watch.look({DEVICE_DRY: 2}) is DEVICE_DRY
    clock.now += 9
    assert watch.look({DEVICE_DRY: 3}) is DEVICE_DRY
    clock.now += 9
    assert watch.look({DEVICE_DRY: 3}) is DEVICE_DRY, "held from the third"


def test_the_cause_the_user_can_act_on_wins() -> None:
    watch = DropoutWatch(clock=_Clock())
    watch.look({GRAPH_BEHIND: 1, BUSY: 1})
    assert watch.look({GRAPH_BEHIND: 2, BUSY: 2}) is GRAPH_BEHIND
    watch = DropoutWatch(clock=_Clock())
    watch.look({GRAPH_LATE: 1, DEVICE_DRY: 1})
    assert watch.look({GRAPH_LATE: 2, DEVICE_DRY: 2}) is GRAPH_LATE


def test_a_cause_that_holds_now_shows_before_any_dropout() -> None:
    watch = DropoutWatch(clock=_Clock())
    assert watch.look({GRAPH_LATE: 0}, [GRAPH_LATE]) is GRAPH_LATE, "a Prefill too small stalls"


def test_counts_that_restart_are_no_dropout() -> None:
    clock = _Clock()
    watch = DropoutWatch(hold_s=10.0, clock=clock)
    watch.look({BUSY: 5})
    clock.now += 20
    assert watch.look({BUSY: 0}) is None, "the device was taken again"
    watch.look({BUSY: 1})
    assert watch.look({BUSY: 2}) is BUSY


def test_reset_forgets_every_dropout() -> None:
    watch = DropoutWatch(clock=_Clock())
    watch.look({BUSY: 1})
    watch.look({BUSY: 2})
    watch.reset()
    assert watch.look({BUSY: 1}) is None, "counted again from 0, a single dropout"
    assert watch.look({BUSY: 2}) is BUSY
    watch.reset()
    assert watch.look({}) is None


def test_a_silent_device_says_whether_it_is_revived() -> None:
    assert silent_status(None) is None
    assert silent_status(DeviceHealth("working", "Mic")) is None
    reviving = DeviceHealth("silent", "Mic: silent, reviving", reviving=True)
    assert silent_status(reviving) == "Reviving the device"
    assert silent_status(DeviceHealth("silent", "Mic: silent, revive failed")) == "Not working"


def test_rate_text() -> None:
    assert (rate_text(48000), rate_text(44100)) == ("48 kHz", "44.1 kHz")


class _Wrapper:
    def __init__(self) -> None:
        self.warnings: list[NodeWarning] = []

    def replace_warnings(self, kind: str, warnings: Any) -> bool:
        new = [w for w in self.warnings if w.kind != kind] + list(warnings)
        changed, self.warnings = new != self.warnings, new
        return changed

    def redraw(self) -> None:
        pass


class _State:
    """The device's health, as ``AudioDevicesState`` gives it."""

    def __init__(self) -> None:
        self.now = DeviceHealth("working", "Mic")

    def health(self, name: str, kind: str) -> DeviceHealth:
        return self.now

    def note_use(self, *args: Any) -> None:
        pass

    def menu(self, kind: str, name: str) -> dict[str, str]:
        return {name: name}


def _badge() -> tuple[AudioDeviceBadge, _Wrapper, _State, list[DeviceHealth]]:
    wrapper, state = _Wrapper(), _State()
    seen: list[DeviceHealth] = []
    stand_in: Any = state  # duck-typed: the badge reads health, note_use and menu only
    badge = AudioDeviceBadge(
        SimpleNamespace(wrapper=wrapper), "output", lambda: "Mic", lambda: stand_in, on_health=seen.append
    )
    return badge, wrapper, state, seen


def test_the_badge_shows_the_hint_while_the_device_works_and_its_reason_when_not() -> None:
    badge, wrapper, state, _seen = _badge()
    badge.set_hint(DEVICE_DRY.hint)
    assert [(w.kind, w.message) for w in wrapper.warnings] == [(DEVICE_WARNING, DEVICE_DRY.hint)]
    state.now = DeviceHealth("not plugged in", "Mic is not plugged in")
    badge.refresh()
    assert [w.message for w in wrapper.warnings] == ["Mic is not plugged in"], "one badge, worst first"
    state.now = DeviceHealth("working", "Mic")
    badge.refresh()
    assert [w.message for w in wrapper.warnings] == [DEVICE_DRY.hint]
    badge.set_hint(None)
    assert wrapper.warnings == []


def test_the_node_hears_of_each_change_of_health_once() -> None:
    badge, _wrapper, state, seen = _badge()
    badge.refresh()
    badge.set_hint(BUSY.hint)
    assert seen == [DeviceHealth("working", "Mic")], "a hint is no change of health"
    state.now = DeviceHealth("silent", "Mic: silent, reviving", reviving=True)
    badge.refresh()
    assert badge.health == state.now
    assert seen[-1] == state.now


def test_counters_read_back_as_name_count_pairs():
    text = counter_text({"lost": 0, "overflow": 2, "missed_ms": 12})
    assert text == "lost=0 overflow=2 missed_ms=12"
    assert {name: int(count) for name, count in (pair.split("=") for pair in text.split())} == {
        "lost": 0,
        "overflow": 2,
        "missed_ms": 12,
    }
