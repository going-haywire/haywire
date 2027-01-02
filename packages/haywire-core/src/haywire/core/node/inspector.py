"""Read-only schema introspection over a single live ``BaseNode`` instance.

Answers what ports and settings a node declares, from an already-built
instance. It neither constructs nodes nor reads live state — values, links and
promotion are not part of what it reports.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from haywire.core.types.wire import port_fits

if TYPE_CHECKING:
    from haywire.core.node.base import BaseNode


@dataclass(frozen=True)
class PortInfo:
    id: str
    direction: str
    label: str
    description: str
    wire_type: str | None
    """The wire type's id, ``"*"`` for a bare ``ADD`` slot, ``None`` for a config port."""
    role: str | None
    """The wire type's role value, such as ``"dependent"``; ``None`` without a wire type."""
    data_type: str | None
    hidden: bool
    deprecation: str
    type_chain: tuple[str, ...] = ()
    """The port's type written out, outermost first: ``(POOLED, ARRAY, STRING)`` for a
    ``POOLED[ARRAY[STRING]]`` port, each a registry key; empty without a type identity."""
    stored_chain: tuple[str, ...] = ()
    """The type a value travels on an edge as, written out the same way: ``(ARRAY, STRING)``
    for that port, ``(INT,)`` for ``OPTIONAL[INT]``. Auto-wiring compares this one."""
    has_own_description: bool = False
    """Whether ``description`` is the port's own, written for it (see ``own_description``)."""


@dataclass(frozen=True)
class SettingInfo:
    name: str
    bag: str
    label: str
    description: str
    category: str
    default: Any
    type_name: str | None
    validator_name: str | None
    validator_doc: str | None


def _port_direction(port: Any) -> str:
    """Four-way port direction: ``'swinglet'``, ``'inlet'``, ``'outlet'`` or ``'config'``.

    ``'swinglet'`` is checked first, since a swinglet is also an inlet and an outlet;
    ``'config'`` is for a port that is none of them.
    """
    if port.is_swinglet():
        return "swinglet"
    if port.is_inlet():
        return "inlet"
    if port.is_outlet():
        return "outlet"
    return "config"


def own_description(port: Any) -> str:
    """Return the port's description when it has one of its own, else ``""``.

    A port given no description takes its type's, which every port of that type
    repeats: it tells a reader what the type is, not what the value means on this
    node, so it does not count as the port's own.
    """
    description = getattr(port, "description", "") or ""
    identity = getattr(getattr(port, "type_cls", None), "class_identity", None)
    return description if description != getattr(identity, "description", "") else ""


def _port_type_key(port: Any) -> str | None:
    """The port's concrete data-type registry key, or ``None`` when the port carries no type identity."""
    identity = getattr(port.type_cls, "class_identity", None)
    return getattr(identity, "registry_key", None)


#: Deeper than any type a node declares; stops a type that names itself as its element.
_CHAIN_LIMIT = 8


def _type_chain(type_cls: Any) -> tuple[str, ...]:
    """The registry keys of *type_cls* and its elements, outermost first.

    Every type family names its element as ``element_type_cls`` (``ARRAY[STRING]`` →
    ``STRING``), so a wrapper added later needs no case here. The walk stops at an element
    without a registry key: a Python type (``STRING``'s ``str``) or none (a bare ``ARRAY``).
    """
    keys: list[str] = []
    while type_cls is not None and len(keys) < _CHAIN_LIMIT:
        key = getattr(getattr(type_cls, "class_identity", None), "registry_key", None)
        if not isinstance(key, str):
            break
        keys.append(key)
        element = getattr(type_cls, "element_type_cls", None)
        type_cls = None if element is type_cls else element
    return tuple(keys)


def _stored_chain(port: Any) -> tuple[str, ...]:
    """The chain of the type the port's values travel as; empty for a port without a field."""
    try:
        stored = port.stored_type
    except AttributeError:
        return ()
    return _type_chain(stored)


def _validator_fields(descriptor: Any) -> tuple[str | None, str | None]:
    validator = getattr(descriptor, "_validator", None)
    if validator is None:
        return None, None
    name = getattr(validator, "__name__", None)
    doc_lines = (getattr(validator, "__doc__", None) or "").strip().splitlines()
    doc = doc_lines[0].strip() if doc_lines else None
    return name, doc


class NodeInstanceInspector:
    """Wrap a built BaseNode and answer its schema questions."""

    def __init__(self, node: BaseNode) -> None:
        self._node = node

    def ports(self) -> list[PortInfo]:
        rows: list[PortInfo] = []
        for pid, port in self._node.ports.items():
            rows.append(
                PortInfo(
                    id=pid,
                    direction=_port_direction(port),
                    label=port.label or "",
                    description=port.description or "",
                    wire_type=port.wire_key,
                    role=port.wire_type.role.value if port.wire_type is not None else None,
                    data_type=_port_type_key(port),
                    hidden=bool(port.hidden),
                    deprecation=port.deprecation_warning or "",
                    type_chain=_type_chain(getattr(port, "type_cls", None)),
                    stored_chain=_stored_chain(port),
                    has_own_description=bool(own_description(port)),
                )
            )
        return rows

    def port_taking(
        self,
        dragged_direction: str,
        dragged_wire: str | None,
        dragged_type: Sequence[str],
        adapts: Callable[[Sequence[str], Sequence[str]], bool] | None = None,
    ) -> str | None:
        """Return the id of the first port that takes a wire dragged from a pin, or ``None``.

        A port that fits exactly wins over one that takes the value only through adapters
        (*adapts*), wherever it stands; see ``port_fits`` for the arguments. Auto-wiring
        connects a node made during a drag to this port.
        """
        ports = self.ports()
        for adapted in (None, adapts) if adapts is not None else (None,):
            for port in ports:
                if port_fits(
                    dragged_direction,
                    dragged_wire,
                    dragged_type,
                    port.direction,
                    port.wire_type,
                    port.stored_chain,
                    adapts=adapted,
                    hidden=port.hidden,
                ):
                    return port.id
        return None

    def settings(self) -> list[SettingInfo]:
        rows: list[SettingInfo] = []
        for accessor, bag in self._node.list_setting_bags().items():
            for name, descriptor in type(bag)._settings_descriptors().items():
                default = descriptor._default
                resolved = default() if callable(default) else default
                itype = getattr(descriptor, "_type", None)
                vname, vdoc = _validator_fields(descriptor)
                rows.append(
                    SettingInfo(
                        name=name,
                        bag=accessor,
                        label=descriptor._label or "",
                        description=descriptor._description or "",
                        category=descriptor._category or "root",
                        default=resolved,
                        type_name=getattr(itype, "__name__", None),
                        validator_name=vname,
                        validator_doc=vdoc,
                    )
                )
        return rows
