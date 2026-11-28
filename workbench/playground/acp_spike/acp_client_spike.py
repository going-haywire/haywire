"""Throwaway spike: drive one ACP agent from Python and hand it the Farmhand bridge.

Settles three questions for workbench/plans/2026-11-28-haybale-agents-research.md:

1. Does the ``agent-client-protocol`` python-sdk (1.1.0) drive a real ACP agent
   subprocess over stdio, end to end (initialize, session/new, session/prompt,
   streamed session/update)?
2. Does the agent accept the Farmhand bridge as a stdio MCP server passed in
   ``session/new`` and see its tools?
3. What do ``session/request_permission`` requests look like when the agent wants
   to write a file?

Not library code. Run from the repository root::

    uv run --no-project --with agent-client-protocol==1.1.0 \
        python workbench/playground/acp_spike/acp_client_spike.py [agent-cmd ...]

The agent command defaults to ``opencode acp``.
"""

# ruff: noqa: T201  (a throwaway spike reports on stdout)

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from acp import PROTOCOL_VERSION, Client, spawn_agent_process
from acp.schema import (
    AllowedOutcome,
    ClientCapabilities,
    DeniedOutcome,
    FileSystemCapabilities,
    Implementation,
    McpServerStdio,
    PermissionOption,
    RequestPermissionResponse,
    TextContentBlock,
)

REPO = Path(__file__).resolve().parents[3]
LOG: list[dict[str, Any]] = []


class SpikeClient(Client):
    """Logs every update, answers permissions by policy, serves fs reads and writes."""

    def __init__(self, allow: bool) -> None:
        self.allow = allow
        self.text: list[str] = []

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        kind = getattr(update, "session_update", type(update).__name__)
        row: dict[str, Any] = {"update": kind}
        if kind == "agent_message_chunk":
            self.text.append(getattr(update.content, "text", ""))
            return
        for field in ("title", "kind", "status", "raw_input"):
            if getattr(update, field, None) is not None:
                row[field] = str(getattr(update, field))
        LOG.append(row)

    async def request_permission(
        self, session_id: str, tool_call: Any, options: list[PermissionOption], **kwargs: Any
    ) -> RequestPermissionResponse:
        LOG.append(
            {
                "request_permission": tool_call.title,
                "kind": str(tool_call.kind),
                "options": [(o.option_id, str(o.kind)) for o in options],
            }
        )
        wanted = "allow_once" if self.allow else "reject_once"
        for option in options:
            if str(option.kind).endswith(wanted):
                return RequestPermissionResponse(outcome=AllowedOutcome(option_id=option.option_id))
        return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))

    async def read_text_file(self, session_id: str, path: str, **kwargs: Any) -> Any:
        LOG.append({"fs/read_text_file": path})
        from acp.schema import ReadTextFileResponse

        return ReadTextFileResponse(content=Path(path).read_text())

    async def write_text_file(self, session_id: str, path: str, content: str, **kwargs: Any) -> Any:
        LOG.append({"fs/write_text_file": path, "bytes": len(content)})
        Path(path).write_text(content)
        return None


async def turn(conn: Any, client: SpikeClient, session_id: str, prompt: str) -> str:
    client.text.clear()
    response = await conn.prompt(session_id=session_id, prompt=[TextContentBlock(type="text", text=prompt)])
    LOG.append({"stop_reason": str(response.stop_reason)})
    return "".join(client.text)


async def main(agent_cmd: list[str]) -> None:
    uv = shutil.which("uv")
    assert uv, "uv must be on PATH"
    bridge = McpServerStdio(
        name="farmhand",
        command=uv,
        args=["--directory", str(REPO), "run", "--frozen", "--quiet", "haywire", "farmhand", "bridge"],
        env=[],
    )
    workdir = Path(tempfile.mkdtemp(prefix="acp-spike-"))
    client = SpikeClient(allow=True)
    spawn = spawn_agent_process(client, agent_cmd[0], *agent_cmd[1:], cwd=workdir, env=dict(os.environ))
    async with spawn as (conn, _proc):
        init = await conn.initialize(
            protocol_version=PROTOCOL_VERSION,
            client_capabilities=ClientCapabilities(
                fs=FileSystemCapabilities(read_text_file=True, write_text_file=True)
            ),
            client_info=Implementation(name="haywire-acp-spike", version="0"),
        )
        print("agent:", init.agent_info, "protocol:", init.protocol_version)
        print("agent capabilities:", init.agent_capabilities.model_dump(exclude_none=True))
        session = await conn.new_session(cwd=str(workdir), mcp_servers=[bridge])
        print("session:", session.session_id)
        answer = await turn(
            conn,
            client,
            session.session_id,
            "List only the names of the tools you have from the MCP server named 'farmhand'. "
            "Then call its status tool and say in one sentence whether a studio is connected. "
            "Do not print paths.",
        )
        print("\n--- answer 1 ---\n", answer)
        answer = await turn(
            conn,
            client,
            session.session_id,
            "Create a file hello.txt in the current directory containing the single word: hay",
        )
        print("\n--- answer 2 ---\n", answer)
    print("\n--- log ---")
    for row in LOG:
        print(json.dumps(row))
    print(
        "hello.txt:", (workdir / "hello.txt").read_text() if (workdir / "hello.txt").exists() else "absent"
    )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["opencode", "acp"]))
