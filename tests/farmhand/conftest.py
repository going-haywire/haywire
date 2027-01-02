"""Farmhand integration harness: app-shaped server (FastAPI + uvicorn thread), SDK client.

Mirrors the library_system idiom (full barn libraries, ambient-DI snapshot/
restore, never create_test_injector directly). One server per session; each
test gets a fresh ClientSession in its own asyncio.run (Playwright parked-loop
trap does not apply — these are not browser tests).

The server's library system makes itself ambient and binds every library settings class to
its registry, and its tools read both while they handle a request. Those bindings are in place
only while a test that takes ``farmhand_server`` or ``farmhand_bare_server`` runs, and are put
back after it: left in place, a later test on the worker reads a bare ``NodeSkinSettings()``
from the server's registry and never sees a write to the session's (#672).
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi import FastAPI

from tests.conftest import _restore_ambient_di, _snapshot_ambient_di
from tests.wait import wait_until


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _make_server(tmp_root: Path, library_paths: list[str]):
    from haywire.core.di.config import set_global_injector, set_library_system
    from haywire.core.di.context import set_workspace_root
    from haywire.core.di.test_config import create_test_library_system
    from haywire_studio.farmhand.host import FarmhandHost
    from haywire_studio.security.document import SecurityDocument

    snap = _snapshot_ambient_di()
    # Set the ambient workspace_root BEFORE building the library system: AppState
    # on_enable (e.g. HaystackState) fires during service.initialize() and reads
    # get_workspace_root(), so it must already be set.
    set_workspace_root(str(tmp_root))
    service = create_test_library_system(
        workspace_root=str(tmp_root),
        library_paths=library_paths,
        load_libraries=True,
        enable_file_watching=False,
    )
    set_library_system(service)
    set_global_injector(service.injector)
    set_workspace_root(str(tmp_root))

    from haywire.core.signals import SignalDispatcher

    host = FarmhandHost(service, str(tmp_root), SignalDispatcher())
    port = _free_port()

    @asynccontextmanager
    async def lifespan(app):
        await host._on_startup()
        yield
        await host._on_shutdown()

    app = FastAPI(lifespan=lifespan)
    document = SecurityDocument()
    host.mount(port, document, app_target=app)

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    # Bounds a failing start only; a busy runner can take long to import and bind.
    if not (wait_until(lambda: server.started or not thread.is_alive(), timeout_s=60) and server.started):
        raise RuntimeError("Farmhand test server failed to start")

    handle = SimpleNamespace(
        base_url=f"http://127.0.0.1:{port}/mcp",
        token=None,
        service=service,
        port=port,
        host=host,
        workspace=tmp_root,
        # The server's ambient DI and settings bindings, put in place by ``_bound_to``.
        bindings=_snapshot_ambient_di(),
    )
    # The server outlives the test that started it: its bindings go until a test takes it.
    _restore_ambient_di(snap)

    def teardown():
        with _bound_to(handle):
            server.should_exit = True
            thread.join(timeout=10)

    return handle, teardown


@contextmanager
def _bound_to(handle: SimpleNamespace) -> Iterator[SimpleNamespace]:
    """Point the ambient DI context, its settings registry included, at *handle*'s server.

    What was there before is put back on exit.
    """
    outer = _snapshot_ambient_di()
    _restore_ambient_di(handle.bindings)
    try:
        yield handle
    finally:
        _restore_ambient_di(outer)


@pytest.fixture(scope="session")
def _farmhand_session_server(project_root: Path, tmp_path_factory):
    workspace = tmp_path_factory.mktemp("farmhand_ws")
    handle, teardown = _make_server(workspace, [str(project_root / "barn")])
    yield handle
    teardown()


@pytest.fixture
def farmhand_server(_farmhand_session_server):
    """The session's server, its ambient DI and settings bindings in place for this test only."""
    with _bound_to(_farmhand_session_server) as handle:
        yield handle


@pytest.fixture(scope="module")
def _farmhand_bare_module_server(project_root: Path, tmp_path_factory):
    workspace = tmp_path_factory.mktemp("farmhand_bare_ws")
    libs = tmp_path_factory.mktemp("farmhand_bare_libs")
    (libs / "haybale-studio").symlink_to(project_root / "barn" / "haybale-studio")
    handle, teardown = _make_server(workspace, [str(libs)])
    yield handle
    teardown()


@pytest.fixture
def farmhand_bare_server(_farmhand_bare_module_server):
    """Bare studio = builtin + haybale-studio only (the baseline's home; deviation note 2).

    haybale-studio is symlinked into an otherwise-empty library root so the
    scan loads it without the rest of the barn (its @library linked_libraries=[] —
    verified). No plugin libraries -> exactly the twelve haybale-studio_* tools.
    Built once per module; its bindings are in place for this test only, as
    ``farmhand_server``'s are.
    """
    with _bound_to(_farmhand_bare_module_server) as handle:
        yield handle


def call_tool_json(result) -> dict:
    """Parse a CallToolResult's structured-JSON text content."""
    assert result.content
    assert result.content[0].type == "text"
    return json.loads(result.content[0].text)


def make_caller(handle):
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    def farmhand_call(async_fn, message_handler=None):
        async def runner():
            headers = {"Authorization": f"Bearer {handle.token}"} if handle.token else {}
            async with streamablehttp_client(handle.base_url, headers=headers) as (read, write, _):
                kwargs = {"message_handler": message_handler} if message_handler else {}
                async with ClientSession(read, write, **kwargs) as session:
                    init = await session.initialize()
                    return await async_fn(session, init)

        return asyncio.run(runner())

    return farmhand_call


@pytest.fixture
def farmhand_call(farmhand_server):
    return make_caller(farmhand_server)
