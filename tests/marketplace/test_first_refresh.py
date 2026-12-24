"""The first marketplace refresh runs in the background after startup (#596).

When the global marketplace file subscribes to something and the project has no cached
feeds, enabling ``MarketplaceState`` starts a refresh and returns without waiting for it.
The library list fills when it finishes, and a source it could not fetch is shown as a
manual refresh shows one: the list's "sources unavailable" banner. The feeds are served on
loopback, and the marketplace file is the test's own.
"""

from __future__ import annotations

import asyncio
import threading
import weakref
from collections.abc import AsyncGenerator, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import core, ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from haybale_marketplace.editors.library_browser_editor import LibraryBrowserEditor
from haybale_marketplace.states.marketplace_state import MarketplaceState
from haywire.api.workbench import LibraryCatalogChanged, SessionContext
from haywire.core.signals import SignalDispatcher
from haywire.core.signals.peer import SignalPeer
from tests.wait import wait_until

pytestmark = pytest.mark.unit

#: The library the served stall offers.
STALL_BODY = b'[[haybales]]\nname = "haybale-alpha"\nversion = "1.0.0"\n'

#: The name ``MarketplaceState`` gives the first refresh's thread.
THREAD_NAME = "marketplace-first-refresh"


class _Feeds:
    """Loopback feeds: the stall at ``/stall.toml``, held until ``release`` is set; any other path 404s."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.requests: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                outer.requests.append(self.path)  # recorded before answering
                if self.path != "/stall.toml":
                    self.send_error(404)
                    return
                outer.release.wait(30)
                self.send_response(200)
                self.send_header("Content-Length", str(len(STALL_BODY)))
                self.end_headers()
                self.wfile.write(STALL_BODY)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(
            target=lambda: self.httpd.serve_forever(poll_interval=0.01), daemon=True
        )
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(10)


@dataclass
class _Env:
    feeds: _Feeds
    global_file: Path
    workspace: Path

    def subscribe(self, *paths: str) -> list[str]:
        """Subscribe the global marketplace file to the feeds at *paths*; return their URLs."""
        urls = [self.feeds.base + path for path in paths]
        self.global_file.write_text("".join(f'[[stalls]]\nurl = "{url}"\n\n' for url in urls))
        return urls


def _first_refresh_running() -> bool:
    return any(t.name == THREAD_NAME and t.is_alive() for t in threading.enumerate())


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Env]:
    """A home, a global marketplace file and a project of the test's own, and loopback feeds."""
    import haybale_marketplace.config as mp_cfg
    from haywire.core.di import context as di_context

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))  # the HTTP cache, ~/.haywire/cache
    global_dir = tmp_path / "global"
    global_dir.mkdir()
    monkeypatch.setattr(mp_cfg, "GLOBAL_MARKETPLACE_DIR", global_dir)
    workspace = tmp_path / "project"
    (workspace / ".haywire").mkdir(parents=True)
    monkeypatch.setattr(di_context, "get_workspace_root", lambda: workspace)

    feeds = _Feeds()
    yield _Env(feeds=feeds, global_file=global_dir / "marketplace.toml", workspace=workspace)
    feeds.release.set()
    # The refresh reads the HTTP cache under HOME: it ends before monkeypatch puts HOME back.
    assert wait_until(lambda: not _first_refresh_running())
    feeds.close()


def test_on_enable_returns_before_a_slow_feed_answers(env: _Env) -> None:
    """The feed holds its answer until the test releases it, after ``on_enable`` returned."""
    env.subscribe("/stall.toml")
    state = MarketplaceState()

    state.on_enable()

    assert state.last_report is None
    assert state.get_project_haybales() == []
    env.feeds.release.set()
    assert wait_until(lambda: state.last_report is not None)  # and the refresh did go on to finish
    state.on_disable()


def test_an_open_list_is_told_once_the_first_refresh_has_filled_the_catalog(
    env: _Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``LibraryCatalogChanged`` reaches every session, and the catalog it finds is already written."""
    env.subscribe("/stall.toml")
    env.feeds.release.set()
    state = MarketplaceState()
    dispatcher = SignalDispatcher()
    state._dispatcher = weakref.ref(dispatcher)  # what LibraryStateContainer.bind_dispatcher stamps
    peer = SignalPeer(dispatcher)
    told: list[list[str]] = []
    peer.subscribe(
        LibraryCatalogChanged,
        lambda _signal: told.append([row.name for row in state.get_project_haybales()]),
    )
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    monkeypatch.setattr(core, "loop", loop)  # the studio's event loop, which signals are delivered on
    try:
        state.on_enable()
        assert wait_until(lambda: told)
        report = state.last_report
    finally:
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(10)
        loop.close()
        peer.cleanup()
        state.on_disable()

    assert told == [["haybale-alpha"]]
    assert report is not None
    assert (report.sources_fetched, report.unavailable_urls) == (1, [])


def test_the_first_refresh_does_not_write_after_on_disable(env: _Env) -> None:
    """The feed answers only after the state was disabled: the project file stays as it was."""
    env.subscribe("/stall.toml")
    state = MarketplaceState()
    state.on_enable()
    assert wait_until(lambda: env.feeds.requests == ["/stall.toml"])

    state.on_disable()
    env.feeds.release.set()

    assert wait_until(lambda: not _first_refresh_running())
    assert not (env.workspace / ".haywire" / "marketplace.toml").exists()
    assert state.last_report is None


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.mark.anyio
async def test_a_feed_the_first_refresh_cannot_fetch_is_shown_as_unavailable(user: User, env: _Env) -> None:
    """As after a manual refresh, the list's banner names the source, and the other feed's library lands."""
    from tests.ui.user_wait import eventually

    _reachable, gone = env.subscribe("/stall.toml", "/gone.toml")
    env.feeds.release.set()
    state = MarketplaceState()
    state.on_enable()
    await eventually(lambda: state.last_report is not None, timeout_s=10)
    report = state.last_report
    assert report is not None
    assert report.unavailable_urls == [gone]
    assert [row.name for row in state.get_project_haybales()] == ["haybale-alpha"]

    editor = LibraryBrowserEditor(cast(Any, SimpleNamespace(label=None)))  # drawn outside a shell
    context = SimpleNamespace(
        app_data={MarketplaceState: state},
        session=None,
        active_library=None,
        can_admin=lambda: True,  # authentication off: every principal is admin
    )
    holder: dict[str, ui.column] = {}

    @ui.page("/")
    def page() -> None:
        holder["container"] = ui.column()
        editor.draw(cast(SessionContext, context), holder["container"])

    await user.open("/")
    container = holder["container"]
    banner = next(
        el
        for el in container.descendants()
        if isinstance(el, ui.row)
        and any(isinstance(i, ui.icon) and i.props.get("name") == "warning" for i in el.descendants())
    )
    details = next(el for el in banner.descendants() if isinstance(el, ui.button))
    UserInteraction(user, {details}, None).trigger("click")

    await user.should_see(gone)
    state.on_disable()
