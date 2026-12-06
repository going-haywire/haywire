"""Canned read tool for Farmhand integration tests."""

from __future__ import annotations

from haywire.api.workbench import AccessTier, Farmhand, FarmhandContext, ToolAnnotations, farmhand


# --8<-- [start:echo_tool]
@farmhand(
    label="Echo",
    description="Echo text back (canned read tool).",
    instructions="Echo the given text back unchanged. Read-only, no side effects — used to "
    "exercise the Farmhand call path in tests, not a real capability.",
    registry_id="echo",
    annotations=ToolAnnotations(read_only_hint=True),
    requires=AccessTier.VIEW,
)
class EchoTool(Farmhand):
    async def run(self, ctx: FarmhandContext, text: str) -> dict:
        return {"echo": text}


# --8<-- [end:echo_tool]
