---
status: current
doc_template: system-reference
scope: How the optional haybale-marketplace library is built — subscriptions, the refresh that turns them into a catalog, the files and cache it keeps, how conflicts are settled, install and uninstall into the running studio, the Library Browser's groups, recovery, and the commitments behind the model
see-also:
  - marketplace-canon.md
  - curated-marketplace.md
  - ../../reference/files/marketplace-toml.md
  - ../../reference/files/marketstall-toml.md
  - ../../architecture/library-system/library-system-arch.md
  - ../../guides/subscribing-to-marketplaces.md
---

# haybale-marketplace — Architecture

**`haybale-marketplace`** is the optional library that decides *which* libraries exist on
this machine: it lists what the user's subscriptions offer, installs and uninstalls
packages, and enables and disables libraries. What an installed library *contributes* is
the [library system](../../architecture/library-system/library-system-arch.md)'s job; the
two meet at one point, a rescan after each install or uninstall. The studio runs without
this library, and libraries already installed still load
([ADR 0001](../../adr/0001-haybale-marketplace-carveout.md)). What it ships and how it
registers is the [marketplace canon](marketplace-canon.md); the files it reads are
[`marketplace.toml`](../../reference/files/marketplace-toml.md) and
[`marketstall.toml`](../../reference/files/marketstall-toml.md).

## Parts

| Part | Responsibility |
|---|---|
| Marketplace runtime | `haywire.core.marketstall`: parses the files, adds a source, and refreshes in three phases: fetch (the only network step), resolve (pure), apply (the only write). |
| Global marketplace file | `~/.haywire/db/haybale_marketplace/marketplace.toml`: the user's subscriptions, `[[markets]]` (an aggregator) and `[[stalls]]` (one author's feed), each with its `preference` and `blocked` names. Created on first run with the official feed and the curated `stable` channel. |
| Project marketplace file | `<project>/.haywire/marketplace.toml`: the catalog the last refresh resolved (`[[caches]]`) and hand-written `[[heaps]]`. Local, never committed ([ADR 0096](../../adr/0096-a-projects-haywire-folder-is-local.md)). |
| Heaps | The project's libraries on disk, derived from its `pyproject.toml` on every read and shown as `local`. |
| HTTP cache | `~/.haywire/cache/`: each fetched body, kept until a fetch replaces it, served when a fetch fails. |
| `MarketplaceState` | The AppState the editors call for catalog data: the global file, the catalog, refresh and its last report. |
| `LibraryManager` | Install, uninstall, enable, disable and identity edits, published to the editors by `LibraryManagerState`. |
| Library Browser | The `ACTION`-slot list of libraries, grouped required, enabled, disabled and available, with Refresh, Add Source and Edit File, and each row's allowed verbs. |
| Library Overview editor | The `EDIT`-slot view of one library: identity, components, and its verbs. |

## The catalog

Add Source fetches what the user pastes and subscribes to it by its shape: a body listing
stalls is a market, a body of libraries only is a stall, anything else is refused. A pasted
block is saved as a file and subscribed by its `file://` URL, so it takes the same path as a
remote feed. A successful Add Source refreshes once. When the studio starts on a project
that has no cached feeds while the global file subscribes to some, the marketplace refreshes
once in the background: the studio does not wait for it, the Library Browser fills when it
ends, and a source it could not fetch shows as unavailable, as after a refresh the user ran.
Otherwise refresh runs only when the user asks.

A refresh fetches every subscription, reads each market **one level deep** (its stalls and
inline libraries, never its markets), then settles names offered twice, in order: a name a
subscription `blocked` is dropped, a heap of the same name shadows any remote one, a
subscription's `preference` names the winner, and otherwise the first source wins and the
collision is reported. Rows a source stopped offering are kept, marked stale. The result
replaces `[[caches]]`, and cache files no subscription names any more are deleted.

An install runs `uv pip install` of the row's `install_spec` into the studio's own
environment, with `haywire-core`, `haywire-studio` and `nicegui` pinned to their installed
versions, then rescans and enables, and records the dependency in the project's
`pyproject.toml`. Each install is a resolve of its own, so installing one library can
upgrade a package another one needed at an older version; only a set proven to install
together closes that ([curated marketplace](curated-marketplace.md)). An uninstall removes
that one distribution, never what it pulled in.

| Group in the Library Browser | Holds |
|---|---|
| Required | Installed and enabled, and either protected (the builtin library, the project's own) or named in another installed library's `linked_libraries`: it offers no verb. |
| Enabled | Every other enabled library. |
| Disabled | Installed and disabled. |
| Available | Catalog rows and heaps not installed. Stale rows show a red dot and, when not installed, a trash button. |

## Invariants

- **Haywire aggregates; it does not host.** No server, registry, vetting or ranking: an
  author publishes a file, a user subscribes to its URL, and the catalog is a view computed
  from one user's subscriptions. The official feed takes the same path as any other.
- **Two files, two questions.** Which feeds a person follows is global; what a project
  offers and resolved is the project's. Subscriptions never enter a project file.
- **Refresh is pull-only and the only network step.** Nothing polls; browsing, inspecting
  and installing work offline from the last refresh.
- **Resolution stops after one hop.** You trust who you follow, not everyone they follow.
- **Conflicts are settled where the user is asked.** Add Source asks when the new source
  claims a name already offered; the Refresh flow stops at its conflicts step when several
  libraries claim one name, and shows a choice made before so it can be changed. A refresh
  run without a user (after Add Source or a block, and the first after startup) never asks:
  it takes the `preference` and otherwise the first source. It finds the collision with the
  same identity policy, but only the Refresh flow shows it.
- **Soft signals inform; they do not act.** Unavailable feeds, stale rows and drift are
  shown, never resolved automatically.
- **An install never moves the framework.** A library that needs another framework version
  fails at uv's resolver instead of replacing the running studio's packages
  ([ADR 0106](../../adr/0106-a-marketplace-install-never-moves-the-framework.md)).
- **A library's enabled state belongs to the library system**, not to this library.

## What the Library Manager is not

- Not a registry: the library system owns the registries; the manager triggers a rescan.
- Not a publisher: producing a marketstall is [`haywire share`](../../architecture/sharing/share-pipeline-arch.md).
- Not a build tool: releases go through `/release` and CI ([publishing releases](../../reference/publish_releases.md)).
- Not a dependency resolver across feeds: a library's `linked_libraries` are not installed
  for it.
- Not a curator, a trusted namespace or a verifier: no source outranks another, two authors
  may publish one name and the user settles it, and nothing is signed or checked.
- Not a lockfile: reproducing an environment is the project's Python tooling's job.

## Recovery

Every file is plain TOML, and deleting one never loses an installed package: installation is
the environment's state, not the marketplace's. Smallest first, stopping once it works:
delete the project's `[[caches]]` (the next refresh rebuilds it); delete `~/.haywire/cache/`
(every source is fetched again); delete the project's `marketplace.toml` (only hand-written
heaps are lost); delete the global `marketplace.toml` (every subscription is lost, and the
defaults come back on the next start). A malformed global file stops a refresh and is
repaired with Edit File; a malformed `[[caches]]` is discarded and fetched again.

## Links

Decisions: [0001](../../adr/0001-haybale-marketplace-carveout.md),
[0096](../../adr/0096-a-projects-haywire-folder-is-local.md),
[0106](../../adr/0106-a-marketplace-install-never-moves-the-framework.md).
API: [`LibraryCatalogChanged`](../../reference/api/LibraryCatalogChanged.md),
[`BaseLibrary`](../../reference/api/BaseLibrary.md).
The runtime's contract is in the docstrings of `haywire.core.marketstall` (`refresh`,
`subscribe`, `cache`, `heaps`), the manager's in `LibraryManager`. The curated channels:
[curated marketplace](curated-marketplace.md).
