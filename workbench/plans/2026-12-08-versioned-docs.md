# Versioned docs: one docs version per release, with mike

| | |
|---|---|
| Status | landed; decided 2026-12-08 (1a 2a 3c 4a 6a 7a; 10a: no fork test, 5c; 11a: `latest` stays a copy); the one-off deletion of the unversioned pages (3c) is the owner's, steps in #439 |
| Landed in | [#439](https://github.com/going-haywire/haywire/pull/439), [How the docs are built and published](../../docs/reference/docs-pipeline.md#versions), `overrides/main.html`, `.github/workflows/docs.yml`, `.github/workflows/publish.yml` (`deploy-docs`) |

Owner decision 1a (2026-12-07, in the `feat/ui-scenes-bake` thread): a design doc and a test
deploy on a fork come before any change. Owner decision 10a (2026-12-08): no fork test. The
feed and the picker are settled locally (*Evidence*); the one point only GitHub Pages could
show, whether it serves a git symlink, no longer matters once `latest` is a copy (5c). This
branch changes neither `mkdocs.yml` nor a workflow; the implementation follows the decisions below. The publish workflows stay as they
are for the wheel (#421, 1a); a separate docs job in `publish.yml` appears here only as an
option.

## What readers get

Today the site at `https://going-haywire.github.io/haywire/docs/` is `master`, rebuilt on every
merge. A user of release 0.6 reads pages that may describe features the release lacks, and the
pictures the haywire-core wheel links to (#421) change under it.

With versions, the header carries a version picker:

- `latest`: the newest release (the default; `/docs/` forwards to it);
- `0.7`, `0.6`, …: one copy per release line, frozen once the next line starts;
- `dev`: `master`, as today's site is.

## The tool

**mike**, enabled by `extra.version.provider: mike` in `mkdocs.yml`
([Material: versioning](https://squidfunk.github.io/mkdocs-material/setup/setting-up-versioning/)).
mike builds the site and commits it into a folder per version on `gh-pages`, keeps
`versions.json` (the list the picker reads) and stores aliases such as `latest`.

Two packages, one layout:

| Site generator | mike package | Pinned as |
|---|---|---|
| MkDocs 1.6 + Material (today, until the Zensical move; docs-quality plan, decided 2026-12-05) | `mike==2.2.0` from PyPI | a dev dependency |
| Zensical (after the move) | Zensical's fork, `2.2.0+zensical-0.1.0` ([Zensical: mike](https://zensical.org/docs/compatibility/mkdocs/mike/)) | `mike @ git+https://github.com/squidfunk/mike.git@2d4ad799442f4592db8ad53b179bfb33db8c69ac` |

The fork is **not** a drop-in for today: it runs `zensical build`, reads `zensical.toml` or
`mkdocs.yml` through Zensical and depends on `zensical>=0.0.30` (its `utils.py`). So we use
PyPI mike now and swap the package in the Zensical PR. The branch layout and `versions.json`
are the same for both: a version deployed by the fork onto a branch PyPI mike wrote lands
beside the older versions and takes over `latest` (evidence 3). Zensical keeps the fork "until
Zensical provides native versioning support", so a later move to that is likely.

## The branch, afterwards

```
gh-pages/
  .nojekyll
  marketplace.toml, stalls/        ← the feed, unchanged (deploy-marketstall in publish.yml)
  docs/
    index.html                     → forwards to latest/          (mike set-default)
    versions.json                  ← the picker's list
    dev/                           ← master, every merge
    0.6/                           ← release line 0.6, rewritten by each 0.6.x release
    latest/                        ← a copy of 0.6/                (decision 5c)
    use/, guides/, …               ← today's unversioned pages (decision 3)
```

mike writes only `docs/<version>/`, `docs/<alias>`, `docs/versions.json` and, on `set-default`,
`docs/index.html`. Everything else on the branch stays (evidence 1).

## Evidence

### Local (2026-12-07)

[`workbench/playground/versioned-docs/run_local.sh`](../playground/versioned-docs/run_local.sh)
seeds a bare repository whose `gh-pages` holds `.nojekyll`, `marketplace.toml`,
`stalls/haywire.toml`, `docs/index.html` and `docs/use/first-graph/index.html` (today's shape),
then runs `mike deploy --deploy-prefix docs --push --update-aliases 0.6 latest`,
`mike deploy … dev` and `mike set-default … latest` from a two-page Material site with
`extra.version.provider: mike` and today's `site_url`.

1. **The feed survives.** With PyPI mike 2.2.0 + MkDocs 1.6.1 + Material 9.7.6 and with the
   fork + Zensical 0.1.5, alias types `symlink`, `redirect` and `copy`: `marketplace.toml`,
   `stalls/haywire.toml` and `.nojekyll` are unchanged after every deploy. So are today's
   unversioned pages (`docs/use/first-graph/index.html` still reads `old-page`).
2. **Alias storage in git:** `symlink` stores `docs/latest` as a git symlink (mode `120000`);
   `redirect` writes a forwarding page per page (`docs/latest/use/first-graph/index.html` →
   `../../../0.6/use/first-graph/`, `<meta http-equiv="refresh">` plus script); `copy` writes a
   full second tree. `set-default` writes `docs/index.html` forwarding to `latest/`.
3. **The two mike packages share one branch.** On the branch PyPI mike wrote (`0.6` + `latest`,
   `dev`), the fork deployed `0.7 latest`: `versions.json` became `dev`, `0.7 [latest]`, `0.6`,
   and the commit log shows "with MkDocs 1.6.1 and mike 2.2.0" then "with Zensical 0.1.5 and
   mike 2.2.0+zensical-0.1.0".
4. **Canonical URLs carry the version** in both builds:
   `<link rel="canonical" href="…/docs/0.6/use/first-graph/">`, and the same in each version's
   `sitemap.xml`. `site_url` stays `…/docs/`.
5. **The version picker works** (2026-12-08). The branch of the `copy` run, checked out and
   served with `python3 -m http.server` under `/haywire/`, driven by Chromium through
   [`picker.py`](../playground/versioned-docs/picker.py): `/haywire/docs/` forwards to
   `latest/`; on `0.6/use/first-graph/` the picker shows `0.6` and lists `dev` and `0.6`;
   choosing `dev` opens `dev/use/first-graph/` (same page); `latest/use/first-graph/` shows
   `0.6`. The picker is Material's script reading `versions.json`, so any static host
   behaves alike; Pages adds nothing to check.

### Today's live branch (read only, 2026-12-07)

Pages builds `going-haywire/haywire` from `gh-pages` `/` with `build_type: legacy` and a
`.nojekyll`. `docs/` also holds folders no current build writes (`plans/`, `superpowers/`,
`trim-docs-benchmark/`, `trim-docs-manifest/`, `docstring-cleanup-notes/`): `keep_files: true`
never deletes. The versioned deploy would not delete them either (evidence 1); see
*Implementation*.

### No fork test (decision 10a)

The brief planned a test deploy on a fork for three points. The feed (evidence 1) depends only
on what mike commits, which the local branch shows; the picker (evidence 5) is static files any
server shows alike. Only "does Pages serve a git symlink" needs Pages itself, and with `latest`
stored as a copy (5c) nothing depends on it. The first real deploy is the implementation's
first release, watched on the live site.

## Decisions

### 1. Granularity — decided: a (2026-12-08)

- **a) One version per minor** (`0.6`): each patch release rewrites it; its picker title is the
  patch (`--title 0.6.11`), so a reader sees which release it describes.
- b) One per patch (`0.6.10`, `0.6.11`, …): the picker grows by one entry per release (ten so
  far on 0.6) and adjacent entries barely differ.

Recommended **a**: patches don't change what the docs describe often enough to keep apart.

### 2. Who deploys — decided: a (2026-12-08)

Three jobs would write `gh-pages`: `docs.yml` (`dev`), the release's docs job (`0.x` +
`latest`) and `deploy-marketstall` (the feed). The release's docs build needs the studio
pictures, so it runs the scene generator (Chromium, `ubuntu-24.04`) in its own job; the wheel
jobs stay as they are (#421, 1a).

- **a) `docs.yml` deploys `dev`; a job `deploy-docs` in `publish.yml`, `needs: deploy-marketstall`,
  deploys `0.x` and moves `latest`.** The two release writers can't overlap (the `needs`). Every
  writer retries a rejected push (fetch `gh-pages`, deploy again, push; up to three tries),
  which also closes #400.
- b) As a, but all three writers share one concurrency group instead of the retry. GitHub
  keeps one pending run per group and cancels the older pending one whatever
  `cancel-in-progress` says, so a `docs.yml` run queued behind the release can drop a pending
  release job: the reason `publish.yml` stayed out of `deploy-docs` (#396, owner 1a; #400).
- c) `docs.yml` deploys everything: on a release merge it also deploys `0.x` + `latest`
  (asking `scripts/release_plan.py`). One docs writer, no job in `publish.yml`; but it publishes
  before the test gate and the tag pass, and its `cancel-in-progress: true` lets the next merge
  cancel a release's docs.

Recommended **a**: it keeps release writes in order without the pending-run trap.

### 3. Old links — decided: c (2026-12-08)

Today's addresses (`/docs/use/first-graph/`) become `/docs/latest/use/first-graph/`. mike leaves
the old pages where they are (evidence 1); `set-default` replaces only `docs/index.html`.

- **a) Forwarding pages:** the release's docs job writes, at each unversioned address of a page
  in `latest`, a page forwarding to `latest/<path>/` (mike's redirect template). Shared links
  and search results keep working, and `/docs/<path>/` becomes a stable "newest release"
  address.
- b) Leave them stale: they keep today's content, without a picker, and drift further.
- c) Delete them: old links 404.

Recommended **a**: no broken links, and it costs one step in a job we add anyway.

The owner chose **c**. Old links include two in the share wizard's code, so released studios
(up to 0.6.x) link to pages that will 404:
[`preconditions.py`](https://github.com/going-haywire/haywire/blob/master/packages/haywire-core/src/haywire/core/publishing/pipeline/steps/preconditions.py)
`RENAME_GUIDE_URL` (`…/docs/guides/rename-library/`) and the git-requirements link
(`…/docs/guides/sharing-libraries/#41-git-requirements`); the README's two deep links (on PyPI
too) likewise. The implementation points these at `/docs/latest/…`. Links to `/docs/` itself
(README, issue template, `documentation_url` in haybale-graph-editor's `haybale.toml`) keep
working through `set-default`.

### 4. Pages that only make sense for `master` — decided: a (2026-12-08)

Pages that describe how we work on Haywire, not what a release does: every page in
`collaboration/` except the two Build pages (`share-an-update.md`, `rename-then-share.md`),
`guides/development.md`, `reference/publish_releases.md`, `reference/coding-standards.md`,
`reference/design-guide.md` and `reference/doc-authoring.md`. A contributor works on
`master`; under `0.6` and even `latest` these pages lag it. Only 8 of them carry
`serve: developer`, so that flag can't select them: each gets a front-matter marker of its own
(e.g. `version: dev`), and `doc-authoring.md` says when a page takes it.

- **a) Banner on old versions, plus a note on developer pages:** Material's `outdated` block
  (a `theme.custom_dir` override) on every version other than `latest`; and on each marked
  page in a released version, `latest` included, a note "how we work today: read this page under
  `dev`", linking `dev/<same path>`.
- b) Only the outdated-version banner: contributors reading `latest` still get last
  release's workflow.
- c) Leave the Develop pages out of released versions: the nav and `--strict` links from
  other pages break, and the build differs per target.

Recommended **a**: two small template overrides; nothing differs per build.

### 5. Alias storage — decided: c (2026-12-08, with 10a)

- a) `symlink` (mike's default): smallest; works only if Pages serves git symlinks under the
  legacy build, which only a deploy to Pages could show.
- b) `redirect`: works on any host, but `latest/…` forwards to `0.6/…`, so links people copy
  name a version and go stale.
- **c) `copy`**: the URL stays `latest/…`; the branch holds one more site copy (rewritten each
  release, not accumulated). Works on any host.

Confirmed with 11a (2026-12-08), against b: with a forward the address bar shows `0.6/…`, so
every link a reader copies names a release and shows old pages once the next ships; with the
copy a shared link stays `latest/…`. The cost is small: git stores the copied files once
(identical blobs), only the published site doubles. Search engines see `0.6/…` either way (each
page's canonical link, evidence 4); mike's `canonical_version: latest` would change that and
is left for the implementation.

### 6. The bake's picture links — decided: a (2026-12-08)

#421 points the wheel's picture links at `site_url` + `images/…`, i.e. `/docs/images/…`. With
versions that path is no longer written.

- **a) The bake inserts the release line:** `bake_docs.py --version v0.6.11` writes
  `…/docs/0.6/images/scenes/x.png`, so a wheel shows the pictures of its own release.
- b) Point at `latest/`: older wheels show newer pictures.
- c) Leave `/docs/images/…`: wheels show the last unversioned pictures forever.

Recommended **a**: the bake already takes the version; that closes the stale-picture gap.

### 7. Older releases — decided: a (2026-12-08)

- **a) Start at the next release**: the first deploy writes `0.6` (if the next release is
  0.6.x) and `latest`; `dev` comes with the first merge after the change.
- b) Also build older tags: they have no studio pictures and an older pipeline; little gain.

Recommended **a**.

Decided: 1 a · 2 a · 3 c · 4 a · 5 c · 6 a · 7 a.

## Implementation (one PR, after the decisions)

- `pyproject.toml`: `mike==2.2.0` as a dev dependency.
- `mkdocs.yml`: `extra.version.provider: mike`, `default: latest`; `theme.custom_dir` with the
  outdated banner and the note on marked pages (4a); the marker in those pages' front matter
  and in `doc-authoring.md`.
- `docs.yml`: fetch `gh-pages`, `mike deploy --deploy-prefix docs --push dev` (replacing the
  peaceiris step), with the retry; commits as `github-actions[bot]`.
- `publish.yml`: job `deploy-docs` (`needs: deploy-marketstall`, `ubuntu-24.04`): generate the
  references (`--version`), the pictures, `mike deploy --deploy-prefix docs --push
  --update-aliases --alias-type copy --title <patch> <minor> latest`, `set-default latest`,
  the retry. `deploy-marketstall` gets the retry too. The wheel jobs stay as they are.
- `scripts/bake_docs.py`: the release line in picture URLs (6a), with tests.
- The first versioned release deletes every unversioned page under `docs/` on `gh-pages` (3c):
  today's site and the leftover folders (*Today's live branch*), keeping only what mike owns
  (`index.html`, `versions.json`, the version folders).
- The links that name an unversioned page move to `/docs/latest/…`: the two in
  `preconditions.py` and the README's deep links (3c).
- The Reference page on the docs pipeline (written now by `docs/docs-pipeline-reference`)
  gains the versions; `docs/reference/publish_releases.md` the new job.

## Not in this design

- The Zensical move itself (docs-quality plan); it swaps only the mike package here.
- Farmhand's `farmhand://docs/` channel: it serves the wheel's baked pages, which belong to the
  installed release already; only their picture links change (6).
