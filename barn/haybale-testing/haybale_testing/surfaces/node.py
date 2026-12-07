"""Test-only node menu surface."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from haywire.api.workbench import SessionContext, Surface


# --8<-- [start:node_menu_surface]
@runtime_checkable
class TestNodeActions(Protocol):
    def test_delete_node(self, node_id: str) -> None: ...
    def test_copy_node(self, node_id: str) -> None: ...
    def test_redraw_node(self, node_id: str) -> None: ...
    def test_revalidate_node(self, node_id: str) -> None: ...
    def test_reset_node(self, node_id: str) -> None: ...


# Set after the class: in its body, `__test__` would be a member every host must have.
TestNodeActions.__test__ = False  # type: ignore[attr-defined]


class TestNodeMenu(Surface):
    __test__: bool = False

    id = "test_node"
    order = 110
    provides = TestNodeActions

    @classmethod
    def poll(cls, ctx: SessionContext) -> bool:
        from haybale_graph_editor.states.edit_state import EditState

        return ctx.data[EditState].active_node is not None


# --8<-- [end:node_menu_surface]
