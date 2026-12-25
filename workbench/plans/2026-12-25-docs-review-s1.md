# Docs review editor, S1: read

| | |
|---|---|
| Status | planned 2026-12-25; decisions answered (1 a, 2 a); landed 2026-12-25 in [PR-3 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/3), merge [876a45a](https://github.com/going-haywire/haybale-docs-review/commit/876a45abcbc01a79e78eebbb5384f5217c15db3a), live check passed in round 3; S1 marked in the design's *Slices* table |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S1 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S1; round 1, 3 a and 4 a; round 2, 17.1 a, 17.2 a, 18.1 a, 18.2 a and 21 a |
| Branch | going-haywire/haybale-docs-review `feat/s1-read` (the code); core `docs/review-s1` (this plan and the design's table) |

**Goal.** In a studio whose checkout has a `mkdocs.yml`, the person opens the docs menu in
ACTION, picks a page, and reads it in a tab of EDIT: rendered as the site renders it, block by
block, each block with its source lines. A studio without the library runs as before. Nothing
writes: comments (S2), the agent's tools (S3), editing and the file watch (S4) and drag and
drop (S5) are later slices.

**Decided before this plan** (the design, every round, and S0): the names, classes, slots,
tiers, states and signals; plans in core, code in going-haywire/haybale-docs-review (22.1 a);
no haybale-agents dependency before S7 (22.2 a); not in the marketplace (1 c). The spikes in
[`workbench/playground/docs-review/`](../playground/docs-review/) are the starting point for
the block map and the reading of `mkdocs.yml`.

**Checked for this plan** (2026-12-25, core at e7f0eb35a): `mkdocs.yml` read with ruamel.yaml
and a constructor of the library's own for `!!python/name:`, with no mkdocs, renders all
**197 of 197** hand-written pages block by block exactly as whole, as the spike did with
mkdocs' loader: median 10 blocks a page, the slowest page 333 ms block by block.

## What S1 builds

### The library

- **Dependencies:** `markdown`, `pymdown-extensions`, `markdown-it-py` and `ruamel.yaml`, each
  with a floor at the version tested (CS-I5), and `haybale-studio`, which the design's *What it
  is* names (decision 1). Nothing else: Pygments comes with NiceGUI, and the library uses it
  only through `pymdownx.highlight`. `pymdown-extensions` needs 10.21.2: library CI's floors job
  found that 10.21.0 breaks highlighting with Pygments 2.20.
- **`haybale.toml`:** label *Docs Review*, a description and tags; `linked_libraries` stays
  empty, since the library imports no other library.
- **Layout:** `states/docs_site_state.py`, `editors/docs_menu_editor.py`,
  `editors/docs_page_editor.py`, `signals.py`, and the plain modules that read the site in
  `docsite/` (`config.py`, `nav.py`, `blocks.py`, `page.py`), outside the folders the library
  registers.

### Reading the site: `DocsSiteState`

An `AppState` (18.1 a), one for the checkout, which every session reads.

- **Where.** `mkdocs.yml` in the checkout the studio runs in, `get_workspace_root()` (2 b). The
  state reads it on first use, not in `on_enable` (a harness sets the root after the libraries
  enable: `.insights/project_harness_states_not_enabled.md`), and reads it again when its stamp
  (mtime, size) changed. A checkout without one has no site; the menu says so.
- **`mkdocs.yml`** is read with ruamel.yaml (21 a), the reader S5 will also write with. A
  `!!python/name:` tag imports the object it names, as mkdocs does; another tag is an error that
  names the tag and its line, which the menu shows.
- **The renderer** (3 a): Python-Markdown with mkdocs' three built-in extensions first (`toc`,
  `tables`, `fenced_code`, which mkdocs always adds), then the file's `markdown_extensions` with
  their settings. Two settings change, both for the studio: a relative `pymdownx.snippets`
  `base_path` is resolved against the checkout, where mkdocs runs; `pymdownx.highlight`'s
  `css_class` becomes `codehilite`, so the studio's own code colours (`.hw-doc .codehilite`,
  as in Component Detail) apply. Neither changes what a block renders to.
- **The menu tree:** `nav:` as sections, pages and links. A page written bare
  (`- collaboration/index.md`) takes its first `# ` heading as its title, as mkdocs does. A page
  whose file is not in the checkout (the generated API and CLI reference, the ADR index, until a
  build makes them) is marked missing.
- **A page** holds its source, the line where its body starts (after the front matter), its
  block map and each block's HTML, and the stamps it was read with: its own, `mkdocs.yml`'s and
  those of the files its snippets embed. It is read and rendered when a tab first asks for it,
  and again when one of those stamps changed.
- **Not in S1:** writes, the record of unsaved changes and the signals that report changes
  (S4, S5).

### The block map

The spike's method (4 a): markdown-it-py splits the page's body into top-level blocks with
their line ranges, and the spike's three merge rules adapt them to Python-Markdown (an
admonition's indented body, a block with no blank line before it, a quote after a quote). Each
block is rendered alone by the site's renderer and keeps its lines, counted in the file
(front matter included). Then, page-wide, as the whole page would number them:

- a repeated heading id gets `_1`, `_2` (toc's rule), so `#anchor` links land where the site's do;
- the code-line anchors of `pymdownx.highlight` are numbered across the page, so no id repeats.

**Snippet blocks.** A block with a `--8<--` line renders as the site shows it, the embedded text
included, and shows its directive below, `--8<-- "barn/…/__init__.py:example_library"`, as a
link that opens the embedded file in the Code Editor (`RevealSource`, answered by
haybale-studio). 4 a says *at its tag*; `RevealSource` has no line, so in S1 the file opens at
its top. A line on `RevealSource` is a core change, asked in S4's plan, where snippet blocks
are refused for editing in place.

### `DocsMenuEditor`

`@editor` in `SlotName.ACTION`, where Files sits (17.2 a), with no `requires=`: tier `edit`, the
design's tier for its editors.

- The site's name above the `nav:` tree; sections open and close, pages are rows, a link to the
  web opens a new browser tab, a missing page is shown dim with its path.
- A click on a page publishes `RevealDocsPage` for it.
- The row of the page shown in the session's EDIT slot is marked: the page editor points
  `active_file` at its file (as the Code Editor does), and the menu redraws on it.
- No `mkdocs.yml`: `hui.empty_state` naming the checkout. An unreadable one: the error.

### `DocsPageEditor`

`@editor` in `SlotName.EDIT`, `OpenBehavior.ON_PAYLOAD`, no `requires=` (17.1 a).

- **Binding id:** the page's path relative to the checkout, POSIX
  (`docs/collaboration/workflow.md`). It is what git and an agent's own tools name, it stays the
  same in every worktree of the repository (S2's comments keep it), and it also names S6's
  single pages outside `docs_dir`. The tab's label is the page's title.
- **Reveal:** `@reveal_on(RevealDocsPage)` claims a binding id naming a `.md` file in the
  checkout and points `active_file` at it; `on_focus` does the same, so the menu follows the
  tab shown.
- **The page:** a toolbar with the page's path; below it, in a scroll area, one row per block:
  a gutter with the block's first line (its range in the tooltip), and the block's HTML in the
  studio's theme (`hw-doc`, plus the library's styles for admonitions, `details`, tables and task
  lists, from `--hw-*` tokens only). A `mermaid` fence at the top level draws with `ui.mermaid`.
  An image under `docs_dir` is embedded in its block as a data URL; a missing one shows its alt
  text. Front matter is not drawn; the line numbers count it.
- **Links** stay in the studio: `#id` scrolls the tab; a relative link to a page of the site
  publishes `RevealDocsPage` with the line of the heading its `#anchor` names; a web link opens
  a new browser tab. Any other link does nothing.
- **A line:** a reveal with `line` scrolls to the block holding it.
- **A missing page:** `hui.empty_state` with its path.
- A tab shows its page as it was when it drew; drawing it again reads a changed file. The file
  watch is S4 (20 a).

### Signals (18.2 a)

S1 needs one: **`RevealDocsPage`**, a `RevealSignal` in the library's `signals.py`, published by
the menu and by links, claimed by `DocsPageEditor`. The design writes it `RevealDocsPage(path,
line)`; the path is its `binding_id`, as `RevealSource` carries its path (a second field would
hold the same string), and `line: int | None` is its own field, 1-based, in the file.
Session-local and fire-and-forget, like `RevealSource`.

`DocsPageChanged`, `DocsCommentsChanged` and `DocsNavChanged` come with the slices that publish
them: nothing in S1 writes a page, a comment or the menu.

### The optionality test

`tests/test_optional.py`, after core's `tests/marketplace/test_optional_marketplace.py`:

- no package of core's checkout (`../haywire-repo`, which CI also checks out there) imports
  `haybale_docs_review`;
- no installed distribution, the library and this repository's dev project aside, requires
  `haybale-docs-review`;
- the library depends on `haybale-studio` (decision 1);
- its library fills the state and editor registries.

Together they hold the design's contract: nothing needs the library, so the studio runs without
it, and it adds itself only through its registries.

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests), plain calls first,
the editors with NiceGUI's `user` fixture, no browser test:

- reading `mkdocs.yml`: a fixture site's file with a `!!python/name:` tag gives that object; the
  built-ins come first; a relative `base_path` is resolved; an unknown tag is an error naming it;
  no file, no site;
- the menu tree: a titled page, a section, a bare page titled by its heading, a web link, a
  missing page;
- the block map: each merge rule, and a page with front matter, against line ranges written by
  hand from the fixture page;
- **rendering, against the site's own render:** each page of the fixture site, block by block,
  equals the page rendered whole (normalised as the spike does); and, marked `integration`, every
  hand-written page of core's site at `../haywire-repo`, the spike's 197 of 197 kept as a test. A
  new extension in core's `mkdocs.yml` that breaks the block map fails here (1 c);
- page-wide ids: a repeated heading gets `_1`, as in the whole render;
- a snippet block: its directive, and the path its link reveals;
- links: a relative link with an anchor reveals the target page at that heading's line; a web
  link reveals nothing;
- the editors: the menu draws the fixture's sections and pages, and a click publishes
  `RevealDocsPage`; the page editor draws a row per block with its first line; the reveal hook
  claims a page of the checkout and leaves any other path; a checkout without `mkdocs.yml` shows
  the menu's empty state;
- the optionality test.

### The live check

The studio reviews the checkout it runs in (2 b), and the library's repository has no
`mkdocs.yml`, so the live check runs in a studio whose checkout is core's, with this branch's
library. In a core worktree `studio.py start` runs the umbrella's full studio with the
worktree's own packages over the umbrella's copies (ADR 0081); haybale-docs-review then comes
from the umbrella's copy, its main folder on `master`, not this branch. Without the umbrella's
`haywire-studio` on the `PATH`, `studio.py start` runs the checkout's own environment
(`uv run --frozen`), whose sync leaves a package installed beside the lock in place.

So, with no change to core, the umbrella or the design: in this plan's core worktree,
`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review` into its environment,
and `ruamel.yaml`, the one requirement core's lock lacks (without `--no-deps`, uv takes core's
packages from the library's own sources, the main folder, over the worktree's), then
`python3 dev/scripts/studio.py start` with `haywire-studio` left off the `PATH`. That studio has
core's libraries and this branch's, edited live through hot reload, and no other org library; a
worktree's studio opens no graph, so nothing misses them. The next `uv sync` there removes the
extra package. Not taken: a variable in the umbrella's `bin/haywire-studio` naming more packages
to lay over its copies (a change to going-haywire/umbrella), and a link from core's `barn/` to
the library (ADR 0081 forbids it).

The checks, as a Questionnaire: the menu shows core's site (Use, Build, Develop, Reference); a
page opens in its own tab, rendered with its blocks and their lines; the editor canon's snippet
shows its directive and opens its source; a page with admonitions and one with a mermaid diagram
read as on the site; a link to another page opens it at its heading. The studio is stopped when
the round is recorded.

## Decisions

1. **`haybale-studio` as a dependency.** The design's *What it is* has the library depend on
   it, and the optionality contract checks that, as the marketplace's does. S1 imports nothing
   from it: it publishes `RevealSource`, which haybale-studio's Code Editor answers. The brief
   allows the four new dependencies and reserves any other for the owner.
   a) Depend on it now, as the design says: the snippet link needs its Code Editor, and the
   contract is the marketplace's. b) Not until a slice imports from it; the optionality test then
   leaves that check out.
   Recommended: a, the design's contract as written.
   **Decided 2026-12-25: a**, the owner adding "it also depends on haybale-agents": asked as 2.
2. **haybale-agents as a dependency, from when.** 22.2 a decided it with S7, the first slice that
   imports it (*Send to agent*); nothing in S1–S6 uses it.
   a) With S7, as 22.2 a: S1's optionality test checks `haybale-studio` only; S7 adds
   `haybale-agents` and its check. b) From S1 (22.2 b): `haybale-agents>=0.0.12` listed now and
   checked by the optionality test; every install and the library's CI then pull it and what it
   needs (`haybale-image`, `agent-client-protocol`, …) from PyPI, since CI checks out core only.
   Recommended: a, as the design decided it.
   **Decided 2026-12-25: a.**

Recommended: 1 a, 2 a. Answered by the owner 2026-12-25: **1 a, 2 a**.

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s1`), before any code; the owner's
   word on decision 1.
2. **The package:** the dependencies, `haybale.toml`, `uv.lock`.
3. **`docsite/`:** reading `mkdocs.yml`, the menu tree, the block map, a page; their tests.
4. **`DocsSiteState`** and its tests.
5. **`RevealDocsPage` and `DocsPageEditor`**, the page's styles, and their tests.
6. **`DocsMenuEditor`** and its tests.
7. **The optionality test.**
8. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
9. **The live check** as above; its round in the pull request's *Live check*.
10. **Mark S1** in the design's *Slices* table, with the pull request, and this plan's *Status*.
