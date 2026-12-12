# Examples: download from the Library Overview, and Save as Example

| | |
|---|---|
| Status | draft 2026-12-12; decided D1–D5 below, waiting on Q1–Q7 and "go" |
| Issue | [#505](https://github.com/going-haywire/haywire/issues/505), branch `feat/examples-download` |
| Builds on | [#489](https://github.com/going-haywire/haywire/issues/489) / [#508](https://github.com/going-haywire/haywire/pull/508) ([plan](2026-12-12-library-index.md)) |
| Related | [#507](https://github.com/going-haywire/haywire/issues/507) gets the Examples volume's location (D1) |

## Today (what #508 left)

- `IndexFile` ([index.py](../../packages/haywire-core/src/haywire/core/library/index.py)) has
  `version`, `source` (`origin`, `ref = v<version>`, `examples` = the folder in the repository,
  e.g. `examples/haybale-example/`) and `files` (path below that folder, size). It ships in the
  wheel: its `version` is the installed library's.
- `HostProvider.raw_url(owner, repo, ref, path)` exists for GitHub and GitLab
  ([base.py:55](../../packages/haywire-core/src/haywire/core/marketstall/host_providers/base.py)).
  A host without a provider gets no download.
- Component Detail lists examples from the wheel's index (`NodeFactory.examples_using`,
  [factory.py:253](../../packages/haywire-core/src/haywire/core/node/factory.py)); one not on disk
  shows "Not on this machine" and a repository link
  ([component_docs_editor.py:239](../../barn/haybale-studio/haybale_studio/editors/component_docs_editor.py)).
- The Library Overview
  ([library_overview_editor.py](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py))
  shows `examples_path` as a metadata row (line 188).
- `scan_examples` / `read_example`
  ([examples.py](../../packages/haywire-core/src/haywire/core/library/examples.py)) read graphs
  without loading them and skip dotfiles; `example_problems` tells what would not travel.
- Save As for a graph is the haystack entry's ⋮ item *Save as…*
  ([haystack_editor.py:392](../../barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py)).
- Migrated libraries may import no new internal name (ADR 0084, `tests/api/allowlist.py`).

## Decided

| # | Decision |
|---|---|
| D1 a | The Examples volume gets a per-project location: `<project>/examples` by default, or a folder the user picks, so one central folder can serve every project. Downloads go where the volume points. The location itself is #507's; this PR downloads to wherever the volume resolves. |
| D2 a | Each downloaded library folder holds a hidden stamp with the version and the downloaded files. A download refuses when the stamp is newer, replaces an older one after a confirm, does nothing on the same version. A folder without a stamp is an author's own and is never written over. |
| D3 a | An example whose stamp is newer than the installed library shows "made for 0.6.12, this project has 0.6.11" in Component Detail and still opens. |
| D4 b | Component Detail lists the examples on disk, read from the files (`read_example`), not from the wheel's index: the installed libraries' folders of the Examples volume, plus the author's own `examples_path`. Kept per folder, read again when the folder changes. No row for an example not on disk, no repository link. |
| D4.1 a | Only the folders of libraries installed in this project. |
| D5 a | This PR: downloader + stamp, the Library Overview's *Examples* section, Component Detail from disk, Save as Example. The volume's location: #507. |
| — | Save as Example writes into the library's own `examples_path` (`<project>/examples/<haybale-name>/`), not wherever the volume points (stated, no objection). |

## Slices

### S1: downloader (core, no UI)

`haywire/core/library/example_download.py`:

- `download_plan(index) -> DownloadPlan | None`: each file's raw URL
  (`raw_url(owner, repo, ref, source.examples + path)`), the total size, the target
  `<Examples>/<haybale-name>/`. `None` without origin, ref, examples or a known host.
- `read_stamp(folder)`; `stamp_state(folder, version)`: none / author's (no stamp, files present) /
  older / same / newer.
- `download(plan, on_progress)`: refuses per D2; fetches through one patch point (`_urlopen`,
  as `marketstall/cache.py`), checks each size against the index, stages then swaps (Q3); writes
  the stamp and `.gitignore` (Q1); removes files of the old stamp the new release dropped, keeps
  files the user added.

### S2: Library Overview, *Examples* section (haybale-marketplace)

For an installed library whose index lists files: "14 files · 2.1 MB · into
`<Examples>/haybale-image/`" and one action by stamp state: *Download* / *Update (0.6.10 →
0.6.11)* (confirm, Q2) / "Up to date" / "Newer examples (0.6.12) already there" /
"Your own examples" (author's folder, no action). Progress in one notification; runs off the
event loop.

### S3: Component Detail from disk (haybale-studio)

`NodeFactory.examples_using` reads the folders of D4/D4.1 with `scan_examples` (cached per
folder by its modification time) instead of the index's `examples`. The row opens the file
menu as today (*Load into Haystack*); D3's caption when the stamp is newer. The
"Not on this machine" row and `IndexExample.url()` go.

### S4: Save as Example (haybale-haystack)

*Save as Example…* below *Save as…* in the haystack entry's ⋮ menu (haystack members only).
Dialog (Q5): the project's own libraries (`authoring_targets(..., is_project_library)`),
preselected when there is one, and a name; saves to `<examples_path>/<name>.haywire` with the
existing overwrite confirm; then `read_example` + `example_problems` on the file (Q6).
Disabled with a tooltip when the project has no library of its own.

## Open questions

**Q1. `.gitignore` in a downloaded folder.** a: `*` (the folder and the file itself stay out of
the project's repository) · b: the downloaded files only. → **a**: the folder belongs to the
library and an update rewrites it.

**Q2. The confirms.** a: *Download* asks with the size ("Download the examples of
haybale-image 0.6.11? 14 files, 2.1 MB, from github.com/going-haywire/haywire"); *Update* asks
in red ("Replace the examples of haybale-image 0.6.10 with 0.6.11? Changes you made to them are
lost.") · b: *Download* without asking (the size is already on the section), *Update* asks.
→ **b**: the section already shows the size before the click; only the overwrite loses anything.

**Q3. A raw URL fails** (HTTP error, timeout, size mismatch). a: all or nothing: stage into a
hidden folder, swap in only when every file arrived, otherwise keep the old folder and name the
failing file · b: keep what arrived, list what failed. → **a**: a half folder opens graphs with
broken asset paths.

**Q4. How haybale-marketplace, -studio and -haystack reach the new core code** (ADR 0084).
a: the names enter the Author API (`haywire.api`): `download_plan`, `read_stamp`/`stamp_state`,
`download`, plus `read_example`, `example_problems` for Save as Example · b: add them to each
library's allowlist. → **a**: the allowlists only shrink.

**Q5. The Save as Example dialog.** a: one small dialog: library select (hidden with one
library) and name, the target path shown live · b: pick the library, then the existing Save As
dialog with an editable path. → **a**: one step; the path cannot leave the library's folder.

**Q6. Paths that won't travel.** a: check after the save, list problems (and libraries the
library does not depend on) in an info dialog; the file stays · b: check before writing,
*Save anyway*. → **a**: the same check the share preflight runs, on the saved file.

**Q7. Git LFS files** (a raw URL serves the pointer). a: the size check catches it; the failure
names the file as stored in Git LFS; nothing is written (Q3 a) · b: skip LFS files, keep the
rest, warn · c: fetch from the host's LFS media URL (a provider method per host). → **a**; c when
a library needs it.

Stamp name and fields (reserved): `.haywire-examples.json`,
`{"schema": 1, "library": "haybale-image", "version": "0.6.11", "files": ["assets/clip.mp4", …]}`.

## Tests (coding standards §V)

- Downloader (network faked at `_urlopen`): URLs and size from an index; files, stamp and
  `.gitignore` land; a newer stamp refuses, the same version does nothing, an older one is
  replaced and dropped files removed, added files kept; a folder without a stamp is never
  written; a failing URL or size mismatch leaves the old folder and no staging folder; an LFS
  pointer is named; unknown host → no plan.
- Component Detail: lists an example on disk, none for an index-only one; a newer stamp shows
  the caption; a library not installed is skipped; a new file appears after the folder changes.
- Library Overview: each stamp state shows its action; *Update* confirms.
- Save as Example: one library preselected; saves into `examples_path`; a project-volume path
  is reported.

## Docs (doc-authoring.md)

- `docs/reference/files/library-index.md`: `files` feeds the download; the stamp; the LFS gap.
- `docs/architecture/volumes/volumes-arch.md`: what the Examples volume holds after a download.
- `docs/haybale/haybale-canon.md` (*how a library ships examples*): Save as Example.
- `docs/haybale/marketplace/marketplace-canon.md`: the *Examples* section.
- Glossary *Example*: on disk, downloaded from the Library Overview.

## Live check

In the worktree's studio, a scratch project: Library Overview of haybale-example → *Download* →
Component Detail of its node lists `path_demo.haywire` → *Load into Haystack* → the swatch
resolves. Edit the stamp's version down → *Update* → confirm → replaced. Save as Example in a
project with one library → path, and the warning for a project-volume path. Table in the PR body.
