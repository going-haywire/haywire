"""Offline-testable marketplace tools over the real MCP server.

Network/destructive tools (refresh, dry_run, install, uninstall) run uv/urllib
and are exercised manually, not in CI. Only the offline catalog/docs rows are
covered here.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


def _call(farmhand_call, tool: str, args: dict):
    async def scenario(session, init):
        return await session.call_tool(tool, args)

    return farmhand_call(scenario)


@pytest.mark.unit
def test_doc_result_truncates_long_text_and_reports_the_real_size():
    from haybale_marketplace.farmhands.catalog_tools import _DOC_CHAR_CAP, _doc_result

    long_text = "x" * (_DOC_CHAR_CAP + 500)
    payload = _doc_result("lib: README.", long_text, full=False)
    assert len(payload["text"]) == _DOC_CHAR_CAP
    assert payload["total_chars"] == _DOC_CHAR_CAP + 500
    assert payload["truncated"] is True
    assert "full=true" in payload["help"]

    whole = _doc_result("lib: README.", long_text, full=True)
    assert whole["text"] == long_text
    assert "truncated" not in whole
