"""The Review screen collects decisions without writing.

`_collect` turns the screen's controls into a ShareDecisions. It is pure — no
file is touched until `advance_from_review` calls `apply_all` — which is the
property that lets a user revise freely and abandon safely.

Controls are faked with tiny value-carrying stubs rather than real NiceGUI
elements: `_collect` reads `.value` and nothing else, so a browser adds
nothing here but startup cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from haybale_share._flow.panels import _collect

pytestmark = pytest.mark.unit

ALPHA = Path("barn/haybale-alpha")
BETA = Path("barn/haybale-beta")


@dataclass
class _Control:
    """Stands in for any control `_collect` reads — it only wants `.value`."""

    value: object = ""


def _controls(*, additions=None, removals=None, floors=None) -> dict:
    return {
        "additions": additions or [],
        "removals": removals or [],
        "floors": floors or [],
    }


def test_untouched_controls_produce_an_inert_decision_set() -> None:
    """Defaults must write nothing.

    Every control starts on its no-op value, so a user who reads the screen and
    clicks Apply changes only what the flow told them it would.
    """
    decisions = _collect(
        _controls(
            additions=[(ALPHA, "numpy", "1.26.0", _Control("none"), _Control(""))],
            removals=[(ALPHA, "requests", _Control(False))],
            floors=[(ALPHA, "toml", "0.10.2", _Control("keep"), _Control(""))],
        ),
        None,
        registrations={},
    )

    assert decisions.framework is None
    assert decisions.removals == {}
    assert decisions.floors == {}
    assert decisions.undeclared_acknowledged is False
    assert decisions.registrations == {}
    # An undeclared import still gets declared: that is the one state that
    # breaks a consumer's install, and declaring it is unambiguously correct.
    assert decisions.additions == {ALPHA: ["numpy"]}


def test_pin_modes_build_the_right_specifier() -> None:
    decisions = _collect(
        _controls(
            additions=[
                (ALPHA, "numpy", "1.26.0", _Control("installed"), _Control("")),
                (ALPHA, "toml", "0.10.2", _Control("custom"), _Control(">=0.10")),
                (BETA, "attrs", "23.1.0", _Control("none"), _Control("")),
            ]
        ),
        None,
        registrations={},
    )

    assert decisions.additions == {ALPHA: ["numpy>=1.26.0", "toml>=0.10"], BETA: ["attrs"]}


def test_skipping_an_undeclared_import_records_the_acknowledgement() -> None:
    """The one decision with no safe default, so it is recorded rather than
    silently allowed.
    """
    decisions = _collect(
        _controls(additions=[(ALPHA, "numpy", "1.26.0", _Control("skip"), _Control(""))]),
        None,
        registrations={},
    )

    assert decisions.additions == {}
    assert decisions.undeclared_acknowledged is True


def test_registrations_are_carried_into_the_decision_set() -> None:
    """The Review screen renders each registration as a promise to write it.

    `_collect` must carry them through: they are not a decision (no control
    exists for them) but they ARE a write, and apply_all is the only thing
    that performs it. Omitting them made the screen name a file edit it never
    made — the CLI applied the same registrations unconditionally, so the two
    surfaces disagreed on identical input.
    """
    decisions = _collect(
        _controls(),
        None,
        registrations={ALPHA: ["haybale_studio"]},
    )

    assert decisions.registrations == {ALPHA: ["haybale_studio"]}
