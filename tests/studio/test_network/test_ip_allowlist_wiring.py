"""An exposed studio admits only the peers its security document allows (ADR 0028).

``haywire network expose --ranges ...`` writes the ranges into the security document, and the
studio reads it when it starts (``HaywireApp.run``): exposed, it listens on every interface and
puts the allowlist in front of everything it serves, the page, the login routes and the UI's
websocket; sealed, it listens on loopback only. ``docs/guides/security.md`` says the same.

The app is the studio's own (``real_app.haywire_app``), started as ``haywire studio`` starts it,
with a document written by the operator's own commands into a home folder under ``tmp_path``.
What stands outside the process is the server: ``real_app.serving`` records what ``ui.run`` was
asked for instead of listening on a port, and each request is a real ASGI call into NiceGUI's
app from a peer address the test picks, through the middleware the studio installed.

An entry that is no CIDR range can only come from editing the document by hand: the operator's
commands refuse to write one. The studio still starts, in the safe direction the guide's
*The security document* and ADR 0028 give, with each reason logged at CRITICAL: an allowlist
entry is dropped, and an exposed studio whose allowlist is then empty, or whose trusted proxies
hold such an entry, listens on loopback only (``docs/guides/security.md``, *Reverse proxy with auth
in front*).

One app serves the module, since building one boots every installed library. Each test starts
it again with its own document; after the first, ``run`` no longer runs the app's shutdown, which
a second start in one process never needs.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire_studio.auth.operations import add_user, enable_auth
from haywire_studio.security.operations import expose, set_farmhand_enabled, write_tls_paths
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di
from tests.studio.real_app import haywire_app, serving

pytestmark = pytest.mark.integration

STRONG = "Correct-Horse9"
RANGE = "203.0.113.0/24"  # TEST-NET-3 (RFC 5737)
INSIDE = "203.0.113.5"
OUTSIDE = "198.51.100.7"  # TEST-NET-2
PROXIES = "172.16.0.0/12"
PROXY = "172.16.0.9"  # in PROXIES, outside RANGE
SOCKET = "/_nicegui_ws/socket.io/?EIO=4&transport=websocket"  # where NiceGUI's page connects


@pytest.fixture(scope="module")
def studio_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """The studio's app, built once for the module; the ambient DI it sets is put back after."""
    snapshot = _snapshot_ambient_di()
    try:
        with haywire_app(tmp_path_factory.mktemp("workspace")) as app:
            yield app
    finally:
        _restore_ambient_di(snapshot)


@pytest.fixture
def document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The operator's security document, ``~/.haywire/security.json`` under a home in ``tmp_path``.

    Ready to expose, as ``docs/guides/security.md`` orders it: an admin, authentication on, and a
    certificate and key (files the server would load; it never starts here). Farmhand is off, so
    the studio mounts no MCP server.
    """
    home = tmp_path / "home"
    (home / ".haywire").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    path = home / ".haywire" / "security.json"
    add_user("alice", STRONG, AccessTier.ADMIN, path=path)
    enable_auth("alice", STRONG, path=path)
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert.write_text("certificate")
    key.write_text("key")
    write_tls_paths(str(cert), str(key), path=path)
    set_farmhand_enabled(False, path=path)
    return path


@pytest.fixture
def start(studio_app: Any, document: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], dict]]:
    """Start the studio on the document as it is then; return what it asked the server for.

    Authentication installs the studio's access provider, which is put back after.
    """
    provider = access_provider()
    with serving(monkeypatch) as starts:

        def start_() -> dict[str, Any]:
            studio_app.run(open_browser=False)
            (asked,) = starts
            return asked

        yield start_
    set_access_provider(provider)


def peer(address: str) -> TestClient:
    """A client connecting to the studio from ``address``."""
    from nicegui import app

    return TestClient(app, client=(address, 50000))


def logged_in(address: str) -> TestClient:
    """A client from ``address`` that logged in as ``alice``: it holds her session cookie."""
    client = peer(address)
    login = client.post("/login", data={"username": "alice", "password": STRONG}, follow_redirects=False)
    assert login.is_redirect
    return client


@pytest.mark.parametrize(("exposed", "host"), [(True, "0.0.0.0"), (False, "127.0.0.1")])
def test_an_exposed_studio_listens_on_every_interface_and_a_sealed_one_on_loopback(
    document, start, exposed: bool, host: str
) -> None:
    if exposed:
        expose([RANGE], path=document)

    assert start()["host"] == host


def test_a_peer_outside_the_ranges_is_refused_before_the_studio_answers(document, start) -> None:
    """Refused, not sent to log in: the allowlist stands in front of the login gate."""
    expose([RANGE], path=document)
    start()

    assert peer(OUTSIDE).get("/", follow_redirects=False).status_code == 403


def test_a_peer_outside_the_ranges_gets_no_websocket_even_logged_in(document, start) -> None:
    """The UI runs over Socket.IO at ``/_nicegui_ws/``: a filter of HTTP alone would let it through.

    The session cookie is a real one, from a login inside the ranges, so the login gate lets the
    websocket through and only the allowlist stands in its way: closed with 1008, policy violation
    (RFC 6455).
    """
    expose([RANGE], path=document)
    start()
    inside = logged_in(INSIDE)
    outside = peer(OUTSIDE)
    outside.cookies.update(inside.cookies)

    with pytest.raises(WebSocketDisconnect) as refused:
        with outside.websocket_connect(SOCKET):
            pass
    assert refused.value.code == 1008


def test_a_logged_in_peer_inside_the_ranges_reaches_the_websocket(document, start) -> None:
    """Socket.IO answers it (here it closes normally, 1000, with no NiceGUI server running)."""
    expose([RANGE], path=document)
    start()
    inside = logged_in(INSIDE)

    with pytest.raises(WebSocketDisconnect) as closed:
        with inside.websocket_connect(SOCKET):
            pass
    assert closed.value.code != 1008


def test_a_peer_inside_the_ranges_reaches_the_studio(document, start) -> None:
    expose([RANGE], path=document)
    start()

    assert peer(INSIDE).get("/login").status_code == 200


def test_the_studios_own_machine_reaches_it_from_outside_the_ranges(document, start) -> None:
    """Loopback is always admitted, so an operator never locks out the browser beside the studio."""
    expose([RANGE], path=document)
    start()

    assert peer("127.0.0.1").get("/login").status_code == 200


def test_a_trusted_proxy_forwards_a_client_inside_the_ranges(document, start) -> None:
    expose([RANGE], trusted_proxies=[PROXIES], path=document)
    start()

    assert peer(PROXY).get("/login").status_code == 403
    assert peer(PROXY).get("/login", headers={"X-Forwarded-For": INSIDE}).status_code == 200


def test_a_forwarded_address_from_a_peer_that_is_no_trusted_proxy_is_ignored(document, start) -> None:
    """Anyone can send ``X-Forwarded-For``: only a trusted proxy's is believed."""
    expose([RANGE], trusted_proxies=[PROXIES], path=document)
    start()

    assert peer(OUTSIDE).get("/login", headers={"X-Forwarded-For": INSIDE}).status_code == 403


@pytest.mark.parametrize(("proxies", "warned"), [((), True), ((PROXIES,), False)])
def test_an_exposed_studio_without_trusted_proxies_warns_that_forwarded_addresses_are_ignored(
    document, start, caplog, proxies: tuple[str, ...], warned: bool
) -> None:
    """Behind a reverse proxy, every client would look like the proxy: the log names the setting to fix."""
    expose([RANGE], trusted_proxies=proxies, path=document)

    with caplog.at_level(logging.WARNING, logger="haywire_studio.app"):
        start()

    warnings = [
        r for r in caplog.records if r.levelno == logging.WARNING and "trusted_proxies" in r.getMessage()
    ]
    assert bool(warnings) is warned


def hand_edit(document: Path, **network: Any) -> None:
    """Change fields of the document's ``network`` block in the file, as an operator's editor would."""
    raw = json.loads(document.read_text(encoding="utf-8"))
    raw["network"].update(network)
    document.write_text(json.dumps(raw), encoding="utf-8")


def critical_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.CRITICAL]


def test_an_allowlist_entry_that_is_no_cidr_range_is_dropped_and_the_other_ranges_still_hold(
    document, start, caplog
) -> None:
    """Dropping the entry admits fewer peers, the safe direction; the allowlist stays in front (#586)."""
    expose([RANGE], path=document)
    hand_edit(document, allowed_ranges=[RANGE, "not-a-cidr"])

    with caplog.at_level(logging.CRITICAL, logger="haywire_studio.app"):
        assert start()["host"] == "0.0.0.0"

    assert any("not-a-cidr" in line for line in critical_lines(caplog))
    assert peer(INSIDE).get("/login").status_code == 200
    assert peer(OUTSIDE).get("/login").status_code == 403


@pytest.mark.parametrize("ranges", [[], ["not-a-cidr"]], ids=["empty", "emptied-by-the-drop"])
def test_an_exposed_document_with_an_empty_allowlist_starts_on_loopback(
    document, start, ranges: list[str]
) -> None:
    """Exposed with no range admits no remote peer, so the studio is not exposed at all (ADR 0028)."""
    expose([RANGE], path=document)
    hand_edit(document, allowed_ranges=ranges)

    assert start()["host"] == "127.0.0.1"


def test_a_trusted_proxy_that_is_no_cidr_range_keeps_the_studio_on_loopback(document, start, caplog) -> None:
    """An untrusted proxy would make every client behind it look like the proxy, inside the ranges (#586).

    The other entry is valid: one bad entry is enough. The CRITICAL line names the entry.
    """
    expose([RANGE], trusted_proxies=[PROXIES], path=document)
    hand_edit(document, trusted_proxies=[PROXIES, "172.16.0.0/33"])

    with caplog.at_level(logging.CRITICAL, logger="haywire_studio.app"):
        assert start()["host"] == "127.0.0.1"

    assert any("172.16.0.0/33" in line for line in critical_lines(caplog))
