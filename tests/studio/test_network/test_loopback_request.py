"""is_loopback_request: whether a page request came from a browser on this machine."""

from __future__ import annotations

import pytest

from haywire_studio.network.ip_filter import is_loopback_request

pytestmark = pytest.mark.unit


def _scope(host: str | None, headers: list[tuple[bytes, bytes]] | None = None) -> dict:
    scope: dict = {"type": "http", "headers": headers or []}
    if host is not None:
        scope["client"] = (host, 50000)
    return scope


@pytest.mark.parametrize("host", ["127.0.0.1", "127.5.5.5", "::1", "::ffff:127.0.0.1"])
def test_a_loopback_client_is_local(host):
    assert is_loopback_request(_scope(host)) is True


@pytest.mark.parametrize("host", ["192.168.1.20", "10.0.0.1", "fe80::1", "::ffff:192.168.1.20"])
def test_another_client_is_remote(host):
    assert is_loopback_request(_scope(host)) is False


@pytest.mark.parametrize("host", [None, "not-an-address", "testclient"])
def test_a_missing_or_unreadable_client_is_remote(host):
    assert is_loopback_request(_scope(host)) is False


@pytest.mark.parametrize(
    "header",
    [
        (b"x-forwarded-for", b"127.0.0.1"),
        (b"x-forwarded-for", b"203.0.113.7"),
        (b"forwarded", b"for=203.0.113.7"),
        (b"x-real-ip", b"203.0.113.7"),
        (b"x-forwarded-host", b"studio.example"),
    ],
)
def test_any_sign_of_a_proxy_makes_a_loopback_client_remote(header):
    assert is_loopback_request(_scope("127.0.0.1", [header])) is False


def test_other_headers_keep_a_loopback_client_local():
    headers = [
        (b"host", b"127.0.0.1:8124"),
        (b"cookie", b"haywire=x"),
        (b"origin", b"http://127.0.0.1:8124"),
    ]
    assert is_loopback_request(_scope("127.0.0.1", headers)) is True
