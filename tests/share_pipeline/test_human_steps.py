"""The owner-only steps are one list, rendered with the project's own values."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from haywire.core.publishing.human_steps import github_owner_repo

pytestmark = pytest.mark.unit


def _repo(tmp_path: Path, *, remote: str | None) -> Path:
    root = tmp_path / "proj"
    lib = root / "barn" / "haybale-alpha"
    lib.mkdir(parents=True)
    (lib / "pyproject.toml").write_text('[project]\nname = "haybale-alpha"\nversion = "0.1.0"\n')
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, capture_output=True)
    if remote:
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=root, check=True, capture_output=True)
    return root


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/maybites/my-repo.git", ("maybites", "my-repo")),
        ("git@github.com:maybites/my-repo.git", ("maybites", "my-repo")),
        ("https://github.com/maybites/my-repo", ("maybites", "my-repo")),
        ("https://gitlab.com/maybites/my-repo.git", None),
        ("/tmp/some/bare.git", None),
    ],
)
def test_github_owner_repo(url: str, expected: tuple[str, str] | None) -> None:
    assert github_owner_repo(url) == expected


def test_share_stop_without_origin_prints_the_checklist(tmp_path: Path, capsys) -> None:
    from haywire_studio.packaging.share_cli import EXIT_HUMAN_NEEDED, run_share_cli

    root = _repo(tmp_path, remote=None)
    subprocess.run(["git", "config", "user.email", "t@t.test"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "seed"], cwd=root, check=True, capture_output=True)

    code = run_share_cli(repo_root=root, bump="patch", message=None, json_output=True)

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert code == EXIT_HUMAN_NEEDED
    assert payload["stop"]["checklist"][0].startswith("1. Create the GitHub repository")
    assert "do not attempt it yourself" in captured.err
