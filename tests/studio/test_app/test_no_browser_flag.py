"""``haywire --no-browser`` starts the studio without opening a browser; ``haywire`` opens one.

The command runs as typed (``main`` with its arguments), through ``run_app`` and the studio's
real app, in a workspace and a home folder under ``tmp_path``. What stands outside the process is
the server and the browser it would open: ``real_app.serving`` records what ``ui.run`` was asked
for (its ``show``) instead. The security document turns Farmhand off, so no MCP server is mounted.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from haywire_studio.security.operations import set_farmhand_enabled
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di
from tests.session_home import MARKETPLACE_FILE
from tests.studio.real_app import serving, watchers_stopped

pytestmark = pytest.mark.integration


@pytest.fixture
def haywire(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., tuple[object, dict]]]:
    """Run ``haywire <args>`` in a new workspace; return its exit code and what it asked the server for.

    ``run_app`` puts the studio's log tee in front of ``sys.stdout``, which is put back after,
    as is the ambient DI the app sets.
    """
    from haywire_studio.app import main

    home = tmp_path / "home"
    (home / ".haywire").mkdir(parents=True)
    # Subscribed to nothing: with no file the marketplace writes the default, and its first refresh
    # fetches the real feeds (tests/README.md, *Home and network*).
    (home / MARKETPLACE_FILE).parent.mkdir(parents=True)
    (home / MARKETPLACE_FILE).write_text("", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    set_farmhand_enabled(False, path=home / ".haywire" / "security.json")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    snapshot = _snapshot_ambient_di()

    def run(*args: str) -> tuple[object, dict[str, Any]]:
        monkeypatch.setattr(sys, "argv", ["haywire", *args])
        with serving(monkeypatch) as starts, watchers_stopped():
            with pytest.raises(SystemExit) as exited:
                main()
        (asked,) = starts
        return exited.value.code, asked

    try:
        yield run
    finally:
        _restore_ambient_di(snapshot)


def test_no_browser_starts_the_studio_without_opening_a_browser(haywire) -> None:
    code, asked = haywire("--no-browser")

    assert code == 0
    assert asked["show"] is False


def test_without_the_flag_the_studio_opens_a_browser(haywire) -> None:
    code, asked = haywire()

    assert code == 0
    assert asked["show"] is True
