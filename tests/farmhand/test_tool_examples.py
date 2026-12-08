"""The farmhand canon's examples: a minimal tool and the structured error, without the MCP transport."""

from __future__ import annotations

import asyncio

import pytest

from haybale_testing.farmhands.echo_tool import EchoTool
from haybale_testing.farmhands.fail_tool import FailTool
from haywire.core.access import AccessTier
from haywire.core.farmhand import FarmhandContext, FarmhandError

pytestmark = pytest.mark.unit


def test_a_read_only_tool_says_so_and_opens_to_view() -> None:
    assert EchoTool.class_identity.annotations.to_dict()["readOnlyHint"] is True
    assert EchoTool.class_identity.requires is AccessTier.VIEW


def test_an_expected_failure_is_a_farmhand_error_with_a_stable_code() -> None:
    with pytest.raises(FarmhandError) as caught:
        asyncio.run(FailTool().run(FarmhandContext()))

    assert caught.value.code == "testing_failure"
    assert caught.value.ids == {"tool": "fail"}
