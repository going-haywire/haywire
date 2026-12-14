"""Wire types: how a value travels between ports, and what the framework does with the edge.

Every port has a data type, and the data type declares its wire type. The data
type says what the value is; the wire type says how it travels. A wire type is
a class that is never instantiated. Its metadata is class attributes, and
``__init_subclass__`` gives it an id and records it in an id map. Framework
code branches on a wire type's ``role``, never on which wire type it is.

Two pins connect when their wire keys match (``wires_match``): equal wire type
ids, or a slot whose wire is not known yet, whose key is ``WILDCARD``: a bare ``ADD``,
or a port of an open type (``is_open``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from enum import Enum
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from haywire.core.library.utils import WIRE, derive_library_identity, reg_key
from haywire.core.types.enums import Propagation

if TYPE_CHECKING:
    from haywire.core.settings.settings_edge import EdgeSettings

#: The wire key of a slot whose wire is not known yet (a bare ``ADD``, a port of an open
#: type), which any wire type connects to.
WILDCARD = "*"

# id -> WireType subclass, filled by WireType.__init_subclass__.
_WIRE_BY_ID: dict[str, type[WireType]] = {}


class WireRole(Enum):
    """What the framework does with an edge, decided by the edge's wire type.

    The set is closed: framework code branches on the role, so a new role is a
    framework change.

    - ``DEPENDENT``: assembly walks it backward from the node that needs the value.
    - ``SEQUENCE``: the VM walks it forward, in execution order.
    - ``IMMEDIATE``: takes effect on write, with no engine involved.
    - ``VISUAL``: drawn and saved, never executed.
    """

    DEPENDENT = "dependent"
    SEQUENCE = "sequence"
    IMMEDIATE = "immediate"
    VISUAL = "visual"


class ArrowAt(Enum):
    """The end of a computed edge its arrow head is drawn at.

    A computed edge's wire type declares no style bag; its head comes from the
    graph's edge defaults and sits where the wire type's ``arrow_at`` says.

    - ``INLET``: at the inlet end, pointing into the inlet's pin.
    - ``OUTLET``: at the outlet end, pointing back into the outlet's pin.
    - ``NONE``: no head, whatever the graph sets.
    """

    INLET = "inlet"
    OUTLET = "outlet"
    NONE = "none"


class WireType:
    """How a value travels between two ports, and how its pins look.

    Subclass it and name the subclass in ``@type(wire_type=...)``. It is never
    instantiated. A subclass that sets ``role`` is registered under the id
    ``"<library>:wire:<ClassName>"``; setting ``id`` replaces the last segment.
    Compare wire types by ``id``: a hot reload makes a new class object under
    the same id.

    Attributes:
        role: What the framework does with an edge of this wire type.
        propagation: The modes an edge may take. The first is the default, a
            single entry locks it, and an empty tuple means the edge has none.
        pin_kind: The key the skin's ``PinIconResolver`` looks up in its icon
            map, such as ``"control"``. It is not an icon; a type names its own.
        arrow_at: The end a computed edge of this wire type draws its arrow head at;
            see ``ArrowAt``.
        holds_absence: Fields of types declared on this wire type can hold ``None``,
            meaning "no value", and pools of them drop an absent entry.
        on_stage: Whether pins and edges of this wire type appear in a graph's stage view.
        style: The ``EdgeSettings`` subclass each edge of this wire type carries,
            holding what the user may set per edge, or ``None`` for a computed
            edge whose look comes from its pins and the graph's edge defaults.
        id: The registry id, set when the class is defined.

    Raises:
        ValueError: When a class from another module already holds the derived id.
        TypeError: When ``style`` is neither ``None`` nor an ``EdgeSettings`` subclass.

    Example::

        class ControlWire(WireType):
            role = WireRole.SEQUENCE
            propagation = (Propagation.EAGER, Propagation.LAZY)
            pin_kind = "control"

        @type(wire_type=ControlWire, default={"value": {}})
        class EXEC(PrimitiveType[dict]): ...

        ControlWire.id  # "haywire-core:wire:ControlWire"
    """

    role: ClassVar[WireRole]
    propagation: ClassVar[tuple[Propagation, ...]] = ()
    pin_kind: ClassVar[str] = ""
    arrow_at: ClassVar[ArrowAt] = ArrowAt.INLET
    holds_absence: ClassVar[bool] = False
    on_stage: ClassVar[bool] = False
    style: ClassVar[type[EdgeSettings] | None] = None
    id: ClassVar[str]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if getattr(cls, "role", None) is None:
            return
        style = cls.__dict__.get("style")
        if style is not None:
            # Imported here: settings import the builtin types, which import wire types.
            from haywire.core.settings.settings_edge import EdgeSettings

            if not (isinstance(style, type) and issubclass(style, EdgeSettings)):
                raise TypeError(
                    f"{cls.__qualname__}.style must be an EdgeSettings subclass or None, got {style!r}"
                )
        segment = cls.__dict__.get("id", cls.__name__)
        wire_id = reg_key(derive_library_identity(cls).name, WIRE, segment)
        existing = _WIRE_BY_ID.get(wire_id)
        if existing is not None and (existing.__module__, existing.__qualname__) != (
            cls.__module__,
            cls.__qualname__,
        ):
            raise ValueError(
                f"Wire type id collision: {cls.__module__}.{cls.__qualname__} and "
                f"{existing.__module__}.{existing.__qualname__} both derive id={wire_id!r}"
            )
        # The same module and qualname is a hot reload: the new class replaces the old.
        cls.id = wire_id
        _WIRE_BY_ID[wire_id] = cls

    @classmethod
    def clamp(cls, mode: Propagation | None) -> Propagation | None:
        """Return *mode* when this wire type allows it, else its default; ``None`` when it allows none."""
        if not cls.propagation:
            return None
        return mode if mode in cls.propagation else cls.propagation[0]


def get_wire_type(wire_id: str) -> type[WireType] | None:
    """Return the wire type registered under *wire_id*, or ``None``."""
    return _WIRE_BY_ID.get(wire_id)


def declaring_type_of(type_cls: Any) -> tuple[Any, type[WireType]] | None:
    """Return the type that declares the wire type of *type_cls*, with that wire type, or ``None``.

    A type that declares a wire type in its identity is its own declarer. A
    container or wrapper that declares none (``ARRAY[T]``, ``POOLED[T]``,
    ``ADD[T]``) yields its element's declarer, through any nesting. A bare
    ``ADD``, a type without an identity and ``None`` yield ``None``.
    """
    current = type_cls
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        identity = getattr(current, "class_identity", None)
        wire = getattr(identity, "wire_type", None)
        if wire is not None:
            return current, wire
        current = getattr(current, "element_type_cls", None)
    return None


def is_unbound(element: Any) -> bool:
    """Whether *element*, a type's ``element_type_cls``, is an item type left unset.

    A container named without its items (``ARRAY``) keeps its type parameter there.
    """
    return isinstance(element, TypeVar)


def is_open(type_cls: Any) -> bool:
    """Whether *type_cls* leaves an item type unset, at any depth: ``ARRAY``, ``ADD[ARRAY]``.

    An open type declares no wire type of its own: a container travels on its items'
    wire, and its items are known only once something connects. So a port of an open type
    takes any wire (``WILDCARD``), and an edge into it passes any items through; the edge
    still needs the same shape (a container into a container). ``ARRAY[STRING]``, a scalar
    and a bare ``ADD`` are not open.
    """
    current = type_cls
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        element = getattr(current, "element_type_cls", None)
        if is_unbound(element):
            return True
        current = element if getattr(element, "class_identity", None) is not None else None
    return False


def wire_type_of(type_cls: Any) -> type[WireType] | None:
    """Return the wire type values of *type_cls* travel on, or ``None``.

    A type answers with the wire type its identity declares. A container or
    wrapper that declares none (``ARRAY[T]``, ``POOLED[T]``, ``ADD[T]``)
    answers with its element's, through any nesting. A bare ``ADD``, a type
    without an identity and ``None`` answer ``None``. See ``declaring_type_of``.
    """
    declared = declaring_type_of(type_cls)
    return declared[1] if declared is not None else None


def wires_match(a: str | None, b: str | None) -> bool:
    """Return whether two pins with wire keys *a* and *b* may be linked.

    True for equal wire type ids, and when exactly one key is ``WILDCARD`` (a bare
    ``ADD`` slot, or a port of an open type). Two wildcards do not match: the edge
    would have no wire type to take. A key of ``None`` (a port without a wire type) matches nothing.
    """
    if a is None or b is None:
        return False
    if a == WILDCARD and b == WILDCARD:
        return False
    return a == b or a == WILDCARD or b == WILDCARD


#: The directions a new node's port may have to take a wire dragged from a pin of each direction.
_FITTING_DIRECTIONS = {
    "outlet": ("inlet", "swinglet"),
    "swinglet": ("inlet", "swinglet"),
    "inlet": ("outlet", "swinglet"),
}


def port_fits(
    dragged_direction: str,
    dragged_wire: str | None,
    dragged_type: Sequence[str],
    direction: str,
    wire: str | None,
    stored: Sequence[str],
    *,
    declared: Sequence[str] = (),
    adapts: Callable[[Sequence[str], Sequence[str]], bool] | None = None,
    loose: bool = False,
    hidden: bool = False,
) -> bool:
    """Return whether a port of a new node takes a wire dragged from a pin.

    The port must face the dragged pin (an inlet for a dragged outlet or swinglet, an outlet
    for a dragged inlet; a swinglet is both) and its wire key must match (``wires_match``).
    Its type must fit the drag's:

    - **exactly**, as auto-wiring decides: the type the port's values travel as (*stored*)
      is the drag's, link by link from the outside. Where one of the two stops early (a
      bare ``ARRAY``) the other's further links are taken, so ``ARRAY`` fits
      ``ARRAY[STRING]``;
    - with *adapts*, also when the value converts on the edge: *adapts* says the type the
      value leaves converts into the type it arrives at (an ``INT`` drag into a ``FLOAT``
      inlet; see ``Conversions``). Node search lists adapted fits between exact and loose
      ones; auto-wiring takes one when no port fits exactly;
    - with *loose*, also when the drag's type occurs anywhere in the port's type as
      declared (*declared*): ``STRING`` fits a ``POOLED[STRING]`` port exactly and an
      ``ARRAY[STRING]`` one loosely. Node search lists loose fits after exact ones;
      auto-wiring takes none.

    A type is a chain of names, outermost first (``("ARRAY", "STRING")``); a name is a
    registry key or its id (``STRING``), in any case. A hidden port never fits.

    Args:
        dragged_direction: The dragged pin's direction: ``"inlet"``, ``"outlet"`` or
            ``"swinglet"``.
        dragged_wire: The dragged pin's wire key, or ``None`` when any wire will do (a
            typed search token).
        dragged_type: The chain of the type the dragged pin's values travel as; empty when
            any type will do.
        direction: The port's direction, one of the above or ``"config"``.
        wire: The port's wire key.
        stored: The chain of the type the port's values travel as: ``(INT,)`` for an
            ``OPTIONAL[INT]`` port, ``(ARRAY, STRING)`` for ``POOLED[ARRAY[STRING]]``.
        declared: The chain of the port's type as declared, for *loose*.
        adapts: Whether an edge converts a value of the first type into the second, each a
            chain as above, for an adapted fit; ``None`` counts none.
        loose: Whether a loose fit counts.
    """
    if hidden or direction not in _FITTING_DIRECTIONS.get(dragged_direction, ()):
        return False
    if dragged_wire is not None and not wires_match(dragged_wire, wire):
        return False
    if not dragged_type or _chains_meet(dragged_type, stored):
        return True
    if adapts is not None and stored:
        # The value leaves the outlet end: the dragged pin unless it is an inlet.
        ends = (stored, dragged_type) if dragged_direction == "inlet" else (dragged_type, stored)
        if adapts(*ends):
            return True
    return loose and any(_chains_meet(dragged_type, declared[start:]) for start in range(len(declared)))


def _chains_meet(names: Sequence[str], keys: Sequence[str]) -> bool:
    """Whether every name of *names* names its key of *keys*, until the shorter chain stops."""
    return bool(keys) and all(type_named(name, key) for name, key in zip(names, keys, strict=False))


def type_named(name: str, key: str) -> bool:
    """Whether *name* is the registry key *key* or its id (``STRING``), ignoring case."""
    wanted = name.lower()
    return wanted in (key.lower(), key.rsplit(":", 1)[-1].lower())
