# haywire/core/graph/structural_validator.py
"""Structural validation for Haywire graphs.

Validates domain-specific structural rules that go beyond formal validity:
- Event node constraints
- Control flow topology
- Data flow cycles
- Callback edge rules
- Pins on a ``VISUAL`` wire never make a node invalid, except on a reroute
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from haywire.core.types.enums import PortType
from haywire.core.types.wire import WireRole
from haywire.core.validation.interface import IStructuralValidator

if TYPE_CHECKING:
    from haywire.core.graph.base import BaseGraph
    from haywire.core.node.node_wrapper import NodeWrapper

logger = logging.getLogger(__name__)


def _executing(ports: list) -> list:
    """*ports* without those on a ``VISUAL`` wire, which never take part in execution."""
    return [p for p in ports if not p.has_role(WireRole.VISUAL)]


def _control_or_callback(ports: list) -> list:
    """*ports* on a control (``SEQUENCE``) or callback (``IMMEDIATE``) wire."""
    return [p for p in ports if p.has_role(WireRole.SEQUENCE) or p.has_role(WireRole.IMMEDIATE)]


class StructuralValidator(IStructuralValidator):
    """Validates structural constraints for Haywire graphs.

    This validator enforces domain-specific rules that define
    valid graph structures for execution. It can be subclassed
    to implement different structural requirements for different
    execution models.

    Responsibilities:
    - Event node constraint validation
    - Control node port validation
    - Control flow topology validation
    - Data flow cycle detection
    - Callback edge constraint validation
    - Graph-wide consistency checks
    """

    def __init__(self, graph: BaseGraph):
        """Initialize structural validator.

        Args:
            graph: The graph to validate
        """
        self.graph = graph

    # ========================================================================
    # NODE VALIDATION
    # ========================================================================

    def validate_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate structural constraints for a single node.

        This is called after node initialization but before adding to graph.

        Args:
            wrapper: NodeWrapper to validate

        Returns:
            Tuple of (is_valid, error_message, suggestions).
            Error message is None if valid.
            Suggestions is a list of actionable fixes.
        """
        node = wrapper.node
        from haywire.core.node.behavior import NodeType

        # Check if this is an event node
        if NodeType.EVENT in node.behavior.node_type:
            return self._validate_event_node(wrapper)

        # Reroute must be checked BEFORE DATA: REROUTE carries the DATA bit, so
        # `NodeType.DATA in node_type` is also true for reroutes. A reroute uses
        # looser rules (a port-less latent state is valid).
        if NodeType.REROUTE in node.behavior.node_type:
            return self._validate_reroute_node(wrapper)

        # Boundary is checked before DATA/CONTROL for the same reason as reroute:
        # a boundary node uses looser rules (a port-less latent state is valid,
        # and every port faces one direction).
        if NodeType.BOUNDARY in node.behavior.node_type:
            return self._validate_boundary_node(wrapper)

        # Keyed on the card's own marker, not its node type: a Graph-node is
        # CONTROL or DATA depending on what crosses its boundary.
        if node.identity._is_graph_node:
            return self._validate_graph_node(wrapper)

        if NodeType.DATA in node.behavior.node_type:
            return self._validate_data_node(wrapper)

        # Check if this is a loopback node
        if NodeType.LOOPBACK in node.behavior.node_type:
            return self._validate_loopback_node(wrapper)

        # OUTPUT carries the CONTROL bit but ends a flow, so it needs no control outlet.
        if NodeType.OUTPUT in node.behavior.node_type:
            return (True, None, [])

        if NodeType.CONTROL in node.behavior.node_type:
            return self._validate_control_node(wrapper)

        return (True, None, [])

    def _validate_event_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate event node structural constraints.

        Rules:
        - No control inlets allowed (events are entry points)
        - Must have event_subscription set
        - Must have at least one control outlet

        Args:
            wrapper: Event node wrapper to validate

        Returns:
            Tuple of (is_valid, error_message, suggestions).
            Error message is None if valid.
            Suggestions is a list of actionable fixes.
        """
        node = wrapper.node

        # Check for inlets with pins (not allowed)
        inlets = _executing(node.get_ports(is_port_type=PortType.INLET, has_pin=True))
        if len(inlets) > 0:
            return (
                False,
                f"Event nodes cannot have inlets with pins. Found: {[p.id for p in inlets]}",
                [
                    "Remove all inlets with pins from event node",
                    "Event nodes are entry points and cannot be triggered or modified by other nodes",
                ],
            )

        # Check event subscription
        if node.event_subscription is None:
            return (
                False,
                "Event node must have event_subscription set",
                ["Set EVENT_SOURCE at class level", "Or set self.event_subscription in initialize()"],
            )

        # Check for at least one control outlet
        if len(node.get_ports(is_port_type=PortType.OUTLET, is_role=WireRole.SEQUENCE)) == 0:
            return (
                False,
                "Event node must have at least one control outlet",
                ["Add at least one EXEC.as_outlet(...) to the node"],
            )

        # All checks passed
        return (True, None, [])

    def _validate_data_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate data node structural constraints.

        Rules:
        - No control inlets and outlets allowed
        - Must have at least one data outlet

        Args:
            wrapper: Event node wrapper to validate

        Returns:
            Tuple of (is_valid, error_message, suggestions).
            Error message is None if valid.
            Suggestions is a list of actionable fixes.
        """
        node = wrapper.node

        # Check for non-DATA ports with pins (not allowed)
        ports = _executing(node.get_ports(is_not_role=WireRole.DEPENDENT, has_pin=True))
        if len(ports) > 0:
            return (
                False,
                f"Data nodes cannot have pins on control or callback ports. Found: {[p.id for p in ports]}",
                [
                    "Remove all pins on control or callback ports",
                    "Data nodes cannot be triggered by events or control flow",
                ],
            )

        # Check for at least one data outlet
        # A bare ADD slot counts: it is a data outlet until it grows.
        if not any(port.is_dependent for port in node.get_ports(is_port_type=PortType.OUTLET)):
            return (
                False,
                "Data nodes must have at least one data outlet",
                ["Add at least one outlet on a data wire type to the node"],
            )

        # All checks passed
        return (True, None, [])

    def _validate_control_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate control node structural constraints.

        Rules:
        - At least one control or callback inlet
        - At least one control or callback outlet

        Args:
            wrapper: Control node wrapper to validate

        Returns:
            Tuple of (is_valid, error_message, suggestions).
            Error message is None if valid.
            Suggestions is a list of actionable fixes.
        """
        node = wrapper.node

        if not _control_or_callback(node.get_ports(is_port_type=PortType.INLET)):
            return (
                False,
                "Control node must have at least one control or callback inlet",
                [
                    "Add at least one EXEC.as_inlet(...) or CALLBACK.as_inlet(...) to the node",
                    "A node that starts a flow is an EVENT node; one that only computes values, a DATA node",
                ],
            )

        if not _control_or_callback(node.get_ports(is_port_type=PortType.OUTLET)):
            return (
                False,
                "Control node must have at least one control or callback outlet",
                [
                    "Add at least one EXEC.as_outlet(...) or CALLBACK.as_outlet(...) to the node",
                    "A node that ends a flow is an OUTPUT node",
                ],
            )

        return (True, None, [])

    def _validate_reroute_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate reroute node structural constraints.

        A reroute is a pass-through node used to split an edge. It ships port-less;
        the split action adds a typed inlet/outlet after creation. Supports DATA,
        CONTROL, and CALLBACK edges.

        Rules:
        - Port-less (latent state) is valid — awaiting configuration by the split action.
        - Configured: exactly one inlet AND one outlet of the same wire type.
        - Different wire types (e.g. data inlet + control outlet) are invalid.
        """
        node = wrapper.node

        inlets = node.get_ports(is_port_type=PortType.INLET, has_pin=True)
        outlets = node.get_ports(is_port_type=PortType.OUTLET, has_pin=True)

        # Port-less latent state is valid (awaiting configuration by the split).
        if not inlets and not outlets:
            return (True, None, [])

        # Configured: must be exactly one inlet and one outlet.
        if len(inlets) != 1 or len(outlets) != 1:
            return (
                False,
                (
                    "A configured reroute must have exactly one inlet and one outlet "
                    f"(found {len(inlets)} inlet(s), {len(outlets)} outlet(s))"
                ),
                ["A reroute passes one inlet value straight to one outlet"],
            )

        # The inlet and outlet must carry the same wire type.
        inlet_wire = inlets[0].wire_key
        outlet_wire = outlets[0].wire_key
        if inlet_wire != outlet_wire:
            return (
                False,
                (
                    f"A reroute's inlet and outlet must be on the same wire type "
                    f"(inlet={inlet_wire}, outlet={outlet_wire})"
                ),
                ["Reroute passes one type straight through; inlet and outlet must match"],
            )

        return (True, None, [])

    def _validate_boundary_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate boundary node structural constraints.

        A boundary node is the Subgraph Input or Subgraph Output that defines a
        Subgraph's interface. It ships port-less; the collapse action stamps the
        ports derived from the edges crossing the selection.

        Rules:
        - Port-less (latent state) is valid — awaiting the collapse action.
        - Every port faces one direction: a Subgraph Input carries only outlets,
          a Subgraph Output only inlets.

        A loop may straddle the boundary. Under inlining the control graph spans
        host and Subgraph alike and the loopback stack is one list, so the push
        and the pop land in the same place whichever side of the boundary each
        is on.
        """
        node = wrapper.node
        identity = node.identity

        inlets = _executing(node.get_ports(is_port_type=PortType.INLET, has_pin=True))
        outlets = _executing(node.get_ports(is_port_type=PortType.OUTLET, has_pin=True))

        # Port-less latent state is valid (awaiting the collapse action).
        if not inlets and not outlets:
            return (True, None, [])

        if identity._is_subgraph_input and inlets:
            return (
                False,
                f"A Subgraph Input carries only outlets. Found inlet(s): {[p.id for p in inlets]}",
                [
                    "Remove the inlets from the Subgraph Input node",
                    "A Subgraph Input hands the parent graph's values out to the Subgraph",
                ],
            )

        if identity._is_subgraph_output and outlets:
            return (
                False,
                f"A Subgraph Output carries only inlets. Found outlet(s): {[p.id for p in outlets]}",
                [
                    "Remove the outlets from the Subgraph Output node",
                    "A Subgraph Output collects the Subgraph's values in for the parent graph",
                ],
            )

        return (True, None, [])

    def _validate_graph_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate that a Graph-node's Subgraph is present.

        A card stands for the Subgraph stored under its ``subgraph_key``. When
        that key names nothing — a graph saved by a version that had the
        definition, a Subgraph that failed to load, a hand-edited file — the
        card keeps whatever pins it last had, and its edges stay wired to them.
        Reporting it here puts the fault on the card on the canvas, rather than
        leaving it to surface as a wrong result at run time.

        Rules:
        - A Subgraph is bound (the key is set).
        - That Subgraph is in the owning graph's table.
        """
        node = wrapper.node

        key = getattr(node, "subgraph_key", None)
        if key is None:
            return (
                False,
                "This Group has no Subgraph bound to it.",
                [
                    "Collapse a selection to create a Group with its contents",
                    "A Group cannot be added from the node menu",
                ],
            )

        graph = wrapper.graph
        if graph is not None and graph.get_subgraph(key) is None:
            return (
                False,
                f"This Group's contents are missing (Subgraph '{key}' is not in the graph).",
                [
                    "Undo the change that removed the Subgraph",
                    "Delete this Group and collapse the selection again",
                ],
            )

        return (True, None, [])

    def validate_subgraph_contents(self, wrappers: list[NodeWrapper]) -> tuple[bool, str | None, list[str]]:
        """Validate the node set of one Subgraph.

        Rules:
        - Exactly one Subgraph Input and exactly one Subgraph Output.
        - No EVENT node: it would be rooted as a spurious flow by
          ``FlowAssemblyManager._identify_event_nodes``.
        - No OUTPUT node: it would end the host flow rather than the Subgraph.

        Args:
            wrappers: Every node wrapper the Subgraph contains.

        Returns:
            Tuple of (is_valid, error_message, suggestions).
        """
        from haywire.core.node.behavior import NodeType

        inputs: list[str] = []
        outputs: list[str] = []
        offenders: list[str] = []

        for wrapper in wrappers:
            node = wrapper.node
            node_type = node.behavior.node_type
            if NodeType.BOUNDARY in node_type:
                if node.identity._is_subgraph_input:
                    inputs.append(wrapper.node_id)
                if node.identity._is_subgraph_output:
                    outputs.append(wrapper.node_id)
                continue
            # EVENT before OUTPUT: both carry the CONTROL bit, and the two
            # membership tests are independent.
            if NodeType.EVENT in node_type or NodeType.OUTPUT in node_type:
                offenders.append(f"{wrapper.node_id} ({node.identity.label})")

        if offenders:
            return (
                False,
                f"A Subgraph cannot contain an EVENT or OUTPUT node. Found: {', '.join(offenders)}",
                [
                    "Move the event or output node into the parent graph",
                    "A Graph-node is a function of its inlets; it does not root or end a flow",
                ],
            )

        if len(inputs) != 1 or len(outputs) != 1:
            return (
                False,
                (
                    f"A Subgraph must contain exactly one Subgraph Input and one Subgraph Output "
                    f"(found {len(inputs)} input(s), {len(outputs)} output(s))"
                ),
                ["The two boundary nodes are created with the Subgraph and cannot be deleted"],
            )

        return (True, None, [])

    def _validate_loopback_node(self, wrapper: NodeWrapper) -> tuple[bool, str | None, list[str]]:
        """Validate loopback node structural constraints.

        Loopback nodes (ForLoop, WhileLoop, Sequence, etc.) must have:
        - At least one control outlet with is_loopback_outlet=True (loop body)
        - At least one control outlet with is_loopback_outlet=False (exit path)

        This ensures the loop can both iterate and terminate.

        Args:
            wrapper: Loopback node wrapper to validate

        Returns:
            Tuple of (is_valid, error_message, suggestions).
            Error message is None if valid.
            Suggestions is a list of actionable fixes.
        """
        node = wrapper.node
        control_outlets = node.get_ports(is_port_type=PortType.OUTLET, is_role=WireRole.SEQUENCE)

        # Must have at least 2 control outlets (one for loop, one for exit)
        if len(control_outlets) < 2:
            return (
                False,
                f"Loopback node must have at least 2 control outlets "
                f"(loop body and exit). Found: {len(control_outlets)}",
                [
                    "Add a control outlet for the loop body with needs_loopback=True",
                    "Add a control outlet for exit/completion with needs_loopback=False",
                ],
            )

        # Check for loopback outlet (needs_loopback=True)
        loopback_outlets = [p for p in control_outlets if p.needs_loopback]
        if len(loopback_outlets) == 0:
            return (
                False,
                "Loopback node must have at least one control outlet with "
                "needs_loopback=True (the loop body outlet)",
                [
                    "Set needs_loopback=True on the loop body outlet",
                    "Example: EXEC.as_outlet('loop_body', needs_loopback=True)",
                ],
            )

        # Check for exit outlet (needs_loopback=False)
        exit_outlets = [p for p in control_outlets if not p.needs_loopback]
        if len(exit_outlets) == 0:
            return (
                False,
                "Loopback node must have at least one control outlet with "
                "needs_loopback=False (the exit/completed outlet)",
                [
                    "Add a control outlet for loop exit without needs_loopback flag",
                    "Example: EXEC.as_outlet('completed')  # needs_loopback defaults to False",
                ],
            )

        # All checks passed
        return (True, None, [])

    def _validate_event_nodes_graph_wide(self) -> list[str]:
        """Return an error for each event node that failed its own structural validation.

        Several event nodes may share one event subscription: each roots its
        own flow, and one dispatch triggers them all (ADR 0064).
        """
        from haywire.core.node.behavior import NodeType

        errors = []
        for node_wrapper in self.graph.node_wrappers.values():
            if (
                NodeType.EVENT in node_wrapper.node.behavior.node_type
                and not node_wrapper._state.is_structural
            ):
                errors.append(
                    f"Event node {node_wrapper.node_id} failed structural validation: "
                    f"{node_wrapper._state.error_structural}"
                )
        return errors

    # ========================================================================
    # GRAPH-WIDE VALIDATION
    # ========================================================================

    def validate_graph(self) -> list[str]:
        """Validate all structural constraints across the graph.

        Returns:
            List of error messages (empty if valid)
        """
        errors = []

        # Validate event nodes
        event_errors = self._validate_event_nodes_graph_wide()
        errors.extend(event_errors)

        # Validate data flow cycles
        # (future: implement cycle detection)

        # Validate control flow topology
        # (future: implement unreachable node detection, etc.)

        return errors
