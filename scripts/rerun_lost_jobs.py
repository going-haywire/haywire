"""Rerun, once, the macOS jobs of a CI run that GitHub lost to runner capacity (#454).

GitHub sometimes finds no macOS runner for a job. After 15 minutes it cancels the job
before its first step, with the annotation "The job was not acquired by Runner of type
hosted even after multiple attempts". The merge guard (``dev/hooks/guard-pr-merge.sh``)
wants a passed macOS check, so such a run blocked the merge until a person reran it.

``.github/workflows/ci-rerun-lost.yml`` runs this after a CI run and after a scheduled run
of the macOS nightly, whose lost jobs it reruns by the same rules. It reruns the run's
failed jobs only when all of these hold:

- the run is in its first attempt, so a job lost a second time is left for a person;
- every job that did not pass is a lost macOS job: cancelled, without a step, carrying
  the annotation above, or the check of lost shards, which fails because they did not run
  (``tests (macos-latest)`` of ``tests (macos-latest, 2/3)``, ci.yml's ``tests``). A job
  that failed, or that a newer push cancelled (its annotation names the concurrency group
  instead), leaves the run to a person, whose ``gh run rerun --failed`` reruns the lost
  jobs with it;
- no newer CI run exists for the same branch: a rerun joins CI's concurrency group and
  would cancel that newer run.

Rerunning the failed jobs of such a run reruns exactly its lost jobs, one or several,
in one new attempt. ``--dry-run`` makes the same checks and reruns nothing::

    GITHUB_TOKEN=$(gh auth token) python3 scripts/rerun_lost_jobs.py \
        going-haywire/haywire 48391290922 --dry-run

The token comes from ``GITHUB_TOKEN``. Standard library only, so it runs before anything
is installed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from typing import Any, Protocol
from urllib.parse import urlencode

LOST_ANNOTATION = "The job was not acquired by Runner of type hosted"
PASSED = frozenset({"success", "skipped", "neutral"})


class Api(Protocol):
    """The GitHub REST calls this script makes; paths start with ``/repos/``."""

    def get(self, path: str) -> Any:
        """Return the decoded JSON answer to a GET of ``path``."""
        ...

    def post(self, path: str) -> None:
        """POST to ``path`` without a body."""
        ...


class GitHubApi:
    """The GitHub REST API, authenticated with a token."""

    def __init__(self, token: str, base: str = "https://api.github.com") -> None:
        self._token = token
        self._base = base

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(
            self._base + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = response.read()
        return json.loads(answer) if answer else None

    def get(self, path: str) -> Any:
        """Return the decoded JSON answer to a GET of ``path``."""
        return self._request("GET", path)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        """POST ``body`` as JSON (or nothing) to ``path`` and return the decoded answer, if any."""
        return self._request("POST", path, body)


def is_lost(api: Api, repo: str, job: dict[str, Any]) -> bool:
    """Whether GitHub cancelled this macOS job because no runner took it."""
    if job.get("conclusion") != "cancelled" or job.get("steps"):
        return False
    if not any(label.startswith("macos") for label in job.get("labels") or []):
        return False
    annotations = api.get(f"/repos/{repo}/check-runs/{job['id']}/annotations")
    return any(LOST_ANNOTATION in (note.get("message") or "") for note in annotations)


def _checks_lost_shards(job: dict[str, Any], lost: list[dict[str, Any]]) -> bool:
    """Whether ``job`` is the check of shards among ``lost``, which failed because they did not run.

    ``tests (macos-latest)`` checks ``tests (macos-latest, 2/3)``; rerunning the failed jobs
    reruns it with them.
    """
    name = job["name"]
    return name.endswith(")") and any(other["name"].startswith(name[:-1] + ", ") for other in lost)


def _head_repo(run: dict[str, Any]) -> str:
    return (run.get("head_repository") or {}).get("full_name") or ""


def _newer_run_exists(api: Api, repo: str, run: dict[str, Any]) -> bool:
    """Whether the same workflow ran again for the same branch of the same repository."""
    query = urlencode({"branch": run["head_branch"], "per_page": 30})
    others = api.get(f"/repos/{repo}/actions/workflows/{run['workflow_id']}/runs?{query}")
    return any(
        other["run_number"] > run["run_number"] and _head_repo(other) == _head_repo(run)
        for other in others["workflow_runs"]
    )


def rerun_lost_jobs(api: Api, repo: str, run_id: int, *, dry_run: bool = False) -> list[str]:
    """Rerun the run's lost macOS jobs if nothing else kept it from passing.

    Args:
        repo: The repository as ``owner/name``.
        run_id: The id of a completed run of CI.
        dry_run: Make every check and rerun nothing.

    Returns:
        The names of the lost jobs that are (or, with ``dry_run``, would be) rerun; empty
        when the run is left as it is.
    """
    run = api.get(f"/repos/{repo}/actions/runs/{run_id}")
    if run["run_attempt"] != 1:
        print(f"Attempt {run['run_attempt']} of run {run_id}: a rerun is a person's call.")
        return []
    jobs = api.get(f"/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    unpassed = [job for job in jobs if job.get("conclusion") not in PASSED]
    lost = [job for job in unpassed if is_lost(api, repo, job)]
    if not lost:
        print(f"Run {run_id} lost no macOS job.")
        return []
    others = [job["name"] for job in unpassed if job not in lost and not _checks_lost_shards(job, lost)]
    if others:
        print(f"Run {run_id} also has jobs that did not pass ({', '.join(others)}); left for a person.")
        return []
    if _newer_run_exists(api, repo, run):
        print(f"A newer run exists for {run['head_branch']}; run {run_id} is left as it is.")
        return []
    names = [job["name"] for job in lost]
    if dry_run:
        print(f"Would rerun the lost jobs of run {run_id}: {', '.join(names)}. Dry run: nothing rerun.")
        return names
    api.post(f"/repos/{repo}/actions/runs/{run_id}/rerun-failed-jobs")
    print(f"Rerunning the lost jobs of run {run_id}: {', '.join(names)}.")
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rerun, once, the macOS jobs GitHub lost in a CI run.")
    parser.add_argument("repo", help="the repository, as owner/name")
    parser.add_argument("run_id", type=int, help="the id of a completed CI run")
    parser.add_argument("--dry-run", action="store_true", help="check, print, and rerun nothing")
    args = parser.parse_args(argv)
    rerun_lost_jobs(GitHubApi(os.environ["GITHUB_TOKEN"]), args.repo, args.run_id, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
