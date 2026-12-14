"""Resolve node classes by registry key, and fan lifecycle events out to their subscribers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from haywire.core.errors.haywire_exception import HaywireException

from ..di.context import get_workspace_root
from ..library.example_download import newer_download
from ..library.examples import ExampleShelf, LocalExample, examples_folder
from ..library.index import Conversions, IndexPort, LibraryIndex
from ..library.utils import get_kind_from_key
from ..registry.lifecycle_event import LifeCycleBatchCallback, LifeCycleEvent, LifeCycleEventCallback
from ..types.wire import port_fits
from ..volumes import EXAMPLES_KEY, VolumeError, volume_location
from . import BaseNode, NodeRegistry
from .info import NodeInfo, NodeQuery, PortFilter, search_tier

if TYPE_CHECKING:
    # Type-only: macro.registry imports haywire.core.node, so a runtime import here is a cycle.
    from ..library.identity import LibraryIdentity
    from ..macro.registry import MacroRegistry

logger = logging.getLogger(__name__)


class NodeFactory:
    """Resolves node classes by registry key and relays the registry's lifecycle events.

    Subscribe with ``add_batch_listener`` for every event, or with
    ``add_event_subscriber`` for one registry key. Graph lifecycle and undo are
    not its concern.

    Discovery — the menu, search and the key listing — spans the node registry
    and the macro registry, so a macro is offered like any other component.
    """

    def __init__(self, node_registry: NodeRegistry, macro_registry: MacroRegistry):
        """Initialize the factory and subscribe it to its registries' lifecycle events."""
        self.node_registry = node_registry
        self.macro_registry = macro_registry

        # batch notification callbacks
        self._lifecycle_batch_subscribers: list[LifeCycleBatchCallback] = []

        # individual event notification callbacks
        # registry_key -> list of callbacks
        self._lifecycle_event_subscribers: dict[str, list[LifeCycleEventCallback]] = {}

        # The libraries' indexes (``haywire docs``), read on first use; see ``index_ports``.
        self._index = LibraryIndex()
        # The folders of the libraries with a node or macro, for ``conversions``; None until asked
        # for and after a lifecycle event.
        self._library_folders: list[str] | None = None
        # The example graphs on disk, read again when a folder changes; see ``examples_using``.
        self._examples = ExampleShelf()

        self.node_registry.add_batch_event_subscriber(self._listen_on_lifecycle_event)
        # Same relay: a placement subscribes per registry key, so a macro
        # reload reaches every card standing for it.
        self.macro_registry.add_batch_event_subscriber(self._listen_on_lifecycle_event)

    def get_alternate_node_registry_keys(self, registry_key: str) -> list[str]:
        """The registry keys of same-named nodes from other libraries.

        See ``NodeRegistry.get_alternate_node_registry_keys``.
        """
        alternates = self.node_registry.get_alternate_node_registry_keys(registry_key)
        return alternates

    def get_node(self, registry_key: str) -> tuple[type[BaseNode], HaywireException | None]:
        """Return the class to instantiate for ``registry_key``, and any error about it.

        The error, if any, explains why the class is not the requested one.

        Falls back to the registered error node when the key is unknown or its
        last registry event failed.

        Raises:
            HaywireException: If the key yields no class and no error node is
                registered at all.
        """
        if get_kind_from_key(registry_key) == "macro":
            return self._get_macro_node(registry_key)

        node_cls: type[BaseNode] | None = None
        node_error: HaywireException | None = None
        node_event = self.node_registry.get_node_lastevent(registry_key)
        if node_event:
            node_cls = node_event.affected_class
            if not node_event.is_successful_event():
                node_error = node_event.error
        else:
            node_error = HaywireException(
                message=f"Node with registry key '{registry_key}' not found in registry.",
                operation="Node Lookup",
                registry_key=registry_key,
                category="NodeNotFoundError",
                suggestions=[
                    "Ensure the node's library is correctly installed and loaded.",
                    "Check for typos in the registry key.",
                    "Verify that the node class is properly decorated with @node.",
                ],
            )

        if node_cls is None:
            node_cls = self.get_error_node(registry_key)
        return node_cls, node_error

    def get_error_node(self, registry_key: str) -> type[BaseNode]:
        """Return the registered error node class, which stands in for ``registry_key``.

        Raises:
            HaywireException: If no error node is registered.
        """
        error_cls = self.node_registry._get_error_node()
        if error_cls is None:
            raise HaywireException(
                message=(
                    f"Node lookup failed for '{registry_key}' and no error node is "
                    f"registered. The application must register an error node with the "
                    f"node registry to provide a fallback."
                ),
                operation="Node Lookup",
                registry_key=registry_key,
                category="NodeFactoryConfigurationError",
            )
        return error_cls

    def _get_macro_node(self, registry_key: str) -> tuple[type[BaseNode], HaywireException | None]:
        """Return the placement card for a macro key, and any error about the macro.

        The card class is the same for every macro — a placement is told which
        template it stands for by its own ``registry_key``, not by its class.
        A key with no registered template takes the error-node path, so a graph
        using a macro from an absent library still opens.
        """
        error: HaywireException | None = None
        template = self.macro_registry.template(registry_key)
        if template is None:
            error = HaywireException(
                message=f"Macro with registry key '{registry_key}' not found in registry.",
                operation="Macro Lookup",
                registry_key=registry_key,
                category="NodeNotFoundError",
                suggestions=[
                    "Ensure the library providing this macro is installed and enabled.",
                    "Check that the macro's .hwm file is still in the library's macros folder.",
                ],
            )

        macro_cls = self.node_registry._get_macro_node() if template is not None else None
        if macro_cls is None:
            macro_cls = self.node_registry._get_error_node()
        if macro_cls is None:
            raise HaywireException(
                message=(
                    f"Macro lookup failed for '{registry_key}' and no error node is "
                    f"registered. The application must register an error node with the "
                    f"node registry to provide a fallback."
                ),
                operation="Macro Lookup",
                registry_key=registry_key,
                category="NodeFactoryConfigurationError",
            )
        return macro_cls, error

    def _listen_on_lifecycle_event(self, batch: list[LifeCycleEvent]) -> None:
        """Relay a batch of registry lifecycle events to batch listeners and per-key subscribers.

        The batch goes to the batch listeners first, then each event to the subscribers
        of its registry key.
        """
        self._library_folders = None
        for event in batch:
            # A reloaded library may come with a regenerated index.
            if event.library_identity is not None and event.library_identity.folder_path:
                self._index.forget(event.library_identity.folder_path)

        for listener in self._lifecycle_batch_subscribers[:]:
            listener(batch)

        for event in batch:
            library_label = event.library_identity.label if event.library_identity else "<unknown>"
            logger.info(
                f"NodeFactory: Node {event.event_type.value} - {event.registry_key} "
                f"from library '{library_label}'"
            )
            if event.registry_key in self._lifecycle_event_subscribers:
                callbacks = self._lifecycle_event_subscribers[event.registry_key]
                for callback in callbacks:
                    callback(event)

    ############################################################
    #
    #        Public API for lifecycle event listeners
    #
    ############################################################

    def add_batch_listener(self, callback: LifeCycleBatchCallback) -> None:
        """Call *callback* with every batch of lifecycle events."""
        self._lifecycle_batch_subscribers.append(callback)

    def remove_batch_listener(self, callback: LifeCycleBatchCallback) -> None:
        """Stop calling *callback* with lifecycle batches. Unknown callbacks are ignored."""
        if callback in self._lifecycle_batch_subscribers:
            self._lifecycle_batch_subscribers.remove(callback)

    def add_event_subscriber(self, registry_key: str, callback: LifeCycleEventCallback) -> None:
        """Call *callback* with each lifecycle event for ``registry_key``."""
        if registry_key not in self._lifecycle_event_subscribers:
            self._lifecycle_event_subscribers[registry_key] = []
        self._lifecycle_event_subscribers[registry_key].append(callback)

    def remove_event_subscriber(self, registry_key: str, callback: LifeCycleEventCallback) -> None:
        """Stop calling *callback* for ``registry_key``. Unknown pairs are ignored."""
        if registry_key in self._lifecycle_event_subscribers:
            if callback in self._lifecycle_event_subscribers[registry_key]:
                self._lifecycle_event_subscribers[registry_key].remove(callback)
                if not self._lifecycle_event_subscribers[registry_key]:
                    del self._lifecycle_event_subscribers[registry_key]

    # ============================================================================
    # Node Discovery and UI Services
    # ============================================================================

    def _build_node_info(self, registry_key: str) -> NodeInfo | None:
        """The component's composed metadata, or ``None`` if the key is not registered.

        Resolves a macro key off the macro registry, whose templates carry the
        same ``class_identity``/``class_library`` pair a node class does.
        """
        node_class = self.node_registry.get(registry_key)
        if node_class is not None:
            return NodeInfo(
                identity=node_class.class_identity,
                library=getattr(node_class, "class_library", None),
            )

        template = self.macro_registry.template(registry_key)
        if template is not None:
            return NodeInfo(
                identity=template.class_identity,
                library=template.class_library,
                is_macro=True,
            )

        return None

    def index_ports(self, registry_key: str) -> list[IndexPort] | None:
        """Return the ports the node or macro *registry_key* has when built with its defaults.

        Read from its library's index (``haywire docs``), so the node is never built.
        Returns ``None`` when the ports are unknown: the key is not registered, its library
        has no index, or the index could not build the node.
        """
        node_info = self._build_node_info(registry_key)
        if node_info is None or node_info.library is None or not node_info.library.folder_path:
            return None
        return self._index.ports(registry_key, node_info.library.folder_path)

    def conversions(self) -> Conversions:
        """Return which types an edge converts into which, through the loaded libraries' adapters and types.

        Read from the indexes of the libraries with a registered node or macro (``haywire docs``),
        so nothing is built. Node search follows them for an adapted fit (``port_fits``).
        """
        if self._library_folders is None:
            self._library_folders = [library.folder_path for library in self._libraries().values()]
        return self._index.conversions(self._library_folders)

    def examples_using(self, registry_key: str) -> list[LocalExample]:
        """Return the example graphs on this machine that place *registry_key*, by library and path.

        Each loaded library with a registered node or macro is looked up in one folder: a
        library of the open project (below ``<project>/barn``) in its own ``examples_path``,
        where its author keeps them; any other in its folder of the Examples volume, where a
        download puts them. The graphs are read from the files, so a new example shows up
        without ``haywire docs``.
        """
        libraries = self._libraries()
        project_root, examples_root = _example_roots()
        found: list[LocalExample] = []
        for identity in libraries.values():
            found.extend(
                example
                for example in self._local_examples(identity, project_root, examples_root)
                if registry_key in example.graph.uses
            )
        return sorted(found, key=lambda example: (example.library, example.graph.path))

    def library_examples(self, identity: LibraryIdentity) -> list[LocalExample]:
        """Return the example graphs of the library *identity* on this machine, by path.

        Looked up in the one folder ``examples_using`` reads for it: a library of the open
        project in its own ``examples_path``, any other in its folder of the Examples volume.
        Empty when that folder does not exist, or holds no graph.
        """
        return self._local_examples(identity, *_example_roots())

    def _local_examples(
        self, identity: LibraryIdentity, project_root: Path | None, examples_root: Path | None
    ) -> list[LocalExample]:
        folder, newer = _examples_of(identity, project_root, examples_root)
        if folder is None:
            return []
        return [
            LocalExample(identity.name, folder / graph.path, graph, newer)
            for graph in self._examples.graphs(folder)
        ]

    def _libraries(self) -> dict[str, LibraryIdentity]:
        """The loaded libraries with a registered node or macro and a folder, by name."""
        libraries: dict[str, LibraryIdentity] = {}
        for key in [*self.node_registry.list_names(), *self.macro_registry.list_names()]:
            node_info = self._build_node_info(key)
            library = node_info.library if node_info is not None else None
            if library is not None and library.folder_path:
                libraries.setdefault(library.name or library.folder_path, library)
        return libraries

    def _visible_keys(self) -> list[str]:
        """Every key the create menu and search may offer, nodes then macros."""
        keys = list(self.node_registry.list_visible_names())
        keys.extend(self.macro_registry.list_visible_names())
        return keys

    def get_reroute_node(self) -> type[BaseNode] | None:
        """Return the reroute provider class, or None if no loaded library provides one.

        The reroute provider is the node registered with _is_reroute.
        """
        return self.node_registry._get_reroute_node()

    def get_subgraph_input_node(self) -> type[BaseNode] | None:
        """Return the Subgraph Input boundary class, or None if no loaded library provides one.

        The Subgraph Input boundary is the node registered with _is_subgraph_input.
        """
        return self.node_registry._get_subgraph_input_node()

    def get_subgraph_output_node(self) -> type[BaseNode] | None:
        """Return the Subgraph Output boundary class, or None if no loaded library provides one.

        The Subgraph Output boundary is the node registered with _is_subgraph_output.
        """
        return self.node_registry._get_subgraph_output_node()

    def get_graph_node(self) -> type[BaseNode] | None:
        """Return the Graph-node class, or None if no loaded library provides one.

        The Graph node is the node registered with _is_graph_node.
        """
        return self.node_registry._get_graph_node()

    def get_menu_structure(self) -> dict[str, list[NodeInfo]]:
        """Return every visible node's ``NodeInfo``, grouped by its menu path.

        A node with no menu path lands under ``"misc"``. Hidden nodes are left
        out, so they stay usable but are never offered in the create menu.
        """
        menu: dict[str, list[NodeInfo]] = {}

        for key in self._visible_keys():
            node_info = self._build_node_info(key)
            if node_info is None:
                continue

            menu_path = node_info.identity.menu or "misc"

            if menu_path not in menu:
                menu[menu_path] = []

            menu[menu_path].append(node_info)

        return menu

    def search_nodes(self, query: str) -> list[NodeInfo]:
        """Return the visible nodes *query* finds, best first.

        The query's tokens filter (see ``NodeQuery``): ``in:T``, ``out:T`` and ``type:T``
        keep the nodes with a port of type ``T`` that takes a wire of that type
        (``port_fits``, loosely), read from the library indexes; a node whose ports are
        unknown is left out. ``lib:x`` keeps the nodes of the libraries ``x`` names. The
        nodes whose ports fit exactly, as auto-wiring would take them, come first, then those
        whose ports take the type through a conversion (``conversions``), then the loose ones. Then the
        words rank by ``search_tier`` (the label starting with them first, a match only in
        the description last), then the label. A query of tokens only lists every node they
        keep.
        """
        parsed = NodeQuery.parse(query)
        adapts = self.conversions().converts if parsed.ports else None
        ranked: list[tuple[int, int, str, NodeInfo]] = []
        for key in self._visible_keys():
            node_info = self._build_node_info(key)
            if node_info is None:
                continue
            if parsed.libraries and not parsed.library_named(node_info.library, key):
                continue
            fit = self._port_fit(key, parsed.ports, adapts) if parsed.ports else 0
            if fit is None:
                continue
            tier = search_tier(node_info, parsed.words)
            if tier is not None:
                ranked.append((fit, tier, node_info.identity.label.lower(), node_info))
        ranked.sort(key=lambda entry: entry[:3])
        return [node_info for *_, node_info in ranked]

    def _port_fit(
        self,
        registry_key: str,
        filters: tuple[PortFilter, ...],
        adapts: Callable[[Sequence[str], Sequence[str]], bool] | None = None,
    ) -> int | None:
        """How the node's ports answer *filters* (see :func:`ports_fit`); ``None`` when unknown."""
        ports = self.index_ports(registry_key)
        return None if ports is None else ports_fit(ports, filters, adapts)

    def list_templates(self) -> dict[str, list[NodeInfo]]:
        """Return every Node template's ``NodeInfo``, grouped by its library's label.

        A template is a node class declared with ``template=True``. Templates
        are hidden, so this is the only discovery call that lists them.
        """
        grouped: dict[str, list[NodeInfo]] = {}
        for key in self.node_registry.list_names():
            node_info = self._build_node_info(key)
            if node_info is None or not node_info.identity.template:
                continue
            library = node_info.library.label if node_info.library is not None else key.split(":")[0]
            grouped.setdefault(library, []).append(node_info)
        return grouped

    def list_all_nodes(self) -> list[str]:
        """Every registered node and macro registry key, hidden ones included."""
        keys = list(self.node_registry.list_names())
        keys.extend(self.macro_registry.list_names())
        return keys

    def get_node_info(self, registry_key: str) -> NodeInfo | None:
        """The node's ``NodeInfo``, or ``None`` if the key is not registered."""
        return self._build_node_info(registry_key)


def _example_roots() -> tuple[Path | None, Path | None]:
    """The open project's folder and its Examples volume, each ``None`` without an open project."""
    try:
        project_root: Path | None = get_workspace_root()
    except RuntimeError:
        project_root = None  # No project is open: only the project's libraries would need it.
    try:
        examples_root: Path | None = volume_location(EXAMPLES_KEY)
    except VolumeError:
        examples_root = None  # No project is open: there is no Examples volume.
    return project_root, examples_root


def _examples_of(
    identity: LibraryIdentity, project_root: Path | None, examples_root: Path | None
) -> tuple[Path | None, str]:
    """The folder that holds *identity*'s examples here, and the newer release it came from (or ``""``)."""
    module_dir = Path(identity.folder_path)
    if project_root is not None and module_dir.resolve().is_relative_to((project_root / "barn").resolve()):
        return examples_folder(project_root, module_dir, identity.name), ""
    if examples_root is None or not identity.name:
        return None, ""
    folder = examples_root / identity.name
    return folder, newer_download(folder, identity.version)


def ports_fit(
    ports: list[IndexPort],
    filters: tuple[PortFilter, ...],
    adapts: Callable[[Sequence[str], Sequence[str]], bool] | None = None,
) -> int | None:
    """How *ports* answer *filters*: ``0`` exactly, ``1`` adapted, ``2`` loosely, ``None`` not at all.

    Each filter takes the best grade one of the ports gives it (``port_fits``; *adapts*, such
    as ``NodeFactory.conversions().converts``, for the adapted one); the ports take the worst
    of their filters'. Node search applies it to the ports of a node's library index,
    installed or not.
    """
    # (grade, adapts, loose): exact, adapted when there are conversions to follow, loose.
    grades = [(0, None, False), *([(1, adapts, False)] if adapts is not None else []), (2, None, True)]
    fit = 0
    for wanted in filters:
        chain = wanted.chain
        best = next(
            (
                grade
                for grade, adapted, loose in grades
                if any(
                    port_fits(
                        dragged,
                        None,
                        chain,
                        port.direction,
                        port.wire,
                        port.data_type,
                        declared=port.type,
                        adapts=adapted,
                        loose=loose,
                        hidden=port.hidden,
                    )
                    for port in ports
                    for dragged in wanted.dragged
                )
            ),
            None,
        )
        if best is None:
            return None
        fit = max(fit, best)
    return fit
