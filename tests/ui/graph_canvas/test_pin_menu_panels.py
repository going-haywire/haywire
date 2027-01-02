"""The pin menu: which rows a pin offers, which it greys, and what its Edit Source and Show widget rows hold.

A pin the user added (promoted from a setting, or resolved from an Any pin) can be removed; a pin
the node's author declared cannot, and its Remove row is greyed rather than left out, as are the
value verbs and Show widget, which only a promoted pin offers. Hide is for any pin but a promoted
one, which is hidden by removing it. Edit Source holds the pin's data type, then the widget that
edits it, each a row that reveals its source; a pin with no widget offers its type alone.

A real graph editor (``tests/graph_editor/real_editor.py``) opens the menu as the browser's
right-click on a pin does; the test reads its rows, found by their icons, and clicks them. What the
value verbs write is ``tests/graph_editor/test_context_menu_setting_verbs.py``'s.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.node.promotion import promote_setting
from haywire.core.signals import RevealComponentSource
from haywire.core.types.enums import PortOrigin, PortType, ShowWidgetStrategy
from haywire.ui.components.graph.event_definitions import ContextMenuPortEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _opens_a_submenu
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # declared FLOAT pins, each edited by a number widget
_EXEC = "haybale-testing:node:BenchExecNode"  # declared exec pins, which no widget edits
_SETTINGS = "haybale-testing:node:SettingsProbeNode"
_ANNOTATION = "haywire-core:node:AnnotationNode"  # its slot pins are resolved as they are linked
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}

_REMOVE, _HIDE, _SHOW_WIDGET = hui.icon.delete, hui.icon.hidden, hui.icon.widget
_RESET, _CLEAR = hui.icon.undo, hui.icon.close


def _promoted(entry: Any) -> None:
    """A ``prepare`` promoting a setting of the node to a pin, as a saved graph holds it."""
    (wrapper,) = entry.graph.node_wrappers.values()
    promote_setting(wrapper.node, "example", "optional_with_default", PortType.INLET)


def _linked(entry: Any) -> None:
    """A ``prepare`` linking the first Annotation to the second, which resolves a pin on each."""
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "right_0", second, "left_0")


async def _pin_menu(
    user: Any, studio: Studio, node: str, pin: Any, prepare: Any = None
) -> tuple[OpenGraph, Popup]:
    """Open a graph of ``node``s and right-click a pin of the last, picked by ``pin`` from its ports."""
    nodes = [node, node] if prepare is _linked else [node]
    opened = await open_graph_editor(user, studio, nodes=nodes, prepare=prepare)
    ports = opened.entry.graph.get_node_wrapper(opened.nodes[-1]).node.ports
    pin_id = pin(ports) if callable(pin) else pin
    browser_sends(user, ContextMenuPortEvent(**_AT, nodeId=opened.nodes[-1], portId=pin_id))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return opened, menu


def _of_origin(origin: PortOrigin) -> Any:
    def pick(ports: Any) -> str:
        return next(pid for pid, port in ports.items() if port.origin is origin)

    return pick


def _shown(menu: Popup) -> dict[str, str]:
    """Each row of the menu's own level by icon: ``"on"``, ``"greyed"``, or ``"submenu"``."""
    found: dict[str, str] = {}
    for el in _level(menu):
        state = "submenu" if _opens_a_submenu(el) else "greyed" if "hw-disabled" in el.classes else "on"
        found.setdefault(str(_icon_of(el)), state)
    return found


def _level(within: Any) -> list[Any]:
    """The rows of ``within``'s own level, in order: those no submenu row of it holds."""
    rows = [el for el in within.descendants() if _is_row(el)]
    nested = {id(el) for row in rows if _opens_a_submenu(row) for el in row.descendants() if el is not row}
    return [row for row in rows if id(row) not in nested]


def _submenu_rows(menu: Popup, icon: str) -> list[Any]:
    """The rows inside the submenu the row with ``icon`` opens, in order."""
    (anchor,) = [el for el in _level(menu) if _opens_a_submenu(el) and _icon_of(el) == icon]
    return [el for el in anchor.descendants() if _is_row(el) and el is not anchor]


def _click(user: Any, row: Any) -> None:
    UserInteraction(user, {row}, None).click()


def _reveals(opened: OpenGraph) -> list[str]:
    """The registry keys the session is asked to reveal from now on."""
    heard: list[str] = []
    opened.session.subscribe(RevealComponentSource, lambda signal: heard.append(signal.registry_key))
    return heard


async def test_a_declared_pin_offers_hide_and_greys_what_only_a_pin_the_user_added_offers(
    studio_user, studio
):
    _opened, menu = await _pin_menu(studio_user, studio, _ADD, "value_a")

    shown = _shown(menu)
    assert shown[_HIDE] == "on"
    assert {shown[icon] for icon in (_REMOVE, _RESET, _CLEAR, _SHOW_WIDGET)} == {"greyed"}


async def test_a_promoted_pin_can_be_detached_and_its_widget_shown_but_not_hidden(studio_user, studio):
    """A promoted pin is hidden by detaching it: no Hide row, not even a greyed one."""
    _opened, menu = await _pin_menu(
        studio_user, studio, _SETTINGS, _of_origin(PortOrigin.PROMOTED), _promoted
    )

    shown = _shown(menu)
    assert shown[_REMOVE] == "on"
    assert shown[_SHOW_WIDGET] == "submenu"
    assert _HIDE not in shown


async def test_a_resolved_pin_can_be_removed_and_hidden(studio_user, studio):
    _opened, menu = await _pin_menu(
        studio_user, studio, _ANNOTATION, _of_origin(PortOrigin.RESOLVED), _linked
    )

    shown = _shown(menu)
    assert shown[_REMOVE] == "on"
    assert shown[_HIDE] == "on"


async def test_a_pin_the_node_no_longer_has_opens_no_menu(studio_user, studio, caplog):
    """The browser can still show a pin its node has dropped; its right-click arrives anyway."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])

    with caplog.at_level(logging.ERROR):
        browser_sends(studio_user, ContextMenuPortEvent(**_AT, nodeId=opened.nodes[0], portId="no_such_pin"))

    assert _open_popups(studio_user) == []
    assert opened.session.context.data[EditState].active_port is None
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR], "and nothing went wrong"


async def test_the_verbs_come_first_then_show_widget_then_edit_source(studio_user, studio):
    _opened, menu = await _pin_menu(
        studio_user, studio, _SETTINGS, _of_origin(PortOrigin.PROMOTED), _promoted
    )

    order = [_icon_of(el) for el in _level(menu)]
    assert order.index(_REMOVE) < order.index(_SHOW_WIDGET) < order.index(hui.icon.node_source)


async def test_edit_source_reveals_the_pins_type_then_its_widget(studio_user, studio):
    opened, menu = await _pin_menu(studio_user, studio, _ADD, "value_a")
    port = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.ports["value_a"]
    revealed = _reveals(opened)

    rows = _submenu_rows(menu, hui.icon.node_source)
    assert [_icon_of(row) for row in rows] == [hui.icon.type, hui.icon.widget]
    for row in rows:
        _click(studio_user, row)

    assert revealed == [port.stored_type.class_identity.registry_key, port.widget_key]


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
async def test_edit_source_is_offered_from_admin_on(studio_user, studio, tier, held, offered):
    """Its rows open the Component Source editor, which needs admin (#657): below it, no row at all."""
    tier(held)
    _opened, menu = await _pin_menu(studio_user, studio, _ADD, "value_a")

    assert (hui.icon.node_source in _shown(menu)) is offered


async def test_edit_source_of_a_pin_no_widget_edits_offers_its_type_alone(studio_user, studio):
    _opened, menu = await _pin_menu(studio_user, studio, _EXEC, "exec_in")

    assert [_icon_of(row) for row in _submenu_rows(menu, hui.icon.node_source)] == [hui.icon.type]


async def test_each_show_widget_row_sets_its_own_strategy_and_the_marked_one_is_the_pins(
    studio_user, studio
):
    opened, menu = await _pin_menu(
        studio_user, studio, _SETTINGS, _of_origin(PortOrigin.PROMOTED), _promoted
    )
    port = next(
        p for p in opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.ports.values() if p.promoted
    )
    rows = _submenu_rows(menu, _SHOW_WIDGET)
    (marked,) = [row for row in rows if _icon_of(row) == hui.icon.radio_checked]
    current = port.show_widget

    set_by = []
    for row in rows:
        _click(studio_user, row)
        set_by.append(port.show_widget)

    assert len(set_by) == len(ShowWidgetStrategy)
    assert set(set_by) == set(ShowWidgetStrategy), "one row per strategy"
    assert set_by[rows.index(marked)] is current
