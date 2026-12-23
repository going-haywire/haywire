"""A settings row's chrome and menu follow the field's promotion and whether it holds a value of its own.

The expected behaviour is ``render_settings``'s docstring, the settings canon and ADR 0019:

- A field promoted to an inlet is driven by the graph: its row shows a read-only label in place of its
  widget, and offers no reset. One promoted to an outlet or to config keeps its widget and its reset.
- A promoted row is marked ``→`` and carries its direction and a hint, which says whether an edge
  drives the inlet.
- ``•`` marks a field holding a value of its own, and Reset is enabled then; the mark is left out on
  a promoted or disabled row, and Reset greys on a disabled one.
- The row menu is the one place to promote: "Promote to" the directions the field allows, or Demote
  once promoted. A bag of no node, or a field promotable nowhere, offers Reset only.

The form is drawn on a page for a real ``SettingsProbeNode`` in a real graph, through a real
``EditRoute`` over a real ``Editor``, which promotes and demotes as the studio's graph editor does.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import FLOAT
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.editor import Editor
from haywire.core.node.promotion import is_field_promoted
from haywire.core.settings import Settings, UiState, setting
from haywire.core.types.enums import PortType
from haywire.ui.panel.render_utils import render_settings
from tests.conftest import edit_route, make_edge, make_node
from tests.ui.panel.on_form import choose, draw_form, enabled, label_of, row_menu, takes_input
from tests.ui.widget.on_page import click, shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"
_FIELD = "persistent_value"  # a FLOAT setting promotable to every direction, default 1.0


@dataclass
class _Probe:
    """A ``SettingsProbeNode`` in a graph, and the editor and route of its level."""

    graph: BaseGraph
    node: Any
    editor: Editor
    route: EditRoute

    @property
    def bag(self) -> Any:
        return self.node.example

    def promote(self, direction: PortType, field: str = _FIELD) -> str:
        """Promote ``field`` to ``direction`` as the graph editor does; return the new port's id."""
        before = set(self.node.ports)
        assert self.editor.promote_setting(self.node.node_id, "example", field, direction)
        (port_id,) = set(self.node.ports) - before
        return port_id


@pytest.fixture
def probe(graph_with_library_system: BaseGraph, library_system: Any) -> _Probe:
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    node = make_node(graph, _SETTINGS_NODE).node
    return _Probe(graph=graph, node=node, editor=editor, route=edit_route(editor))


async def _row(user: User, ctx: Any, probe: _Probe, field: str = _FIELD) -> Any:
    """Draw the probe's bag through its level's route; return ``field``'s row."""
    form = await draw_form(user, lambda: render_settings(ctx, probe.bag, route=probe.route))
    return form.row(field)


def _read_only_label(row: Any) -> Any:
    """The label an inlet-driven row shows in place of its widget, or ``None``."""
    return next((el for el in row.descendants() if "data-promoted-hint" in el.props), None)


def _marked_set(row: Any) -> bool:
    """Whether the row's label marks a value of its own (``•``)."""
    return "•" in label_of(row)


# =============================================================================
# Promoted to an inlet: the graph owns the value
# =============================================================================


async def test_an_inlet_row_is_read_only_and_marked(user, ctx, probe):
    probe.promote(PortType.INLET)
    row = await _row(user, ctx, probe)

    assert row.props["data-promoted"] == "true"
    assert row.props["data-promoted-direction"] == "inlet"
    assert row.props["data-hint"]
    assert not takes_input(row)
    assert shown(_read_only_label(row))


async def test_an_unpromoted_row_is_not_marked(user, ctx, probe):
    row = await _row(user, ctx, probe)

    assert "data-promoted" not in row.props
    assert _read_only_label(row) is None
    assert takes_input(row)


async def test_an_inlet_an_edge_drives_stays_read_only_and_its_hint_says_so(
    user, ctx, probe, graph_with_library_system
):
    port_id = probe.promote(PortType.INLET)
    unlinked_hint = (await _row(user, ctx, probe)).props["data-hint"]
    source = make_node(graph_with_library_system, "haybale-testing:node:AddFloatProbeNode")
    make_edge(graph_with_library_system, source.node_id, "result", probe.node.node_id, port_id)

    row = await _row(user, ctx, probe)

    assert not takes_input(row)
    assert row.props["data-hint"]
    assert row.props["data-hint"] != unlinked_hint


async def test_an_inlet_row_greys_reset_and_shows_no_set_mark(user, ctx, probe):
    """The graph owns an inlet's value: a value the field held before is not the row's to reset."""
    probe.bag.persistent_value = 4.0
    probe.promote(PortType.INLET)
    row = await _row(user, ctx, probe)

    assert not enabled(row_menu(row).reset)
    assert not _marked_set(row)


# =============================================================================
# Promoted to an outlet or to config: the setting stays the source of the value
# =============================================================================


@pytest.mark.parametrize("direction", [PortType.OUTLET, PortType.CONFIG], ids=["outlet", "config"])
async def test_an_outlet_or_config_row_keeps_its_widget(user, ctx, probe, direction):
    probe.promote(direction)
    row = await _row(user, ctx, probe)

    assert row.props["data-promoted-direction"] == direction.name.lower()
    assert row.props["data-hint"]
    assert takes_input(row)
    assert _read_only_label(row) is None


@pytest.mark.parametrize("direction", [PortType.OUTLET, PortType.CONFIG], ids=["outlet", "config"])
async def test_an_outlet_or_config_row_with_a_value_of_its_own_keeps_reset_without_the_mark(
    user, ctx, probe, direction
):
    probe.bag.persistent_value = 4.0
    probe.promote(direction)
    row = await _row(user, ctx, probe)

    assert enabled(row_menu(row).reset)
    assert not _marked_set(row)


# =============================================================================
# A value of its own: the • mark and Reset
# =============================================================================


async def test_an_untouched_row_greys_reset_and_shows_no_mark(user, ctx, probe):
    row = await _row(user, ctx, probe)

    assert not enabled(row_menu(row).reset)
    assert not _marked_set(row)


async def test_a_row_with_a_value_of_its_own_enables_reset_and_shows_the_mark(user, ctx, probe):
    probe.bag.persistent_value = 4.0
    row = await _row(user, ctx, probe)

    assert enabled(row_menu(row).reset)
    assert _marked_set(row)


async def test_a_field_promoted_and_demoted_untouched_is_untouched(user, ctx, probe):
    port_id = probe.promote(PortType.INLET)
    assert probe.editor.remove_port(probe.node.node_id, port_id)

    row = await _row(user, ctx, probe)

    assert probe.bag.persistent_value == 1.0
    assert not enabled(row_menu(row).reset)
    assert not _marked_set(row)


async def test_reset_clears_the_mark_in_place_when_the_value_does_not_move(user, ctx, probe):
    """A value of its own equal to the default: the reset moves no value, so no cell event redraws it."""
    probe.bag.persistent_value = 4.0
    probe.bag.persistent_value = 1.0
    row = await _row(user, ctx, probe)
    assert _marked_set(row)

    click(user, row_menu(row).reset)

    assert not _marked_set(row)
    assert not enabled(row_menu(row).reset)


async def test_a_disabled_row_greys_reset_and_keeps_promotion(user, ctx, probe):
    """The lock is on the row's chrome, not on the field's structure."""
    probe.bag.persistent_value = 4.0
    probe.bag._set_ui_state(_FIELD, UiState.DISABLED)
    row = await _row(user, ctx, probe)
    menu = row_menu(row)

    assert not enabled(menu.reset)
    assert enabled(menu.promote["inlet"])
    assert enabled(menu.promote["outlet"])


async def test_the_label_marks_a_value_of_its_own_and_a_promotion(
    user, ctx, probe, graph_with_library_system
):
    """``•`` before the label for a value of its own, ``→`` for a promoted field, never both."""
    plain = label_of(await _row(user, ctx, probe))
    probe.bag.persistent_value = 4.0
    assert label_of(await _row(user, ctx, probe)) == f"• {plain}"

    other = _Probe(
        graph=probe.graph,
        node=make_node(graph_with_library_system, _SETTINGS_NODE).node,
        editor=probe.editor,
        route=probe.route,
    )
    other.promote(PortType.OUTLET)
    assert label_of(await _row(user, ctx, other)) == f"→ {plain}"
    other.bag.persistent_value = 4.0
    assert label_of(await _row(user, ctx, other)) == f"→ {plain}"


# =============================================================================
# The row menu: the one place to promote
# =============================================================================


async def test_an_unpromoted_rows_menu_offers_every_direction_and_reset(user, ctx, probe):
    menu = row_menu(await _row(user, ctx, probe))

    assert menu.entries() == ["promote:inlet", "promote:outlet", "promote:config", "reset"]


async def test_a_promoted_rows_menu_offers_demote_and_reset(user, ctx, probe):
    probe.promote(PortType.INLET)

    menu = row_menu(await _row(user, ctx, probe))

    assert menu.entries() == ["demote", "reset"]


@pytest.mark.parametrize(
    "direction", [PortType.INLET, PortType.OUTLET, PortType.CONFIG], ids=lambda d: d.name
)
async def test_a_promote_entry_promotes_the_field_to_its_direction(user, ctx, probe, direction):
    row = await _row(user, ctx, probe)

    click(user, row_menu(row).promote[direction.name.lower()])

    (port,) = [p for p in probe.node.ports.values() if p.promoted]
    assert port.port_type is direction


async def test_demote_removes_the_port(user, ctx, probe):
    probe.promote(PortType.INLET)
    row = await _row(user, ctx, probe)

    choose(user, row_menu(row).demote)

    assert not is_field_promoted(probe.bag, _FIELD)
    assert not any(p.promoted for p in probe.node.ports.values())


async def test_a_field_promotable_nowhere_offers_reset_only(
    user, ctx, graph_with_library_system, library_system
):
    """``FloatSliderNode``'s style fields are declared ``promotable=Promotable.NONE``."""
    graph = graph_with_library_system
    node: Any = make_node(graph, "haybale-core:node:FloatSliderNode").node
    route = edit_route(Editor(graph, library_system.get_node_factory()))
    form = await draw_form(user, lambda: render_settings(ctx, node.style, route=route))

    assert row_menu(form.row("font_size")).entries() == ["reset"]


class _NodelessBag(Settings):
    """A bag of no node, as a multi-selection's form or a run's settings."""

    gain = setting[FLOAT](0.5)


async def test_a_bag_of_no_node_offers_reset_only(user, ctx, probe):
    bag = _NodelessBag()
    form = await draw_form(user, lambda: render_settings(ctx, bag, route=probe.route))

    assert row_menu(form.row("gain")).entries() == ["reset"]
