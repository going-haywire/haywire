"""Served-app integration: capabilities, round-trip, errors, list_changed, affinity, offload, auth."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request

import pytest

from tests.farmhand.conftest import call_tool_json

pytestmark = pytest.mark.integration


def test_tool_round_trip_structured_json(farmhand_call):
    async def scenario(session, init):
        return await session.call_tool("haybale-testing_echo", {"text": "hi"})

    result = farmhand_call(scenario)
    payload = call_tool_json(result)
    assert payload["echo"] == "hi"
    assert "summary" in payload


def test_error_contract_stable_code_no_traceback(farmhand_call):
    async def scenario(session, init):
        return await session.call_tool("haybale-testing_fail", {})

    result = farmhand_call(scenario)
    assert result.isError is True
    text = result.content[0].text
    assert "[testing_failure]" in text
    assert "tool=fail" in text
    assert "Traceback" not in text


def test_mutating_tool_runs_on_event_loop(farmhand_call):
    async def scenario(session, init):
        return await session.call_tool("haybale-testing_affinity", {})

    payload = call_tool_json(farmhand_call(scenario))
    assert payload["on_event_loop"] is True


def test_blocking_tool_does_not_stall_concurrent_request(farmhand_call):
    """While Block waits off-loop, other requests complete: Release reaches it and opens its gate.

    A stalled server would serve Release only after Block gave up, so Block reports
    ``released: false``. The 60 s give-up bounds a failing run; a passing one never waits for it.
    """

    async def scenario(session, init):
        gate = "stall-check"
        block = asyncio.create_task(
            session.call_tool("haybale-testing_block", {"seconds": 60, "gate": gate})
        )
        released = False
        while not released and not block.done():
            echo = await session.call_tool("haybale-testing_echo", {"text": "quick"})
            assert call_tool_json(echo)["echo"] == "quick"
            released = call_tool_json(await session.call_tool("haybale-testing_release", {"gate": gate}))[
                "released"
            ]
        return released, call_tool_json(await block)

    released, block_result = farmhand_call(scenario)
    assert released is True
    assert block_result["released"] is True


def _post(url: str, headers: dict) -> int:
    # POST /mcp 307-redirects to /mcp/ (Starlette Mount) BEFORE the ASGI sub-app's
    # bearer/security layer runs; the real MCP client follows that redirect
    # transparently. urllib does not re-issue POST on a 307, so probe the resolved
    # path directly — that is where auth and origin checks actually execute.
    if not url.endswith("/"):
        url = url + "/"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # bounds a failing run only
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_disallowed_origin_rejected(farmhand_server):
    status = _post(
        farmhand_server.base_url,
        {"Origin": "http://evil.example"},
    )
    assert status in (400, 403, 421)


def test_mount_writes_no_token_file(farmhand_server):
    """ADR 0028: /mcp carries no credential of its own."""
    from pathlib import Path

    workspace = Path(farmhand_server.host._workspace_root)
    assert not (workspace / ".haywire" / "farmhand_token").exists()


# ---------------------------------------------------------------------------
# Activity tracking (the presence row's "what is that agent doing?" source)
# ---------------------------------------------------------------------------


def test_a_real_call_records_its_arguments_and_result(farmhand_call):
    """End-to-end through host.py's real call_tool wrapper, not a direct tracker call."""
    import json

    from haywire.core.farmhand.activity import get_activity_tracker

    get_activity_tracker().clear()

    async def scenario(session, init):
        return await session.call_tool("haybale-testing_echo", {"text": "roundtrip"})

    farmhand_call(scenario)

    record = get_activity_tracker().recent()[0]
    assert json.loads(record.arguments) == {"text": "roundtrip"}
    assert record.result is not None
    assert json.loads(record.result)["echo"] == "roundtrip"
