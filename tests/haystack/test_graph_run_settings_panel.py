"""The Graph Settings panel on the Execution tab: the run settings of the graph on screen.

The panel is drawn by the session's Properties editor, beside a graph editor on a graph of the
real haystack (``open_with_inspector``). Inside a Group, at any depth, it shows the settings of
the document holding the Group (#573).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.states.edit_state import EditState
from haybale_haystack.panels.properties.introspect.graph_run_settings_panel import GraphRunSettingsPanel
from haywire.barn.builtin.surfaces import ExecutionInspectorSurface
from haywire.core.signals import ActiveGraphMoved
from haywire.ui.components.graph.event_definitions import CollapseToGroupEvent, EnterGroupEvent
from tests.graph_editor.real_editor import Inspector, OpenGraph, browser_sends, open_with_inspector
from tests.haystack.real_haystack import flip
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


async def _shown(user: Any, studio: Any) -> tuple[OpenGraph, Inspector]:
    """A graph open beside the Execution tab, whose Graph Settings panel is drawn."""
    opened, inspector = await open_with_inspector(user, studio)
    await inspector.show(user, ExecutionInspectorSurface.presentation.icon)
    assert await eventually(lambda: inspector.section(GraphRunSettingsPanel) is not None)
    return opened, inspector


def _only(within: Any, kind: type) -> Any:
    (element,) = [el for el in within.descendants() if isinstance(el, kind)]
    return element


async def test_the_panel_names_the_graph_on_screen_and_sets_its_autorestart(studio_user, studio):
    opened, inspector = await _shown(studio_user, studio)
    section = inspector.section(GraphRunSettingsPanel)
    assert opened.entry.display_name in {el.text for el in section.descendants() if isinstance(el, ui.label)}
    assert opened.entry.run_settings.autorestart is False

    flip(studio_user, _only(section, ui.switch))

    assert await eventually(lambda: opened.entry.run_settings.autorestart is True)


async def test_the_bail_setting_offers_its_three_scopes_and_starts_on_branch(studio_user, studio):
    """The scopes and the default are ADR 0066 D2's."""
    opened, inspector = await _shown(studio_user, studio)

    select = _only(inspector.section(GraphRunSettingsPanel), ui.select)

    assert set(select.options) == {"branch", "frame", "run"}
    assert select.value == "branch"


async def test_the_panel_goes_when_no_graph_is_on_screen(studio_user, studio):
    """As the haystack leaves the session when the user removes the graph on screen."""
    opened, inspector = await _shown(studio_user, studio)

    opened.session.context.data[EditState].active_graph = None
    opened.session.publish(ActiveGraphMoved())

    assert await eventually(lambda: inspector.section(GraphRunSettingsPanel) is None)


async def test_the_panel_goes_when_another_window_closes_the_graph(studio_user, studio, haystack):
    """This session's active graph is then one that no haystack holds, so it has no run settings."""
    opened, inspector = await _shown(studio_user, studio)

    haystack.remove_entry(opened.entry)

    assert await eventually(lambda: inspector.section(GraphRunSettingsPanel) is None)


def _collapse_and_enter(user: Any, opened: OpenGraph, node: str) -> Any:
    """Collapse ``node`` on screen into a Group and enter it, as the canvas asks; return its interior."""
    browser_sends(user, CollapseToGroupEvent(node_ids=[node]))
    card = opened.session.context.data[EditState].active_node  # the collapse selects the new card
    assert card is not None, "the collapse was refused"
    browser_sends(user, EnterGroupEvent(node_id=card.node_id))
    return card.node.resolve_definition()


@pytest.mark.parametrize("depth", [1, 2])
async def test_inside_a_group_the_panel_names_the_document_and_sets_its_autorestart(
    studio_user, studio, depth
):
    """A Group has no run settings of its own: those of the document holding it apply (#573)."""
    opened, inspector = await open_with_inspector(studio_user, studio, nodes=[_PRINT])
    for _ in range(depth):  # the node keeps its id inside each Group it is collapsed into
        interior = _collapse_and_enter(studio_user, opened, opened.nodes[0])
    assert await eventually(lambda: opened.session.context.data[EditState].active_graph is interior)
    await inspector.show(studio_user, ExecutionInspectorSurface.presentation.icon)
    assert await eventually(lambda: inspector.section(GraphRunSettingsPanel) is not None)
    section = inspector.section(GraphRunSettingsPanel)
    assert opened.entry.display_name in {el.text for el in section.descendants() if isinstance(el, ui.label)}

    flip(studio_user, _only(section, ui.switch))

    assert await eventually(lambda: opened.entry.run_settings.autorestart is True)
