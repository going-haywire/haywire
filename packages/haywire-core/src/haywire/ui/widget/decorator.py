from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from haywire.core.library.utils import WIDGET, derive_library_identity, reg_key

from .identity import WidgetIdentity
from .interface import IWidget

# ============================================================================
#    Decorator
# ============================================================================

T = TypeVar("T")


def widget(**kwargs: Any) -> Callable[[type[T]], type[T]]:
    """Register a ``BaseWidget`` subclass as a widget of its library.

    Always called with parentheses. A port or setting names the widget it shows
    (``as_inlet(id, widget=MyWidget.config(...))``); nothing matches widgets to
    datatypes (ADR 0017).

    A widget's content sets the smallest size of the node that shows it, since
    the card sizes from its content. Declaring a size box stops that, for content
    that can be wider than a node should be: an image, a long line of text.

    Args:
        label: The name shown in the studio; the class name if omitted.
        description: One sentence shown with the widget.
        registry_id: The widget's id in its library's registry key; the class name
            if omitted.
        deprecation_warning: A message shown wherever the widget is listed, for a
            widget on its way out.
        hidden: Keep the widget out of the studio's pickers; it still registers
            and works.
        min_width: The width in px the widget claims when nothing constrains it.
            Alone, its height still comes from its content, so content with an
            aspect ratio keeps growing as the node widens.
        min_height: The height in px it claims; only together with ``min_width``,
            and then neither axis comes from the content. Alone it is ignored,
            with a warning.
        max_height: The height in px past which the widget's content is clipped,
            replacing the default of 200px; for content with no bound, such as a
            growing list. A px value, never a percentage.

    The three sizes are defaults: ``config()`` at the call site replaces them,
    and ``None`` there removes one.

    Raises:
        TypeError: If the class is not a ``BaseWidget`` subclass, or an argument
            is not one of the above.

    Example::

        @widget(description="Status line", min_width=120)
        class StatusWidget(BaseWidget):
            def build(self):
                return self.bind(ui.label(), prop="text", one_way=True)
    """

    def decorator(inner_cls: type[T]) -> type[T]:
        if not issubclass(inner_cls, IWidget):
            raise TypeError(f"@widget can only be applied to BaseWidget subclasses, got {inner_cls}")

        # Set defaults from class name if not provided
        kwargs.setdefault("registry_id", inner_cls.__name__)
        kwargs.setdefault("label", inner_cls.__name__)

        # Get library identity (survives hot-reload)
        library_identity = derive_library_identity(inner_cls)

        # Auto-derive registry_key
        kwargs["registry_key"] = reg_key(library_identity.name, WIDGET, kwargs["registry_id"])

        # Set source info from the class itself
        kwargs["class_name"] = inner_cls.__name__
        kwargs["module"] = inner_cls.__module__

        # Create and attach identity and library
        inner_cls.class_identity = WidgetIdentity(**kwargs)
        inner_cls.class_library = library_identity
        return inner_cls

    return decorator
