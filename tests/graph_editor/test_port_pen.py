"""The port pen on the Ports panel, checked against the lock.

The pen opens a dialog that relabels a port the user brought into being, and needs level mode
edit, which a locked level refuses even to an admin. A real graph editor
(``tests/graph_editor/real_editor.py``) holds an Annotation, whose slot ports are the user's, and
the session's real Properties editor beside it shows its Ports tab. A test clicks the pen, types a
label and presses Apply, and reads the port and the undo history. Port reorder and edge
propagation are in ``test_structure_edits.py``; the Ports panel's widgets are in
``test_level_routes.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel
from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.signals import ToggleLock
from haywire.core.types.enums import PortOrigin
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Inspector, OpenGraph, browser_sends, open_with_inspector
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ANNOTATION = "haywire-core:node:AnnotationNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _linked(entry: Any) -> None:
    """A ``prepare`` linking the first Annotation to the second: each link grows a pin of the user's."""
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "right_0", second, "left_0")


async def _ports_tab(user: Any, studio: Any) -> tuple[OpenGraph, Inspector, Any]:
    """An Annotation selected on the canvas, its Ports tab shown; the one port its pen edits."""
    nodes = [_ANNOTATION, _ANNOTATION]
    opened, inspector = await open_with_inspector(user, studio, nodes=nodes, prepare=_linked)
    opened.entry.editor.history_manager.clear()  # as opened from its file: nothing to undo
    node = opened.nodes[1]
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))
    await inspector.show(user, hui.icon.node_ports)
    assert await eventually(lambda: inspector.section(NodePortsPanel) is not None)
    ports = opened.entry.graph.get_node_wrapper(node).node.ports.values()
    (port,) = [p for p in ports if p.origin is PortOrigin.RESOLVED]
    return opened, inspector, port


def _lock(user: Any, opened: OpenGraph) -> None:
    """Lock the level on screen, as the shell's lock command does."""
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))


def _dialogs(user: Any) -> list[Popup]:
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


def _click_pen(user: Any, inspector: Inspector) -> None:
    (pen,) = [
        el
        for el in inspector.section(NodePortsPanel).descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.edit
    ]
    UserInteraction(user, {pen}, None).click()


def _apply_label(user: Any, dialog: Popup, label: str) -> None:
    """Type ``label`` into the dialog's label field and press Apply."""
    (field,) = [el for el in dialog.descendants() if type(el) is ui.input]  # the textarea is the description
    field.value = label
    (apply,) = [
        el for el in dialog.descendants() if isinstance(el, ui.button) and "hw-confirm-btn" in el.classes
    ]
    UserInteraction(user, {apply}, None).click()


async def test_the_port_pen_relabels_the_port_in_one_step(studio_user, studio):
    opened, inspector, port = await _ports_tab(studio_user, studio)
    before = port.label

    _click_pen(studio_user, inspector)
    (dialog,) = _dialogs(studio_user)
    _apply_label(studio_user, dialog, "Level")

    assert port.label == "Level"
    assert opened.entry.editor.undo()
    assert port.label == before
    assert not opened.entry.editor.can_undo()


async def test_the_port_pen_opens_nothing_on_a_locked_level(studio_user, studio):
    """A lock refuses the structure even to an admin."""
    opened, inspector, _port = await _ports_tab(studio_user, studio)
    _lock(studio_user, opened)

    _click_pen(studio_user, inspector)

    assert _dialogs(studio_user) == []


async def test_the_port_pen_opens_nothing_for_a_viewer(studio_user, studio, tier):
    tier(AccessTier.VIEW)
    _opened, inspector, _port = await _ports_tab(studio_user, studio)

    _click_pen(studio_user, inspector)

    assert _dialogs(studio_user) == []


async def test_an_open_port_dialog_writes_nothing_once_the_level_is_locked(studio_user, studio):
    opened, inspector, port = await _ports_tab(studio_user, studio)
    before = port.label
    _click_pen(studio_user, inspector)
    (dialog,) = _dialogs(studio_user)

    _lock(studio_user, opened)
    history = opened.entry.editor.history_manager
    steps = len(history.snapshot())
    _apply_label(studio_user, dialog, "Level")

    assert port.label == before
    assert len(history.snapshot()) == steps
