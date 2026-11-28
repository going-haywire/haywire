"""The access provider: the studio installs it; core defaults to full access and no roster."""

from __future__ import annotations

from dataclasses import fields

import pytest

from haywire.core.access import (
    AccessTier,
    AgentPrincipal,
    access_provider,
    agent_principals,
    resolve_tier,
    set_access_provider,
)
from tests.access_stubs import TierStub


@pytest.fixture(autouse=True)
def _restore_provider():
    """Snapshot/restore the module global — a leaked resolver breaks later tests."""
    previous = access_provider()
    yield
    set_access_provider(previous)


def test_defaults_to_admin_when_no_resolver_installed():
    set_access_provider(None)
    assert resolve_tier("alice") is AccessTier.ADMIN
    assert resolve_tier(None) is AccessTier.ADMIN


def test_installed_resolver_is_consulted():
    set_access_provider(TierStub(lambda name: AccessTier.VIEW if name == "bob" else AccessTier.EDIT))
    assert resolve_tier("bob") is AccessTier.VIEW
    assert resolve_tier("alice") is AccessTier.EDIT


def test_installed_resolver_receives_a_none_principal_intact():
    """A session with no login yet (or an internal/background session) has
    principal=None — the installed resolver decides what that means, core
    must not substitute a default before the call reaches it.
    """
    seen: list[str | None] = []

    def _resolver(name: str | None) -> AccessTier:
        seen.append(name)
        return AccessTier.VIEW

    set_access_provider(TierStub(_resolver))
    resolve_tier(None)
    assert seen == [None]


def test_resolver_is_called_every_time_not_cached():
    calls: list[str | None] = []

    def _resolver(name):
        calls.append(name)
        return AccessTier.EDIT

    set_access_provider(TierStub(_resolver))
    resolve_tier("alice")
    resolve_tier("alice")
    assert calls == ["alice", "alice"]


def test_resolver_raising_falls_back_to_view_not_admin():
    def _boom(name):
        raise RuntimeError("roster unreadable")

    set_access_provider(TierStub(_boom))
    assert resolve_tier("alice") is AccessTier.VIEW


def test_set_none_restores_the_default():
    set_access_provider(TierStub(lambda name: AccessTier.VIEW))
    set_access_provider(None)
    assert resolve_tier("alice") is AccessTier.ADMIN


# -- agent_principals --------------------------------------------------------


class _RaisingAgents:
    def tier(self, principal):
        return AccessTier.EDIT

    def agent_principals(self):
        raise RuntimeError("roster unreadable")


def test_agent_principals_is_none_when_no_provider_installed():
    """Authentication off: no roster is in force, so there is no list to read (ADR 0027)."""
    set_access_provider(None)
    assert agent_principals() is None


def test_agent_principals_passes_none_through_from_the_provider():
    set_access_provider(TierStub(lambda name: AccessTier.ADMIN, agents=None))
    assert agent_principals() is None


def test_agent_principals_is_a_tuple_sorted_by_name():
    agents = [AgentPrincipal("zeta", AccessTier.VIEW), AgentPrincipal("alpha", AccessTier.EDIT)]
    set_access_provider(TierStub(lambda name: AccessTier.VIEW, agents=agents))
    assert agent_principals() == (
        AgentPrincipal("alpha", AccessTier.EDIT),
        AgentPrincipal("zeta", AccessTier.VIEW),
    )


def test_agent_principals_fails_closed_when_the_provider_raises():
    set_access_provider(_RaisingAgents())
    assert agent_principals() == ()


def test_agent_principal_holds_only_a_name_and_a_tier():
    assert [f.name for f in fields(AgentPrincipal)] == ["name", "tier"]
