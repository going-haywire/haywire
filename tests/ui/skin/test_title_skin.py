"""The skin canon's example, the title skin: the card contract, the title, and a pin per port on its side."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest
from nicegui import Client, ui

from haybale_graph_editor.editors.graph_canvas.ui_node import UINode
from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode
from haybale_testing.skins.title_skin import TitleSkin
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import ThreadingTimerScheduler
from haywire.core.graph.types import ChangeReason
from haywire.core.node.layout import PATCH
from haywire.ui.skin.factory import SkinFactory
from tests.conftest import edit_route, make_node

pytestmark = pytest.mark.integration


def _noop_page() -> None:
    pass


@pytest.fixture
def held_graph(library_system) -> Iterator[BaseGraph]:
    graph = BaseGraph(
        filestem="g", validation_scheduler=ThreadingTimerScheduler(), validation_delay_ms=60_000
    )
    yield graph
    graph._validation.clear()
    graph.cleanup()


@pytest.fixture
def card(library_system, held_graph) -> Iterator[UINode]:
    wrapper = make_node(held_graph, EdgeLinkProbeNode.class_identity.registry_key)
    wrapper.node.props.skin = TitleSkin.class_identity.registry_key
    with Client(cast(Any, _noop_page), request=None):
        ui_node = UINode(
            ui.element("div"),
            wrapper,
            library_system.injector.get(SkinFactory),
            edit_route(Editor(held_graph, library_system.get_node_factory())),
            channel=PATCH,
        )
        ui_node.refresh(ChangeReason.NODE_ADDED)
    yield ui_node
    ui_node.teardown_subscriptions()


def test_every_pinned_port_gets_a_pin_on_its_side(card: UINode) -> None:
    expected = {
        port.id: "-1" if port.is_inlet() else "1"
        for port in card.wrapper.node.get_visible_ports()
        if port.has_pin()
    }
    drawn = {
        e._props["data-pin-id"]: e._props["data-pin-dir-x"]
        for e in card.container.descendants()
        if "data-pin-id" in e._props and "data-pin-ghost" not in e._props
    }
    assert expected
    assert drawn == expected
