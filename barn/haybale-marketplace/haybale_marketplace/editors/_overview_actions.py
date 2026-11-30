"""Enable / disable / uninstall actions for LibraryOverviewEditor."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from nicegui import ui
from nicegui.element import Element

from haywire.api.workbench import LibraryCatalogChanged, hui
from haywire.core.library.info import LibraryInfo

if TYPE_CHECKING:
    from haybale_marketplace.library_manager import LibraryManager
    from haywire.api.workbench import SessionContext

logger = logging.getLogger(__name__)


def notify_library_changed(context: SessionContext) -> None:
    session = context.session
    if session is not None:
        session.publish(LibraryCatalogChanged())


def reload_installed(library_id: str, manager: LibraryManager) -> LibraryInfo | None:
    """Reload the installed library with the given ID from the manager."""
    try:
        libs = manager.list_installed()
        return next((lib for lib in libs if lib.identity.name == library_id), None)
    except Exception:
        return None


def find_installed_by_dist_name(dist_name: str, manager: LibraryManager) -> LibraryInfo | None:
    try:
        libs = manager.list_installed()
        return next((lib for lib in libs if lib.row.name == dist_name), None)
    except Exception:
        return None


def is_selected(context: SessionContext, dist_name: str) -> bool:
    """Whether the selected library (``context.active_library``) is the one named *dist_name*.

    A verb refreshes or clears the selection only then: a verb run from a
    Marketplace row must not move the Library Detail to another library.
    """
    active = getattr(context, "active_library", None)
    return active is not None and bool(dist_name) and active.row.name == dist_name


def _refresh_selection(library_id: str, manager: LibraryManager, context: SessionContext) -> None:
    """Re-read the selected library after a verb changed it, when it is *library_id*."""
    active = getattr(context, "active_library", None)
    if active is not None and active.installed and active.identity.name == library_id:
        context.active_library = reload_installed(library_id, manager)


def enable_library(library_id: str, manager: LibraryManager, context: SessionContext) -> None:
    manager.registry.enable_library(library_id)
    ui.notify(f"Enabled: {library_id}", type="positive")
    _refresh_selection(library_id, manager, context)
    notify_library_changed(context)


def disable_library(library_id: str, manager: LibraryManager, context: SessionContext) -> None:
    ok = manager.registry.disable_library(library_id)
    if ok:
        ui.notify(f"Disabled: {library_id}", type="warning")
    else:
        # The registry refuses FOLDER-mechanism libraries on its own (see
        # LibraryRegistry.disable_library) regardless of what the UI's own
        # block_reason gate decided — this branch is the defense-in-depth
        # backstop, not the primary gate (that's _origin.is_protected on the
        # Disable button itself).
        ui.notify(f"Cannot disable: {library_id}", type="negative")
    _refresh_selection(library_id, manager, context)
    notify_library_changed(context)


def confirm_uninstall(
    library_id: str,
    label: str,
    manager: LibraryManager,
    context: SessionContext,
) -> None:
    """Open the stepped uninstall flow.

    Replaces a single confirm modal whose warning ("any graph nodes using this
    library will show as errors") was asserted but never checked. The flow
    checks it — plus the pip reverse-dependencies ``uv uninstall`` does not
    resolve — and only then offers the destructive button.
    """
    from pathlib import Path

    from haybale_marketplace.editors._uninstall_flow import show_uninstall_flow
    from haybale_marketplace.editors._uninstall_flow.chrome import ManagerUninstallSource

    workspace_root = getattr(context.app, "workspace_root", None)

    # Mutable cell: on_done is wired before the flow object exists, and it
    # needs to know whether the uninstall actually happened.
    holder: dict[str, object] = {}

    def _after() -> None:
        # Only drop the selection when it is this library and it actually went
        # away — a flow abandoned at the impact step leaves the overview intact.
        flow = holder.get("flow")
        active = getattr(context, "active_library", None)
        if (
            flow is not None
            and getattr(flow, "succeeded", False)
            and active is not None
            and active.identity.name == library_id
        ):
            context.active_library = None
        notify_library_changed(context)

    holder["flow"] = show_uninstall_flow(
        ManagerUninstallSource(manager),
        library_id,
        label,
        workspace_root=Path(workspace_root) if workspace_root else None,
        on_done=_after,
    )


def create_log_in_card(container: Element, title: str) -> ui.log:
    with container:
        with hui.expansion_section(title, icon=hui.icon.terminal):
            log = ui.log(max_lines=50).classes("w-full h-32")
    return log
