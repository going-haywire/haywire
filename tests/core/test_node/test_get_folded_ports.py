"""NodeData.get_folded_ports — the port list a FOLDED node card draws.

Pulled out of the deleted NodeVisibility.ports() (see ADR 0032's "Superseded"
section, 2026-09): the fold-vs-unfold branch always happens once, in the
skin's top-level render(), so by the time a skin needs a port list it already
knows which of get_visible_ports()/get_folded_ports() it wants — there was
never a real caller asking for both through one object.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.node.data import NodeData

pytestmark = pytest.mark.unit


class _FakePort:
    def __init__(self, pid, *, order=0, linked=False, is_fold=False, visible=True):
        self.id = pid
        self.order = order
        self.is_fold = is_fold
        self._linked = linked
        self._visible = visible

    def is_linked(self):
        return self._linked


class _FakeNode:
    """Stands in for NodeData's port accessors — get_folded_ports is defined
    in terms of get_all_ports, so faking that one is enough.
    """

    def __init__(self, ports):
        self._ports = ports

    def get_all_ports(self):
        return sorted(self._ports, key=lambda p: p.order)


def _fake_node(ports: list[Any]):
    return cast(Any, _FakeNode(ports))


def _get_folded_ports(node) -> list[Any]:
    """Call the real, unbound method against the fake — get_folded_ports has
    no dependency on anything else NodeData carries.
    """
    return NodeData.get_folded_ports(node)


class TestGetFoldedPorts:
    def test_keeps_every_linked_port(self):
        linked = _FakePort("linked", order=1, linked=True)
        loose = _FakePort("loose", order=2, linked=False)
        node = _fake_node([linked, loose])

        assert _get_folded_ports(node) == [linked]

    def test_ignores_group_collapse(self):
        """An edge must always find its endpoint: a linked port hidden by a
        collapsed GROUP still gets a pin on a folded card, because a folded
        card is all header and there is nowhere else for it to go.
        """
        buried = _FakePort("buried", order=1, linked=True, visible=False)
        node = _fake_node([buried])

        assert _get_folded_ports(node) == [buried]
