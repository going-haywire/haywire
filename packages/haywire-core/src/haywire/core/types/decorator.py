"""The ``@type`` decorator, which registers a datatype."""

from __future__ import annotations

import builtins
import copy
from collections.abc import Callable
from dataclasses import asdict
from typing import TypeVar

from ..library.utils import TYPE, derive_library_identity, reg_key
from .base import BaseType, CompoundType, PrimitiveType, WrapperType
from .identity import DataTypeIdentity
from .interface import IType
from .utils import normalize_and_validate_default

T = TypeVar("T")


def type(**kwargs) -> Callable[[builtins.type[T]], builtins.type[T]]:
    """Register an ``IType`` subclass as a datatype of its library.

    Decorate a subclass of ``PrimitiveType`` (one Python value), ``BaseType`` (a
    dataclass whose instance is the value) or ``CompoundType`` (N elements of one
    type), or a subclass of a registered datatype. A derived type starts from its
    parent's parameters and replaces the ones it passes; it connects to its parent
    and the parent's ancestors without an adapter. Always called with keyword
    arguments.

    Args:
        default: The constructor kwargs of the type's default value; required unless
            inherited. A ``PrimitiveType`` takes ``{'value': v}`` or the bare ``v``,
            never ``None``: a value that may be absent is ``OPTIONAL[T]``. A
            ``BaseType`` takes its dataclass fields. Every field of the type starts
            from its own copy, so a list or dict in it is never shared.
            On a wire type that ``holds_absence``, ``None`` makes the type's fields
            start absent.
        wire_type: The wire type the values travel on, such as ``DataWire``;
            inherited by derived types. Required unless the type is a container, a
            wrapper or ``ADD``.
        label: The name shown in the studio; the class name if omitted, or the
            parent's label for a derived type.
        description: One sentence shown with the type; the class docstring if
            omitted, or the parent's description for a derived type.
        color: The pin colour, as hex. Defaults to ``#757575``.
        icon: The pin icon of every direction that names none of its own.
        icon_in: The inlet pin icon; ``icon`` if omitted.
        icon_in_multi: The icon of an inlet with several edges: a control inlet of this
            type, or a pooled inlet of it (``POOLED[T]``); ``icon_in`` if omitted.
        icon_out: The outlet pin icon; ``icon`` if omitted.
        icon_out_multi: The icon of an outlet with several edges; ``icon_out`` if omitted.
        widget_key: The widget of every port of this type that names none. Prefer
            naming the widget on the port: ``as_inlet(id, widget=...)``.
        widget_config: The configuration of that widget.
        store_strategy: When a port of this type saves its value. It replaces the
            defaults of ``as_inlet``, ``as_outlet`` and ``as_config``, and a port can
            still pass its own; ``StoreStrategy.NONE``, the default, keeps theirs.
        help_url: A link to the type's documentation.
        hidden: Keep the type out of the studio's pickers; it still registers and works.
        deprecation_warning: A message shown wherever the type is used, for a type
            on its way out.
        registry_id: The type's id in its library's registry key; the class name if
            omitted, for a derived type too.

    Returns:
        The decorator, which stamps the class's identity and returns the class.

    Raises:
        TypeError: If the class is not an ``IType`` subclass; if ``default`` is
            missing, not JSON-serializable, or not a dict where the type is not a
            primitive; if a primitive's default value is ``None``; or if the type has
            no wire type and is not a container, a wrapper or ``ADD``.

    Example::

        @type(wire_type=DataWire, label="Point", default={"x": 0.0, "y": 0.0})
        @dataclass
        class POINT(BaseType):
            x: float = 0.0
            y: float = 0.0
    """

    def decorator(inner_cls: builtins.type[T]) -> builtins.type[T]:
        # Ensure inherits from IType
        if not issubclass(inner_cls, IType):
            raise TypeError(
                f"@type decorator requires {inner_cls.__name__} to inherit from IType "
                f"(via BaseType or PrimitiveType)"
            )

        # Initialize _parameterized_cache for the parameterizable families
        # (CompoundType holds N elements, WrapperType zero or one) if needed
        if issubclass(inner_cls, (CompoundType, WrapperType)):
            inner_cls._parameterized_cache = {}

        # Get library identity and attach (survives hot-reload)
        library_identity = derive_library_identity(inner_cls)
        inner_cls.class_library = library_identity

        # Set cls to the decorated class itself
        kwargs["type_cls"] = inner_cls

        # Check if this inherits from another Type (derived variant)
        parent_identity: DataTypeIdentity | None = None
        for base in inner_cls.__bases__:
            # Skip abstract base classes
            if base in (BaseType, PrimitiveType, WrapperType, IType):
                continue
            # Check if this base is a registered type
            if issubclass(base, IType) and hasattr(base, "class_identity"):
                parent_identity = base.class_identity
                break

        # Build identity dict
        if parent_identity:
            # Start with parent's identity
            identity_dict = asdict(parent_identity)
            # Derived types must have their own registry_id —
            # inheriting the parent's would cause a registry key collision.
            # Use the child class name unless explicitly overridden.
            if "registry_id" not in kwargs:
                identity_dict["registry_id"] = inner_cls.__name__
            # Override with explicitly provided kwargs
            identity_dict.update(kwargs)
        else:
            # No parent, use defaults
            kwargs.setdefault("registry_id", inner_cls.__name__)
            kwargs.setdefault("label", inner_cls.__name__)
            kwargs.setdefault("description", inner_cls.__doc__.strip() if inner_cls.__doc__ else "")
            identity_dict = kwargs

        # Validate 'default' parameter
        if "default" not in identity_dict:
            raise TypeError(
                f"@type decorator for {inner_cls.__name__} missing required 'default' parameter. "
                f"The 'default' should be a dict of constructor kwargs for serialization.\n"
                f"Examples:\n"
                f"  - Primitives: default={{'value': 0.0}}\n"
                f"  - Complex types: default={{'field1': val1, 'field2': val2}}\n"
                f"  - Types with custom create_default(): default={{'value': None}}"
            )

        wire = identity_dict.get("wire_type")
        holds_absence = wire is not None and wire.holds_absence
        if holds_absence and identity_dict["default"] is None:
            # On a wire that holds absence, no default means a field that starts absent (Q22).
            identity_dict["default"] = {}
        else:
            # A copy, so the identity's default is not the object the declaration passed (#386).
            identity_dict["default"] = normalize_and_validate_default(
                copy.deepcopy(identity_dict["default"]), inner_cls, context="@type decorator"
            )
        # A primitive instance cannot hold None, so a missing value only crashes at the first save.
        if (
            issubclass(inner_cls, PrimitiveType)
            and not holds_absence
            and identity_dict["default"].get("value") is None
        ):
            raise TypeError(
                f"@type decorator for {inner_cls.__name__}: a primitive type's default needs a "
                f"'value' that is not None, got {identity_dict['default']!r}. For a type whose "
                f"values can be absent, use OPTIONAL[T]."
            )

        # A pin with no wire type matches no other pin, so its edges could never link.
        # A container or wrapper takes its element's; a bare ADD is the wildcard.
        if identity_dict.get("wire_type") is None and not (
            issubclass(inner_cls, (CompoundType, WrapperType)) or getattr(inner_cls, "_is_any", False)
        ):
            raise TypeError(
                f"@type decorator for {inner_cls.__name__}: a value type needs a wire type: without "
                f"one its pins could never link. Pass wire_type=DataWire (or the wire type its values "
                f"travel on, from haywire.barn.builtin.wires or your library), or derive from a type "
                f"that has one."
            )

        # Set registry_key (always regenerate for this class)
        identity_dict["registry_key"] = reg_key(library_identity.name, TYPE, identity_dict["registry_id"])

        # Set source info from the class itself
        identity_dict["class_name"] = inner_cls.__name__
        identity_dict["module"] = inner_cls.__module__

        # Create and attach identity
        inner_cls.class_identity = DataTypeIdentity(**identity_dict)

        return inner_cls

    return decorator
