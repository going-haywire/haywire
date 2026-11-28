"""Unit tests for the studio sidecar identity file (<workspace>/.haywire/studio.json)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import psutil
import pytest

from haywire_studio.farmhand.identity import (
    IDENTITY_FILENAME,
    identity_status,
    missing_interpreter,
    read_identity,
    write_identity,
)

pytestmark = pytest.mark.unit


def test_write_creates_sidecar_with_expected_fields(tmp_path):
    ident = write_identity(tmp_path, port=8124)
    sidecar = tmp_path / ".haywire" / IDENTITY_FILENAME
    assert sidecar.exists()
    on_disk = json.loads(sidecar.read_text(encoding="utf-8"))
    assert on_disk == ident
    assert ident["pid"] == os.getpid()
    assert ident["port"] == 8124
    assert ident["project_path"] == str(Path(tmp_path).resolve())
    assert ident["project"] == Path(tmp_path).resolve().name
    assert ident["url"] == "http://127.0.0.1:8124"
    assert ident["role"] == "haywire-studio"
    assert isinstance(ident["started_at"], float)
    assert ident["executable"] == sys.executable


def test_write_makes_the_haywire_folder_ignore_itself(tmp_path):
    write_identity(tmp_path, port=8124)
    gitignore = (tmp_path / ".haywire" / ".gitignore").read_text(encoding="utf-8")
    assert gitignore == "*\n"


def test_write_accepts_str_workspace(tmp_path):
    ident = write_identity(str(tmp_path), port=9000)
    assert ident["port"] == 9000
    assert (tmp_path / ".haywire" / IDENTITY_FILENAME).exists()


def test_read_returns_none_when_absent(tmp_path):
    assert read_identity(tmp_path) is None


def test_read_returns_none_on_garbage(tmp_path):
    haywire = tmp_path / ".haywire"
    haywire.mkdir(parents=True)
    (haywire / IDENTITY_FILENAME).write_text("not json{", encoding="utf-8")
    assert read_identity(tmp_path) is None


def test_read_round_trips_write(tmp_path):
    written = write_identity(tmp_path, port=8124)
    assert read_identity(tmp_path) == written


def test_status_alive_for_current_process(tmp_path):
    ident = write_identity(tmp_path, port=8124)  # pid == this test process
    assert identity_status(ident) == "alive"


def test_status_stays_alive_long_after_the_process_started(tmp_path):
    # A studio mounts Farmhand seconds after its process starts; pytest has run for a while.
    ident = write_identity(tmp_path, port=8124)
    assert ident["started_at"] == psutil.Process(os.getpid()).create_time()
    assert identity_status(ident) == "alive"


def test_status_dead_for_unused_pid(tmp_path):
    ident = write_identity(tmp_path, port=8124)
    ident["pid"] = 999999  # not a live pid
    assert identity_status(ident) == "dead"


def test_identity_records_auth_required(tmp_path):
    ident = write_identity(tmp_path, 8124, auth_required=True)
    assert ident["auth_required"] is True
    assert json.loads((tmp_path / ".haywire" / "studio.json").read_text())["auth_required"] is True


def test_identity_defaults_auth_required_false(tmp_path):
    assert write_identity(tmp_path, 8124)["auth_required"] is False


def test_missing_interpreter_names_a_recorded_interpreter_that_is_gone(tmp_path):
    gone = str(tmp_path / ".tmpX" / "bin" / "python")
    assert missing_interpreter({"executable": gone}) == gone


def test_missing_interpreter_passes_a_present_or_unrecorded_interpreter():
    assert missing_interpreter({"executable": sys.executable}) is None
    assert missing_interpreter({}) is None
