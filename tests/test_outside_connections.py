"""The outside-connections guard (``tests/outside_connections.py``), through real runs of a small project.

Each test runs pytest in a subprocess on a project whose conftest registers the guard as
``tests/conftest.py`` does (#594). No packet leaves the machine: the guard refuses the outside
address before the system connects.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

ROOT = Path(__file__).resolve().parent.parent

_CONFTEST = """
from tests.outside_connections import OutsideConnections

def pytest_configure(config):
    config.pluginmanager.register(OutsideConnections(), "outside-connections")
"""

# 192.0.2.1 is TEST-NET-1 (RFC 5737), an address no host answers on.
_REACH_OUT = """
import urllib.request

import pytest

def _fetch_and_carry_on():
    try:
        urllib.request.urlopen("http://192.0.2.1/marketplace.toml", timeout=5)
    except OSError:
        pass  # as code under test does that falls back to its cache

@pytest.fixture
def fetched():
    _fetch_and_carry_on()

def test_in_the_body():
    _fetch_and_carry_on()

def test_in_a_fixture(fetched):
    pass
"""

# A plain socket, so the guard sees the name ``localhost`` itself: urllib would look it up first.
_SERVE_ON_LOOPBACK = """
import socket

import pytest

@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_server_of_its_own(host):
    with socket.create_server(("127.0.0.1", 0)) as server, socket.socket() as client:
        client.connect((host, server.getsockname()[1]))
        accepted, _ = server.accept()
        with accepted:
            accepted.sendall(b"[[markets]]")
            assert client.recv(64) == b"[[markets]]"
"""


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makeconftest(_CONFTEST)
    return pytester


@pytest.mark.parametrize(
    ("test_name", "outcome"), [("test_in_the_body", "failed"), ("test_in_a_fixture", "errors")]
)
def test_a_connection_to_another_machine_fails_the_test_that_caught_its_error(
    project: pytest.Pytester, test_name: str, outcome: str
) -> None:
    """The marketplace's first refresh catches every error, so a refused connection alone passes."""
    project.makepyfile(test_reach_out=_REACH_OUT)

    result = project.runpytest_subprocess("-p", "no:cacheprovider", "-k", test_name)

    result.assert_outcomes(**{outcome: 1})
    out = result.stdout.str()
    assert f"test_reach_out.py::{test_name}" in out
    assert "192.0.2.1:80" in out


def test_a_server_the_test_serves_on_loopback_is_reached(project: pytest.Pytester) -> None:
    """A test that needs a feed serves one itself, by address or by the name ``localhost``."""
    project.makepyfile(test_serve=_SERVE_ON_LOOPBACK)

    result = project.runpytest_subprocess("-p", "no:cacheprovider")

    result.assert_outcomes(passed=2)
