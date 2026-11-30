"""Install / update / version-picker entry points for LibraryOverviewEditor.

Both install entry points now open the stepped flow in ``_install_flow/``.
The three modals they used to drive — ``install_safety_modal``,
``upgrade_impact_modal`` and ``library_operation_progress_modal`` — are no
longer called from here; their content became the flow's first, second and
third steps respectively. They remain in ``haywire.ui.modals`` as public API
rather than being deleted, since third-party libraries may use them.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from nicegui import background_tasks, ui

from haybale_marketplace.editors._overview_actions import (
    find_installed_by_dist_name,
    is_selected,
    notify_library_changed,
)
from haywire.api.workbench import hui
from haywire.core.library.haybale import Haybale

if TYPE_CHECKING:
    from haybale_marketplace.library_manager import LibraryManager
    from haywire.api.workbench import SessionContext

logger = logging.getLogger(__name__)


def install_with_safety_check(
    pkg: Haybale,
    manager: LibraryManager,
    context: SessionContext,
) -> None:
    """Open the Install / Update flow for *pkg*.

    Replaces the old modal chain (safety modal → upgrade-impact modal →
    progress modal, with an asyncio.Future hand-rolled to await the middle
    one's decision). The flow's first step carries the trust notice the safety
    modal used to show, and its resolve step carries the collateral-upgrade
    list, so the same three decisions happen in one place with the resolver
    run once instead of twice.
    """
    from haybale_marketplace.config import GLOBAL_MARKETPLACE_DIR
    from haybale_marketplace.editors._install_flow import ManagerInstallSource, show_install_flow
    from haybale_marketplace.states.marketplace_state import MarketplaceState
    from haywire.core.marketstall import resolve_block_target

    def _on_block() -> None:
        if context.app_data is None or MarketplaceState not in context.app_data:
            ui.notify("Marketplace state not available", type="warning")
            return
        state = context.app_data[MarketplaceState]
        target = resolve_block_target(GLOBAL_MARKETPLACE_DIR / "marketplace.toml", pkg.via)
        if target is None:
            ui.notify(
                f"Cannot block {pkg.name}: not from a subscription you can edit.",
                type="warning",
            )
            return
        try:
            state.block_source(pkg.name, source_url=target)
        except Exception as exc:
            logger.exception("Failed to record block")
            ui.notify(f"Failed to block: {exc}", type="negative")
            return
        ui.notify(f"Blocked {pkg.name} from {target}", type="positive")
        state.refresh()
        if is_selected(context, pkg.name):
            context.active_library = None
        notify_library_changed(context)

    def _after() -> None:
        flow = holder.get("flow")
        # The selection moves to the installed copy only when it is this library.
        if flow is not None and getattr(flow, "succeeded", False) and is_selected(context, pkg.name):
            installed = find_installed_by_dist_name(pkg.name, manager)
            if installed:
                context.active_library = installed
        notify_library_changed(context)

    holder: dict[str, object] = {}
    holder["flow"] = show_install_flow(
        ManagerInstallSource(manager),
        pkg.install_spec,
        pkg.name,
        package=pkg,
        on_done=_after,
        on_block=_on_block,
    )


def install_package(
    install_spec: str,
    name: str,
    manager: LibraryManager,
    context: SessionContext,
    source_pkg: Haybale | None = None,
) -> None:
    """Open the Install / Update flow for *install_spec*.

    The Update button's entry point, and the version picker's. Was a coroutine
    that drove three modals in sequence; the flow owns that sequence now, so
    this is synchronous and the call sites no longer await anything.

    ``source_pkg`` still enables write-back to the project's pyproject.toml so
    the install is reproducible via ``uv sync`` — it is handed to install()
    unchanged.
    """
    from haybale_marketplace.editors._install_flow import ManagerInstallSource, show_install_flow

    def _after() -> None:
        flow = holder.get("flow")
        if flow is not None and getattr(flow, "succeeded", False) and is_selected(context, name):
            installed = find_installed_by_dist_name(name, manager)
            if installed:
                context.active_library = installed
        notify_library_changed(context)

    holder: dict[str, object] = {}
    holder["flow"] = show_install_flow(
        ManagerInstallSource(manager),
        install_spec,
        name,
        package=source_pkg,
        on_done=_after,
    )


def update_library(catalog_row: Haybale, manager: LibraryManager, context: SessionContext) -> None:
    """Open the Install / Update flow for the version *catalog_row* advertises.

    The spec is pinned to that version by ``build_versioned_spec``, since the
    row's ``install_spec`` alone may float to whatever its source serves.
    """
    install_package(
        manager.build_versioned_spec(catalog_row, catalog_row.version),
        catalog_row.name,
        manager,
        context,
        catalog_row,
    )


def _installed_version(pkg: Haybale, manager: LibraryManager) -> str:
    """Installed version of *pkg*, or "" when it is not installed."""
    if not pkg.name:
        return ""
    try:
        return manager.get_installed_version(pkg.name) or ""
    except Exception:  # a missing version is not an error here
        return ""


def open_version_picker(pkg: Haybale, manager: LibraryManager, context: SessionContext) -> None:
    """Dialog to fetch and select a specific version for installation.

    Picking an older release than the installed one is legitimate, so the
    dialog reports what is installed rather than blocking the choice — and the
    install flow it hands off to says "Downgrade" instead of "Update".
    """
    with ui.dialog() as dialog, hui.dialog_card("min-w-80"):
        hui.heading(f"Install specific version — {pkg.name}")
        version_select = (
            ui.select(
                options=["Loading…"],
                value="Loading…",
                label="Version",
            )
            .classes("w-full")
            .props("dense")
        )
        status = hui.hint("Fetching versions…")

        async def load_versions():
            versions = await manager.fetch_versions(pkg)
            if versions:
                version_select.options = versions
                version_select.value = versions[0]
                installed = _installed_version(pkg, manager)
                status.text = f"{len(versions)} versions available"
                if installed:
                    status.text += f" · installed v{installed}"
            else:
                version_select.options = ["(unavailable)"]
                version_select.value = "(unavailable)"
                status.text = "Could not fetch version list"

        async def install_selected(e):
            selected = version_select.value
            if not selected or selected in ("Loading…", "(unavailable)"):
                return
            dialog.close()
            spec = manager.build_versioned_spec(pkg, selected)
            from dataclasses import replace

            # `version` moves with `install_spec`: the flow reads it to work out
            # whether this is an update or a downgrade, and leaving the catalog's
            # version on a pinned spec would have it describe the wrong release.
            versioned_pkg = replace(pkg, install_spec=spec, version=selected)
            install_with_safety_check(versioned_pkg, manager, context)

        with hui.action_row().classes("mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Install", on_click=install_selected).props("color=positive")

    dialog.open()
    background_tasks.create(load_versions(), name=f"version-picker-{pkg.name}")
