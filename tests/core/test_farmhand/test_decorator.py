"""@farmhand stamps identity; naming and annotations follow the spec."""

from __future__ import annotations

import pytest

from haywire.core.farmhand import Farmhand, ToolAnnotations, farmhand

pytestmark = pytest.mark.unit


def _studio_identity():
    from haywire.core.library.identity import LibraryIdentity

    return LibraryIdentity(
        label="Studio",
        version="0.1",
        folder_path="/tmp/studio",
        module_name="studio",
        name="haybale-studio",
    )


@pytest.fixture(autouse=True)
def _stub_library_identity(monkeypatch):
    """These unit tests run outside any library module, so stub the derivation
    (patch the name the decorator module imported, not the utils original).
    """
    from haywire.core.farmhand import decorator as decorator_module

    monkeypatch.setattr(
        decorator_module,
        "derive_library_identity",
        lambda cls: _studio_identity(),
    )


def _make_tool():
    @farmhand(
        label="Status",
        description="Report studio status.",
        instructions="Report studio status.",
        registry_id="status",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    class StatusTool(Farmhand):
        async def run(self, ctx) -> dict:
            return {}

    return StatusTool


def test_identity_and_mcp_name():
    tool = _make_tool()
    assert tool.class_identity.registry_key == "haybale-studio:farmhand:status"
    assert tool.class_library.name == "haybale-studio"
    assert tool.mcp_name() == "haybale-studio_status"
    assert tool.class_identity.annotations.read_only_hint is True
