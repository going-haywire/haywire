from __future__ import annotations

import copy
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ...ui.utils import generate_edge_uuid
from ..adapter.base import IAdapter, ReturnAdapter
from ..errors import HaywireException
from ..graph.types import ChangeReason
from ..registry.lifecycle_event import LifeCycleEvent
from ..types import Propagation
from ..types.interface import IType
from ..types.wire import WILDCARD, WireRole, WireType, wires_match
from .edge import Edge

if TYPE_CHECKING:
    from ..adapter.factory import AdapterFactory
    from ..graph.base import BaseGraph
    from ..node.node_wrapper import NodeWrapper
    from ..settings.settings_edge import EdgeSettings
    from ..types import DataPort

logger = logging.getLogger(__name__)


@dataclass
class EdgeWrapperState:
    """Lifecycle state of wrapper and its edge instance"""

    is_registered: bool = False
    """The edge has been registered with the graph"""
    is_formally_validated: bool = False
    """The edge is formally validated (node/port existence and type compatibility)"""
    is_built: bool = False
    """The edge adapter chain has been built (inlets/outlets are compatible)"""
    has_test_passed: bool = False
    """The edge adapter chain has been successfully tested"""
    is_inlet_linked: bool = False
    """The inlet port has been validated"""
    is_outlet_linked: bool = False
    """The outlet port has been validated"""
    is_linked: bool = False
    """The edge is linked to both ports"""
    warnings: list[str] = field(default_factory=list)
    """main warning message"""
    error_link: HaywireException | None = None
    """port validation error message"""
    error_formal: HaywireException | None = None
    """port type error"""
    error_build: HaywireException | None = None
    """build error"""
    error_test: HaywireException | None = None
    """test error message"""
    creation_time: float = 0.0
    """When edge was created"""
    execution_count: int = 0
    """Number of times transform() was called"""
    last_execution_time_us: float = 0.0
    """Last transform() execution time"""
    average_execution_time_us: float = 0.0
    """Average transform() execution time"""
    example_test_value: str | None = None
    """Example test value used during test"""
    example_test_result: str | None = None
    """Example test result value used during test"""

    def has_warning(self) -> bool:
        """Check if connection has warnings"""
        return bool(len(self.warnings) > 0)

    def is_functional(self) -> bool:
        """Check if connection is functional (registered, port-type-validated and built)"""
        return self.is_registered and self.is_formally_validated and self.is_built and self.has_test_passed

    def is_valid(self) -> bool:
        """Check if connection is in valid state (functional and linked)"""
        return self.is_functional() and self.is_linked

    def get_error(self) -> HaywireException | None:
        """Get main error"""
        if self.error_formal:
            return self.error_formal
        elif self.error_build:
            return self.error_build
        elif self.error_link:
            return self.error_link
        elif self.error_test:
            return self.error_test
        else:
            return None


class EdgeWrapper:
    """Manages the complete lifecycle of an Edge instance.

    Responsibilities:
    - Edge instance management and lifecycle
    - Adapter chain creation and hot reload
    - Data transformation execution
    - State validation and error handling
    - State validation results the visual layer reads to style the edge
    - Serialization/deserialization
    - Resource management

    Similar to NodeWrapper but for edges.
    """

    def __init__(
        self,
        graph: BaseGraph,
        source_node_id: str,
        outlet_port_id: str,
        sink_node_id: str,
        inlet_port_id: str,
        propagation: Propagation = Propagation.EAGER,
        style: Mapping[str, Any] | None = None,
    ):
        """Initialize EdgeWrapper (similar to NodeWrapper.__init__).

        Args:
            source_node_id: Source node ID
            outlet_port_id: Source outlet ID
            sink_node_id: Sink node ID
            inlet_port_id: Sink inlet ID
            propagation: The mode chosen for the edge. It is fitted to the wire type once the edge validates.
            style: The edge's saved style values by field name, as ``serialize`` writes them under
                ``"style"``. They are bound to the wire type's style bag once the edge validates.
        """
        self.source_node_id = source_node_id
        self.outlet_port_id = outlet_port_id
        self.sink_node_id = sink_node_id
        self.inlet_port_id = inlet_port_id

        # Generate connection UUID
        self._edge_id = generate_edge_uuid(source_node_id, outlet_port_id, sink_node_id, inlet_port_id)

        # the fallback port hierarchies for edge reconnection in case
        # the ports are hidden inside groups or the skin failed to render them
        self.outletPinFallback: str = f"{self.outlet_port_id}>>root_out"
        self.inletPinFallback: str = f"{self.inlet_port_id}>>root_in"

        # Reference to parent graph
        self._graph: BaseGraph = graph

        from haywire.core.di.context import get_adapter_factory

        self._adapter_factory: AdapterFactory | None = get_adapter_factory()

        # Node wrapper references (set during registration)
        self._source_wrapper: NodeWrapper | None = None
        self._sink_wrapper: NodeWrapper | None = None

        # DataPort references (set during registration)
        self._outlet_port: DataPort | None = None
        self._inlet_port: DataPort | None = None

        # First adapter in chain (created during registration)
        self._first_adapter: IAdapter | None = ReturnAdapter()

        # State management
        self._state = EdgeWrapperState(creation_time=time.time())

        # Cleanup flag — signals cleanup() has run; callers must not access
        # the wrapper's fields after that. Mirrors Settings._cleaned_up.
        self._cleaned_up: bool = False

        # Create Edge instance in any case
        self._edge = Edge(
            source_node_id=self.source_node_id,
            outlet_port_id=self.outlet_port_id,
            sink_node_id=self.sink_node_id,
            inlet_port_id=self.inlet_port_id,
            chain_adapter_keys=([]),
            propagation=propagation,
        )

        self._source_type: type[IType] | None = None
        # The (source, sink) types the adapter chain was last built against; see built_for_current_ports.
        self._built_types: tuple[type[IType], type[IType]] | None = None

        # The style bag, bound while the edge validates; see _bind_style.
        self._style: EdgeSettings | None = None
        # The style values while no bag holds them: before the first validation, and while the edge fails.
        self._unbound_style: dict[str, Any] = dict(style or {})

        # Subscribe to adapter factory for hot reload
        self._adapter_factory.register_edge_callback(self._edge_id, self._on_adapter_lifecycle_event)

    def is_valid(self) -> bool:
        """Check if edge is valid"""
        return self._state.is_valid()

    def is_functional(self) -> bool:
        """Check if connection is functional (registered, formal-validated and built)"""
        return self._state.is_functional()

    @property
    def edge(self) -> Edge:
        """Get the Edge instance.

        Raises:
            RuntimeError: If the wrapper has been cleaned up.
        """
        if self._edge is None:
            raise RuntimeError(f"EdgeWrapper '{self._edge_id}' has been cleaned up.")
        return self._edge

    @property
    def edge_id(self) -> str:
        """Get the Edge id"""
        return self._edge_id

    @property
    def first_adapter(self) -> IAdapter | None:
        """Get the first adapter in the chain"""
        return self._first_adapter

    @property
    def state(self) -> EdgeWrapperState:
        """Get the Edge state"""
        return self._state

    @property
    def wire_type(self) -> type[WireType] | None:
        """The wire type this edge carries: its outlet's, else its inlet's.

        An edge out of a bare ``ADD`` slot carries what it feeds. ``None`` until an
        end resolves (before the first build, or with both ports gone).
        """
        for port in (self._outlet_port, self._inlet_port):
            if port is not None and port.wire_type is not None:
                return port.wire_type
        return None

    @property
    def carries_values(self) -> bool:
        """False for an edge on a ``VISUAL`` wire: drawn and saved, with no adapter chain and no pipe."""
        wire = self.wire_type
        return wire is None or wire.role is not WireRole.VISUAL

    @property
    def on_stage(self) -> bool:
        """Whether this edge is drawn in a stage view: its wire type is an ``on_stage`` one."""
        wire = self.wire_type
        return wire is not None and wire.on_stage

    @property
    def locked_propagation(self) -> Propagation | None:
        """The mode this edge is fixed to, or ``None`` when the user may choose one.

        An edge out of an ``is_linked_lazy`` outlet (every promoted outlet) is locked
        ``LAZY``, an edge into a drain inlet (``DataPort.queues_values``) is locked
        ``EAGER``, and a wire type that allows a single mode locks that mode. An edge
        whose wire type allows no mode has no lock and no propagation. An edge with
        both ends locked fails validation.
        """
        if self._outlet_port is not None and self._outlet_port.is_linked_lazy:
            return Propagation.LAZY
        if self._inlet_port is not None and self._inlet_port.queues_values:
            return Propagation.EAGER
        wire = self.wire_type
        if wire is not None and len(wire.propagation) == 1:
            return wire.propagation[0]
        return None

    @property
    def propagation(self) -> Propagation | None:
        """The mode in effect, or ``None`` for an edge whose wire type allows none."""
        wire = self.wire_type
        if wire is not None and not wire.propagation:
            return None
        return self.locked_propagation or self._edge.propagation

    @propagation.setter
    def propagation(self, value: Propagation) -> None:
        """Choose a mode for this edge and rebuild its pipe.

        Raises:
            ValueError: If the edge's wire type does not allow *value* (a callback edge
                allows none), or the edge's mode is locked.
        """
        wire = self.wire_type
        if wire is not None and value not in wire.propagation:
            raise ValueError(f"edge {self._edge_id} on {wire.id} cannot take {value.value} propagation")
        locked = self.locked_propagation
        if locked is not None:
            raise ValueError(f"edge {self._edge_id} is locked to {locked.value} propagation")
        if self._edge.propagation is value:
            return
        self._edge.propagation = value
        # A Pipe copies its mode at construction, so the live pipe keeps the old
        # one until the outlet rebuilds it.
        if self._outlet_port is not None:
            self._outlet_port._mark_as_structuraly_dirty()
            self._outlet_port._housekeeping()

    # =========================================================================
    # STYLE
    # =========================================================================

    @property
    def style(self) -> EdgeSettings | None:
        """The style bag; ``None`` when its wire type declares none or the edge does not validate."""
        return self._style

    def style_values(self) -> dict[str, Any]:
        """Return the edge's locally set style values by field name, as saved under ``"style"``.

        While the edge does not validate, these are the values it was loaded or
        created with, unchanged.
        """
        if self._style is not None:
            return dict(self._style._to_dict()["values"])
        return dict(self._unbound_style)

    def mark_style_changed(self) -> None:
        """Mark the edge's look changed: it redraws, and the graph records an unsaved change."""
        if self._graph:
            self._graph._validation.mark_edge_dirty(self._edge_id, ChangeReason.EDGE_STYLE_CHANGED)

    def _bind_style(self) -> None:
        """Give the edge a bag of its wire type's style class, carrying the values it holds."""
        wire = self.wire_type
        wanted = wire.style if wire is not None else None
        # Identity on purpose: a hot-reloaded bag class is a new object, and must rebind.
        if self._style is not None and type(self._style) is wanted:
            return
        values = self.style_values()
        self._release_style()
        self._unbound_style = {}
        if wanted is None:
            return
        from haywire.core.di.context import get_settings_registry

        bag = wanted(registry=get_settings_registry(), edge=self)
        bag._from_dict({"values": values})
        bag._subscribe(self._on_style_change)
        self._style = bag

    def _unbind_style(self) -> None:
        """Drop the bag of an edge that no longer validates, keeping its values as they are."""
        if self._style is None:
            return
        self._unbound_style = self.style_values()
        self._release_style()

    def _release_style(self) -> None:
        if self._style is not None:
            self._style._cleanup()
            self._style = None

    def _on_style_change(self, _name: str, _value: Any, _old: Any) -> None:
        self.mark_style_changed()

    # =========================================================================
    # GRAPH NOTIFICATION (mirrors NodeWrapper pattern)
    # =========================================================================

    def redraw(self) -> None:
        """Request a visual redraw of this edge in the UI.

        Mirrors NodeWrapper.redraw().
        """
        if self._graph:
            self._graph._validation.mark_edge_dirty(self._edge_id, ChangeReason.EDGE_REDRAW_REQUESTED)

    def request_revalidation(self) -> None:
        """Request revalidation of this edge (rebuild + re-link).

        Mirrors NodeWrapper.mark_as_structuraly_dirty().
        """
        if self._graph:
            self._graph._validation.mark_edge_dirty(self._edge_id, ChangeReason.EDGE_VALIDATION_REQUESTED)

    def _request_endpoint_redraw(self) -> None:
        """Request a visual redraw of both endpoint nodes.

        Linking/unlinking changes a port's link state, which port-level rendering
        depends on (widget visibility via ShowWidgetStrategy). The
        node redraw is routed through ``mark_node_dirty`` so the priority system
        lets a stronger node reason already in the batch (NODE_ADDED on paste,
        NODE_REMOVED on clear) win over this NODE_REDRAW_REQUESTED. The endpoint
        node ids are plain attributes that survive detach, so this is valid from
        link(), unlink(), and detach() alike.
        """
        if not self._graph:
            return
        for node_id in (self.source_node_id, self.sink_node_id):
            self._graph._validation.mark_node_dirty(node_id, ChangeReason.NODE_REDRAW_REQUESTED)

    # =========================================================================
    # LINK LIFECYCLE
    # =========================================================================

    def link(self) -> None:
        """Attempt to link this edge at both ports.

        Precondition: edge must be functional (is_functional() == True).
        If not functional, this is a no-op.

        Flow:
        1. Register at inlet via LinkSet.add_link (may displace old edges)
        2. Register at outlet via LinkSet.add_link (may displace old edges)
        3. Update own link state flags
        4. Handle displaced edges with asymmetric invalidation rules
        5. Housekeeping on both ports (rebuild pipes)
        """
        if not self.is_functional():
            return

        if not self._inlet_port or not self._outlet_port:
            return

        # Link at both ports — each returns the edges it displaced
        displaced_at_inlet = self._inlet_port.incoming.add_link(self)
        displaced_at_outlet = self._outlet_port.outgoing.add_link(self)

        # Update own link flags
        self._update_link_state()

        # Handle displaced edges with asymmetric invalidation:
        # Inlet displaced old edge → old edge DOES inform its source outlet
        for displaced in displaced_at_inlet:
            displaced._on_displaced_from_inlet()

        # Outlet displaced old edge → old edge does NOT inform its sink inlet
        for displaced in displaced_at_outlet:
            displaced._on_displaced_from_outlet()

        # Housekeeping (rebuild pipes)
        self._inlet_port._housekeeping()
        self._outlet_port._housekeeping()

        # Link state changed → endpoint nodes may need a visual redraw.
        self._request_endpoint_redraw()

    def unlink(self) -> None:
        """Remove this edge from the linked set of both ports.

        The edge remains tracked in the port's ``all`` set for potential re-enablement.

        Used when the edge loses functionality (e.g. hot reload broke
        the adapter chain).

        After unlinking, attempts re-enablement on both ports.
        """
        if self._inlet_port:
            self._inlet_port.incoming.clear_link(self._edge_id)

        if self._outlet_port:
            self._outlet_port.outgoing.clear_link(self._edge_id)

        self._update_link_state()
        self._try_reenable_on_ports()
        # After re-enablement, so a displaced edge that took over keeps showing its value.
        if self._inlet_port:
            self._inlet_port._reveal_own_value_if_unlinked()

        if self._inlet_port:
            self._inlet_port._housekeeping()
        if self._outlet_port:
            self._outlet_port._housekeeping()

        # Link state changed → endpoint nodes may need a visual redraw.
        self._request_endpoint_redraw()

    def detach(self) -> None:
        """Fully remove this edge from both ports (both tiers).

        Used when the edge is explicitly deleted or its port is destroyed.

        After detaching, attempts re-enablement on both ports.
        """
        if self._inlet_port:
            self._inlet_port.incoming.remove_edge(self._edge_id)

        if self._outlet_port:
            self._outlet_port.outgoing.remove_edge(self._edge_id)

        self._update_link_state()
        self._try_reenable_on_ports()
        # After re-enablement, so a displaced edge that took over keeps showing its value.
        if self._inlet_port:
            self._inlet_port._reveal_own_value_if_unlinked()

        if self._inlet_port:
            self._inlet_port._housekeeping()
        if self._outlet_port:
            self._outlet_port._housekeeping()

        # Link state changed → endpoint nodes may need a visual redraw.
        self._request_endpoint_redraw()

    # =========================================================================
    # ASYMMETRIC DISPLACEMENT HANDLERS
    # =========================================================================

    def _on_displaced_from_inlet(self) -> None:
        """Called when this edge was displaced from its INLET port by a newer edge.

        Asymmetric rule: DOES inform the source outlet, because the outlet
        needs to remove this edge from its pipes.
        """
        self._state.is_inlet_linked = False
        self._state.is_linked = False
        self._state.error_link = HaywireException.create(
            message="Edge was displaced from inlet port by a newer connection.",
            category="Port Linking Error",
        ).enrich(
            operation="Port Linking Validation",
            edge_id=self._edge_id,
            graph_id=self._graph.graph_id,
            suggestions=["Remove this edge or reconnect it"],
        )

        # Inform source outlet: remove from its linked set too
        if self._outlet_port:
            self._outlet_port.outgoing.clear_link(self._edge_id)
            self._state.is_outlet_linked = False
            self._outlet_port._housekeeping()

        self.redraw()

    def _on_displaced_from_outlet(self) -> None:
        """Called when this edge was displaced from its OUTLET port by a newer edge.

        Asymmetric rule: does NOT inform the sink inlet. The inlet may
        have stale link state, but the edge will be drawn as invalid,
        and the user can clean up.
        """
        self._state.is_outlet_linked = False
        self._state.is_linked = False
        self._state.error_link = HaywireException.create(
            message="Edge was displaced from outlet port by a newer connection.",
            category="Port Linking Error",
        ).enrich(
            operation="Port Linking Validation",
            edge_id=self._edge_id,
            graph_id=self._graph.graph_id,
            suggestions=["Remove this edge or reconnect it"],
        )

        # Do NOT inform sink inlet (asymmetric rule)
        self.redraw()

    # =========================================================================
    # LINK STATE HELPERS
    # =========================================================================

    def _update_link_state(self) -> None:
        """Update own link state flags based on whether each port considers this edge as linked."""
        if self._inlet_port:
            self._state.is_inlet_linked = self._inlet_port.incoming.is_linked_to(self._edge_id)
        else:
            self._state.is_inlet_linked = False

        if self._outlet_port:
            self._state.is_outlet_linked = self._outlet_port.outgoing.is_linked_to(self._edge_id)
        else:
            self._state.is_outlet_linked = False

        self._state.is_linked = self._state.is_inlet_linked and self._state.is_outlet_linked

        # Update error state
        if self._state.is_linked:
            self._state.error_link = None
        elif not self._state.is_inlet_linked:
            self._state.error_link = HaywireException.create(
                message="Port link refused due to link limit on inlet port.", category="Port Linking Error"
            ).enrich(
                operation="Port Linking Validation",
                edge_id=self._edge_id,
                graph_id=self._graph.graph_id,
                suggestions=["Check port linking limits", "Ensure port is not already linked"],
            )
        elif not self._state.is_outlet_linked:
            self._state.error_link = HaywireException.create(
                message="Port link refused due to link limit on outlet port.", category="Port Linking Error"
            ).enrich(
                operation="Port Linking Validation",
                edge_id=self._edge_id,
                graph_id=self._graph.graph_id,
                suggestions=["Check port linking limits", "Ensure port is not already linked"],
            )

    def _try_reenable_on_ports(self) -> None:
        """After this edge is unlinked or detached, check both ports for re-enablement candidates."""
        if self._inlet_port:
            candidate = self._inlet_port.incoming.try_reenable()
            if candidate:
                candidate.link()
                candidate.redraw()

        if self._outlet_port:
            candidate = self._outlet_port.outgoing.try_reenable()
            if candidate:
                candidate.link()
                candidate.redraw()

    # =========================================================================
    # BUILD PIPELINE
    # =========================================================================

    def build(self):
        """Build the edge from its current ports, clearing the errors of the previous build.

        In order, stopping at the first failure: formal validation (both ends
        resolve to ports of two different nodes, each port can take its end,
        wire keys match, and a lazy-locked outlet does not feed a drain inlet),
        then the propagation and style bag are fitted, then a value-carrying
        edge builds its adapter chain and runs a test value through it. An
        edge whose wire type carries no values is built drawn-only. A failed
        build leaves the edge in the graph, not functional, with its error set.
        """
        logger.debug(f"Start edge rebuilding: {self._edge_id} ... ")

        self._state.error_formal = None
        self._state.error_build = None
        self._state.error_link = None
        self._state.error_test = None
        self._state.warnings = []

        if not self._formal_validation():
            # Q20: an edge that fails keeps its style unchanged until it validates again.
            self._unbind_style()
            logger.debug(".. rebuilding failed with errors.")
            return

        self._fit_propagation()
        self._bind_style()
        if not self.carries_values:
            self._build_drawn_only()
            logger.debug(".. drawn-only edge built.")
            return
        if self._build_adapter_chain():
            if self._test():
                logger.debug(".. rebuilding edge done.")
                return

        logger.debug(".. rebuilding failed with errors.")

    def built_for_current_ports(self) -> bool:
        """Return whether the adapter chain was last built against the types its two ports carry now.

        False when a node retyped one of the ports after the chain was built, as a node
        does from ``on_connect`` while the edge links. True for an edge never built or
        whose ports are gone: there is nothing newer to build against.
        """
        if self._built_types is None or self._graph is None:
            return True
        source = self._graph.get_node_wrapper(self.source_node_id)
        sink = self._graph.get_node_wrapper(self.sink_node_id)
        outlet = source.node.ports.get(self.outlet_port_id) if source is not None else None
        inlet = sink.node.ports.get(self.inlet_port_id) if sink is not None else None
        if outlet is None or inlet is None:
            return True
        return self._built_types == (outlet.stored_type, inlet.stored_type)

    def _fit_propagation(self) -> None:
        """Fit the chosen mode to the wire type; runs only once the edge has validated."""
        wire = self.wire_type
        if wire is not None:
            self._edge.propagation = wire.clamp(self._edge.propagation)

    def _build_drawn_only(self) -> None:
        """Mark a ``VISUAL`` edge built: it has no adapter chain to build or test."""
        self._first_adapter = None
        self._edge.chain_adapter_keys = []
        self._state.is_built = True
        self._state.has_test_passed = True

    def _check_chain_for_changes(self, chain: list[str]):
        """Check if adapter chain has changed compared to given chain.

        Issues a warning to the state if so.

        Args:
            chain: List of adapter registry keys to compare against
        """
        if self._edge.chain_adapter_keys != chain:
            self._state.warnings.append(
                f"Adapter chain composition changed during hot reload. "
                f"From '{' -> '.join(chain)}' "
                f"to '{' -> '.join(self._edge.chain_adapter_keys)}'. "
                f"Graph behavior may differ!"
            )

    def _build_adapter_chain(self) -> bool:
        """Build adapter chain for this edge.

        Precondition: ``_formal_validation`` has run successfully, which sets
        ``_inlet_port`` / ``_outlet_port`` and validates the graph reference.
        ``_adapter_factory`` is set in ``__init__``.
        """
        assert self._inlet_port is not None
        assert self._outlet_port is not None
        assert self._adapter_factory is not None
        inlet_port = self._inlet_port
        outlet_port = self._outlet_port
        adapter_factory = self._adapter_factory
        try:
            # BOTH ends answer with what actually travels on the wire. The two
            # used to disagree — the sink asked get_stored_type(), the source
            # read the field's declared type_cls — which is a no-op for every
            # field whose wire type IS its declared type, and wrong for the two
            # where it isn't: PooledField (stores its element) and a WrapperType
            # field (OPTIONAL[INT] declares the wrapper, sends an INT). Only
            # POOLED hid the asymmetry, by forbidding outlets outright.
            sink_type = inlet_port.stored_type
            source_type = outlet_port.stored_type

            self._built_types = (source_type, sink_type)
            # Create new chain
            first_adapter, error = adapter_factory.create_chain(source_type, sink_type, self._edge_id)

            if first_adapter:
                # Check for chain changes on rebuild
                if self._edge.chain_adapter_keys:
                    old_adapter_keys = list(self._edge.chain_adapter_keys)[::-1]
                    new_adapter_keys = list(first_adapter._get_registry_keys())[::-1]
                    if self._source_type == source_type and old_adapter_keys != new_adapter_keys:
                        # we only want to warn about adapter chain changes if
                        # the source type is the same, otherwise it's expected that the chain changes
                        self._state.warnings.append(
                            f"Adapter chain composition changed during hot reload. "
                            f"From '{' -> '.join(old_adapter_keys)}' "
                            f"to '{' -> '.join(new_adapter_keys)}'. "
                            f"Graph behavior may differ!"
                        )
                # Set first adapter
                self._first_adapter = first_adapter
                self._edge.chain_adapter_keys = first_adapter._get_registry_keys()

                self._source_type = source_type

            else:
                # creating the haywire exception in here to avoid missleading stack traces
                self._state.error_build = HaywireException.create(
                    message=f"{error}: Edge adapter creation failed for {self._edge_id}",
                ).enrich(
                    operation="Adapter Chain Creation",
                    category="Adapter Creation Error",
                    edge_id=self._edge_id,
                    graph_id=self._graph.graph_id,
                    suggestions=[
                        "Check if libraries with required adapters are registered",
                        "Create custom adapters if needed for your data types",
                    ],
                )
                self._state.error_build.log()
                self._state.is_built = False
                self._state.warnings = []

                return False

            self._state.is_built = True
            self._state.error_build = None

            return True

        except Exception as e:
            self._state.error_build = HaywireException.from_exception(
                exception=e,
                message=f"{e}: Edge adapter creation failed for {self._edge_id}",
            ).enrich(
                operation="Adapter Chain Creation",
                category="Adapter Creation Error",
                edge_id=self._edge_id,
                graph_id=self._graph.graph_id,
                suggestions=[
                    "Check if libraries with required adapters are registered",
                    "Create custom adapters if needed for your data types",
                ],
            )
            self._state.error_build.log()
            self._state.is_built = False
            self._state.warnings = []

            return False

    def _formal_validation(self) -> bool:
        """Validate connection between ports.

        This formally validates that the connection between
        the two ports is possible based on their existence and types.

        set flag is_formally_validated to True if successful.

        Args:
            graph: The graph containing this edge
        Returns:
            True if validation successful, False otherwise
        """
        try:
            # Get node wrapper references
            self._source_wrapper = self._graph.get_node_wrapper(self.source_node_id)
            self._sink_wrapper = self._graph.get_node_wrapper(self.sink_node_id)

            if not self._source_wrapper or not self._sink_wrapper:
                raise Exception(
                    f"Nodes not found for edge: "
                    f"{self._edge_id} | "
                    f" (source_node_id={self.source_node_id}, sink_node_id={self.sink_node_id})"
                )

            # Get DataPort references
            outlet_node = self._source_wrapper.node
            inlet_node = self._sink_wrapper.node

            self._outlet_port = outlet_node.ports.get(self.outlet_port_id)
            self._inlet_port = inlet_node.ports.get(self.inlet_port_id)

            if self.source_node_id == self.sink_node_id:
                raise Exception(f"Source and sink node are the same: {self.source_node_id}")

            if not self._outlet_port or not self._inlet_port:
                raise Exception(
                    f"Ports not found for edge: "
                    f"{self._edge_id} | "
                    f"(outlet_port_id={self.outlet_port_id}, inlet_port_id={self.inlet_port_id})"
                )

            # A swinglet answers True to both, so it may sit at either end.
            if not self._outlet_port.is_outlet():
                raise Exception(
                    f"Invalid port types for edge: Outlet port {self._outlet_port.id} "
                    f"cannot be an edge's outlet end"
                )

            if not self._inlet_port.is_inlet():
                raise Exception(
                    f"Invalid port types for edge: Inlet port {self._inlet_port.id} "
                    f"cannot be an edge's inlet end"
                )

            if self._outlet_port.wire_key == WILDCARD and self._inlet_port.wire_key == WILDCARD:
                raise Exception(
                    f"Two bare ADD slots cannot link: the edge has no wire type to take "
                    f"(edge {self._edge_id})"
                )

            if not wires_match(self._outlet_port.wire_key, self._inlet_port.wire_key):
                raise Exception(
                    f"Wire type mismatch between outlet ({self._outlet_port.wire_key}) and inlet "
                    f"({self._inlet_port.wire_key}) on edge {self._edge_id}"
                )

            if self._outlet_port.is_linked_lazy and self._inlet_port.queues_values:
                raise Exception(
                    f"Drain inlet {self._inlet_port.id} needs every value, but outlet "
                    f"{self._outlet_port.id} can deliver only lazily (edge {self._edge_id})"
                )

            self._state.is_formally_validated = True
            self._state.error_formal = None
            return True

        except Exception as e:
            logger.error(f"Failed to validate port types on edge {self._edge_id}: {e}")
            self._state.error_formal = HaywireException.create(
                message=f"Port type validation failed: {e}", category="Port type Validation Error"
            ).enrich(
                operation="Port Type Validation",
                edge_id=self._edge_id,
                graph_id=self._graph.graph_id,
                suggestions=[
                    "Ensure both ports exist",
                    "Connect one bare ADD slot to a typed pin first"
                    if self._outlet_port is not None
                    and self._inlet_port is not None
                    and self._outlet_port.wire_key == WILDCARD
                    and self._inlet_port.wire_key == WILDCARD
                    else "Check that both ports are on the same wire type",
                ],
            )
            self._state.error_formal.log()
            self._state.is_formally_validated = False

            return False

    def _test(self) -> bool:
        """Test adapter chain with test value.

        Returns:
            True if test passes, False otherwise

        """
        try:
            # Execute adapter chain with performance tracking

            if self._first_adapter:
                self._state.execution_count = self._first_adapter.get_test_repetitions()
                self._state.example_test_value = self._first_adapter.get_test_value()
                if self._state.execution_count > 0:
                    start_time = time.perf_counter()
                    for _i in range(self._state.execution_count):
                        self._state.example_test_result = self._first_adapter.test(
                            self._state.example_test_value
                        )

                    # Update metrics
                    execution_time = (time.perf_counter() - start_time) * 1000000.0
                    self._state.last_execution_time_us = execution_time
                    self._state.average_execution_time_us = (
                        self._state.last_execution_time_us / self._state.execution_count
                    )

            self._state.has_test_passed = True
            self._state.error_test = None

            return True

        except Exception as e:
            self._state.error_test = HaywireException.from_exception(
                exception=e, message=f"Edge test execution failed: {e}"
            ).enrich(
                operation="Edge Test Execution",
                category="Edge Execution Error",
                edge_id=self._edge_id,
                graph_id=self._graph.graph_id,
                suggestions=["Check adapter chain code for errors", "Ensure data types are compatible"],
            )
            self._state.error_test.log()
            self._state.has_test_passed = False
            return False

    def _on_adapter_lifecycle_event(self, batch: list[LifeCycleEvent]):
        """Handle adapter hot reload events.

        Called by AdapterFactory when adapters in our chain are reloaded.
        """
        logger.debug(f"Edge {self._edge_id} received adapter lifecycle events: {len(batch)} events")

        # before attempting rebuild, check for warnings/errors
        for event in batch:
            if event.is_warning_event():
                if event.error:
                    self._state.error_build = event.error
                else:
                    self._state.error_build = HaywireException.create(
                        message=f"Adapter hot reload error on edge {self._edge_id}",
                        operation=f"Adapter Hot Reload: {event.event_type}",
                        category="Adapter Hot Reload Error",
                    ).enrich(
                        edge_id=self._edge_id,
                        graph_id=self._graph.graph_id,
                        library_identity=event.library_identity,
                        module_name=event.module_name,
                        registry_key=event.registry_key,
                    )

                self._state.error_build.log()
                self._state.is_built = False
                self._state.warnings = []

                # Tell graph about error
                if self._graph:
                    self._graph._validation.mark_edge_dirty(
                        self._edge_id, ChangeReason.EDGE_HOT_RELOAD_ERROR
                    )
                return  # abort on first warning/error

        # Tell graph about successful reload
        if self._graph:
            self._graph._validation.mark_edge_dirty(self._edge_id, ChangeReason.EDGE_ADAPTERS_RELOADED)

    def set_as_registered(self, is_registered: bool):
        """Set edge as registered or unregistered with graph.

        Args:
            is_registered: True to mark as registered, False otherwise
        """
        self._state.is_registered = is_registered

    def get_state(self) -> EdgeWrapperState:
        """Get metrics.

        Returns:
            shallow copy of internal EdgeWrapperState with execution statistics
        """
        return copy.copy(self._state)

    def serialize(self) -> dict[str, Any]:
        """Return the edge as a graph saves it: ``Edge.to_dict``, plus ``"style"`` once a value is set."""
        data = self._edge.to_dict()
        style = self.style_values()
        if style:
            data["style"] = style
        return data

    def restore_after_load(self) -> bool:
        """Restore edge state after graph load.

        Called after both nodes have been loaded and the edge has been
        instantiated. Rebuilds the adapter chain based on current port
        types.

        Returns:
            True if restoration succeeded, False otherwise
        """
        logger.debug(f"Restoring edge {self._edge_id} after load")

        # Build adapter chain (will auto-detect types from ports)
        self.build()

        return self._state.is_valid()

    def cleanup(self):
        """Clean up edge resources.

        Callers must not access the wrapper's fields after cleanup() returns —
        the contract is signalled by ``self._cleaned_up = True``.
        """
        if self._cleaned_up:
            return
        # Remove from ports before signalling teardown
        self.detach()
        self._release_style()

        # Unsubscribe from adapter factory. ``_adapter_factory`` is set in
        # ``__init__`` and only nulled by GC — assert non-None to narrow the
        # type for mypy (matches the pattern at line 517).
        assert self._adapter_factory is not None
        self._adapter_factory.unregister_edge_callback(self._edge_id)

        self._cleaned_up = True

    def __repr__(self) -> str:
        status = "valid" if self._state.is_valid() else "invalid"

        # Build chain description from linked adapters
        if self._first_adapter:
            adapter_names = []
            current = self._first_adapter
            while hasattr(current, "_chain"):
                adapter_names.append(current.__class__.__name__)
                current = current._chain
                if current.__class__.__name__ == "ReturnAdapter":
                    break
            chain_desc = " → ".join(adapter_names) if adapter_names else "direct"
        else:
            chain_desc = "none"

        return (
            f"EdgeWrapper({self._edge_id}, "
            f"wire={self.wire_type.id if self.wire_type is not None else 'unknown'}, "
            f"status={status}, chain={chain_desc})"
        )
