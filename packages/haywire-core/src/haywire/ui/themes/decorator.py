# haywire/ui/themes/decorator.py
"""The ``@theme`` decorator, which registers a theme."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from haywire.core.library.utils import THEME, derive_library_identity, reg_key
from haywire.ui.themes.identity import ThemeClassIdentity

T = TypeVar("T")

_VALID_THEME_TYPES = ("workbench", "node")


def theme(*, theme_type: str, **kwargs: Any) -> Callable[[type[T]], type[T]]:
    """Register a ``BaseTheme`` subclass as a theme of its library.

    Always called with parentheses. A library registers its themes by adding the
    folder that holds them to the ``ThemeRegistry``; the user then picks one in the
    studio.

    Args:
        theme_type: Where the theme applies; required. ``'workbench'``: the whole
            studio, written on ``:root``. ``'node'``: node cards, chosen for the
            studio (``:root``), one graph (``.graph-canvas``) or one node
            (``.ui-node-slot``); the nearest choice wins.
        label: The name shown in the theme picker; the registry id if omitted.
        description: One sentence shown with the theme.
        registry_id: The theme's id in its library's registry key; the class name
            if omitted.
        deprecation_warning: A message shown wherever the theme is listed, for a
            theme on its way out.
        hidden: Keep the theme out of the theme picker; it still registers and works.

    Raises:
        ValueError: If ``theme_type`` is neither ``'workbench'`` nor ``'node'``.
        TypeError: If the class is not a ``BaseTheme`` subclass, or an argument is
            not one of the above.

    Example::

        @theme(theme_type="node", label="Ocean Nodes")
        class OceanNodeTheme(BaseTheme):
            node_bg = "#0d2137"
            node_border_width = "2px"
    """
    if theme_type not in _VALID_THEME_TYPES:
        raise ValueError(f"@theme(theme_type=...) must be one of {_VALID_THEME_TYPES}, got {theme_type!r}")

    def decorator(inner_cls: type[T]) -> type[T]:
        from haywire.ui.themes.workbench import BaseTheme

        if not issubclass(inner_cls, BaseTheme):
            raise TypeError(f"@theme can only be applied to BaseTheme subclasses, got {inner_cls}")

        identity_kwargs = dict(kwargs)
        _registry_id = identity_kwargs.pop("registry_id", None) or inner_cls.__name__
        _label = identity_kwargs.pop("label", "") or _registry_id

        library_identity = derive_library_identity(inner_cls)
        _registry_key = reg_key(library_identity.name, THEME, _registry_id)

        # Remaining keys (description, deprecation_warning, hidden, …) splat
        # straight into the identity; an unknown key surfaces as a TypeError.
        inner_cls.class_identity = ThemeClassIdentity(
            registry_id=_registry_id,
            theme_type=theme_type,
            registry_key=_registry_key,
            label=_label,
            class_name=inner_cls.__name__,
            module=inner_cls.__module__,
            **identity_kwargs,
        )
        inner_cls.class_library = library_identity
        return inner_cls

    return decorator
