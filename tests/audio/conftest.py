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


@pytest.fixture(autouse=True)
def no_own_pipewire_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the tests' process on PipeWire's own configuration: a fake ``jack`` module opens no
    PipeWire client, and ``PIPEWIRE_CONFIG_DIR`` would reach every later test and subprocess.

    The tests of ``haybale_audio.io.pipewire_config`` build its folder with paths of their own.
    """
    from haybale_audio.io import pipewire_config

    monkeypatch.setattr(pipewire_config, "use_own_config", lambda: None)


@pytest.fixture(autouse=True)
def no_app_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the nodes off the test app's ``AudioDevicesState``, which lists this computer's devices.

    The nodes then work as outside an app (``haybale_audio.manager.node_devices``); a test that
    gives them a state of its own patches ``badge.get_library_state_container`` again.
    """
    from haybale_audio.manager import badge

    def no_container() -> None:
        raise RuntimeError("no library states in the audio tests")

    monkeypatch.setattr(badge, "get_library_state_container", no_container)
