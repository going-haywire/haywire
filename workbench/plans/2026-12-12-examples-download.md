# Examples: download into the Examples volume, and Save as Example

| | |
|---|---|
| Status | draft 2026-12-12, waiting on the owner (questions below) |
| Issue | [#505](https://github.com/going-haywire/haywire/issues/505), branch `feat/examples-download` |
| Builds on | [#489](https://github.com/going-haywire/haywire/issues/489) / [#508](https://github.com/going-haywire/haywire/pull/508) ([plan](2026-12-12-library-index.md)): V3a, V4a, V5a, E6a decided there |

## Today (what #508 left)

- `IndexFile` ([index.py](../../packages/haywire-core/src/haywire/core/library/index.py)) has
  `version`, `source` (`origin`, `ref = v<version>`, `examples` = the folder in the repository,
  e.g. `examples/haybale-example/`) and `files` (path below that folder + size). The index ships
  in the wheel, so its `version` is the installed library's.
- `IndexExample.local_file()` looks in `<Examples>/<folder name>/<path>`, then in the open
  project; `url()` builds the blob URL through `resolve_host` (GitHub, GitLab).
  `HostProvider.raw_url(owner, repo, ref, path)` exists on both providers
  ([base.py:55](../../packages/haywire-core/src/haywire/core/marketstall/host_providers/base.py)).
  "Any host" therefore means any host a provider knows; an unknown host keeps today's state
  (no link, no download).
- Component Detail
  ([component_docs_editor.py:239](../../barn/haybale-studio/haybale_studio/editors/component_docs_editor.py))
  opens the file menu (*Load into Haystack*, …) for an example on disk, and a repository link for
  one that is not. haybale-studio cannot reach the haystack directly (*As built* in #489's plan).
- `NodeFactory.examples_using` returns `IndexExample`s but not their `IndexFile` (`files`,
  `version`); the download needs both.
- Save As for a graph is the haystack entry's ⋮ menu item *Save as…*
  ([haystack_editor.py:392](../../barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py)),
  through `open_graph_save_as_dialog`. There is no command id for it.
- `scan_examples` skips dotfiles, so a hidden marker never enters an index's `files`.
  `example_problems` ([examples.py](../../packages/haywire-core/src/haywire/core/library/examples.py))
  already tells what would not travel; `authoring_targets(..., workspace_root)` marks
  `is_project_library`.
- Migrated libraries may import no new internal name (ADR 0084, `tests/api/allowlist.py`).

## Slices

### S1: the downloader (core, no UI)

`haywire/core/library/example_download.py`:

- `download_plan(index: IndexFile) -> DownloadPlan | None`: the raw URL of each file
  (`raw_url(owner, repo, ref, source.examples + path)`), the total size, the target folder
  `<Examples>/<folder name>/`. `None` when origin, ref, examples or the host is missing.
- `download(plan, *, on_progress) -> DownloadResult`: fetches each URL through one patch point
  (`_urlopen`, as `marketstall/cache.py` does), checks each body's size against the index,
  writes into a staging folder, then swaps it in (Q4). Writes the marker and `.gitignore` (Q1, Q2).
- `read_marker(folder) -> ExampleMarker | None`; `needs_update(marker, index) -> bool`
  (marker version ≠ index version).
- `NodeFactory.examples_using` stays; an accessor `NodeFactory.index_of(example)` (or a field on
  `IndexExample`, Q7) hands the studio the `IndexFile`.

### S2: Component Detail

An example row's click, by state:

| On disk | Marker | Click |
|---|---|---|
| author's project copy | — | file menu, as today |
| downloaded | same version | file menu, as today |
| downloaded | other version | the file menu plus *Update examples* (Q5) |
| not here, plan exists | — | size confirm (Q3) → download → file menu at the click (Q6) |
| not here, no plan | — | repository link, as today |

The download runs off the event loop (`run.io_bound`); progress per file in one notification.

### S3: Save as Example

A menu item *Save as Example…* below *Save as…* in the haystack entry's ⋮ menu (haystack
members only, like *Save as…*). It opens a dialog (Q8): the library (the project's own
libraries from `authoring_targets(..., is_project_library)`, preselected when there is one) and
the name, saving to `<Examples>/<haybale-name>/<name>.haywire` with the existing overwrite
confirm. After the save, `read_example` + `example_problems` run on the file; any problem is
shown (Q9). Nothing happens without a project library: the item is disabled with a tooltip.

## Questions

**Q1. Marker file name and format** (reserved).
- a: `.haywire-examples.json`, hidden so the index never lists it:
  `{"schema": 1, "library", "version", "origin", "ref", "files": [paths]}`. The file list lets
  an update remove files the new release dropped.
- b: `.haywire-examples.toml` with the same fields.
- c: `haywire-examples.json`, visible (the index would then need to skip it by name).

Recommend **a**: JSON like the index; hidden matches `scan_examples`.

**Q2. `.gitignore` content.**
- a: `*`: the whole downloaded folder (and the `.gitignore` itself) stays out of the user's
  project repository.
- b: list the downloaded files only, so a graph the user adds there is tracked.

Recommend **a**: the folder belongs to the library, and an update overwrites it.

**Q3. The size confirm.**
- a: always `confirm_modal`: "Download the examples of haybale-image 0.6.11? 14 files, 2.1 MB,
  from github.com/going-haywire/haywire." Confirm label *Download*.
- b: download without asking below a size threshold (a new setting).

Recommend **a**: the issue asks for the size to be shown; no new setting.

**Q4. A raw URL fails** (HTTP error, timeout, size mismatch).
- a: all or nothing: download into `<Examples>/.<name>.part/`, swap it in only when every file
  arrived; otherwise remove the staging folder, keep any old folder untouched, and notify with
  the first failing file and the reason.
- b: keep what arrived and list what failed.

Recommend **a**: a half folder opens graphs with broken asset paths and no way to tell.

**Q5. "Update examples" for a version mismatch.**
- a: the file menu opens as for any local example; Component Detail's row carries an
  *Update examples* icon action (and the caption "examples of 0.6.10, library 0.6.11"); clicking
  it confirms with `confirm_modal(danger=True)`: "Replace the examples of haybale-image 0.6.10
  with 0.6.11? Changes you made to them are lost." Then as Q4 a (files of the old marker that
  the new release dropped are removed; files the user added are kept).
- b: the click itself confirms the update first, with *Update* / *Open as is*.

Recommend **a**: opening the old example stays one click; the update is explicit.

**Q6. Opening after the download.**
- a: the file menu opens at the click once the download is done (*Load into Haystack*), the
  route a local example already takes; no new name.
- b: load straight into the haystack: needs a new signal or surface haybale-studio can raise
  (reserved new name; overlaps #507).

Recommend **a** now, **b** with #507. (The acceptance's "opens in the haystack" then means one
more click; say if that is not acceptable.)

**Q7. How haybale-studio and haybale-haystack reach the new core code** (ADR 0084, reserved).
- a: through objects they already get: `IndexExample` gains `download_plan()`,
  `marker()`, `needs_update()` methods; `download` is a method of the plan. Save as Example
  needs `read_example` / `example_problems` / `EXAMPLES_KEY`: those enter the Author API
  (`haywire.api`).
- b: add the new names to both libraries' allowlists.

Recommend **a**: the allowlist only shrinks.

**Q8. The Save as Example dialog.**
- a: a new small dialog: a library select (hidden when there is one) and a name field
  (`<name>.haywire`, prefilled from the graph's name), the target path shown below, live.
- b: `pick_modal` for the library, then the existing `save_as_modal` prefilled with
  `examples/<haybale-name>/<name>.haywire` (path editable, so it can leave the folder).

Recommend **a**: one step, and the path cannot leave the library's folder.

**Q9. Paths that won't travel.**
- a: check after the save; problems (and E4: libraries the library does not depend on) in an
  `info_modal` with one line each; the file stays.
- b: check before writing (serialize, check, confirm *Save anyway*).

Recommend **a**: it reuses `read_example` on the file, the same check preflight runs.

**Q10. The LFS-pointer gap.**
- a: the size check (Q4) catches it; a body starting with `version https://git-lfs` is named
  in the failure: "assets/clip.mp4 is stored in Git LFS, which a raw URL does not serve". The
  download fails as a whole.
- b: as a, but skip LFS files and keep the rest (with a warning).
- c: fetch LFS files from the host's media URL (GitHub `media.githubusercontent.com`): a new
  provider method per host.

Recommend **a**: honest and simple; c later if a library needs LFS.

## Tests (coding standards §V)

- Downloader (network faked at `_urlopen`): plan URLs and size, files land under
  `<Examples>/<name>/` with marker and `.gitignore`; a failing URL or a size mismatch leaves the
  old folder untouched and no staging folder; an LFS pointer is named; update replaces files and
  drops the ones the release removed; `needs_update`; unknown host → no plan.
- Component Detail (UI harness): a not-local example shows the size confirm; confirm downloads
  and opens the file menu; a mismatched marker shows *Update examples*.
- Save as Example: library preselected when there is one; saves to the right path; a
  project-volume path is reported.

## Docs (doc-authoring.md)

- `docs/reference/files/library-index.md`: the download, the marker, the LFS gap.
- `docs/architecture/volumes/volumes-arch.md`: what the Examples volume holds after a download.
- `docs/haybale/haybale-canon.md` (*how a library ships examples*): Save as Example.
- Glossary if a new term appears (none planned).

## Live check

In the worktree's studio: delete `<Examples>/haybale-example/` in a scratch project, click
`path_demo.haywire` in Component Detail of a haybale-example node → size confirm → download →
file menu → *Load into Haystack* → the swatch resolves. Edit the marker's version → *Update
examples* → confirm → replaced. Save as Example from a project with one library → path and
warning for a project-volume path. Table in the PR body.
