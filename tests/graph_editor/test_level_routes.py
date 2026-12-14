"""A level's edit route reaches what writes to the graph: the cards' fields, the Ports panel and a drag.

A node card's fields write at level mode operate, and a lock leaves them writable; the Ports panel's
fields need edit, which a locked level refuses even to an admin. A real graph editor
(``tests/graph_editor/real_editor.py``) draws the cards, and the session's real Properties editor beside
it shows the Ports tab. A field is a number field, set as the browser sends a new value, and found by
the value it shows; a test reads the port, and whether the document has something to save.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel
from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.signals import ToggleLock
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent, UserDragUpdateEvent
from haywire.ui.components.number.drag import NumberDrag
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    Inspector,
    OpenGraph,
    browser_sends,
    canvas_of,
    open_graph_editor,
    open_with_inspector,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_A = 1.0  # value_a's value as saved: the field showing it is value_a's


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _values(entry: Any) -> None:
    """A ``prepare`` giving ``value_a`` and ``value_b`` values of their own, each shown by its own field."""
    (wrapper,) = entry.graph.node_wrappers.values()
    wrapper.node.ports["value_a"].set_value(_A)
    wrapper.node.ports["value_b"].set_value(2.0)


async def _saved(opened: OpenGraph, tmp_path: Path) -> OpenGraph:
    """Write ``opened``'s document to ``tmp_path``: from here on it has nothing to save."""
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.save(save_as=tmp_path / "a.haywire")
    assert not opened.entry.unsaved
    return opened


def _value_a(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.ports["value_a"].get_value()


def _field(within: Any) -> NumberDrag:
    """The number field under ``within`` showing value_a's saved value."""
    (field,) = [el for el in within.descendants() if isinstance(el, NumberDrag) and el.value == _A]
    return field


def _type(user: Any, field: NumberDrag, value: float) -> None:
    """Set ``field`` to ``value`` as the browser does once the user has typed or dragged it."""
    UserInteraction(user, {field}, None).trigger("update:modelValue", value)


def _lock(user: Any, opened: OpenGraph) -> None:
    """Lock the level on screen, as the shell's lock command does."""
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))


async def _card_field(user: Any, studio: Any, tmp_path: Path) -> tuple[OpenGraph, NumberDrag]:
    opened = await _saved(await open_graph_editor(user, studio, nodes=[_ADD], prepare=_values), tmp_path)
    canvas = canvas_of(user)
    assert await eventually(lambda: any(isinstance(el, NumberDrag) for el in canvas.descendants()))
    return opened, _field(canvas)


async def _ports_field(user: Any, studio: Any, tmp_path: Path) -> tuple[OpenGraph, NumberDrag]:
    opened, inspector = await open_with_inspector(user, studio, nodes=[_ADD], prepare=_values)
    await _saved(opened, tmp_path)
    node = opened.nodes[0]
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))
    await inspector.show(user, hui.icon.node_ports)
    return opened, await _section_field(inspector)


async def _section_field(inspector: Inspector) -> NumberDrag:
    assert await eventually(lambda: inspector.section(NodePortsPanel) is not None)
    return _field(inspector.section(NodePortsPanel))


# =============================================================================
# Node cards
# =============================================================================


async def test_a_card_field_writes_for_an_operator(studio_user, studio, tier, tmp_path):
    tier(AccessTier.OPERATE)
    opened, field = await _card_field(studio_user, studio, tmp_path)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == 9.0
    assert await eventually(lambda: opened.entry.unsaved)


async def test_a_card_field_writes_nothing_for_a_viewer(studio_user, studio, tier, tmp_path):
    tier(AccessTier.VIEW)
    opened, field = await _card_field(studio_user, studio, tmp_path)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == _A
    await eventually(lambda: opened.entry.unsaved, timeout_s=0.5)
    assert not opened.entry.unsaved


async def test_a_card_field_stays_writable_on_a_locked_level(studio_user, studio, tmp_path):
    """A lock freezes the structure, not the values a performer turns."""
    opened, field = await _card_field(studio_user, studio, tmp_path)
    _lock(studio_user, opened)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == 9.0


# =============================================================================
# Ports panel
# =============================================================================


async def test_a_ports_panel_field_writes_in_edit(studio_user, studio, tmp_path):
    opened, field = await _ports_field(studio_user, studio, tmp_path)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == 9.0
    assert await eventually(lambda: opened.entry.unsaved)


async def test_a_ports_panel_field_writes_nothing_for_an_operator(studio_user, studio, tier, tmp_path):
    tier(AccessTier.OPERATE)
    opened, field = await _ports_field(studio_user, studio, tmp_path)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == _A


async def test_a_ports_panel_field_drawn_before_the_lock_writes_nothing_and_shows_the_value_again(
    studio_user, studio, tmp_path
):
    """A lock refuses the Ports panel even to an admin; the field drawn in edit is not drawn anew."""
    opened, field = await _ports_field(studio_user, studio, tmp_path)
    _lock(studio_user, opened)

    _type(studio_user, field, 9.0)

    assert _value_a(opened) == _A
    assert field.value == _A, "the field shows the port's value, not the refused one"


# =============================================================================
# Structure
# =============================================================================


async def test_a_drag_from_the_browser_moves_nothing_on_a_locked_level(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])
    node = opened.nodes[0]
    props = opened.entry.graph.get_node_wrapper(node).node.props
    before = props.get_position()
    _lock(studio_user, opened)

    browser_sends(
        studio_user, UserDragUpdateEvent(positions={node: {"x": before[0] + 500.0, "y": before[1] + 500.0}})
    )

    assert props.get_position() == before
    assert not opened.entry.editor.can_undo()
