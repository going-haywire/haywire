# tests/core/node/test_promoted_show_widget.py
"""Per-instance widget visibility on a promoted port.

A promoted port's ``show_widget`` is user-settable (the pin menu), unlike an
author-declared port's, whose strategy stays the author's decision (ADR 0003).
The choice must reach BOTH the live port (what ``should_show_widget()`` reads)
and the bag's promotion record (what survives a save — a promoted port is
regenerated on load, never serialized).

Same fixtures as the sibling promotion files: "haybale-testing:node:SettingsProbeNode",
bag accessor "example", field "example_float".
"""

from __future__ import annotations

import pytest

from haywire.core.node.promotion import (
    demote_setting,
    promote_setting,
    set_promoted_show_widget,
)
from haywire.core.types.enums import PortType, ShowWidgetStrategy

pytestmark = pytest.mark.integration


def _pid(node) -> str:
    return type(node.example).__dict__["example_float"].storage_key


def _make(graph):
    return graph.create_node_wrapper("haybale-testing:node:SettingsProbeNode", position=(0, 0)).node


class TestSetStrategy:
    def test_set_records_the_choice_in_the_bag(self, graph_with_library_system, library_system):
        """Port-only would work until reload, then silently revert."""
        node = _make(graph_with_library_system)
        promote_setting(node, "example", "example_float", PortType.OUTLET)
        set_promoted_show_widget(node, _pid(node), ShowWidgetStrategy.ALWAYS)

        assert node.example._get_promoted_show_widget("example_float") is ShowWidgetStrategy.ALWAYS

    def test_set_on_an_unpromoted_port_is_a_noop(self, graph_with_library_system, library_system):
        """An author-declared port keeps ADR 0003's contract — this never
        touches one.
        """
        node = _make(graph_with_library_system)
        author_ports = [p for p in node.ports.values() if not p.promoted]
        assert author_ports, "fixture node must have at least one author-declared port"
        port = author_ports[0]
        before = port.show_widget

        set_promoted_show_widget(node, port.id, ShowWidgetStrategy.ALWAYS)
        assert port.show_widget is before


class TestRoundTrip:
    def test_choice_survives_a_full_round_trip(self, graph_with_library_system, library_system):
        graph = graph_with_library_system
        node = _make(graph)
        promote_setting(node, "example", "example_float", PortType.OUTLET)
        pid = _pid(node)
        set_promoted_show_widget(node, pid, ShowWidgetStrategy.ALWAYS)

        dumped = node._to_dict()
        assert dumped["settings"]["example"]["promoted"] == {
            pid: {"direction": "outlet", "show_widget": "always"}
        }

        fresh = _make(graph)
        fresh._initialize_from_dict(dumped)
        assert fresh.ports[pid].show_widget is ShowWidgetStrategy.ALWAYS
        assert fresh.ports[pid].should_show_widget() is True

    def test_untouched_promotion_round_trips_to_its_direction_default(
        self, graph_with_library_system, library_system
    ):
        graph = graph_with_library_system
        node = _make(graph)
        promote_setting(node, "example", "example_float", PortType.OUTLET)
        pid = _pid(node)

        dumped = node._to_dict()
        assert "show_widget" not in dumped["settings"]["example"]["promoted"][pid]

        fresh = _make(graph)
        fresh._initialize_from_dict(dumped)
        assert fresh.ports[pid].show_widget is ShowWidgetStrategy.NEVER

    def test_demote_discards_the_choice(self, graph_with_library_system, library_system):
        """The record IS the storage, so demoting drops it. Freeze-on-disconnect
        protects values, not view preferences — re-promoting starts from the
        direction default again.
        """
        node = _make(graph_with_library_system)
        promote_setting(node, "example", "example_float", PortType.OUTLET)
        pid = _pid(node)
        set_promoted_show_widget(node, pid, ShowWidgetStrategy.ALWAYS)

        demote_setting(node, pid)
        promote_setting(node, "example", "example_float", PortType.OUTLET)

        assert node.ports[pid].show_widget is ShowWidgetStrategy.NEVER
        assert node.example._get_promoted_show_widget("example_float") is None
