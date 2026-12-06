from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from haywire.core.library.utils import SKIN, derive_library_identity, reg_key
from haywire.core.skin.tags import SKIN_TAG_GENERAL

from .base import BaseSkin, SkinIdentity

# ============================================================================
#    Decorator
# ============================================================================

T = TypeVar("T")


def skin(**kwargs: Any) -> Callable[[type[T]], type[T]]:
    """Register a ``BaseSkin`` subclass as a node skin of its library.

    Always called with parentheses. The user picks a node's skin for the patch and
    for the stage, each for the studio, a graph or one node; the tags decide which
    of those lists offer the skin (``skin_choices``). A write that names any skin is
    accepted.

    Args:
        label: The name shown in the skin picker; the class name if omitted.
        description: One sentence shown with the skin.
        tags: What the skin is for; ``[SKIN_TAG_GENERAL]`` (any node) if omitted.
            ``SKIN_TAG_STAGE_ONLY`` keeps it out of the patch lists.
            ``SKIN_TAG_SPECIAL`` with a tag naming one node kind (such as
            ``SKIN_TAG_WIDGET_NODE``, or ``SKIN_TAG_GRAPH_NODE`` for Graph-nodes)
            offers it only for that kind.
        hidden: Keep the skin out of every skin list; it still registers, and a
            node that names it is drawn with it.
        registry_id: The skin's id in its library's registry key; the class name if
            omitted.
        deprecation_warning: A message shown wherever the skin is listed, for a
            skin on its way out.

    Raises:
        TypeError: If the class is not a ``BaseSkin`` subclass, or an argument is
            unknown.

    Example::

        @skin(label="Title", description="The node's title, with its pins on the card's edges")
        class TitleSkin(BaseSkin):
            def render(self, main_card, wrapper, *, on_stage):
                main_card.classes("node-card drag-handle zoom-pan-lod0")
                with main_card:
                    ui.label(wrapper.node.display_label)
    """

    def decorator(inner_cls: type[T]) -> type[T]:
        if not issubclass(inner_cls, BaseSkin):
            raise TypeError(f"@skin can only be applied to BaseSkin subclasses, got {inner_cls}")

        # Set defaults from class name if not provided
        kwargs.setdefault("registry_id", inner_cls.__name__)
        kwargs.setdefault("label", inner_cls.__name__)
        # A copy per class, so no two skins share one list.
        kwargs["tags"] = list(kwargs.get("tags", [SKIN_TAG_GENERAL]))

        # Get library identity (survives hot-reload)
        library_identity = derive_library_identity(inner_cls)

        # Auto-derive registry_key
        kwargs["registry_key"] = reg_key(library_identity.name, SKIN, kwargs["registry_id"])

        # Set source info from the class itself
        kwargs["class_name"] = inner_cls.__name__
        kwargs["module"] = inner_cls.__module__

        # Create and attach identity and library
        inner_cls.class_identity = SkinIdentity(**kwargs)
        inner_cls.class_library = library_identity
        return inner_cls

    return decorator
