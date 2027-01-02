# haywire/core/di/config.py
"""Dependency Injection configuration for Haywire.

This module sets up the DI container with all necessary providers for
registries, factories, and services.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from injector import Injector, Module, provider, singleton

if TYPE_CHECKING:
    from ..registry.base import BaseRegistry

from ...ui.editor.registry import EditorRegistry
from ...ui.panel.registry import PanelRegistry
from ...ui.skin.factory import SkinFactory
from ...ui.skin.registry import SkinRegistry
from ...ui.themes.registry import ThemeRegistry
from ...ui.widget.factory import WidgetFactory
from ...ui.widget.registry import WidgetRegistry
from ..adapter.factory import AdapterFactory
from ..adapter.registry import AdapterRegistry
from ..catalog.registry import CatalogRegistry
from ..debug.configurator import LoggingConfigurator
from ..farmhand.registry import FarmhandRegistry
from ..host import HostStore
from ..library.registry import LibraryRegistry
from ..library.utils import (
    ADAPTER,
    CATALOG,
    EDITOR,
    FARMHAND,
    MACRO,
    NODE,
    PANEL,
    SETTING,
    SKIN,
    STATE,
    THEME,
    TYPE,
    WIDGET,
    split_reg_key,
)
from ..macro.registry import MacroRegistry
from ..node.factory import NodeFactory
from ..node.registry import NodeRegistry
from ..session.session_manager import SessionManager
from ..settings import SettingsRegistry
from ..signals import SignalDispatcher
from ..state import LibraryStateContainer, StateRegistry
from ..types.registry import TypeRegistry
from .context import (
    set_adapter_factory,
    set_catalog_registry,
    set_library_state_container,
    set_node_factory,
    set_session_manager,
    set_settings_registry,
    set_signal_dispatcher,
    set_type_registry,
)

logger = logging.getLogger(__name__)


class HaywireModule(Module):
    """Main DI module for Haywire system.

    This module provides singleton instances of all core registries,
    factories, and services used throughout the Haywire system.
    """

    def __init__(
        self,
        workspace_root: str | None = None,
        library_paths: list[str] | None = None,
        enable_file_watching: bool = True,
        settings_path: str | None = None,
        watch_settings: bool = True,
        host_store: HostStore | None = None,
        workspace_settings_path: str | None = None,
    ):
        """Initialize the DI module.

        Args:
            workspace_root:     Root path of the workspace (auto-detected if None).
            library_paths:      Additional library paths to scan.
            enable_file_watching: Watch every editable and folder library for hot
                                  reload, with a 0.5 s debounce. A regular install is never
                                  watched. Off, no library is watched, whatever its
                                  ``@library(file_watcher=...)`` says.
            settings_path:      Path to the global settings JSON file
                                (default: ~/.haywire/settings.json, hand-edited by user).
            watch_settings:     Whether to watch settings files for hot reload.
            workspace_settings_path: Path to the workspace settings JSON file
                                (default: <workspace_root>/.haywire/settings.json).
                                Split from ``workspace_root`` so a caller can
                                keep the real workspace — for library discovery
                                — while sending settings *writes* somewhere
                                disposable. Tests need exactly that: the
                                workspace tier is the one the app writes back
                                to, so sharing it with a developer's own
                                workspace lets a test persist into their
                                studio's configuration.
            host_store:         Optional HostStore the host has constructed for
                                engine bootstrap state (e.g. ``[libraries] disabled``).
                                ``None`` → an in-memory store; writes do not persist.
                                See ``haywire.core.host.store``.
        """
        self.workspace_root = workspace_root or self._detect_project_root()
        self.library_paths = library_paths or []
        self.enable_file_watching = enable_file_watching
        self.watch_settings = watch_settings
        self.host_store = host_store if host_store is not None else HostStore.in_memory()

        # Global-tier settings path (hand-edited by user, never written by the app)
        if settings_path:
            self.settings_path = Path(settings_path).expanduser().resolve()
        else:
            self.settings_path = Path.home() / ".haywire" / "settings.json"

        # Workspace-tier settings path — the one the app WRITES back to.
        if workspace_settings_path:
            self.workspace_settings_path = Path(workspace_settings_path).expanduser().resolve()
        else:
            self.workspace_settings_path = Path(self.workspace_root) / ".haywire" / "settings.json"

        # Library paths must be explicitly provided by the app or test config.
        # The framework does not assume a particular workspace layout.

    @provider
    @singleton
    def provide_settings_registry(self) -> SettingsRegistry:
        """Provide singleton SettingsRegistry.

        Initialization order:
        1. Register built-in setting definitions (schema only, no values).
        2. Load global tier from ~/.haywire/settings.json (hand-edited by user).
        3. Load workspace tier from <workspace>/.haywire/settings.json (written by UI).
        4. Optionally watch both files for hot-reload.
        """
        registry = SettingsRegistry()

        # Global tier — hand-edited by user, never overwritten by the app
        registry.load_from_json(self.settings_path, tier="global", watch=self.watch_settings)

        # Workspace tier — managed by the UI, saved via registry.save_to_json()
        registry.load_from_json(self.workspace_settings_path, tier="workspace", watch=self.watch_settings)

        set_settings_registry(registry)
        return registry

    @provider
    @singleton
    def provide_host_store(self) -> HostStore:
        """Provide singleton HostStore for engine bootstrap state.

        The store was supplied to ``HaywireModule.__init__`` by the host
        application (or, if absent, an in-memory store was created). See
        ``haywire.core.host.store`` for the design rationale.
        """
        return self.host_store

    @provider
    @singleton
    def provide_library_registry(self) -> LibraryRegistry:
        """Provide singleton LibraryRegistry."""
        library_registry = LibraryRegistry(host_store=self.host_store)

        # Builtin library (primitive types + basic adapters) ships inside the
        # haywire-core package and loads at Priority 1, before any plugin.
        from pathlib import Path

        import haywire.barn as _barn

        library_registry.load_core_libraries = True
        library_registry.core_libraries_path = str(Path(_barn.__file__).parent)

        # Enable pip package discovery (priority 2 & 3)
        library_registry.load_pip_packages = True

        # Add all configured library paths (priority 4)
        for path in self.library_paths:
            library_registry.add_library_root_path(path)

        # Enable file watching if requested
        if self.enable_file_watching:
            library_registry.enable_file_watching(debounce_delay=0.5, force=True)

        return library_registry

    @provider
    @singleton
    def provide_widget_registry(self) -> WidgetRegistry:
        """Provide singleton WidgetRegistry."""
        return WidgetRegistry()

    @provider
    @singleton
    def provide_adapter_registry(self) -> AdapterRegistry:
        """Provide singleton AdapterRegistry."""
        return AdapterRegistry()

    @provider
    @singleton
    def provide_skin_registry(self) -> SkinRegistry:
        """Provide singleton SkinRegistry."""
        return SkinRegistry()

    @provider
    @singleton
    def provide_node_registry(self) -> NodeRegistry:
        """Provide singleton NodeRegistry."""
        return NodeRegistry()

    @provider
    @singleton
    def provide_macro_registry(self) -> MacroRegistry:
        """Provide singleton MacroRegistry."""
        return MacroRegistry()

    @provider
    @singleton
    def provide_catalog_registry(self) -> CatalogRegistry:
        """Provide singleton CatalogRegistry."""
        registry = CatalogRegistry()
        set_catalog_registry(registry)
        return registry

    @provider
    @singleton
    def provide_type_registry(self) -> TypeRegistry:
        """Provide singleton TypeRegistry."""
        registry = TypeRegistry()
        set_type_registry(registry)
        return registry

    @provider
    @singleton
    def provide_editor_type_registry(self) -> EditorRegistry:
        """Provide singleton EditorRegistry.

        All editors are registered in haywire-app/app.py after injector creation.
        """
        registry = EditorRegistry()
        return registry

    @provider
    @singleton
    def provide_panel_registry(self) -> PanelRegistry:
        """Provide singleton PanelRegistry."""
        return PanelRegistry()

    @provider
    @singleton
    def provide_farmhand_registry(self) -> FarmhandRegistry:
        """Provide singleton FarmhandRegistry (Farmhand/MCP-tool components, kind 'farmhand')."""
        return FarmhandRegistry()

    @provider
    @singleton
    def provide_library_state_registry(self) -> StateRegistry:
        """Provide singleton StateRegistry — class registry for LibraryState subclasses."""
        return StateRegistry()

    @provider
    @singleton
    def provide_library_state_container(self, state_registry: StateRegistry) -> LibraryStateContainer:
        """Provide singleton LibraryStateContainer — instance pool for LibraryStates.

        Holds the state_registry so on_library_enabled / catch-up can query
        it without an extra argument every call. Subscription to event
        channels is wired in two stages by LibrarySystemService.initialize():
        subscribe_to_lifecycle_events() BEFORE enable_all_libraries() (so
        state classes are instantiated as each library is scanned), and
        subscribe_to_library_callbacks(library_registry) AFTER the enable
        loop (so on_enable only fires once every library has registered
        its components — the load-order fix).

        Also publishes via set_library_state_container() so AppState authors
        can read it from ambient context (e.g. for constructing Interpreters).
        """
        container = LibraryStateContainer(state_registry)
        set_library_state_container(container)
        return container

    @provider
    @singleton
    def provide_signal_dispatcher(self, container: LibraryStateContainer) -> SignalDispatcher:
        """Provide the singleton SignalDispatcher — the cross-peer fan-out channel.

        Binds the container here rather than in ``SignalDispatcher.__init__``
        so the dispatcher stays dependency-free; ``bind_dispatcher`` stamps the
        weakref every ``AppState`` uses in ``_signal_emit``.
        """
        dispatcher = SignalDispatcher()
        container.bind_dispatcher(dispatcher)
        set_signal_dispatcher(dispatcher)
        return dispatcher

    @provider
    @singleton
    def provide_session_manager(
        self, dispatcher: SignalDispatcher, container: LibraryStateContainer
    ) -> SessionManager:
        """Provide singleton SessionManager — browser-session lifecycle only.

        Takes the dispatcher so every Session lands in the same fan-out, and so
        resolving this pulls the dispatcher transitively — which guarantees
        ``bind_dispatcher`` runs before any ``AppState.on_enable``.

        Also publishes to the ambient DI context for deep callers.
        """
        manager = SessionManager(dispatcher=dispatcher, container=container)
        set_session_manager(manager)
        return manager

    @provider
    @singleton
    def provide_node_factory(
        self, node_registry: NodeRegistry, macro_registry: MacroRegistry
    ) -> NodeFactory:
        """Provide NodeFactory as pure utility."""
        factory = NodeFactory(node_registry, macro_registry)
        set_node_factory(factory)
        return factory

    @provider
    @singleton
    def provide_adapter_factory(self, adapter_registry: AdapterRegistry) -> AdapterFactory:
        """Provide AdapterFactory for creating adapter chains."""
        factory = AdapterFactory(adapter_registry)
        set_adapter_factory(factory)
        return factory

    @provider
    @singleton
    def provide_widget_factory(self, widget_registry: WidgetRegistry) -> WidgetFactory:
        """Provide singleton WidgetFactory."""
        return WidgetFactory(widget_registry)

    @provider
    @singleton
    def provide_skin_factory(
        self, skin_registry: SkinRegistry, widget_factory: WidgetFactory
    ) -> SkinFactory:
        """Provide SkinFactory."""
        return SkinFactory(skin_registry, widget_factory)

    @provider
    @singleton
    def provide_theme_registry(self) -> ThemeRegistry:
        """Provide singleton ThemeRegistry.

        Themes are registered by haybale-core via register_components() when libraries load.
        """
        return ThemeRegistry()

    # -------------------------------------------------------------------------
    def _detect_project_root(self) -> str:
        """Auto-detect project root by looking for pyproject.toml."""
        current_dir = Path(__file__).parent

        # Walk up the directory tree looking for pyproject.toml
        while current_dir != current_dir.parent:
            if (current_dir / "pyproject.toml").exists():
                return str(current_dir)
            current_dir = current_dir.parent

        # Fallback to current working directory
        return os.getcwd()


class LibrarySystemService:
    """Service that handles library system initialization and provides easy access to components.

    This service encapsulates the complexity of setting up the library discovery system
    and loading all libraries into the appropriate registries.
    """

    def __init__(self, injector: Injector):
        """Initialize with DI injector.

        Args:
            injector: The configured DI injector
        """
        self.injector = injector
        self._initialized = False

    def initialize(self, enable_states: bool = True) -> LibrarySystemService:
        """Initialize the library system by loading all libraries.

        Args:
            enable_states: Create every enabled library's states and run their
                           ``on_enable``. Off, the state classes are still
                           registered, but no state is created: for a boot
                           that only reads the registries, such as
                           ``haywire docs``, where a state's ``on_enable``
                           would do work nobody asked for (#758).

        Returns:
            Self for method chaining
        """
        if self._initialized:
            return self

        logging.basicConfig(level=logging.WARNING)
        logger.info("Initializing the library system")

        # Get all required services from DI — order matters for ambient context:
        # TypeRegistry and SettingsRegistry are used by BaseNode constructors,
        # NodeFactory by NodeWrapper, AdapterFactory by EdgeWrapper. All four must be
        # eagerly resolved here so their providers set the context vars before any
        # graph/node construction can happen.
        settings_registry = self.injector.get(
            SettingsRegistry
        )  # must be first — wires FrameworkSettings._registry and loads TOML
        self._logging_configurator = LoggingConfigurator(settings_registry)
        library_registry = self.injector.get(LibraryRegistry)
        theme_registry = self.injector.get(ThemeRegistry)
        type_registry = self.injector.get(TypeRegistry)
        adapter_registry = self.injector.get(AdapterRegistry)
        widget_registry = self.injector.get(WidgetRegistry)
        node_registry = self.injector.get(NodeRegistry)
        macro_registry = self.injector.get(MacroRegistry)
        catalog_registry = self.injector.get(CatalogRegistry)
        skin_registry = self.injector.get(SkinRegistry)
        panel_registry = self.injector.get(PanelRegistry)
        editor_registry = self.injector.get(EditorRegistry)
        library_state_registry = self.injector.get(StateRegistry)
        farmhand_registry = self.injector.get(FarmhandRegistry)
        library_state_container = self.injector.get(LibraryStateContainer)
        # NOTE: container subscriptions are wired in two stages — lifecycle
        # events BEFORE enable_all_libraries(), per-library callbacks +
        # catch-up loop AFTER. See the calls below the scan_for_libraries
        # block.
        self.injector.get(AdapterFactory)  # sets ambient context for EdgeWrapper
        self.injector.get(NodeFactory)  # sets ambient context for NodeWrapper
        # Pulls SignalDispatcher transitively, which runs bind_dispatcher —
        # AppState._signal_emit needs that weakref before on_enable.
        self.injector.get(SessionManager)  # sets ambient context for AppState.on_enable

        # Link registries to library registry for management
        library_registry.add_class_registry(ThemeRegistry, theme_registry)
        library_registry.add_class_registry(SettingsRegistry, settings_registry)
        library_registry.add_class_registry(TypeRegistry, type_registry)
        library_registry.add_class_registry(AdapterRegistry, adapter_registry)
        library_registry.add_class_registry(WidgetRegistry, widget_registry)
        library_registry.add_class_registry(NodeRegistry, node_registry)
        library_registry.add_class_registry(MacroRegistry, macro_registry)
        library_registry.add_class_registry(CatalogRegistry, catalog_registry)
        library_registry.add_class_registry(SkinRegistry, skin_registry)
        library_registry.add_class_registry(PanelRegistry, panel_registry)
        library_registry.add_class_registry(EditorRegistry, editor_registry)
        library_registry.add_class_registry(StateRegistry, library_state_registry)
        library_registry.add_class_registry(FarmhandRegistry, farmhand_registry)

        # Set up registry subscribers for cross-registry updates
        # this ensures that when new types are added,
        # nodes, widgets and adapters are updated accordingly
        type_registry.add_registry_subscriber(adapter_registry)
        type_registry.add_registry_subscriber(widget_registry)
        type_registry.add_registry_subscriber(node_registry)

        # When a LibrarySettings file changes on disk (hot-reload), propagate the
        # FileChangeEvent downstream so any module that imports from it gets reloaded.
        # This mirrors the type_registry → node_registry pattern.

        settings_registry.add_registry_subscriber(library_state_registry)
        settings_registry.add_registry_subscriber(node_registry)
        settings_registry.add_registry_subscriber(skin_registry)
        settings_registry.add_registry_subscriber(panel_registry)
        settings_registry.add_registry_subscriber(editor_registry)

        library_state_registry.add_registry_subscriber(node_registry)
        library_state_registry.add_registry_subscriber(panel_registry)
        library_state_registry.add_registry_subscriber(editor_registry)

        # Startup wiring for the LibraryStateContainer's two-phase lifecycle.
        logger.debug("Scanning for libraries")
        library_registry.scan_for_libraries()

        # Skip user-disabled libraries before the enable loop.
        library_registry.apply_persisted_disabled_state()

        # Subscribe BEFORE the enable loop so CLASS_ADDED events during each
        # library's enable() instantiate its state classes immediately.
        # on_enable is deferred until after the loop.
        if enable_states:
            library_state_container.subscribe_to_lifecycle_events()

        # AppState.on_enable resolves framework services from these globals;
        # publish before any on_enable runs.
        set_library_system(self)
        set_global_injector(self.injector)

        logger.debug("Enabling libraries")
        library_registry.enable_all_libraries()

        # Subscribe AFTER the enable loop, then catch up on every library that
        # was enabled. Filter on library.enabled so persisted-disabled libraries
        # (skipped above) aren't falsely marked enabled.
        if enable_states:
            library_state_container.subscribe_to_library_callbacks(library_registry)
            for library in library_registry._libraries.values():
                if library.enabled:
                    library_state_container.on_library_enabled(library)

        self._log_library_discovery_results()
        self.log_registry_status()
        self._log_settings_status(settings_registry)

        self._initialized = True
        logger.info("Library system initialized")

        return self

    def _log_settings_status(self, registry: SettingsRegistry) -> None:
        """Log the settings registry's tiers and categories at DEBUG."""
        if not logger.isEnabledFor(logging.DEBUG):
            return
        definitions = registry.all_definitions()
        categories = registry.definitions_by_category()
        custom_values = sum(1 for name in definitions if registry.get_global(name).is_set)

        lines = [
            "Settings status:",
            f"   Total settings:     {len(definitions)}",
            f"   Categories:         {len(categories)}",
            f"   Custom values:      {custom_values}",
            f"   Global tier:        {registry._global_path}",
            f"   Workspace tier:     {registry._workspace_path}",
            f"   File watching:      "
            f"global={'on' if registry._global_watch_enabled else 'off'}, "
            f"workspace={'on' if registry._workspace_watch_enabled else 'off'}",
            "   Categories:",
        ]
        lines += [
            f"      • {cat_name}: {len(defns)} settings" for cat_name, defns in sorted(categories.items())
        ]
        logger.debug("\n".join(lines))

    def _log_library_discovery_results(self) -> None:
        """Log how many libraries loaded at INFO, and each one's details at DEBUG."""
        library_registry = self.injector.get(LibraryRegistry)
        loaded_libraries = library_registry.list_names()

        if not loaded_libraries:
            logger.warning("No libraries loaded")
            return
        logger.info(f"Loaded {len(loaded_libraries)} libraries")

        if not logger.isEnabledFor(logging.DEBUG):
            return

        from haywire.core.library.discovery import InstallType, LibraryDiscovery

        discovered = LibraryDiscovery.discover_installed_libraries()
        if discovered:
            lines = [f"Found {len(discovered)} libraries via entry points:"]
            for lib_info in discovered:
                lines.append(f"  • {lib_info.identity.label} ({lib_info.identity.name})")
                lines.append(f"      Type: {lib_info.install_type.value}")
                lines.append(f"      Path: {lib_info.library_path}")
                if lib_info.entry_point_name:
                    lines.append(f"      Entry Point: {lib_info.entry_point_name}")
        else:
            lines = ["No libraries found via entry points (normal if libraries aren't pip installed)"]
        logger.debug("\n".join(lines))

        lines = ["Loaded libraries:"]
        for lib_id in loaded_libraries:
            identity = library_registry.get_library_identity(lib_id)
            source = library_registry.get_library_source(lib_id)
            install_type = library_registry.get_library_install_type(lib_id)
            enabled = library_registry.is_library_enabled(lib_id)

            # Determine how the library was added
            install_method = "Unknown"
            if install_type == InstallType.REGULAR:
                install_method = "Pip (regular install)"
            elif install_type == InstallType.EDITABLE:
                install_method = "Pip (editable install)"
            elif install_type == InstallType.FOLDER:
                # Determine if it's core or search path
                if source and "src/haywire/libraries" in source:
                    install_method = "Core library"
                else:
                    install_method = "Search path"

            status = "✓" if enabled else "✗"
            lines += [
                f"  {status} {identity.label}",
                f"      ID:             {lib_id}",
                f"      Version:        {identity.version}",
                f"      Enabled:        {enabled}",
                f"      Linked:         {identity.linked_libraries}",
                f"      Source:         {source}",
                f"      Install Method: {install_method}",
            ]
        logger.debug("\n".join(lines))

    def log_registry_status(self) -> None:
        """Log every registry's contents at DEBUG and their totals at INFO."""
        adapter_registry = self.injector.get(AdapterRegistry)
        widget_registry = self.injector.get(WidgetRegistry)
        skin_registry = self.injector.get(SkinRegistry)
        node_registry = self.injector.get(NodeRegistry)
        type_registry = self.injector.get(TypeRegistry)
        editor_registry = self.injector.get(EditorRegistry)
        panel_registry = self.injector.get(PanelRegistry)
        theme_registry = self.injector.get(ThemeRegistry)
        farmhand_registry = self.injector.get(FarmhandRegistry)
        library_registry = self.injector.get(LibraryRegistry)

        all_libraries = library_registry.list_names()
        all_nodes = node_registry.list_names()
        all_types = type_registry.list_names()
        all_adapters = adapter_registry.list_names()
        all_widgets = widget_registry.list_names()
        all_skins = skin_registry.list_names()
        all_editors = editor_registry.list_names()
        all_panels = panel_registry.list_names()
        all_workbench_themes = theme_registry.list_workbench_keys()
        all_node_themes = theme_registry.list_node_theme_keys()
        all_farmhands = farmhand_registry.list_names()

        if logger.isEnabledFor(logging.DEBUG):
            lines = ["Registry status:"]
            for title, keys in (
                ("Libraries", all_libraries),
                ("Nodes", all_nodes),
                ("Types", all_types),
                ("Adapters", all_adapters),
                ("Widgets", all_widgets),
                ("Skins", all_skins),
                ("Editors", all_editors),
            ):
                lines.append(f"  {title}:")
                lines += [f"   • {key}" for key in keys]

            # Panels grouped by surface
            lines.append("  Panels:")
            by_surface: dict[str, list] = {}
            for panel_key in all_panels:
                cls = panel_registry.get(panel_key)
                if cls is None:
                    continue
                surface = getattr(cls.class_identity, "surface", None)
                surface_id = getattr(surface, "id", "?") if surface is not None else "?"
                by_surface.setdefault(surface_id, []).append((panel_key, cls))
            for surface_id in sorted(by_surface):
                lines.append(f"   {surface_id}:")
                for panel_key, cls in by_surface[surface_id]:
                    hosts = getattr(cls.class_identity, "hosts", ())
                    hosted = ", ".join(getattr(h, "id", "?") for h in hosts) if hosts else "leaf"
                    lines.append(f"      • {panel_key}  (hosts: {hosted})")

            lines.append("  Themes:")
            lines += [f"   • {key} (workbench)" for key in all_workbench_themes]
            lines += [f"   • {key} (node)" for key in all_node_themes]
            lines.append("  Farmhands:")
            lines += [f"   • {key}" for key in all_farmhands]
            logger.debug("\n".join(lines))

        logger.info(
            f"Registered: {len(all_libraries)} libraries, {len(all_nodes)} nodes, "
            f"{len(all_types)} types, {len(all_adapters)} adapters, "
            f"{len(all_widgets)} widgets, {len(all_skins)} skins, "
            f"{len(all_editors)} editors, {len(all_panels)} panels, "
            f"{len(all_workbench_themes) + len(all_node_themes)} themes, "
            f"{len(all_farmhands)} farmhands"
        )

    # =========================================================================
    # Convenience methods for getting common services
    # =========================================================================

    def get_node_registry(self) -> NodeRegistry:
        """Get the node registry."""
        return self.injector.get(NodeRegistry)

    def get_macro_registry(self) -> MacroRegistry:
        """Get the macro registry."""
        return self.injector.get(MacroRegistry)

    def get_catalog_registry(self) -> CatalogRegistry:
        """Get the model catalog registry."""
        return self.injector.get(CatalogRegistry)

    def get_skin_registry(self) -> SkinRegistry:
        """Get the skin registry."""
        return self.injector.get(SkinRegistry)

    def get_widget_registry(self) -> WidgetRegistry:
        """Get the widget registry."""
        return self.injector.get(WidgetRegistry)

    def get_adapter_registry(self) -> AdapterRegistry:
        """Get the adapter registry."""
        return self.injector.get(AdapterRegistry)

    def get_type_registry(self) -> TypeRegistry:
        """Get the type registry."""
        return self.injector.get(TypeRegistry)

    def get_library_registry(self) -> LibraryRegistry:
        """Get the library registry."""
        return self.injector.get(LibraryRegistry)

    def get_node_factory(self) -> NodeFactory:
        """Get the node factory."""
        return self.injector.get(NodeFactory)

    def get_adapter_factory(self) -> AdapterFactory:
        """Get the adapter factory."""
        return self.injector.get(AdapterFactory)

    def get_skin_factory(self) -> SkinFactory:
        """Get the skin factory."""
        return self.injector.get(SkinFactory)

    def get_widget_factory(self) -> WidgetFactory:
        """Get the widget factory."""
        return self.injector.get(WidgetFactory)

    def get_theme_registry(self) -> ThemeRegistry:
        """Get the theme registry."""
        return self.injector.get(ThemeRegistry)

    def get_settings_registry(self) -> SettingsRegistry:
        """Get the global settings registry."""
        return self.injector.get(SettingsRegistry)

    def get_panel_registry(self) -> PanelRegistry:
        """Get the panel registry."""
        return self.injector.get(PanelRegistry)

    def get_editor_registry(self) -> EditorRegistry:
        """Get the editor type registry."""
        return self.injector.get(EditorRegistry)

    def get_state_registry(self) -> StateRegistry:
        """Get the library state registry."""
        return self.injector.get(StateRegistry)

    def get_farmhand_registry(self) -> FarmhandRegistry:
        """Get the farmhand (MCP tool) registry."""
        return self.injector.get(FarmhandRegistry)

    # =========================================================================
    # Component lookup by registry_key
    # =========================================================================

    # Maps the singular comp_type segment of a registry_key (lib_id:TYPE:class)
    # onto the getter method that returns the owning registry.
    _REGISTRY_GETTERS: dict[str, str] = {
        NODE: "get_node_registry",
        MACRO: "get_macro_registry",
        WIDGET: "get_widget_registry",
        TYPE: "get_type_registry",
        ADAPTER: "get_adapter_registry",
        SKIN: "get_skin_registry",
        THEME: "get_theme_registry",
        SETTING: "get_settings_registry",
        STATE: "get_state_registry",
        PANEL: "get_panel_registry",
        EDITOR: "get_editor_registry",
        FARMHAND: "get_farmhand_registry",
        CATALOG: "get_catalog_registry",
    }

    def get_registry_for_key(self, registry_key: str) -> BaseRegistry | None:
        """Return the registry that owns ``registry_key``, or None.

        Resolves the appropriate registry from the comp_type segment of the
        key (e.g. 'node' in 'mylib:node:MyNode'). Returns None when the key is
        malformed or the comp_type is unknown.
        """
        if not registry_key:
            return None
        try:
            _lib_id, comp_singular, _class_name = split_reg_key(registry_key)
        except ValueError:
            return None
        getter_name = self._REGISTRY_GETTERS.get(comp_singular)
        if getter_name is None:
            return None
        getter = getattr(self, getter_name, None)
        return getter() if getter is not None else None

    def lookup_component_class(self, registry_key: str) -> type | None:
        """Return the component class registered under ``registry_key``, or None.

        Resolves the owning registry via :meth:`get_registry_for_key`, then
        looks the class up. Returns None when the key is malformed, the
        registry is unavailable, or the class is not found.
        """
        registry = self.get_registry_for_key(registry_key)
        if registry is None:
            return None
        return registry.get(registry_key)

    def get_component_doc_path(self, registry_key: str) -> Path | None:
        """Return the path to a component's documentation file, or None.

        Looks up the library that owns this component and returns the path to the
        page ``haywire docs`` generated for it (e.g.
        ``<module>/docs/lib_id.node.ClassName.md``).

        Returns None if:
        - The registry_key is malformed
        - The owning library is not loaded
        - No page was generated for the component

        Args:
            registry_key: Component registry key (e.g. 'lib_id:node:ClassName')

        Returns:
            Path to the docs file, or None if unavailable
        """
        from pathlib import Path

        from haywire.core.library.kinds import doc_filename

        try:
            lib_id, _, _ = split_reg_key(registry_key)
        except ValueError:
            return None

        # Get the source path of the owning library
        library_registry = self.get_library_registry()
        if library_registry is None:
            return None

        source_path = library_registry.get_library_source(lib_id)
        if not source_path:
            return None

        doc_file = Path(source_path) / "docs" / doc_filename(registry_key)

        # Only return path if file exists
        return doc_file if doc_file.exists() else None

    # =========================================================================
    # Settings convenience methods
    # =========================================================================

    def get_setting(self, name: str) -> Any:
        """Get a resolved setting value.

        Args:
            name: Setting name (e.g., 'ui.node.bg_color')

        Returns:
            Resolved value
        """
        registry = self.get_settings_registry()
        value, _ = registry.resolve(name)
        return value

    def set_setting(self, name: str, value: Any) -> None:
        """Set a global setting value.

        Args:
            name: Setting name
            value: Value to set
        """
        registry = self.get_settings_registry()
        registry.set_global(name, value)

    def save_settings(self) -> None:
        """Save current settings to JSON file."""
        registry = self.get_settings_registry()
        registry.save_to_json()

    def reload_settings(self) -> None:
        """Reload settings from both JSON tiers."""
        registry = self.get_settings_registry()
        if registry._global_path and registry._global_path.exists():
            registry._reload_from_file(registry._global_path, tier="global")
        if registry._workspace_path and registry._workspace_path.exists():
            registry._reload_from_file(registry._workspace_path, tier="workspace")


def create_haywire_injector(
    workspace_root: str | None = None,
    library_paths: list[str] | None = None,
    enable_file_watching: bool = True,
    settings_path: str | None = None,
    watch_settings: bool = True,
    host_store: HostStore | None = None,
    workspace_settings_path: str | None = None,
) -> Injector:
    """Create and configure a Haywire DI injector.

    Args:
        workspace_root:       Root path of the workspace (auto-detected if None).
        library_paths:        Additional library paths to scan.
        enable_file_watching: Watch every editable and folder library for hot
                              reload, with a 0.5 s debounce. A regular install is never
                              watched. Off, no library is watched, whatever its
                              ``@library(file_watcher=...)`` says.
        settings_path:        Path to the global settings JSON file
                              (default: ~/.haywire/settings.json).
        watch_settings:       Whether to watch settings files for hot reload.
        host_store:           Optional HostStore for engine bootstrap state.
                              ``None`` → in-memory (writes don't persist).
        workspace_settings_path: Path to the workspace settings JSON file
                              (default: <workspace_root>/.haywire/settings.json).
                              Split from workspace_root so a caller can keep the
                              real workspace for library discovery while sending
                              settings *writes* somewhere disposable — the
                              workspace tier is the one the app writes back to.
                              See HaywireModule and
                              .insights/project_tests_wrote_workspace_settings.md.

    Returns:
        Configured DI injector.
    """
    module = HaywireModule(
        workspace_root=workspace_root,
        library_paths=library_paths,
        enable_file_watching=enable_file_watching,
        settings_path=settings_path,
        watch_settings=watch_settings,
        host_store=host_store,
        workspace_settings_path=workspace_settings_path,
    )

    return Injector([module])


def create_library_system_service(
    workspace_root: str | None = None,
    library_paths: list[str] | None = None,
    enable_file_watching: bool = True,
    settings_path: str | None = None,
    watch_settings: bool = True,
    host_store: HostStore | None = None,
    workspace_settings_path: str | None = None,
    enable_states: bool = True,
) -> LibrarySystemService:
    """Create and initialize a complete library system service.

    Convenience function that creates the DI injector, creates the service,
    and initializes the library system in one call.

    Args:
        workspace_root:       Root path of the workspace (auto-detected if None).
        library_paths:        Additional library paths to scan.
        enable_file_watching: Watch every editable and folder library for hot
                              reload, with a 0.5 s debounce. A regular install is never
                              watched. Off, no library is watched, whatever its
                              ``@library(file_watcher=...)`` says.
        settings_path:        Path to the global settings JSON file
                              (default: ~/.haywire/settings.json).
        watch_settings:       Whether to watch settings files for hot reload.
        host_store:           Optional HostStore for engine bootstrap state.
                              ``None`` → in-memory (writes don't persist).
        workspace_settings_path: Path to the workspace settings JSON file
                              (default: <workspace_root>/.haywire/settings.json).
                              Pass a disposable path (e.g. under a tempdir) for
                              any standalone script or harness that needs a
                              real workspace_root for library discovery but
                              must not write settings back into it — see
                              .insights/project_tests_wrote_workspace_settings.md.
        enable_states:        Create every enabled library's states and run
                              their ``on_enable``. Off, the state classes are
                              still registered, but no state is created: for a
                              command that only reads the registries
                              (``haywire docs``, ``haywire verify``), where a
                              state would open a project or fetch from the
                              network, and fails without a workspace root (#758).

    Returns:
        Initialized LibrarySystemService.
    """
    injector = create_haywire_injector(
        workspace_root=workspace_root,
        library_paths=library_paths,
        enable_file_watching=enable_file_watching,
        settings_path=settings_path,
        watch_settings=watch_settings,
        host_store=host_store,
        workspace_settings_path=workspace_settings_path,
    )

    service = LibrarySystemService(injector)
    service.initialize(enable_states=enable_states)

    return service


# ============================================================================
# Global Helper Functions for DI Access
# ============================================================================

_global_injector: Injector | None = None
_global_library_system: LibrarySystemService | None = None


def set_global_injector(injector: Injector | None) -> None:
    """Set the global DI injector.

    This should be called during application initialization.

    Args:
        injector: The configured injector to use globally (or None to clear,
            as test teardown does — mirrors ``set_library_system``)
    """
    global _global_injector
    _global_injector = injector


def set_library_system(service: LibrarySystemService | None) -> None:
    """Set the global LibrarySystemService.

    Should be called during application initialization.

    Args:
        service: The initialized LibrarySystemService (or None to clear)
    """
    global _global_library_system, _global_injector
    _global_library_system = service
    _global_injector = service.injector if service is not None else None


def get_library_system() -> LibrarySystemService:
    """Get the global LibrarySystemService.

    Returns:
        LibrarySystemService instance

    Raises:
        RuntimeError: If not initialized
    """
    if _global_library_system is None:
        raise RuntimeError(
            "LibrarySystemService not initialized. Call set_library_system() during app startup."
        )
    return _global_library_system


def get_theme_registry() -> ThemeRegistry:
    """Get the ThemeRegistry from the global library system."""
    return get_library_system().get_theme_registry()


def get_skin_registry() -> SkinRegistry:
    """Get the SkinRegistry from the global library system."""
    return get_library_system().get_skin_registry()


def get_type_registry() -> TypeRegistry:
    """Get the TypeRegistry from the global library system."""
    return get_library_system().get_type_registry()


def get_settings_registry() -> SettingsRegistry:
    """Get the SettingsRegistry from the global library system.

    Convenience function for quick access to settings.

    Returns:
        SettingsRegistry instance

    Raises:
        RuntimeError: If library system not initialized
    """
    return get_library_system().get_settings_registry()


def get_setting(name: str) -> Any:
    """Get a resolved setting value.

    Convenience function for quick access to settings.

    Args:
        name: Setting name (e.g., 'ui.node.bg_color')

    Returns:
        Resolved value

    Raises:
        RuntimeError: If library system not initialized
        KeyError: If setting not found
    """
    return get_library_system().get_setting(name)


def get_adapter_factory() -> AdapterFactory:
    """Get the AdapterFactory from the global injector.

    Returns:
        AdapterFactory instance

    Raises:
        RuntimeError: If global injector not set
    """
    if _global_injector is None:
        raise RuntimeError("Global injector not set. Call set_global_injector() first.")
    return _global_injector.get(AdapterFactory)
