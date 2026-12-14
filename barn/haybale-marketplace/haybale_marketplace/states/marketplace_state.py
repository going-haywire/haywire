from __future__ import annotations

import logging
from pathlib import Path

from haywire.api.workbench import AppState, state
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
    refresh as runtime_refresh,
)
from haywire.core.marketstall import (
    resolve_catalog as runtime_resolve,
)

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

    def on_enable(self) -> None:
        from haybale_marketplace.config import ensure_marketplace_config
        from haywire.core.di.context import get_workspace_root

        ensure_marketplace_config()
        self._workspace_root = get_workspace_root()
        self._auto_refresh_if_empty()

    def on_disable(self) -> None:
        self.last_report = None
        self.global_marketplace_error = None

    def _auto_refresh_if_empty(self) -> None:
        """Refresh on first enable when subscriptions exist but caches are empty.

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
        try:
            self.refresh()
        except Exception:
            # The list stays empty until the user presses Refresh.
            logger.warning("first marketplace refresh failed", exc_info=True)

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
        """Run the refresh pipeline. Caches the result on self.last_report."""
        project_path = self._project_path()
        if project_path is None:
            self.last_report = RefreshReport()
            return self.last_report

        report = runtime_refresh(
            global_path=self._global_path(),
            project_path=project_path,
        )
        self.last_report = report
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
        report = runtime_apply(fetched, resolved, project_path=project_path)
        self.last_report = report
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
        """Fetch OVERVIEW.md (or README fallback) for a marketplace-only package.

        Priority:
        1. ``notes`` — a bare filename inside the package directory, resolved
           against ``origin`` at ``install_spec``'s ref. Named by the author, so
           there is nothing to guess: the previous shape carried a *directory*
           and tried OVERVIEW.md then QUICKREF.md, which meant a page called
           anything else was unreachable and every miss cost a round trip.
        2. The module directory's OVERVIEW.md — derived from ``install_spec``,
           for a library that declares no ``notes``. Same convention the
           generated docs already follow.
        3. For a PyPI row (``install_spec`` pins ``==<version>``, no git URL):
           the same file — ``notes``, otherwise OVERVIEW.md — read from that
           release's wheel, whose URL comes from PyPI's JSON for the pinned
           version. Every published wheel carries the module directory, so this
           finds the page a git row would (#523).
        4. PyPI long_description fallback — only when the above yielded nothing
           and ``source == 'pypi'``.

        There is no branch-guessing heuristic any more. The previous one tried
        ``main`` then ``master`` against a URL derived from ``source_url``,
        which meant a repo using neither silently produced 404s; the ref now
        comes from ``install_spec``, or resolution returns None.

        All remote fetches go through the shared ``fetch_doc`` cache, keyed by
        ``pkg.name``, so a doc body survives a later offline lookup.
        """
        import asyncio
        import json
        from pathlib import Path

        from haywire.core.library.haybale_toml import module_of
        from haywire.core.marketstall.cache import fetch_doc, fetch_wheel_doc
        from haywire.core.marketstall.locate import module_dir_path, pinned_version, resolve_row_path

        def _first_reachable(urls: list) -> str | None:
            for url in urls:
                body = fetch_doc(url, pkg.name, cache_dir=cache_dir)
                if body:
                    return body
            return None

        # ── 1. The author's declared page, or the module dir's OVERVIEW.md ──
        docs_dir = module_dir_path(pkg)
        declared = f"{docs_dir}{pkg.notes}" if (docs_dir and pkg.notes) else ""
        default = f"{docs_dir}OVERVIEW.md" if docs_dir else ""
        for candidate_path in (declared, default):
            if not candidate_path:
                continue
            local = Path(candidate_path)
            if local.is_file():
                return local.read_text()
            url = resolve_row_path(pkg, candidate_path, form="raw")
            if url:
                content = await asyncio.to_thread(_first_reachable, [url])
                if content:
                    return content

        # ── 2. The same page from the pinned release's wheel ─────────────────
        version = pinned_version(pkg)
        if version:
            members = [f"{module_of(pkg.name)}/{name}" for name in (pkg.notes, "OVERVIEW.md") if name]
            release_url = f"https://pypi.org/pypi/{pkg.name}/{version}/json"
            release = await asyncio.to_thread(fetch_doc, release_url, pkg.name, cache_dir=cache_dir)
            wheel_url = _wheel_url(release) if release else None
            if wheel_url:
                content = await asyncio.to_thread(
                    fetch_wheel_doc, wheel_url, members, pkg.name, cache_dir=cache_dir
                )
                if content:
                    return content

        # ── 3. PyPI long_description fallback ────────────────────────────────
        if pkg.source == "pypi":
            url = f"https://pypi.org/pypi/{pkg.name}/json"
            body = await asyncio.to_thread(fetch_doc, url, pkg.name, cache_dir=cache_dir)
            if body:
                try:
                    return json.loads(body).get("info", {}).get("description") or None
                except Exception:
                    return None

        return None


def _wheel_url(release_json: str) -> str | None:
    """The first wheel's download URL in a PyPI release JSON, or None."""
    import json

    try:
        files = json.loads(release_json).get("urls", [])
    except ValueError:
        return None
    for entry in files:
        if entry.get("packagetype") == "bdist_wheel" and entry.get("url"):
            return str(entry["url"])
    return None
