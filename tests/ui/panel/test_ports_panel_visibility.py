"""The Ports panel's eye hides and shows a port's row on the node card; its name carries the pin's hover tip.

The expected behaviour is ``NodePortsPanel``'s docstrings (``_render_visibility``, ``_toggle_hidden``,
``_render_port_header``, with core's ``own_description``) and ``Editor.set_port_hidden``'s:

- the eye flips the port's ``hidden`` as one undo step, and shows the state it set: open while the
  row shows, closed while it is hidden (two flips in a row may share one step: the history groups
  edits close in time, ``UndoConfig``);
- a port promoted from a setting is hidden by demoting it, so its eye is greyed and takes no click;
- the name's hover tip names the port's id, and carries the description its node wrote for it,
  never the one its type gives every port of that type.

A real graph editor holds the node, and the session's real Properties editor beside it shows its
Ports tab (``test_ports_panel_reorder.ports_tab``). A test clicks the eye as the user does and
reads the port, the undo history and what the tab shows.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.types.enums import PortType
from haywire.ui.hover_tip import TIP_ATTR, TIP_DESC_ATTR
from tests.ui.panel.test_ports_panel_reorder import ADD, PortsTab, ports_tab
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"
_METADATA_INFO = "haywire-core:node:MetadataInfoNode"  # its inlet "carrier" says "The value to list"


def _name(tab: PortsTab, port_id: str) -> ui.element:
    (name,) = [el for el in tab.section.descendants() if el.props.get(TIP_ATTR) == port_id]
    return name


def _eyes(tab: PortsTab, port_id: str) -> list[ui.element]:
    """The eyes on ``port_id``'s row, live (a button) or greyed (an icon)."""
    slot = _name(tab, port_id).parent_slot
    assert slot is not None
    header = slot.parent
    eye_icons = (hui.icon.shown, hui.icon.hidden)
    return [
        el
        for el in header.descendants()
        if (isinstance(el, ui.button) and el.props.get("icon") in eye_icons)
        or (isinstance(el, ui.icon) and el.props.get("name") in eye_icons)
    ]


def _hide_first(entry: Any) -> None:
    """A ``prepare`` hiding the adder's first inlet, as a graph whose file saved it hidden."""
    (wrapper,) = entry.graph.node_wrappers.values()
    assert entry.editor.set_port_hidden(wrapper.node_id, "value_a", True)


def _promote_float(entry: Any) -> None:
    """A ``prepare`` promoting the probe's ``example_float`` setting to an inlet."""
    (wrapper,) = entry.graph.node_wrappers.values()
    assert entry.editor.promote_setting(wrapper.node_id, "example", "example_float", PortType.INLET)


async def test_the_eye_hides_the_port_in_one_undo_step(user, studio):
    tab = await ports_tab(user, studio, ADD)
    port = tab.node.ports["value_a"]
    (eye,) = _eyes(tab, "value_a")
    assert eye.props["icon"] == hui.icon.shown

    click(user, eye)

    assert port.hidden is True
    assert eye.props["icon"] == hui.icon.hidden
    editor = tab.opened.entry.editor
    assert editor.undo()
    assert port.hidden is False
    assert not editor.can_undo()


async def test_the_eye_of_a_hidden_port_shows_it_again(user, studio):
    tab = await ports_tab(user, studio, ADD, prepare=_hide_first)
    port = tab.node.ports["value_a"]
    (eye,) = _eyes(tab, "value_a")

    click(user, eye)

    assert port.hidden is False
    assert eye.props["icon"] == hui.icon.shown


async def test_a_hidden_port_shows_the_closed_eye(user, studio):
    tab = await ports_tab(user, studio, ADD, prepare=_hide_first)

    (eye,) = _eyes(tab, "value_a")

    assert eye.props["icon"] == hui.icon.hidden


async def test_a_promoted_ports_eye_is_greyed_and_takes_no_click(user, studio):
    tab = await ports_tab(user, studio, _SETTINGS_NODE, prepare=_promote_float)
    (promoted,) = [pid for pid, p in tab.node.ports.items() if p.promoted]

    (eye,) = _eyes(tab, promoted)

    assert isinstance(eye, ui.icon), "an icon, not a button"
    assert "opacity-40" in eye.classes
    assert tab.node.ports[promoted].hidden is False


async def test_the_name_carries_the_ports_id_and_its_own_description(user, studio):
    tab = await ports_tab(user, studio, _METADATA_INFO)

    name = _name(tab, "carrier")

    assert name.props[TIP_DESC_ATTR] == "The value to list"


async def test_the_name_leaves_out_the_description_a_port_takes_from_its_type(user, studio):
    """Every port of a type would repeat the type's description: noise, not documentation."""
    tab = await ports_tab(user, studio, ADD)
    port = tab.node.ports["value_a"]
    assert port.description, "the port carries its type's description"

    assert TIP_DESC_ATTR not in _name(tab, "value_a").props
