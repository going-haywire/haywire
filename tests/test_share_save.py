"""Tests for `write_marketstall` (aggregates all barn/* libraries into marketstall.toml)."""

from __future__ import annotations

from pathlib import Path

import pytest
import toml


@pytest.fixture
def repo_with_two_barn_libs(tmp_path: Path) -> Path:
    """Create a fake repo with two barn libraries under barn/."""
    repo = tmp_path / "fake-repo"
    repo.mkdir()
    (repo / ".git").mkdir()  # Marks it as a git root for share's detector.

    # Library A
    lib_a = repo / "barn" / "haybale-alpha"
    (lib_a / "haybale_alpha").mkdir(parents=True)
    (lib_a / "pyproject.toml").write_text(
        "[project]\n"
        'name = "haybale-alpha"\n'
        'version = "0.0.1"\n'
        'description = "Alpha library"\n'
        'keywords = ["alpha", "demo"]\n'
        'authors = [{name = "Alpha Author"}]\n'
    )
    (lib_a / "haybale_alpha" / "__init__.py").write_text(
        '@library(label="Alpha", id="alpha", linked_libraries=["haybale_beta"])\nclass Library: pass\n'
    )

    # Library B
    lib_b = repo / "barn" / "haybale-beta"
    (lib_b / "haybale_beta").mkdir(parents=True)
    (lib_b / "pyproject.toml").write_text(
        '[project]\nname = "haybale-beta"\nversion = "0.0.1"\ndescription = "Beta library"\n'
    )
    (lib_b / "haybale_beta" / "__init__.py").write_text(
        '@library(label="Beta", id="beta")\nclass Library: pass\n'
    )

    return repo


def test_share_save_aggregates_all_barn_libraries(repo_with_two_barn_libs: Path) -> None:
    from haywire.core.publishing import write_marketstall

    write_marketstall(repo_with_two_barn_libs)

    data = toml.loads((repo_with_two_barn_libs / "marketstall.toml").read_text())
    names = sorted(pkg["name"] for pkg in data["haybales"])
    assert names == ["haybale-alpha", "haybale-beta"]
