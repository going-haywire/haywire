"""scripts/mutation.py: the lines it mutates, the mutants it drops, the tests it runs, its report."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from scripts.mutation import (
    LineMap,
    Mutant,
    changed_lines,
    last_nightly,
    main,
    mutants_of,
    pick_base,
    plan,
    read_results,
    report,
    run,
    save_results,
    select_tests,
    shard_of,
)


def _git(repo: Path, *args: str, when: int | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.test"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.test"}
    if when is not None:
        env |= {"GIT_AUTHOR_DATE": f"@{when} +0000", "GIT_COMMITTER_DATE": f"@{when} +0000"}
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], when: int | None = None) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "c", when=when)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-b", "master")
    return tmp_path


# --- the lines ---------------------------------------------------------------------------------

PROD = "packages/p/src/p/mod.py"


@pytest.mark.unit
def test_only_production_lines_added_or_changed_count(repo: Path):
    base = _commit(repo, {PROD: "a = 1\nb = 2\nc = 3\n", "packages/p/tests/test_mod.py": "x = 1\n"})
    _commit(
        repo,
        {
            PROD: "a = 1\nb = 20\nnew = 4\n",  # b changed, c deleted, new added
            "packages/p/tests/test_mod.py": "x = 2\n",
            "packages/p/README.md": "text\n",
            "barn/b/b/conftest.py": "y = 1\n",
            "barn/b/b/node.py": "z = 1\n",
            "scripts/tool.py": "w = 1\n",
        },
    )

    assert changed_lines(base, repo) == {PROD: {2, 3}, "barn/b/b/node.py": {1}}


@pytest.mark.unit
def test_the_base_is_since_then_the_last_nightly_then_a_day_back(repo: Path):
    day, t0 = 86400, 1_700_000_000
    old = _commit(repo, {PROD: "a = 1\n"}, when=t0)
    nightly = _commit(repo, {PROD: "a = 2\n"}, when=t0 + day)
    yesterday = _commit(repo, {PROD: "a = 3\n"}, when=t0 + day + 3600)
    _commit(repo, {PROD: "a = 4\n"}, when=t0 + 2 * day + 7200)

    assert pick_base(old, nightly, repo) == old
    assert pick_base("", nightly, repo) == nightly
    assert pick_base("", None, repo) == yesterday
    # A nightly HEAD does not descend from (history rewritten): a day back.
    _git(repo, "switch", "-c", "other", old)
    orphan = _commit(repo, {PROD: "a = 9\n"})
    _git(repo, "switch", "master")
    assert pick_base("", orphan, repo) == yesterday


# A stand-in gh that knows the workflow's runs and filters them as GitHub does.
GH = """#!{python}
import json, sys
args = sys.argv[1:]
runs = json.load(open({runs!r}))
opts = dict(zip(args[2::2], args[3::2]))
if runs is None:
    sys.exit("gh: no network")
if args[:2] == ["run", "list"]:
    runs = [r for r in runs if r["headBranch"] == opts.get("--branch", r["headBranch"])]
    runs = [r for r in runs if r["event"] == opts.get("--event", r["event"])]
    print(json.dumps([{{k: r[k] for k in opts["--json"].split(",")}} for r in runs]))
elif args[:2] == ["run", "view"]:
    print(json.dumps(next({{"jobs": r["jobs"]}} for r in runs if str(r["databaseId"]) == args[2])))
else:
    sys.exit("unexpected gh call: " + " ".join(args))
"""

Nightlies = Callable[[list[dict[str, Any]] | None], None]


@pytest.fixture
def nightlies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Nightlies:
    """Give GitHub these runs of the workflow, newest first; ``None``: it does not answer."""
    runs_file, gh = tmp_path / "runs.json", tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(GH.format(python=sys.executable, runs=str(runs_file)))
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")

    def answer(runs: list[dict[str, Any]] | None) -> None:
        runs_file.write_text(json.dumps(runs))

    return answer


def _nightly(
    sha: str,
    *,
    plan: str = "success",
    shard: str = "success",
    event: str = "schedule",
    branch: str = "master",
) -> dict[str, Any]:
    """A run of the workflow at ``sha``, with the conclusions of its plan job and of one of its shards."""
    jobs = [{"name": "plan", "conclusion": plan}, {"name": "mutate (1/4)", "conclusion": shard}]
    return {"databaseId": int(sha, 16), "headSha": sha, "headBranch": branch, "event": event, "jobs": jobs}


@pytest.mark.unit
@pytest.mark.parametrize("shard", ["failure", "cancelled"])
def test_a_nightly_with_a_cut_off_shard_is_the_next_ones_base(nightlies: Nightlies, shard: str):
    """#561: the base stayed at the last fully green run, so every night mutated more lines."""
    nightlies([_nightly("b2", shard=shard), _nightly("a1")])

    assert last_nightly() == "b2"


@pytest.mark.unit
@pytest.mark.parametrize("planned", ["failure", "cancelled"])
def test_a_nightly_that_never_planned_leaves_its_lines_to_the_next(nightlies: Nightlies, planned: str):
    nightlies([_nightly("c3", plan=planned, shard="skipped"), _nightly("b2"), _nightly("a1")])

    assert last_nightly() == "b2"


@pytest.mark.unit
@pytest.mark.parametrize("other", [{"event": "workflow_dispatch"}, {"branch": "fix/x"}])
def test_a_run_by_hand_or_on_another_branch_moves_no_base(nightlies: Nightlies, other: dict[str, str]):
    nightlies([_nightly("c3", **other), _nightly("b2")])

    assert last_nightly() == "b2"


@pytest.mark.unit
def test_without_a_nightly_there_is_no_base_and_without_an_answer_the_plan_stops(nightlies: Nightlies):
    """Taking "GitHub did not answer" for "no nightly" would fall back a day and skip lines."""
    nightlies([])
    assert last_nightly() is None

    nightlies(None)
    with pytest.raises(SystemExit):
        last_nightly()


@pytest.mark.unit
def test_a_night_without_new_commits_plans_nothing_and_runs_no_test(repo: Path):
    base = _commit(repo, {PROD: "a = 1\n"})
    head = _commit(repo, {PROD: "a = 2\n"})
    assert changed_lines(base, repo)  # a commit does bring lines to mutate

    # The mapping run would exit on a test file that is not there.
    the_plan = plan(dict(changed_lines(pick_base("", head, repo), repo)), ["missing.py"], repo, head)

    assert the_plan["mutants"] == []
    assert report(the_plan, [])


# --- the mutants -------------------------------------------------------------------------------

NOISY = '''\
"""A docstring: no mutant here."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    LIMIT = 1 + 1

log = logging.getLogger(__name__)


def f(a: int | None = None, *, b: bool = False) -> int | None:
    """Neither here."""
    log.debug("f %s", a is None or b)
    return a > 3


def g(a):
    return {**a}
'''


@pytest.mark.unit
def test_mutants_in_annotations_docstrings_log_calls_and_bad_syntax_are_dropped(tmp_path: Path):
    (tmp_path / "m.py").write_text(NOISY)
    lines = NOISY.splitlines()
    signature = lines.index("def f(a: int | None = None, *, b: bool = False) -> int | None:") + 1
    body = lines.index("    return a > 3") + 1
    unpack = lines.index("    return {**a}") + 1

    mutants, dropped = mutants_of("m.py", None, tmp_path)

    assert {m.line for m in mutants} == {signature, body, unpack}
    # On the signature only the default False mutates; the bare * is a marker.
    assert {m.after for m in mutants if m.line == signature} == {
        "def f(a: int | None = None, *, b: bool = True) -> int | None:"
    }
    # {**a} mutates into {+a}, which runs, and into {/a}, which does not compile.
    assert "return {+a}" in {m.after for m in mutants}
    assert "return {/a}" not in {m.after for m in mutants}
    assert set(dropped) == {"annotation", "log", "signature", "invalid"}


@pytest.mark.unit
def test_only_the_given_lines_are_mutated(tmp_path: Path):
    (tmp_path / "m.py").write_text("x = 1 + 2\ny = 3 - 4\n")

    mutants, _ = mutants_of("m.py", {2}, tmp_path)

    assert mutants
    assert {m.line for m in mutants} == {2}


# --- the tests a mutant runs -------------------------------------------------------------------


@pytest.mark.unit
def test_a_mutant_runs_the_tests_of_its_lines_and_never_a_failing_one():
    tmap = LineMap(
        lines={"m.py": {1: {""}, 2: {"t::a", "t::broken"}, 3: {"t::b"}, 4: {"", "t::c"}}},
        seconds={"t::a": 2.0, "t::b": 1.0, "t::c": 0.5},
        failed={"t::broken"},
    )
    on = {n: _mutant(n) for n in (1, 2, 4, 9)}

    assert select_tests(on[2], tmap) == ["t::a"]
    assert select_tests(on[4], tmap) == ["t::c"]  # a test ran it: not the whole file
    # A line only the import runs (a constant, a decorator): every test of the file, fastest first.
    assert select_tests(on[1], tmap) == ["t::c", "t::b", "t::a"]
    assert select_tests(on[9], tmap) == []


def _mutant(line: int) -> Mutant:
    return Mutant(0, "m.py", "core/AddNot", 0, line, line, "x", "not x")


@pytest.mark.unit
def test_the_shards_split_the_mutants_between_them():
    mutants = [{"id": i} for i in range(10)]

    shards = [shard_of(mutants, k, 4) for k in (1, 2, 3, 4)]

    assert all(shards)
    assert sorted(m["id"] for s in shards for m in s) == list(range(10))


# --- planned and run, end to end ---------------------------------------------------------------

AGE = "def is_adult(age):\n    return age >= 18\n\n\ndef unused(n):\n    return n + 1\n"
TESTS = (
    "from age import is_adult\n\n\ndef test_ages():\n    assert is_adult(30)\n    assert not is_adult(5)\n"
)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict]:
    """A project whose test misses the boundary of ``age >= 18`` and never calls ``unused``."""
    root = tmp_path_factory.mktemp("project")
    _git(root, "init", "-b", "master")
    _commit(root, {"age.py": AGE, "test_age.py": TESTS})
    return root, plan({"age.py": {2, 6}}, ["test_age.py"], root)


def test_a_mutant_the_tests_miss_survives_and_one_they_catch_is_killed(project):
    root, the_plan = project

    results = {r["id"]: r["outcome"] for r in run(the_plan, root=root)}
    by_after = {m["after"]: results[m["id"]] for m in the_plan["mutants"]}

    assert by_after["return age > 18"] == "survived"  # 18 itself is never tested
    assert by_after["return age < 18"] == "killed"
    assert (root / "age.py").read_text() == AGE


def test_a_line_no_test_runs_is_reported_and_not_run(project):
    _, the_plan = project

    assert set(the_plan["uncovered"]) == {"age.py"}
    assert set(the_plan["uncovered"]["age.py"]) == {6}
    assert the_plan["mutants"]
    assert {m["line"] for m in the_plan["mutants"]} == {2}
    assert all(m["tests"] == ["test_age.py::test_ages"] for m in the_plan["mutants"])


def test_a_spent_budget_runs_nothing(project):
    root, the_plan = project

    results = list(run(the_plan, budget_s=0, root=root))

    assert len(results) == len(the_plan["mutants"])
    assert {r["outcome"] for r in results} == {"budget"}


def _with_slow_test(project: tuple[Path, dict], timeout: float) -> tuple[Path, dict]:
    """The project's plan cut to one mutant, whose test outlasts every limit of these tests."""
    root, the_plan = project
    (root / "test_slow.py").write_text("import time\n\n\ndef test_slow():\n    time.sleep(30)\n")
    mutant = {**the_plan["mutants"][0], "tests": ["test_slow.py::test_slow"], "timeout": timeout}
    return root, {**the_plan, "mutants": [mutant]}


def test_a_mutant_stopped_by_the_shards_end_is_not_a_kill(project):
    """A timeout counts as a kill, so a cut-off reported as one would credit a test with it (#561)."""
    root, the_plan = _with_slow_test(project, timeout=60)

    (result,) = run(the_plan, budget_s=2, grace_s=1, root=root)

    assert result["outcome"] == "budget"
    assert result["seconds"] > 0  # it was started, then stopped
    assert (root / "age.py").read_text() == AGE


def test_a_mutant_that_outlasts_its_own_time_is_a_timeout(project):
    root, the_plan = _with_slow_test(project, timeout=1)

    (result,) = run(the_plan, root=root)

    assert result["outcome"] == "timeout"


def test_a_mutant_whose_tests_the_kernel_stops_is_killed_and_the_shard_goes_on(project):
    """The nightly caps the shard's memory, so a mutant that fills it ends in a SIGKILL of pytest (#561)."""
    root, the_plan = project
    (root / "test_oom.py").write_text(
        "import os\nimport signal\n\n\ndef test_oom():\n    os.kill(os.getpid(), signal.SIGKILL)\n"
    )
    stopped = {**the_plan["mutants"][0], "tests": ["test_oom.py::test_oom"]}
    missed = next(m for m in the_plan["mutants"] if m["after"] == "return age > 18")

    results = run({**the_plan, "mutants": [stopped, missed]}, root=root)

    assert [r["outcome"] for r in results] == ["killed", "survived"]
    assert (root / "age.py").read_text() == AGE


@pytest.mark.skipif(sys.platform != "linux", reason="oom_score_adj is Linux's")
def test_out_of_memory_the_kernel_stops_the_mutants_tests_before_the_shard(project):
    """The shard shares its memory cap with the tests: were it the one stopped, its results would go."""
    root, the_plan = project
    (root / "test_score.py").write_text(
        "import os\nfrom pathlib import Path\n\n\ndef test_score():\n"
        "    ours, shards = (int(Path(f'/proc/{p}/oom_score_adj').read_text())\n"
        "                    for p in ('self', os.getppid()))\n"
        "    assert ours > shards\n"
    )
    mutant = {**the_plan["mutants"][0], "tests": ["test_score.py::test_score"]}

    (result,) = run({**the_plan, "mutants": [mutant]}, root=root)

    assert result["outcome"] == "survived", result["output"]


# A teardown that hangs while another task of its event loop keeps working: pytest-timeout's
# ``signal`` method raises in that task, which keeps the exception, and the teardown waits on
# (#565). It gives up after 30 s by itself, so a run that never ends it still finishes, and green.
HANGS = """import asyncio
import contextlib
import time

import pytest


async def _wait_while_a_sibling_works():
    async def sibling():
        while True:
            time.sleep(0.05)
            await asyncio.sleep(0)

    task = asyncio.get_running_loop().create_task(sibling())
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(asyncio.Event().wait(), 30)
    task.cancel()


@pytest.fixture
def hangs():
    yield
    asyncio.run(_wait_while_a_sibling_works())


def test_hangs(hangs):
    pass
"""


@pytest.fixture
def hanging(repo: Path) -> tuple[Path, dict]:
    """A project whose suite times a test out after 1 s (the repository's: 120 s), and its plan."""
    _commit(
        repo,
        {
            "age.py": AGE,
            "test_age.py": TESTS,
            "test_hang.py": HANGS,
            "pytest.ini": "[pytest]\ntimeout = 1\n",
        },
    )
    return repo, plan({"age.py": {2}}, ["test_age.py"], repo)


def test_a_test_whose_teardown_hangs_ends_the_mapping_run(hanging):
    """Without ``-n`` the timeout ends the whole run, which then has no report to map (#565)."""
    root, _ = hanging

    with pytest.raises(SystemExit):
        plan({"age.py": {2}}, ["test_hang.py"], root)


def test_a_mutant_whose_tests_hang_in_a_teardown_is_killed_at_the_suites_timeout(hanging):
    """The mutant's own time (60 s and more) bounds the run too, at the cost of the shard's budget (#565)."""
    root, the_plan = hanging
    mutant = {**the_plan["mutants"][0], "tests": ["test_hang.py::test_hangs"]}

    (result,) = run({**the_plan, "mutants": [mutant]}, root=root)

    assert result["outcome"] == "killed"


def test_a_file_changed_since_the_plan_is_refused(project):
    root, the_plan = project
    (root / "age.py").write_text(AGE.replace("18", "21"))
    try:
        with pytest.raises(SystemExit, match="age.py"):
            list(run(the_plan, root=root))
        assert (root / "age.py").read_text() == AGE.replace("18", "21")
    finally:
        (root / "age.py").write_text(AGE)


def test_the_callers_coverage_file_reaches_neither_the_map_nor_its_data(
    repo: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
):
    """``COVERAGE_FILE`` overrode the map's data file: no mutant got a test, and ``age.py`` went
    into the caller's data, which then failed its report with *No source for code* (#653).
    """
    caller = tmp_path_factory.mktemp("caller") / ".coverage"
    monkeypatch.setenv("COVERAGE_FILE", str(caller))
    _commit(repo, {"age.py": AGE, "test_age.py": TESTS})

    the_plan = plan({"age.py": {2}}, ["test_age.py"], repo)

    assert the_plan["mutants"]
    assert all(m["tests"] == ["test_age.py::test_ages"] for m in the_plan["mutants"])
    assert not caller.exists()


def test_the_callers_coverage_does_not_measure_a_mutants_tests(
    project, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
):
    """Coverage starts in every Python process that inherits ``COVERAGE_PROCESS_START`` (#653)."""
    root, the_plan = project
    caller = tmp_path_factory.mktemp("caller")
    (caller / "coveragerc").write_text(f"[run]\ndata_file = {caller / '.coverage'}\n")
    monkeypatch.setenv("COVERAGE_PROCESS_START", str(caller / "coveragerc"))

    (result,) = run({**the_plan, "mutants": the_plan["mutants"][:1]}, root=root)

    assert result["outcome"] in ("killed", "survived")
    assert not list(caller.glob(".coverage*"))


# --- the results on disk -----------------------------------------------------------------------


@pytest.mark.unit
def test_each_result_is_on_disk_before_the_next_mutant_runs(tmp_path: Path):
    out = tmp_path / "results.jsonl"
    on_disk: list[list[int]] = []

    def shard() -> Iterator[dict[str, Any]]:
        for i in range(3):
            yield {"id": i, "outcome": "killed"}
            on_disk.append([r["id"] for r in read_results(out)])

    save_results(shard(), out)

    assert on_disk == [[0], [0, 1], [0, 1, 2]]


@pytest.mark.unit
def test_what_a_cut_off_shard_finished_reaches_the_report(tmp_path: Path):
    """The shard is killed while it writes its third result; a fourth mutant never ran."""
    plan_file, results = tmp_path / "plan.json", tmp_path / "results-1.jsonl"
    plan_file.write_text(json.dumps(_plan({10: "a > 1", 20: "b > 1", 30: "c > 1", 40: "d > 1"})))
    save_results([{"id": i, "outcome": "survived"} for i in range(3)], results)
    results.write_bytes(results.read_bytes()[:-9])

    main(["report", str(plan_file), str(results), "--out", str(tmp_path / "report.md")])

    text = (tmp_path / "report.md").read_text()
    assert "`a > 1`" in text
    assert "`b > 1`" in text
    assert "`c > 1`" not in text
    assert _untested(text) == [["`age.py`", "lost", "2", "30, 40"]]


# --- the report --------------------------------------------------------------------------------


def _plan(mutants: dict[int, str]) -> dict[str, Any]:
    """A plan of one mutant per line of ``age.py``, ids counting from 0, each with the code it leaves."""
    return {
        "base": "a" * 40,
        "head": "b" * 40,
        "files": {"age.py": ""},
        "dropped": {},
        "uncovered": {},
        "failing_tests": [],
        "mutants": [
            {"id": i, "path": "age.py", "operator": "core/X", "line": line, "before": "x", "after": after,
             "tests": ["test_age.py::test_ages"]}
            for i, (line, after) in enumerate(mutants.items())
        ],
    }  # fmt: skip


def _untested(text: str) -> list[list[str]]:
    """The cells of the report's rows of mutants not tested."""
    rows = [[cell.strip() for cell in row.strip("|").split("|")] for row in text.splitlines()]
    return [row for row in rows if len(row) == 4 and row[1] in ("budget", "lost")]


@pytest.mark.unit
def test_the_report_names_the_lines_of_the_mutants_a_night_did_not_test():
    """The next night starts from a newer commit, so nothing else would tell of them (#561)."""
    the_plan = _plan({2: "a", 3: "b", 5: "c", 7: "d", 9: "e"})
    outcomes = ["killed", "budget", "budget", "timeout"]  # and nothing for the fifth
    results = [{"id": i, "outcome": outcome} for i, outcome in enumerate(outcomes)]

    text = report(the_plan, results)

    assert _untested(text) == [["`age.py`", "budget", "2", "3, 5"], ["`age.py`", "lost", "1", "9"]]


@pytest.mark.unit
def test_the_report_lists_each_survivor_with_its_place_change_and_tests():
    the_plan = {
        "base": "a" * 40,
        "head": "b" * 40,
        "files": {"age.py": ""},
        "dropped": {"annotation": 3},
        "uncovered": {"age.py": [6, 7, 9]},
        "failing_tests": [],
        "mutants": [
            {
                "id": 0,
                "path": "age.py",
                "operator": "core/X",
                "line": 2,
                "before": "age >= 18",
                "after": "age > 18",
                "tests": ["test_age.py::test_ages", "test_age.py::test_more"],
            },
            {
                "id": 1,
                "path": "age.py",
                "operator": "core/X",
                "line": 2,
                "before": "age >= 18",
                "after": "age < 18",
                "tests": ["test_age.py::test_ages"],
            },
        ],  # fmt: skip
    }
    results = [{"id": 0, "outcome": "survived"}, {"id": 1, "outcome": "killed"}]

    text = report(the_plan, results, blob_url="https://h/r/blob/sha")

    assert "https://h/r/blob/sha/age.py#L2" in text
    assert "`age > 18`" in text
    assert "`age < 18`" not in text  # killed: not listed
    assert "test_age.py::test_ages" in text
    assert "6–7, 9" in text  # the lines no test runs
