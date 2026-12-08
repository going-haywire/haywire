"""`haywire docs --json <path>` writes the coverage report to a file."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from haywire_studio.packaging.docs import generate as docs_generate

pytestmark = pytest.mark.unit


def _run_main(argv: list[str]) -> int:
    """Invoke haywire's main() with a fake argv; returns the process exit code.

    Every subcommand exits through ``SystemExit(<handler's return>)``, so a
    successful run raises ``SystemExit(0)`` rather than returning.
    """
    from haywire_studio.app import main

    with patch.object(sys, "argv", ["haywire", *argv]):
        with pytest.raises(SystemExit) as excinfo:
            main()
    return int(excinfo.value.code or 0)


def test_json_flag_writes_the_coverage_map(tmp_path: Path) -> None:
    out = tmp_path / "coverage.json"

    with patch.object(
        docs_generate,
        "generate_all_docs",
        return_value={"beta": [], "alpha": ["node Foo: missing docstring"]},
    ):
        _run_main(["docs", "--all", "--json", str(out)])

    data = json.loads(out.read_text())
    assert data == {"beta": [], "alpha": ["node Foo: missing docstring"]}


def test_json_flag_creates_missing_parent_directories(tmp_path: Path) -> None:
    out = tmp_path / "nested" / "deeper" / "coverage.json"

    with patch.object(docs_generate, "generate_all_docs", return_value={}):
        _run_main(["docs", "--all", "--json", str(out)])

    assert out.is_file()
    assert json.loads(out.read_text()) == {}


def test_coverage_gaps_still_exit_zero(tmp_path: Path) -> None:
    """A coverage gap is feedback, not a failure — the pipeline must not abort on it."""
    out = tmp_path / "coverage.json"

    with patch.object(docs_generate, "generate_all_docs", return_value={"alpha": ["gap"]}):
        assert _run_main(["docs", "--all", "--json", str(out)]) == 0

    assert json.loads(out.read_text()) == {"alpha": ["gap"]}
