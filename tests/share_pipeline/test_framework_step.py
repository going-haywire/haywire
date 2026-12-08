"""The framework-requirement step: option generation, validation, dual write.

A floor is a restriction on CONSUMERS, not a record of what the author
tested. Raising it forces every consumer to upgrade their project first, so
the recommended option is always the lowest necessary one — keep what is
already declared.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import cast

import pytest
import toml

from haywire.core.publishing.pipeline import SharePipeline

pytestmark = pytest.mark.unit


def _project(tmp_path: Path, *, floor: str = ">=0.0.31") -> Path:
    lib = tmp_path / "barn" / "haybale-alpha"
    lib.mkdir(parents=True)
    (lib / "pyproject.toml").write_text(
        textwrap.dedent(f"""
            [project]
            name = "haybale-alpha"
            version = "0.1.0"
            dependencies = ["haywire-core{floor}", "numpy>=1.0"]
        """).lstrip()
    )
    return tmp_path


def test_keeping_the_declared_floor_is_the_recommended_option(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "haywire.core.publishing.pipeline.steps.framework._installed_core_version",
        lambda: "0.0.34",
    )
    plan = SharePipeline(_project(tmp_path)).plan_framework()

    recommended = [o for o in plan.options if o.recommended]
    assert len(recommended) == 1
    assert recommended[0].specifier == ">=0.0.31"


def test_apply_writes_the_floor_into_every_barn_library(tmp_path):
    root = _project(tmp_path)
    second = root / "barn" / "haybale-beta"
    second.mkdir()
    (second / "pyproject.toml").write_text(
        '[project]\nname = "haybale-beta"\nversion = "0.1.0"\ndependencies = ["haywire-core>=0.0.31"]\n'
    )
    pipeline = SharePipeline(root)

    written = pipeline.apply_framework(">=0.0.34")

    assert len(written) == 2
    for lib in ("haybale-alpha", "haybale-beta"):
        deps = toml.loads((root / "barn" / lib / "pyproject.toml").read_text())["project"]["dependencies"]
        assert "haywire-core>=0.0.34" in deps
        assert "numpy>=1.0" in deps or lib == "haybale-beta"


def test_apply_rejects_an_invalid_specifier(tmp_path):
    from haywire.core.publishing.pipeline import InvalidSpecifierError

    with pytest.raises(InvalidSpecifierError):
        SharePipeline(_project(tmp_path)).apply_framework("not a specifier")


def test_reordered_equivalent_specifiers_are_not_drift(tmp_path):
    """`packaging` reorders on str(): ">=0.0.31,<1.0.0" round-trips as
    "<1.0.0,>=0.0.31". Comparing raw strings would report false drift.
    """
    from haywire.core.publishing.pipeline.steps.framework import specifiers_equal

    assert specifiers_equal(">=0.0.31,<1.0.0", "<1.0.0,>=0.0.31")
    assert not specifiers_equal(">=0.0.31", ">=0.0.34")


def test_entry_omits_require_when_core_is_undeclared(tmp_path):
    """No haywire-core entry at all means no requirement to publish.

    Distinct from the bare-token case above: absent is "nobody answered",
    which the gate reads as "do not block".
    """
    from haywire.core.publishing.marketstall import _build_entry_for_library

    root = _project(tmp_path)
    lib = root / "barn" / "haybale-alpha"
    (lib / "pyproject.toml").write_text(
        '[project]\nname = "haybale-alpha"\nversion = "0.1.0"\ndependencies = ["numpy>=1.0"]\n'
    )

    entry = cast(dict, _build_entry_for_library(lib))

    assert entry.get("require", "") == ""
