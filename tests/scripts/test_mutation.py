"""scripts/mutation.py: the lines it mutates, the mutants it drops, the tests it runs, its report."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from scripts.mutation import (
    LineMap,
    Mutant,
    changed_lines,
    mutants_of,
    pick_base,
    plan,
    report,
    run,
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

    results = run(the_plan, budget_s=0, root=root)

    assert len(results) == len(the_plan["mutants"])
    assert {r["outcome"] for r in results} == {"budget"}


def test_a_file_changed_since_the_plan_is_refused(project):
    root, the_plan = project
    (root / "age.py").write_text(AGE.replace("18", "21"))
    try:
        with pytest.raises(SystemExit, match="age.py"):
            run(the_plan, root=root)
        assert (root / "age.py").read_text() == AGE.replace("18", "21")
    finally:
        (root / "age.py").write_text(AGE)


# --- the report --------------------------------------------------------------------------------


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
