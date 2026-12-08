"""The upload route: the tier check, the file's name, refusals, a lost connection."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from haybale_models.upload_route import NAME_HEADER, mount_upload_route
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.farmhand.activity import get_activity_tracker
from haywire.core.volumes import VolumeStore
from tests.access_stubs import TierStub
from tests.models.test_download import DATA, SHA, Env, spec


@pytest.fixture
def env(models_env: VolumeStore, tmp_path: Path) -> Iterator[Env]:
    (tmp_path / "models").mkdir(exist_ok=True)
    e = Env(tmp_path)
    get_activity_tracker().clear()
    yield e
    e.queue.stop()
    get_activity_tracker().clear()


@pytest.fixture(autouse=True)
def _everyone_is_admin() -> Iterator[None]:
    """Start from no resolver, whatever an earlier test in this process installed."""
    previous = access_provider()
    set_access_provider(None)
    yield
    set_access_provider(previous)


@pytest.fixture
def app() -> FastAPI:
    return FastAPI()


def failed(env: Env, server, *, sha: str | None = SHA, size: int | None = None) -> str:
    job = env.run(spec(server.status("/gone", 404), sha=sha, size=size))
    assert job.state == "failed"
    return job.id


def post(app: FastAPI, url: str, body: bytes, name: str = "w.pth", **headers: str):
    return TestClient(app).post(url, content=body, headers={NAME_HEADER: quote(name), **headers})


def upload_job(env: Env):
    return next(j for j in reversed(env.queue.jobs()) if j.via_browser)


def test_post_stores_the_file(env, http_server, app):
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    response = post(app, route.url, DATA)
    assert response.status_code == 200, response.text
    assert env.index.by_sha256(SHA) == env.tmp / "models" / "downloads" / "127.0.0.1" / "w.pth"


def test_percent_encoded_name_is_decoded_and_safe(env, http_server, app):
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    response = post(app, route.url, DATA, name="../../mère #1.pth")
    assert response.status_code == 200, response.text
    assert env.index.by_sha256(SHA) == env.tmp / "models" / "downloads" / "127.0.0.1" / "mère #1.pth"


def test_demoted_principal_gets_403_and_writes_nothing(env, http_server, app):
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    set_access_provider(TierStub(lambda _name: AccessTier.VIEW))
    response = post(app, route.url, DATA)
    assert response.status_code == 403
    assert not list((env.tmp / "models").rglob("w.pth*"))
    assert not [j for j in env.queue.jobs() if j.via_browser]


def test_running_upload_gets_409(env, http_server, app):
    old = failed(env, http_server)
    route = mount_upload_route(env.queue, old, "tester", app=app)
    receiver = env.queue.begin_receive(old, "w.pth", "tester")
    response = post(app, route.url, DATA)
    assert response.status_code == 409
    assert "running" in response.json()["error"]
    receiver.abort()


def test_content_length_mismatch_is_refused_before_reading(env, http_server, app):
    route = mount_upload_route(env.queue, failed(env, http_server, size=len(DATA)), "tester", app=app)
    response = post(app, route.url, b"short")
    assert response.status_code == 422
    job = upload_job(env)
    assert job.state == "failed"
    assert f"got 5 bytes, expected {len(DATA)}" in (job.error or "")
    assert job.done_bytes == 0
    assert not list((env.tmp / "models").rglob("*.part"))


def _call(app: FastAPI, url: str, messages: list[dict]) -> list[dict]:
    """Run the route with the given ASGI receive messages; returns what it sent."""
    sent: list[dict] = []
    queue = list(messages)

    async def receive() -> dict:
        return queue.pop(0)

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(dict(message))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": url,
        "raw_path": url.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(NAME_HEADER.lower().encode(), b"w.pth")],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 80),
        "app": app,
    }
    asyncio.run(app(scope, receive, send))
    return sent


def test_client_disconnect_aborts(env, http_server, app):
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    _call(
        app,
        route.url,
        [
            {"type": "http.request", "body": DATA[:10], "more_body": True},
            {"type": "http.disconnect"},
        ],
    )
    assert upload_job(env).state == "cancelled"
    assert not list((env.tmp / "models").rglob("*.part"))


def test_token_is_not_guessable_and_per_mount(env, http_server, app):
    job = failed(env, http_server)
    a = mount_upload_route(env.queue, job, "tester", app=app)
    b = mount_upload_route(env.queue, job, "tester", app=app)
    assert a.url != b.url
    assert a.url.startswith("/_haybale_models/upload/")
    assert len(a.url.rsplit("/", 1)[-1]) >= 32


def test_a_wrong_file_stays_out_of_the_ledger(env, http_server, app, error_ledger):
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    assert post(app, route.url, b"not the model").status_code == 422
    assert error_ledger.current_seq == 0


def test_a_bug_while_reading_reaches_the_ledger(env, http_server, app, error_ledger, monkeypatch):
    def broken(self: Any, chunk: bytes) -> None:
        raise ValueError("unexpected")

    monkeypatch.setattr("haybale_models.receive.UploadReceiver.write", broken)
    route = mount_upload_route(env.queue, failed(env, http_server), "tester", app=app)
    post(app, route.url, DATA)
    assert error_ledger.current_seq == 1
    assert upload_job(env).state == "failed"


def test_a_bug_in_on_begin_reaches_the_ledger(env, http_server, app, error_ledger):
    def boom(_job_id: str) -> None:
        raise RuntimeError("listener is broken")

    route = mount_upload_route(env.queue, failed(env, http_server), "tester", on_begin=boom, app=app)
    post(app, route.url, DATA)
    assert error_ledger.current_seq == 1
