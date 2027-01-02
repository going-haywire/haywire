"""The two boundary nodes that define a Subgraph's interface.

``SubgraphInputNode`` and ``SubgraphOutputNode`` ship carrying one port each: a
bare ``ADD`` **growing slot**. The collapse action derives the interface from the
edges that cross the selection and stamps those ports around the slot; from then
on they are the interface, and the Graph-node card mirrors their shape.

The interface is the user's, so an interface port is ``PortOrigin.RESOLVED`` and
carries a removal row, while the slot is ``DECLARED`` and permanent. Connecting
an interior port to the slot grows one more interface port — see ADR 0036.

Both are ``NodeType.BOUNDARY``, which carries neither the DATA nor the CONTROL
bit, so one pair of classes serves data and control crossings alike. That also
keeps them out of ``_execute``'s data-node shortcut, which skips a worker whose
node has no dirty port — a boundary node has nothing feeding it and must run
regardless.

They execute as ordinary nodes in the host's flow: the Subgraph Input copies the
card's inlet values onto its own outlets, and the Subgraph Output copies its
inlet values onto the card's outlets. Each write fires that port's own pipes, so
every value travels the rest of the way over real edges. Immediate values —
callback subscriptions — cross at wiring time instead, through ``hb_relay``;
see ``haywire.core.graph.subgraph_crossing``. Control reaches them
across virtual crossings the assembler's view supplies — see
``haywire.core.graph.subgraph_crossing``.

A boundary node carrying only its slot is legal because the nodes are
``NodeType.BOUNDARY`` — the structural validator accepts a boundary node with no
interface yet (see ``_validate_boundary_node``).

These nodes live in the framework-owned **builtin** library so headless graphs
can always load a Subgraph without importing any display-only library: they
never import the skin class, and render with whichever skin the graph's
default resolves to, like any other node.
"""

from __future__ import annotations

from typing import Any

from haywire.core.execution.execution_context import ExecutionContext
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.graph.subgraph_crossing import (
    RELAY_HANDLER,
    card_port_id,
    enter_crossing_id,
    exit_crossing_id,
)
from haywire.core.node import BaseNode, NodeType, node
from haywire.core.types import PortOrigin
from haywire.core.types.enums import PortType
from haywire.core.types.wire import WireRole, wire_type_of

#: Id prefix of the growing slot. Indices are never reused: a port id is baked
#: into the id of every edge attached to it, so renumbering detaches them.
_SLOT_PREFIX = "slot_"


class _GrowsInterface(BaseNode):
    """A boundary node's growing slot, and the interface ports it grows.

    Connecting an interior port to the bare ``ADD`` slot grows an interface port
    of that port's type and puts a fresh slot below it, so the node always ends
    in one open pin. The grown port is ``PortOrigin.RESOLVED``, so the user may
    remove it; the slot is ``DECLARED`` and permanent.

    A port whose type travels on a control wire grows a control port, which
    is what turns the Graph-node into a CONTROL node. See ADR 0036.
    """

    #: Subclass hook: the side this node's ports face.
    _SLOT_PORT_TYPE: PortType

    #: Subclass hook: name used in the "outside a Subgraph" assembly error.
    _BOUNDARY_LABEL: str

    #: Subclass hook: the growing slot's description.
    _SLOT_DESCRIPTION: str

    def _add_slot(self, index: int) -> None:
        """Add the growing slot at ``index``."""
        from haywire.barn.builtin.types import ADD

        factory = ADD.as_inlet if self._SLOT_PORT_TYPE is PortType.INLET else ADD.as_outlet
        # The rail skin falls back to the port id when a label is blank, so the
        # slot names itself for what connecting to it does.
        self.add(
            factory(
                id=f"{_SLOT_PREFIX}{index}",
                label="add",
                description=self._SLOT_DESCRIPTION,
                on_connect="hb_grow",
            )
        )

    def _next_slot_index(self) -> int:
        """One past the highest slot index in use."""
        used = [
            int(port.id[len(_SLOT_PREFIX) :])
            for port in self.get_all_ports()
            if port.id.startswith(_SLOT_PREFIX)
        ]
        return max(used) + 1 if used else 0

    def hb_grow(self, port, edge_wrapper) -> None:
        """Grow an interface port of the connected port's type, and a fresh slot.

        The new port takes the connected port's label, description, widget,
        default and ``operable``, so an interface grown by wiring starts out documented and
        presents the affordance its counterpart does — an interior port behind
        a 0..1 slider gives the card a 0..1 slider. All of it is the user's from
        then on: an interface port is ``RESOLVED``, and the Subgraph owns its
        own interface (ADR 0036).
        """
        from haywire.barn.builtin.types import ADD

        if port.type_cls is None or not issubclass(port.type_cls, ADD):
            # Already grown. The callback fires again whenever the edge is
            # re-linked — on load, on paste, on any revalidation — which must
            # not grow a second port.
            return

        other = edge_wrapper._outlet_port if port.is_inlet() else edge_wrapper._inlet_port
        if other is None:
            return

        incoming = other.stored_type

        # Retyped in place, keeping the slot's own id: the edge being linked is
        # already attached to it, and a port id is baked into that edge's id.
        factory = incoming.as_inlet if self._SLOT_PORT_TYPE is PortType.INLET else incoming.as_outlet
        kwargs: dict[str, Any] = {
            "id": port.id,
            "label": other.label or port.id,
            "description": other.description,
            "origin": PortOrigin.RESOLVED,
            "operable": other.operable,
        }
        if not other.is_immediate:
            # An immediate port's default is its own node's subscription, so the type's default stands.
            kwargs["default"] = other.default
        incoming_wire = wire_type_of(incoming)
        if (
            self._SLOT_PORT_TYPE is PortType.INLET
            and incoming_wire is not None
            and incoming_wire.role is WireRole.IMMEDIATE
        ):
            kwargs["on_change"] = RELAY_HANDLER
        if other.widget_key is not None:
            kwargs["widget_key"] = other.widget_key
            kwargs["widget_config"] = dict(other.widget_config)
        with self.rejig(include=[port.id]):
            self.add(factory(**kwargs))
        self._add_slot(self._next_slot_index())

    def worker(self, context: ExecutionContext) -> str | None:
        """Copy each cached pair and follow the matching crossing, if any.

        Both boundary nodes execute as this same copy-and-follow shape; only
        which ports are paired (:meth:`on_assembly`) differs between them.
        Immediate ports are never paired: they relay at wiring time
        (``hb_relay``).

        Returns:
            The crossing id ``context.control_pin`` maps to, or ``None`` when
            the Subgraph is crossed by data alone.
        """
        for source, target in self.cache.pairs:
            target.set_value(source.get_value())
        return self.cache.crossings.get(context.control_pin)

    def on_assembly(self) -> tuple[bool, str | None]:
        """Resolve this node's port pairing and control crossings against the card.

        Returns:
            ``(False, reason)`` when this node sits outside a Subgraph, or in
            one that no Graph-node stands for.
        """
        definition = self.wrapper.graph if self.wrapper else None
        if not isinstance(definition, SubgraphDefinition):
            return (False, f"a {self._BOUNDARY_LABEL} belongs inside a Subgraph")

        card_wrapper = definition.graph_node_wrapper()
        if card_wrapper is None:
            return (False, f"no Graph-node stands for Subgraph '{definition.key}'")

        pairs, crossings = self._resolve_pairs_and_crossings(card_wrapper.node)
        self.cache.pairs = pairs
        self.cache.crossings = crossings
        return (True, None)

    def _resolve_pairs_and_crossings(self, card: BaseNode) -> tuple[list[tuple[Any, Any]], dict[str, str]]:
        """Subclass hook: pair this node's ports with the card's, and map control crossings.

        Args:
            card: The Graph-node this node's Subgraph is the interior of.

        Returns:
            Pairs to copy in :meth:`worker`, each ``(source, target)``, and a
            crossing id per control port id, keyed as :meth:`worker` reads them.
        """
        raise NotImplementedError


@node(
    label="Subgraph Input",
    description="Defines the inlets of the Graph-node that owns this Subgraph.",
    node_type=NodeType.BOUNDARY,
    hidden=True,
    _is_subgraph_input=True,
)
class SubgraphInputNode(_GrowsInterface):
    """Carries only **outlets** — the values arriving from the parent graph.

    Named for the side it represents on the Graph-node card, not for its own
    ports: it is the card's *input* side, so inside the Subgraph it hands those
    values out. Each outlet here becomes one inlet on the Graph-node.

    Ships carrying only its growing slot. The collapse action stamps the
    interface around it, and connecting an interior inlet to the slot grows one
    more — so a Subgraph can gain an input at any time.
    """

    _SLOT_PORT_TYPE = PortType.OUTLET
    _SLOT_DESCRIPTION = "Link an interior inlet here to give the Graph-node an inlet of its type"
    _BOUNDARY_LABEL = "Subgraph Input"

    def init(self) -> None:
        # Only the growing slot. The collapse action stamps the interface around
        # it, choosing the port ids, so this node names no fixed interface id.
        self._add_slot(0)

    def _resolve_pairs_and_crossings(self, card: BaseNode) -> tuple[list[tuple[Any, Any]], dict[str, str]]:
        """Pair this node's outlets with the card inlets they are copied from.

        Also resolves which control outlet each ``enter_`` crossing leads to, so
        the worker neither scans ports nor takes a crossing id apart.
        """
        pairs: list[tuple[Any, Any]] = []
        crossings: dict[str, str] = {}
        for outlet in self.get_ports(is_port_type=PortType.OUTLET, has_pin=True):
            card_inlet_id = card_port_id(outlet.id, is_inlet=True)
            source = card.ports.get(card_inlet_id)
            if source is not None and not outlet.is_immediate:
                pairs.append((source, outlet))
            if outlet.has_role(WireRole.SEQUENCE):
                crossings[enter_crossing_id(card_inlet_id)] = outlet.id
        return pairs, crossings


@node(
    label="Subgraph Output",
    description="Defines the outlets of the Graph-node that owns this Subgraph.",
    node_type=NodeType.BOUNDARY,
    hidden=True,
    _is_subgraph_output=True,
)
class SubgraphOutputNode(_GrowsInterface):
    """Carries only **inlets** — the values leaving for the parent graph.

    Named for the side it represents on the Graph-node card, not for its own
    ports: it is the card's *output* side, so inside the Subgraph it collects
    those values in. Each inlet here becomes one outlet on the Graph-node.

    Ships carrying only its growing slot. The collapse action stamps the
    interface around it, and connecting an interior outlet to the slot grows one
    more — so a Subgraph can gain an output at any time.
    """

    _SLOT_PORT_TYPE = PortType.INLET
    _SLOT_DESCRIPTION = "Link an interior outlet here to give the Graph-node an outlet of its type"
    _BOUNDARY_LABEL = "Subgraph Output"

    def init(self) -> None:
        # Only the growing slot. The collapse action stamps the interface around
        # it, choosing the port ids, so this node names no fixed interface id.
        self._add_slot(0)

    def hb_relay(self, port, value) -> None:
        """Copy an immediate inlet's write to the card's matching outlet at once.

        Does nothing while no card stands for this Subgraph; the card copies the
        value out itself when it reconciles (see ``GraphNode.reconcile_interface``).
        """
        if not port.is_immediate:
            return
        definition = self.wrapper.graph if self.wrapper else None
        if not isinstance(definition, SubgraphDefinition):
            return
        card = definition.graph_node_wrapper()
        target = card.node.ports.get(card_port_id(port.id, is_inlet=False)) if card is not None else None
        if target is not None:
            target.set_value(value)

    def _resolve_pairs_and_crossings(self, card: BaseNode) -> tuple[list[tuple[Any, Any]], dict[str, str]]:
        """Pair this node's inlets with the card outlets they are copied onto.

        Also resolves the ``exit_`` crossing each control inlet leaves by. A
        data-only Subgraph gets no crossings, so its worker copies and stops.
        """
        pairs: list[tuple[Any, Any]] = []
        crossings: dict[str, str] = {}
        for inlet in self.get_ports(is_port_type=PortType.INLET, has_pin=True):
            target = card.ports.get(card_port_id(inlet.id, is_inlet=False))
            if target is not None and not inlet.is_immediate:
                pairs.append((inlet, target))
            if inlet.has_role(WireRole.SEQUENCE):
                crossings[inlet.id] = exit_crossing_id(inlet.id)
        return pairs, crossings
