"""Count the ways the tests go around their seams, per file, and keep the counts from growing.

Four counts, each a rule of *V · Tests* in ``docs/reference/coding-standards.md``:

- ``private``: a private member (``obj._x``, not a dunder) of anything but ``self`` or ``cls``
  (CS-V2, a test goes through a seam);
- ``new``: an object built with ``__new__``, its ``__init__`` skipped (CS-V2);
- ``mocks``: a ``Mock``, ``MagicMock``, ``AsyncMock`` or ``create_autospec`` made (CS-V3, a double
  stands only at the edge of the process);
- ``call_asserts``: a check of the calls a double received, ``assert_called*`` and its kin,
  ``call_args``, ``call_count`` (CS-V3).

``tests/seam_baseline.json`` holds each file's counts. ``--check`` (CI) fails when a file's count
rises above its baseline, or a file the baseline does not know has one. ``--update`` writes the
counts as they are, and refuses to raise one unless ``--allow-rise`` is given: a double at the
edge of the process is allowed (CS-V3), and raising its count is then a line in the diff that a
review reads.

    uv run python scripts/test_seams.py [--check | --update [--allow-rise]]
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
BASELINE = TESTS / "seam_baseline.json"
KINDS = ("private", "new", "mocks", "call_asserts")

_MOCKS = {"Mock", "MagicMock", "AsyncMock", "NonCallableMock", "NonCallableMagicMock", "create_autospec"}
_CALL_CHECKS = {
    "assert_called",
    "assert_called_once",
    "assert_called_with",
    "assert_called_once_with",
    "assert_not_called",
    "assert_any_call",
    "assert_has_calls",
    "assert_awaited",
    "assert_awaited_once",
    "assert_awaited_with",
    "assert_awaited_once_with",
    "assert_not_awaited",
    "assert_any_await",
    "assert_has_awaits",
    "call_args",
    "call_args_list",
    "call_count",
    "await_count",
    "await_args",
    "mock_calls",
}


def _is_private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def count(source: str) -> Counter[str]:
    """The four counts of one test module's source."""
    counts: Counter[str] = Counter()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            owner = node.value
            if node.attr in _CALL_CHECKS:
                counts["call_asserts"] += 1
            elif _is_private(node.attr) and not (
                isinstance(owner, ast.Name) and owner.id in ("self", "cls")
            ):
                counts["private"] += 1
        elif isinstance(node, ast.Call):
            func = node.func
            name = (
                func.attr
                if isinstance(func, ast.Attribute)
                else func.id
                if isinstance(func, ast.Name)
                else ""
            )
            if name == "__new__":
                counts["new"] += 1
            elif name in _MOCKS:
                counts["mocks"] += 1
    return counts


def measure() -> dict[str, dict[str, int]]:
    """Every test module's non-zero counts, by its path from the repository root."""
    out: dict[str, dict[str, int]] = {}
    for path in sorted(TESTS.rglob("*.py")):
        counts = count(path.read_text(encoding="utf-8"))
        if any(counts.values()):
            out[path.relative_to(ROOT).as_posix()] = {k: counts[k] for k in KINDS if counts[k]}
    return out


def rises(now: dict[str, dict[str, int]], base: dict[str, dict[str, int]]) -> list[str]:
    """Each count above its baseline, as ``path: kind base -> now``."""
    return [
        f"{path}: {kind} {base.get(path, {}).get(kind, 0)} -> {n}"
        for path, counts in now.items()
        for kind, n in counts.items()
        if n > base.get(path, {}).get(kind, 0)
    ]


def _totals(table: dict[str, dict[str, int]]) -> dict[str, int]:
    return {k: sum(c.get(k, 0) for c in table.values()) for k in KINDS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="fail on a count above its baseline (default)")
    mode.add_argument("--update", action="store_true", help="write the counts as they are")
    parser.add_argument("--allow-rise", action="store_true", help="with --update, let a count rise")
    args = parser.parse_args(argv)

    now = measure()
    base = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    up = rises(now, base)
    if args.update:
        if up and BASELINE.exists() and not args.allow_rise:
            print("Not written: these counts rise (CS-V2, CS-V3); --allow-rise for a double at the edge:")
            print("\n".join(f"  {line}" for line in up))
            return 1
        BASELINE.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Wrote {BASELINE.relative_to(ROOT)}: {_totals(now)}")
        return 0
    if up:
        print("A test goes around its seam more than the baseline allows (CS-V2, CS-V3):")
        print("\n".join(f"  {line}" for line in up))
        print("Go through a seam, or for a double at the edge of the process:")
        print("  uv run python scripts/test_seams.py --update --allow-rise")
        return 1
    fallen = _totals(base) != _totals(now)
    print(f"Seams: {_totals(now)}" + (" (below the baseline: --update to lock it in)" if fallen else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
