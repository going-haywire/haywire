"""JSON-Schema derivation from Farmhand.run() signatures."""

from __future__ import annotations

import pytest

from haywire.core.farmhand.schema import derive_input_schema

pytestmark = pytest.mark.unit


def test_types_defaults_and_required():
    async def run(self, ctx, path: str, count: int = 10, deep: bool = False): ...

    schema = derive_input_schema(run)
    assert schema["type"] == "object"
    assert schema["properties"]["path"] == {"type": "string"}
    assert schema["properties"]["count"] == {"type": "integer", "default": 10}
    assert schema["properties"]["deep"] == {"type": "boolean", "default": False}
    assert schema["required"] == ["path"]
