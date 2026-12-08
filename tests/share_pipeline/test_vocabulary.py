"""Shape checks for the share pipeline's exceptions and result dataclasses."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.publishing.pipeline import (
    DriftReport,
)

pytestmark = pytest.mark.unit


def test_drift_report_needs_decision_only_when_something_breaks() -> None:
    from haywire.core.publishing.pipeline import DepDrift

    broken = DepDrift(lib_dir=Path("barn/a"), pyproject_missing=["numpy"])
    noted = DepDrift(lib_dir=Path("barn/b"), unused_declarations=["requests"])

    assert DriftReport(drifted=[], findings_only=[]).needs_decision is False
    assert DriftReport(drifted=[broken], findings_only=[]).needs_decision is True
    # Unused declarations, lagging floors and unresolved imports are all
    # reportable facts — none of them gate the wizard.
    assert DriftReport(drifted=[], findings_only=[noted]).needs_decision is False


@pytest.mark.unit
def test_drift_report_linked_registrations_reads_every_library() -> None:
    """The registrations property must NOT be limited to `drifted`.

    A missing `linked_libraries` entry is not drift, so a library whose
    only gap is this appears in `findings_only`. Reading `drifted` alone
    silently skipped exactly those — the bug that made the wizard's and the
    CLI's duplicated copies of this comprehension diverge.
    """
    from haywire.core.publishing.pipeline import DepDrift, DriftReport

    broken = DepDrift(lib_dir=Path("barn/haybale-alpha"), pyproject_missing=["numpy"])
    registration_only = DepDrift(lib_dir=Path("barn/haybale-beta"), linked_missing=["haybale_studio"])
    report = DriftReport(drifted=[broken], findings_only=[registration_only])

    assert report.linked_registrations == {Path("barn/haybale-beta"): ["haybale_studio"]}
