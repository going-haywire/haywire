"""Base classes for the Haywire library system"""

from __future__ import annotations

import importlib
import logging
import sys
from abc import abstractmethod
from pathlib import Path
from typing import Any, cast

from ..errors import HaywireException, report_failure
from ..library.identity import LibraryIdentity
from ..library.utils import derive_library_identity
from .component import ComponentRegistry
from .dependency_graph import DependencyGraph
from .events import (
    FileChangeEvent,
    FileEventType,
    HotReloadRegistry,
    RegisteredClass,
)
from .folder_scan import FolderScanMixin
from .identity import BaseIdentity
from .lifecycle_event import LifeCycleEvent, LifeCycleEventType

logger = logging.getLogger(__name__)

__all__ = [
    "BaseRegistry",
    "FileChangeEvent",
    "FileEventType",
    "HotReloadRegistry",
    "RegisteredClass",
]


class BaseRegistry[T: RegisteredClass](ComponentRegistry[T], FolderScanMixin):
    """Abstract base class for all class registries.

    Generic over ``T``, the element type each concrete registry stores
    (e.g. ``NodeRegistry(BaseRegistry[BaseNode])``). Subclasses bind ``T``
    rather than narrowing the ``_register_class`` parameter.

    On a hot reload it takes only ``.py`` files. A changed module is reloaded
    after the unmanaged helper modules it imports and before the managed
    modules that import it; each managed module is evicted from
    ``sys.modules`` and imported again, and its classes are registered under
    their old registry keys. A helper that fails to reload stops the managed
    reloads; a managed module that fails is restored with its previous classes.
    Either way the components of the saved module get ``CLASS_RELOAD_FAILED``
    and stay registered with their old class.
    """

    def __init__(self):
        super().__init__()

        self._dependency_graph = DependencyGraph()  # For hot-reload dependency tracking

        # BaseClassRegistry specific attributes
        self._regkey_to_class_name: dict[str, str] = {}  # registry_key -> class name
        # module -> list of registry_keys
        self._module_to_registry_keys: dict[str, list[str]] = {}

        self._dependency_module_lifecycle_events: dict[str, LifeCycleEvent] = {}
        """Track errors during dependency module reloads and store them by registry_key"""

    @abstractmethod
    def _class_filter(self, cls: type) -> bool:
        """Function that returns True if a class should be included in this registry"""
        pass

    @abstractmethod
    def _register_class(self, cls: type[T], library_identity: LibraryIdentity | None = None) -> str | None:
        """Register a class with its library metadata"""
        pass

    @abstractmethod
    def _unregister_class(self, registry_key: str) -> type[T] | None:
        """Unregister a class by its registry_key"""
        pass

    # ============================================================================
    # Core Registry (Pure State Management)
    # ============================================================================

    def _register(
        self, registry_key: str, cls: type[T], library_identity: LibraryIdentity | None = None
    ) -> str | None:
        """Register a class with its name and optional metadata.

        Args:
            registry_key (str): The haywire registry_key of the class to register
            cls (Any): The class to register
            library_identity (Optional[LibraryIdentity]):
                The library named in error messages; ``None`` derives it from ``cls``'s module
        Returns:
            str: The haywire registry_key of the registered class
        """
        library_label = (library_identity or derive_library_identity(cls)).label

        # Check if class_identity exists
        if not hasattr(cls, "class_identity"):
            raise ValueError(
                f"Library '{library_label}': Class {cls} does not "
                f"have a class_identity attribute. Cannot register. This is "
                f"likely due to a missing condition in the implementation of "
                f"the registry's class filter method."
            )

        # Check for duplicates
        if self.has(registry_key):
            raise ValueError(
                f"Library '{library_label}': "
                f"Attempt to register Node '{cast(BaseIdentity, cls.class_identity).label}' "
                f"under an existing registry_key '{registry_key}'. "
                f"This is not allowed. Indication of double use of a node "
                f"registry_id or node class name."
            )

        # Register the class
        self._classes[registry_key] = cls

        self._regkey_to_class_name[registry_key] = cls.__name__

        # Track module to class mapping
        module_name = cls.__module__
        if module_name not in self._module_to_registry_keys:
            self._module_to_registry_keys[module_name] = []
        if registry_key not in self._module_to_registry_keys[module_name]:
            self._module_to_registry_keys[module_name].append(registry_key)

        return registry_key

    def _unregister(self, registry_key: str) -> type[T] | None:
        """Remove a class from the registry.

        Args:
            registry_key (str): The haywire registry_key of the class to unregister
        Returns:
            type[Any] | None: The unregistered class, or None if not found
        """
        if registry_key in self._regkey_to_class_name:
            del self._regkey_to_class_name[registry_key]

        # Remove from registry
        delete_cls = self._classes.get(registry_key)
        if registry_key in self._classes:
            # Clean up module to class mapping
            module_name = delete_cls.__module__
            if module_name in self._module_to_registry_keys:
                if registry_key in self._module_to_registry_keys[module_name]:
                    self._module_to_registry_keys[module_name].remove(registry_key)
                    if not self._module_to_registry_keys[module_name]:
                        del self._module_to_registry_keys[module_name]
            # Finally delete the class
            del self._classes[registry_key]
        return delete_cls

    # ============================================================================
    # Folder-Aware Registry (File System Integration)
    # ============================================================================

    def add_folder(
        self,
        folder_path: str,
        library_identity: LibraryIdentity,
        exclude_patterns: list[str] | None = None,
    ):
        """Add the folder's classes matching the registry's class filter to this registry.

        This is the initial scan of the folder.

        This method is called by the library when it is enabled.

        Args:
            folder_path (str): Path to the folder to scan
            exclude_patterns (Optional[list[str]]): Substrings of a file name that leave
                the file out; ``None`` excludes nothing
        """
        if folder_path in self._folder_to_library:
            logger.warning(
                f"Library '{library_identity.label}': Folder "
                f"'{folder_path[len(library_identity.folder_path) :]}' is already registered "
                f"in registry '{self.__class__.__name__}'. Skipping."
            )
            return

        self._folder_to_library[folder_path] = library_identity

        rel_path = folder_path[len(library_identity.folder_path) :]
        logger.info(
            f"Library '{library_identity.label}': START Scanning folder "
            f"'{rel_path}' for files to register classes..."
        )

        file_paths = self.folder_scan_for_pyfiles(folder_path, exclude_patterns)

        module_name = "Unknown"

        for file_path in file_paths:
            try:
                resolved = self.resolve_module_name(
                    file_path, library_identity.folder_path, library_identity.module_name
                )
                if resolved is None:
                    logger.warning(
                        f"Library '{library_identity.label}': could not resolve module name "
                        f"for {file_path}. Skipping."
                    )
                    continue
                module_name = resolved
                # A broken file raises its real SyntaxError into the report below.
                self._parse_python_file(file_path)
                self._on_creation(module_name, library_identity)

            except Exception as e:
                try:
                    HaywireException.from_exception(
                        exception=e,
                        operation="Registry folder import",
                        message=(
                            f"Failed while importing folder '{file_path}' in "
                            f"library '{library_identity.label}'"
                        ),
                    ).enrich(module_name=module_name, library_identity=library_identity).log(self.logger)
                except Exception:
                    logger.error(
                        f"Library '{library_identity.label}': Failed notifying registry : {e}", exc_info=True
                    )

        self._notify_batch_event_subscribers()

        logger.info(
            f"Library '{library_identity.label}': ... Scanning folder -> DONE. "
            f"{len(file_paths)} files processed."
        )

    def remove_folder(
        self,
        folder_path: str,
        library_identity: LibraryIdentity,
        exclude_patterns: list[str] | None = None,
    ):
        """Remove all classes associated with a library_identity from this registry.

        This method is called by the library when it is disabled.

        Args:
            folder_path (str): Path to the folder to remove
            exclude_patterns (Optional[list[str]]): Substrings of a file name that leave
                the file out; ``None`` excludes nothing
        """
        del self._folder_to_library[folder_path]

        file_paths = self.folder_scan_for_pyfiles(folder_path, exclude_patterns)

        module_name = "Unknown"

        for file_path in file_paths:
            try:
                resolved = self.resolve_module_name(
                    file_path, library_identity.folder_path, library_identity.module_name
                )
                if resolved is None:
                    logger.warning(
                        f"Library '{library_identity.label}': could not resolve module name "
                        f"for {file_path}. Skipping."
                    )
                    continue
                module_name = resolved
                self._on_delete(module_name, library_identity)

            except Exception as e:
                try:
                    rel_path = folder_path[len(library_identity.folder_path) :]
                    HaywireException.from_exception(
                        exception=e,
                        operation="Registry folder import",
                        message=(
                            f"Failed while importing folder '...{rel_path}' in "
                            f"library '{library_identity.label}'"
                        ),
                    ).enrich(module_name=module_name, library_identity=library_identity).log(self.logger)
                except Exception:
                    logger.error(f"Library '{library_identity.label}': Failed notifying registry : {e}")

        self._notify_batch_event_subscribers()

    # ============================================================================
    # Hot-Reload Registry (Reload Orchestration)
    # ============================================================================

    def event_dispatcher(self, event: FileChangeEvent):
        """Dispatch file change events to the appropriate handlers based on event type.

        This method is called by the file watcher when a file change is detected.
        A CREATED for a module that is already imported is handled as MODIFIED: its
        classes are reloaded under their registry keys.

        Args:
            event (FileChangeEvent): The file change event to handle
        """
        if not event.file_path.endswith(".py"):
            # Not a Python module — nothing here to reload. The watcher is a
            # router and offers us every file under the folders we claimed;
            # deciding that only modules matter is this registry's business, not
            # the router's.
            #
            # This sits above resolve_module_name deliberately: that call strips
            # the suffix, so 'foo/nodes.toml' would resolve onto the real
            # 'nodes.py' module — and DELETED skips validation entirely, so a
            # guard further down would let a haybale.toml delete reach _on_delete.
            return None

        module_name = None
        rewritten = False

        try:
            # Skip validation for deleted files
            logger.info(
                f"Library '{event.library_identity.label}': "
                f"Registry '{self.__class__.__name__}': "
                f"DETECTED Hot Reloading event: file-'{event.event_type.value}' "
                f"on file: {event.file_path[len(event.library_identity.folder_path) :]}. "
                f"INITIATING ..."
            )

            # Resolve module name..
            file_path = Path(event.file_path)
            resolved = self.resolve_module_name(
                file_path, event.library_identity.folder_path, event.library_identity.module_name
            )
            if resolved is None:
                self.logger.error(
                    f"Library '{event.library_identity.label}': could not resolve module name "
                    f"for {file_path}. Skipping Hot Reloading."
                )
                return None
            module_name = resolved

            # ... before validating the file
            if event.event_type != FileEventType.DELETED:  # no need to validate deleted files
                # An author's broken save raises its real SyntaxError (file, line,
                # caret) into the reload-failure path below.
                self._parse_python_file(event.file_path)

            loaded = module_name in sys.modules
            # A CREATED for a loaded module is a file rewritten in place (git unlinks and
            # creates a file it changes): registering it afresh would collide with its classes.
            rewritten = event.event_type == FileEventType.CREATED and loaded
            if event.dependency_event or event.event_type == FileEventType.MODIFIED or rewritten:
                if loaded:
                    # A component module that lost its managed status is
                    # re-promoted before the reload, so the change below takes
                    # the managed path (which re-registers the classes) instead
                    # of a bare importlib.reload that leaves the registry
                    # pointing at the old ones.
                    if self._is_demoted_component(module_name, event.file_path):
                        self.logger.warning(
                            f"Library '{event.library_identity.label}': module '{module_name}' is no "
                            f"longer tracked as managed but its file is still present — re-promoting "
                            f"it so its classes are re-registered."
                        )
                        self._dependency_graph.add_managed_module(
                            module_name, self._get_tracking_scopes(event.library_identity)
                        )
                    self._on_change(module_name, event.library_identity, event)
                else:
                    # covering an edge case where a module is modified but
                    # not yet loaded
                    self.logger.info(
                        f"Library '{event.library_identity.label}': Module "
                        f"'{module_name}' not found in sys.modules. Creating "
                        f"new module."
                    )
                    self._on_creation(module_name, event.library_identity, event)
            elif event.event_type == FileEventType.CREATED:
                self._on_creation(module_name, event.library_identity, event)
            elif event.event_type == FileEventType.DELETED:
                self._on_delete(module_name, event.library_identity)

            self.logger.info(f"Library '{event.library_identity.label}': ...Hot Reloading -> DONE.")

            # Event now contains all reloaded_modules
            # Flag as dependency event if applicable to inform subscribers about its nature
            event.dependency_event = True
            # Notify registry subscribers after successful reload
            self._notify_registry_subscribers(event)

            self._notify_batch_event_subscribers()

        except Exception as e:
            self._lifecycle_event_queue.clear()  # Clear any pending events
            if module_name:
                if event.event_type == FileEventType.MODIFIED or rewritten:
                    # Reload failed during modification
                    for key in self._module_to_registry_keys.get(module_name, []):
                        error = HaywireException.from_exception(
                            exception=e,
                            operation="Registry Hotreload File Module Reload",
                            message=(
                                f"Failed reloading module '{module_name}' in "
                                f"library '{event.library_identity.label}'"
                            ),
                        ).enrich(
                            registry_key=key,
                            module_name=module_name,
                            library_identity=event.library_identity,
                        )
                        lc_event = LifeCycleEvent(
                            registry_key=key,
                            event_type=LifeCycleEventType.CLASS_RELOAD_FAILED,
                            affected_class=self.get(key),
                            library_identity=event.library_identity,
                            module_name=module_name,
                            error=error,
                        )
                        # one might be tempted to unregister the class here,
                        # but we want to keep the broken class registered so that
                        # we can report its error state to consumers
                        self._queue_lifecycle_event(lc_event)
                    self._notify_batch_event_subscribers()
                elif event.dependency_event and len(self._dependency_module_lifecycle_events) > 0:
                    # Notify subscribers about dependency reload failure
                    for lc_event in self._dependency_module_lifecycle_events.values():
                        self._queue_lifecycle_event(lc_event)
                    self._notify_batch_event_subscribers()
                    self._dependency_module_lifecycle_events.clear()
            try:
                HaywireException.from_exception(
                    exception=e,
                    operation="Registry Hotreload Callback",
                    message=(
                        f"Failed notifying about file {event.event_type.value} "
                        f"in library '{event.library_identity.label}'"
                    ),
                ).enrich(
                    module_name=locals().get("module_name", "unknown"),
                    library_identity=event.library_identity,
                ).log(self.logger)
            except Exception as logging_error:
                self.logger.error(
                    f"Library '{event.library_identity.label}': "
                    f"Failed notifying registry on file:{event.file_path}' :"
                    f" {logging_error}"
                )

            self.logger.error(
                f"Library '{event.library_identity.label}': "
                f"...Hot Reloading on file on file: {event.file_path} -> FAILED."
            )

    def _on_creation(
        self,
        module_name: str,
        library_identity: LibraryIdentity,
        file_event: FileChangeEvent | None = None,
    ):
        """Called when a new module is created / loaded.

        Args:
            module (str): The module name that has been created.
            file_event: The originating FileChangeEvent, if any. When present,
                registry subscribers are notified so dependent modules in other
                libraries (e.g. HaystackState depending on GraphAppState) are
                cascaded after a re-enable.

        Returns:
            list: List of relevant classes that are in this module
        """
        if module_name is None:
            return  # Skip processing if validation failed

        # force_reload=False: if the module is already in sys.modules
        # (because some earlier import path loaded it), keep that class
        # object — re-importing would produce a fresh class and leave
        # any pre-existing references stale. Hot-reload of changed
        # files goes through _reload_managed_module, not here.
        added_classes, _ = self.module_scan_for_classes(module_name, library_identity, self._class_filter)
        if added_classes:
            # Get tracking scopes from library dependencies
            scope_prefixes = self._get_tracking_scopes(library_identity)

            # This module contains managed classes - track it with scope prefixes
            self._dependency_graph.add_managed_module(module_name, scope_prefixes)

            for cls in added_classes:
                # module_scan_for_classes yields bare `type` filtered by
                # _class_filter, so each is a T at runtime.
                new_key = self._register_class(cast(type[T], cls), library_identity)
                # Emit event for added class
                if new_key:
                    lc_event = LifeCycleEvent(
                        registry_key=new_key,
                        event_type=LifeCycleEventType.CLASS_ADDED,
                        affected_class=cls,
                        library_identity=library_identity,
                        module_name=module_name,
                    )
                    self._queue_lifecycle_event(lc_event)

        if file_event is not None:
            file_event.dependency_event = True
            self._notify_registry_subscribers(file_event)

    def _on_change(
        self, module_name: str, library_identity: LibraryIdentity, event: FileChangeEvent | None = None
    ):
        """Re-register the existing classes within the module.

        Returns the classes that need to be additionally registered / unregistered.

        Args:
            module_name (str): The module name that has changed.
            event (Optional[FileChangeEvent]): The file change event
                (used to track reloaded modules)

        Returns:
            [list,list]: [(List of classes to be registered),
                         (List of haywire class names to be unregistered)]
        """
        if module_name is None:
            return  # Skip processing if validation failed

        self.logger.info(
            f"Library '{library_identity.label}': Analyzing dependencies for "
            f"changed module '{module_name}'..."
        )

        # The watcher's batch shares one set between this registry's events. A
        # module in it was reloaded after its file was saved, and so was every
        # module depending on it; otherwise everything depending on it is
        # reloaded again, even what an earlier event of the batch reloaded.
        if event and module_name in event.reloaded_modules:
            self.logger.info(
                f"Library '{library_identity.label}': '{module_name}' was already reloaded "
                f"in this batch, with its dependents. Skipping."
            )
            return

        reload_plan = self._dependency_graph.get_reload_plan(module_name)

        self.logger.info(
            f"Library '{library_identity.label}': Reload plan: "
            f"{len(reload_plan.non_managed_modules)} helpers, "
            f"{len(reload_plan.managed_modules)} managed modules to reload."
        )

        # reset dependency errors for this reload
        self._dependency_module_lifecycle_events.clear()

        # Step 1: Reload non-managed helper modules first
        for helper_module in reload_plan.non_managed_modules:
            if helper_module in sys.modules:
                self._reload_unmanaged_module(helper_module, library_identity, event)

        # If any dependency module reloads failed, abort managed module reloads
        if len(self._dependency_module_lifecycle_events) > 0:
            raise Exception(
                f"Library '{library_identity.label}': "
                f"Dependency module reload errors detected. "
                f"Aborting managed module reload."
            )

        # Step 2: Reload managed modules using registry's special handling
        for managed_module in reload_plan.managed_modules:
            self.logger.info(
                f"Library '{library_identity.label}': Reloading managed module '{managed_module}'..."
            )
            self._reload_managed_module(managed_module, library_identity)
            # Track that we reloaded this module
            if event:
                event.reloaded_modules.add(managed_module)

    def _reload_unmanaged_module(
        self, module_name: str, library_identity: LibraryIdentity, event: FileChangeEvent | None = None
    ):
        """Reload a single unmanaged module without registry-specific handling.

        Catches ModuleNotFoundError to log dependency errors.
        Called by the _on_change method.
        """
        if self._is_demoted_component(module_name):
            # A bare importlib.reload here would rebuild the class object but
            # leave the registry pointing at the old one — a reload that logs
            # success and changes nothing the app can see. Re-register instead.
            self.logger.warning(
                f"Library '{library_identity.label}': module '{module_name}' owns registry keys but "
                f"was not tracked as managed — re-registering it instead of reloading it as a helper."
            )
            self._reload_managed_module(module_name, library_identity)
            self._dependency_graph.add_managed_module(
                module_name, self._get_tracking_scopes(library_identity)
            )
            if event:
                event.reloaded_modules.add(module_name)
            return

        try:
            self.logger.info(
                f"Library '{library_identity.label}': Reloading helper module '{module_name}'..."
            )
            importlib.reload(sys.modules[module_name])
            # Track that we reloaded this module
            if event:
                event.reloaded_modules.add(module_name)
        except Exception as e:
            if event is None:
                # No source event to associate the dependency error with;
                # the cascade-tracking dict is keyed by event context.
                report_failure(
                    e,
                    operation="Hot reload",
                    message=f"Failed reloading dependency module '{module_name}'",
                    module_name=module_name,
                    library_identity=library_identity,
                    refusals_fail=True,
                )
                self.logger.warning(
                    f"Library '{library_identity.label}': failed reloading dependency "
                    f"module '{module_name}' but no source event provided to track."
                )
                return
            managed_modules = self._dependency_graph._find_managed_dependents(module_name)
            for managed_module in managed_modules:
                error = (
                    HaywireException.create(
                        category=e.__class__.__name__,
                        operation="Registry Unmanaged Module Hot-Reload",
                        message=(
                            f"Failed reloading dependency module "
                            f"'{module_name}' required by managed module "
                            f"'{managed_module}'. {str(e)}"
                        ),
                    )
                    .enrich(
                        module_name=managed_module,
                        library_identity=library_identity,
                        suggestions=[
                            "Check that the dependency module exists and is correctly installed.",
                            "Ensure that the dependency module is accessible from the Python environment.",
                        ],
                    )
                    .log(self.logger)
                )
                reg_keys = self._module_to_registry_keys.get(managed_module, [])
                for key in reg_keys:
                    lc_event = LifeCycleEvent(
                        registry_key=key,
                        event_type=LifeCycleEventType.CLASS_RELOAD_FAILED,
                        affected_class=self.get(key),
                        library_identity=event.library_identity,
                        module_name=module_name,
                        error=error,
                    )
                    self._dependency_module_lifecycle_events[key] = lc_event

    def _reload_managed_module(self, module_name: str, library_identity: LibraryIdentity):
        """Reload a single managed module with registry-specific handling.

        Called by the _on_change method.
        """
        # Create snapshot before reload
        snapshot = self._create_rollback_snapshot(module_name)

        # if anything goes wrong, we can rollback to this snapshot
        try:
            # Get all classes in this module
            classes_to_add, module = self.module_scan_for_classes(
                module_name,
                library_identity=library_identity,
                class_filter=self._class_filter,
                force_reload=True,
            )
            class_names_to_remove = []
            # Simple container for old/new class pairs

            classes_to_reload: list[tuple[str, type[Any]]] = []

            # Get registered classes from this module that need to be updated
            class_reg_keys_to_update = self._module_to_registry_keys.get(module_name, [])
            if class_reg_keys_to_update:
                # Store old class info for re-registration
                # module class name -> haywire class registry_key
                mod_to_class_name_mapping: dict[str, str] = {}
                for mod_class_reg_key in class_reg_keys_to_update:
                    mod_to_class_name_mapping[self._regkey_to_class_name[mod_class_reg_key]] = (
                        mod_class_reg_key
                    )
                    # check if the registered old class name matches a class
                    # name in the new module
                    class_to_remove = next(
                        (
                            cls
                            for cls in classes_to_add
                            if cls.__name__ == self._regkey_to_class_name[mod_class_reg_key]
                        ),
                        None,
                    )
                    if class_to_remove:
                        # Remove the class from the list to avoid re-registering it
                        classes_to_add.remove(class_to_remove)

                # Re-register classes from reloaded module
                for mod_class_reg_key in mod_to_class_name_mapping:
                    if hasattr(module, mod_class_reg_key):
                        # to update a class, we need to unregister the old one
                        # and register the new one
                        new_class: type[Any] = getattr(module, mod_class_reg_key)
                        old_class_name = mod_to_class_name_mapping[mod_class_reg_key]
                        classes_to_reload.append((old_class_name, new_class))
                    else:
                        class_names_to_remove.append(mod_to_class_name_mapping[mod_class_reg_key])

            cls_names_to_remove = class_names_to_remove.copy()

            # If we have an exception during re-registration, but we got so far
            # we need to rollback AND re-register all classes from the snapshot
            if snapshot:
                snapshot["needs_reregistring"] = True

            if classes_to_reload:
                for old_cls_name, new_cls in classes_to_reload:
                    self._unregister_class(old_cls_name)
                    new_key = self._register_class(new_cls, library_identity)
                    logger.info(
                        f"Library '{library_identity.label}': "
                        f"...Re-loaded and re-registered "
                        f"{new_cls.class_identity.registry_key} from {module_name}"
                    )
                    # Notify customer callbacks about reloaded class
                    if new_key:
                        event = LifeCycleEvent(
                            registry_key=new_key,
                            event_type=LifeCycleEventType.CLASS_RELOADED,
                            affected_class=new_cls,
                            library_identity=library_identity,
                            module_name=module_name,
                        )
                        self._queue_lifecycle_event(event)
            if cls_names_to_remove:
                for cls_name in cls_names_to_remove:
                    removed_cls = self._unregister_class(cls_name)
                    # Notify customer callbacks about removed class
                    if removed_cls:
                        event = LifeCycleEvent(
                            registry_key=cls_name,
                            event_type=LifeCycleEventType.CLASS_REMOVED,
                            affected_class=None,
                            library_identity=library_identity,
                            module_name=module_name,
                        )
                        self._queue_lifecycle_event(event)
            if classes_to_add:
                for cls in classes_to_add:
                    # Same as above: filtered scan output is a T at runtime.
                    new_key = self._register_class(cast(type[T], cls), library_identity)
                    # Notify customer callbacks about added class
                    if new_key:
                        event = LifeCycleEvent(
                            registry_key=new_key,
                            event_type=LifeCycleEventType.CLASS_ADDED,
                            affected_class=cls,
                            library_identity=library_identity,
                            module_name=module_name,
                        )
                        self._queue_lifecycle_event(event)

        except Exception as e:
            logger.error(f"Library '{library_identity.label}': Reload failed for '{module_name}': {e}")
            if snapshot is not None:
                self._rollback_snapshot(module_name, snapshot, library_identity)
            raise

    def _is_demoted_component(self, module_name: str, file_path: str | None = None) -> bool:
        """True when a module this registry owns lost its managed status.

        ``_on_delete`` drops a module from the dependency graph, and only
        ``_on_creation`` puts it back. A spurious DELETE — an atomic write the
        watcher misread, or a delete that debounce ordered last — therefore
        latches the module as a "helper" forever: every later edit reloads it
        with a bare ``importlib.reload`` that never re-registers its classes,
        while the log still reports success.

        Two shapes of the same latch, so both signals count:

        * the module still owns registry keys (the delete never ran, but the
          module fell out of the managed set some other way), or
        * this registry's folder scan claimed the file and it is still on disk
          (``_on_delete`` already unregistered the classes, so no keys remain
          to point at — but a file that exists was never really deleted).

        A genuine helper satisfies neither: it owns no keys and lives outside
        the folders this registry claimed, so it keeps taking ``_on_change``.
        """
        if module_name in self._dependency_graph._managed_modules:
            return False
        if self._module_to_registry_keys.get(module_name):
            return True
        if file_path is None or not Path(file_path).exists():
            return False
        return any(file_path.startswith(folder) for folder in self._folder_to_library)

    def _on_delete(self, module_name: str, library_identity: LibraryIdentity):
        """Called when a module is deleted or unloaded.

        Args:
            module (str): The module name that has been deleted.
        """
        if module_name is None:
            return  # Skip processing if validation failed (shouldn't happen for DELETE events)

        class_reg_keys_to_delete = self._module_to_registry_keys.get(module_name, [])
        removed_classes = class_reg_keys_to_delete.copy()

        if removed_classes:
            for cls_name in removed_classes:
                removed_cls = self._unregister_class(cls_name)
                # Emit event for removed class
                if removed_cls:
                    event = LifeCycleEvent(
                        registry_key=cls_name,
                        event_type=LifeCycleEventType.CLASS_REMOVED,
                        affected_class=removed_cls,
                        library_identity=library_identity,
                        module_name=module_name,
                    )
                    self._queue_lifecycle_event(event)

        # Remove from dependency graph if no more managed classes
        if not self._module_to_registry_keys.get(module_name):
            self._dependency_graph.remove_managed_module(module_name)

    # ============================================================================
    # Snapshot Registry (Rollback Support)
    # ============================================================================

    def _create_rollback_snapshot(self, module_name: str) -> dict[str, Any] | None:
        """Create snapshot of module state for rollback"""
        if module_name not in sys.modules:
            return None

        module = sys.modules[module_name]
        snapshot: dict[str, Any] = {
            "module": module,
            "needs_reregistring": False,
            "registered_classes": {},
        }

        # Snapshot registered classes from this module
        for hw_name in self._module_to_registry_keys.get(module_name, []):
            snapshot["registered_classes"][hw_name] = {
                "class": self._classes.get(hw_name),
                "class_name": self._regkey_to_class_name.get(hw_name),
            }

        return snapshot

    def _rollback_snapshot(
        self, module_name: str, snapshot: dict[str, Any], library_identity: LibraryIdentity
    ):
        """Restore module from snapshot after failed reload"""
        if snapshot:
            # Restore module in sys.modules
            sys.modules[module_name] = snapshot["module"]

            if snapshot["needs_reregistring"]:
                # Re-register classes from snapshot
                for _hw_name, class_info in snapshot["registered_classes"].items():
                    self._unregister_class(class_info["class"].class_identity.registry_key)
                    self._register_class(class_info["class"], library_identity)

            self.logger.info(f"Library '{library_identity.label}': Rollback complete for '{module_name}'")

    # ============================================================================
    # Dependency Scope Management
    # ============================================================================

    def _get_tracking_scopes(self, library_identity: LibraryIdentity) -> list[str]:
        """Get all scope prefixes this module should track dependencies for.

        Returns scopes based on:
        1. Own library module name (always tracked)
        2. Declared siblings from LibraryIdentity.linked_libraries
        3. Core framework (always tracked, unless we ARE core)

        Args:
            library_identity: The library identity containing dependency information

        Returns:
            List of module prefixes to track (e.g., ['mylib.', 'otherlib.', 'core.'])
        """
        scopes = []

        # Always track own library
        scopes.append(library_identity.module_name + ".")

        # Add declared library dependencies
        if library_identity.linked_libraries:
            for dep_lib_id in library_identity.linked_libraries:
                # Dependencies are library IDs (e.g., 'haywire.widgets')
                # Convert to module prefix by adding dot
                scopes.append(dep_lib_id + ".")

        self.logger.debug(f"Library '{library_identity.label}': Tracking scopes: {scopes}")

        return scopes
