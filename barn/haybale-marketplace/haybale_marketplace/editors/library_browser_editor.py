"""LibraryBrowser — searchable library list editor for the left area.

Displays installed and marketplace libraries in a compact scrollable list.
Selecting a library sets ``context.active_library`` and reveals Library Detail.
The rows, and the curated-marketplace callout above the filter row, re-render on
``LibraryCatalogChanged`` only.
"""

from __future__ import annotations

import logging
from collections.abc import Coroutine
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from nicegui import ui

from haybale_marketplace.config import CURATED_FEED_BASE, CURATED_STABLE_URL
from haybale_marketplace.editors._add_source_flow import (
    build_target,
    probe_initial_input,
    show_add_source_flow,
)
from haybale_marketplace.editors._overview_actions import (
    confirm_uninstall,
    disable_library,
    enable_library,
    notify_library_changed,
)
from haybale_marketplace.editors._overview_install_flow import install_with_safety_check, update_library
from haybale_marketplace.library_actions import (
    DISABLE,
    ENABLE,
    INSTALL,
    UNINSTALL,
    UPDATE,
    Verb,
    library_verbs,
)
from haybale_marketplace.library_origin import LibraryOrigin, compute_library_origin
from haybale_marketplace.states.marketplace_state import MarketplaceState
from haywire.api.workbench import (
    BaseEditor,
    LibraryCatalogChanged,
    Reveal,
    RevealSource,
    SessionContext,
    SlotName,
    editor,
    hui,
    react_on,
)
from haywire.core.library.haybale import Haybale
from haywire.core.library.info import LibraryInfo

if TYPE_CHECKING:
    from nicegui.element import Element

    from haywire.core.marketstall import MarketplaceFile

logger = logging.getLogger(__name__)

#: The curated marketplace's landing page, which lists its channels.
CURATED_LANDING_URL = f"{CURATED_FEED_BASE}/"

#: The verbs each group's rows offer as buttons, in order; a blocked verb is hidden.
#: REQUIRED rows offer none: the Library Detail explains why they are protected.
_ROW_VERBS: dict[str, tuple[str, ...]] = {
    "REQUIRED": (),
    "ENABLED": (DISABLE, UNINSTALL),
    "DISABLED": (ENABLE, UNINSTALL),
    "AVAILABLE": (INSTALL,),
}

#: Icon and tooltip of each row verb's button.
_ROW_VERB_BUTTONS: dict[str, tuple[str, str]] = {
    DISABLE: (hui.icon.pause, "Disable"),
    ENABLE: (hui.icon.resume, "Enable"),
    UNINSTALL: (hui.icon.delete, "Uninstall…"),
    INSTALL: (hui.icon.download, "Install…"),
}


def derive_provenance_label(haybale, mf) -> str | None:
    """Return a short provenance label for a haybale.

    Shows direct subscriptions as 'from {host}' and transitive aggregator routing
    as 'via {host}'. Inline haybales (no `via`) return None.

    `mf` is the parsed MarketplaceFile (global). `haybale.via` is the URL that
    supplied this haybale during the most recent refresh.
    """
    via = getattr(haybale, "via", "") or ""
    if not via:
        return None

    if via.startswith("file://"):
        # Pasted TOML block — don't surface the user's filesystem path.
        return "from pasted"

    hostname = (urlsplit(via).hostname or via).lower()

    # Is this URL one of the user's direct [[stalls]] subscriptions?
    stall_urls = {sub.url for sub in getattr(mf, "stalls", [])}
    if via in stall_urls:
        return f"from {hostname}"

    # Otherwise it arrived via a [[markets]] aggregator.
    return f"via {hostname}"


@editor(
    label="Marketplace",
    icon=hui.icon.library,
    default_slot=SlotName.ACTION,
    description="Searchable list of installed and available libraries.",
    order=30,
)
class LibraryBrowserEditor(BaseEditor):
    """Shows a searchable list of required, enabled, disabled and available libraries.

    On selection, sets ``context.active_library`` (which emits on the bus) and
    reveals :class:`LibraryOverviewEditor`. The manager comes from
    ``LibraryManagerState``.
    """

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self._container = None
        self._list_container = None
        # Holds the curated-marketplace callout, empty while subscribed.
        self._callout_container: Element | None = None
        # Slot holding the search field — rebuilt when _filter_search toggles.
        self._search_container: Element | None = None
        self._search_query: str = ""
        self._filter_required: bool = True
        self._filter_enabled: bool = True
        self._filter_disabled: bool = True
        self._filter_available: bool = True
        # Search field hidden until the user enables the search toggle.
        self._filter_search: bool = False

    @react_on(LibraryCatalogChanged)
    def _refresh_on_library_change(self, context: SessionContext, event) -> None:
        """Re-render the rows inside the existing scroll area, so the list keeps its scroll position.

        A whole redraw would build a new scroll area, which starts at the top:
        every row action publishes this signal. Not on
        ``SessionContext.active_library``: the list shows no selection.
        """
        if self._list_container is None or self._list_container.is_deleted:
            return
        self._render_curated_callout(context)
        self._render_list(context)

    def draw(self, context: SessionContext, container: Element) -> None:
        self._container = container
        with container:
            self._build_ui(context)

    def _build_ui(self, context: SessionContext) -> None:
        with ui.column().classes("w-full h-full gap-0"):
            # Header: editor icon + title + inline actions. Three actions is few
            # enough to show directly; a burger for three items costs a click to
            # reveal what fits in the bar anyway.
            with hui.slot_header("Marketplace", icon=hui.icon.library):
                hui.icon_action(
                    hui.icon.refresh,
                    tooltip="Refresh libraries",
                    on_click=lambda c=context: self._on_refresh_click(c),
                )
                hui.icon_action(
                    hui.icon.add,
                    tooltip="Add source…",
                    on_click=lambda c=context: self._on_add_source_click(c),
                )
                if context.can_admin():  # it opens the Code Editor, which needs admin (security.md §9)
                    hui.icon_action(
                        hui.icon.edit_document,
                        tooltip="Edit marketplace file…",
                        on_click=lambda c=context: self._on_edit_file_click(c),
                    )

            self._callout_container = ui.column().classes("w-full gap-0 flex-shrink-0")
            self._render_curated_callout(context)

            # Filter row: "Show:" toggles + search toggle, with the slot bar's separator.
            with (
                ui.column()
                .classes("w-full px-2 py-1.5 gap-1 flex-shrink-0")
                .style("border-bottom: 1px solid var(--hw-border);")
            ):
                with ui.row().classes("items-center gap-0.5 w-full"):
                    hui.hint("Show:").classes("mr-1")
                    self._make_toggle("required", "purple", "lock", "Required (cannot be disabled)", context)
                    self._make_toggle("enabled", "green", "check_circle", "Enabled", context)
                    self._make_toggle("disabled", "orange", "pause_circle", "Disabled", context)
                    self._make_toggle(
                        "available", "blue", "cloud_download", "Available in marketplace", context
                    )
                    self._make_search_toggle(context)

                # Search field — rendered only when the search toggle is on.
                self._search_container = ui.column().classes("w-full gap-0")
                self._render_search_field(context)

            # Scrollable list
            with ui.scroll_area().classes("flex-1 w-full"):
                self._list_container = ui.column().classes("w-full gap-0 p-0")
                self._render_list(context)

    def _render_curated_callout(self, context: SessionContext) -> None:
        """Point at the curated marketplace while the global file subscribes to none of its channels.

        No dismiss: subscribing is what makes it go, through the
        ``LibraryCatalogChanged`` the Add Source flow ends with. Nothing is
        shown for a malformed global file, whose subscriptions cannot be read,
        or without ``MarketplaceState``.
        """
        if self._callout_container is None or self._callout_container.is_deleted:
            return
        self._callout_container.clear()
        state = context.app_data.get(MarketplaceState) if context.app_data is not None else None
        if state is None or state.is_subscribed_to(CURATED_FEED_BASE) or state.global_marketplace_error:
            return
        with (
            self._callout_container,
            ui.row()
            .classes("w-full px-2 py-2 gap-2 items-start no-wrap")
            .style(
                "background: var(--hw-bg-surface); border-left: 2px solid var(--hw-info);"
                " border-bottom: 1px solid var(--hw-border);"
            ),
        ):
            ui.icon(hui.icon.library, size="16px").classes("flex-shrink-0 mt-px").style(
                "color: var(--hw-info);"
            )
            with ui.column().classes("gap-0.5 min-w-0 flex-1"):
                hui.subject("Curated marketplace")
                hui.hint("Libraries from going-haywire, proven to install and load together.")
                with ui.row().classes("items-center gap-3 mt-1"):
                    hui.confirm_button(
                        "Subscribe",
                        on_click=lambda c=context: self._on_subscribe_curated_click(c),
                    ).props('no-caps padding="0"').classes("text-xs").tooltip(
                        "Subscribe to the stable channel"
                    )
                    ui.link("About the channels ↗", CURATED_LANDING_URL, new_tab=True).classes(
                        "text-xs hw-text-muted no-underline hover:underline"
                    )

    def _on_subscribe_curated_click(self, context: SessionContext) -> Coroutine[Any, Any, None] | None:
        """Open Add Source pre-filled with the curated stable channel and probe it at once.

        Returns the probe's coroutine for NiceGUI to await in this handler's
        slot; scheduling it here would lose the slot
        (``.insights/project_stepper_flows.md``).
        """
        target = build_target(context)
        if target is None:
            ui.notify("Marketplace state not available", type="warning")
            return None
        flow = show_add_source_flow(
            target,
            initial_input=CURATED_STABLE_URL,
            on_done=lambda: self._after_refresh_flow(context),
        )
        return probe_initial_input(flow)

    def _render_search_field(self, context: SessionContext) -> None:
        """(Re)build the search field slot based on _filter_search."""
        if self._search_container is None:
            return
        self._search_container.clear()
        if not self._filter_search:
            return
        with self._search_container:
            search = hui.input_field(
                placeholder="Search libraries…",
                value=self._search_query,
                clearable=True,
                autofocus=True,
            )
            search.on(
                "update:model-value",
                lambda e: self._on_search(e.args, context),
            )
            search.on("clear", lambda e: self._on_search("", context))

    def _make_toggle(self, attr: str, color: str, icon: str, tooltip: str, context: SessionContext):
        active = getattr(self, f"_filter_{attr}")
        with ui.button().props("flat round dense size=xs").tooltip(tooltip) as btn:
            icon_el = ui.icon(icon).classes("hw-use-props-color")
            icon_el.props(f"color={color if active else 'grey'}")
        btn.on("click", lambda a=attr, ie=icon_el, c=color, ctx=context: self._toggle(a, ie, c, ctx))

    def _toggle(self, attr: str, icon_el, color: str, context: SessionContext):
        current = getattr(self, f"_filter_{attr}")
        setattr(self, f"_filter_{attr}", not current)
        icon_el.props(f"color={color if not current else 'grey'}")
        self._render_list(context)

    def _make_search_toggle(self, context: SessionContext):
        """Toggle that shows/hides the search field (rather than filtering the list)."""
        active = self._filter_search
        with ui.button().props("flat round dense size=xs").tooltip("Search libraries") as btn:
            icon_el = ui.icon("search").classes("hw-use-props-color")
            icon_el.props(f"color={'blue' if active else 'grey'}")
        btn.on("click", lambda ie=icon_el, ctx=context: self._toggle_search(ie, ctx))

    def _toggle_search(self, icon_el, context: SessionContext):
        self._filter_search = not self._filter_search
        icon_el.props(f"color={'blue' if self._filter_search else 'grey'}")
        if not self._filter_search:
            # Hiding the search clears the query so a hidden filter never
            # silently narrows the list.
            self._search_query = ""
            self._render_list(context)
        self._render_search_field(context)

    def _on_search(self, args, context: SessionContext):
        if isinstance(args, (list, tuple)):
            value = args[0] if args else ""
        else:
            value = args
        self._search_query = value or ""
        self._render_list(context)

    def _on_refresh_click(self, context: SessionContext) -> None:
        """Open the Refresh Libraries flow.

        Stepped rather than one-shot: fetching is a network round-trip per
        source and the write overwrites the project's cached library list, so
        the user gets to see the per-source outcome and the resulting deltas
        before anything is written.
        """
        from haybale_marketplace.editors._refresh_flow import show_refresh_flow

        if context.app_data is None or MarketplaceState not in context.app_data:
            ui.notify("Marketplace state not available", type="warning")
            return

        show_refresh_flow(
            context.app_data[MarketplaceState],
            on_done=lambda: self._after_refresh_flow(context),
            on_edit_global=(lambda: self._on_edit_file_click(context)) if context.can_admin() else None,
        )

    def _after_refresh_flow(self, context: SessionContext) -> None:
        """Announce the catalogue change once the flow closes.

        An applied refresh rewrote the cache, which every library view shows:
        the signal redraws this list, an open Library Detail, and peer sessions.
        """
        notify_library_changed(context)

    def _on_add_source_click(self, context: SessionContext) -> None:
        """Open the Add Source flow.

        Stepped rather than a dialog: the flow probes the source and settles
        any name collisions *before* writing the subscription, where the old
        dialog wrote first and asked afterwards. It also owns the refresh, so
        there is no silent post-add refresh to run here — only a re-render
        once the popup closes.
        """
        target = build_target(context)
        if target is None:
            ui.notify("Marketplace state not available", type="warning")
            return

        show_add_source_flow(target, on_done=lambda: self._after_refresh_flow(context))

    # Publishing lives in haybale-share's ShareEditor, not here. This editor
    # CONSUMES feeds; producing one is a different concern from the
    # per-library view this browser presents.

    def _on_edit_file_click(self, context: SessionContext) -> None:
        """Open the global marketplace.toml in haybale-studio's CodeEditor.

        Publishes ``RevealSource`` and names no editor: whichever editor claims
        the signal points its own session state at the path and opens it. That
        also keeps this out of ``haybale-studio``'s internals — the marketplace
        needs a file opened, not that particular editor class.

        Works even when the marketplace.toml is malformed — its whole purpose
        here is to let the user repair such files. Click Refresh after saving to
        re-apply.
        """
        from haybale_marketplace.config import GLOBAL_MARKETPLACE_DIR

        mp = GLOBAL_MARKETPLACE_DIR / "marketplace.toml"

        session = context.session
        if session is None:
            ui.notify("No active session — cannot open marketplace.toml", type="negative")
            return

        session.publish(RevealSource(binding_id=str(mp), label=mp.name))
        ui.notify("Save your changes, then click Refresh to apply.", type="info")

    def _get_unavailable_urls(self, context: SessionContext) -> list[str]:
        """Return unavailable_urls from the last RefreshReport, or [] if no refresh has run."""
        if context.app_data is None or MarketplaceState not in context.app_data:
            return []
        state = context.app_data[MarketplaceState]
        if state.last_report is None:
            return []
        return list(state.last_report.unavailable_urls)

    def _show_unavailable_dialog(self, urls: list[str]) -> None:
        """Modal listing the unavailable source URLs with a fallback-cache hint."""
        with ui.dialog() as dialog, hui.dialog_card():
            with ui.column().classes("p-4 gap-2"):
                hui.heading("Sources unavailable")
                hui.hint(
                    "These sources couldn't be fetched. Cached responses (if any) were used as fallback."
                )
                for url in urls:
                    ui.label(url).classes("text-xs hw-text-default font-mono")
                with ui.row().classes("w-full justify-end mt-2"):
                    ui.button("Close", on_click=dialog.close).props("flat")
        dialog.open()

    def _render_list(self, context: SessionContext) -> None:
        if self._list_container is None:
            return
        self._list_container.clear()

        # Surface partial-failure (some sources unavailable).
        # No --hw-warning-bg token exists; use the warning token for the border
        # accent and rely on hw-text-warning for the foreground.
        unavailable = self._get_unavailable_urls(context)
        if unavailable:
            with self._list_container:
                with (
                    ui.row()
                    .classes("p-2 gap-2 items-center w-full")
                    .style("border-left: 4px solid var(--hw-warning);")
                ):
                    ui.icon("warning", size="18px").classes("hw-text-warning flex-shrink-0")
                    n = len(unavailable)
                    ui.label(f"{n} source{'s' if n != 1 else ''} unavailable").classes(
                        "text-xs hw-text-warning font-medium"
                    )
                    with (
                        ui.button()
                        .props("flat dense size=xs")
                        .classes("ml-auto")
                        .tooltip("Show unavailable sources") as detail_btn
                    ):
                        ui.icon("info").classes("hw-text-warning")
                    detail_btn.on(
                        "click",
                        lambda urls=list(unavailable): self._show_unavailable_dialog(urls),
                    )

        from haybale_marketplace.states.library_manager_state import LibraryManagerState

        manager_state = context.app_data.get(LibraryManagerState)
        manager = manager_state.manager if manager_state is not None else None
        if manager is None:
            with self._list_container:
                hui.hint("Library manager not available").classes("p-2")
            return

        try:
            libraries = manager.list_installed()
        except Exception as e:
            logger.warning(f"LibraryBrowser: failed to list libraries: {e}")
            with self._list_container:
                ui.label("Error loading libraries").classes("text-xs hw-text-danger p-2")
            return

        q = self._search_query.lower().strip()

        # Needed by is_required() below (compute_library_origin) as well as
        # the available/updates_available block further down.
        workspace_root = getattr(context.app, "workspace_root", None)
        marketplace_path = Path(workspace_root) / ".haywire" / "marketplace.toml" if workspace_root else None

        def _label(info: LibraryInfo) -> str:
            return info.row.label or info.row.name

        def _enabled(info: LibraryInfo) -> bool:
            return info.enabled

        def matches(info: LibraryInfo) -> bool:
            if not q:
                return True
            row = info.row
            return (
                q in (row.label or row.name).lower()
                or bool(row.description and q in row.description.lower())
                or any(q in t.lower() for t in row.tags)
            )

        # The project catalogue, parsed once per render: is_required() looks
        # rows up by distribution name, and the Available / update block below
        # walks its [[caches]] and [[heaps]].
        pm = None
        if marketplace_path:
            try:
                from haywire.core.marketstall import parse_project_marketplace

                pm = parse_project_marketplace(marketplace_path)
            except Exception as e:
                # Optional: without the catalogue the rows show no catalogue details.
                logger.warning(f"LibraryBrowser: failed to load marketplace: {e}")
        _catalog_by_dist_name: dict[str, Haybale] = {
            entry.name: entry for entry in (pm.caches if pm else []) if entry.name
        }

        def _catalog_entry_for(info: LibraryInfo):
            return _catalog_by_dist_name.get(info.row.name)

        # Computed once per installed library: is_required() and the row verbs both read it.
        origins: dict[int, LibraryOrigin] = {
            id(lib): compute_library_origin(
                lib,
                str(marketplace_path) if marketplace_path else None,
                catalog_entry=_catalog_entry_for(lib),
            )
            for lib in libraries
            if lib.installed
        }

        def is_required(lib: LibraryInfo) -> bool:
            # Required if origin.is_protected (framework-owned or this
            # workspace's own project-local library) OR some other installed
            # library declares this one in its haybale.toml's
            # linked_libraries. These are independent reasons for the same
            # badge — see LibraryOrigin.is_protected's docstring and the
            # glossary entry "required" vs "dependent".
            if not lib.installed:
                return False
            if origins[id(lib)].is_protected:
                return True
            return bool(manager.get_installed_dependents(lib.identity.name))

        # Always compute the exclusion set so required libs never bleed into ENABLED,
        # even when the required filter toggle is off.
        _all_required = [lib for lib in libraries if _enabled(lib) and is_required(lib)]
        required_set = {id(lib) for lib in _all_required}
        required = [lib for lib in _all_required if matches(lib)] if self._filter_required else []
        enabled = (
            [lib for lib in libraries if id(lib) not in required_set and _enabled(lib) and matches(lib)]
            if self._filter_enabled
            else []
        )
        disabled = (
            [lib for lib in libraries if not _enabled(lib) and matches(lib)] if self._filter_disabled else []
        )
        required.sort(key=_label)
        enabled.sort(key=_label)
        disabled.sort(key=_label)

        # Read once per render for the rows' provenance labels.
        global_mf = self._global_marketplace(context)

        # installed_names is needed both for available-package filtering and for
        # _library_item to decide whether a stale entry is user-removable.
        installed_names = {lib.row.name for lib in libraries if lib.row.name}

        # From the catalogue parsed above: `available` (packages not yet
        # installed) and `updates_available` (dist names with newer cached versions).
        available: list[LibraryInfo] = []
        updates_available: set[str] = set()
        #: dist name -> the older version the catalog offers, for the tooltip.
        downgrades_available: dict[str, str] = {}
        if pm is not None:
            try:
                from packaging.version import Version

                # Compare caches vs installed versions, both directions. The
                # backwards case is not "no update" — it means the catalog and
                # the install disagree, which a source preference can cause
                # without touching the venv. Saying nothing would leave the
                # user running a version the catalog no longer offers.
                for entry in pm.caches:
                    if not entry.version or not entry.name:
                        continue
                    lib = next((x for x in libraries if x.row.name == entry.name), None)
                    if lib and lib.row.version:
                        try:
                            if Version(entry.version) > Version(lib.row.version):
                                updates_available.add(entry.name)
                            elif Version(entry.version) < Version(lib.row.version):
                                downgrades_available[entry.name] = entry.version
                        except Exception:
                            # An unparseable version only leaves this row without an update badge.
                            logger.debug("comparing versions of %s failed", entry.name, exc_info=True)

                # Available (not yet installed) — both [[caches]] and [[heaps]].
                if self._filter_available:
                    candidates: list[Haybale] = list(pm.caches)
                    # Surface heaps not already loaded as installed libraries.
                    for raw in pm.all_heaps:
                        name = raw.get("name")
                        if not isinstance(name, str):
                            continue
                        candidates.append(
                            Haybale(
                                name=name,
                                version="0.0.0",
                                label=raw.get("label", ""),
                                description=raw.get("description", ""),
                                source="local",
                                install_spec=str(raw.get("path", "")),
                                linked_libraries=list(raw.get("linked_libraries", [])),
                            )
                        )
                    # Wrapped as not-installed LibraryInfos so every list below
                    # holds one type and the item renderer needs no probing.
                    available = [
                        info
                        for info in (manager.entry_for_haybale(e) for e in candidates)
                        if info.row.name not in installed_names and matches(info)
                    ]
                    available.sort(key=_label)
            except Exception as e:
                logger.warning(f"LibraryBrowser: failed to load marketplace: {e}")

        def row_verbs(lib: LibraryInfo, group: str) -> dict[str, Verb]:
            """The verbs *lib*'s row offers: its group's allowed ones, plus Update wherever allowed."""
            try:
                verbs = library_verbs(lib, manager, origins.get(id(lib)), _catalog_entry_for(lib))
            except Exception:
                # A row without buttons still selects; the Library Detail shows the verbs.
                logger.warning(
                    "LibraryBrowser: computing the verbs of %s failed", lib.row.name, exc_info=True
                )
                return {}
            shown = {name: verb for name, verb in verbs.items() if verb.allowed}
            return {name: shown[name] for name in (*_ROW_VERBS[group], UPDATE) if name in shown}

        with self._list_container:
            if required:
                hui.section_label("REQUIRED")
                for lib in required:
                    self._library_item(
                        lib,
                        "purple",
                        context,
                        installed_names,
                        global_mf,
                        catalog_row=_catalog_entry_for(lib),
                        verbs=row_verbs(lib, "REQUIRED"),
                        has_update=lib.row.name in updates_available,
                        downgrade_to=downgrades_available.get(lib.row.name),
                    )

            if enabled:
                hui.section_label("ENABLED")
                for lib in enabled:
                    self._library_item(
                        lib,
                        "green",
                        context,
                        installed_names,
                        global_mf,
                        catalog_row=_catalog_entry_for(lib),
                        verbs=row_verbs(lib, "ENABLED"),
                        has_update=lib.row.name in updates_available,
                        downgrade_to=downgrades_available.get(lib.row.name),
                    )

            if disabled:
                hui.section_label("DISABLED")
                for lib in disabled:
                    self._library_item(
                        lib,
                        "orange",
                        context,
                        installed_names,
                        global_mf,
                        catalog_row=_catalog_entry_for(lib),
                        verbs=row_verbs(lib, "DISABLED"),
                        has_update=lib.row.name in updates_available,
                        downgrade_to=downgrades_available.get(lib.row.name),
                    )

            if available:
                hui.section_label("AVAILABLE")
                for info in available:
                    self._library_item(
                        info, "gray", context, installed_names, global_mf, verbs=row_verbs(info, "AVAILABLE")
                    )

            if not required and not enabled and not disabled and not available:
                hui.empty_state("No libraries found", icon=hui.icon.empty_no_results)

    def _library_item(
        self,
        lib: LibraryInfo,
        dot_color: str,
        context: SessionContext,
        installed_names: set[str],
        global_mf: MarketplaceFile | None,
        catalog_row: Haybale | None = None,
        verbs: dict[str, Verb] | None = None,
        has_update: bool = False,
        downgrade_to: str | None = None,
    ):
        # ``haybale_row`` rather than ``row``: the list-item element below already
        # owns that name in this scope.
        haybale_row = lib.row
        label = haybale_row.label or haybale_row.name or "?"
        version = haybale_row.version

        is_stale = haybale_row.stale
        sublabel = f"v{version}" if version else None
        if is_stale:
            sublabel = f"{sublabel} (stale)" if sublabel else "(stale)"

        # Provenance label — only for cache entries with a `via` URL.
        provenance = derive_provenance_label(haybale_row, global_mf) if global_mf is not None else None
        if provenance:
            sublabel = f"{provenance} — {sublabel}" if sublabel else provenance

        row = hui.list_item(
            label,
            sublabel=sublabel,
            dot_color=dot_color,
            on_click=lambda entry=lib, ctx=context: self._select_library(entry, ctx),
        )
        deprecated = haybale_row.deprecated
        if deprecated is not None:
            with row:
                ui.icon("report_off", size="14px").classes(
                    "hw-use-props-color hw-text-danger ml-auto flex-shrink-0"
                ).tooltip(
                    f"Deprecated since v{deprecated.since}"
                    + (f" — {deprecated.reason}" if deprecated.reason else "")
                )
        verbs = verbs or {}
        if has_update and UPDATE in verbs and catalog_row is not None:
            # The update arrow is the Update button.
            with row:
                hui.icon_action(
                    hui.icon.update,
                    tooltip="Update…",
                    on_click=lambda pkg=catalog_row, ctx=context: self._run_update(pkg, ctx),
                    stop=True,
                ).classes("hw-text-warning ml-auto flex-shrink-0")
        elif has_update:
            with row:
                ui.icon(hui.icon.update, size="14px").classes(
                    "hw-use-props-color hw-text-warning ml-auto flex-shrink-0"
                ).tooltip("Update available")
        elif downgrade_to:
            # Mutually exclusive with has_update by construction (one comparison,
            # two branches), so the elif is belt-and-braces rather than a choice.
            with row:
                ui.icon("arrow_downward", size="14px").classes(
                    "hw-use-props-color hw-text-warning ml-auto flex-shrink-0"
                ).tooltip(
                    f"Installed v{version} is newer than the v{downgrade_to} this "
                    "source offers — installing would downgrade it"
                )
        if is_stale:
            last_seen = haybale_row.last_seen or "unknown"
            entry_name = haybale_row.name
            is_uninstalled = bool(entry_name) and entry_name not in installed_names
            with row:
                stale_dot = ui.element("div").classes("w-2 h-2 rounded-full bg-red-500 flex-shrink-0")
                stale_dot.tooltip(f"Stale — last seen {last_seen}")
                if is_uninstalled:
                    hui.icon_action(
                        hui.icon.delete,
                        tooltip="Remove from cache",
                        on_click=lambda name=entry_name, ctx=context: self._on_remove_stale_click(name, ctx),
                        stop=True,
                    ).classes("ml-auto")
        row_buttons = [name for name in verbs if name != UPDATE]
        if row_buttons:
            with row, ui.row().classes("gap-0 flex-shrink-0 items-center"):
                for name in row_buttons:
                    icon, tooltip = _ROW_VERB_BUTTONS[name]
                    hui.icon_action(
                        icon,
                        tooltip=tooltip,
                        on_click=lambda verb=name, entry=lib, ctx=context: self._run_verb(verb, entry, ctx),
                        stop=True,
                    )

    def _global_marketplace(self, context: SessionContext) -> MarketplaceFile | None:
        """The user's global marketplace file, which row provenance labels read.

        None when the state is missing or the file is malformed; the rows then
        show no provenance.
        """
        if context.app_data is None or MarketplaceState not in context.app_data:
            return None
        return context.app_data[MarketplaceState].get_global()

    def _on_remove_stale_click(self, name: str, context: SessionContext) -> None:
        """Drop a stale [[caches]] entry from the project marketplace, then re-render."""
        if context.app_data is None or MarketplaceState not in context.app_data:
            ui.notify("Marketplace state not available", type="warning")
            return

        state = context.app_data[MarketplaceState]
        try:
            removed = state.remove_stale_haybale(name)
        except Exception as exc:
            logger.warning(f"LibraryBrowser: remove_stale_haybale({name!r}) failed: {exc}")
            ui.notify(f"Failed to remove {name}: {exc}", type="negative")
            return

        if removed:
            ui.notify(f"Removed {name} from cache", type="positive")
        else:
            ui.notify(f"{name} was already gone from cache", type="info")
        notify_library_changed(context)

    def _manager(self, context: SessionContext):
        from haybale_marketplace.states.library_manager_state import LibraryManagerState

        manager_state = context.app_data.get(LibraryManagerState) if context.app_data else None
        return manager_state.manager if manager_state is not None else None

    def _run_verb(self, verb: str, lib: LibraryInfo, context: SessionContext) -> None:
        """Run a row button's verb on *lib*, the same call the Library Detail makes."""
        manager = self._manager(context)
        if manager is None:
            ui.notify("Library manager not available", type="warning")
            return
        if verb == ENABLE:
            enable_library(lib.identity.name, manager, context)
        elif verb == DISABLE:
            disable_library(lib.identity.name, manager, context)
        elif verb == UNINSTALL:
            confirm_uninstall(lib.identity.name, lib.identity.label, manager, context)
        elif verb == INSTALL:
            install_with_safety_check(lib.row, manager, context)

    def _run_update(self, catalog_row: Haybale, context: SessionContext) -> None:
        """Update to the version *catalog_row* advertises, the same call the Library Detail makes."""
        manager = self._manager(context)
        if manager is None:
            ui.notify("Library manager not available", type="warning")
            return
        update_library(catalog_row, manager, context)

    def _select_library(self, lib: LibraryInfo, context: SessionContext):
        # Assigning emits SessionContext.active_library / .active_component
        # synthetically on the bus; no manual signal emit needed.
        context.active_library = lib
        context.active_component = None

        session = context.session
        if session is not None:
            from haybale_marketplace.editors.library_overview_editor import LibraryOverviewEditor

            session.publish(Reveal(editor=LibraryOverviewEditor))
