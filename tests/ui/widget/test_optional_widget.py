"""OptionalWidget: an ``OPTIONAL[T]`` field, shown as T's own widget or as an absence cell.

The expected behaviour is the widget's docstring. The delegation is the whole design: the widget
never names an element type, it draws the one the element type declares. So the cases that
matter are element types it was never written against: a number, a switch, a select, and a
vector whose widget draws its length only from the ``vec_meta`` the wrapper's identity carries.

The widgets are the ones the loaded libraries register (``library_system``), as in the studio.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User

from haybale_testing.types.test_types import TEST_INT
from haywire.barn.builtin.types import BOOL, CHOICES, FLOAT, INT, OPTIONAL, VEC2I
from haywire.barn.builtin.widgets.optional_widget import OptionalWidget
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.widget.factory import WidgetFactory
from tests.ui.widget.on_page import click, draw, inside, only, root, send, shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def optional(library_system: Any) -> Callable[..., DataPort]:
    """``optional(element_cls, value, properties)``: an ``OPTIONAL[element_cls]`` inlet.

    Built from its declaration, as a node's ``init`` adds it: the declaration merges the wrapper
    identity's widget config (the element's ``vec_meta`` among it) with the port's own
    ``properties``. The loaded libraries register every element type's widget.
    """

    def make(element_cls: Any, value: Any = None, properties: dict[str, Any] | None = None) -> DataPort:
        wrapper: Any = OPTIONAL  # element_cls is a runtime value, not a type expression
        config = {"widget_config": {"properties": properties}} if properties else {}
        spec = wrapper[element_cls].as_inlet("opt", **config)
        port = DataPort.from_spec(spec, library_system.get_type_registry(), cast(Any, None), cast(Any, None))
        port.set_value(value)
        return port

    return make


def _none_cell(widget: OptionalWidget) -> ui.element:
    (cell,) = [el for el in inside(widget, ui.element) if "hw-optional-none" in el.classes]
    return cell


@pytest.mark.parametrize(
    ("element_cls", "value", "kind", "count"),
    [
        (INT, 3, NumberDrag, 1),
        (FLOAT, 0.5, NumberDrag, 1),
        (BOOL, True, ui.switch, 1),
        (CHOICES, "a", ui.select, 1),
        (VEC2I, [4, 8], NumberDrag, 2),  # two components: the length VEC2I's vec_meta declares
    ],
    ids=["int", "float", "bool", "choices", "vec2i"],
)
async def test_a_present_value_is_shown_by_the_element_types_own_widget(
    user: User,
    optional: Callable[..., DataPort],
    element_cls: Any,
    value: Any,
    kind: type[ui.element],
    count: int,
) -> None:
    widget = await draw(user, lambda: OptionalWidget(optional(element_cls, value)))

    drawn = [el for el in inside(widget, kind) if shown(el)]
    assert len(drawn) == count
    assert not shown(_none_cell(widget))


async def test_an_element_type_without_a_widget_shows_the_value_as_text(
    user: User, optional: Callable[..., DataPort]
) -> None:
    """A missing widget never leaves a blank cell, as the panel's own fallback does."""
    widget = await draw(user, lambda: OptionalWidget(optional(TEST_INT, 3)))

    assert [el.text for el in inside(widget, ui.label) if shown(el)] == ["3"]


async def test_an_absent_value_hides_the_element_widget_behind_a_none_cell(
    user: User, optional: Callable[..., DataPort]
) -> None:
    """A cleared cell holds ``None``, which a number widget would show as a lying ``0``."""
    widget = await draw(user, lambda: OptionalWidget(optional(INT, None)))

    assert shown(_none_cell(widget))
    assert not shown(only(widget, NumberDrag))


async def test_the_shown_state_follows_the_value(user: User, optional: Callable[..., DataPort]) -> None:
    port = optional(INT, 5)
    widget = await draw(user, lambda: OptionalWidget(port))
    drag = only(widget, NumberDrag)

    port.set_value(None)
    assert shown(_none_cell(widget))
    assert not shown(drag)

    port.set_value(7)
    assert not shown(_none_cell(widget))
    assert shown(drag)
    assert drag.value == 7


async def test_the_none_cell_is_framed_and_carries_a_visible_action_icon(
    user: User, optional: Callable[..., DataPort]
) -> None:
    """Framed like a value widget, so the column does not jump; the icon makes it read as a control."""
    widget = await draw(user, lambda: OptionalWidget(optional(INT, None)))

    icons = [el for el in _none_cell(widget).descendants() if isinstance(el, ui.icon)]
    assert [el for el in icons if "hw-optional-none__action" in el.classes and shown(el)]


async def test_the_widget_offers_no_clear_of_its_own(user: User, optional: Callable[..., DataPort]) -> None:
    """Entering absence is the row menu's ("Reset to default", "Set to none"), not the widget's."""
    widget = await draw(user, lambda: OptionalWidget(optional(INT, 5)))

    assert inside(widget, ui.button) == []


@pytest.mark.parametrize(
    ("properties", "restored"),
    [(None, 0), ({"restore": 42}, 42)],
    ids=["element-default", "declared-restore"],
)
async def test_clicking_the_none_cell_enters_the_restore_value(
    user: User, optional: Callable[..., DataPort], properties: dict[str, Any] | None, restored: int
) -> None:
    port = optional(INT, None, properties)
    widget = await draw(user, lambda: OptionalWidget(port))

    click(user, _none_cell(widget))

    assert port.get_value() == restored
    assert shown(only(widget, NumberDrag))
    assert only(widget, NumberDrag).value == restored


async def test_the_restore_value_is_the_same_every_time(
    user: User, optional: Callable[..., DataPort]
) -> None:
    """Not the last value: a remembered value dies on every panel redraw."""
    port = optional(INT, None, {"restore": 42})
    widget = await draw(user, lambda: OptionalWidget(port))
    port.set_value(9)
    port.set_value(None)

    click(user, _none_cell(widget))

    assert port.get_value() == 42


async def test_the_hidden_element_widget_holds_the_restore_value_not_none(
    user: User, optional: Callable[..., DataPort]
) -> None:
    widget = await draw(user, lambda: OptionalWidget(optional(INT, None, {"restore": 42})))

    assert only(widget, NumberDrag).value == 42


async def test_an_edit_in_the_element_widget_writes_the_field(
    user: User, optional: Callable[..., DataPort]
) -> None:
    port = optional(INT, 5)
    widget = await draw(user, lambda: OptionalWidget(port))

    send(user, only(widget, NumberDrag), "update:modelValue", 8)

    assert port.get_value() == 8


async def test_a_refused_edit_in_the_element_widget_shows_the_value_again(
    user: User, optional: Callable[..., DataPort], library_system: Any
) -> None:
    """The element widget writes through the outer model, so the host's refusal reaches it.

    The factory draws a port with no edit route read-only, as a card does at a level with no
    route (``WidgetFactory.render_widget``).
    """
    port = optional(INT, 5)
    factory = library_system.injector.get(WidgetFactory)
    holder: dict[str, Any] = {}

    @ui.page("/")
    def page() -> None:
        holder["widget"], _element = factory.render_widget(
            OptionalWidget.class_identity.registry_key, port, "n1", route=None
        )

    await user.open("/")
    drag = only(holder["widget"], NumberDrag)

    send(user, drag, "update:modelValue", 7)

    assert port.get_value() == 5
    assert drag.value == 5


async def test_removing_the_widget_releases_the_element_widget_too(
    user: User, optional: Callable[..., DataPort]
) -> None:
    port = optional(INT, 5)
    listening = port.data.on_changed.handler_size
    widget = await draw(user, lambda: OptionalWidget(port))
    assert port.data.on_changed.handler_size > listening

    top = root(widget)
    with top.client:
        top.delete()

    assert port.data.on_changed.handler_size == listening


async def test_cleanup_releases_the_element_widget(user: User, optional: Callable[..., DataPort]) -> None:
    """A host may clean a widget up before, or without, removing its element (``BaseWidget.cleanup``)."""
    port = optional(INT, 5)
    listening = port.data.on_changed.handler_size
    widget = await draw(user, lambda: OptionalWidget(port))

    widget.cleanup()

    assert port.data.on_changed.handler_size == listening
