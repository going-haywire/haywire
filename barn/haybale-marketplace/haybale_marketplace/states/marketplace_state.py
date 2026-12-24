from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path

from nicegui import core

from haywire.api import report_failure
from haywire.api.workbench import AppState, LibraryCatalogChanged, state
from haywire.core.library.haybale import Haybale
from haywire.core.marketstall import (
    FetchedSources,
    MalformedMarketplaceError,
    MarketplaceFile,
    RefreshReport,
    ResolvedCatalog,
    parse_global_marketplace,
    parse_project_marketplace,
    record_block_on_source,
    record_preference,
    remove_block_on_source,
    remove_stale_haybale_from_project,
)
from haywire.core.marketstall import (
    apply_refresh as runtime_apply,
)
from haywire.core.marketstall import (
    fetch_sources as runtime_fetch_sources,
)
from haywire.core.marketstall import (
    resolve_catalog as runtime_resolve,
)
from haywire.core.marketstall.cache import fetch_doc
from haywire.core.marketstall.locate import module_dir_path, resolve_row_path

logger = logging.getLogger(__name__)


@state(label="Marketplace State", description="Owns marketplace orchestration for the studio library.")
class MarketplaceState(AppState):
    """Owns marketplace orchestration for the studio library.

    Read API:
      - get_global(): MarketplaceFile | None (None when malformed; sets
        global_marketplace_error so the UI can render the Edit File banner).
      - get_project_haybales(): list[Haybale] from the project [[caches]].

    Orchestration API:
      - refresh(): RefreshReport, runs the refresh pipeline and caches the
        report on self.last_report for the UI to display.

    First refresh (in on_enable): when the global file has subscriptions and
    the project has no cached feeds, a refresh runs on a thread of its own, so
    on_enable returns at once. When it has written the project file it
    publishes ``LibraryCatalogChanged``, as a manual refresh does; a source it
    could not fetch is in ``last_report.unavailable_urls``. A refresh that wrote
    first, or ``on_disable``, makes it write nothing. Project writes take one
    lock, so two never overlap.

    Path derivation (in on_enable):
      - workspace_root from haywire.core.di.context.get_workspace_root().
      - global_path = ~/.haywire/db/haybale_marketplace/marketplace.toml.
      - project_path = <workspace_root>/.haywire/marketplace.toml.
    """

    def __init__(self) -> None:
        super().__init__()
        self._workspace_root: Path | None = None
        self.last_report: RefreshReport | None = None
        self.global_marketplace_error: str | None = None
        # Held for every write of the project file, and by on_disable, so the
        # first refresh never writes alongside another refresh or after disable.
        self._write_lock = threading.Lock()
        self._disabled = False

    def on_enable(self) -> None:
        from haybale_marketplace.config import ensure_marketplace_config
        from haywire.core.di.context import get_workspace_root

        ensure_marketplace_config()
        self._workspace_root = get_workspace_root()
        with self._write_lock:
            self._disabled = False
        self._auto_refresh_if_empty()

    def on_disable(self) -> None:
        # Waits for a write of the first refresh under way, never for its fetches.
        with self._write_lock:
            self._disabled = True
            self.last_report = None
        self.global_marketplace_error = None

    def _auto_refresh_if_empty(self) -> None:
        """Start the first refresh in the background when subscriptions exist but caches are empty.

        Covers the fresh-init case: init pre-seeds the global [[markets]] entry
        but the project [[caches]] starts empty, so the library list would be
        blank until the user manually pressed Refresh.
        """
        try:
            global_mf = parse_global_marketplace(self._global_path())
        except MalformedMarketplaceError:
            return
        has_subscriptions = bool(global_mf.markets or global_mf.stalls or global_mf.haybales)
        if not has_subscriptions:
            return
        project_path = self._project_path()
        if project_path is None:
            return
        pm = parse_project_marketplace(project_path)
        if pm.caches:
            return
        threading.Thread(
            target=self._first_refresh,
            args=(self._global_path(), project_path),
            name="marketplace-first-refresh",
            daemon=True,
        ).start()

    def _first_refresh(self, global_path: Path, project_path: Path) -> None:
        """Fetch, resolve and write the project file on this thread, then announce the change."""
        try:
            fetched = runtime_fetch_sources(global_path=global_path, project_path=project_path)
            resolved = self.resolve(fetched)
            with self._write_lock:
                # Disabled, or a refresh the user ran has written the file already.
                if self._disabled or self.last_report is not None:
                    return
                self.last_report = runtime_apply(fetched, resolved, project_path=project_path)
        except Exception as exc:
            # The thread's boundary: without it the failure reaches no one.
            report_failure(exc, operation="Refresh libraries", project=str(project_path))
            return
        self._announce_catalog_changed()

    def _announce_catalog_changed(self) -> None:
        """Publish ``LibraryCatalogChanged`` on the event loop; dropped while no loop runs or unbound.

        Only schedules, so any thread may call it.
        """
        if not hasattr(self, "_dispatcher"):
            return  # not bound to an app (a standalone instance): nobody to tell
        loop = core.loop
        if loop is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(self._signal_emit, LibraryCatalogChanged())

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------

    def _global_path(self) -> Path:
        """Path to ~/.haywire/db/haybale_marketplace/marketplace.toml."""
        from haybale_marketplace.config import GLOBAL_MARKETPLACE_DIR

        return GLOBAL_MARKETPLACE_DIR / "marketplace.toml"

    def _project_path(self) -> Path | None:
        if self._workspace_root is None:
            return None
        return self._workspace_root / ".haywire" / "marketplace.toml"

    # ------------------------------------------------------------------
    # Read API
    # ------------------------------------------------------------------

    def get_global(self) -> MarketplaceFile | None:
        """Parse the global marketplace file. None on malformed.

        On MalformedMarketplaceError, sets self.global_marketplace_error so the
        UI can render an Edit File banner. The error clears on the next
        successful get_global() call.
        """
        try:
            mf = parse_global_marketplace(self._global_path())
        except MalformedMarketplaceError as exc:
            self.global_marketplace_error = str(exc)
            return None
        self.global_marketplace_error = None
        return mf

    def is_subscribed_to(self, url_prefix: str) -> bool:
        """True when a global ``[[markets]]`` or ``[[stalls]]`` URL starts with *url_prefix*.

        Both sections count: the default file lists a feed under
        ``[[markets]]``, while Add Source files an inline ``[[haybales]]`` feed
        under ``[[stalls]]``. A prefix, so every channel of one feed counts.
        False on a malformed file, where nothing can be said;
        ``global_marketplace_error`` is set.
        """
        mf = self.get_global()
        if mf is None:
            return False
        return any(sub.url.startswith(url_prefix) for sub in [*mf.markets, *mf.stalls])

    def get_project_haybales(self) -> list[Haybale]:
        """Parse <project>/.haywire/marketplace.toml and return its [[caches]] list."""
        project_path = self._project_path()
        if project_path is None:
            return []
        pm = parse_project_marketplace(project_path)
        return list(pm.caches)

    # ------------------------------------------------------------------
    # Orchestration API
    # ------------------------------------------------------------------

    def refresh(self) -> RefreshReport:
        """Run the refresh pipeline. Caches the result on self.last_report.

        Resolves through :meth:`resolve`, as the Refresh flow and the first
        refresh do, so every path applies the same identity policy.
        """
        project_path = self._project_path()
        if project_path is None:
            self.last_report = RefreshReport()
            return self.last_report

        fetched = runtime_fetch_sources(global_path=self._global_path(), project_path=project_path)
        resolved = self.resolve(fetched)
        with self._write_lock:
            report = self.last_report = runtime_apply(fetched, resolved, project_path=project_path)
        return report

    # ------------------------------------------------------------------
    # Phased refresh — the same pipeline, stopped between phases
    # ------------------------------------------------------------------
    #
    # A UI that wants to show the user what a refresh would do before writing
    # anything drives these three in order. Only apply_refresh() mutates, so a
    # flow abandoned before it leaves the project file untouched.

    def fetch_sources(self) -> FetchedSources | None:
        """Phase 1 — fetch every subscription. Blocking: call in a thread.

        None when there is no project path, mirroring refresh()'s empty-report
        posture for a workspace-less session.
        """
        project_path = self._project_path()
        if project_path is None:
            return None
        return runtime_fetch_sources(
            global_path=self._global_path(),
            project_path=project_path,
        )

    def resolve(self, fetched: FetchedSources) -> ResolvedCatalog:
        """Phase 2 — pure; safe to call on the event loop.

        Supplies the identity policy core deliberately does not own: without
        it every same-name candidate reads as one library, and two unrelated
        projects sharing a name would be offered as interchangeable sources.
        """
        from haybale_marketplace.identity import identity_matches

        return runtime_resolve(fetched, same_library=identity_matches)

    def apply_refresh(self, fetched: FetchedSources, resolved: ResolvedCatalog) -> RefreshReport:
        """Phase 3 — write the project file. Caches the report like refresh()."""
        project_path = self._project_path()
        if project_path is None:
            self.last_report = RefreshReport()
            return self.last_report
        with self._write_lock:
            report = self.last_report = runtime_apply(fetched, resolved, project_path=project_path)
        return report

    def installed_row(self, name: str) -> Haybale | None:
        """The installed library's own declared metadata, or None.

        Reads ``haybale.toml`` off the installed package via the manager, so
        the row has the same shape as a feed row and the two compare
        field-for-field. Returns None when the library is not installed here.
        """
        from haybale_marketplace.states.library_manager_state import LibraryManagerState

        app_data = getattr(self, "app_data", None)
        if app_data is None or LibraryManagerState not in app_data:
            return None
        manager = app_data[LibraryManagerState].manager
        for lib in manager.list_installed():
            if lib.row.name == name:
                return lib.row
        return None

    def block_source(self, name: str, *, source_url: str) -> None:
        """Refuse `name` from `source_url` on every future refresh.

        The resolution for a name conflict — several unrelated libraries
        claiming one name, which no preference can settle because they are not
        interchangeable. Per-name and per-source: a feed claiming one name that
        is not its own stays trusted for everything else it offers.
        """
        record_block_on_source(self._global_path(), source_url=source_url, haybale_name=name)

    def unblock_source(self, name: str, *, source_url: str) -> None:
        """Put a blocked name back in the running for `source_url`.

        The inverse of :meth:`block_source`, so the name-conflict step's choice
        is reversible without hand-editing the marketplace file.
        """
        remove_block_on_source(self._global_path(), source_url=source_url, haybale_name=name)

    def prefer_source(self, name: str, *, source_url: str) -> None:
        """Make `source_url` the preferred source for `name` on future refreshes.

        The resolution half of a standing collision. Exclusive and positive, so
        one call settles the choice no matter how many sources offer the name —
        and the outcome no longer depends on subscription order.
        """
        record_preference(self._global_path(), source_url=source_url, haybale_name=name)

    def remove_stale_haybale(self, name: str) -> bool:
        """Remove a stale entry from the project [[caches]]. Returns True iff removed."""
        project_path = self._project_path()
        if project_path is None:
            return False
        return remove_stale_haybale_from_project(project_path, name=name)

    # ------------------------------------------------------------------
    # Overview fetch (async)
    # ------------------------------------------------------------------

    async def fetch_overview(self, pkg: Haybale, *, cache_dir: Path | None = None) -> str | None:
        """Fetch the generated OVERVIEW.md of a library that is not installed.

        The file is read from the row's module directory at the row's release (see
        :func:`~haywire.core.marketstall.locate.resolve_row_path`), through the
        ``fetch_doc`` cache keyed by ``pkg.name``, so it also shows offline once
        fetched. The row's ``notes`` page is the author's page beside the
        overview, never in its place. A PyPI row whose module directory cannot
        be resolved falls back to its PyPI description.
        """
        content = await self._fetch_module_file(pkg, "OVERVIEW.md", cache_dir=cache_dir)
        if content:
            return content

        if pkg.source == "pypi":
            url = f"https://pypi.org/pypi/{pkg.name}/json"
            body = await asyncio.to_thread(fetch_doc, url, pkg.name, cache_dir=cache_dir)
            if body:
                try:
                    return json.loads(body).get("info", {}).get("description") or None
                except (ValueError, AttributeError):
                    return None

        return None

    async def fetch_notes(self, pkg: Haybale, *, cache_dir: Path | None = None) -> str | None:
        """Fetch the ``notes`` page of a library that is not installed, or None if it declares none.

        Read like the overview, from the row's module directory at the row's release, through
        the ``fetch_doc`` cache. Unlike the overview it has no fallback: the page is the author's.
        """
        if not pkg.notes:
            return None
        return await self._fetch_module_file(pkg, pkg.notes, cache_dir=cache_dir)

    @staticmethod
    async def _fetch_module_file(pkg: Haybale, filename: str, *, cache_dir: Path | None) -> str | None:
        """The file *filename* in *pkg*'s module directory at the row's release, or None.

        A module directory on this machine is read directly; otherwise the file is fetched
        from the row's repository (:func:`~haywire.core.marketstall.locate.resolve_row_path`).
        """
        docs_dir = module_dir_path(pkg)
        if not docs_dir:
            return None
        path = f"{docs_dir}{filename}"
        local = Path(path)
        if local.is_file():
            return local.read_text()
        url = resolve_row_path(pkg, path, form="raw")
        if not url:
            return None
        return await asyncio.to_thread(fetch_doc, url, pkg.name, cache_dir=cache_dir) or None
