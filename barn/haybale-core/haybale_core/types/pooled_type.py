"""The ``POOLED`` compound type and its field, ``PooledField``.

A pooled inlet takes many edges and keeps one value per edge, keyed by edge id.
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass, field
from typing import Any, TypeVar, cast

from haywire.api import CompoundType, DataField, IType, PortType, WireRole, declaring_type_of, type

T = TypeVar("T")

# ============================================================================
# TYPE DEFINITION
# ============================================================================


@type(
    label="Pooled",
    description="Multi-source aggregation",
    color="#9c27b0",
    default={"value": {}},
)
class POOLED(CompoundType[T]):
    """An inlet that takes many edges and keeps one value per edge.

    The worker reads a pooled inlet as a dict from the id of each feeding edge to that
    edge's value, unwrapped (`42.0`, not `FLOAT(42.0)`). The keys are edge ids, not
    node ids: two edges from one node give two entries.

    ```python
    POOLED[FLOAT].as_inlet("values")
    POOLED[MeshData].as_inlet("mesh_collection")
    ```

    A pooled port is inlet-only: `as_outlet` raises; fan out with `ARRAY[T].as_outlet`.
    The port takes its element type's colour and wire type, and `as_inlet` refuses a
    `wire_type`. A control element type is refused. When the element type holds absence,
    an edge that delivers nothing drops out of the dict.
    """

    field_class: builtins.type[DataField] | None = None  # Will be set to PooledField after it's defined

    # ========================================================================
    # HOOKS - Override to customize behavior
    # ========================================================================

    @classmethod
    def _validate_port_type(cls, port_type: PortType) -> None:
        """Refuse any port but an inlet.

        Raises:
            ValueError: If ``port_type`` is not ``PortType.INLET``.
        """
        if port_type != PortType.INLET:
            raise ValueError("POOLED supports inlets only: pooled fields aggregate multiple inputs.")

    @classmethod
    def _configure_port(cls, port, **context) -> None:
        """Take the colour of the element that declares the wire type; refuse a control element."""
        declared = declaring_type_of(port.type_cls.element_type_cls)
        if declared is None:
            return
        element, wire = declared
        port.color = element.class_identity.color
        if wire.role is WireRole.SEQUENCE:
            # The pool pulls every linked outlet, so a source that never fired
            # contributes its empty payload `{}`, which reads as a fired empty payload.
            raise ValueError(
                "POOLED cannot have a control element type: the pool holds the empty "
                "payload of a source that never fired, indistinguishable from a fired one"
            )

    @property
    def value(self):
        """Raise ``NotImplementedError``: ``POOLED`` describes a port and has no instances."""
        raise NotImplementedError("POOLED is a type descriptor, not instantiable")


# ============================================================================
# FIELD DEFINITION
# ============================================================================


@dataclass
class PooledField(DataField):
    """The field of a ``POOLED`` port: one unwrapped value per feeding edge, keyed by edge id.

    Each edge's write sets or replaces its own entry, and removing the edge removes the
    entry. The field has no value besides its edges' values: a write without an edge id
    raises. ``get_value`` returns the whole mapping, ``get_values_list`` only the values.

    Example::

        field.set_value(42.0, source_id="edge-a")
        field.set_value(15.0, source_id="edge-b")
        field.get_value()  # {"edge-a": 42.0, "edge-b": 15.0}
        field.remove_source("edge-a")
        field.get_value()  # {"edge-b": 15.0}
    """

    def keeps_value_per_source(self) -> bool:
        """True: a pooled field keeps one value per source edge."""
        return True

    def accepts_own_value(self) -> bool:
        """A pooled field holds only its sources' values."""
        return False

    def accepts_absence(self) -> bool:
        """True when the element type's fields hold absence; ``None`` then removes its source's entry."""
        return self._element_holds_absence

    _sources: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _default_kwargs: dict[str, Any] = field(default_factory=dict)
    _element_holds_absence: bool = field(default=False, init=False, repr=False)

    def __post_init__(self):
        """Initialize pooled field."""
        super().__post_init__()

        # Optional debug seed: callers normally don't pass a default — pooled
        # ports get filled by source connections at runtime. The "value" key
        # is kept as an escape hatch for simulating sources during debugging
        # or tests. Stored as-is, matching ``set_value``.
        initial_dict = self._default_kwargs.get("value", {})
        self._sources = dict(initial_dict)

        # Absence from a source means the source has no value: its entry goes.
        element = getattr(self.type_cls, "element_type_cls", None)
        create = getattr(element, "create_field", None)
        self._element_holds_absence = create is not None and create().accepts_absence()

    def get_value(self) -> dict[str, Any]:
        """Return a copy of the pool: each feeding edge's id mapped to that edge's unwrapped value.

        Returns:
            A new dict such as ``{"edge-a": 42.0, "edge-b": 15.0}``; empty when no edge
            has delivered a value.
        """
        return dict(self._sources)

    def set_value(self, value: Any, source_id: str | None = None) -> None:
        """Set the entry of the edge ``source_id`` to ``value``.

        A value equal to the edge's current entry changes nothing. For an element type
        that holds absence, ``None`` removes the edge's entry instead, and does nothing
        without a ``source_id``.

        Args:
            value: The edge's value, stored as given.
            source_id: The id of the edge that delivers ``value``.

        Raises:
            ValueError: If ``source_id`` is ``None`` and ``value`` is not an absence
                this field holds.
        """
        if value is None and self._element_holds_absence:
            # With no source there is no entry to end.
            if source_id is not None:
                self.remove_source(source_id)
            return
        if source_id is None:
            raise ValueError("PooledField requires source_id")

        # Check if value actually changed
        if self._sources.get(source_id) == value:
            return

        # Update source (snapshot the old pool only when someone is listening)
        old = dict(self._sources) if self.on_changed.has_observers() else None
        self._sources[source_id] = value
        self.is_dirty = True
        if old is not None:
            self.fire(dict(self._sources), old)

    def get_stored_type(self) -> builtins.type[IType]:
        # other than most other fields, pooled field actually stores the element type
        element_type = self.type_cls.element_type_cls
        assert element_type is not None
        # element_type_cls is declared `type | None` because for PrimitiveType[T]
        # it holds a plain Python type (float, int, ...). POOLED is a
        # CompoundType, so here it is always an IType subclass — narrow to match
        # the contract every caller relies on (.class_identity / issubclass).
        return cast(builtins.type[IType], element_type)

    def _get_own(self) -> dict[str, Any]:
        """Return a copy of the per-source values; a pooled field has no value besides them."""
        return dict(self._sources)

    def _set_own(self, value: Any) -> None:
        """Refuse a write without a source.

        Raises:
            ValueError: Always; every pooled write names its source.
        """
        raise ValueError("PooledField requires source_id")

    def reset(self) -> None:
        """Remove every edge's entry."""
        self._sources.clear()
        self.is_dirty = True

    def has_data(self) -> bool:
        """Return whether any edge has an entry."""
        return len(self._sources) > 0

    # ========================================================================
    # POOLED-SPECIFIC HELPERS
    # ========================================================================

    def remove_source(self, source_id: str) -> None:
        """Remove the entry of a removed edge; an id with no entry changes nothing.

        Args:
            source_id: The id of the edge whose entry goes.
        """
        if source_id in self._sources:
            old = dict(self._sources) if self.on_changed.has_observers() else None
            del self._sources[source_id]
            self.is_dirty = True
            self.fire(dict(self._sources), old)

    def get_values_list(self) -> list[Any]:
        """Return the edges' values, in the order their edges first delivered one."""
        return list(self._sources.values())

    def get_source_ids(self) -> list[str]:
        """Return the ids of the edges that have an entry, in the order they first delivered one."""
        return list(self._sources.keys())


# Set field_class now that PooledField is defined
POOLED.field_class = PooledField
