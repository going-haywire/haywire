"""``DataPort.node``: the node a port is on, which a widget or a type asks it for (#611).

The expected behaviour is the property's docstring: a port a node holds gives that node, a port
built on its own gives ``None``.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.ui.panel.port_default_widget_model import PortDefaultWidgetModel
from tests.conftest import make_node
from tests.ui.widget._sync_fixtures import make_float_port

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


def test_a_port_a_node_adds_gives_that_node(graph_with_library_system: BaseGraph) -> None:
    wrapper = make_node(graph_with_library_system, _ADD)
    with wrapper.node.rejig():
        port = wrapper.node.add(FLOAT.as_inlet("gain"))

    assert port.node is wrapper


def test_a_port_of_a_loaded_node_gives_that_node(library_system: Any) -> None:
    """A loaded node rebuilds its saved ports itself, past ``add``."""
    saved = BaseGraph(filestem="saved", validation_scheduler=SyncScheduler())
    node_id = make_node(saved, _ADD).node_id
    loaded = BaseGraph(filestem="loaded", validation_scheduler=SyncScheduler())
    assert loaded.load_from_dict(saved.to_dict(include_data=True)) is True
    wrapper = loaded.get_node_wrapper(node_id)
    assert wrapper is not None

    assert wrapper.node.ports["value_a"].node is wrapper


def test_a_port_built_on_its_own_gives_none() -> None:
    assert make_float_port().node is None


def test_the_default_editor_of_a_port_gives_the_ports_node(graph_with_library_system: BaseGraph) -> None:
    """The port-default dialog draws the port's own widget, which may ask its node."""
    wrapper = make_node(graph_with_library_system, _ADD)

    model = PortDefaultWidgetModel(wrapper.node.ports["value_a"], on_edit=lambda _value: None)

    assert model.node is wrapper
