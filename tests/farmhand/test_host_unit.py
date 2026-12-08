"""Host mechanics that need no transport: capability advertisement, tool table, error format."""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.signals import (
    AgentConnected,
    RosterChanged,
    SignalDispatcher,
    SignalPeer,
)
from haywire_studio.farmhand.host import FarmhandHost, _FarmhandServer
from haywire_studio.security.document import SecurityDocument

pytestmark = pytest.mark.unit


# resources/prompts capabilities appear once their handlers are registered
# (resources: Task 14). The NotificationOptions carry the listChanged flags
# so those capabilities advertise True as soon as the handler is added.


# ----------------------------------------------------------------------
# Roster freshness — signal-driven, replacing the old per-request stat-poll
# ----------------------------------------------------------------------


def _peer_host(dispatcher):
    """A FarmhandHost with only its peer half initialised.

    ``__new__`` skips the MCP/registry construction these tests do not need.
    """
    from haywire.core.signals import SignalPeer

    host = FarmhandHost.__new__(FarmhandHost)
    SignalPeer.__init__(host, dispatcher)
    host._loop = None
    host._known_principals = set()
    host.subscribe(RosterChanged, host._on_roster_changed)
    return host


# ----------------------------------------------------------------------
# Agent presence
# ----------------------------------------------------------------------


def test_announce_principal_publishes_per_distinct_principal(monkeypatch):
    dispatcher = SignalDispatcher()
    host = _peer_host(dispatcher)
    observer = SignalPeer(dispatcher)

    seen: list[AgentConnected] = []
    observer.subscribe(AgentConnected, seen.append)

    for name in ("scout", "harvester", "scout"):
        monkeypatch.setattr(host, "_caller_principal", lambda n=name: n)
        host._announce_principal()

    assert [s.principal for s in seen] == ["scout", "harvester"]


class _FakeAppTarget:
    """Records what mount() wires up, without needing a real FastAPI/NiceGUI app."""

    def __init__(self):
        self.mounted: dict[str, object] = {}

    def mount(self, path: str, app) -> None:
        self.mounted[path] = app


def _bare_host(tmp_path) -> FarmhandHost:
    host = FarmhandHost.__new__(FarmhandHost)
    host._workspace_root = str(tmp_path)
    host._server = _FarmhandServer("farmhand")
    return host


def test_mount_installs_no_bearer_middleware(tmp_path):
    """ADR 0028: the root AuthGateMiddleware is the only credential check; mount()
    wires the bare ASGI app straight in, with nothing wrapping it.
    """
    host = _bare_host(tmp_path)
    target = _FakeAppTarget()
    document = SecurityDocument()
    host.mount(8124, document, app_target=target)
    mounted = target.mounted["/mcp"]
    assert mounted.__class__.__name__ != "BearerTokenMiddleware"
    assert not hasattr(mounted, "token")
    # No token file generated at all — nothing written under .haywire/.
    assert not (tmp_path / ".haywire" / "farmhand_token").exists()


def test_mount_disables_dns_rebinding_protection_when_loopback_unrestricted(tmp_path):
    host = _bare_host(tmp_path)
    target = _FakeAppTarget()
    document = SecurityDocument()
    document.farmhand.restrict_to_loopback = False
    host.mount(8124, document, app_target=target)
    assert cast(Any, host._session_manager).security_settings.enable_dns_rebinding_protection is False


def test_mount_keeps_dns_rebinding_protection_by_default(tmp_path):
    host = _bare_host(tmp_path)
    target = _FakeAppTarget()
    document = SecurityDocument()
    document.farmhand.restrict_to_loopback = True
    document.network.public_hostname = ""
    host.mount(8124, document, app_target=target)
    security = cast(Any, host._session_manager).security_settings
    assert security.enable_dns_rebinding_protection is True
    assert "127.0.0.1:8124" in security.allowed_hosts
    # Regression guard: empty public_hostname (default) must produce
    # byte-identical allowed_hosts/allowed_origins to the shipped behavior —
    # no extra entries leak in.
    assert security.allowed_hosts == ["127.0.0.1:8124", "localhost:8124", "127.0.0.1", "localhost"]
    assert security.allowed_origins == ["http://127.0.0.1:8124", "http://localhost:8124"]


def test_mount_extends_allowed_hosts_and_origins_with_public_hostname(tmp_path):
    host = _bare_host(tmp_path)
    target = _FakeAppTarget()
    document = SecurityDocument()
    document.farmhand.restrict_to_loopback = True
    document.network.public_hostname = "haywire.example.com"
    host.mount(8124, document, app_target=target)
    security = cast(Any, host._session_manager).security_settings
    # Existing loopback entries are untouched.
    assert security.allowed_hosts[:4] == ["127.0.0.1:8124", "localhost:8124", "127.0.0.1", "localhost"]
    # Bare hostname (no port given) gets both bare and port-qualified forms,
    # matching the dual-form convention used for the loopback entries.
    assert "haywire.example.com" in security.allowed_hosts
    assert "haywire.example.com:8124" in security.allowed_hosts
    # Both schemes allowed since this module can't know which the proxy terminates as.
    assert "http://haywire.example.com" in security.allowed_origins
    assert "https://haywire.example.com" in security.allowed_origins


def test_mount_public_hostname_ignored_when_loopback_unrestricted(tmp_path):
    host = _bare_host(tmp_path)
    target = _FakeAppTarget()
    document = SecurityDocument()
    document.farmhand.restrict_to_loopback = False
    document.network.public_hostname = "haywire.example.com"
    host.mount(8124, document, app_target=target)
    security = cast(Any, host._session_manager).security_settings
    assert security.enable_dns_rebinding_protection is False
    # public_hostname has no effect on this branch — DNS-rebinding protection
    # is off entirely, so there's nothing to extend.
    assert security.allowed_hosts == []
    assert security.allowed_origins == []
