"""Access vocabulary — the tier and level-mode enums and the access provider the studio installs.

Core owns this because ``@panel(requires=...)`` / ``@editor(requires=...)`` /
``@farmhand(requires=...)`` are core decorators. Core deliberately knows nothing
about passwords, cookies, or ASGI — that lives in ``haywire_studio.auth``.
See ADR 0027.
"""

from __future__ import annotations

from haywire.core.access.level_mode import LevelMode, required_mode
from haywire.core.access.provider import (
    AccessProvider,
    AgentPrincipal,
    access_provider,
    agent_principals,
    resolve_tier,
    set_access_provider,
)
from haywire.core.access.tier import AccessTier, coerce_requirement, required_tier

__all__ = [
    "AccessProvider",
    "AccessTier",
    "AgentPrincipal",
    "LevelMode",
    "access_provider",
    "agent_principals",
    "coerce_requirement",
    "required_tier",
    "required_mode",
    "resolve_tier",
    "set_access_provider",
]
