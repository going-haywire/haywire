"""FoldWidget: the fold's header, whose click opens or closes the fold (its docstring).

The triangle points down while the fold is open and the checkbox shows the same state; the
triangle alone carries the tooltip. The write through a card's edit route, and its refusal in
view, are in ``tests/graph_editor/test_fold_toggle_route.py``.
"""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import FOLD
from haywire.barn.builtin.widgets.fold_widget import FoldWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from haywire.ui import elements as hui
from haywire.ui.hover_tip import TIP_ATTR
from tests.ui.widget.on_page import click, draw, inside, only, root

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port(is_open: bool) -> DataPort:
    port = DataPort(
        registry_id="solver",
        registry_key=FOLD.class_identity.registry_key,
        label="Solver",
        id="solver",
        type_cls=FOLD,
        port_type=PortType.CONFIG,
        widget_config={"properties": {"text": "Solver", "description": "How the solver runs"}},
    )
    port.set_value(is_open)
    return port


def _icons(widget: FoldWidget) -> list[str]:
    return [el.props["name"] for el in inside(widget, ui.icon)]


async def test_the_header_shows_the_label_and_a_closed_fold(user: User) -> None:
    widget = await draw(user, lambda: FoldWidget(_port(False)))

    assert only(widget, ui.label).text == "Solver"
    assert _icons(widget) == [hui.icon.fold_closed, hui.icon.unchecked]


@pytest.mark.parametrize(
    ("was_open", "icons"),
    [
        (True, [hui.icon.fold_closed, hui.icon.unchecked]),
        (False, [hui.icon.fold_open, hui.icon.checked]),
    ],
)
async def test_a_click_writes_the_opposite_state_and_the_header_shows_it(
    user: User, was_open: bool, icons: list[str]
) -> None:
    port = _port(was_open)
    widget = await draw(user, lambda: FoldWidget(port))

    click(user, root(widget))

    assert port.get_value() is (not was_open)
    assert _icons(widget) == icons


async def test_only_the_triangle_carries_the_tooltip(user: User) -> None:
    """A tooltip trigger must be small (``add_pin_tooltip``): the whole header would cover the row."""
    widget = await draw(user, lambda: FoldWidget(_port(True)))

    (tipped,) = [el for el in inside(widget, ui.element) if TIP_ATTR in el.props]
    assert isinstance(tipped, ui.icon)
    assert tipped.props["name"] == hui.icon.fold_open
