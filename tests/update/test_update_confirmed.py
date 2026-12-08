"""One update-confirmed flag drives BOTH the terminal banner and the exit code.

They are not the same mechanism — the banner is for the human at the terminal,
the exit code is for a future supervisor — but they must never disagree. A
single source means an exit WITHOUT an update (cancel, crash, ordinary quit)
cannot print "Haywire updated".
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_flag():
    from haywire.core.update import confirmed

    confirmed.reset_for_tests()
    yield
    confirmed.reset_for_tests()


def test_confirming_sets_both_outputs_from_one_call():
    from haywire.core.update import confirmed

    confirmed.confirm_update("0.0.34", "0.0.35")

    assert confirmed.update_confirmed() == ("0.0.34", "0.0.35")
    assert confirmed.exit_code() == confirmed.UPDATE_EXIT_CODE


def test_confirming_twice_registers_one_banner():
    """`atexit` handlers are additive; a double-confirm must not print twice."""
    from haywire.core.update import confirmed

    registered: list[object] = []
    confirmed._register = registered.append  # type: ignore[assignment]

    confirmed.confirm_update("0.0.34", "0.0.35")
    confirmed.confirm_update("0.0.34", "0.0.35")

    assert len(registered) == 1
