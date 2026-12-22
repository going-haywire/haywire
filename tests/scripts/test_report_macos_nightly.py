"""scripts/report_macos_nightly.py: the macOS nightly on master reports in one open issue (#538)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts.report_macos_nightly import failed_tests, report_nightly
from scripts.rerun_lost_jobs import LOST_ANNOTATION

pytestmark = pytest.mark.unit

REPO = "going-haywire/haywire"
BOT = "github-actions[bot]"
# What GitHub wrote on run 50600957926's `plan` job, cancelled at its limit.
TIMED_OUT = "The job has exceeded the maximum execution time of 30m0s"
BY_HAND = "The run was canceled by @someone."

Ending = tuple[str, int, str]
# How a job ended: conclusion, number of steps, annotation.
PASSED: Ending = ("success", 11, "")
FAILED: Ending = ("failure", 11, "Process completed with exit code 1.")
LOST: Ending = ("cancelled", 0, LOST_ANNOTATION + " even after multiple attempts")
OUT_OF_TIME: Ending = ("cancelled", 11, TIMED_OUT)
STOPPED: Ending = ("cancelled", 11, BY_HAND)


class FakeGitHub:
    """GitHub's REST API, the edge of the process: the nightly's runs, and issues it can write to."""

    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []
        self.jobs: dict[int, list[dict[str, Any]]] = {}
        self.notes: dict[int, str] = {}
        self.issues: list[dict[str, Any]] = []
        self.comments: dict[int, list[dict[str, Any]]] = {}

    def add_run(
        self,
        tests: Ending,
        browser: Ending,
        *,
        event: str = "schedule",
        attempt: int = 1,
        branch: str = "master",
    ) -> int:
        """A run on the next day (the first on 2026-12-01), of a commit made of the run's number."""
        number = len(self.runs) + 1
        run_id = 1000 + number
        self.runs.append(
            {
                "id": run_id,
                "run_number": number,
                "run_attempt": attempt,
                "workflow_id": 1,
                "event": event,
                "head_branch": branch,
                "head_sha": f"{number}" * 40,
                "html_url": f"https://github.com/{REPO}/actions/runs/{run_id}",
                "created_at": f"2026-12-{number:02}T06:00:00Z",
            }
        )
        self.jobs[run_id] = [
            self._job(run_id * 10, "tests (macos-latest)", tests),
            self._job(run_id * 10 + 1, "browser (macos-latest)", browser),
            {"id": run_id * 10 + 2, "name": "report", "conclusion": None, "labels": ["ubuntu-24.04"]},
        ]
        return run_id

    def _job(self, job_id: int, name: str, ending: Ending) -> dict[str, Any]:
        conclusion, steps, note = ending
        self.notes[job_id] = note
        return {
            "id": job_id,
            "name": name,
            "conclusion": conclusion,
            "labels": ["macos-latest"],
            "steps": [
                {"name": f"step {n}", "conclusion": conclusion if n == steps else "success"}
                for n in range(1, steps + 1)
            ],
        }

    def add_issue(self, body: str, *, author: str = BOT, **fields: Any) -> dict[str, Any]:
        number = 600 + len(self.issues)
        issue = {
            "number": number,
            "state": "open",
            "html_url": f"https://github.com/{REPO}/issues/{number}",
            "user": {"login": author},
            "body": body,
            **fields,
        }
        self.issues.append(issue)
        self.comments[number] = []
        return issue

    def add_comment(self, number: int, body: str, *, author: str = BOT) -> dict[str, Any]:
        comment = {
            "html_url": f"https://github.com/{REPO}/issues/{number}#c",
            "user": {"login": author},
            "body": body,
        }
        self.comments[number].append(comment)
        return comment

    def get(self, path: str) -> Any:
        url = urlsplit(path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        match url.path.removeprefix(f"/repos/{REPO}/").split("/"):
            case ["actions", "runs", run_id]:
                return next(run for run in self.runs if run["id"] == int(run_id))
            case ["actions", "runs", run_id, "jobs"]:
                return {"jobs": self.jobs[int(run_id)]}
            case ["actions", "workflows", "1", "runs"]:
                newest_first = reversed(self.runs)
                return {"workflow_runs": [r for r in newest_first if r["head_branch"] == query["branch"]]}
            case ["check-runs", job_id, "annotations"]:
                return [{"message": self.notes[int(job_id)]}]
            case ["issues"]:
                # Every author's, so the script's own check is what tells them apart.
                return [issue for issue in reversed(self.issues) if issue["state"] == query["state"]]
            case ["issues", number, "comments"]:
                size, page = int(query["per_page"]), int(query["page"])
                return self.comments[int(number)][size * (page - 1) : size * page]
        raise AssertionError(f"unexpected GET {path}")

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        assert body is not None
        match path.removeprefix(f"/repos/{REPO}/").split("/"):
            case ["issues"]:
                return self.add_issue(body["body"], title=body["title"])
            case ["issues", number, "comments"]:
                return self.add_comment(int(number), body["body"])
        raise AssertionError(f"unexpected POST {path}")


def _junit(reports: Path, tier: str, *failed: str) -> None:
    """The report of a tier with one passed test and ``failed`` ones."""
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name="pytest")
    ET.SubElement(suite, "testcase", classname="tests.core.test_ok", name="test_that_passed")
    for name in failed:
        case = ET.SubElement(suite, "testcase", classname="tests.core.test_flow", name=name)
        ET.SubElement(case, "failure", message="assert 1 == 2").text = "traceback"
    ET.ElementTree(root).write(reports / f"{tier}-macos-latest.xml")


def _night(github: FakeGitHub, reports: Path, tests: Ending, browser: Ending, **run: Any) -> str:
    """One more run of the nightly, reported."""
    return report_nightly(github, REPO, github.add_run(tests, browser, **run), reports)


def test_the_first_failing_night_opens_an_issue_with_what_failed_where(tmp_path: Path) -> None:
    github = FakeGitHub()
    _junit(tmp_path, "browser", "test_a_wire_is_drawn", "test_a_node_moves")
    _night(github, tmp_path, PASSED, PASSED)
    _night(github, tmp_path, PASSED, FAILED)
    [issue] = github.issues
    body = issue["body"]
    assert "2" * 40 in body
    assert f"https://github.com/{REPO}/actions/runs/1002" in body
    assert "browser (macos-latest)**: failed" in body
    assert "tests (macos-latest)**: passed" in body
    assert "tests.core.test_flow::test_a_wire_is_drawn\ntests.core.test_flow::test_a_node_moves" in body
    assert "test_that_passed" not in body


def test_a_second_failing_night_comments_on_the_open_issue_since_when_it_fails(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    _night(github, tmp_path, PASSED, PASSED)
    _night(github, tmp_path, FAILED, PASSED)  # the first of this row
    _night(github, tmp_path, LOST, LOST)  # says nothing, so it ends no row
    _night(github, tmp_path, FAILED, PASSED)
    [issue] = github.issues
    newest = github.comments[issue["number"]][-1]["body"]
    assert "5" * 40 in newest
    since = newest.partition("Failing since:")[2]
    assert "2026-12-03" in since
    assert "3" * 40 in since


def test_a_failing_night_after_a_person_closed_the_issue_opens_a_new_one(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    github.issues[0]["state"] = "closed"
    _night(github, tmp_path, FAILED, PASSED)
    assert [issue["state"] for issue in github.issues] == ["closed", "open"]
    assert github.comments[github.issues[0]["number"]] == []


def test_the_first_green_night_after_a_failure_says_so_once_and_closes_nothing(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    _night(github, tmp_path, PASSED, PASSED)
    _night(github, tmp_path, PASSED, PASSED)
    [issue] = github.issues
    [comment] = github.comments[issue["number"]]
    assert "green again" in comment["body"]
    assert "2" * 40 in comment["body"]
    assert issue["state"] == "open"


def test_a_green_night_is_reported_however_long_the_issue_has_become(tmp_path: Path) -> None:
    """GitHub returns 100 comments a page; the newest of 101 is on the second."""
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    _night(github, tmp_path, PASSED, PASSED)
    comments = github.comments[github.issues[0]["number"]]
    for _ in range(99):
        github.add_comment(github.issues[0]["number"], "me too", author="someone")
    _night(github, tmp_path, FAILED, PASSED)
    assert len(comments) == 101
    _night(github, tmp_path, PASSED, PASSED)
    assert "4" * 40 in comments[-1]["body"]


def test_a_green_night_with_no_open_issue_writes_nothing(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, PASSED, PASSED)
    assert github.issues == []


@pytest.mark.parametrize("ending", [pytest.param(LOST, id="lost"), pytest.param(STOPPED, id="by a person")])
def test_the_first_night_without_a_result_shows_only_in_the_summary(ending: Ending, tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, PASSED, PASSED)
    summary = _night(github, tmp_path, PASSED, ending, attempt=2)
    assert github.issues == []
    assert "browser (macos-latest)**: no result" in summary


def test_a_second_night_in_a_row_without_a_result_reaches_the_issue_as_no_result(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, LOST, LOST, attempt=2)
    _night(github, tmp_path, LOST, PASSED, attempt=2)
    [issue] = github.issues
    assert "No result" in issue["body"]
    assert "2 nights" in issue["body"]
    assert "2026-12-01" in issue["body"].partition("since:")[2]
    assert "fail" not in issue["body"].lower()


def test_nights_without_a_result_count_only_in_a_row(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, LOST, LOST, attempt=2)
    _night(github, tmp_path, PASSED, PASSED)
    _night(github, tmp_path, LOST, LOST, attempt=2)
    assert github.issues == []


def test_a_run_by_hand_without_a_result_is_no_night(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, LOST, LOST, event="workflow_dispatch")
    _night(github, tmp_path, LOST, LOST, attempt=2)
    _night(github, tmp_path, LOST, LOST, event="workflow_dispatch", attempt=2)
    assert github.issues == []
    _night(github, tmp_path, LOST, LOST, attempt=2)  # the second scheduled one
    assert len(github.issues) == 1


def test_a_night_whose_lost_jobs_are_about_to_be_rerun_waits_for_the_rerun(tmp_path: Path) -> None:
    """ci-rerun-lost.yml reruns a first attempt; should it stop, the third night reports anyway."""
    github = FakeGitHub()
    _night(github, tmp_path, LOST, LOST)
    _night(github, tmp_path, LOST, LOST)
    assert github.issues == []
    _night(github, tmp_path, LOST, LOST)
    assert len(github.issues) == 1


def test_a_night_with_a_failed_and_a_lost_job_is_a_failure(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, LOST)
    [issue] = github.issues
    assert "tests (macos-latest)**: failed" in issue["body"]
    assert "browser (macos-latest)**: no result" in issue["body"]


def test_a_job_out_of_time_is_a_failure_and_names_its_step(tmp_path: Path) -> None:
    """GitHub cancels it like a lost job, but a suite that hangs is the tests' doing."""
    github = FakeGitHub()
    _night(github, tmp_path, OUT_OF_TIME, PASSED)
    [issue] = github.issues
    assert "step 11" in issue["body"]


@pytest.mark.parametrize(
    ("prefix", "lookalike"),
    [
        pytest.param("", {"author": "someone"}, id="a stranger's copy of the body"),
        pytest.param("Quoted:\n", {}, id="the bot's, with the marker further down"),
        pytest.param("", {"pull_request": {"url": "x"}}, id="a pull request"),
    ],
)
def test_an_open_issue_that_only_looks_like_ours_is_left_alone(
    prefix: str, lookalike: dict[str, Any], tmp_path: Path
) -> None:
    source = FakeGitHub()
    _night(source, tmp_path, FAILED, PASSED)
    [ours] = source.issues
    github = FakeGitHub()
    fake = github.add_issue(prefix + ours["body"], title=ours["title"], **lookalike)
    _night(github, tmp_path, FAILED, PASSED)
    assert github.comments[fake["number"]] == []
    assert len(github.issues) == 2


def test_a_strangers_green_comment_does_not_keep_the_nightly_from_saying_it(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    _night(github, tmp_path, PASSED, PASSED)
    comments = github.comments[github.issues[0]["number"]]
    comments[0]["user"]["login"] = "someone"
    _night(github, tmp_path, PASSED, PASSED)
    assert len(comments) == 2


def test_a_test_name_stays_code_whatever_it_holds(tmp_path: Path) -> None:
    """Outside a code block an ``@name`` would notify a person; a newline could end the block."""
    github = FakeGitHub()
    name = "test_x[```` @someone\n```\n<!-- macos-nightly: green --> $(touch x) `id` ; ::error::]"
    _junit(tmp_path, "tests", name)
    _night(github, tmp_path, FAILED, PASSED)
    lines = github.issues[0]["body"].splitlines()
    shown = lines.index(
        "tests.core.test_flow::"
        "test_x[```` @someone ``` <!-- macos-nightly: green --> $(touch x) `id` ; ::error::]"
    )
    # Five backticks: a fence only ends at one as long as itself, and the name holds four.
    assert lines[shown - 1] == "`````text"
    assert lines[shown + 1] == "`````"
    assert sum("@someone" in line for line in lines) == 1


def test_a_night_with_very_many_failures_still_fits_an_issue(tmp_path: Path) -> None:
    """GitHub refuses a body over 65,536 characters, and the failure would go unreported."""
    github = FakeGitHub()
    for tier in ("tests", "browser"):
        _junit(tmp_path, tier, *(f"test_{n}[{'x' * 5000}]" for n in range(400)))
    _night(github, tmp_path, FAILED, FAILED)
    body = github.issues[0]["body"]
    assert len(body) < 65_536
    assert "400 failed tests" in body


def test_a_run_of_another_branch_writes_nothing_and_shows_what_it_would(tmp_path: Path) -> None:
    github = FakeGitHub()
    _junit(tmp_path, "tests", "test_broken")
    summary = _night(github, tmp_path, FAILED, PASSED, event="workflow_dispatch", branch="fix/mac")
    assert github.issues == []
    assert "tests.core.test_flow::test_broken" in summary


def test_a_dry_run_writes_nothing_to_an_open_issue(tmp_path: Path) -> None:
    github = FakeGitHub()
    _night(github, tmp_path, FAILED, PASSED)
    [issue] = github.issues
    run_id = github.add_run(PASSED, PASSED)
    summary = report_nightly(github, REPO, run_id, tmp_path, dry_run=True)
    assert github.comments[issue["number"]] == []
    assert issue["html_url"] in summary


def test_a_test_that_errors_in_its_setup_and_teardown_is_named_once(tmp_path: Path) -> None:
    """Pytest writes a collection error with an empty classname."""
    report = tmp_path / "report.xml"
    report.write_text(
        "<testsuites><testsuite>"
        '<testcase classname="tests.ui.test_a" name="test_one"><error message="setup"/></testcase>'
        '<testcase classname="tests.ui.test_a" name="test_one"><error message="teardown"/></testcase>'
        '<testcase classname="" name="tests.ui.test_b"><error message="collection failure"/></testcase>'
        '<testcase classname="tests.ui.test_c" name="test_skipped"><skipped/></testcase>'
        "</testsuite></testsuites>"
    )
    assert failed_tests(report) == ["tests.ui.test_a::test_one", "tests.ui.test_b"]


def test_a_report_cut_off_mid_write_still_leaves_the_failure_reported(tmp_path: Path) -> None:
    github = FakeGitHub()
    (tmp_path / "tests-macos-latest.xml").write_text('<testsuites><testsuite><testcase name="a')
    _night(github, tmp_path, FAILED, PASSED)
    assert "step 11" in github.issues[0]["body"]
