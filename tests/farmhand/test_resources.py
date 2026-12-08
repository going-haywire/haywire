"""Resource families: component canons and installed-library docs."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


def test_doc_resources_listed_and_readable(farmhand_call):
    async def scenario(session, init):
        listing = await session.list_resources()
        uris = [str(r.uri) for r in listing.resources]
        # The full tree ships one resource per file plus a manifest index.
        assert "farmhand://docs/_manifest" in uris
        assert "farmhand://docs/components/nodes/node-canon.md" in uris
        content = await session.read_resource("farmhand://docs/components/nodes/node-canon.md")
        return content

    content = farmhand_call(scenario)
    text = content.contents[0].text
    assert "worker" in text
