"""ArrayWidget: a list editor that draws each item with the item type's own widget.

The expected behaviour is the widget's docstring. Delegation is the design, as for
``OptionalWidget``: the widget never names an item type; each row is the item type's declared
widget. Add appends the item type's default; a row is dragged by its grip and removed by its
cross. The widgets are the ones the loaded libraries register (``library_system``). The browser
half (the real drag) is in ``tests/ui/harness/test_list_widget.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.elements.sortable.sortable import Sortable
from nicegui.testing import User

from haybale_core.types import ARRAY
from haybale_core.widgets.array_widget import ArrayWidget
from haybale_testing.types.test_types import TEST_STRING
from haywire.barn.builtin.types import FLOAT, INT, STRING
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget.on_page import click, draw, draw_read_only, inside, only, send, type_text

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def array(library_system: Any) -> Callable[..., DataPort]:
    """``array(item_cls, items, properties)``: an ``ARRAY[item_cls]`` inlet holding ``items``.

    Built from its declaration, as a node's ``init`` adds it; ``properties`` are ArrayWidget's.
    """

    def make(item_cls: Any, items: list[Any], properties: dict[str, Any] | None = None) -> DataPort:
        wrapper: Any = ARRAY  # item_cls is a runtime value, not a type expression
        config = {"widget_config": {"properties": properties}} if properties else {}
        spec = wrapper[item_cls].as_inlet("items", **config)
        port = DataPort.from_spec(spec, library_system.get_type_registry(), cast(Any, None), cast(Any, None))
        port.set_value(list(items))
        return port

    return make


def _rows(widget: ArrayWidget) -> list[ui.row]:
    return inside(widget, ui.row, data_array_row=...)


def _shown(widget: ArrayWidget) -> list[Any]:
    """The value each row shows, in order."""
    values = []
    for row in _rows(widget):
        (field,) = [el for el in row.descendants() if isinstance(el, (ui.input, NumberDrag))]
        values.append(field.value)
    return values


def _add(user: User, widget: ArrayWidget) -> None:
    click(user, only(widget, ui.button, data_array_add=...))


def _remove(user: User, widget: ArrayWidget, index: int) -> None:
    click(user, only(widget, ui.button, data_array_remove=str(index)))


def _drop(user: User, widget: ArrayWidget, old: int, new: int) -> None:
    """End a drag of row ``old`` at ``new``, as SortableJS reports it once it has moved the row."""
    row = _rows(widget)[old]
    box = row.parent_slot.parent if row.parent_slot is not None else None
    assert box is not None
    args = {"item_id": row.id, "from_id": box.id, "to_id": box.id, "old_index": old, "new_index": new}
    send(user, box, "sortend", args)


@pytest.mark.parametrize(
    ("item_cls", "items", "kind"),
    [(STRING, ["a", "b"], ui.input), (INT, [1, 2, 3], NumberDrag), (FLOAT, [0.5], NumberDrag)],
    ids=["string", "int", "float"],
)
async def test_each_item_is_drawn_by_its_types_widget(
    user: User, array: Callable[..., DataPort], item_cls: Any, items: list[Any], kind: type[ui.element]
) -> None:
    widget = await draw(user, lambda: ArrayWidget(array(item_cls, items)))

    assert len(inside(widget, kind)) == len(items)
    assert _shown(widget) == items


async def test_an_int_row_edits_whole_numbers(user: User, array: Callable[..., DataPort]) -> None:
    port = array(INT, [1, 2])
    widget = await draw(user, lambda: ArrayWidget(port))
    drag = inside(widget, NumberDrag)[0]
    assert (drag.props["precision"], drag.props["step"]) == (0, 1)

    send(user, drag, "update:modelValue", 4.0)

    assert port.get_value() == [4, 2]
    assert type(port.get_value()[0]) is int


async def test_a_row_edit_writes_its_item_and_keeps_the_rows(
    user: User, array: Callable[..., DataPort]
) -> None:
    port = array(STRING, ["a", "b"])
    widget = await draw(user, lambda: ArrayWidget(port))
    rows = _rows(widget)

    type_text(user, inside(widget, ui.input)[1], "B")

    assert port.get_value() == ["a", "B"]
    assert _rows(widget) == rows
    assert _shown(widget) == ["a", "B"]


@pytest.mark.parametrize(
    ("item_cls", "items", "default"),
    [(STRING, ["a"], ""), (INT, [1], 0), (FLOAT, [1.5], 0.0)],
    ids=["string", "int", "float"],
)
async def test_add_appends_the_item_types_default(
    user: User, array: Callable[..., DataPort], item_cls: Any, items: list[Any], default: Any
) -> None:
    port = array(item_cls, items)
    widget = await draw(user, lambda: ArrayWidget(port))

    _add(user, widget)

    assert port.get_value() == [*items, default]
    assert type(port.get_value()[-1]) is type(default)
    assert _shown(widget) == [*items, default]


async def test_the_cross_removes_its_row(user: User, array: Callable[..., DataPort]) -> None:
    port = array(STRING, ["a", "b", "c"])
    widget = await draw(user, lambda: ArrayWidget(port))

    _remove(user, widget, 1)

    assert port.get_value() == ["a", "c"]
    assert _shown(widget) == ["a", "c"]


async def test_a_drop_moves_one_item_and_redraws_the_rows(
    user: User, array: Callable[..., DataPort]
) -> None:
    """SortableJS has already moved the dragged row, and each row reads a fixed index."""
    port = array(STRING, ["a", "b", "c"])
    widget = await draw(user, lambda: ArrayWidget(port))
    old_rows = _rows(widget)

    _drop(user, widget, 0, 2)

    assert port.get_value() == ["b", "c", "a"]
    assert _shown(widget) == ["b", "c", "a"]
    assert all(row.is_deleted for row in old_rows)


@pytest.mark.parametrize(("old", "new"), [(1, 1), (0, 5)], ids=["in-place", "out-of-range"])
async def test_a_drop_that_moves_nothing_writes_nothing(
    user: User, array: Callable[..., DataPort], old: int, new: int
) -> None:
    port = array(STRING, ["a", "b"])
    widget = await draw(user, lambda: ArrayWidget(port))
    writes: list[object] = []
    port.data.on_changed += writes.append

    _drop(user, widget, old, new)

    assert writes == []
    assert port.get_value() == ["a", "b"]


async def test_a_refused_drop_redraws_the_lists_order(
    user: User, array: Callable[..., DataPort], library_system: Any
) -> None:
    """The drop left the rows in the dragged order; the list still holds the old one."""
    port = array(STRING, ["a", "b"])
    widget = await draw_read_only(user, library_system, ArrayWidget, port)
    old_rows = _rows(widget)

    _drop(user, widget, 0, 1)

    assert port.get_value() == ["a", "b"]
    assert _shown(widget) == ["a", "b"]
    assert all(row.is_deleted for row in old_rows)


async def test_a_refused_row_edit_shows_the_item_again(
    user: User, array: Callable[..., DataPort], library_system: Any
) -> None:
    port = array(STRING, ["a", "b"])
    widget = await draw_read_only(user, library_system, ArrayWidget, port)

    type_text(user, inside(widget, ui.input)[1], "B")

    assert port.get_value() == ["a", "b"]
    assert _shown(widget) == ["a", "b"]


async def test_a_refused_add_keeps_the_rows(
    user: User, array: Callable[..., DataPort], library_system: Any
) -> None:
    port = array(STRING, ["a"])
    widget = await draw_read_only(user, library_system, ArrayWidget, port)

    _add(user, widget)

    assert port.get_value() == ["a"]
    assert _shown(widget) == ["a"]


async def test_each_row_has_a_grip_the_list_drags_and_the_canvas_leaves_alone(
    user: User, array: Callable[..., DataPort]
) -> None:
    """The canvas drags a node by ``.drag-handle`` and leaves an element marked ``data-interactive``."""
    widget = await draw(user, lambda: ArrayWidget(array(STRING, ["a", "b", "c"])))

    grips = inside(widget, ui.icon, data_array_grip=...)
    assert len(grips) == 3
    for grip in grips:
        assert "drag-handle" not in grip.classes
        assert grip.props["data-interactive"] == "true"
    box = _rows(widget)[0].parent_slot.parent  # type: ignore[union-attr]
    (sortable,) = [
        el
        for el in box.client.elements.values()
        if isinstance(el, Sortable) and el.props["element-id"] == box.html_id
    ]
    (grip_class,) = [c for c in grips[0].classes if f".{c}" == sortable.options["handle"]]
    assert all(grip_class in grip.classes for grip in grips)


async def test_a_change_of_the_count_from_elsewhere_redraws_the_rows(
    user: User, array: Callable[..., DataPort]
) -> None:
    """An undo or a reset arrives outside any page's context."""
    port = array(STRING, ["a", "b", "c"])
    widget = await draw(user, lambda: ArrayWidget(port))

    port.set_value(["x"])

    assert _shown(widget) == ["x"]


async def test_a_change_of_the_items_from_elsewhere_is_shown_in_the_same_rows(
    user: User, array: Callable[..., DataPort]
) -> None:
    """An undo of a row edit: the count stays, so the rows stay and each shows its item anew."""
    port = array(STRING, ["a", "b"])
    widget = await draw(user, lambda: ArrayWidget(port))
    rows = _rows(widget)

    port.set_value(["x", "y"])

    assert _shown(widget) == ["x", "y"]
    assert _rows(widget) == rows


async def test_two_widgets_on_one_list_both_follow_a_change_of_the_count(
    user: User, array: Callable[..., DataPort]
) -> None:
    """The panel and the card can show the same list; one redrawing must not make the other miss it."""
    port = array(STRING, ["a", "b"])
    shown: list[ArrayWidget] = []

    @ui.page("/")
    def page() -> None:
        shown.extend([ArrayWidget(port), ArrayWidget(port)])
        for widget in shown:
            widget.render()

    await user.open("/")
    first, second = shown

    _add(user, first)
    assert len(_rows(first)) == len(_rows(second)) == 3

    port.set_value(["z"])
    assert _shown(first) == _shown(second) == ["z"]


async def test_a_redraw_releases_the_old_rows(user: User, array: Callable[..., DataPort]) -> None:
    port = array(STRING, ["a", "b"])
    widget = await draw(user, lambda: ArrayWidget(port))
    listening = port.data.on_changed.handler_size

    _add(user, widget)
    _remove(user, widget, 0)

    assert port.data.on_changed.handler_size == listening


async def test_the_item_config_reaches_every_row(user: User, array: Callable[..., DataPort]) -> None:
    """``item``: commit-mode rows write only on Enter or blur."""
    port = array(STRING, ["a", "b"], {"item": {"commit": True}})
    widget = await draw(user, lambda: ArrayWidget(port))

    for index in range(2):
        field = inside(widget, ui.input)[index]
        type_text(user, field, f"typed{index}")
        assert port.get_value()[index] == ["a", "b"][index], "nothing is written while typing"
        send(user, field, "keydown.enter")
    assert port.get_value() == ["typed0", "typed1"]


async def test_an_item_type_without_a_widget_shows_the_count(
    user: User, array: Callable[..., DataPort]
) -> None:
    port = array(TEST_STRING, ["a", "b"])
    widget = await draw(user, lambda: ArrayWidget(port))
    assert _rows(widget) == []
    assert inside(widget, ui.button) == []
    assert "2" in only(widget, ui.label).text

    port.set_value(["a", "b", "c"])

    assert "3" in only(widget, ui.label).text


async def test_a_linked_list_refuses_every_edit(user: User, graph_with_library_system: Any) -> None:
    from haywire.core.node.promotion import promote_setting
    from haywire.core.types.enums import PortType

    graph = graph_with_library_system
    src = graph.create_node_wrapper("haybale-testing:node:SettingsProbeNode", position=(0, 0))
    sink = graph.create_node_wrapper("haybale-testing:node:SettingsProbeNode", position=(200, 0))
    for wrapper, direction in ((src, PortType.OUTLET), (sink, PortType.INLET)):
        promote_setting(wrapper.node, "example", "example_string_list", direction=direction)
    pid = type(sink.node.example).__dict__["example_string_list"].storage_key
    assert graph.create_edge_wrapper(src.node_id, pid, sink.node_id, pid) is not None
    src.node.example.example_string_list = ["L1", "L2"]
    port = sink.node.ports[pid]
    port.resolve_dirty_data()
    own = list(port.data.get_own_value())
    widget = await draw(user, lambda: ArrayWidget(port))
    assert _shown(widget) == ["L1", "L2"]

    type_text(user, inside(widget, ui.input)[0], "edited")
    _add(user, widget)
    _remove(user, widget, 0)
    _drop(user, widget, 0, 1)

    assert port.get_value() == ["L1", "L2"]
    assert port.data.get_own_value() == own
    assert _shown(widget) == ["L1", "L2"]
