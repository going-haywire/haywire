"""scripts/test_seams.py: what it counts, and that a count may fall but not rise."""

from __future__ import annotations

import pytest

from scripts.test_seams import count, rises

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("editor._apply(action)", "private"),
        ("mod._helper", "private"),
        ("Editor.__new__(Editor)", "new"),
        ("m = MagicMock()", "mocks"),
        ("m = mock.create_autospec(Thing)", "mocks"),
        ("m.assert_called_once_with(1)", "call_asserts"),
        ("assert m.call_count == 2", "call_asserts"),
    ],
)
def test_each_way_around_a_seam_is_counted(source, kind):
    assert count(source) == {kind: 1}


@pytest.mark.parametrize(
    "source",
    ["self._state", "cls._registry", "obj.__class__", "obj.__dict__", "obj.public()", "_helper()"],
)
def test_own_members_dunders_and_public_names_are_not_counted(source):
    assert not +count(source)


def test_a_count_may_fall_but_not_rise_or_appear():
    base = {"tests/a.py": {"mocks": 2}}

    assert rises({"tests/a.py": {"mocks": 1}}, base) == []
    assert rises({"tests/a.py": {"mocks": 3}}, base) == ["tests/a.py: mocks 2 -> 3"]
    assert rises({"tests/b.py": {"new": 1}}, base) == ["tests/b.py: new 0 -> 1"]
