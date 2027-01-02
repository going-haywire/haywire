"""The NiceGUI tests' two waits (``tests/ui/user_wait.py``), and that every one of them is read.

``eventually`` and ``quiet`` return whether the test's condition held and raise nothing: the
``assert`` in front of the call fails the test, with its message. A call whose result is
dropped is a fixed sleep that can't fail (CS-V9); 33 such calls stood in the suite (#753).
"""

from __future__ import annotations

import ast
import asyncio
import time
from pathlib import Path

import pytest

from tests.ui.user_wait import eventually, quiet

pytestmark = pytest.mark.anyio

_TESTS = Path(__file__).resolve().parent
_WAITS = {"eventually", "quiet"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _later(flag: list[bool]) -> None:
    """Set *flag* from the event loop a few turns from now, as a ``ui.timer`` or a handler would."""
    asyncio.get_running_loop().call_later(0.05, flag.append, True)


async def test_eventually_is_true_once_the_condition_comes_true():
    came: list[bool] = []
    _later(came)

    assert await eventually(lambda: came)


async def test_eventually_is_false_when_the_condition_never_comes_true():
    assert await eventually(lambda: False, timeout_s=0.05) is False


async def test_quiet_is_true_after_its_time_when_nothing_happened():
    """It watches for the whole time it names; only the lower bound of a wall-clock time is exact."""
    start = time.monotonic()

    assert await quiet(lambda: False, for_s=0.2) is True
    assert time.monotonic() - start >= 0.2


async def test_quiet_is_false_when_the_condition_comes_true_during_its_time():
    happened: list[bool] = []
    _later(happened)

    assert await quiet(lambda: happened, for_s=5.0) is False


async def test_quiet_is_false_when_the_condition_is_already_true():
    assert await quiet(lambda: True, for_s=5.0) is False


def _waits(source: str) -> tuple[int, list[int]]:
    """How many ``await eventually(…)`` and ``await quiet(…)`` *source* holds; the lines of those dropped.

    A call is read when its result goes anywhere but away: an ``assert``, an ``if``, a
    ``return``. It is dropped when the ``await`` is a statement of its own.
    """
    tree = ast.parse(source)
    dropped = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Await)
    }
    count, unread = 0, []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Await) and isinstance(node.value, ast.Call)):
            continue
        func = node.value.func
        name = (
            func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
        )
        if name in _WAITS:
            count += 1
            if id(node) in dropped:
                unread.append(node.lineno)
    return count, sorted(unread)


def test_a_dropped_wait_is_found():
    """The scan below can fail: a planted unread call of each wait is found, the read ones are not."""
    source = """
async def test_it(user):
    await eventually(lambda: user.done)
    assert await eventually(lambda: user.done)
    await user_wait.quiet(lambda: user.moved, for_s=0.5)
    if not await quiet(lambda: user.moved, for_s=0.5):
        raise AssertionError
    return await eventually(lambda: user.done)
"""

    assert _waits(source) == (5, [3, 5])


def test_no_wait_in_the_suite_is_dropped():
    """Each ``await eventually(…)`` or ``await quiet(…)`` under ``tests/`` reads its result.

    A scan of the suite's source for that one invariant (CS-V2 allows a scan for one): no run
    of a test shows a wait that returned ``False`` unread.
    """
    total, dropped = 0, []
    for path in sorted(_TESTS.rglob("*.py")):
        count, lines = _waits(path.read_text(encoding="utf-8"))
        total += count
        dropped += [f"{path.relative_to(_TESTS.parent)}:{line}" for line in lines]

    assert total > 0, "the scan found the suite's waits"
    assert dropped == [], "assert the wait, or use quiet for what must not happen"
