"""The Farmhand bridge: discovery, token lookup, and a session against a real Farmhand server."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import psutil
import pytest

from haywire.core.access import AccessTier
from haywire_studio.auth.operations import add_agent
from haywire_studio.farmhand.bridge import (
    developer_docs,
    find_project_root,
    locate_studio,
    principal_token,
    read_developer_doc,
)

DEAD_PID = 2**22 + 12345  # above every default pid_max, so never a live process


def _sidecar(folder: Path, *, port: int, pid: int | None = None, auth_required: bool = False) -> None:
    haywire = folder / ".haywire"
    haywire.mkdir(parents=True, exist_ok=True)
    ident = {
        "pid": os.getpid() if pid is None else pid,
        "port": port,
        "url": f"http://127.0.0.1:{port}",
        "started_at": psutil.Process(os.getpid()).create_time() if pid is None else time.time(),
        "auth_required": auth_required,
    }
    (haywire / "studio.json").write_text(json.dumps(ident), encoding="utf-8")


def test_project_root_is_the_nearest_folder_holding_haywire(tmp_path):
    (tmp_path / ".haywire").mkdir()
    deep = tmp_path / "barn" / "lib"
    deep.mkdir(parents=True)
    assert find_project_root(deep) == tmp_path.resolve()


def test_locate_studio_reads_the_project_sidecar(tmp_path):
    _sidecar(tmp_path, port=8130, auth_required=True)
    target = locate_studio(tmp_path)
    assert target is not None
    assert target.url == "http://127.0.0.1:8130/mcp/"
    assert target.auth_required is True
    assert target.source == "sidecar"


def test_locate_studio_ignores_a_dead_studio(tmp_path):
    _sidecar(tmp_path, port=8130, pid=DEAD_PID)
    assert locate_studio(tmp_path) is None


def test_principal_token_reads_an_agent_principal(tmp_path):
    document = tmp_path / "security.json"
    agent = add_agent("farmhand", AccessTier.EDIT, path=document)
    assert principal_token("farmhand", document) == agent.token


def test_principal_token_is_none_without_that_principal(tmp_path):
    document = tmp_path / "security.json"
    add_agent("someone-else", AccessTier.EDIT, path=document)
    assert principal_token("farmhand", document) is None


def _developer_project(tmp_path: Path) -> Path:
    project = tmp_path / "repo"
    pages = project / "docs" / "collaboration"
    pages.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[tool.haywire.agents]\ndeveloper-docs = "docs"\n', encoding="utf-8"
    )
    (pages / "workflow.md").write_text(
        "---\nserve: developer\nscope: Read before a commit\n---\n# The workflow\nRule.\n", encoding="utf-8"
    )
    (pages / "notes.md").write_text("# Notes\n", encoding="utf-8")
    return project


def test_a_developer_page_is_read_from_its_folder_and_never_outside_it(tmp_path):
    root = developer_docs(_developer_project(tmp_path))
    assert root is not None
    assert "Rule." in read_developer_doc(root, "collaboration/workflow.md")
    with pytest.raises(FileNotFoundError):
        read_developer_doc(root, "../pyproject.toml")


def test_a_developer_page_links_developer_pages_on_dev_and_other_pages_on_docs(tmp_path):
    root = developer_docs(_developer_project(tmp_path))
    assert root is not None
    (root / "collaboration" / "brief.md").write_text(
        "---\nserve: developer\n---\n# Brief\n"
        "[workflow](workflow.md#live-check) [notes](notes.md) [ports](../guides/ports.md) "
        "[`setting[INT]`](../reference/api/setting.md) [site](https://example.org/a.md)\n",
        encoding="utf-8",
    )
    text = read_developer_doc(root, "collaboration/brief.md")
    assert "[workflow](farmhand://dev/collaboration/workflow.md#live-check)" in text
    assert "[notes](farmhand://docs/collaboration/notes.md)" in text
    assert "[ports](farmhand://docs/guides/ports.md)" in text
    assert "[`setting[INT]`](farmhand://docs/reference/api/setting.md)" in text
    assert "[site](https://example.org/a.md)" in text
