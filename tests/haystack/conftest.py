"""Fixtures for the haystack's tests: the real ``HaystackState`` of a real session (CS-V3).

The haystack is the one the studio enables at startup, in a state container of the test's own
(``tests/graph_editor/real_editor.py``), so no graph leaks from one test into the next. The
file system is real (``tmp_path`` is the project folder); what stands outside the process is
the browser, which NiceGUI's ``user`` fixture plays (``studio_user``).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from typing import Any

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.access import access_provider, set_access_provider
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Studio, discard_pages, studio_session
from tests.haystack.real_haystack import Heard


@pytest.fixture(autouse=True)
def _own_ambient_di(own_ambient_di):
    """Run every test in this directory against the session library system."""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def studio(library_system, tmp_path) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled, rooted at ``tmp_path``.

    The project folder holds a ``graphs/`` folder, as a new project does.
    """
    (tmp_path / "graphs").mkdir(exist_ok=True)
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
async def studio_user() -> AsyncGenerator[User, None]:
    """NiceGUI's simulated user: the browser, and the event loop the studio's validation runs on.

    Its pages are deleted after the test, as NiceGUI deletes a page its browser left (``discard_pages``).
    """
    async with user_simulation() as u:
        yield u
        discard_pages()


@pytest.fixture
def haystack(studio: Studio) -> Iterator[Any]:
    """The session's ``HaystackState``, as the studio enabled it.

    Its settings (the last haystack's name, the untitled counter) live in the session library
    system's settings registry, which every test of the worker shares: they are put back after
    the test, or the next studio would reopen a haystack this test saved.
    """
    from haybale_haystack.settings.haystack_settings import HaystackSettings
    from haybale_haystack.states.haystack_state import HaystackState

    settings = HaystackSettings()
    kept = (settings.last_haystack_name, settings.new_counter)
    yield studio.session.context.app_data[HaystackState]
    settings.last_haystack_name, settings.new_counter = kept


@pytest.fixture
def heard(studio: Studio) -> Heard:
    """The haystack's cross-session signals, as the session receives them, in order."""
    return Heard.listening(studio.session)


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.EDIT)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


@pytest.fixture
def flow_meter_settings() -> Iterator[Any]:
    """The library's flow meter settings, put back after the test.

    They live in the session library system's settings registry, as the ``haystack`` fixture's do.
    """
    from haybale_haystack.settings.flow_meter_settings import FlowMeterSettings

    settings = FlowMeterSettings()
    kept = settings.show
    yield settings
    settings.show = kept
