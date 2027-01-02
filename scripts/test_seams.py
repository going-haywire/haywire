"""Count the ways the tests go around their seams, per file, and keep the counts from growing.

Four counts, each a rule of *V · Tests* in ``docs/reference/coding-standards.md``:

- ``private``: a private member (``obj._x``, not a dunder) of anything but ``self`` or ``cls``
  (CS-V2, a test goes through a seam), except a settings bag's framework members (below);
- ``new``: an object built with ``__new__``, its ``__init__`` skipped (CS-V2);
- ``mocks``: a ``Mock``, ``MagicMock``, ``AsyncMock`` or ``create_autospec`` made (CS-V3, a double
  stands only at the edge of the process);
- ``call_asserts``: a check of the calls a double received, ``assert_called*`` and its kin,
  ``call_args``, ``call_count`` (CS-V3).

A settings bag's attribute names are its fields, so every framework member on a bag starts with
``_`` (the *field-name rule*, ``docs/reference/glossary.md``, *Settings System*): ``bag._to_dict()``
or ``bag._subscribe(cb)`` is the bag's API, not a private read. The script finds those names in
the code each run, without importing ``haywire`` (it runs in CI's ``lint`` job): of the ``_``
methods, dunders left out, that ``class Settings`` defines in ``settings.py``, those its
docstring names and those production code (``packages/`` and ``barn/``, ``tests`` folders left
out) reads from outside that file on an object other than ``self`` or ``cls``. The exemption
goes by name, so ``_NOT_BAG_API`` drops a name whose only such reads are of another class's
member of that name.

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
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
BASELINE = TESTS / "seam_baseline.json"
KINDS = ("private", "new", "mocks", "call_asserts")
SETTINGS = ROOT / "packages" / "haywire-core" / "src" / "haywire" / "core" / "settings" / "settings.py"
PRODUCTION = (ROOT / "packages", ROOT / "barn")

# Methods of Settings that production reads from outside settings.py only on another class's
# member of the same name: a test's read of that name is no more often a bag's than theirs.
_NOT_BAG_API = {
    "_resolve": "graph/editor.py reads SetPropertyAction._resolve, the one read outside",
    "_ui_state": "ui/panel/render_utils.py reads the setting descriptor's _ui_state attribute",
}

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


def _is_own(owner: ast.expr) -> bool:
    return isinstance(owner, ast.Name) and owner.id in ("self", "cls")


def _settings_methods(source: str) -> tuple[set[str], set[str]]:
    """``class Settings``'s ``_`` methods in ``source``, dunders left out, and those its docstring names."""
    methods: set[str] = set()
    named: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            methods |= {
                member.name
                for member in node.body
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_private(member.name)
            }
            named |= set(re.findall(r"\b_[A-Za-z]\w*", ast.get_docstring(node) or ""))
    return methods, named & methods


def bag_api(settings: Path = SETTINGS, roots: Iterable[Path] = PRODUCTION) -> frozenset[str]:
    """A settings bag's framework members: the names a read of which a count leaves out.

    The ``_`` methods of ``Settings`` in ``settings`` that its docstring names, or that a module
    under ``roots``, other than ``settings`` itself and those in a ``tests`` folder, reads on an
    object other than ``self`` or ``cls``; less ``_NOT_BAG_API``.
    """
    methods, named = _settings_methods(settings.read_text(encoding="utf-8"))
    if not methods:
        return frozenset()
    # Parse only the modules that name one: most don't, and parsing them all costs a second.
    mention = re.compile(r"\.\s*(?:" + "|".join(sorted(methods)) + r")\b")
    read: set[str] = set()
    for root in roots:
        for path in root.rglob("*.py"):
            if path == settings or "tests" in path.relative_to(root).parts:
                continue
            source = path.read_text(encoding="utf-8")
            if not mention.search(source):
                continue
            read |= {
                node.attr
                for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.Attribute) and node.attr in methods and not _is_own(node.value)
            }
    return frozenset((named | read) - _NOT_BAG_API.keys())


def count(source: str, exempt: frozenset[str] = frozenset()) -> Counter[str]:
    """The four counts of one test module's source; a private read of a name in ``exempt`` is left out."""
    counts: Counter[str] = Counter()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            if node.attr in _CALL_CHECKS:
                counts["call_asserts"] += 1
            elif _is_private(node.attr) and node.attr not in exempt and not _is_own(node.value):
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
    exempt = bag_api()
    for path in sorted(TESTS.rglob("*.py")):
        counts = count(path.read_text(encoding="utf-8"), exempt)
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
        print("A rise in a file the change leaves alone: production no longer reads one of the")
        print(f"bag's framework members from outside settings.py; they now are {sorted(bag_api())}.")
        return 1
    fallen = _totals(base) != _totals(now)
    print(f"Seams: {_totals(now)}" + (" (below the baseline: --update to lock it in)" if fallen else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
