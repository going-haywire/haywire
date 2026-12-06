from __future__ import annotations

from typing import TYPE_CHECKING

from haywire.core.adapter.base import IAdapter
from haywire.core.edge.edge_wrapper import EdgeWrapper
from haywire.core.types.enums import Propagation

if TYPE_CHECKING:
    from . import DataPort


class Pipe:
    """Single data connection from an outlet to an inlet.

    Wraps the sink port, adapter chain, lazy flag, and edge ID.
    Owns the pull operation (read outlet → transform → store in inlet).
    """

    __slots__ = (
        "sink",
        "chain",
        "is_lazy",
        "_outlet_port",
        "_edge_id",
        "_sink_holds_absence",
        "_sink_queues",
    )

    def __init__(self, outlet_port: DataPort, sink: DataPort, chain: IAdapter, is_lazy: bool, edge_id: str):
        self._outlet_port = outlet_port
        self.sink = sink
        self.chain = chain
        self.is_lazy = is_lazy
        self._edge_id = edge_id
        # Resolved ONCE, here, because a pipe is rebuilt on every structural
        # change: _refresh_pipes() clears and re-adds every pipe whenever the
        # outlet is structurally dirty, which LinkSet.add_link/clear_link set on any
        # link change. A port's field is swapped only by bind_field/unbind_field
        # (promote/demote), and demote removes the port outright — so a live
        # sink's capability cannot change under an existing pipe.
        self._sink_holds_absence: bool = sink.data.accepts_absence()
        self._sink_queues: bool = sink.data.queues_values()

    @property
    def edge_id(self) -> str:
        """The id of the edge this pipe carries."""
        return self._edge_id

    def propagate(self):
        """Propagate outlet value through all pipe connections.

        Eager edges: pull immediately (transform + store). ``pull()`` writes the
        sink via ``set_value(edge_id=…)``, which already marks it data-dirty, so
        an explicit pre-mark would be redundant.
        Lazy edges: mark inlet dirty with pipe ref (pull deferred to execution).
        """
        if self.is_lazy:
            # Lazy: defer pull to resolve_dirty_data()
            self.sink._mark_as_data_dirty(pipe=self)
        else:
            # Eager: pull immediately; set_value() inside pull() marks the sink dirty.
            self.pull()

    def pull(self) -> None:
        """Pull current outlet value through adapter chain to inlet.

        Reads the source port's own value (always-latest semantics),
        transforms it, and stores it in the inlet via set_value.
        The edge_id signals edge-driven update (defers on_change).
        When the source holds ``None``, absence reaches only a sink that
        accepts it; any other sink keeps its last value.
        """
        value = self._outlet_port.get_own_value()
        if value is not None:
            converted_value = self.chain.execute(value)
            self.sink.set_value(converted_value, edge_id=self._edge_id)
        elif self._sink_holds_absence:
            # The source has nothing, and this sink has somewhere to put it:
            # an OPTIONAL -> OPTIONAL link carries absence as real information.
            # No adapter runs — absence has no representation to convert.
            self.sink.set_value(None, edge_id=self._edge_id)
        # Otherwise the sink cannot hold absence (INTField would raise on
        # int(None)), so the source simply says nothing this frame and the sink
        # keeps its last value — which is what "don't pass this parameter"
        # means one node downstream.


class Pipes:
    """Data transport for outlet→inlet connections.

    Handles both eager (push) and lazy (pull-on-demand) propagation.
    """

    def __init__(self, outlet_port: DataPort):
        self._outlet_port = outlet_port
        self._pipes: dict[str, Pipe] = {}

    def add_pipe(self, edge_wrapper: EdgeWrapper):
        """Add a pipe connection"""
        assert edge_wrapper._inlet_port is not None, (
            "add_pipe requires a valid (linked) edge with inlet wired"
        )
        assert edge_wrapper.first_adapter is not None, (
            "add_pipe requires a valid edge with adapter chain built"
        )
        uuid = edge_wrapper.edge_id
        self._pipes[uuid] = Pipe(
            outlet_port=self._outlet_port,
            sink=edge_wrapper._inlet_port,
            chain=edge_wrapper.first_adapter,
            is_lazy=edge_wrapper.propagation is Propagation.LAZY,
            edge_id=uuid,
        )

    def remove_pipe(self, edge_wrapper: EdgeWrapper):
        """Remove a pipe connection"""
        self._pipes.pop(edge_wrapper.edge_id, None)

    def propagate(self):
        """Propagate outlet value through all pipe connections."""
        for pipe in self._pipes.values():
            pipe.propagate()

    def sync(self):
        """Hand the outlet's current value to every sink except a drain inlet, which takes only writes.

        See ``DataField.queues_values``.
        """
        for pipe in self._pipes.values():
            if not pipe._sink_queues:
                pipe.propagate()

    def clear(self):
        self._pipes.clear()
