"""Mutate the production lines changed since the last nightly run, and report what no test kills.

A mutant is the code with one small change: ``<`` for ``<=``, ``not`` added, a decorator
dropped. A test suite that protects the code fails on it (the mutant is *killed*); one that
stays green lets it *survive*, and the survivor points at a behaviour no test checks (CS-V9, a
test can fail). ``.github/workflows/mutation.yml`` runs this every night, report-only; the
design is ``workbench/plans/2026-12-09-test-signal-and-pass-3.md``, §2b.

Three steps, each a subcommand:

``plan``
    The lines to mutate: those under ``packages/`` and ``barn/`` changed since ``--since``
    (by default the commit of the last nightly on ``master`` whose ``plan`` job succeeded,
    whatever its shards did, else the last day), or every line of ``--paths``. cosmic-ray
    lists the mutants on those lines; a mutant in a type annotation (or an ``if
    TYPE_CHECKING:`` block), a docstring or a log call is dropped, as is one of the bare
    ``*`` or ``/`` of a signature, or one that does not compile. One run of the non-browser
    tests with ``--cov-context=test`` then maps each line to the tests that execute it. A
    line only the import of its module executes (a constant, a decorator) maps to every test
    of its file; a mutant on a line no test executes is not run and is reported as such.
``run``
    One shard of the mutants (``--shard 2/4``): each is written into its file in place, as
    cosmic-ray does (the editable installs of the workspace import the file where it is),
    only the tests mapped to its lines run against it, and the file is put back. Each result
    is written when it is known, a JSON object per line, so a shard that is cut off leaves
    what it finished. The shard stops starting mutants once ``--budget-minutes`` have passed
    and stops the running one ``--grace-minutes`` later; both count as ``budget``.
``report``
    The survivors (file, line, change, tests run), the mutants not tested (out of time, or
    lost with their shard), the lines no test runs, and the counts, as Markdown for the job
    summary and an artifact. It fails nothing.

Locally, on a clean checkout (``run`` refuses a file that changed since ``plan``)::

    uv run python scripts/mutation.py plan \\
        --paths packages/haywire-studio/src/haywire_studio/security/posture.py \\
        --tests tests/security --out .mutation/plan.json
    uv run python scripts/mutation.py run .mutation/plan.json --out .mutation/results.jsonl
    uv run python scripts/mutation.py report .mutation/plan.json .mutation/results.jsonl
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import difflib
import hashlib
import importlib.util
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import warnings
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import cosmic_ray.plugins
from cosmic_ray.ast import ast_nodes, get_ast
from cosmic_ray.mutating import mutate_code, use_mutation
from coverage import CoverageData

ROOT = Path(__file__).resolve().parent.parent
SCOPE = ("packages", "barn")
WORKFLOW = "mutation.yml"
PLAN_JOB = "plan"  # the job of WORKFLOW that runs `plan`
# The tests the map runs by default: the non-browser tier, as CI runs it. A browser test drives
# a studio in another process, which the coverage of this one cannot see. Not --dist worksteal:
# some tests run code only when no earlier test of their worker did, so it changes the map.
DEFAULT_TESTS = ("-m", "not browser and not perf", "-n", "4", "tests")
# A mutant's tests get this long, plus ten times what they took in the map: a mutant that loops
# forever is killed by the timeout.
TIMEOUT_FLOOR_S = 60.0
TIMEOUT_FACTOR = 10.0
# How pytest-timeout ends a test that outlives the suite's timeout, in every run started here
# (#565). Its default, ``signal``, raises once, in whatever the main thread runs when the alarm
# goes off: another task of the test's event loop keeps the exception, native code never takes
# it, and the run waits forever. ``thread`` prints the stacks and ends pytest's process; under
# ``-n`` the worker is replaced and the run goes on.
_TIMEOUT_METHOD = ("-o", "timeout_method=thread")
# How long after its budget a shard may still finish the mutant it is on.
GRACE_S = 900.0
# Exit codes of pytest: 0 passed (the mutant survived), 1 a test failed, 2 interrupted (a
# collection error), 3 an internal error, negative stopped by a signal (the kernel's, out of
# memory): each a kill. 4 (a usage error: a test id not found, a conftest that does not import)
# and 5 (no test collected) say nothing about the mutant.
_SURVIVED, _NOT_RUN = 0, (4, 5)
_LOG_METHODS = frozenset({"debug", "info", "warning", "warn", "error", "exception", "critical", "log"})

Pos = tuple[int, int]


# --- What changed ----------------------------------------------------------------------------


def is_production(path: str) -> bool:
    """Whether ``path`` (relative to the root) is production Python under ``packages/`` or ``barn/``."""
    parts = Path(path).parts
    return (
        len(parts) > 1
        and parts[0] in SCOPE
        and path.endswith(".py")
        and "tests" not in parts
        and parts[-1] != "conftest.py"
    )


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def changed_lines(base: str, root: Path = ROOT, head: str = "HEAD") -> dict[str, set[int]]:
    """The production lines added or changed between ``base`` and ``head``, per file."""
    diff = _git(
        root, "diff", "--unified=0", "--no-color", "-M", "--diff-filter=AMR", base, head, "--", *SCOPE
    )
    lines: dict[str, set[int]] = {}
    path: str | None = None
    for row in diff.splitlines():
        if row.startswith("+++ "):
            name = row[4:]
            path = name[2:] if name.startswith("b/") and is_production(name[2:]) else None
        elif row.startswith("@@") and path is not None:
            added = row.split(" ")[2]  # "+start[,count]"
            start, _, count = added[1:].partition(",")
            n = int(count) if count else 1
            if n:
                lines.setdefault(path, set()).update(range(int(start), int(start) + n))
    return lines


def _gh_json(root: Path, *args: str) -> Any:
    try:
        out = subprocess.run(["gh", *args], cwd=root, check=True, capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None) or error
        raise SystemExit(f"cannot ask GitHub for the last nightly (or pass --since): {detail}") from error
    return json.loads(out)


def last_nightly(root: Path = ROOT) -> str | None:
    """The commit of the last nightly on ``master`` that planned its mutants, asked of GitHub.

    A night whose shards were cut off counts; one whose ``plan`` job failed or was cancelled
    does not, so its lines stay in the next night's range. A run started by hand never counts.

    Returns:
        The commit, or ``None`` when none of the last 30 nightlies planned.

    Raises:
        SystemExit: GitHub did not answer.
    """
    runs = _gh_json(root, "run", "list", "--workflow", WORKFLOW, "--branch", "master",
                    "--event", "schedule", "--limit", "30", "--json", "databaseId,headSha")  # fmt: skip
    for r in runs:
        jobs = _gh_json(root, "run", "view", str(r["databaseId"]), "--json", "jobs")["jobs"]
        if any(job["name"] == PLAN_JOB and job["conclusion"] == "success" for job in jobs):
            return r["headSha"]
    return None


def pick_base(since: str | None, last_run: str | None, root: Path = ROOT) -> str:
    """The commit to diff against: ``since``, else the last nightly's (if HEAD has it), else a day back."""
    if since:
        return _git(root, "rev-parse", "--verify", since)
    if (
        last_run
        and subprocess.run(
            ["git", "merge-base", "--is-ancestor", last_run, "HEAD"], cwd=root, capture_output=True
        ).returncode
        == 0
    ):
        return last_run
    head_time = int(_git(root, "log", "-1", "--format=%ct", "HEAD"))
    day_before = _git(root, "rev-list", "-1", f"--before=@{head_time - 86400}", "HEAD")
    if not day_before:
        raise SystemExit("no commit a day before HEAD to diff against: pass --since")
    return day_before


# --- What not to mutate ----------------------------------------------------------------------


def _char_col(lines: Sequence[bytes], line: int, byte_col: int) -> int:
    """``ast`` counts columns in UTF-8 bytes, parso (and cosmic-ray) in characters."""
    return len(lines[line - 1][:byte_col].decode("utf-8", errors="replace"))


def _is_logger(node: ast.expr) -> bool:
    name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
    return "log" in name.lower()


def _is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def excluded_regions(source: str) -> list[tuple[str, Pos, Pos]]:
    """The spans of ``source`` a mutant is noise in: ``(reason, start, end)``, positions as cosmic-ray's.

    ``annotation``: a type annotation, never evaluated under ``from __future__ import
    annotations``, or an ``if TYPE_CHECKING:`` block, never run; ``docstring``; ``log``: a
    call of a logger's ``debug`` … ``critical``, its arguments included.
    """
    tree = ast.parse(source)
    raw = source.encode("utf-8").splitlines()
    spans: list[tuple[str, ast.AST]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            spans += [("annotation", arg.annotation) for arg in (*a.posonlyargs, *a.args, *a.kwonlyargs)
                      if arg.annotation]  # fmt: skip
            spans += [
                ("annotation", arg.annotation) for arg in (a.vararg, a.kwarg) if arg and arg.annotation
            ]
            if node.returns:
                spans.append(("annotation", node.returns))
        elif isinstance(node, ast.AnnAssign):
            spans.append(("annotation", node.annotation))
        elif isinstance(node, ast.If) and _is_type_checking(node.test):
            spans.append(("annotation", node))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _LOG_METHODS
            and _is_logger(node.func.value)
        ):
            spans.append(("log", node))
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                spans.append(("docstring", first))
    regions = []
    for reason, n in spans:
        start = (n.lineno, _char_col(raw, n.lineno, n.col_offset))  # type: ignore[attr-defined]
        end_line = n.end_lineno or n.lineno  # type: ignore[attr-defined]
        end = (end_line, _char_col(raw, end_line, n.end_col_offset or 0))  # type: ignore[attr-defined]
        regions.append((reason, start, end))
    return regions


def _is_marker(node: Any) -> str | None:
    """``signature`` for the bare ``*`` or ``/`` of a parameter list: a marker, not an operator."""
    parent = getattr(node, "parent", None)
    marker = node.type == "operator" and node.value in ("*", "/")
    return "signature" if marker and parent is not None and parent.type == "parameters" else None


def exclusion(start: Pos, regions: Iterable[tuple[str, Pos, Pos]]) -> str | None:
    """The reason a mutant at ``start`` is noise, or None."""
    return next((reason for reason, lo, hi in regions if lo <= start < hi), None)


# --- The mutants ------------------------------------------------------------------------------


@dataclass
class Mutant:
    """One mutation of one file, and the tests that run its lines."""

    id: int
    path: str
    operator: str
    occurrence: int
    line: int
    end_line: int
    before: str
    after: str
    tests: list[str] = field(default_factory=list)
    timeout: float = TIMEOUT_FLOOR_S


def _operators() -> Iterator[tuple[str, Any]]:
    for name in cosmic_ray.plugins.operator_names():
        cls = cosmic_ray.plugins.get_operator(name)
        if not cls.arguments():  # the operators that take arguments run only when configured
            yield name, cls()


def _joined(lines: Sequence[str]) -> str:
    return " ⏎ ".join(s.strip() for s in lines if s.strip())


def _change(original: str, mutated: str) -> tuple[str, str]:
    """The lines the mutant changed, before and after, each stripped and joined."""
    a, b = original.splitlines(), mutated.splitlines()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            return _joined(a[i1:i2]), _joined(b[j1:j2])
    return "", ""


def mutants_of(path: str, lines: set[int] | None, root: Path = ROOT) -> tuple[list[Mutant], Counter[str]]:
    """The mutants of ``path`` on ``lines`` (every line when None), and the count dropped per reason."""
    source = (root / path).read_text(encoding="utf-8")
    regions = excluded_regions(source)
    module = get_ast(source)
    found: list[Mutant] = []
    dropped: Counter[str] = Counter()
    for name, operator in _operators():
        positions = ((n, pos) for n in ast_nodes(module) for pos in operator.mutation_positions(n))
        for occurrence, (node, (start, end)) in enumerate(positions):
            if lines is not None and lines.isdisjoint(range(start[0], end[0] + 1)):
                continue
            if reason := _is_marker(node) or exclusion(start, regions):
                dropped[reason] += 1
                continue
            mutated = mutate_code(source, operator, occurrence)
            if mutated is None:
                continue
            try:
                with warnings.catch_warnings():  # a mutant's "is" with a literal warns
                    warnings.simplefilter("ignore", SyntaxWarning)
                    compile(mutated, path, "exec")
            except (SyntaxError, ValueError):
                dropped["invalid"] += 1
                continue
            before, after = _change(source, mutated)
            found.append(Mutant(0, path, name, occurrence, start[0], end[0], before, after))
    return found, dropped


# --- Which tests run which line ----------------------------------------------------------------


def _junit_key(nodeid: str) -> tuple[str, str]:
    """A test id as pytest's JUnit XML names it: ``(classname, name)``."""
    parts = nodeid.split("::")
    module = parts[0].removesuffix(".py").replace("/", ".")
    return ".".join([module, *parts[1:-1]]), parts[-1]


@dataclass
class LineMap:
    """What the instrumented run saw."""

    lines: dict[str, dict[int, set[str]]]  # path -> line -> test ids ("" for import time)
    seconds: dict[str, float]  # test id -> duration
    failed: set[str]  # tests that failed without a mutant: never used to judge one


def _own_env(**extra: str) -> dict[str, str]:
    """The environment of a pytest this script starts: the caller's, without its coverage run's.

    Under a caller's coverage, ``COVERAGE_FILE`` overrides the ``data_file`` of the mapping run's
    config: that run wrote into the caller's data, read back nothing, and planned no mutant
    (#653). ``COVERAGE_PROCESS_START`` or ``COVERAGE_PROCESS_CONFIG`` would measure a mutant's
    tests into it too.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "COV_CORE_"))}
    return env | extra


def map_tests(paths: Iterable[str], test_args: Sequence[str], root: Path = ROOT) -> LineMap:
    """Run the tests once with coverage per test, over ``paths`` only."""
    paths = list(paths)
    with tempfile.TemporaryDirectory() as tmp:
        rc, data, xml = Path(tmp, "coveragerc"), Path(tmp, ".coverage"), Path(tmp, "junit.xml")
        include = "\n".join(f"    {root / p}" for p in paths)
        rc.write_text(f"[run]\ndata_file = {data}\ninclude =\n{include}\n", encoding="utf-8")
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
               *_TIMEOUT_METHOD, "--cov", f"--cov-config={rc}", "--cov-context=test",
               "--cov-report=", f"--junitxml={xml}", *test_args]  # fmt: skip
        code = subprocess.run(cmd, cwd=root, env=_own_env(), stdout=subprocess.DEVNULL).returncode
        if code not in (0, 1):
            raise SystemExit(f"the instrumented test run exited {code}: {' '.join(cmd)}")
        if not xml.exists():  # a test outlived its timeout without -n, which ends the whole run
            raise SystemExit(f"the instrumented test run ended without its report: {' '.join(cmd)}")
        cov = CoverageData(str(data))
        cov.read()
        lines: dict[str, dict[int, set[str]]] = {}
        for p in paths:
            by_line = cov.contexts_by_lineno(str(root / p))
            lines[p] = {ln: {c.split("|")[0] for c in ctx} for ln, ctx in by_line.items()}
        seconds: dict[tuple[str, str], float] = {}
        failed: set[tuple[str, str]] = set()
        for case in ET.parse(xml).iter("testcase"):
            key = (case.get("classname", ""), case.get("name", ""))
            seconds[key] = float(case.get("time") or 0)
            if case.find("failure") is not None or case.find("error") is not None:
                failed.add(key)
    ids = {t for by_line in lines.values() for ts in by_line.values() for t in ts if t}
    return LineMap(
        lines,
        {t: seconds.get(_junit_key(t), 0.0) for t in ids},
        {t for t in ids if _junit_key(t) in failed},
    )


def select_tests(mutant: Mutant, tmap: LineMap) -> list[str]:
    """The tests that execute the mutant's lines; for a line only an import runs, every test of its file."""
    by_line = tmap.lines.get(mutant.path, {})
    hit = set().union(*(by_line.get(n, set()) for n in range(mutant.line, mutant.end_line + 1)))
    tests = hit - {""}
    if not tests and "" in hit:
        tests = set().union(*by_line.values()) - {""}
    return sorted(tests - tmap.failed, key=lambda t: (tmap.seconds.get(t, 0.0), t))


# --- plan --------------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan(
    scope: dict[str, set[int] | None],
    test_args: Sequence[str],
    root: Path = ROOT,
    base: str | None = None,
) -> dict[str, Any]:
    """The mutants of ``scope`` (path -> lines, None for all), each with its tests, as JSON-ready data."""
    mutants: list[Mutant] = []
    dropped: Counter[str] = Counter()
    for path, lines in sorted(scope.items()):
        found, drop = mutants_of(path, lines, root)
        mutants += found
        dropped += drop
    uncovered: dict[str, list[int]] = {}
    failed: list[str] = []
    if mutants:
        tmap = map_tests(sorted({m.path for m in mutants}), test_args, root)
        failed = sorted(tmap.failed)
        kept = []
        for m in mutants:
            m.tests = select_tests(m, tmap)
            if m.tests:
                m.timeout = TIMEOUT_FLOOR_S + TIMEOUT_FACTOR * sum(tmap.seconds.get(t, 0.0) for t in m.tests)
                kept.append(m)
            else:
                uncovered.setdefault(m.path, []).append(m.line)
        mutants = kept
    for i, m in enumerate(mutants):
        m.id = i
    return {
        "base": base,
        "head": _git(root, "rev-parse", "HEAD"),
        "files": {p: _sha256(root / p) for p in sorted(scope)},
        "changed_lines": sum(len(lines) for lines in scope.values() if lines is not None),
        "dropped": dict(sorted(dropped.items())),
        "uncovered": {p: sorted(ls) for p, ls in sorted(uncovered.items())},  # a line per mutant
        "failing_tests": failed,
        "mutants": [asdict(m) for m in mutants],
    }


# --- run ---------------------------------------------------------------------------------------


def _run_tests(tests: Sequence[str], root: Path, timeout: float) -> tuple[str, str]:
    """Run ``tests`` in a process group of their own: ``(outcome, the output's tail)``."""
    with tempfile.NamedTemporaryFile("w", suffix=".args", delete=False) as args:
        args.write("\n".join(tests))
    env = _own_env(PYTHONDONTWRITEBYTECODE="1")
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-x",
        "-q",
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
        *_TIMEOUT_METHOD,
        f"@{args.name}",
    ]
    proc = subprocess.Popen(
        cmd, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True
    )
    with contextlib.suppress(OSError):  # there is no /proc outside Linux
        # Out of memory, the kernel stops these tests first, and not the shard that runs them.
        Path(f"/proc/{proc.pid}/oom_score_adj").write_text("1000")
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return "timeout", ""
    finally:
        Path(args.name).unlink(missing_ok=True)
    tail = out.decode("utf-8", errors="replace")[-2000:]
    if proc.returncode == _SURVIVED:
        return "survived", tail
    return ("error" if proc.returncode in _NOT_RUN else "killed"), tail


def shard_of(mutants: Sequence[dict[str, Any]], shard: int, of: int) -> list[dict[str, Any]]:
    """Shard ``shard`` (1-based) of ``of``: every ``of``-th mutant, so each shard gets some of every file."""
    return [m for i, m in enumerate(mutants) if i % of == shard - 1]


def run(
    the_plan: dict[str, Any],
    shard: int = 1,
    of: int = 1,
    budget_s: float = 3600.0,
    grace_s: float = GRACE_S,
    root: Path = ROOT,
) -> Iterator[dict[str, Any]]:
    """Run one shard's mutants against their tests, yielding each result when it is known.

    Args:
        the_plan: What ``plan`` returned.
        shard: Which shard, from 1 to ``of``.
        of: The number of shards.
        budget_s: No mutant starts after this long.
        grace_s: The mutant running at the end of the budget is stopped this much later.
        root: The checkout the mutants are written into.

    Yields:
        ``{id, outcome, seconds, output}`` per mutant. The outcome is ``killed``, ``timeout``
        (its own time ran out, which counts as a kill), ``survived``, ``error`` (pytest could
        not run the tests), or ``budget`` (the shard's time ran out before or while it ran).

    Raises:
        SystemExit: A mutated file changed since the plan.
    """
    started = time.monotonic()
    for path, digest in the_plan["files"].items():
        if _sha256(root / path) != digest:
            raise SystemExit(f"{path} changed since the plan: run plan again, on a clean checkout")
        # A bytecode cache of the file as it was could be taken for a mutant of the same size
        # written within the same second; the test runs write none (PYTHONDONTWRITEBYTECODE).
        Path(importlib.util.cache_from_source(str(root / path))).unlink(missing_ok=True)
    last_start, end = started + budget_s, started + budget_s + grace_s
    for m in shard_of(the_plan["mutants"], shard, of):
        began = time.monotonic()
        if began >= last_start:
            yield {"id": m["id"], "outcome": "budget", "seconds": 0.0, "output": ""}
            continue
        operator = cosmic_ray.plugins.get_operator(m["operator"])()
        with use_mutation(root / m["path"], operator, m["occurrence"]) as (_, mutated):
            if mutated is None:
                outcome, output = "error", "cosmic-ray found no such mutation"
            else:
                left = end - time.monotonic()
                outcome, output = _run_tests(m["tests"], root, min(m["timeout"], left))
                if outcome == "timeout" and left < m["timeout"]:
                    outcome = "budget"  # stopped by the shard's end, which says nothing about the mutant
        yield {
            "id": m["id"],
            "outcome": outcome,
            "seconds": round(time.monotonic() - began, 2),
            "output": output if outcome in ("survived", "error") else "",
        }


def save_results(results: Iterable[dict[str, Any]], out: Path) -> Counter[str]:
    """Write each result to ``out`` as it comes, a JSON object per line; return the count per outcome."""
    out.parent.mkdir(parents=True, exist_ok=True)
    outcomes: Counter[str] = Counter()
    with out.open("w", encoding="utf-8") as f:
        for result in results:
            f.write(json.dumps(result) + "\n")
            f.flush()
            outcomes[result["outcome"]] += 1
    return outcomes


def read_results(path: Path) -> list[dict[str, Any]]:
    """The results in ``path``, without a last line the shard was cut off in."""
    *complete, _unfinished = path.read_bytes().split(b"\n")
    return [json.loads(line) for line in complete]


# --- report ------------------------------------------------------------------------------------


def _code(text: str) -> str:
    return "`" + text.replace("`", "'").replace("|", "\\|") + "`" if text else "*(removed)*"


def _ranges(lines: Sequence[int]) -> str:
    out: list[str] = []
    for n in sorted(set(lines)):
        if out and n == int(out[-1].split("–")[-1]) + 1:
            out[-1] = f"{out[-1].split('–')[0]}–{n}"
        else:
            out.append(str(n))
    return ", ".join(out)


def report(the_plan: dict[str, Any], results: Iterable[dict[str, Any]], blob_url: str | None = None) -> str:
    """The Markdown report: counts, each survivor, the mutants not tested, the lines no test runs."""
    by_id = {r["id"]: r for r in results}
    mutants = the_plan["mutants"]

    def outcome(m: dict[str, Any]) -> str:
        return by_id[m["id"]]["outcome"] if m["id"] in by_id else "lost"

    outcomes = Counter(map(outcome, mutants))

    def where(path: str, line: int) -> str:
        return f"[`{path}:{line}`]({blob_url}/{path}#L{line})" if blob_url else f"`{path}:{line}`"

    base = (the_plan["base"] or "")[:9]
    scope = f"the lines changed since `{base}`" if base else "every line"
    out = [
        "# Mutation testing",
        "",
        f"Mutants of {scope} in {len(the_plan['files'])} file(s) at `{the_plan['head'][:9]}`, "
        "each run against the tests that execute its lines.",
        "",
        "| Outcome | Mutants |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in sorted(outcomes.items())),
        *(f"| dropped: {k} | {v} |" for k, v in the_plan["dropped"].items()),
        f"| not run: no test runs its line | {sum(len(v) for v in the_plan['uncovered'].values())} |",
        "",
        "*killed* includes a timeout; *error*: pytest could not run the tests (exit 4 or 5); "
        "*budget*: the shard's time ran out first; *lost*: its shard was cut off and left no result. "
        "Report-only: nothing fails on a survivor.",
        "",
    ]
    survivors = [m for m in mutants if outcome(m) == "survived"]
    out += [f"## Survivors ({len(survivors)})", ""]
    if survivors:
        out += ["| Where | Change | Operator | Tests run |", "|---|---|---|---|"]
        for m in survivors:
            more = f" and {len(m['tests']) - 1} more" if len(m["tests"]) > 1 else ""
            out.append(
                f"| {where(m['path'], m['line'])} | {_code(m['before'])} → {_code(m['after'])} "
                f"| {m['operator'].split('/')[-1]} | {_code(m['tests'][0])}{more} |"
            )
    else:
        out.append("None.")
    untested: dict[tuple[str, str], list[int]] = {}
    for m in mutants:
        if (why := outcome(m)) in ("budget", "lost"):
            untested.setdefault((m["path"], why), []).append(m["line"])
    if untested:
        out += [
            "",
            f"## Not tested ({sum(map(len, untested.values()))})",
            "",
            "No later nightly mutates these lines again until they change.",
            "",
            "| File | Why | Mutants | Lines |",
            "|---|---|---|---|",
        ]
        out += [
            f"| `{p}` | {why} | {len(ls)} | {_ranges(ls)} |" for (p, why), ls in sorted(untested.items())
        ]
    if the_plan["uncovered"]:
        out += ["", "## Lines no test runs", "", "| File | Lines |", "|---|---|"]
        out += [f"| `{p}` | {_ranges(ls)} |" for p, ls in the_plan["uncovered"].items()]
    if the_plan["failing_tests"]:
        out += ["", "## Tests that failed without a mutant (left out)", ""]
        out += [f"- {_code(t)}" for t in the_plan["failing_tests"]]
    return "\n".join(out) + "\n"


# --- command line ------------------------------------------------------------------------------


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mutate changed production lines; report the survivors.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="list the mutants of the changed lines and map them to tests")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--since", default="", help="diff against this commit (default: the last nightly)")
    what.add_argument("--paths", nargs="+", help="mutate every line of these files instead")
    p.add_argument(
        "--last-run",
        help="the commit the last nightly mutated, found by `last-nightly` (default: ask GitHub here)",
    )
    p.add_argument(
        "--tests",
        help="pytest arguments of the instrumented run, one string (default: the non-browser tier)",
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--github-output", type=Path, help="append mutants=<count> to this file")

    # Its own subcommand, so the workflow's token reaches only this step and never the tests.
    sub.add_parser("last-nightly", help="print the commit of the last nightly on master that planned")

    r = sub.add_parser("run", help="run one shard of a plan's mutants")
    r.add_argument("plan", type=Path)
    r.add_argument("--shard", default="1/1", help="which shard, as k/n (default 1/1)")
    r.add_argument("--budget-minutes", type=float, default=60.0, help="start no mutant after this long")
    r.add_argument(
        "--grace-minutes",
        type=float,
        default=GRACE_S / 60,
        help="stop the mutant still running this long after the budget (default: %(default)g)",
    )
    r.add_argument("--out", type=Path, required=True)

    s = sub.add_parser("report", help="write the report of a plan and its shards' results")
    s.add_argument("plan", type=Path)
    s.add_argument("results", type=Path, nargs="*")
    s.add_argument("--summary", type=Path, help="append the report to this file (GITHUB_STEP_SUMMARY)")
    s.add_argument("--out", type=Path, help="write the report here too")
    s.add_argument("--blob-url", help="link each survivor: <server>/<repo>/blob/<sha>")

    args = parser.parse_args(argv)
    if args.command == "plan":
        scope: dict[str, set[int] | None]
        if args.paths:
            scope, base = dict.fromkeys(args.paths), None
        else:
            last_run = last_nightly() if args.last_run is None else args.last_run
            base = pick_base(args.since, last_run)
            scope = dict(changed_lines(base))
        data = plan(scope, shlex.split(args.tests) if args.tests else DEFAULT_TESTS, base=base)
        _write_json(args.out, data)
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as f:
                f.write(f"mutants={len(data['mutants'])}\n")
        print(f"{len(data['mutants'])} mutants in {len(data['files'])} files -> {args.out}")
    elif args.command == "last-nightly":
        print(last_nightly() or "")
    elif args.command == "run":
        k, _, n = args.shard.partition("/")
        budget_s, grace_s = args.budget_minutes * 60, args.grace_minutes * 60
        results = run(json.loads(args.plan.read_text()), int(k), int(n), budget_s, grace_s)
        print(f"shard {args.shard}: {dict(save_results(results, args.out))} -> {args.out}")
    else:
        found = [r for f in args.results for r in read_results(f)]
        text = report(json.loads(args.plan.read_text()), found, args.blob_url)
        for target in (args.summary, args.out):
            if target:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("a", encoding="utf-8") as f:
                    f.write(text)
        if not (args.summary or args.out):
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
