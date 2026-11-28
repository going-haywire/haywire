"""The seam between core's access vocabulary and the studio's roster.

Core cannot read the roster (``~/.haywire/security.json``): that is studio
territory. But ``SessionContext.can_edit()`` has to answer *now*, from live
authority, not from something stamped onto the session at login (ADR 0027:
"the cookie carries identity; it never carries authority"), and a library that
lists agents has to see a removal or a demotion at its next read.

So the studio installs one :class:`AccessProvider` at startup and core asks it.
With no provider installed (the default, and the state of every install that
has not enabled authentication) every principal resolves to ADMIN and
:func:`agent_principals` answers ``None``, so nothing changes for existing
users.

Every question about the roster is a method of the one provider, so the studio
installs all of them together.

A module-level global, never a ContextVar (CS-S4,
``.insights/project_di_context.md``): a reload would capture a different
instance than the rest of the app.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from haywire.core.access.tier import AccessTier

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentPrincipal:
    """An agent principal as a library may see it: its name and its tier.

    Nothing else, by construction: no token, hash or workspace field exists to
    be filled in by mistake.
    """

    name: str
    tier: AccessTier


class AccessProvider(Protocol):
    """What the studio answers about the roster, read live on every call."""

    def tier(self, principal: str | None) -> AccessTier:
        """The tier ``principal`` holds now."""
        ...

    def agent_principals(self) -> Sequence[AgentPrincipal] | None:
        """The agent principals that can reach this studio, or ``None`` with authentication off."""
        ...


#: Strategy hook (CS-S3): the studio's provider, ``None`` with authentication off.
_provider: AccessProvider | None = None


def set_access_provider(provider: AccessProvider | None) -> None:
    """Install (or with ``None``, remove) the access provider.

    Called once by the studio when authentication is enabled. Passing ``None``
    restores the unauthenticated default of ADMIN-for-everybody, which is also
    what tests should do in teardown.
    """
    global _provider
    _provider = provider


def access_provider() -> AccessProvider | None:
    """The currently installed provider, or ``None``. Mainly for snapshot/restore in tests."""
    return _provider


def resolve_tier(principal: str | None) -> AccessTier:
    """The tier ``principal`` holds *right now*.

    Returns ADMIN when no provider is installed (authentication disabled).
    Returns VIEW (the least privilege, not the most) when the installed
    provider raises: a roster that cannot be read must not hand out admin.
    """
    provider = _provider
    if provider is None:
        return AccessTier.ADMIN
    try:
        return provider.tier(principal)
    except Exception:
        # Fails closed: VIEW is the least a principal can hold.
        logger.warning("Access provider raised for principal %r; denying to VIEW", principal, exc_info=True)
        return AccessTier.VIEW


def agent_principals() -> tuple[AgentPrincipal, ...] | None:
    """The agent principals that can reach this studio *right now*, sorted by name.

    Names and tiers only, never a token or a hash. Read live, so a removed or
    demoted principal shows at the next call.

    Returns ``None`` when authentication is off: no roster is in force, every
    principal holds ADMIN (ADR 0027), and a caller treats every agent as
    allowed. Returns ``()`` when the installed provider raises, failing closed:
    no agent is shown and none passes a check.

    Example::

        agents = agent_principals()
        # Authentication off: every agent is allowed.
        if agents is None:
            allowed = True
        # On: the profile's principal must exist and its tier must not outrank the user's.
        else:
            found = next((a for a in agents if a.name == profile.principal), None)
            allowed = found is not None and ctx.can_access(found.tier)
    """
    provider = _provider
    if provider is None:
        return None
    try:
        agents = provider.agent_principals()
    except Exception:
        # Fails closed: no agent shown, none passes a check.
        logger.warning("Access provider raised listing agent principals; answering none", exc_info=True)
        return ()
    if agents is None:
        return None
    return tuple(sorted(agents, key=lambda agent: agent.name))
