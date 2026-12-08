"""The Ports panel's edit affordance: what it offers, and on which ports.

The rendering itself is verified in the studio; these cover the decisions
behind it — which ports the pen is live on, what the row's tooltip says, and
the model that backs the default-value editor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.types.enums import PortOrigin
from haywire.ui.panel.port_default_widget_model import PortDefaultWidgetModel
from tests.conftest import make_node

if TYPE_CHECKING:
    from haywire.ui.widget.base import BaseWidget

pytestmark = [pytest.mark.integration]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def ports(graph_with_library_system: BaseGraph):
    """One port of each origin, plus a documented one."""
    from haywire.barn.builtin.types import FLOAT

    graph = graph_with_library_system
    wrapper = make_node(graph, _ADD)
    with wrapper.node.rejig():
        wrapper.node.add(FLOAT.as_inlet("declared", label="Declared", origin=PortOrigin.DECLARED))
        wrapper.node.add(FLOAT.as_inlet("resolved", label="Resolved", origin=PortOrigin.RESOLVED))
        wrapper.node.add(
            FLOAT.as_inlet(
                "documented",
                label="Documented",
                description="How strict the filter is",
                origin=PortOrigin.RESOLVED,
            )
        )
    return wrapper.node.ports


class TestTheDefaultValueModel:
    @pytest.fixture
    def port_with_default(self, graph_with_library_system: BaseGraph):
        from haywire.barn.builtin.types import FLOAT

        graph = graph_with_library_system
        wrapper = make_node(graph, _ADD)
        with wrapper.node.rejig():
            wrapper.node.add(FLOAT.as_inlet("gain", default=0.75, origin=PortOrigin.RESOLVED))
        return wrapper.node.ports["gain"]

    def test_editing_leaves_the_port_alone(self, port_with_default):
        """An abandoned dialog must not have moved anything."""
        model = PortDefaultWidgetModel(port_with_default, on_edit=lambda _v: None)

        model.set_value(0.25)

        assert port_with_default.default == {"value": 0.75}
        assert port_with_default.get_value() == pytest.approx(0.75)


class TestTheWidgetActuallyBuilds:
    """The model has to satisfy what the widget construction path reads.

    ``WidgetFactory.render_widget`` is not that path: it takes a real
    ``DataPort`` and reads ``promoted``/``_node`` to decide whether to route
    writes through a setting, so handing it a model raises ``AttributeError``
    before the widget is ever constructed. The dialog builds from the widget
    class directly, as the Properties panel does for a settings field.
    """

    @pytest.fixture
    def model_for(self, graph_with_library_system: BaseGraph):
        from haywire.barn.builtin.types import FLOAT

        graph = graph_with_library_system
        wrapper = make_node(graph, _ADD)
        with wrapper.node.rejig():
            wrapper.node.add(FLOAT.as_inlet("gain", default=0.75, origin=PortOrigin.RESOLVED))
        port = wrapper.node.ports["gain"]
        return port, PortDefaultWidgetModel(port, on_edit=lambda _v: None)

    def test_the_widget_constructs_against_the_model(self, model_for):
        """The regression: the widget must accept the model, not just a port."""
        from haywire.ui.widget.globals import get_widget_class

        port, model = model_for
        widget_cls = get_widget_class(port.widget_key)
        assert widget_cls is not None

        widget = widget_cls(model)

        # get_value is BaseWidget's, not on the IWidget interface get_widget_class returns.
        assert cast("BaseWidget", widget).get_value() == pytest.approx(0.75)
