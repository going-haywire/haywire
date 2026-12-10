from __future__ import annotations

import copy
from abc import ABC
from typing import TYPE_CHECKING, Any, Self, TypeVar

from .interface import IType

if TYPE_CHECKING:
    from .fields import DataField

T = TypeVar("T")

# ============================================================================
# PRIMITIVETYPE - Wraps single primitive value
# ============================================================================


class PrimitiveType[T](IType, ABC):
    """Base class of a datatype that is one Python value: ``FLOAT`` wraps a ``float``.

    Subclass it with the Python type as its parameter and register it with
    ``@type``; ``element_type_cls`` becomes that Python type. A port's field
    stores the bare value, which is what a worker reads and an edge carries. An
    instance of the type only builds a default and saves and loads one value.

    The inherited ``to_dict`` and ``from_dict`` save and load the value as it is,
    which works while it is JSON: a number, a string, a bool. Override both for any
    other value, such as a vector or a path. A type derived from one that overrides
    them inherits theirs. To coerce what is written to a port (an ``int`` reaching a
    float port), give the type a ``PrimitiveField`` subclass as its ``field_class``.

    A primitive cannot hold ``None``; a value that may be absent is ``OPTIONAL[T]``.

    Example::

        @type(wire_type=DataWire, default={"value": 0.0})
        class FLOAT(PrimitiveType[float]):
            def to_dict(self) -> dict:
                return {"value": float(self.value)}

            @classmethod
            def from_dict(cls, data: dict) -> float:
                return float(data.get("value", 0.0))
    """

    # Field class set after PrimitiveField is defined
    field_class: type[DataField[Any]] | None = None  # Will be set to PrimitiveField

    def __init_subclass__(cls, **kwargs):
        """Extract element_type_cls from Generic[T] parameter.

        Called automatically when PrimitiveType is subclassed.
        """
        super().__init_subclass__(**kwargs)

        # Extract T from PrimitiveType[T]
        # The class's own bases only: an inherited __orig_bases__ would overwrite an
        # element_type_cls this class set in its body.
        if "__orig_bases__" in cls.__dict__:
            # __orig_bases__ is a typing-runtime tuple the checker types as object.
            for base in cls.__dict__["__orig_bases__"]:
                if hasattr(base, "__origin__"):
                    origin_name = getattr(base.__origin__, "__name__", None)
                    if origin_name == "PrimitiveType":
                        if hasattr(base, "__args__") and base.__args__:
                            cls.element_type_cls = base.__args__[0]
                            break

    def __init__(self, value: T | None = None, **kwargs):
        """Wrap ``value``.

        ``None`` means "not supplied": the ``value`` keyword is used, then the
        ``@type`` default.

        Args:
            value: The value to wrap.
            **kwargs: ``value`` passed by keyword, as ``create_default`` does.

        Raises:
            TypeError: If every source gives ``None``: a primitive cannot hold it.
        """
        # Handle keyword arg style from create_default
        if value is None and "value" in kwargs:
            value = kwargs["value"]

        # Fall back to class default
        if value is None:
            if hasattr(self.__class__, "class_identity"):
                default_dict = getattr(self.__class__.class_identity, "default", None)
                if isinstance(default_dict, dict):
                    value = copy.deepcopy(default_dict.get("value"))

        if value is None:
            raise TypeError(f"{self.__class__.__name__}() missing required argument: 'value'")

        self._value: T = value

    @property
    def value(self) -> T:
        """The wrapped value."""
        return self._value

    @value.setter
    def value(self, val: T):
        """Replace the wrapped value."""
        self._value = val

    # ========================================================================
    # SERIALIZATION - Stub methods for field value persistence
    # ========================================================================

    def to_dict(self) -> dict:
        """Return the saved form of this value: ``{"value": <the value>}``.

        Override it when the value is not JSON as it is.
        """
        return {"value": self._value}

    @classmethod
    def from_dict(cls, data: dict) -> T:
        """Return the bare value loaded from ``to_dict`` output.

        Returns the saved value as it is; a value absent from ``data``, or ``None``,
        loads as the ``@type`` default.

        Args:
            data: What ``to_dict`` returned.

        Raises:
            ValueError: If no value was saved and the type declares no default.
        """
        value = data.get("value")
        if value is not None:
            return value
        default_dict = getattr(cls.class_identity, "default", None)
        if isinstance(default_dict, dict) and "value" in default_dict:
            return copy.deepcopy(default_dict["value"])
        raise ValueError(
            f"{cls.__name__}.from_dict has no value to return: no class_identity.default "
            f"is configured. Override from_dict in subclasses, or set a default in @type(default=...)."
        )


# ============================================================================
# BASETYPE - Custom complex types
# ============================================================================


class BaseType(IType, ABC):
    """Base class of a structured datatype: a dataclass whose instance is the value.

    Declare the class a ``@dataclass`` and register it with ``@type``, whose
    ``default`` holds the dataclass fields; ``element_type_cls`` becomes the class
    itself. A port's field stores the instance, which is what a worker reads and an
    edge carries.

    The inherited ``to_dict`` and ``from_dict`` save and load the dataclass fields
    as they are, which works while every field is JSON: numbers, strings, lists,
    dicts. Override both for any other field, such as a numpy array.

    Example::

        @type(wire_type=DataWire, label="Point", default={"x": 0.0, "y": 0.0})
        @dataclass
        class POINT(BaseType):
            x: float = 0.0
            y: float = 0.0
    """

    # Field class set after BaseField is defined
    field_class: type[DataField[Any]] | None = None  # Will be set to BaseField

    def __init_subclass__(cls, **kwargs):
        """Set element_type_cls to self for complex types.

        Called automatically when BaseType is subclassed.

        Skips if element_type_cls is already set (e.g., by
        CompoundType.__class_getitem__).
        """
        super().__init_subclass__(**kwargs)

        # Only set if not already defined (prevents overwriting
        # parameterized types)
        if not hasattr(cls, "element_type_cls"):
            cls.element_type_cls = cls

    @property
    def value(self):
        """The instance itself: a structured type's instance is its value."""
        return self

    # ========================================================================
    # SERIALIZATION - Stub methods for field value persistence
    # ========================================================================

    @classmethod
    def _get_default_dict(cls) -> dict:
        """Get default kwargs from @type decorator.

        Helper method used by default to_dict/from_dict implementations.

        Returns:
            dict: A copy of the default kwargs from the decorator, or an empty dict
            if not available
        """
        if hasattr(cls, "class_identity"):
            default_dict = getattr(cls.class_identity, "default", None)
            if isinstance(default_dict, dict):
                return copy.deepcopy(default_dict)
        return {}

    def to_dict(self) -> dict:
        """Return the saved form of this instance: its dataclass fields as a dict.

        A class that is not a dataclass returns the ``@type`` default. Override it
        for a field that is not JSON.

        Example::

            def to_dict(self) -> dict:
                return {"vertices": self.vertices.tolist(), "faces": self.faces.tolist()}
        """
        import dataclasses

        if dataclasses.is_dataclass(self):
            # Guarded by is_dataclass; ty's narrowing leaves an intersection it
            # won't accept as a DataclassInstance.
            return dataclasses.asdict(self)  # ty: ignore[invalid-argument-type]

        # Fallback: return decorator default
        return self._get_default_dict()

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        """Return an instance loaded from ``to_dict`` output.

        A dataclass passes ``data`` to its constructor; any other class is built from
        the ``@type`` default. Override it together with ``to_dict``.

        Args:
            data: What ``to_dict`` returned.

        Example::

            @classmethod
            def from_dict(cls, data: dict) -> Self:
                return cls(vertices=np.array(data["vertices"]), faces=np.array(data["faces"]))
        """
        import dataclasses

        if dataclasses.is_dataclass(cls):
            return cls(**data)

        # Fallback: use decorator default
        return cls(**cls._get_default_dict())


# ============================================================================
# COMPOUNDTYPE - Collections with element types
# ============================================================================


class CompoundType[T](BaseType, ABC):
    """N elements of one type, the third type family.

    Subscripting sets ``element_type_cls`` to the element's IType, which in
    turn names the Python type: ``ARRAY[FLOAT].element_type_cls`` is
    ``FLOAT`` and its ``element_type_cls`` is ``float``. Elements are stored
    unwrapped by a ``CompoundField`` subclass.

    Subclasses declare a ``field_class`` and may override
    :meth:`_validate_port_type` and :meth:`_configure_port`::

        @type(default={'value': []})
        class ARRAY(CompoundType[T]):
            field_class = ArrayField

        ARRAY[FLOAT].as_inlet(id='numbers')
    """

    field_class: type[DataField[Any]] | None = None

    #: Cache of parameterized classes; cleared by the @type decorator on reload.
    _parameterized_cache: dict[Any, type] = {}

    @classmethod
    def __class_getitem__(cls, element_type_cls: type[IType]):
        """Return the parameterized subclass for *element_type_cls*, cached.

        Cached per element, so ``ARRAY[FLOAT] is ARRAY[FLOAT]``.

        Every parameterization shares the parent's ``class_identity``, so all
        of ``ARRAY[*]`` report one registry key, colour and widget_key and
        differ only in ``element_type_cls``. Anything reading appearance off
        the identity therefore cannot tell ``ARRAY[FLOAT]`` from
        ``ARRAY[STRING]``; saved graphs still round-trip, because
        ``serialize_element_type`` writes the shared key plus a recursive
        ``element_type`` recipe. ``WrapperType`` stamps a per-parameterization
        identity instead — see ``_wrapped_identity``.
        """
        if not hasattr(cls, "_parameterized_cache"):
            cls._parameterized_cache = {}

        cache_key = (cls, element_type_cls)
        if cache_key in cls._parameterized_cache:
            return cls._parameterized_cache[cache_key]

        class_name = f"{cls.__name__}[{element_type_cls.__name__}]"

        attrs: dict[str, Any] = {
            "element_type_cls": element_type_cls,
            "field_class": cls.field_class,
            # One cache for the whole family, so nesting stays identity-stable.
            "_parameterized_cache": cls._parameterized_cache,
        }

        # Absent until the @type decorator runs, so subscripting an
        # undecorated class must still work.
        if hasattr(cls, "class_identity"):
            attrs["class_identity"] = cls.class_identity
        if hasattr(cls, "class_library"):
            attrs["class_library"] = cls.class_library

        # The parent's own metaclass, so an ABC subclass keeps working.
        metaclass = type(cls)

        parameterized_cls = metaclass(class_name, (cls,), attrs)  # type: ignore[misc]

        cls._parameterized_cache[cache_key] = parameterized_cls
        return parameterized_cls


# ============================================================================
# WRAPPERTYPE - Exactly one value of another type, or absence
# ============================================================================


#: Absence-tolerant field classes, keyed by the element's own field class.
#: Shared so ``OPTIONAL[INT]`` built twice yields one field class, matching
#: ``_parameterized_cache``'s identity guarantee for the types themselves.
_ABSENCE_TOLERANT_FIELDS: dict[type, type] = {}


def _absence_tolerant_field(base_field_cls: type) -> type:
    """Return a subclass of *base_field_cls* whose own value may also be ``None``.

    A present value keeps the element's own storage behaviour, coercion
    included; only ``None`` takes a different path, storing through
    ``PrimitiveField._set_own``. Cached, so one element field class yields
    one subclass.

    Raises:
        TypeError: If *base_field_cls* isn't a ``PrimitiveField`` subclass.
            Absence needs an unwrapped slot to live in, which only that
            storage has.
    """
    from .fields import PrimitiveField

    if not (isinstance(base_field_cls, type) and issubclass(base_field_cls, PrimitiveField)):
        raise TypeError(
            f"a wrapper type cannot wrap an element stored by {base_field_cls.__name__}: "
            f"absence is only defined for PrimitiveField storage (a bare value or None). "
            f"Wrap a primitive-shaped IType instead."
        )

    cached = _ABSENCE_TOLERANT_FIELDS.get(base_field_cls)
    if cached is not None:
        return cached

    class _AbsenceTolerantField(base_field_cls):
        """``base_field_cls``, plus the ability to hold absence."""

        def _set_own(self, value: Any) -> None:
            if value is None:
                # Past the element's own _set_own, whose coercion rejects None.
                PrimitiveField._set_own(self, None)
                return
            super()._set_own(value)

        def get_stored_type(self) -> type[IType]:
            """Return the element type, which is what travels on an edge.

            ``type_cls`` stays the wrapper, so a promoted ``OPTIONAL[INT]``
            renders as an ordinary ``INT`` pin and links to one with no
            adapter, while the widget and identity still see the wrapper.
            """
            element = self.type_cls.element_type_cls
            assert element is not None  # __class_getitem__ always sets it
            return element

        def accepts_absence(self) -> bool:
            """Always True: this field class exists to hold ``None``."""
            return True

    _AbsenceTolerantField.__name__ = f"AbsenceTolerant{base_field_cls.__name__}"
    _AbsenceTolerantField.__qualname__ = _AbsenceTolerantField.__name__
    _ABSENCE_TOLERANT_FIELDS[base_field_cls] = _AbsenceTolerantField
    return _AbsenceTolerantField


#: Absence-holding field classes, keyed by the field class they extend.
_FIELDS_HOLDING_ABSENCE: dict[type, type] = {}


def _field_holding_absence(base_field_cls: type) -> type:
    """Return *base_field_cls* extended to hold ``None`` as its own value, keeping its stored type.

    For a type whose wire type ``holds_absence``. A ``PrimitiveField`` subclass
    stores ``None`` past its own coercion; a ``BaseField`` subclass does too and
    also starts and resets absent when its default kwargs are empty. Any other
    field class is returned unchanged: it decides for itself what it holds.
    Cached, so one field class yields one extension.
    """
    from .fields import BaseField, PrimitiveField

    cached = _FIELDS_HOLDING_ABSENCE.get(base_field_cls)
    if cached is not None:
        return cached

    if issubclass(base_field_cls, PrimitiveField):

        class _PrimitiveHoldingAbsence(base_field_cls):
            def _set_own(self, value: Any) -> None:
                if value is None:
                    # Past the subclass's own _set_own, whose coercion rejects None.
                    PrimitiveField._set_own(self, None)
                    return
                super()._set_own(value)

            def accepts_absence(self) -> bool:
                """Always True: a field on a wire that holds absence."""
                return True

        extended: type = _PrimitiveHoldingAbsence
    elif issubclass(base_field_cls, BaseField):

        class _BaseHoldingAbsence(base_field_cls):
            def _default_instance(self) -> Any:
                # Empty default kwargs mean absent (Q22), not the type built with no arguments.
                return super()._default_instance() if self.default_kwargs else None

            def _set_own(self, value: Any) -> None:
                if value is None:
                    self._container = None
                    return
                super()._set_own(value)

            def accepts_absence(self) -> bool:
                """Always True: a field on a wire that holds absence."""
                return True

        extended = _BaseHoldingAbsence
    else:
        return base_field_cls

    extended.__name__ = f"{base_field_cls.__name__}HoldingAbsence"
    extended.__qualname__ = extended.__name__
    _FIELDS_HOLDING_ABSENCE[base_field_cls] = extended
    return extended


def _wrapped_identity(wrapper_identity: Any, element_type_cls: type[IType]) -> Any:
    """Return *wrapper_identity* with the element's colour and widget properties merged in.

    ``registry_key`` and ``widget_key`` stay the wrapper's, so a saved graph
    resolves back to it and its own widget renders the row. The element
    contributes ``color`` and its declared widget properties, which the
    wrapper's own properties override, so ``OPTIONAL[VEC3F]`` reaches
    ``VectorWidget`` with the ``vec_meta`` it needs and an optional int keeps
    INT's hue. Returns *wrapper_identity* unchanged when the element has no
    identity.
    """
    import dataclasses

    element_identity = getattr(element_type_cls, "class_identity", None)
    if element_identity is None:
        return wrapper_identity
    element_props = (getattr(element_identity, "widget_config", None) or {}).get("properties", {})
    wrapper_props = (getattr(wrapper_identity, "widget_config", None) or {}).get("properties", {})
    return dataclasses.replace(
        wrapper_identity,
        color=element_identity.color,
        widget_config={"properties": {**element_props, **wrapper_props}},
    )


class WrapperType[T](IType, ABC):
    """One value of another IType, or absence. The fourth type family.

    A wrapper qualifies one element type with a state that type cannot express
    on its own: ``OPTIONAL[INT]`` is an int that may also be nothing. Use it
    when a value's domain needs a member the element type has no room for, and
    where borrowing one of the element's values as a sentinel would corrupt
    its range.

    While a value is present, reads and writes are the element's, unchanged —
    ``OPTIONAL[INT]`` keeps ``INTField``'s int coercion, so an optional int
    and a plain int answer identically for the same write. Storage is the
    element's own field class made absence-tolerant, so the cell holds a bare
    value or ``None`` and a worker reads exactly that.

    A parameterization carries its own ``class_identity``, merging the
    element's colour and widget properties into the wrapper's keys (see
    ``_wrapped_identity``). It counts as a scalar everywhere else, so adapter
    resolution and pin rendering treat it as one value and not a collection.
    Not a ``CompoundType``, whose predicate means "container of N" and is
    dispatched on — see ADR 0033.

    Declare one by decorating it; ``field_class`` and ``element_type_cls`` are
    derived from the element at parameterization time and must not be set::

        @type(default={'value': None}, widget_key=widget_keys.OPTIONAL_WIDGET)
        class OPTIONAL(WrapperType[T]):
            '''docstring'''

        OPTIONAL[INT]                      # cached: identical on re-subscript
        OPTIONAL[INT].element_type_cls     # INT
        setting[OPTIONAL[INT]](None, min=1, max=1000, label="Top K")

    Subscripting raises ``TypeError`` unless the element declares a
    ``field_class`` stored by a ``PrimitiveField``, and a wrapper may not wrap
    another wrapper.
    """

    field_class: type[DataField[Any]] | None = None

    #: Cache of parameterized classes; cleared by the @type decorator on reload.
    _parameterized_cache: dict[Any, type] = {}

    def __init__(self, value: Any = None, **kwargs: Any) -> None:
        """Wrap *value*, where ``None`` means absence and is not an error."""
        if value is None and "value" in kwargs:
            value = kwargs["value"]
        self._value: Any = value

    @property
    def value(self) -> Any:
        """The wrapped value, or ``None`` for absence."""
        return self._value

    def to_dict(self) -> dict:
        """Serialize, delegating a present value to the element's own encoding."""
        if self._value is None:
            return {"value": None}
        element = self.element_type_cls
        if isinstance(element, type) and issubclass(element, IType):
            return element(value=self._value).to_dict()  # type: ignore[call-arg]
        return {"value": self._value}

    @classmethod
    def from_dict(cls, data: dict) -> Any:
        """Deserialize to the bare value, or ``None``.

        A missing or null ``value`` reads back as absence, not as the
        element's default.
        """
        if data.get("value") is None:
            return None
        element = cls.element_type_cls
        if isinstance(element, type) and issubclass(element, IType):
            return element.from_dict(data)
        return data.get("value")

    @classmethod
    def __class_getitem__(cls, element_type_cls: type[IType]):
        """Return the parameterized wrapper for *element_type_cls*, cached.

        Derives an absence-tolerant ``field_class`` from the element and
        merges the element's appearance into a per-parameterization identity.
        A ``TypeVar`` is handed to ``Generic``, so the generic declaration
        ``class OPTIONAL(WrapperType[T])`` works.

        Raises:
            TypeError: If the element is itself a wrapper, or declares no
                ``field_class``, or is not stored by a ``PrimitiveField``.
        """
        if not isinstance(element_type_cls, type):
            # A TypeVar, not an element: this is the generic DECLARATION
            # (``class OPTIONAL(WrapperType[T])``), not a parameterization.
            # Hand it back to Generic — deriving a field class from a TypeVar
            # would fail, and there is nothing to cache.
            return super().__class_getitem__(element_type_cls)

        if not hasattr(cls, "_parameterized_cache"):
            cls._parameterized_cache = {}

        cache_key = (cls, element_type_cls)
        if cache_key in cls._parameterized_cache:
            return cls._parameterized_cache[cache_key]

        if issubclass(element_type_cls, WrapperType):
            # Absence has no degrees: a second wrapper can only mean the first.
            # Caught here rather than surfacing later as a widget-delegation
            # failure far from the declaration that caused it.
            raise TypeError(
                f"{cls.__name__}[{element_type_cls.__name__}] is not a valid type — "
                f"a wrapper type cannot wrap another wrapper type. Wrap the inner "
                f"element type directly."
            )

        element_field_cls = getattr(element_type_cls, "field_class", None)
        if element_field_cls is None:
            raise TypeError(
                f"{cls.__name__}[{getattr(element_type_cls, '__name__', element_type_cls)!r}]: "
                f"the element type declares no field_class, so it has no storage to "
                f"make absence-tolerant."
            )

        class_name = f"{cls.__name__}[{element_type_cls.__name__}]"
        attrs: dict[str, Any] = {
            "element_type_cls": element_type_cls,
            "field_class": _absence_tolerant_field(element_field_cls),
            # Share the cache
            "_parameterized_cache": cls._parameterized_cache,
        }
        if hasattr(cls, "class_identity"):
            attrs["class_identity"] = _wrapped_identity(cls.class_identity, element_type_cls)
        if hasattr(cls, "class_library"):
            attrs["class_library"] = cls.class_library

        # Use the parent class's metaclass explicitly (prevents ABC/metaclass issues)
        metaclass = type(cls)
        parameterized_cls = metaclass(class_name, (cls,), attrs)  # type: ignore[misc]

        cls._parameterized_cache[cache_key] = parameterized_cls
        return parameterized_cls
