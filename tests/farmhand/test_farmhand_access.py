"""Farmhand tool visibility follows the caller's tier."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

from haywire.core.access import AccessTier
from tests.access_stubs import TierStub


def _tool(name: str, access: AccessTier):
    from haywire.core.farmhand.identity import FarmhandIdentity

    cls = cast(Any, type(name, (), {}))
    cls.class_identity = FarmhandIdentity(
        registry_id=name, registry_key=f"k:{name}", label=name, instructions="i", requires=access
    )
    cls.input_schema = classmethod(lambda c: {"type": "object", "properties": {}})
    return cls


def test_tier_for_tools_filters_by_caller_tier():
    from haywire_studio.farmhand.host import tools_for_tier

    tools = {
        "read": _tool("read", AccessTier.VIEW),
        "write": _tool("write", AccessTier.EDIT),
        "install": _tool("install", AccessTier.ADMIN),
    }
    assert sorted(tools_for_tier(tools, AccessTier.VIEW)) == ["read"]
    assert sorted(tools_for_tier(tools, AccessTier.EDIT)) == ["read", "write"]
    assert sorted(tools_for_tier(tools, AccessTier.ADMIN)) == ["install", "read", "write"]


def test_a_tool_without_identity_requires_edit():
    from haywire_studio.farmhand.host import tools_for_tier

    cls = type("Bare", (), {})
    assert tools_for_tier({"bare": cls}, AccessTier.VIEW) == []
    assert tools_for_tier({"bare": cls}, AccessTier.EDIT) == ["bare"]


def test_caller_tier_reads_the_principal_off_the_asgi_scope(monkeypatch):
    from haywire.core.access import access_provider, set_access_provider
    from haywire_studio.auth.gate import PRINCIPAL_SCOPE_KEY
    from haywire_studio.farmhand.host import caller_tier

    previous = access_provider()
    try:
        set_access_provider(TierStub(lambda name: AccessTier.EDIT if name == "builder" else AccessTier.VIEW))
        request = MagicMock()
        request.scope = {PRINCIPAL_SCOPE_KEY: "builder"}
        assert caller_tier(request) is AccessTier.EDIT
    finally:
        set_access_provider(previous)


def test_caller_tier_with_no_request_is_admin_when_auth_is_off():
    from haywire.core.access import access_provider, set_access_provider
    from haywire_studio.farmhand.host import caller_tier

    previous = access_provider()
    try:
        set_access_provider(None)
        assert caller_tier(None) is AccessTier.ADMIN
    finally:
        set_access_provider(previous)


def test_operate_listed_for_operate_not_view():
    from haybale_graph_editor.farmhands.editor_tools import GraphEditorOperateTool
    from haywire_studio.farmhand.host import tools_for_tier

    tools = {"operate": GraphEditorOperateTool}
    assert tools_for_tier(tools, AccessTier.OPERATE) == ["operate"]
    assert tools_for_tier(tools, AccessTier.EDIT) == ["operate"]
    assert tools_for_tier(tools, AccessTier.VIEW) == []
