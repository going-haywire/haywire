"""Read-only schema introspection over a single live ``BaseNode`` instance.

Answers what ports and settings a node declares, from an already-built
instance. It neither constructs nodes nor reads live state — values, links and
promotion are not part of what it reports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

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
    stored_type: str | None = None
    """The registry key of the type a value travels on an edge as: ``INT`` for an
    ``OPTIONAL[INT]`` port, else ``data_type``. Auto-wiring compares this key."""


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


def _port_type_key(port: Any) -> str | None:
    """The port's concrete data-type registry key, or ``None`` when the port carries no type identity."""
    identity = getattr(port.type_cls, "class_identity", None)
    return getattr(identity, "registry_key", None)


def _stored_type_key(port: Any) -> str | None:
    """The registry key of the type the port's values travel as, or ``None`` for a port without a field."""
    try:
        stored = port.stored_type
    except AttributeError:
        return None
    identity = getattr(stored, "class_identity", None)
    return getattr(identity, "registry_key", None)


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
                    stored_type=_stored_type_key(port),
                )
            )
        return rows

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
