"""A widget drawn on a page under NiceGUI's user simulation, and what a user does to it (CS-V2, CS-V3).

The widget is drawn by ``render()`` inside a real page, as a node card or a panel draws it. A
test then acts as the browser does: it delivers an element's event (a click, a typed value,
a drop) through NiceGUI's own event handling, and checks what the page shows and the value
the widget's model holds. The browser is the one thing outside the process, so nothing else
is a double.

    async def test_x(user):
        widget = await draw(user, lambda: ButtonWidget(port))
        click(user, only(widget, ui.button))
        assert port.get_value() is True
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction


async def draw[W](user: User, make: Callable[[], W]) -> W:
    """Draw the widget ``make()`` returns on a page the user opens; return the widget.

    ``make`` runs inside the page, so a widget whose constructor already draws (none of the
    built-in ones does) is on the page too.
    """
    holder: dict[str, Any] = {}

    @ui.page("/")
    def page() -> None:
        holder["widget"] = make()
        holder["widget"].render()

    await user.open("/")
    return holder["widget"]


def root(widget: Any) -> ui.element:
    """The widget's root element, once it is drawn."""
    element = widget.ui_element
    assert element is not None, "the widget is not on the page"
    return element


def inside[E: ui.element](widget: Any, kind: type[E], **props: Any) -> list[E]:
    """The elements of ``kind`` (``ui.element``: all) the widget shows, its root included, in page order.

    Each keyword names a prop the element must carry with that value, written with ``_`` for
    ``-`` (``data_array_add=True``); a value of ``...`` asks only that the prop is there.
    """
    top = root(widget)
    found = [top, *top.descendants()]
    return [
        el
        for el in found
        if isinstance(el, kind)
        and all(
            name.replace("_", "-") in el.props and (want is ... or el.props[name.replace("_", "-")] == want)
            for name, want in props.items()
        )
    ]


def only[E: ui.element](widget: Any, kind: type[E], **props: Any) -> E:
    """The one element of ``kind`` (and ``props``) the widget shows."""
    (element,) = inside(widget, kind, **props)
    return element


def click(user: User, element: ui.element) -> None:
    """Click ``element`` as the user does; a disabled element takes no click."""
    UserInteraction(user, {element}, None).click()


def send(user: User, element: ui.element, event: str, args: Any = None) -> None:
    """Deliver ``event`` with ``args`` from the browser to ``element``, as its Vue component emits it.

    The element's own listeners run first, as in a real page: a value event sets the
    element's value before the widget reads it.
    """
    UserInteraction(user, {element}, None).trigger(event, args)


def shown(element: ui.element) -> bool:
    """Whether ``element`` is on screen: it and every element above it visible."""
    current: Any = element
    while current is not None:
        if not current.visible:
            return False
        current = current.parent_slot.parent if current.parent_slot is not None else None
    return True


def type_text(user: User, element: ui.input, text: str) -> None:
    """Type ``text`` into ``element`` in place of what it held, as the browser reports a keystroke.

    The browser sends the field's whole text with each keystroke (``update:value``).
    """
    send(user, element, f"update:{element.VALUE_PROP}", text)


async def draw_by_factory(
    user: User, library_system: Any, widget_cls: Any, port: Any, node_id: str = "n1", **route: Any
) -> Any:
    """Draw ``widget_cls`` for ``port`` as a node card does: through ``WidgetFactory.render_widget``.

    The factory builds the model the widget writes through from ``route`` (``route=``,
    ``minimum=``); a port given no route is drawn read-only.
    """
    from haywire.ui.widget.factory import WidgetFactory

    factory = library_system.injector.get(WidgetFactory)
    holder: dict[str, Any] = {}

    @ui.page("/")
    def page() -> None:
        holder["widget"], _element = factory.render_widget(
            widget_cls.class_identity.registry_key, port, node_id, **route
        )

    await user.open("/")
    assert holder["widget"] is not None, "the factory drew no widget"
    return holder["widget"]


async def draw_read_only(user: User, library_system: Any, widget_cls: Any, port: Any) -> Any:
    """Draw ``widget_cls`` for ``port`` as a card does with no edit route: every write is refused."""
    return await draw_by_factory(user, library_system, widget_cls, port)
