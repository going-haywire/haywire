"""Report a run of the macOS nightly on ``master`` in an issue (#538).

``.github/workflows/macos-nightly.yml`` runs the two test tiers on macOS and then this, in the
one job that may write issues. What it does depends on the run's outcome:

- **failed** (a job failed or ran out of time): opens an issue, or comments on the open one,
  with the commit, the run, the failed jobs and tests, and since when the nightly fails;
- **green** (both jobs passed): comments "green again" on the open issue, once;
- **no result** (neither: GitHub found no macOS runner, or a person cancelled): nothing the
  first time. The second scheduled night in a row goes to the issue.

One issue is open at a time, and only a person closes it. It is recognised by its author, the
workflow's own token, and the marker its first line holds, so an issue or comment someone else
wrote never counts. Test names come from the JUnit reports and are written as code, where an
``@name`` notifies nobody.

A run of another branch writes nothing: like ``--dry-run``, it shows what it would write.
To try it on any run with macOS jobs, one of CI's included::

    GITHUB_TOKEN=$(gh auth token) python3 scripts/report_macos_nightly.py \\
        going-haywire/haywire 48391290922 --reports <folder of JUnit files> --dry-run

The token comes from ``GITHUB_TOKEN``. Standard library only, so it runs before anything is
installed.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

# scripts/ is on sys.path when run as a script, not the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.rerun_lost_jobs import Api, GitHubApi, is_lost

BRANCH = "master"
# The nightly's test jobs, each with the JUnit file it uploads.
JOBS = {
    "tests (macos-latest)": "tests-macos-latest.xml",
    "browser (macos-latest)": "browser-macos-latest.xml",
}
# Who GITHUB_TOKEN writes as. The brackets keep a person from registering the name.
AUTHOR = "github-actions[bot]"
TITLE = f"The nightly macOS run on {BRANCH} is not green"
TIMEOUT_ANNOTATION = "exceeded the maximum execution time"
# GitHub refuses a body over 65,536 characters.
MAX_TESTS = 50
MAX_NAME = 300


class IssueApi(Api, Protocol):
    """The GitHub REST calls this script makes; paths start with ``/repos/``."""

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        """POST ``body`` as JSON to ``path`` and return the decoded answer."""
        ...


class Outcome(Enum):
    """What a job, or a whole run, says about the code; the value is the marker's word."""

    GREEN = "green"
    FAILED = "failed"
    NO_RESULT = "no-result"


@dataclass(frozen=True)
class Job:
    """One test job of a run; ``why`` says in words how it ended."""

    name: str
    outcome: Outcome
    why: str
    lost: bool = False
    failed_steps: tuple[str, ...] = ()


# --- What a run says -------------------------------------------------------------------------


def _read_job(api: Api, repo: str, name: str, job: dict[str, Any] | None) -> Job:
    if job is None:
        return Job(name, Outcome.NO_RESULT, "no result, the job never started")
    conclusion = job.get("conclusion")
    if conclusion is None:
        raise RuntimeError(f"{name} has not ended: the report runs after the test jobs")
    if conclusion == "success":
        return Job(name, Outcome.GREEN, "passed")
    if is_lost(api, repo, job):
        return Job(name, Outcome.NO_RESULT, "no result, GitHub found no macOS runner", lost=True)
    steps = tuple(
        step["name"]
        for step in job.get("steps") or []
        if step.get("conclusion") in ("failure", "cancelled", "timed_out")
    )
    if conclusion in ("failure", "timed_out"):
        return Job(name, Outcome.FAILED, "failed", failed_steps=steps)
    # GitHub cancels a job at its time limit, as a person does; the annotation tells them apart.
    annotations = api.get(f"/repos/{repo}/check-runs/{job['id']}/annotations")
    if any(TIMEOUT_ANNOTATION in (note.get("message") or "") for note in annotations):
        return Job(name, Outcome.FAILED, "ran out of time", failed_steps=steps)
    return Job(name, Outcome.NO_RESULT, f"no result, the job was {conclusion}")


def _read_jobs(api: Api, repo: str, run: dict[str, Any]) -> list[Job]:
    answer = api.get(f"/repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")
    by_name = {job["name"]: job for job in answer["jobs"]}
    return [_read_job(api, repo, name, by_name.get(name)) for name in JOBS]


def _outcome(jobs: list[Job]) -> Outcome:
    outcomes = {job.outcome for job in jobs}
    if Outcome.FAILED in outcomes:
        return Outcome.FAILED
    return Outcome.NO_RESULT if Outcome.NO_RESULT in outcomes else Outcome.GREEN


def _earlier_runs(api: Api, repo: str, run: dict[str, Any]) -> Iterator[tuple[dict[str, Any], Outcome]]:
    """The completed runs of the same branch before ``run``, newest first, at most 100."""
    query = urlencode({"branch": run["head_branch"], "status": "completed", "per_page": 100})
    answer = api.get(f"/repos/{repo}/actions/workflows/{run['workflow_id']}/runs?{query}")
    earlier = [other for other in answer["workflow_runs"] if other["run_number"] < run["run_number"]]
    for other in sorted(earlier, key=lambda other: other["run_number"], reverse=True):
        yield other, _outcome(_read_jobs(api, repo, other))


def _first_failure(api: Api, repo: str, run: dict[str, Any]) -> dict[str, Any]:
    """The first failed run since the last green one; ``run`` itself when there is no earlier one."""
    first = run
    for earlier, outcome in _earlier_runs(api, repo, run):
        if outcome is Outcome.GREEN:
            break
        if outcome is Outcome.FAILED:
            first = earlier
    return first


def _nights_without_result(api: Api, repo: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    """The scheduled runs without a result right before ``run``, newest first.

    A run by hand is no night: with a result it ends the row, without one it is passed over.
    """
    nights = []
    for earlier, outcome in _earlier_runs(api, repo, run):
        if outcome is not Outcome.NO_RESULT:
            break
        if earlier["event"] == "schedule":
            nights.append(earlier)
    return nights


def failed_tests(report: Path) -> list[str]:
    """Return the tests a JUnit file reports as failed or in error, as ``module::name``.

    Empty when the file is missing or cut off, as when the job ended before pytest did.
    """
    try:
        cases = list(ET.parse(report).iter("testcase"))
    except (FileNotFoundError, ET.ParseError):
        return []
    failed = [case for case in cases if case.find("failure") is not None or case.find("error") is not None]
    names = ["::".join(filter(None, (case.get("classname"), case.get("name")))) for case in failed]
    return list(dict.fromkeys(names))


# --- What it writes --------------------------------------------------------------------------


def _code_block(lines: list[str]) -> str:
    """``lines`` as a Markdown code block that no line can end, each cut to ``MAX_NAME`` characters."""
    shown = []
    for line in lines[:MAX_TESTS]:
        printable = "".join(char if char.isprintable() else " " for char in line)
        shown.append(" ".join(printable.split())[:MAX_NAME])
    text = "\n".join(shown)
    longest = max((len(ticks) for ticks in re.findall("`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    more = len(lines) - len(shown)
    return f"{fence}text\n{text}\n{fence}" + (f"\n\nand {more} more" if more else "")


def _job_text(job: Job, reports: Path) -> str:
    head = f"**{job.name}**: {job.why}"
    if job.outcome is not Outcome.FAILED:
        return head
    tests = failed_tests(reports / JOBS[job.name])
    if tests:
        return f"{head}, {len(tests)} failed test{'s' if len(tests) > 1 else ''}\n\n{_code_block(tests)}"
    if job.failed_steps:
        return f"{head}, with no failed test reported, at the step\n\n{_code_block([*job.failed_steps])}"
    return f"{head}, with no failed test reported"


def _run_text(repo: str, run: dict[str, Any]) -> str:
    sha = run["head_sha"]
    commit = f"[{sha[:9]}](https://github.com/{repo}/commit/{sha})"
    return f"{commit}, [run {run['run_number']}]({run['html_url']}) of {run['created_at'][:10]}"


def _marker(outcome: Outcome) -> str:
    return f"<!-- macos-nightly: {outcome.value} -->"


def _written_state(item: dict[str, Any]) -> Outcome | None:
    """The outcome an issue or comment of this script reports; ``None`` when it is someone else's."""
    if (item.get("user") or {}).get("login") != AUTHOR:
        return None
    first_line = (item.get("body") or "").partition("\n")[0].strip()
    return next((outcome for outcome in Outcome if first_line == _marker(outcome)), None)


def _open_issue(api: Api, repo: str) -> dict[str, Any] | None:
    query = urlencode({"state": "open", "creator": AUTHOR, "per_page": 100})
    issues = api.get(f"/repos/{repo}/issues?{query}")
    # GitHub lists pull requests as issues too.
    return next((item for item in issues if "pull_request" not in item and _written_state(item)), None)


def _last_state(api: Api, repo: str, issue: dict[str, Any]) -> Outcome | None:
    """The outcome the issue reports last, in its newest comment by this script or in its body."""
    state = _written_state(issue)
    page = 1
    while True:
        query = urlencode({"per_page": 100, "page": page})
        comments = api.get(f"/repos/{repo}/issues/{issue['number']}/comments?{query}")
        for comment in comments:
            state = _written_state(comment) or state
        if len(comments) < 100:
            return state
        page += 1


def _write(api: IssueApi, repo: str, issue: dict[str, Any] | None, body: str, *, dry_run: bool) -> str:
    """Comment ``body`` on ``issue``, or open one with it; return what was done, for the job summary."""
    if issue is None:
        guide = f"https://github.com/{repo}/blob/{BRANCH}/docs/guides/development.md#the-macos-nightly"
        body += f"\n\n[What to do with this issue]({guide}). Only a person closes it."
        if dry_run:
            return f"Dry run. Would open the issue *{TITLE}*:\n\n{body}"
        opened = api.post(f"/repos/{repo}/issues", {"title": TITLE, "body": body})
        return f"Opened {opened['html_url']}."
    if dry_run:
        return f"Dry run. Would comment on {issue['html_url']}:\n\n{body}"
    comment = api.post(f"/repos/{repo}/issues/{issue['number']}/comments", {"body": body})
    return f"Commented: {comment['html_url']}."


def report_nightly(api: IssueApi, repo: str, run_id: int, reports: Path, *, dry_run: bool = False) -> str:
    """Report one run of the nightly, whose test jobs have ended, in the issue if it belongs there.

    Args:
        repo: The repository as ``owner/name``.
        run_id: The id of the run; the run may still be going, its test jobs not.
        reports: The folder with the JUnit files named in ``JOBS``; a missing one is no error.
        dry_run: Write nothing and return what would be written. A run of a branch other than
            ``master`` is always a dry run.

    Returns:
        The job summary, as Markdown: the jobs, and what was written where.
    """
    run = api.get(f"/repos/{repo}/actions/runs/{run_id}")
    dry_run = dry_run or run["head_branch"] != BRANCH
    jobs = _read_jobs(api, repo, run)
    outcome = _outcome(jobs)
    details = "\n\n".join(_job_text(job, reports) for job in jobs)
    now = _run_text(repo, run)

    if outcome is Outcome.FAILED:
        first = _first_failure(api, repo, run)
        since = "this run" if first is run else _run_text(repo, first)
        text = f"The nightly macOS run failed at {now}.\n\nFailing since: {since}\n\n{details}"
        body = f"{_marker(outcome)}\n{text}"
        return f"{details}\n\n{_write(api, repo, _open_issue(api, repo), body, dry_run=dry_run)}"

    if outcome is Outcome.GREEN:
        issue = _open_issue(api, repo)
        if issue is None or _last_state(api, repo, issue) is Outcome.GREEN:
            return f"{details}\n\nNothing to write: no open issue waits for a green run."
        body = f"{_marker(outcome)}\nThe nightly macOS run is green again at {now}."
        return f"{details}\n\n{_write(api, repo, issue, body, dry_run=dry_run)}"

    if run["event"] != "schedule":
        return f"{details}\n\nNo result. Nothing written: only a scheduled night without one counts."
    nights = _nights_without_result(api, repo, run)
    # ci-rerun-lost.yml reruns a first attempt that only lost its runners, and the rerun reports
    # again. One night more and the first attempt reports too, so nights whose rerun never came
    # still reach the issue.
    rerun_follows = run["run_attempt"] == 1 and all(
        job.lost for job in jobs if job.outcome is not Outcome.GREEN
    )
    if len(nights) < (2 if rerun_follows else 1):
        then = (
            "The lost jobs are rerun once."
            if rerun_follows
            else "A second night in a row goes to the issue."
        )
        return f"{details}\n\nNo result. Nothing written. {then}"
    text = f"No result from the nightly macOS run, {len(nights) + 1} nights in a row, now at {now}."
    body = f"{_marker(outcome)}\n{text}\n\nNo result since: {_run_text(repo, nights[-1])}\n\n{details}"
    return f"{details}\n\n{_write(api, repo, _open_issue(api, repo), body, dry_run=dry_run)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report a run of the macOS nightly in an issue.")
    parser.add_argument("repo", help="the repository, as owner/name")
    parser.add_argument("run_id", type=int, help="the id of the run, whose test jobs have ended")
    parser.add_argument("--reports", type=Path, default=Path("reports"), help="the folder of JUnit files")
    parser.add_argument("--summary", type=Path, help="append the report to this file")
    parser.add_argument("--dry-run", action="store_true", help="show what would be written, write nothing")
    args = parser.parse_args(argv)
    api = GitHubApi(os.environ["GITHUB_TOKEN"])
    summary = report_nightly(api, args.repo, args.run_id, args.reports, dry_run=args.dry_run)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as file:
            file.write(summary + "\n")
    # The runner takes a line that starts with "::" as a command; a test name must not be one.
    print("\n".join(f"| {line}" for line in summary.splitlines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
