"""Live document reads behind core's access provider (ADR 0027, ADR 0028).

The cookie carries identity; it never carries authority. So every
``ctx.can_edit()``, every gate check and every ``agent_principals()`` call asks
the roster *now*, never a tier stamped at login. That is what makes "remove a principal" an
actual revocation instead of a request — but it would be wasteful to re-parse
JSON on every call, so reads are cached against the file's mtime.

An ``os.stat`` per call is free; revocation still lands immediately because
saving the roster changes the mtime.
"""

from __future__ import annotations

import logging
from pathlib import Path

from haywire.core.access import AccessTier, AgentPrincipal, set_access_provider
from haywire_studio.security.document import load_document, security_path
from haywire_studio.security.errors import SecurityError
from haywire_studio.security.roster import Principal, Roster

logger = logging.getLogger(__name__)


class RosterCache:
    """Reads the roster, re-parsing only when the file's mtime/size changes.

    A read error keeps the last good roster (and logs) rather than degrading to
    an empty one: an empty roster means "authentication disabled", so treating a
    transient disk error as empty would open the door.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or security_path()
        self._stamp: tuple[float, int] | None = None
        self._roster: Roster = Roster()

    @property
    def path(self) -> Path:
        return self._path

    def roster(self) -> Roster:
        stamp = self._current_stamp()
        if stamp != self._stamp:
            try:
                self._roster = load_document(self._path).auth
                self._stamp = stamp
            except SecurityError:
                logger.warning(
                    "Security document at %s could not be read; keeping the last good roster",
                    self._path,
                )
        return self._roster

    def invalidate(self) -> None:
        """Force a re-parse on the next :meth:`roster` call.

        Used after this process itself writes the roster, so a write and a read
        inside the same mtime granularity cannot serve stale data.
        """
        self._stamp = None

    def _current_stamp(self) -> tuple[float, int] | None:
        """Get the current stats of the file.

        Returns:
            tuple with time of modification and size in bytes
        """
        try:
            info = self._path.stat()
        except OSError:
            return None
        return (info.st_mtime, info.st_size)


def workspace_allows(agent: Principal, workspace_root: str) -> bool:
    """Whether ``agent`` may authenticate in the studio serving ``workspace_root``.

    An agent with no ``workspace`` works anywhere; a scoped one only in its own
    workspace. ``workspace_root`` is the resolved path of this studio's
    workspace, or ``""`` when it has none, which admits only unscoped agents.
    """
    if not agent.workspace or not workspace_root:
        return not agent.workspace
    return str(Path(agent.workspace).resolve()) == workspace_root


class RosterAccessProvider:
    """Core's :class:`~haywire.core.access.AccessProvider`, answered from a :class:`RosterCache`.

    When the roster is disabled every principal resolves to ADMIN and the agent
    list is ``None``, which is what keeps an auth-off install behaving exactly
    as it did before. When enabled, an unknown principal resolves to VIEW, so a
    stale cookie degrades to the least privilege instead of erroring inside a
    render, and the agent list holds the agents that can authenticate here.

    Example::

        provider = RosterAccessProvider(RosterCache(path), workspace_root="/work/show")
        provider.tier("alice")       # AccessTier.EDIT, read from the roster now
        provider.agent_principals()  # [AgentPrincipal("builder", AccessTier.EDIT)]
    """

    def __init__(self, cache: RosterCache, *, workspace_root: str = "") -> None:
        self._cache = cache
        self._workspace_root = str(Path(workspace_root).resolve()) if workspace_root else ""

    def tier(self, principal: str | None) -> AccessTier:
        """The tier ``principal`` holds in the roster now."""
        roster = self._cache.roster()
        if not roster.enabled:
            return AccessTier.ADMIN
        if principal is None:
            return AccessTier.VIEW
        entry = roster.find(principal)
        return entry.tier if entry is not None else AccessTier.VIEW

    def agent_principals(self) -> list[AgentPrincipal] | None:
        """The roster's agents that may authenticate in this workspace, or ``None`` with auth off."""
        roster = self._cache.roster()
        if not roster.enabled:
            return None
        return [
            AgentPrincipal(name=p.name, tier=p.tier)
            for p in roster.principals
            if p.is_agent and workspace_allows(p, self._workspace_root)
        ]


def install_access_provider(cache: RosterCache, *, workspace_root: str = "") -> None:
    """Point core's ``resolve_tier`` and ``agent_principals`` at ``cache``.

    ``workspace_root`` is this studio's workspace: an agent scoped to another
    one cannot authenticate here, so it is left out of ``agent_principals()``.
    """
    set_access_provider(RosterAccessProvider(cache, workspace_root=workspace_root))
