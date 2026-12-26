"""Fixtures for the shell tests: the studio's real shell for a real session, and editors of the test's own.

``studio``, ``studio_user`` and ``open_shell`` are the studio folder's own
(``tests/studio/conftest.py``), and ``editor_library`` the slot folder's (``tests/ui/slots/conftest.py``),
imported here as ``tests/ui/editors/conftest.py`` imports them. ``shell_page`` opens the shell as
``open_shell`` does and also cleans up the shell of a page the shell reloads (``on_shell.py``).
``principal`` signs a principal in at a tier, and ``other_peer`` is a peer of the studio's
dispatcher that is no browser session, as the Farmhand host is.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

import pytest

from haywire.core.access import access_provider, set_access_provider
from haywire.core.access.tier import AccessTier
from tests.access_stubs import TierStub
from tests.studio.conftest import open_shell, studio, studio_user  # noqa: F401
from tests.ui.shell.on_shell import draw_shell
from tests.ui.slots.conftest import anyio_backend, editor_library  # noqa: F401


@pytest.fixture
async def shell_page(studio_user: Any, studio: Any) -> AsyncIterator[Callable[[], Awaitable[Any]]]:  # noqa: F811
    """Open the studio's shell for the session on a page; every shell the page drew is cleaned up after.

    A call, not a value: a test sets up what the shell should find on its first draw, then opens it.
    """
    shells: list[Any] = []

    async def open_() -> Any:
        return await draw_shell(studio_user, studio, shells)

    yield open_
    for shell in shells:
        shell.cleanup()


@pytest.fixture
def principal(studio: Any) -> Iterator[Callable[[AccessTier], None]]:  # noqa: F811
    """Sign ``alice`` in at a tier, as the page handler does from her cookie: ``principal(tier)``.

    Called again, it changes her tier, as an admin's edit of the roster does. Anyone else holds
    another tier, so a tier read for the wrong principal shows. The access provider is put back
    after the test.
    """
    previous = access_provider()

    def sign_in(held: AccessTier) -> None:
        others = AccessTier.EDIT if held is not AccessTier.EDIT else AccessTier.VIEW
        set_access_provider(TierStub(lambda name: held if name == "alice" else others))
        studio.session.context.principal = "alice"

    yield sign_in
    set_access_provider(previous)


@pytest.fixture
def other_peer(studio: Any) -> Iterator[Any]:  # noqa: F811
    """A peer of the studio's dispatcher that is no browser session, as the Farmhand host; gone after."""
    from haywire.core.signals import SignalPeer

    peer = SignalPeer(studio.dispatcher)
    yield peer
    peer.cleanup()
