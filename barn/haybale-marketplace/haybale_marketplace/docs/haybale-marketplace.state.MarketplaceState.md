# Marketplace State

Owns marketplace orchestration for the studio library.

Owns marketplace orchestration for the studio library.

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
