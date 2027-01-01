"""The sound-server guard (``tests/audio_clients.py``), through real runs of a small project.

Each test runs pytest in a subprocess on a project whose conftest registers the guard as
``tests/conftest.py`` does (#745). The project's own ``jack`` module stands in for JACK-Client: it
opens no client, so a run without the guard passes every test.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

ROOT = Path(__file__).resolve().parent.parent

_CONFTEST = """
from tests.audio_clients import AudioClients, sound_server

def pytest_configure(config):
    config.pluginmanager.register(AudioClients(), "audio-clients")
"""

_FAKE_JACK = """
class Client:
    def __init__(self, name, **kwargs):
        self.name = name
"""

# As haybale-audio's jack_system.connect does: a library that does not import means no server.
_REACH_OUT = """
import importlib.util
import threading

import pytest

def _connect():
    try:
        import jack
    except ImportError:
        return None
    return jack.Client("Haywire probe")

@pytest.fixture
def connected():
    _connect()

def test_in_the_body():
    _connect()

def test_in_a_fixture(connected):
    pass

def test_on_a_thread():
    thread = threading.Thread(target=_connect)
    thread.start()
    thread.join()

def test_a_lookup():
    assert importlib.util.find_spec("jack") is not None

def test_asking(sound_server):
    assert _connect() is not None
"""


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(jack=_FAKE_JACK, test_reach_out=_REACH_OUT)
    return pytester


@pytest.mark.parametrize(
    ("test_name", "outcome"),
    [("test_in_the_body", "failed"), ("test_in_a_fixture", "errors"), ("test_on_a_thread", "failed")],
)
def test_an_unasked_client_fails_the_test_that_caught_its_refusal(
    project: pytest.Pytester, test_name: str, outcome: str
) -> None:
    """haybale-audio takes a library that does not import for no server, so the refusal alone passes."""
    result = project.runpytest_subprocess("-p", "no:cacheprovider", "-k", test_name)

    result.assert_outcomes(**{outcome: 1})
    out = result.stdout.str()
    assert f"test_reach_out.py::{test_name}" in out
    assert "jack" in out  # the library refused


def test_a_lookup_that_imports_nothing_is_let_through(project: pytest.Pytester) -> None:
    """Dependency detection looks the libraries up (``importlib.util.find_spec``) and opens no client."""
    result = project.runpytest_subprocess("-p", "no:cacheprovider", "-k", "test_a_lookup")

    result.assert_outcomes(passed=1)


def test_a_test_that_takes_the_sound_server_imports_the_library(project: pytest.Pytester) -> None:
    result = project.runpytest_subprocess("-p", "no:cacheprovider", "-k", "test_asking")

    result.assert_outcomes(passed=1)
