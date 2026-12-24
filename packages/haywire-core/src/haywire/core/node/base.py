from __future__ import annotations

import logging
from abc import abstractmethod
from typing import TYPE_CHECKING, Any

from haywire.core.errors.haywire_exception import ErrorSeverity, HaywireException
from haywire.core.node.legacy import LEGACY_PORTS_KEY
from haywire.core.node.previous_setup import DECLARED_KEY
from haywire.core.node.properties import NodeProperties  # re-exported for type hints
from haywire.core.settings import Settings

from ..execution.execution_context import ExecutionContext
from .data import NodeData

if TYPE_CHECKING:
    from haywire.core.node import NodeWrapper
    from haywire.core.registry.lifecycle_event import LifeCycleEvent

logger = logging.getLogger(__name__)


class BaseNode(NodeData):
    """Base class for all Haywire nodes: ports, lifecycle and execution.

    Declare ports in `init()` and do the work in `worker()`. Inside `worker()`,
    read a port with `value(id)` and write one with `out(id, value)`; both take
    and return plain values, with no wrapping of your own. The class is found
    when its library registers the folder that holds it; the framework builds a
    `NodeWrapper` for each node placed, loaded or rebuilt.

    A node with only data ports is a data node: it runs when a node downstream
    needs its output and one of its inputs changed, and its worker returns
    `None`. A node with an `EXEC` inlet and outlet is a control node: it runs
    when control reaches it, and its worker returns the id of the `EXEC` outlet
    to continue through, or `None` to stop.

    Saving, copying, undoing a delete and rebuilding all recreate a node from its
    ports, its settings and `store`; `post_init()`, `on_assembly()` and
    `on_startup()` rebuild the rest, and `cache` is never kept. A copy gets a new
    node id.

    A node never runs on two threads at once, but port `on_change` handlers,
    settings handlers and a thread the node owns can reach it while `worker()`
    runs: guard the state they share with the node's own lock, and write ports
    from an owned thread only with `post_value()`. A value on an outlet crosses to
    other execution groups as it is, so write a new value rather than changing
    one in place (ADR 0064).

    A node in a module named `dev_*.py` or `*_dev.py` is not registered in the
    node registry automatically, but is still loaded and usable after a file
    change — useful while a node is under development.
    """

    if TYPE_CHECKING:
        # mypy view: instances expose `props` as a NodeProperties instance; without
        # this hint mypy sees only the inner class and types access as `field[T]`.
        props: NodeProperties
    else:

        class props(NodeProperties):
            """Per-instance observable props (collapsed, locked, skin, position, …).

            Replaced on each instance by a ``NodeProperties`` instance at
            construction, so ``self.props`` is never this class. Writing a field
            in ``NodeProperties.REDRAW_FIELDS`` redraws the card on its own;
            position, theme, colour and size restyle it without a redraw.
            """

    def __init__(self, node_id: str, wrapper: NodeWrapper):
        """Initialize the node."""
        super().__init__(node_id, wrapper)

    @property
    def display_label(self) -> str:
        """The name this node goes by — its own label, else its class's."""
        return self.props.label.strip() or self.identity.label

    @abstractmethod
    def init(self):
        """Declare the node's ports: add each one with its default value.

        Called every time the node is built, before a saved node's ports, values
        and settings are loaded. It only adds ports and adds the same ones each
        time; anything else belongs in ``post_init()``. It cannot read a value the
        user sets, which is not loaded yet. Import a type or widget of another
        library inside it, so the node's module still imports, and the node still
        registers, when that library is missing.
        """
        pass

    def post_init(self) -> None:
        """Complete the setup that loading a saved graph cannot reproduce.

        Such setup is, for example, instantiating helper objects.

        Called right after ``init()`` for a new node, and after the saved ports,
        values and settings are loaded for a node built from saved data. Work that
        prepares a worker run belongs in ``on_startup()``.
        """
        pass

    def release_pins(self, port_ids: list[str]) -> list[str]:
        """Remove the ports among *port_ids* that no longer earn their place after an edge delete.

        Called after the user deletes edges that ended on these ports. A node
        that grows a port per edge overrides it to drop the ports left without
        an edge.

        Returns:
            The ids of the ports removed, to be handed to ``restore_pins()`` on undo;
            the default removes nothing.
        """
        return []

    def restore_pins(self, port_ids: list[str]) -> None:
        """Bring back the ports ``release_pins()`` removed, when the delete is undone."""
        pass

    def on_pin_removed(self, port_id: str, spec: dict) -> Any:
        """React to the user removing a pin this node grew from an ``ADD`` pin.

        Called once per removal from the pin menu, the canvas, the settings panel
        or Farmhand, after the port, its companions and their edges are gone. Not
        called when the node's own code removes a port. Change the node's state
        and port values only: adding, removing, retyping or reordering ports, or
        touching edges, is reported as an error and is not undone.

        Runs on the edit thread, possibly while the graph's workers still run;
        the graph stops for reassembly afterwards.

        Args:
            port_id: The removed port's id.
            spec: The removed port's saved spec, as ``DataPort.to_dict()`` returns it.

        Returns:
            What ``on_pin_restored()`` needs to reverse this, kept by the undo
            step; plain values only. The default returns ``None``.

        Example::

            def on_pin_removed(self, port_id, spec):
                index = self.store.names.index(port_id)
                name = self.store.names.pop(index)
                return index, name

            def on_pin_restored(self, port_id, memento):
                if memento is not None:
                    index, name = memento
                    self.store.names.insert(index, name)
        """
        return None

    def on_pin_restored(self, port_id: str, memento: Any) -> None:
        """Reverse ``on_pin_removed()`` when the removal is undone.

        Called after the port, its companions and their edges are back. The same
        rules as ``on_pin_removed()`` apply.

        Args:
            port_id: The restored port's id.
            memento: What ``on_pin_removed()`` returned for this removal; ``None``
                if it returned nothing or raised.
        """
        pass

    def on_testrun(self) -> tuple[bool, str | None]:
        """Verify that the node is set up correctly. Run when the node is added to the graph.

        Returns:
            ``(True, None)`` when the node passes, otherwise ``(False, reason)``
            with a message shown on the node card.
        """
        return True, None

    def on_assembly(self) -> tuple[bool, str | None]:
        """Cache what the worker needs, derived from the graph's structure.

        Called once per assembly, on every node in the graph tree, after the
        graph has been validated and before any flow is built. Reassembly calls
        it again, so anything derived from topology is refreshed when the
        topology changes.

        Resolve here whatever the worker would otherwise re-derive per run:
        references to other nodes, port pairings, ids computed from the
        interface. Do not read or write port values — they belong to a run, not
        to the structure — and do not depend on state a previous run left
        behind. ``on_startup()`` is where per-run preparation goes.

        Returns:
            ``(True, None)`` when the node is ready, otherwise ``(False,
            reason)``. A failure names the node and aborts the assembly, so the
            reason should say what is structurally wrong.
        """
        return True, None

    def on_validate(self, context: ExecutionContext) -> None:
        """Validate inlet values — ranges, types, or any other constraint.

        Called right before each worker execution.

        TODO: what shall we do on validation failure? Raise exception?
        """
        pass

    def on_startup(self, context: ExecutionContext) -> None:
        """Prepare the node for execution. Called once, before the node's first use in a run.

        Runs again in the same run only if one execution group stops before
        another starts; calls always pair with ``on_shutdown`` and never overlap.
        """
        pass

    def on_frame_start(self, context: ExecutionContext) -> None:
        """Run at the start of each frame of each execution group that executes this node.

        A node executed by several groups gets these calls from each of them;
        the calls never overlap, but may interleave between groups, so start
        and end are not guaranteed to pair.
        """
        pass

    def _execute(self, context: ExecutionContext) -> str | None:
        """Run the worker and return the outlet ID to follow, or ``None``.

        Resolves every dirty port and calls ``on_validate()`` first. A data node
        runs its worker on its first execution, then only while a port is dirty:
        a node that is new, loaded, pasted or rebuilt has no dirty port and no
        computed outlet. The first run counts only once the worker has returned,
        so a node whose worker raised runs again at its next execution.
        """
        if self._is_data_node and self._has_run and not self._has_dirty_ports:
            return None

        # Every node type resolves dirty data here: lazy pulls and deferred on_change.
        while self._has_dirty_ports:
            _port_id, port = self._has_dirty_ports.popitem()
            port.resolve_dirty_data()

        self.on_validate(context)

        if self._executor is None:
            self._executor = self._analyze_worker_signature()

        result = self._executor(context)
        self._has_run = True
        if result is not None and not isinstance(result, str):
            return self._parse_worker_result(result)  # raises ValueError
        return result

    @abstractmethod
    def worker(self, context: ExecutionContext, *args, **kwargs) -> str | None:
        """The node's execution logic. Every concrete node overrides it.

        Each parameter after ``context`` is named for an inlet port, and that
        port's unwrapped value is passed in. A parameter with a default is
        optional: the default applies when no port of that name exists. A
        required parameter with no matching port raises ``ValueError`` when the
        signature is analyzed.

        Args:
            context: Execution context; always the first parameter.
            *args: Values of the inlet ports named in the signature.
            **kwargs: Values of the inlet ports named in the signature.

        Returns:
            ``None`` for a data-flow node, or the ID of the outlet to follow
            for a control-flow node.

        Examples:
            Simple node with required inputs:

            .. code-block:: python

                def worker(self, context: ExecutionContext, value: float, multiplier: float):
                    self.out('result', value * multiplier)

            Node with optional inputs (default if port missing):

            .. code-block:: python

                def worker(self, context: ExecutionContext, value: float, offset: float = 0.0):
                    self.out('result', value + offset)

            Control flow node:

            .. code-block:: python

                def worker(self, context: ExecutionContext, condition: bool):
                    return 'true_branch' if condition else 'false_branch'

            Multi-output with control flow:

            .. code-block:: python

                def worker(self, context: ExecutionContext, x: float, y: float):
                    self.out('sum', x + y)
                    self.out('product', x * y)
                    self.out('difference', x - y)
                    return 'next'
        """
        pass

    def on_frame_end(self, context: ExecutionContext) -> None:
        """Run at the end of each frame of each execution group that executes this node.

        A node executed by several groups gets these calls from each of them;
        the calls never overlap, but may interleave between groups, so start
        and end are not guaranteed to pair.
        """
        pass

    def on_shutdown(self, context: ExecutionContext) -> None:
        """Release what ``on_startup`` acquired. Called after the node's last use in a run."""
        pass

    def run_again(self) -> None:
        """Make a data node run its worker at its next execution, even with no dirty port.

        For a data node whose outlet hands out something it releases, such as a
        loaded model freed in ``on_shutdown()``: the next run computes the outlet
        afresh instead of passing on the released object. Also for a data node
        whose worker reads a setting or a config port: a write to either dirties
        no port, so the node calls this when the value changes, from its
        subscription to the setting or the config port's ``on_change``. No effect
        on control nodes, which run whenever they are reached.

        Example::

            def on_shutdown(self, context):
                release(self.cache.model)
                self.run_again()
        """
        self._has_run = False

    def post_value(self, port_id: str, value: Any) -> None:
        """Set a port's value from a thread the node owns (a capture or tick loop).

        The write is handed to the graph's validation scheduler and applied on
        its thread, like a value the user edits; under a synchronous scheduler
        it applies before this returns. A port that no longer exists when the
        write is applied is ignored. Never write ports directly from such a
        thread. Port ``on_change`` handlers and settings handlers may run
        while ``worker()`` runs, so state they share with it needs the node's
        own lock. See ADR 0064.

        Example::

            def _capture_loop(self):
                while not self._stop.is_set():
                    self.post_value("status", "streaming")
        """

        def deliver() -> None:
            port = self.ports.get(port_id)
            if port is not None:
                port.set_value(value)

        self.wrapper.graph._validation.call_soon(deliver)

    def on_saved(self) -> None:
        """Run whenever the graph is saved to disk, before the node is serialized."""
        pass

    def on_class_reloaded(self, event: LifeCycleEvent) -> bool:
        """Absorb a successful reload of this node's registry entry, or decline it.

        Declining takes the generic path: the node is rebuilt from current code
        through ``init()``, discarding port values, ``props`` and the store.
        That is what makes an author's new ports appear, so override this only
        for a node whose definition lives outside its class — a macro placement
        swaps its interior in place instead, keeping the values and label the
        user set.

        An override runs on the reload path and must not raise; one that does
        is logged and the node takes the generic rebuild.

        Args:
            event: The successful reload event for this node's registry key.

        Returns:
            ``True`` when the node has handled the reload itself and no
            rebuild should follow. ``False`` by default.
        """
        return False

    def on_teardown(self) -> None:
        """Release any resources this node holds. Called when it is removed from the graph."""
        pass

    def _cleanup(self) -> None:
        """Clean up resources when node is destroyed."""
        # Isolated so a raising on_teardown() cannot block the store/settings
        # cleanup below, or the node could not be re-instantiated. After a failed
        # init() post_init() never ran, so teardown may hit unset attributes.
        try:
            self.on_teardown()
        except Exception as e:
            error = HaywireException.from_exception(
                exception=e,
                operation="on_teardown()",
                message=f"on_teardown() raised for node '{self.class_identity.registry_key}'",
                registry_key=self.class_identity.registry_key,
            ).enrich(
                node_id=self.node_id,
                module_name=self.class_library.module_name,
                class_name=self.class_identity.class_name,
                library_identity=self.class_library,
            )
            error.log(logger)
        self._store.clear()
        # Clean up settings bags (release global namespace subscriptions)
        for bag_name in type(self)._settings_bags:
            bag = getattr(self, bag_name, None)
            if isinstance(bag, Settings):
                bag._cleanup()

    # =========================================================================
    # SERIALIZATION
    # =========================================================================

    def _to_dict(self, include_data: bool = True) -> dict:
        """Return the node's ports, settings, props and store as a JSON-serializable dict.

        Args:
            include_data: When True, port field values are included.
        """
        return {
            "ports": self._serialize_ports(include_data=include_data),
            "settings": {
                name: getattr(self, name)._to_dict() for name in type(self)._settings_bags if name != "props"
            },
            "props": self.props._to_dict(),
            "store": self._store.to_dict(),
        }

    def _initialize_from_dict(self, data: dict) -> None:
        """Restore the node's settings, ports, props and store from a ``_to_dict()`` dict.

        The instance must already exist, built from the matching class. Unknown
        keys are ignored and absent ones keep their defaults. A settings bag
        saved in an incompatible format is reset to its declared defaults and a
        warning is attached to the wrapper state instead of raising, so the node
        still loads (see ADR 0019).

        Args:
            data: Serialized node data.

        Raises:
            ValueError: If a serialized port names a type the registry cannot
                resolve.

        Example::

            node_cls, error = node_factory.get_node(registry_key)
            node = node_cls(node_id, wrapper)
            node._initialize_from_dict(saved_data)
        """
        # Settings first: _regenerate_promoted_ports() below binds each promoted
        # port to its bag cell by reference, so the cell must already hold the
        # loaded value — otherwise an outlet's on_changed → propagate fires
        # mid-load through a half-built graph.
        from haywire.core.settings.settings import PromotedFormatError

        # The props are a bag like the others, saved beside them under their own key.
        bags = dict(data.get("settings", {}))
        if "props" in data:
            bags["props"] = data["props"]
        for bag_name, bag_data in bags.items():
            bag = getattr(self, bag_name, None)
            if not isinstance(bag, Settings):
                continue
            try:
                bag._from_dict(bag_data)
            except PromotedFormatError:
                # Reset-and-continue: the bag stays at descriptor defaults and the
                # node loads fully functional; the user loses this node's saved
                # settings and is told by the warning below.
                logger.warning(
                    "Node %r bag %r: incompatible settings format; reset to defaults.",
                    self.node_id,
                    bag_name,
                )
                self.wrapper.state.error_custom = HaywireException.create(
                    f"Settings for '{bag_name}' were saved in an old format and have "
                    f"been reset to defaults. Re-save the graph to update it.",
                    severity=ErrorSeverity.WARNING,
                )

        # Promoted ports are absent from the "ports" block; they are regenerated
        # from the restored bags below. Both run before edges wire (two-phase
        # graph load), so a promoted inlet exists before any edge resolves to it.
        if "ports" in data:
            self._deserialize_ports(
                data["ports"],
                legacy=bool(data.get(LEGACY_PORTS_KEY)),
                saved_against=data.get(DECLARED_KEY),
            )

        self._regenerate_promoted_ports()

        if "store" in data:
            self._store.from_dict(data["store"])
