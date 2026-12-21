"""The Graph Settings panel on the Execution tab: the run settings of the graph on screen.

The panel is drawn by the session's Properties editor, beside a graph editor on a graph of the
real haystack (``open_with_inspector``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.states.edit_state import EditState
from haybale_haystack.panels.properties.introspect.graph_run_settings_panel import GraphRunSettingsPanel
from haywire.barn.builtin.surfaces import ExecutionInspectorSurface
from haywire.core.signals import ActiveGraphMoved
from tests.graph_editor.real_editor import Inspector, OpenGraph, open_with_inspector
from tests.haystack.real_haystack import flip
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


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
