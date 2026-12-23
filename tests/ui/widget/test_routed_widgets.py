"""The model a widget writes through, which the factory builds from its host's edit route.

The expected behaviour is ``WidgetFactory.render_widget``'s and ``_widget_model_for``'s docstrings:
a port's write goes to the route, a promoted port's to its setting; with no route, or for a port
of no node, the widget is read-only; a model the host built is used as given. A card's fields
written through a real level's route, and refused below its mode, are in
``tests/graph_editor/test_level_routes.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.core.access import LevelMode
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.panel.port_default_widget_model import PortDefaultWidgetModel
from tests.conftest import edit_route, make_node
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw_by_factory, only, send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _route(graph: BaseGraph, library_system: Any) -> Any:
    """An edit route over ``graph`` in edit, as a level the user can edit hands its cards."""
    return edit_route(Editor(graph, library_system.get_node_factory()), LevelMode.EDIT)


def _probe(graph: BaseGraph) -> Any:
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

    return make_node(graph, AddFloatProbeNode.class_identity.registry_key)


async def test_a_port_of_a_node_with_no_route_is_read_only_and_shows_its_value_again(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    wrapper = _probe(graph_with_library_system)
    port = wrapper.node.ports["value_a"]
    widget = await draw_by_factory(user, library_system, NumberWidget, port, wrapper.node_id)
    drag = only(widget, NumberDrag)

    send(user, drag, "update:modelValue", 9.0)

    assert port.data.get_own_value() == 0.0
    assert drag.value == 0.0


async def test_a_port_of_no_node_is_read_only_even_with_a_route(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    port = make_float_port()
    route = _route(graph_with_library_system, library_system)
    widget = await draw_by_factory(user, library_system, NumberWidget, port, route=route)
    drag = only(widget, NumberDrag)

    send(user, drag, "update:modelValue", 9.0)

    assert port.data.get_own_value() == 0.0
    assert drag.value == 0.0, "refused, not failed: the field shows the value again"


async def test_a_port_of_a_node_writes_through_its_route(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    """The route records the write in the editor's history, as the card's edit is undoable."""
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    wrapper = _probe(graph)
    port = wrapper.node.ports["value_a"]
    route = edit_route(editor, LevelMode.EDIT)
    widget = await draw_by_factory(
        user, library_system, NumberWidget, port, wrapper.node_id, route=route, minimum=LevelMode.OPERATE
    )
    assert not editor.history_manager.can_undo()

    send(user, only(widget, NumberDrag), "update:modelValue", 4.0)

    assert port.data.get_own_value() == 4.0
    assert editor.history_manager.can_undo()


async def test_a_promoted_port_writes_its_setting_as_the_node_saves_it(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    from haywire.core.node.promotion import promote_setting

    graph = graph_with_library_system
    wrapper = make_node(graph, "haybale-testing:node:SettingsProbeNode", position=(0, 0))
    probe: Any = wrapper.node  # SettingsProbeNode: its settings group is not on BaseNode
    promote_setting(probe, "example", "example_int")
    port = probe.ports[type(probe.example).__dict__["example_int"].storage_key]
    editor = Editor(graph, library_system.get_node_factory())
    route = edit_route(editor, LevelMode.EDIT)
    widget = await draw_by_factory(
        user, library_system, NumberWidget, port, wrapper.node_id, route=route, minimum=LevelMode.OPERATE
    )

    send(user, only(widget, NumberDrag), "update:modelValue", 7)

    assert probe.example.example_int == 7
    assert editor.history_manager.can_undo(), "written through the route, so the edit is undoable"
    saved = wrapper.serialize(include_data=True)["node_data"]["settings"]["example"]["values"]
    assert saved.get("example_int") == 7, "set on the node, so its file keeps it"


async def test_a_model_the_host_built_takes_the_write_and_the_port_keeps_its_value(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    """The port-default dialog stages its edit in a model of its own; the route never sees it."""
    port = make_float_port()
    staged: dict[str, Any] = {}
    model = PortDefaultWidgetModel(port, on_edit=lambda value: staged.update(value=value))
    route = _route(graph_with_library_system, library_system)
    widget = await draw_by_factory(user, library_system, NumberWidget, model, "dialog", route=route)

    send(user, only(widget, NumberDrag), "update:modelValue", 7.0)

    assert staged == {"value": 7.0}
    assert port.get_value() == 0.0


async def test_a_port_widget_can_ask_its_node(
    user: User, library_system: Any, graph_with_library_system: BaseGraph
) -> None:
    """``ModelRefWidget._preference`` asks the node through ``model._wrapper``, as the model picker does.

    ``_wrapper`` has no public name, though the factory sets it for every widget and a library's
    widget reads it: the one private read this file keeps.
    """
    wrapper = _probe(graph_with_library_system)
    route = _route(graph_with_library_system, library_system)
    widget = await draw_by_factory(
        user, library_system, NumberWidget, wrapper.node.ports["value_a"], wrapper.node_id, route=route
    )

    assert widget.port._wrapper is wrapper
