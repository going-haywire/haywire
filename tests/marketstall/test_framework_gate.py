"""Tests for the pre-emptive framework-requirement gate.

The gate is ADVISORY: it reads author-declared marketstall metadata, so every
way the check can fail to apply must pass rather than block. The resolver's
constraints file remains the real guard.
"""

from __future__ import annotations

import pytest

from haywire.core.marketstall import check_require


@pytest.mark.unit
@pytest.mark.parametrize(
    ("declared", "installed"),
    [
        ("haywire-core>=0.0.31", "0.0.36"),  # satisfied
        ("haywire-core~=0.0.36", "0.0.36"),  # exact compatible release
        ("haywire-core>=0.0.31,<1.0.0", "0.0.36"),  # bounded range
    ],
)
def test_satisfied_requirements_pass(declared, installed):
    assert check_require(declared, installed=installed).ok is True


@pytest.mark.unit
@pytest.mark.parametrize(
    ("declared", "installed", "why"),
    [
        ("", "0.0.36", "undeclared — the field is absent from the entry"),
        ("   ", "0.0.36", "blank is undeclared"),
        ("haywire-core", "0.0.36", "declared with no floor constrains nothing"),
        ("numpy>=2.0", "0.0.36", "a token for another package is metadata we cannot act on"),
        ("haywire-core@@bad", "0.0.36", "unparseable specifier is our metadata bug"),
        ("haywire-core>=0.0.37", "not-a-version", "unparseable installed version"),
        ("haywire-core>=0.0.37", "", "haywire-core not installed"),
    ],
)
def test_unprovable_cases_never_block(declared, installed, why):
    """A gap in metadata is not evidence about the user's environment.

    Blocking on one would turn an advisory nicety into a wall in front of an
    install that may well succeed.
    """
    assert check_require(declared, installed=installed).ok is True, why


@pytest.mark.unit
def test_prerelease_framework_satisfies_a_floor():
    """A user running a prerelease strictly newer than the floor is satisfied.

    packaging excludes prereleases by default, which would block 0.0.38rc1
    against ">=0.0.37" — a strictly newer framework reported as too old.
    """
    assert check_require("haywire-core>=0.0.37", installed="0.0.38rc1").ok is True
