"""The farmhand canon's examples: a minimal tool and the structured error, without the MCP transport."""

from __future__ import annotations

import asyncio

import pytest

from haybale_testing.farmhands.echo_tool import EchoTool
from haybale_testing.farmhands.fail_tool import FailTool
from haywire.core.access import AccessTier
from haywire.core.farmhand import FarmhandContext, FarmhandError

pytestmark = pytest.mark.unit


def test_the_tool_is_named_after_its_library_and_registry_id() -> None:
    assert EchoTool.class_identity.registry_key == "haybale-testing:farmhand:echo"
    assert EchoTool.mcp_name() == "haybale-testing_echo"


def test_the_input_schema_derives_from_the_run_signature() -> None:
    assert EchoTool.input_schema() == {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }


def test_a_read_only_tool_says_so_and_opens_to_view() -> None:
    assert EchoTool.class_identity.annotations.to_dict()["readOnlyHint"] is True
    assert EchoTool.class_identity.requires is AccessTier.VIEW


def test_run_returns_the_result_the_agent_receives() -> None:
    assert asyncio.run(EchoTool().run(FarmhandContext(), text="hi")) == {"echo": "hi"}


def test_an_expected_failure_is_a_farmhand_error_with_a_stable_code() -> None:
    with pytest.raises(FarmhandError) as caught:
        asyncio.run(FailTool().run(FarmhandContext()))

    assert caught.value.code == "testing_failure"
    assert caught.value.ids == {"tool": "fail"}
