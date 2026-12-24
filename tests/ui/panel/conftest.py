"""Fixtures of the settings-form tests: a page under NiceGUI's user simulation, and a real session's context.

``user`` opens the page a form is drawn on (``on_form.draw_form``); its pages are deleted after the
test, as NiceGUI deletes a page its browser left, so a form's rows let go of the bag or registry
they subscribed to (``real_editor.discard_pages``).

``ctx`` is the context of a real session of the studio (``real_editor.studio_session``): a row's
menu publishes on the session and resolves a component's source through the app. A form needs the
libraries' load anyway, for the widgets it draws, so the session costs a few milliseconds more.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Iterator
from typing import Any

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.session.context import SessionContext
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Studio, discard_pages, studio_session
from tests.ui.panel.on_panels import PanelLibrary, drop_panel_libraries, write_panel_library
from tests.ui.panel.render_ctx import make_render_ctx


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A simulated user, who opens the page a form is drawn on; the pages go with the test."""
    async with user_simulation() as u:
        yield u
        discard_pages()


@pytest.fixture
def studio(own_ambient_di: Any, library_system: Any, tmp_path: Any) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled, rooted at ``tmp_path``."""
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
def ctx(studio: Studio) -> SessionContext:
    """The context of the studio's session, as a panel of its Properties editor receives it."""
    return studio.session.context


@pytest.fixture
def tier() -> Iterator[Callable[[AccessTier], None]]:
    """Set the tier every principal holds for the rest of the test: ``tier(AccessTier.VIEW)``.

    The studio reads a principal's tier from its roster, a file under ``~/.haywire``; the stub
    answers in its place. The provider before the test is restored after it.
    """
    previous = access_provider()
    yield lambda held: set_access_provider(TierStub(lambda _name: held))
    set_access_provider(previous)


@pytest.fixture
def panel_library(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., PanelLibrary]]:
    """Write a library's panel modules under ``tmp_path`` and scan them: ``panel_library({stem: source})``.

    See ``on_panels.write_panel_library``; the modules are forgotten after the test.
    """
    yield lambda modules, registry=None: write_panel_library(tmp_path, monkeypatch, modules, registry)
    drop_panel_libraries()


@pytest.fixture
def render_ctx() -> SessionContext:
    """``make_render_ctx()`` as a fixture, for tests that render inline.

    See ``render_ctx.py`` for why the factory exists separately.
    """
    return make_render_ctx()
