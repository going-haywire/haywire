"""A ``watch()`` field draws as its real widget, greyed, with a menu that promotes to an outlet only.

The expected behaviour is ``watch()``'s docstring and the settings canon: a watched field mirrors a
library setting, starts ``UiState.DISABLED`` (a non-interactive widget, not a bare label) and is
``promotable=Promotable.OUTLET``. A disabled row shows no ``•`` and greys Reset, as any disabled row.

The form is drawn on a page for a real ``SettingsProbeNode`` in a real graph, through a real
``EditRoute``; ``intensity_ro`` watches ``TestingSettings.default_intensity``.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.graph.editor import Editor
from haywire.core.types.enums import PortType
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.panel.render_utils import render_settings
from tests.conftest import edit_route, make_node
from tests.ui.panel.on_form import draw_form, enabled, label_of, row_menu, takes_input

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_WATCHED = "intensity_ro"


@pytest.fixture
def probe(graph_with_library_system: Any, library_system: Any) -> tuple[Any, Any]:
    """A ``SettingsProbeNode`` in the graph, and the editor of its level."""
    editor = Editor(graph_with_library_system, library_system.get_node_factory())
    return make_node(graph_with_library_system, "haybale-testing:node:SettingsProbeNode").node, editor


async def _row(user: Any, ctx: Any, probe: tuple[Any, Any]) -> Any:
    node, editor = probe
    route = edit_route(editor)
    form = await draw_form(user, lambda: render_settings(ctx, node.example, route=route))
    return form.row(_WATCHED)


async def test_a_watched_field_draws_its_widget_greyed(user, ctx, probe):
    row = await _row(user, ctx, probe)

    assert [el for el in row.descendants() if isinstance(el, NumberDrag)], "a FLOAT draws its number field"
    assert not takes_input(row)


async def test_a_watched_rows_menu_promotes_to_an_outlet_only_and_greys_reset(user, ctx, probe):
    menu = row_menu(await _row(user, ctx, probe))

    assert menu.entries() == ["promote:outlet", "reset"]
    assert not enabled(menu.reset)


async def test_a_watched_field_with_a_value_of_its_own_shows_no_mark_and_greys_reset(user, ctx, probe):
    """A watched field may be written; its row stays disabled, so the chrome stays quiet."""
    node, _editor = probe
    node.example.intensity_ro = 0.9
    row = await _row(user, ctx, probe)

    assert "•" not in label_of(row)
    assert not enabled(row_menu(row).reset)


async def test_a_promoted_watched_rows_menu_offers_demote_and_reset(user, ctx, probe):
    node, editor = probe
    assert editor.promote_setting(node.node_id, "example", _WATCHED, PortType.OUTLET)

    menu = row_menu(await _row(user, ctx, probe))

    assert menu.entries() == ["demote", "reset"]
