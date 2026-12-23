"""A settings form drawn with an edit route writes through it, and refuses below level mode edit.

The expected behaviour is ``render_settings``'s and ``EditRoute``'s docstrings: every edit, reset and
set-to-none goes through the route, needing level mode ``EDIT``, which the route reads at every write,
so a row drawn in any mode refuses once the mode is below edit and shows the value again. Promotion
needs the route's editor. A write marks the graph unsaved only when it changed what the field
stores. With no route, rows write the bag directly and offer no promotion.

The form is drawn on a page for a real ``SettingsProbeNode`` in a real graph, through a real
``EditRoute`` over a real ``Editor``; a test edits a field as the browser sends a new value, or
clicks a row menu's entry, and reads the bag and the graph's validation batches.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import FLOAT, INT, OPTIONAL
from haywire.core.access import LevelMode
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.editor import Editor
from haywire.core.session.context import SessionContext
from haywire.core.settings import Settings, setting
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.panel.render_utils import render_settings
from tests.conftest import make_node
from tests.ui.panel.on_form import Form, choose, draw_form, row_menu, takes_input
from tests.ui.widget.on_page import click, send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"


class _GateSettings(Settings):
    """A bag of no node: a route writes it directly, as a multi-selection's form."""

    gain = setting[FLOAT](1.0, label="Gain")
    count = setting[OPTIONAL[INT]](3, label="Count")


class _Level:
    """A level whose mode a test changes, and the route over its editor."""

    def __init__(self, editor: Editor) -> None:
        self.mode = LevelMode.EDIT
        self.route = EditRoute(lambda: editor, lambda: self.mode)


class _Saves:
    """The graph's validation batches from now on: what the studio marks the document unsaved by."""

    def __init__(self, graph: BaseGraph) -> None:
        self.batches: list[Any] = []
        graph.subscribe_to_validation(self.batches.append)

    @property
    def unsaved(self) -> bool:
        """Whether a batch since then changed what a save records (``ValidationResult.requires_save``)."""
        return any(batch.requires_save() for batch in self.batches)


@pytest.fixture
def level(graph_with_library_system: BaseGraph, library_system: Any) -> _Level:
    return _Level(Editor(graph_with_library_system, library_system.get_node_factory()))


@pytest.fixture
def bag(graph_with_library_system: BaseGraph) -> Any:
    """The ``example`` bag of a ``SettingsProbeNode`` in the graph."""
    node: Any = make_node(graph_with_library_system, _SETTINGS_NODE).node
    return node.example


async def _form(user: User, ctx: SessionContext, bag: Any, route: EditRoute | None) -> Form:
    return await draw_form(user, lambda: render_settings(ctx, bag, route=route))


def _drag(form: Form, field: str) -> NumberDrag:
    """The number field of ``field``'s row."""
    (drag,) = [el for el in form.row(field).descendants() if isinstance(el, NumberDrag)]
    return drag


def _edit(user: User, form: Form, field: str, value: float) -> None:
    """Set ``field``'s number field to ``value`` as the browser does once the user typed or dragged it."""
    send(user, _drag(form, field), "update:modelValue", value)


# =============================================================================
# Below level mode edit, a write is refused
# =============================================================================


async def test_a_row_drawn_below_edit_refuses_its_widgets_edit_and_shows_the_value_again(
    user, ctx, level, bag, graph_with_library_system
):
    level.mode = LevelMode.OPERATE
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    _edit(user, form, "persistent_value", 5.0)

    assert bag.persistent_value == 1.0
    assert _drag(form, "persistent_value").value == 1.0
    assert not saves.unsaved


async def test_a_row_drawn_before_the_lock_refuses_its_widgets_edit_and_shows_the_value_again(
    user, ctx, level, bag, graph_with_library_system
):
    """The route reads the mode at the write, not at the draw."""
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    level.mode = LevelMode.OPERATE
    _edit(user, form, "persistent_value", 5.0)

    assert bag.persistent_value == 1.0
    assert _drag(form, "persistent_value").value == 1.0
    assert not saves.unsaved


async def test_a_row_drawn_in_edit_takes_input(user, ctx, level):
    form = await _form(user, ctx, _GateSettings(), level.route)

    assert takes_input(form.row("gain"))


async def test_a_refused_reset_leaves_the_value(user, ctx, level, bag, graph_with_library_system):
    bag.persistent_value = 4.0
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    level.mode = LevelMode.OPERATE
    click(user, row_menu(form.row("persistent_value")).reset)

    assert bag.persistent_value == 4.0
    assert not saves.unsaved


async def test_a_refused_set_to_none_leaves_the_value(user, ctx, level):
    gate = _GateSettings()
    form = await _form(user, ctx, gate, level.route)

    level.mode = LevelMode.OPERATE
    choose(user, row_menu(form.row("count")).none)

    assert gate.count == 3


# =============================================================================
# A write that lands marks the graph unsaved only when it changed what the field stores
# =============================================================================


async def test_a_rows_edit_lands_and_marks_the_graph_unsaved(
    user, ctx, level, bag, graph_with_library_system
):
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    _edit(user, form, "persistent_value", 5.0)

    assert bag.persistent_value == 5.0
    assert saves.unsaved


async def test_an_edit_to_the_value_the_field_holds_marks_nothing(
    user, ctx, level, bag, graph_with_library_system
):
    """A row echoing the value it shows (an update from elsewhere) must not write it back."""
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    _edit(user, form, "persistent_value", 1.0)

    assert not saves.unsaved


async def test_set_to_none_on_an_absent_value_marks_nothing(
    user, ctx, level, bag, graph_with_library_system
):
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    choose(user, row_menu(form.row("optional_int")).none)

    assert bag.optional_int is None
    assert not saves.unsaved


async def test_set_to_none_on_a_value_marks_the_graph_unsaved(
    user, ctx, level, bag, graph_with_library_system
):
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    choose(user, row_menu(form.row("optional_with_default")).none)

    assert bag.optional_with_default is None
    assert saves.unsaved


async def test_resetting_a_field_with_no_value_of_its_own_marks_nothing(
    user, ctx, level, bag, graph_with_library_system
):
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    click(user, row_menu(form.row("persistent_value")).reset)

    assert bag.persistent_value == 1.0
    assert not saves.unsaved


async def test_resetting_a_value_of_its_own_equal_to_the_default_marks_the_graph_unsaved(
    user, ctx, level, bag, graph_with_library_system
):
    """The value doesn't move, but the field no longer holds one of its own, which a save records."""
    bag.persistent_value = 4.0
    bag.persistent_value = 1.0
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    click(user, row_menu(form.row("persistent_value")).reset)

    assert not row_menu(form.row("persistent_value")).reset.enabled  # nothing of its own left to reset
    assert saves.unsaved


async def test_an_accepted_reset_restores_the_default_and_marks_the_graph_unsaved(
    user, ctx, level, bag, graph_with_library_system
):
    bag.persistent_value = 4.0
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    click(user, row_menu(form.row("persistent_value")).reset)

    assert bag.persistent_value == 1.0
    assert saves.unsaved


async def test_a_graph_settings_row_marks_the_graph_unsaved(user, ctx, level, graph_with_library_system):
    """The graph's own bag has no node: its write marks the graph itself."""
    props = graph_with_library_system.props
    form = await _form(user, ctx, props, level.route)
    saves = _Saves(graph_with_library_system)
    (switch,) = [el for el in form.row("open_locked").descendants() if isinstance(el, ui.switch)]

    send(user, switch, "update:modelValue", not props.open_locked)

    assert saves.unsaved


async def test_a_value_the_validator_rejects_shows_an_error_and_marks_nothing(
    user, ctx, level, bag, graph_with_library_system
):
    """``even_int`` takes only even numbers."""
    form = await _form(user, ctx, bag, level.route)
    saves = _Saves(graph_with_library_system)

    _edit(user, form, "even_int", 7)

    (error,) = form.errors()
    assert "7" in error  # the refused value, a fact the message carries (CS-V6)
    assert bag.even_int == 4
    assert not saves.unsaved


# =============================================================================
# Without a route
# =============================================================================


async def test_without_a_route_a_rows_edit_and_reset_write_the_bag(user, ctx):
    gate = _GateSettings()
    form = await _form(user, ctx, gate, None)

    _edit(user, form, "gain", 5.0)
    assert gate.gain == 5.0

    click(user, row_menu(form.row("gain")).reset)
    assert gate.gain == 1.0


async def test_without_a_route_rows_offer_no_promotion(user, ctx, bag):
    form = await _form(user, ctx, bag, None)

    menu = row_menu(form.row("persistent_value"))

    assert menu.promote == {}
    assert menu.reset is not None


# =============================================================================
# Promotion is a structure edit: it needs the route's editor
# =============================================================================


def _promoted(bag: Any) -> bool:
    """Whether ``persistent_value`` is promoted: its node has the port it promotes to."""
    from haywire.core.node.promotion import is_field_promoted

    return is_field_promoted(bag, "persistent_value")


async def test_promotion_in_edit_adds_the_port(user, ctx, level, bag):
    form = await _form(user, ctx, bag, level.route)

    click(user, row_menu(form.row("persistent_value")).promote["inlet"])

    assert _promoted(bag)


async def test_a_row_drawn_below_edit_promotes_nothing(user, ctx, level, bag):
    level.mode = LevelMode.OPERATE
    form = await _form(user, ctx, bag, level.route)

    click(user, row_menu(form.row("persistent_value")).promote["inlet"])

    assert not _promoted(bag)


async def test_a_promotion_entry_drawn_in_edit_promotes_nothing_once_the_mode_drops(user, ctx, level, bag):
    form = await _form(user, ctx, bag, level.route)
    inlet = row_menu(form.row("persistent_value")).promote["inlet"]

    level.mode = LevelMode.OPERATE
    click(user, inlet)

    assert not _promoted(bag)
