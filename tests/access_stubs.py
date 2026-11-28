"""A stand-in for core's access provider, for tests that set a principal's tier.

The studio installs a roster-backed provider; a test that only needs "this
principal holds that tier" wraps a function in :class:`TierStub` instead::

    set_access_provider(TierStub(lambda name: AccessTier.VIEW))
    bot = AgentPrincipal("bot", AccessTier.VIEW)
    set_access_provider(TierStub(lambda name: AccessTier.EDIT, agents=[bot]))
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from haywire.core.access import AccessTier, AgentPrincipal


class TierStub:
    """An access provider answering tiers from ``tier`` and agents from ``agents``.

    ``agents`` defaults to ``None``, the answer of a provider with authentication off.
    """

    def __init__(
        self,
        tier: Callable[[str | None], AccessTier],
        *,
        agents: Sequence[AgentPrincipal] | None = None,
    ) -> None:
        self._tier = tier
        self._agents = agents

    def tier(self, principal: str | None) -> AccessTier:
        """The tier the wrapped function answers for ``principal``."""
        return self._tier(principal)

    def agent_principals(self) -> Sequence[AgentPrincipal] | None:
        """The agents this stub was built with."""
        return self._agents
