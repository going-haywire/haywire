"""Spike for issue #379: build a scene in a running studio through its Farmhand MCP endpoint.

Creates a graph, adds a Begin Play Event and a Print node, wires them, arranges and saves
it, then prints the graph's binding id and how long each step took. Runs against a studio
with authentication off (a scratch HOME), so no token is sent.

    uv run python workbench/playground/ui-by-script/build_scene.py http://127.0.0.1:8179 [--save hello.haywire]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def build(url: str, save_as: str) -> None:
    """Run the scene's steps and print each one's result and time."""
    async with streamablehttp_client(f"{url}/mcp") as (read, write, _), ClientSession(read, write) as s:
        await s.initialize()

        async def call(tool: str, **arguments: object) -> dict:
            began = time.monotonic()
            result = await s.call_tool(tool, arguments)
            text = result.content[0].text if result.content else "{}"
            print(f"  {tool} {time.monotonic() - began:.2f} s{'  ERROR' if result.isError else ''}")
            if result.isError:
                print(text)
                sys.exit(1)
            return json.loads(text)

        began = time.monotonic()
        graph = await call("haybale-haystack_create_graph")
        binding = graph.get("binding_id") or graph.get("id")
        begin = await call(
            "haybale-graph-editor_add_node",
            binding_id=binding,
            registry_key="haybale-core:node:BeginPlayEventNode",
        )
        printer = await call(
            "haybale-graph-editor_add_node",
            binding_id=binding,
            registry_key="haybale-core:node:PrintNode",
            x=4100.0,
        )
        await call(
            "haybale-graph-editor_connect",
            binding_id=binding,
            source_node_id=begin["node_id"],
            outlet="exec",
            sink_node_id=printer["node_id"],
            inlet="exec",
        )
        await call("haybale-graph-editor_arrange", binding_id=binding)
        await call("haybale-haystack_save_graph", binding_id=binding, save_as=save_as)
        print(f"scene built in {time.monotonic() - began:.2f} s; binding {binding}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url")
    parser.add_argument("--save", default="hello.haywire")
    args = parser.parse_args()
    asyncio.run(build(args.url, args.save))
    return 0


if __name__ == "__main__":
    sys.exit(main())
