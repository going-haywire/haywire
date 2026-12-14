from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, NotRequired, TypeVar

from cattrs.preconf.json import make_converter
from typing_extensions import TypedDict

from haywire.core.types.enums import PortType

from .interface import IType

if TYPE_CHECKING:
    from .base import PrimitiveType


T = TypeVar("T")


# ============================================================================
# PORT SPECIFICATION - Declarative port creation
# ============================================================================


class ElementTypeSpec(TypedDict):
    """Recursive element type specification for compound types."""

    registry_key: str
    element_type: NotRequired[ElementTypeSpec]


class PortSpec(TypedDict):
    """Specification for creating a port.

    This is what as_inlet/as_outlet return - a recipe dict, not an instance.
    The node's add() method uses this spec to instantiate the actual DataPort.
    """

    # Port constructor kwargs (id, port_type, default, label, widget, etc.)
    kwargs: dict[str, Any]

    # Type lineage (recursive for compound types)
    recipe: ElementTypeSpec


def create_port_spec(type_cls: type[IType], port_type: PortType, id: str, **kwargs) -> PortSpec:
    """Create a port specification dict.

    Args:
        type_cls: The IType class (FLOAT, ARRAY[STRING], etc.)
        port_type: port type
        id: Port identifier. Must not contain '.' — see below.
        **kwargs: Port configuration (label, default, widget, etc.)

    Returns:
        PortSpec ready for node.add()

    Raises:
        ValueError: if an author-declared *id* contains a '.'.
        TypeError: if *kwargs* holds ``wire_type``, ``allow_multiple_links`` or ``flow_type``,
            none of which a port takes: its wire type comes from its data type and its link
            ceiling from its wire role and field.

    A promoted setting's port id IS its ``storage_key``, which is
    ``'<accessor>.<field>'`` — so the dotted namespace belongs to promotion.
    Reserving it keeps an author-declared port from colliding with a promoted
    one (they share ``node.ports`` and the farmhand name-resolution order).
    ``promoted=True`` marks the framework's own promotion path, which is the
    only legitimate producer of a dotted id.
    """
    if "." in id and not kwargs.get("promoted", False):
        raise ValueError(
            f"port id {id!r} contains '.', which is reserved for promoted settings "
            f"(a promoted port's id is '<accessor>.<field>'). Choose an id without a dot."
        )

    # Normalize default if provided
    if "default" in kwargs:
        kwargs["default"] = normalize_and_validate_default(
            kwargs["default"], type_cls, context=f"as_{port_type.value} for port '{id}'"
        )

    # Build spec: identity as defaults, kwargs override
    # The spec becomes the self-contained truth. A port derives its wire type from
    # its type, so the identity's is left out and a wire_type kwarg is refused.
    if "wire_type" in kwargs:
        raise TypeError(
            f"{type_cls.__name__}.as_{port_type.value}({id!r}): a port takes its wire type from its "
            f"type; declare it on the type with @type(wire_type=...)"
        )
    if "flow_type" in kwargs:
        raise TypeError(
            f"{type_cls.__name__}.as_{port_type.value}({id!r}): flow_type is not a port setting: a "
            f"port's wire type comes from its data type; declare it on the type with "
            f"@type(wire_type=...)"
        )
    if "allow_multiple_links" in kwargs:
        raise TypeError(
            f"{type_cls.__name__}.as_{port_type.value}({id!r}): allow_multiple_links is not a port "
            f"setting: a port's link count is its link ceiling, derived from its wire role and field "
            f"(DataPort.takes_many_links, ADR 0105). Pass single_link=True to narrow it to one."
        )
    merged_kwargs = {
        **type_owned_kwargs(type_cls),  # Identity defaults
        "id": id,
        "port_type": port_type,
        **kwargs,  # User overrides
    }

    return PortSpec(kwargs=merged_kwargs, recipe=serialize_element_type(type_cls))


#: Identity fields a port does not take from its type: it derives its wire type, and
#: ``hidden`` on a type keeps it out of pickers while on a port it hides the card row.
_NOT_TYPE_OWNED = frozenset({"wire_type", "hidden"})


def type_owned_kwargs(type_cls: type[IType]) -> dict[str, Any]:
    """Return the port constructor kwargs *type_cls* supplies from its identity.

    A port spec starts from these and a saved port leaves out each one it still
    equals, so a change to the type reaches every port of that type. Empty for a
    type without an identity.
    """
    identity = getattr(type_cls, "class_identity", None)
    if identity is None:
        return {}
    return {k: v for k, v in asdict(identity).items() if k not in _NOT_TYPE_OWNED}


def is_type_owned(type_cls: type[IType], name: str) -> bool:
    """Whether a port of *type_cls* takes the field *name* from the type's identity."""
    identity = getattr(type_cls, "class_identity", None)
    return identity is not None and name not in _NOT_TYPE_OWNED and hasattr(identity, name)


def serialize_element_type(type_cls: type[IType]) -> ElementTypeSpec:
    """Recursively serialize element type for compound types.

    Args:
        type_cls: Element type class to serialize

    Returns:
        ElementTypeSpec

    Examples:
        serialize_element_type(STRING)
        # → {'registry_key': 'core:type:string'}

        serialize_element_type(ARRAY[STRING])
        # → {
        #     'registry_key': 'core:type:array',
        #     'element_type': {'registry_key': 'core:type:string'}
        #   }
    """
    from haywire.barn.builtin.types.add import ADD
    from haywire.core.types.base import CompoundType, WrapperType
    from haywire.core.types.wire import is_unbound

    if not hasattr(type_cls, "class_identity"):
        raise ValueError(f"Type {type_cls.__name__} has no class_identity. Was it decorated with @type?")

    registry_key = type_cls.class_identity.registry_key
    if not registry_key:
        raise ValueError(f"Type {type_cls.__name__} has no registry_key")

    result: ElementTypeSpec = {"registry_key": registry_key}

    # Recurse for nested parameterized types. Each family carries an element:
    # a CompoundType holds N of it, a WrapperType zero or one, an ADD the type
    # the port it grows will carry. A BaseType's element is the class itself,
    # which would recurse forever. An item type left unset (a bare ``ARRAY``) is left out,
    # and reads back as the bare type.
    element = getattr(type_cls, "element_type_cls", None)
    if (
        issubclass(type_cls, (CompoundType, WrapperType, ADD))
        and element
        and element is not type_cls
        and not is_unbound(element)
    ):
        result["element_type"] = serialize_element_type(element)

    return result


# Create a reusable JSON-compatible converter
_json_converter = make_converter()


def resolve_options(options: Any, settings: Any = None) -> Any:
    """Resolve a ``widget_config`` ``options`` entry to its list or dict.

    A callable is called: with *settings* (the ``Settings`` bag that owns the field,
    or ``None``) when it takes a positional parameter, else with no arguments.
    Giving that parameter a default (``def options(bag=None)``) keeps the callable
    working with a framework that calls it without arguments. Anything else is
    returned as given. ``MenuWidget`` and every other reader of ``options``
    resolve through here, so they all see the same list.
    """
    if not callable(options):
        return options
    return options(settings) if _takes_argument(options) else options()


def _takes_argument(fn: Callable[..., Any]) -> bool:
    """Whether *fn* takes a positional parameter."""
    try:
        parameters = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    positional = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    return any(p.kind in positional for p in parameters)


def is_cattrs_serializable(value: Any) -> tuple[bool, str | None]:
    """Check if a value is serializable using cattrs (JSON-compatible).

    Args:
        value: Value to check

    Returns:
        Tuple of (is_serializable, error_message)
    """
    try:
        # Try to unstructure and then dumps to JSON
        unstructured = _json_converter.unstructure(value)
        _json_converter.dumps(unstructured)
        return (True, None)
    except Exception as e:
        return (False, str(e))


# ============================================================================
# SHARED VALIDATION UTILITIES
# ============================================================================


def _check_primitive_default(value: Any, cls: type[PrimitiveType[Any]], context: str) -> None:
    """Raise ``TypeError`` if the primitive type's own ``to_dict()`` rejects *value* (``None`` passes)."""
    if value is None:
        return
    try:
        cls(value=value).to_dict()
    except (TypeError, ValueError) as e:
        raise TypeError(
            f"{context} for {cls.__name__}: default {value!r} is not a valid {cls.__name__} ({e})."
        ) from e


def normalize_and_validate_default(
    default_value: Any, cls: type[IType], context: str = "type decorator"
) -> dict[str, Any]:
    """Normalize and validate default value for type registration or port creation.

    For PrimitiveTypes: Auto-wraps primitive values into {'value': ...}
    For all types: Validates serializability with cattrs

    Args:
        default_value: The default value (can be primitive or dict)
        cls: The type class being validated
        context: Description of where this is being called from (for error messages)

    Returns:
        Normalized default dict

    Raises:
        TypeError: If default is not serializable, has an invalid format, or is a
            primitive the type's ``to_dict()`` rejects (``INT`` given ``"abc"``).

    Examples:
        normalize_and_validate_default(0.0, FLOAT, "@type decorator")
        # Returns: {'value': 0.0}

        normalize_and_validate_default({'vertices': []}, MeshData, "as_inlet")
        # Returns: {'vertices': []}
    """
    from .base import PrimitiveType

    # Already a dict - use as-is
    if isinstance(default_value, dict):
        normalized = default_value

    # we dont want the user to use instances.
    # we want the user to supply constructor kwargs, not instances
    elif isinstance(default_value, IType):
        raise TypeError(
            f"{context} for {cls.__name__}: 'default' must be a dict "
            f"of constructor kwargs. Got {type(default_value).__name__}(). "
        )

    # we only allow this simplification for PrimitiveType subclasses
    # Primitive value for PrimitiveType - auto-wrap
    elif issubclass(cls, PrimitiveType):
        normalized = {"value": default_value}
        _check_primitive_default(default_value, cls, context)

    # Complex type with non-dict default - error
    else:
        raise TypeError(
            f"{context} for {cls.__name__}: 'default' must be a dict "
            f"of constructor kwargs. Got {type(default_value).__name__}. "
            f"Only PrimitiveType subclasses can use primitive values directly."
        )

    # Validate serializability
    serializable, error_msg = is_cattrs_serializable(normalized)
    if not serializable:
        raise TypeError(
            f"{context} for {cls.__name__}: 'default' must be cattrs/JSON serializable. "
            f"Got {normalized!r} which is not serializable: {error_msg}\n"
            f"For complex types, consider using None placeholders: default={{'value': None}} "
            f"and override create_default()."
        )

    return normalized
