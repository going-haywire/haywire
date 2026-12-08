"""Tests for the barn repo-shape queries (leaf module, no haywire_studio deps)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from haywire.core.publishing.barn import barn_library_dirs, current_ref

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.test")
    _git(repo, "config", "user.name", "T")


def test_finds_directories_with_pyproject_toml(tmp_path: Path) -> None:
    barn = tmp_path / "barn"
    for name in ("haybale-b", "haybale-a"):
        lib = barn / name
        lib.mkdir(parents=True)
        (lib / "pyproject.toml").write_text("[project]\nname = 'x'\n")

    result = barn_library_dirs(tmp_path)

    assert result == sorted(result)
    assert result == [barn / "haybale-a", barn / "haybale-b"]


def test_ignores_directory_literally_named_pyproject_toml(tmp_path: Path) -> None:
    """A directory named pyproject.toml passes .exists() but is not a manifest.

    This is the predicate distinction the plan calls out: .is_file() correctly
    excludes it, while the old .exists()-based scan in share.py would not.
    """
    barn = tmp_path / "barn"
    lib = barn / "haybale-weird"
    lib.mkdir(parents=True)
    (lib / "pyproject.toml").mkdir()  # a directory, not a file

    assert barn_library_dirs(tmp_path) == []


def test_ignores_symlinked_library_dirs(tmp_path: Path) -> None:
    """A symlink under barn/ (e.g. a gitignored local-only dev library) is
    never committed, so a consumer cloning the repo would never see it —
    publishing it would advertise a library that doesn't exist for anyone
    but the author. See .insights/project_git_url_publishing_traps.md.
    """
    real_lib = tmp_path / "real-lib-elsewhere"
    real_lib.mkdir(parents=True)
    (real_lib / "pyproject.toml").write_text("[project]\nname = 'x'\n")

    barn = tmp_path / "barn"
    barn.mkdir(parents=True)
    (barn / "haybale-linked").symlink_to(real_lib, target_is_directory=True)

    assert barn_library_dirs(tmp_path) == []


# ── current_ref ──────────────────────────────────────────────────────────────


def test_current_ref_reports_a_normal_branch(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    _git(repo, "checkout", "-q", "-b", "feature-x")

    assert current_ref(repo) == "feature-x"


def test_current_ref_returns_none_on_genuine_detached_head(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "checkout", "-q", sha)  # real detachment, not a branch checkout

    assert current_ref(repo) is None


def test_current_ref_reports_the_real_name_for_an_unborn_branch(tmp_path: Path) -> None:
    """A fresh repo before its first commit: `rev-parse --abbrev-ref HEAD`
    prints the literal string "HEAD" here too, but `symbolic-ref -q HEAD`
    still succeeds and names the real branch — current_ref must use that,
    not the rev-parse string, or it would misreport a brand-new project as
    detached.
    """
    repo = tmp_path / "repo"
    _init_repo(repo)

    ref = current_ref(repo)

    assert ref is not None
    assert ref != "HEAD"
