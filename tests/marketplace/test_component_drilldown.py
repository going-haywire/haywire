"""Tier-2 component doc drill on MarketplaceGetLibraryDocsTool: installed (wheel) vs
available (docs_url, via the shared fetch_doc cache).
"""

from __future__ import annotations

import asyncio

import pytest

from haywire.core.farmhand import FarmhandContext
from haywire.core.library.kinds import doc_filename

pytestmark = pytest.mark.integration


def run_tool(tool_cls, **kwargs):
    return asyncio.run(tool_cls().run(FarmhandContext(), **kwargs))


@pytest.fixture(autouse=True)
def _ambient(library_system, tmp_path):
    """Same ambient-workspace-root setup as tests/farmhand/test_baseline_tools.py."""
    from haywire.core.di import context as di_context

    previous = di_context._workspace_root
    di_context.set_workspace_root(str(tmp_path))
    yield
    di_context._workspace_root = previous


def test_installed_component_doc_read_from_wheel():
    """A component doc for an installed library is read from its module dir."""
    from pathlib import Path

    from haybale_marketplace.farmhands.catalog_tools import MarketplaceGetLibraryDocsTool
    from haywire.core.library.registry import LibraryRegistry

    ctx = FarmhandContext()
    registry = ctx.registry(LibraryRegistry)
    folder = registry.get_library_identity("haybale-testing").folder_path
    docs_dir = Path(folder) / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    key = "haybale-testing:node:drilldown_probe"
    doc_path = docs_dir / doc_filename(key)
    doc_path.write_text("# Resize\n\nports...", encoding="utf-8")
    try:
        result = run_tool(MarketplaceGetLibraryDocsTool, library="haybale-testing", component=key)
        assert "Resize" in result["text"]
        assert result["source"] == "installed"
    finally:
        doc_path.unlink()
