---
status: current
doc_template: system-reference
scope: The engine behind haywire share and the Share editor — its steps, the check-then-apply split, collecting every decision before one write, the three ways a run can fail, publishing only from the default branch or through a release PR, release state, and the commands beside it
see-also:
  - ../../guides/sharing-libraries.md
  - ../../haybale/metadata-flow.md
  - ../../reference/glossary.md
---

# Share Pipeline — Architecture

The **share pipeline** publishes a project: every library under its `barn/` at one version,
one commit, one tag and one `marketstall.toml` that consumers subscribe to
([ADR 0023](../../adr/0023-project-scoped-lockstep-sharing.md)). One engine,
`SharePipeline` in `haywire.core.publishing`, serves every caller: the
[`haywire share`](../../reference/cli/share.md) command and the Share editor of
`haybale-share` drive the same steps in the same order. How an author publishes is the
[sharing guide](../../guides/sharing-libraries.md).

## Parts

| Part | Responsibility |
|---|---|
| Preconditions | Everything needed to publish, checked before anything is written; stop at the first failure, and offer a fix in place where one is mechanical. |
| Drift detection | What each library's source imports against what its manifest declares. Pure: it writes nothing, and `haywire deps check` runs the same detection. |
| Dependency decisions | Every write to a library's `[project] dependencies` and `linked_libraries`, each touching only the entries it owns. |
| Version bump | The new version written to every library at once, the tag checked free first, the lock refreshed. |
| Docs | Every library's generated docs, in a subprocess so the running studio's library system is never replaced. |
| Marketstall and commit | `marketstall.toml` rebuilt in full, every URL pinned to the new tag; exactly the files the run wrote are committed, then tagged. |
| Push | Verified with a dry run before the commit, then the commit and tag pushed. |
| Release state | Whether this checkout is already released, released but not pushed, or waiting on a release PR, from git and one marker file in `.git/`. |
| Callers | `haywire share` (non-interactive, with `--dry-run`, `--pr` and `--resume`) and the Share editor's three screens: Preflight, Review, Publish. |

## Invariants

- Each step checks or plans without writing before it applies. A caller collects every
  dependency decision first and writes them in one pass, so a run abandoned before that
  leaves the tree as it found it, and "keep them" is an answer that writes nothing.
- A run starts from a clean working tree. A failed write before the commit is undone by
  reverting the whole tree; once the commit exists it is never reverted, and the run is
  finished with `--resume`. Each caller says which of these happened.
- Only an undeclared import blocks publishing: it is the one state that breaks a consumer's
  install. Unused declarations and a floor below the installed version are reported and
  left to the author; a floor is never raised for them
  ([ADR 0095](../../adr/0095-a-dependency-floor-is-the-oldest-version-known-to-work.md)).
  An imported Haywire library missing from `linked_libraries` is added without asking,
  since it is provably true.
- Every requirement must have a PyPI release that satisfies it, so no floor points at
  unreleased code ([ADR 0087](../../adr/0087-releases-are-batched-and-a-librarys-dependency-floor-guards-its-release.md)).
- A release commits and tags only from the remote's default branch, never from a detached
  `HEAD`, with no bypass. Release-PR mode (`--pr`), for a repository whose default branch
  takes only pull requests, puts the commit on a `release/v<version>` branch instead and
  tags nothing; once the PR is merged, `--resume` tags the merged commit
  ([ADR 0088](../../adr/0088-a-release-is-the-merge-of-a-release-pr-and-ci-tags-it.md)).
- The marketstall is rebuilt from every library each time, never patched, and pins every
  URL to the release's tag.
- Publishing reloads nothing: a library reads its version from `haybale.toml` when it is
  next imported.

## Beside the pipeline

`haywire deps check` reports drift without git, versions or the marketstall, and exits
non-zero on an undeclared import. `haywire docs --all` regenerates the library docs; CI
runs it on every pull request and fails when the committed docs differ from what it
generates.

## Links

Decisions: [0023](../../adr/0023-project-scoped-lockstep-sharing.md),
[0025](../../adr/0025-haybale-toml-is-canon.md),
[0087](../../adr/0087-releases-are-batched-and-a-librarys-dependency-floor-guards-its-release.md),
[0088](../../adr/0088-a-release-is-the-merge-of-a-release-pr-and-ci-tags-it.md),
[0095](../../adr/0095-a-dependency-floor-is-the-oldest-version-known-to-work.md).
CLI: [`haywire share`](../../reference/cli/share.md),
[`haywire deps`](../../reference/cli/deps.md),
[`haywire docs`](../../reference/cli/docs.md).
The engine's contract is in the docstrings of `SharePipeline` and its step modules
(`haywire.core.publishing.pipeline`); the file formats are
[`marketstall.toml`](../../reference/files/marketstall-toml.md) and the
[metadata flow](../../haybale/metadata-flow.md).
