# packages/haywire-app/src/haywire_studio/editors/library_overview_editor.py
"""LibraryOverviewEditor — full center-panel port from LibraryManagerPage.

Renders in the middle area and reacts to LIBRARY_STATE_CHANGED events.
Receives the active library via context.active_library — always a LibraryInfo,
installed or merely catalogued. All services are retrieved from
context.app (= HaywireApp).

When a component (node/widget/type/adapter/renderer) is clicked, the editor
sets context.active_component (which synthetically emits
SessionContext.active_component on the bus) so that the right-panel
ComponentDetailEditor can react.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import background_tasks, run, ui

from haybale_marketplace.editors._overview_actions import (
    confirm_uninstall,
    disable_library,
    enable_library,
    notify_library_changed,
    reload_installed,
)
from haybale_marketplace.editors._overview_edit_dialog import build_edit_dialog
from haybale_marketplace.editors._overview_examples import (
    ExampleEntry,
    installed_examples,
    remote_examples,
    render_example_rows,
    render_examples_row,
)
from haybale_marketplace.editors._overview_install_flow import (
    install_with_safety_check,
    open_version_picker,
    update_library,
)
from haybale_marketplace.editors._overview_notes import render_installed_notes, render_remote_notes
from haybale_marketplace.library_actions import (
    DISABLE,
    ENABLE,
    INSTALL,
    UNINSTALL,
    UPDATE,
    library_verbs,
    update_available,
)
from haybale_marketplace.library_origin import LibraryOrigin, compute_library_origin
from haywire.api import (
    AdapterRegistry,
    CatalogRegistry,
    MacroRegistry,
    NodeRegistry,
    SettingsRegistry,
    SkinRegistry,
    ThemeRegistry,
    TypeRegistry,
    WidgetRegistry,
)
from haywire.api.workbench import (
    BaseEditor,
    EditorRegistry,
    FarmhandRegistry,
    LibraryCatalogChanged,
    OpenBehavior,
    PanelRegistry,
    SessionContext,
    SlotName,
    StateRegistry,
    editor,
    hui,
    redraw_on,
)
from haywire.core.library.haybale import Haybale
from haywire.core.library.index import IndexFile, read_index
from haywire.core.library.info import LibraryInfo
from haywire.core.library.utils import (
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
)
from haywire.core.marketstall.locate import link_form, resolve_row_path
from haywire.core.marketstall.row_index import fetch_row_index
from haywire.ui.modals import info_modal

if TYPE_CHECKING:
    from nicegui.element import Element


# ─────────────────────────────────────────────────────────────────────────────
# TabConfig — per-component-type display descriptor
# ─────────────────────────────────────────────────────────────────────────────


logger = logging.getLogger(__name__)


@dataclasses.dataclass
class TabConfig:
    comp_type: str  # plural label for empty/error messages
    prefix_segment: str  # registry key segment (e.g. 'node', 'widget')


_CFG_NODES = TabConfig("nodes", NODE)
_CFG_MACROS = TabConfig("macros", MACRO)
_CFG_CATALOG = TabConfig("catalog entries", CATALOG)
_CFG_WIDGETS = TabConfig("widgets", WIDGET)
_CFG_TYPES = TabConfig("types", TYPE)
_CFG_ADAPTERS = TabConfig("adapters", ADAPTER)
_CFG_SKINS = TabConfig("skins", SKIN)
_CFG_SETTINGS = TabConfig("settings", SETTING)
_CFG_STATES = TabConfig("states", STATE)
_CFG_THEMES = TabConfig("themes", THEME)
_CFG_PANELS = TabConfig("panels", PANEL)
_CFG_EDITORS = TabConfig("editors", EDITOR)
_CFG_FARMHANDS = TabConfig("farmhands", FARMHAND)


@dataclasses.dataclass(frozen=True)
class _Remote:
    """What the Library Detail fetched for a library not installed: its library index, overview and notes.

    Fetched once per row (see ``_remote_key``) and kept, so a redraw fetches nothing again.
    """

    index: IndexFile | None
    overview: str | None
    notes: str | None = None


def _remote_key(row: Haybale) -> tuple[str, ...]:
    """The fields a catalog row's remote files depend on: another release is fetched anew."""
    return (row.name, row.version, row.install_spec, row.ref, row.path, row.origin, row.notes)


def deprecation_message(row: Haybale, *, installed: bool) -> str | None:
    """The banner text for *row*'s deprecation notice, or None if it has none.

    Version-aware only when the caller says the library is installed *and*
    the row carries a version — comparing an uninstalled row's version would
    compare the catalog's advertised version against ``since``, which answers
    a different question ("does the feed's current version predate the
    notice") than the one this banner exists for ("is the version *you have
    installed* older than the notice").
    """
    deprecated = row.deprecated
    if deprecated is None:
        return None

    message = f"Deprecated since v{deprecated.since}"
    if installed and row.version:
        try:
            from packaging.version import Version

            if Version(row.version) < Version(deprecated.since):
                message = f"You are on v{row.version}; this library was deprecated in v{deprecated.since}"
        except Exception:
            # An unparseable version keeps the generic deprecation message.
            logger.debug("comparing %s with the deprecation version failed", row.version, exc_info=True)
    if deprecated.reason:
        message = f"{message} — {deprecated.reason}"
    return message


def collect_overview_links(pkg) -> list[tuple[str, str]]:
    """The (label, href) links shown in the library overview header.

    Rows carry repo-relative paths, not URLs, so each is resolved against the
    row's ``origin`` at ``install_spec``'s ref — a trailing slash links as a
    directory, anything else as a file. ``resolve_row_path`` returns None rather
    than guessing when the host is unrecognised or the row lacks coordinates;
    the link is then simply absent, because a wrong URL is worse than none.

    Examples are surfaced for humans; ``tests_path`` is deliberately NOT
    surfaced (framework-maintainer metadata only).

    ``documentation_url`` is an absolute URL to a rendered site, so it is used
    verbatim. The old "Docs" link resolved the *module directory* and therefore
    opened a source-tree listing — nodes/, widgets/, __init__.py — which is not
    documentation.

    ``issues_url`` is likewise absolute and used verbatim.

    The ``notes`` page has its own tab, not a link here (#527).
    """
    if pkg is None:
        return []
    links: list[tuple[str, str]] = []
    if pkg.origin:
        links.append(("Source", pkg.origin))
    if getattr(pkg, "documentation_url", ""):
        links.append(("Docs", pkg.documentation_url))
    if pkg.issues_url:
        links.append(("Issues", pkg.issues_url))
    if pkg.examples_path:
        href = resolve_row_path(pkg, pkg.examples_path, form=link_form(pkg.examples_path))
        if href:
            links.append(("Examples", href))
    return links


@editor(
    label="Library Detail",
    icon=hui.icon.node_info,
    default_slot=SlotName.EDIT,
    opens=OpenBehavior.ON_CONTEXT,
    description="Detailed information for the selected library.",
)
class LibraryOverviewEditor(BaseEditor):
    """Full center-panel port of LibraryManagerPage.

    Displays:
    - Fixed header: name, version, dist name, badges, action buttons, metadata
    - Scrollable content: tabs (Overview, Examples, Notes, Nodes, Macros, Widgets, Types,
      Adapters, Renderers) for installed libraries, or async overview for marketplace-only.

    Rebuilds on LIBRARY_STATE_CHANGED.
    """

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self._container: Element | None = None
        # Fixed (non-scrolling) sub-container — header + metadata + tabs bar
        self._fixed: ui.column | None = None
        # Scrollable sub-container — tab panels / placeholder
        self._scroll: ui.column | None = None
        # A library not installed: what was fetched (or is being fetched, None) per row.
        self._remote: dict[tuple[str, ...], _Remote | None] = {}
        # The graph-file menu an example on this machine opens; built on first use.
        self._menu_provider = None

    # ─────────────────────────────────────────────────────────────────────────
    # Public editor interface
    # ─────────────────────────────────────────────────────────────────────────

    @redraw_on(SessionContext.active_library, LibraryCatalogChanged)
    def _refresh_on_library_change(self, context: SessionContext, event) -> None:
        # The decorator triggers wrapper.redraw() after return. A refreshed catalog may
        # reach what an earlier fetch could not (offline then): fetch again.
        if isinstance(event, LibraryCatalogChanged):
            self._remote.clear()

    def draw(self, context: SessionContext, container: Element) -> None:
        self._container = container
        self._rebuild(context)

    # ─────────────────────────────────────────────────────────────────────────
    # Top-level rebuild
    # ─────────────────────────────────────────────────────────────────────────

    def _rebuild(self, context: SessionContext) -> None:
        if self._container is None:
            return

        lib = context.active_library
        with self._container:
            with (
                ui.column()
                .classes("w-full gap-0")
                .style("height: 100%; display: flex; flex-direction: column;")
            ):
                self._fixed = ui.column().classes("w-full gap-0").style("flex-shrink: 0;")
                self._scroll = (
                    ui.column().classes("w-full gap-0").style("flex: 1; min-height: 0; overflow: hidden;")
                )

        if lib is None:
            self._render_placeholder()
            return

        self._render_center(lib, context)

    def _row_by_dist_name(self, dist_name: str, context: SessionContext) -> Haybale | None:
        """The marketplace [[caches]] entry for a distribution name, or None.

        Two callers. For an installed library it supplies only what a *feed*
        knows and the library's own ``haybale.toml`` cannot: the version the
        publisher advertises (the update check), the install coordinates the
        Update button and version picker need, and the ``source`` field that
        classifies a :class:`LibraryOrigin` as pypi vs git. Metadata never comes
        from here; that is ``info.row``'s job. Matching by distribution name
        mirrors the LibraryBrowser update arrow, so the packages flagged in the
        list also expose an Update button here.

        For a deprecation notice it resolves the ``successor`` name to an
        installable row. None when the successor is not in the user's catalogue;
        the caller then shows the name as plain text rather than a dead button.
        """
        from haybale_marketplace.states.marketplace_state import MarketplaceState

        if not dist_name or context.app_data is None or MarketplaceState not in context.app_data:
            return None
        state = context.app_data[MarketplaceState]
        try:
            return next(
                (h for h in state.get_project_haybales() if h.name == dist_name),
                None,
            )
        except Exception:
            return None

    def _render_placeholder(self):
        """Placeholder shown when nothing is selected."""
        if self._scroll:
            self._scroll.clear()
            with self._scroll:
                hui.empty_state("Select a library to view details", icon=hui.icon.library)

    # ─────────────────────────────────────────────────────────────────────────
    # Shared UI helpers
    # ─────────────────────────────────────────────────────────────────────────

    def _action_button(
        self,
        label: str,
        icon: str,
        *,
        block_reason: str | None,
        on_click,
        color: str,
        flat: bool = True,
    ) -> None:
        """Render a button that is locked with an info modal when block_reason is set."""
        props = f"size=sm color={color}{' flat' if flat else ''}"
        if block_reason:
            ui.button(
                label,
                icon=hui.icon.locked,
                on_click=lambda m=block_reason: info_modal(
                    title="Action unavailable", icon="lock", message=m
                ),
            ).props(props)
        else:
            ui.button(label, icon=icon, on_click=on_click).props(props)

    def _render_actions(
        self,
        info: LibraryInfo,
        manager,
        origin: LibraryOrigin | None,
        catalog_row: Haybale | None,
        marketplace_path: str,
        context: SessionContext,
    ) -> None:
        """The header's action buttons, from the verbs :func:`library_verbs` offers.

        A blocked verb shows as a locked button that explains why. A project
        library gets Edit in place of Uninstall; an uninstallable library with
        an update shows Update, with Uninstall in its dropdown.
        """
        verbs = library_verbs(info, manager, origin, catalog_row)

        if not info.installed:
            self._action_button(
                "Install",
                hui.icon.download,
                block_reason=verbs[INSTALL].block_reason,
                on_click=lambda pkg=info.row, m=manager, ctx=context: install_with_safety_check(pkg, m, ctx),
                color="positive",
                flat=False,
            )
            return

        lib_id = info.identity.name
        lib_label = info.identity.label
        if DISABLE in verbs:
            self._action_button(
                "Disable",
                hui.icon.pause,
                block_reason=verbs[DISABLE].block_reason,
                on_click=lambda ctx=context: disable_library(lib_id, manager, ctx),
                color="orange",
            )
        elif ENABLE in verbs:
            self._action_button(
                "Enable",
                hui.icon.resume,
                block_reason=verbs[ENABLE].block_reason,
                on_click=lambda ctx=context: enable_library(lib_id, manager, ctx),
                color="green",
            )

        # Edit is for PROJECT_LOCAL only, not every protected origin: a
        # framework library has no pyproject.toml of the shape the dialog edits.
        if origin is LibraryOrigin.PROJECT_LOCAL:
            ui.button(
                "Edit",
                icon=hui.icon.edit,
                on_click=lambda ilib=info, mp=marketplace_path, m=manager, ctx=context: (
                    build_edit_dialog(
                        ilib,
                        mp,
                        m,
                        ctx,
                        on_save=partial(
                            self._do_update_identity,
                            ilib,
                            marketplace_path=mp,
                            manager=m,
                            context=ctx,
                        ),
                    ).open()
                ),
            ).props("size=sm color=blue flat")
            return

        uninstall = verbs.get(UNINSTALL)
        if uninstall is None:
            return
        if not uninstall.allowed:
            self._action_button(
                "Uninstall",
                hui.icon.delete,
                block_reason=uninstall.block_reason,
                on_click=None,
                color="negative",
            )
            return

        with ui.row().classes("gap-0 items-center"):
            if UPDATE in verbs and catalog_row is not None:
                ui.button(
                    "Update",
                    icon=hui.icon.update,
                    on_click=lambda pkg=catalog_row, ctx=context: update_library(pkg, manager, ctx),
                ).props("size=sm color=warning flat")
            else:
                ui.button(
                    "Uninstall",
                    on_click=lambda ctx=context: confirm_uninstall(lib_id, lib_label, manager, ctx),
                ).props("size=sm color=negative flat")
            with ui.button(icon=hui.icon.dropdown).props("size=sm color=negative flat"):
                with ui.menu():
                    if catalog_row:
                        ui.menu_item(
                            "Install specific version…",
                            on_click=lambda p=catalog_row, ctx=context: open_version_picker(p, manager, ctx),
                        )
                    ui.separator()
                    ui.menu_item(
                        "Uninstall permanently",
                        on_click=lambda ctx=context: confirm_uninstall(lib_id, lib_label, manager, ctx),
                    )

    def _render_deprecation_banner(
        self,
        row: Haybale,
        installed_lib: LibraryInfo | None,
        manager,
        context: SessionContext,
    ) -> None:
        """A warning banner for a library carrying a ``[deprecated]`` notice.

        Informational only — never gates Install/Enable/Update, which stay
        exactly as they render without this banner. Mirrors the
        border-left-accent pattern LibraryBrowserEditor uses for its
        unavailable-sources banner: no ``--hw-warning-bg`` token exists, so
        the accent carries the border and ``hw-text-warning`` the text.
        """
        deprecated = row.deprecated
        if deprecated is None:
            return
        message = deprecation_message(row, installed=installed_lib is not None)
        assert message is not None  # deprecated is not None, so deprecation_message can't return None

        with ui.column().classes("w-full p-2 gap-1 mb-2").style("border-left: 4px solid var(--hw-warning);"):
            with ui.row().classes("w-full gap-2 items-center"):
                ui.icon("warning", size="18px").classes("hw-text-warning flex-shrink-0")
                ui.label(message).classes("text-xs hw-text-warning flex-1")
            if deprecated.successor and manager is not None:
                successor_row = self._row_by_dist_name(deprecated.successor, context)
                with ui.row().classes("w-full gap-2 items-center"):
                    ui.icon(hui.icon.arrow_forward, size="18px").classes("hw-text-success flex-shrink-0")
                    if successor_row is not None:
                        ui.button(
                            f"Install {deprecated.successor}",
                            icon=hui.icon.download,
                            on_click=lambda pkg=successor_row, m=manager, ctx=context: (
                                install_with_safety_check(pkg, m, ctx)
                            ),
                        ).props("size=sm color=warning flat")
                    else:
                        hui.hint(f"Successor: {deprecated.successor}")

    # ─────────────────────────────────────────────────────────────────────────
    # Center panel — unified renderer
    # ─────────────────────────────────────────────────────────────────────────

    def _render_center(self, info: LibraryInfo, context: SessionContext):
        """Render one library — installed or merely catalogued.

        Takes a single :class:`LibraryInfo`: metadata comes off ``info.row``
        whatever its source, and install-state branches read ``info.installed``.
        """
        # _rebuild() creates _fixed and _scroll before calling this method —
        # narrow them here so the body can use the columns directly.
        assert self._fixed is not None and self._scroll is not None, (
            "_render_center called before _rebuild created the sub-containers"
        )

        # Resolve registries from context
        from haybale_marketplace.states.library_manager_state import LibraryManagerState

        app = context.app
        svc = app.library_service
        manager_state = context.app_data.get(LibraryManagerState)
        manager = manager_state.manager if manager_state is not None else None
        if manager is None:
            ui.label("Library manager not available").classes("hw-text-dim")
            return
        node_registry: NodeRegistry = svc.get_node_registry()
        macro_registry: MacroRegistry = svc.get_macro_registry()
        catalog_registry: CatalogRegistry = svc.get_catalog_registry()
        widget_registry: WidgetRegistry = svc.get_widget_registry()
        type_registry: TypeRegistry = svc.get_type_registry()
        adapter_registry: AdapterRegistry = svc.get_adapter_registry()
        skin_registry: SkinRegistry = svc.get_skin_registry()
        settings_registry: SettingsRegistry = svc.get_settings_registry()
        theme_registry: ThemeRegistry = svc.get_theme_registry()
        panel_registry: PanelRegistry = svc.get_panel_registry()
        editor_registry: EditorRegistry = svc.get_editor_registry()
        state_registry: StateRegistry = svc.get_state_registry()
        farmhand_registry: FarmhandRegistry = svc.get_farmhand_registry()

        marketplace_path = str(Path(app.workspace_root) / ".haywire" / "marketplace.toml")

        # Every displayed field comes off the one row, whichever source built it:
        # an installed library's own haybale.toml, read at the point of use so an
        # edit shows without a reload, or the marketstall row for a library that
        # has no files on disk yet. Both carry the same fields.
        row = info.row
        # The file, never the identity: the identity is built at import and is
        # stale after an edit. There is nothing to fall back to — a library whose
        # haybale.toml does not parse never loads (so no LibraryInfo exists for
        # it), and one corrupted while running keeps its previous identity by
        # BaseLibrary's reload contract. An empty row is the sub-render window
        # between a write and the next read.
        name = row.label or row.name
        version = row.version
        description = row.description
        tags = list(row.tags)
        installed_lib = info if info.installed else None

        # The feed's copy of this library, consulted only for what a feed knows
        # and the row cannot say about itself — see _row_by_dist_name.
        catalog_row = self._row_by_dist_name(info.row.name, context) if installed_lib else row

        # The version the publisher advertises against the version installed here.
        has_update = update_available(info, catalog_row)
        # Computed once: the origin badge and the action buttons both read it.
        origin = (
            compute_library_origin(info, marketplace_path, catalog_entry=catalog_row)
            if installed_lib
            else None
        )

        # Tab references — created in fixed section, used in scroll section
        tabs = t_overview = t_examples = t_notes = t_nodes = t_macros = t_catalog = t_widgets = None
        t_types = t_adapters = t_skins = None
        t_settings = t_states = t_themes = t_panels = t_editors = t_farmhands = None

        # Pre-compute component counts (for tab disable state)
        def _count(registry, prefix: str) -> int:
            if not registry:
                return 0
            return sum(1 for k in registry.list_names() if k.startswith(prefix))

        lib_id = installed_lib.identity.name if installed_lib else None

        # The Examples tab: what an installed library ships and has here, or, for one not
        # installed, what its library index lists at the catalog row's release (fetched once).
        remote: _Remote | None = None
        examples: list[ExampleEntry]
        if installed_lib:
            node_factory = getattr(app, "node_factory", None)
            folder = installed_lib.identity.folder_path
            examples = installed_examples(
                read_index(folder) if folder else None,
                node_factory.library_examples(installed_lib.identity) if node_factory is not None else [],
            )
        else:
            remote = self._remote_of(row, context)
            examples = remote_examples(remote.index) if remote is not None else []
        # The example folder's link only stands in for a missing tab, and only once it is known
        # to be missing: a library not installed waits for its index.
        folder_link = not examples and (installed_lib is not None or remote is not None)

        # ── header + metadata + tabs bar ───────────────────────
        self._fixed.clear()
        with self._fixed:
            with ui.column().classes("w-full px-6 pt-6 min-w-0 gap-1"):
                # ── Header ────────────────────────────────────────────────────
                with ui.row().classes("w-full items-start justify-between mb-2"):
                    with ui.column().classes("gap-0.5 min-w-0 flex-1"):
                        _title_url = row.homepage_url
                        if _title_url.startswith("http"):
                            with ui.row().classes("items-center gap-1"):
                                ui.label(name).classes("text-2xl font-bold")
                                with ui.link(target=_title_url, new_tab=True).style("line-height:0"):
                                    ui.icon("open_in_new", size="16px").classes("hw-text-accent opacity-60")
                        else:
                            ui.label(name).classes("text-2xl font-bold break-words")

                        with ui.row().classes("items-center gap-2 mt-1 flex-wrap"):
                            ui.label(f"v{version}").classes("text-sm hw-text-muted")
                            if row.name:
                                hui.hint(row.name).classes("font-mono")
                            if has_update and catalog_row:
                                hui.tag(f"v{catalog_row.version} available", color="orange")
                            if row.deprecated is not None:
                                hui.tag("deprecated", color="red")

                        # Mechanism/origin badges on their own row — kept off the
                        # version/dist-name line above so short vs. long names (e.g.
                        # builtin's "haywire-core" vs. "haybale-example")
                        # don't make badges wrap unpredictably from row to row.
                        # One flat color per AXIS, not per value: every mechanism
                        # badge is blue-grey, every origin badge is purple —
                        # regardless of which of the axis's values it shows —
                        # so the two facts read as visually distinct categories
                        # instead of a 5-way palette nobody will learn to decode.
                        if origin is not None:
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                hui.tag(info.install_type.name.lower(), color="blue-grey")
                                # Origin badge — always shown, no suppression even for the
                                # single FOLDER+framework row.
                                hui.tag(origin.value, color="purple")

                    # ── Action buttons ─────────────────────────────────────────
                    with ui.row().classes("gap-1 flex-shrink-0 items-center"):
                        self._render_actions(info, manager, origin, catalog_row, marketplace_path, context)

                self._render_deprecation_banner(row, installed_lib, manager, context)

                # ── Metadata ───────────────────────────────────────────────────
                if description:
                    ui.label(description).classes("hw-text-muted text-sm mb-1")
                if row.authors:
                    with ui.row().classes("items-center gap-1"):
                        hui.hint("By")
                        for i, (_name, _url) in enumerate(row.authors):
                            if i:
                                hui.hint(",")
                            if _url.startswith("http"):
                                ui.link(_name, _url, new_tab=True).classes("text-xs hw-text-accent")
                            else:
                                hui.hint(_name)

                # The Examples tab, when there is one, replaces the link to the example folder.
                _links = [
                    (_lbl, _href)
                    for _lbl, _href in collect_overview_links(row)
                    if folder_link or _lbl != "Examples"
                ]
                if _links:
                    with ui.row().classes("items-center gap-3 mt-1 flex-wrap"):
                        for _lbl, _href in _links:
                            with ui.row().classes("items-center gap-1"):
                                hui.hint(_lbl)
                                with ui.link(target=_href, new_tab=True):
                                    ui.icon(hui.icon.open_external, size="14px").classes(
                                        "hw-text-accent"
                                    ).tooltip(_href)
                if tags:
                    with ui.row().classes("gap-1 mt-2 flex-wrap"):
                        for tag in tags:
                            hui.tag(tag)

                if installed_lib:
                    render_examples_row(installed_lib.identity.folder_path, self.wrapper.redraw)

                # ── Tabs bar ───────────────────────────────────────────────────
                if not installed_lib:
                    ui.separator().classes("mt-4")
                    with ui.tabs().classes("w-full hw-tabs").props("dense no-caps") as tabs:
                        t_overview = ui.tab("Overview", icon=hui.icon.library_component)
                        t_examples = ui.tab("Examples", icon=hui.icon.graph) if examples else None
                        t_notes = ui.tab("Notes", icon=hui.icon.library_docs) if row.notes else None
                else:
                    n_nodes = _count(node_registry, f"{lib_id}:{NODE}:")
                    n_macros = _count(macro_registry, f"{lib_id}:{MACRO}:")
                    n_catalog = _count(catalog_registry, f"{lib_id}:{CATALOG}:")
                    n_widgets = _count(widget_registry, f"{lib_id}:{WIDGET}:")
                    n_types = _count(type_registry, f"{lib_id}:{TYPE}:")
                    n_adapters = _count(adapter_registry, f"{lib_id}:{ADAPTER}:")
                    n_skins = _count(skin_registry, f"{lib_id}:{SKIN}:")
                    n_settings = _count(settings_registry, f"{lib_id}:{SETTING}:")
                    n_themes = _count(theme_registry, f"{lib_id}:{THEME}:")
                    n_panels = _count(panel_registry, f"{lib_id}:{PANEL}:")
                    n_editors = _count(editor_registry, f"{lib_id}:{EDITOR}:")
                    n_states = _count(state_registry, f"{lib_id}:{STATE}:")
                    n_farmhands = _count(farmhand_registry, f"{lib_id}:{FARMHAND}:")

                    ui.separator().classes("mt-4")
                    with ui.tabs().classes("w-full hw-tabs").props("dense no-caps") as tabs:
                        t_overview = ui.tab("Overview", icon=hui.icon.library_component)
                        t_examples = ui.tab("Examples", icon=hui.icon.graph) if examples else None
                        t_notes = ui.tab("Notes", icon=hui.icon.library_docs) if row.notes else None
                        t_nodes = ui.tab("Nodes", icon=hui.icon.node) if n_nodes else None
                        t_macros = ui.tab("Macros", icon=hui.icon.macro) if n_macros else None
                        t_catalog = ui.tab("Catalog", icon=hui.icon.catalog) if n_catalog else None
                        t_widgets = ui.tab("Widgets", icon=hui.icon.widget) if n_widgets else None
                        t_types = ui.tab("Types", icon=hui.icon.type) if n_types else None
                        t_adapters = ui.tab("Adapters", icon=hui.icon.adapter) if n_adapters else None
                        t_skins = ui.tab("Skins", icon=hui.icon.skin) if n_skins else None
                        t_settings = ui.tab("Settings", icon=hui.icon.node_settings) if n_settings else None
                        t_states = ui.tab("States", icon=hui.icon.state) if n_states else None
                        t_themes = ui.tab("Themes", icon=hui.icon.theme) if n_themes else None
                        t_panels = ui.tab("Panels", icon=hui.icon.panel) if n_panels else None
                        t_editors = ui.tab("Editors", icon=hui.icon.editor) if n_editors else None
                        t_farmhands = ui.tab("Farmhands", icon=hui.icon.farmhand) if n_farmhands else None

        # ── Scrollable section: tab panels / placeholder ──────────────────────
        self._scroll.clear()
        with self._scroll:
            if installed_lib and tabs is not None:
                with ui.tab_panels(tabs, value=t_overview).classes("w-full").style("height: 100%;"):
                    self._make_tab_panel(t_overview, self._render_overview, installed_lib)
                    if t_examples:
                        self._make_tab_panel(
                            t_examples,
                            render_example_rows,
                            examples,
                            lambda file, args: self._open_example_menu(context, args, file),
                        )
                    if t_notes and installed_lib.identity.folder_path:
                        self._make_tab_panel(
                            t_notes,
                            render_installed_notes,
                            Path(installed_lib.identity.folder_path) / row.notes,
                            # The Code Editor needs admin (security.md §9): below it, no action.
                            partial(self._open_in_code_editor, context=context)
                            if context.can_admin()
                            else None,
                        )
                    _tab_configs = [
                        (t_nodes, node_registry, _CFG_NODES),
                        (t_macros, macro_registry, _CFG_MACROS),
                        (t_catalog, catalog_registry, _CFG_CATALOG),
                        (t_widgets, widget_registry, _CFG_WIDGETS),
                        (t_types, type_registry, _CFG_TYPES),
                        (t_adapters, adapter_registry, _CFG_ADAPTERS),
                        (t_skins, skin_registry, _CFG_SKINS),
                        (t_settings, settings_registry, _CFG_SETTINGS),
                        (t_states, state_registry, _CFG_STATES),
                        (t_themes, theme_registry, _CFG_THEMES),
                        (t_panels, panel_registry, _CFG_PANELS),
                        (t_editors, editor_registry, _CFG_EDITORS),
                        (t_farmhands, farmhand_registry, _CFG_FARMHANDS),
                    ]
                    for tab, registry, cfg in _tab_configs:
                        if tab:
                            self._make_tab_panel(
                                tab, self._render_component_tab, installed_lib, registry, cfg, context
                            )

            elif tabs is not None:
                # Not installed: the overview and the examples come from the library's repository.
                with ui.tab_panels(tabs, value=t_overview).classes("w-full").style("height: 100%;"):
                    self._make_tab_panel(t_overview, self._render_remote_overview, row, remote)
                    if t_examples:
                        # Inert: an example of a library not installed places nodes nobody can run.
                        self._make_tab_panel(
                            t_examples, render_example_rows, examples, lambda file, args: None
                        )
                    if t_notes:
                        self._make_tab_panel(
                            t_notes,
                            render_remote_notes,
                            remote.notes if remote is not None else None,
                            loading=remote is None,
                            origin=row.origin,
                        )

    # ─────────────────────────────────────────────────────────────────────────
    # Tab content renderers
    # ─────────────────────────────────────────────────────────────────────────

    def _make_tab_panel(self, tab, render_fn, *args, **kwargs):
        """Wrap render_fn in the standard scroll-area + column scaffold."""
        with ui.tab_panel(tab).style("height: 100%; padding: 0;"):
            with ui.scroll_area().classes("w-full").style("height: 100%;"):
                with ui.column().classes("w-full p-6 gap-1"):
                    render_fn(*args, **kwargs)

    @staticmethod
    def _registry_items(registry, prefix: str):
        """Return [(key, cls)] from registry whose keys start with prefix."""
        if not registry:
            return []
        return [(k, registry.get(k)) for k in registry.list_names() if k.startswith(prefix)]

    def _component_row(
        self,
        key: str,
        label: str,
        description: str,
        handler,
        context: SessionContext,
    ):
        """One clickable component row, plus two shortcut buttons.

        Clicking the row keeps doing exactly one thing — set active_component,
        which every CONTEXT-slot component editor already follows. The two
        buttons do that *and* publish a Reveal, so the slot they target pops
        open instead of updating a panel the user may not be looking at. They
        are convenience only: neither reaches anywhere the row click doesn't.

        ``click.stop`` keeps a button press off the row's own handler — the
        duplicate write would be swallowed by signal_field's identity check,
        but relying on that would be accidental.
        """
        with (
            ui.row()
            .classes("w-full px-3 py-2 rounded hw-list-item-hover cursor-pointer items-center")
            .on("click", handler)
        ):
            with ui.column().classes("gap-0 min-w-0 flex-1"):
                ui.label(label).classes("text-sm font-medium")
                if description:
                    hui.hint(description).classes("truncate")
                hui.hint(key).classes("font-mono")

            # Lazy, matching _open_in_code_editor: haybale_studio is a declared
            # dependency, but editor modules are imported during registration
            # scans and a top-level import would widen that ordering.
            from haybale_studio.editors.error_navigation import (
                open_component_docs,
                open_component_source,
            )

            with ui.row().classes("gap-0.5 flex-shrink-0 items-center"):
                hui.icon_action(
                    hui.icon.library_component,
                    tooltip="Open docs",
                    on_click=lambda k=key, ctx=context: open_component_docs(k, ctx),
                    stop=True,
                )
                if context.can_admin():  # the Component Source editor needs admin (security.md §9)
                    hui.icon_action(
                        hui.icon.node_source,
                        tooltip="Open source",
                        on_click=lambda k=key, ctx=context: open_component_source(k, ctx),
                        stop=True,
                    )

    def _render_overview(self, lib: LibraryInfo):
        """Render OVERVIEW.md from lib.identity.folder_path or show a fallback."""
        source = Path(lib.identity.folder_path) if lib.identity.folder_path else None
        overview = source / "OVERVIEW.md" if source else None

        if overview and overview.exists():
            ui.markdown(overview.read_text()).classes("w-full")
        else:
            with ui.column().classes("gap-2 py-4"):
                ui.label("No OVERVIEW.md found.").classes("hw-text-muted italic text-sm")
                hui.hint("Run /docs to generate library documentation.")

    def _render_component_tab(
        self,
        lib: LibraryInfo,
        registry,
        config: TabConfig,
        context: SessionContext,
    ):
        if not registry:
            ui.label(f"{config.comp_type.title()} registry not available.").classes(
                "hw-text-muted italic text-sm"
            )
            return

        items = self._registry_items(registry, f"{lib.identity.name}:{config.prefix_segment}:")

        if not items:
            ui.label(f"No {config.comp_type} registered for this library.").classes(
                "hw-text-muted italic text-sm py-4"
            )
            return

        for key, cls in sorted(items, key=lambda x: x[1].class_identity.label):
            self._component_row(
                key,
                cls.class_identity.label,
                cls.class_identity.description or "",
                partial(self._select_component, key, context),
                context,
            )

    # ─────────────────────────────────────────────────────────────────────────
    # Component click → notify context
    # ─────────────────────────────────────────────────────────────────────────

    def _select_component(
        self,
        registry_key: str,
        context: SessionContext,
    ):
        """Set context.active_component (synthetic emit)"""
        context.active_component = registry_key

    async def _do_update_identity(
        self,
        lib: LibraryInfo,
        identity: dict,
        marketplace_path: str | None,
        manager,
        context: SessionContext,
    ):
        """Write the edited metadata, then re-render. No reload, no restart."""
        if not marketplace_path:
            ui.notify("No project workspace set.", type="negative")
            return
        workspace_root = str(Path(marketplace_path).parent.parent)

        success, message = await asyncio.to_thread(
            manager.update_library_identity,
            lib.identity.name,
            workspace_root,
            identity,
        )
        if not success:
            ui.notify(message, type="negative")
            return

        # No rescan, no module eviction, no restart offer. The write went to
        # haybale.toml, which every consumer reads at the point of use, and the
        # library's own file watcher refreshes the two identity fields that
        # cannot be read on demand. Re-rendering is enough to show it.
        ui.notify(f"Saved: {identity.get('label', lib.identity.label)}", type="positive")

        # LibraryInfo is frozen and info.row is a snapshot, not a live view —
        # reload_installed() re-fetches
        context.active_library = reload_installed(lib.identity.name, manager)
        # The label may have changed, and the Marketplace list shows it.
        notify_library_changed(context)

    # ─────────────────────────────────────────────────────────────────────────
    # Marketplace overview fetch (async)
    # ─────────────────────────────────────────────────────────────────────────

    def _remote_of(self, row: Haybale, context: SessionContext) -> _Remote | None:
        """What was fetched for *row*, a library not installed; ``None`` while it is fetched.

        The first call starts the fetch; when it ends the editor redraws.
        """
        key = _remote_key(row)
        if key not in self._remote:
            self._remote[key] = None
            background_tasks.create(
                self._fetch_remote(row, key, context), name=f"marketplace-remote-{row.name}"
            )
        return self._remote[key]

    async def _fetch_remote(self, row: Haybale, key: tuple[str, ...], context: SessionContext) -> None:
        """Fetch *row*'s library index, overview and notes (cached by ``fetch_doc``), then redraw."""
        from haybale_marketplace.states.marketplace_state import MarketplaceState

        marketplace_state = context.app_data.get(MarketplaceState) if context.app_data else None
        index, overview, notes = await asyncio.gather(
            run.io_bound(fetch_row_index, row),
            marketplace_state.fetch_overview(row) if marketplace_state is not None else _nothing(),
            marketplace_state.fetch_notes(row) if marketplace_state is not None else _nothing(),
        )
        self._remote[key] = _Remote(index=index, overview=overview, notes=notes)
        self.wrapper.redraw()

    def _render_remote_overview(self, pkg: Haybale, remote: _Remote | None) -> None:
        """The overview of a library not installed, or a spinner while it is fetched."""
        if remote is None:
            with ui.row().classes("items-center gap-2"):
                ui.spinner(size="sm")
                ui.label("Loading overview…").classes("text-sm hw-text-muted")
            return
        if remote.overview:
            ui.markdown(remote.overview).classes("w-full")
            return
        ui.label("No overview available for this package.").classes("hw-text-muted text-sm italic")
        if pkg.origin:
            ui.link("View source repository →", pkg.origin, new_tab=True).classes(
                "text-xs hw-text-accent mt-1"
            )

    @staticmethod
    def _open_in_code_editor(path: Path, *, context: SessionContext) -> None:
        """Open *path* in the studio's CodeEditor; a file not written yet opens in a new tab."""
        # Lazy: editor modules are imported during registration scans.
        from haybale_studio.editors.error_navigation import open_file_in_studio

        open_file_in_studio(str(path), None, context)

    def _open_example_menu(self, context: SessionContext, args: dict, file: Path) -> None:
        """Open the graph-file menu of the example *file* at the click in *args* (clientX, clientY)."""
        if self._menu_provider is None:
            # Lazy, matching _component_row: editor modules are imported during registration scans.
            from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider

            self._menu_provider = SessionFileMenuProvider(
                context=context, session=context.session, panel_registry=context.app.panel_registry
            )
        self._menu_provider.on_graph_context(pos=(args.get("clientX", 0), args.get("clientY", 0)), path=file)


async def _nothing() -> None:
    """An awaitable of ``None``, for a fetch there is no state to make."""
    return None
