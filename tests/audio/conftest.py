"""Fixtures of the audio tests."""

from __future__ import annotations

import sys

import pytest


@pytest.fixture(autouse=True)
def no_jack_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the tests off this computer's JACK server: ``import jack`` fails, as without libjack.

    The sound system is then PortAudio's (``haybale_audio.io.sound_system``), which the tests fake;
    a test of the JACK sound system puts a fake ``jack`` module in its place.
    """
    monkeypatch.setitem(sys.modules, "jack", None)
