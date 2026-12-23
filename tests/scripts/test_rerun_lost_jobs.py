"""scripts/rerun_lost_jobs.py: a CI run whose only trouble is a lost macOS job is rerun once (#454)."""

from __future__ import annotations

from typing import Any

import pytest

from scripts.rerun_lost_jobs import LOST_ANNOTATION, rerun_lost_jobs

pytestmark = pytest.mark.unit

REPO = "going-haywire/haywire"
RUN_ID = 100
RERUN = f"/repos/{REPO}/actions/runs/{RUN_ID}/rerun-failed-jobs"
CONCURRENCY_CANCEL = "Canceling since a higher priority waiting request for ci-refs/pull/450/merge exists"


class FakeGitHub:
    """GitHub's REST API as canned answers, the edge of the process; records the POSTs."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.posts: list[str] = []

    def get(self, path: str) -> Any:
        return self.answers[path]

    def post(self, path: str) -> None:
        self.posts.append(path)


def _job(
    job_id: int, name: str, conclusion: str, *, os: str = "ubuntu-24.04", steps: int = 11
) -> dict[str, Any]:
    return {
        "id": job_id,
        "name": f"{name} ({os})" if name in ("tests", "browser") else name,
        "conclusion": conclusion,
        "labels": [os],
        "steps": [{"number": n} for n in range(1, steps + 1)],
    }


def _lost(job_id: int, name: str) -> dict[str, Any]:
    return _job(job_id, name, "cancelled", os="macos-latest", steps=0)


def _github(
    jobs: list[dict[str, Any]],
    *,
    annotations: dict[int, str] | None = None,
    attempt: int = 1,
    other_runs: list[dict[str, Any]] | None = None,
) -> FakeGitHub:
    """A completed CI run of branch ``feature`` with ``jobs``.

    ``annotations`` maps a job id to the message of its failure annotation.
    """
    run = {
        "id": RUN_ID,
        "run_attempt": attempt,
        "run_number": 7,
        "workflow_id": 1,
        "head_branch": "feature",
        "head_repository": {"full_name": REPO},
    }
    answers: dict[str, Any] = {
        f"/repos/{REPO}/actions/runs/{RUN_ID}": run,
        f"/repos/{REPO}/actions/runs/{RUN_ID}/jobs?per_page=100": {"jobs": jobs},
        f"/repos/{REPO}/actions/workflows/1/runs?branch=feature&per_page=30": {
            "workflow_runs": [run, *(other_runs or [])]
        },
    }
    for job_id, message in (annotations or {}).items():
        answers[f"/repos/{REPO}/check-runs/{job_id}/annotations"] = [
            {"annotation_level": "failure", "message": message}
        ]
    return FakeGitHub(answers)


def _passed_linux_jobs() -> list[dict[str, Any]]:
    return [
        _job(1, "lint", "success"),
        _job(2, "tests", "success"),
        _job(3, "version guard", "skipped", steps=0),
    ]


def test_the_lost_macos_jobs_of_a_run_are_rerun_in_one_attempt() -> None:
    """Run 48391290922 lost both macOS jobs and nothing else failed."""
    github = _github(
        [*_passed_linux_jobs(), _lost(10, "tests"), _lost(11, "browser")],
        annotations={10: LOST_ANNOTATION + " even after multiple attempts", 11: LOST_ANNOTATION},
    )
    assert rerun_lost_jobs(github, REPO, RUN_ID) == ["tests (macos-latest)", "browser (macos-latest)"]
    assert github.posts == [RERUN]


def test_a_dry_run_reruns_nothing() -> None:
    github = _github([*_passed_linux_jobs(), _lost(10, "tests")], annotations={10: LOST_ANNOTATION})
    assert rerun_lost_jobs(github, REPO, RUN_ID, dry_run=True) == ["tests (macos-latest)"]
    assert github.posts == []


def test_a_job_lost_again_in_a_later_attempt_is_left_for_a_person() -> None:
    github = _github(
        [*_passed_linux_jobs(), _lost(10, "tests")], annotations={10: LOST_ANNOTATION}, attempt=2
    )
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


def test_a_macos_job_cancelled_by_a_newer_push_is_not_rerun() -> None:
    """Cancelled before its first step like a lost job; only the annotation tells them apart."""
    github = _github([*_passed_linux_jobs(), _lost(10, "tests")], annotations={10: CONCURRENCY_CANCEL})
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


def test_a_macos_job_that_ran_steps_is_not_lost_whatever_it_printed() -> None:
    """A job's own steps can print the lost annotation (a timeout then cancels it); a lost job ran none."""
    cancelled_after_steps = _job(10, "tests", "cancelled", os="macos-latest", steps=4)
    github = _github([*_passed_linux_jobs(), cancelled_after_steps], annotations={10: LOST_ANNOTATION})
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


def test_a_lost_job_beside_a_failed_job_leaves_the_run_to_a_person() -> None:
    """Rerunning the failed jobs would rerun the real failure too."""
    jobs = [_job(1, "lint", "failure"), _job(2, "tests", "success"), _lost(10, "tests")]
    github = _github(jobs, annotations={10: LOST_ANNOTATION})
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


def test_a_lost_shard_is_rerun_with_the_check_that_failed_because_of_it() -> None:
    """ci.yml's `tests (<os>)` fails when one of its shards did not run (#595)."""
    jobs = [
        *_passed_linux_jobs(),
        _job(10, "tests (macos-latest, 1/3)", "success", os="macos-latest"),
        _lost(11, "tests (macos-latest, 2/3)"),
        _job(12, "tests (macos-latest)", "failure", steps=3),
    ]
    github = _github(jobs, annotations={11: LOST_ANNOTATION})
    assert rerun_lost_jobs(github, REPO, RUN_ID) == ["tests (macos-latest, 2/3)"]
    assert github.posts == [RERUN]


def test_a_lost_shard_beside_a_failed_shard_leaves_the_run_to_a_person() -> None:
    """The shards' check failed for the failed shard too, so it is no reason to rerun."""
    jobs = [
        *_passed_linux_jobs(),
        _job(10, "tests (macos-latest, 1/3)", "failure", os="macos-latest"),
        _lost(11, "tests (macos-latest, 2/3)"),
        _job(12, "tests (macos-latest)", "failure", steps=3),
    ]
    github = _github(jobs, annotations={11: LOST_ANNOTATION})
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


def test_a_lost_linux_job_is_not_rerun() -> None:
    github = _github(
        [_job(1, "lint", "success"), _job(2, "tests", "cancelled", steps=0)],
        annotations={2: LOST_ANNOTATION},
    )
    assert rerun_lost_jobs(github, REPO, RUN_ID) == []
    assert github.posts == []


@pytest.mark.parametrize(
    ("head_repository", "rerun"),
    [
        pytest.param(REPO, False, id="a newer run of the branch: a rerun would cancel it"),
        pytest.param("someone/haywire", True, id="a newer run of a fork's branch of the same name"),
    ],
)
def test_a_lost_job_is_rerun_only_while_its_run_is_the_branchs_newest(
    head_repository: str, rerun: bool
) -> None:
    newer = {
        "id": RUN_ID + 1,
        "run_number": 8,
        "head_branch": "feature",
        "head_repository": {"full_name": head_repository},
    }
    github = _github(
        [*_passed_linux_jobs(), _lost(10, "tests")], annotations={10: LOST_ANNOTATION}, other_runs=[newer]
    )
    rerun_lost_jobs(github, REPO, RUN_ID)
    assert (github.posts == [RERUN]) is rerun
