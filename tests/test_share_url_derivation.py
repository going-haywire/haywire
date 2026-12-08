"""haywire share URL derivation via host providers — spec §6.1."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

_LIB_PYPROJECT = """[project]
name = "haybale-foo"
version = "0.1.0"
description = "x"

[tool.hatch.build.targets.wheel]
packages = ["haybale_foo"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
"""

_LIB_INIT = (
    '"""Foo."""\n'
    "from haywire.core.library.base import BaseLibrary\n"
    "from haywire.core.library.decorator import library\n"
    "\n"
    '@library(label="Foo", id="foo", version="0.1.0", description="x",\n'
    '         url="", author="", author_url="",\n'
    "         linked_libraries=[], tags=[], file_watcher=False)\n"
    "class Library(BaseLibrary):\n"
    "    def register_components(self): pass\n"
    "    def validate(self) -> bool: return True\n"
)


def _make_repo(tmp_path: Path) -> Path:
    """Scaffold a minimal repo with one barn library."""
    (tmp_path / ".git").mkdir()
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    pkg = lib_dir / "haybale_foo"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(_LIB_INIT)
    (lib_dir / "pyproject.toml").write_text(_LIB_PYPROJECT)
    return tmp_path


@pytest.mark.unit
def test_share_save_returns_share_url_for_github_remote(tmp_path: Path) -> None:
    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    repo = _make_repo(tmp_path)
    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            result = write_marketstall(repo)

    assert result.share_url == "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    assert result.out_path == repo / "marketstall.toml"
    assert result.warning is None


@pytest.mark.unit
def test_write_marketstall_with_tag_also_derives_tagged_url(tmp_path: Path) -> None:
    """A tag passed to write_marketstall pins a second, version-frozen URL."""
    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    repo = _make_repo(tmp_path)
    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            result = write_marketstall(repo, tag="v1.2.0")

    assert result.share_url == "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    assert result.tagged_url == "https://github.com/alice/cool-libs/blob/v1.2.0/marketstall.toml"
