"""``EditRoute``: the level-mode gate in front of the ``Editor``."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from haywire.core.access import LevelMode
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import ThreadingTimerScheduler
from haywire.core.graph.types import ChangeReason
from haywire.core.undo.config import UndoConfig
from tests.conftest import make_node

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"
_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"


def _held_graph() -> BaseGraph:
    return BaseGraph(
        filestem="g", validation_scheduler=ThreadingTimerScheduler(), validation_delay_ms=60_000
    )


@pytest.fixture
def held_graph(library_system) -> Iterator[BaseGraph]:
    graph = _held_graph()
    yield graph
    graph._validation.clear()
    graph.cleanup()


@pytest.fixture
def editor(held_graph: BaseGraph, library_system) -> Editor:
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    return Editor(held_graph, library_system.get_node_factory(), undo_config=config)


class _Mode:
    """A mutable level mode the route reads at each call."""

    def __init__(self, value: LevelMode) -> None:
        self.value = value

    def __call__(self) -> LevelMode:
        return self.value


@pytest.fixture
def mode() -> _Mode:
    return _Mode(LevelMode.EDIT)


@pytest.fixture
def route(editor: Editor, mode: _Mode) -> EditRoute:
    return EditRoute(lambda: editor, mode)


@pytest.mark.parametrize("level", list(LevelMode))
def test_the_editor_is_handed_out_only_in_edit(
    route: EditRoute, editor: Editor, mode: _Mode, level: LevelMode
):
    mode.value = level

    assert route.editor() is (editor if level is LevelMode.EDIT else None)


def test_a_write_below_its_minimum_changes_nothing(held_graph: BaseGraph, route: EditRoute, mode: _Mode):
    mode.value = LevelMode.OPERATE
    before = held_graph.meta.label

    assert route.set_setting(held_graph.meta, "label", "Renamed", minimum=LevelMode.EDIT) is False
    assert route.reset_setting(held_graph.meta, "label", minimum=LevelMode.EDIT) is False

    assert held_graph.meta.label == before


def test_edit_mode_records_and_operate_does_not(
    held_graph: BaseGraph, editor: Editor, route: EditRoute, mode: _Mode
):
    wrapper = make_node(held_graph, _ADD)
    held_graph._validation.force_immediate_validation()
    port = wrapper.node.ports["value_a"]

    mode.value = LevelMode.OPERATE
    assert route.set_port(wrapper.node_id, "value_a", 4.0, minimum=LevelMode.OPERATE) is True
    assert editor.can_undo() is False

    mode.value = LevelMode.EDIT
    assert route.set_port(wrapper.node_id, "value_a", 5.0, minimum=LevelMode.OPERATE) is True
    assert editor.can_undo() is True
    editor.undo()
    assert port.data.get_own_value() == 4.0


@pytest.fixture
def merging_editor(held_graph: BaseGraph, library_system) -> Editor:
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=True)
    return Editor(held_graph, library_system.get_node_factory(), undo_config=config)


def test_an_operate_write_between_edit_writes_splits_the_run(held_graph: BaseGraph, merging_editor: Editor):
    wrapper = make_node(held_graph, _ADD)
    held_graph._validation.force_immediate_validation()
    port = wrapper.node.ports["value_a"]
    edit = EditRoute(lambda: merging_editor, lambda: LevelMode.EDIT)
    operate = EditRoute(lambda: merging_editor, lambda: LevelMode.OPERATE)
    port.data.set_value(2.0)

    edit.set_port(wrapper.node_id, "value_a", 5.0, minimum=LevelMode.OPERATE)
    operate.set_port(wrapper.node_id, "value_a", 6.0, minimum=LevelMode.OPERATE)
    edit.set_port(wrapper.node_id, "value_a", 7.0, minimum=LevelMode.OPERATE)

    assert merging_editor.undo() is True
    assert port.data.get_own_value() == 6.0
    assert merging_editor.undo() is True
    assert port.data.get_own_value() == 2.0
    assert merging_editor.can_undo() is False


def test_a_non_operable_port_is_refused_in_operate(held_graph: BaseGraph, route: EditRoute, mode: _Mode):
    from haywire.barn.builtin.types import FLOAT
    from haywire.barn.builtin.widget_keys import NUMBER_WIDGET

    wrapper = make_node(held_graph, _ADD)
    wrapper.node.add(FLOAT.as_config("gain", default=1.0, operable=False, widget_key=NUMBER_WIDGET))
    port = wrapper.node.ports["gain"]
    assert port.operable is False

    mode.value = LevelMode.OPERATE
    assert route.set_port(wrapper.node_id, "gain", 2.0, minimum=LevelMode.OPERATE) is False
    assert port.data.get_own_value() == 1.0

    mode.value = LevelMode.EDIT
    assert route.set_port(wrapper.node_id, "gain", 2.0, minimum=LevelMode.OPERATE) is True
    assert port.data.get_own_value() == 2.0


def test_the_annotation_text_needs_edit(
    held_graph: BaseGraph, editor: Editor, route: EditRoute, mode: _Mode
):
    from haywire.barn.builtin.nodes.annotation import AnnotationNode

    wrapper = make_node(held_graph, AnnotationNode.class_identity.registry_key)
    held_graph._validation.force_immediate_validation()
    bag = cast(Any, wrapper.node).annotation

    mode.value = LevelMode.OPERATE
    assert route.set_setting(bag, "text", "Hello", minimum=LevelMode.OPERATE) is False
    assert bag.text == ""

    mode.value = LevelMode.EDIT
    assert route.set_setting(bag, "text", "Hello", minimum=LevelMode.OPERATE) is True
    assert bag.text == "Hello"
    result = held_graph._validation.force_immediate_validation()
    assert result is not None
    assert result.graph is ChangeReason.GRAPH_CONTENT_CHANGED
    assert editor.can_undo() is True
    editor.undo()
    assert bag.text == ""


# =============================================================================
# A route to a Subgraph's nodes at the host route's level mode (the Inset's)
# =============================================================================


@pytest.fixture
def interior(held_graph: BaseGraph):
    """A Subgraph of the held graph with one adder inside."""
    from haywire.core.graph.subgraph import SubgraphDefinition

    definition = held_graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
    return definition, make_node(definition, _ADD)


def test_an_interior_route_follows_the_host_mode(route: EditRoute, editor: Editor, mode: _Mode, interior):
    definition, adder = interior
    inner = route.for_subgraph(definition)

    assert inner.set_port(adder.node_id, "value_a", 1.0, minimum=LevelMode.OPERATE) is True
    assert editor.history_manager.can_undo() is True

    editor.history_manager.clear()
    mode.value = LevelMode.OPERATE
    assert inner.mode() is LevelMode.OPERATE
    assert inner.set_port(adder.node_id, "value_a", 2.0, minimum=LevelMode.OPERATE) is True
    assert editor.history_manager.can_undo() is False

    mode.value = LevelMode.VIEW
    assert inner.set_port(adder.node_id, "value_a", 3.0, minimum=LevelMode.OPERATE) is False
    assert adder.node.ports["value_a"].data.get_own_value() == 2.0


def test_an_interior_route_reaches_only_interior_nodes(route: EditRoute, held_graph: BaseGraph, interior):
    definition, _adder = interior
    host_node = make_node(held_graph, _ADD)

    inner = route.for_subgraph(definition)

    assert inner.set_port(host_node.node_id, "value_a", 1.0, minimum=LevelMode.EDIT) is False


# ---- values the graph does not save are written directly ----

#: For Each File's progress bar: a setting declared store=NEVER, promoted to a card row.
_FOR_EACH_FILE = "haybale-core:node:ForEachFileNode"


def test_a_setting_the_graph_does_not_save_is_written_without_a_step_or_mark(
    held_graph: BaseGraph, editor: Editor, route: EditRoute
):
    from haywire.barn.builtin.types import PROGRESS

    wrapper = make_node(held_graph, _FOR_EACH_FILE)
    held_graph._validation.force_immediate_validation()
    bars = cast(Any, wrapper.node).progress
    busy = PROGRESS(active=True, label="x")

    assert route.set_setting(bars, "main", busy, minimum=LevelMode.EDIT) is True

    assert bars.main == busy
    assert editor.can_undo() is False
    assert held_graph._validation.force_immediate_validation() is None
