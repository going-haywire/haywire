"""Unit tests for the studio sidecar identity file (<workspace>/.haywire/studio.json)."""

from __future__ import annotations

import os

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


def test_status_stays_alive_long_after_the_process_started(tmp_path):
    # A studio mounts Farmhand seconds after its process starts; pytest has run for a while.
    ident = write_identity(tmp_path, port=8124)
    assert ident["started_at"] == psutil.Process(os.getpid()).create_time()
    assert identity_status(ident) == "alive"


def test_status_dead_for_unused_pid(tmp_path):
    ident = write_identity(tmp_path, port=8124)
    ident["pid"] = 999999  # not a live pid
    assert identity_status(ident) == "dead"


def test_missing_interpreter_names_a_recorded_interpreter_that_is_gone(tmp_path):
    gone = str(tmp_path / ".tmpX" / "bin" / "python")
    assert missing_interpreter({"executable": gone}) == gone
