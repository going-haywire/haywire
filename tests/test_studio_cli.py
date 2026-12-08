"""``haywire studio start|stop|status`` against a fake studio process."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import textwrap
from pathlib import Path

import psutil
import pytest

from haywire_studio.cli import studiocmd

# A stand-in for the studio: listens on the folder's port, writes studio.json, stops on SIGINT.
FAKE_STUDIO = textwrap.dedent(
    """
    import json, signal, socket, sys
    from pathlib import Path
    from haywire_studio.farmhand.identity import write_identity

    path = Path(".haywire/settings.json")
    settings = json.loads(path.read_text()) if path.exists() else {}
    port = settings.get("network", {}).get("port", {}).get("value", 8124)
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen()
    write_identity(Path.cwd(), port)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    while True:
        server.accept()[0].close()
    """
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / "proj"
    (folder / ".haywire").mkdir(parents=True)
    studiocmd.save_port(folder, _free_port())
    script = tmp_path / "fake_studio.py"
    script.write_text(FAKE_STUDIO, encoding="utf-8")
    monkeypatch.setattr(studiocmd, "studio_command", lambda _project, browser: [sys.executable, str(script)])
    yield folder
    ident = studiocmd.read_identity(folder)
    if ident and psutil.pid_exists(ident["pid"]):
        psutil.Process(ident["pid"]).kill()


def _run(handler, project: Path, **extra) -> int:
    return handler(argparse.Namespace(project=str(project), **extra))


def test_start_waits_until_the_studio_answers_then_stop_stops_it(project, capsys):
    port, _ = studiocmd.folder_port(project)
    assert _run(studiocmd._start, project, timeout=20.0, browser=False) == 0
    assert f"is up: http://127.0.0.1:{port}" in capsys.readouterr().out
    assert studiocmd.port_state(project, port).holder == "this folder"

    _run(studiocmd._status, project)
    assert "started by 'haywire studio start'" in capsys.readouterr().out

    assert _run(studiocmd._stop, project, force=False) == 0
    assert not studiocmd.listening(port)


def test_save_port_keeps_other_settings(tmp_path):
    (tmp_path / ".haywire").mkdir()
    (tmp_path / ".haywire" / "settings.json").write_text(json.dumps({"debug": {"x": 1}}))
    studiocmd.save_port(tmp_path, 8200)
    assert json.loads((tmp_path / ".haywire" / "settings.json").read_text()) == {
        "debug": {"x": 1},
        "network": {"port": {"value": 8200}},
    }
