# Docs review editor, S6: single pages

| | |
|---|---|
| Status | planned 2027-01-02; decisions answered 2027-01-02 (1 a, 2 a, 3 a, 4 a, 5 b, 6 a, 7 a, 8 a) |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S6 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S6; *The design, as decided*; *Org libraries have no docs site* (in *What exists*); round 1, 2 b, 3 a, 5 a and 13 a; round 1b, 9.3 a; round 2, 17.1 a, 17.2 a, 18.1 a and 20 a |
| Branch | going-haywire/haybale-docs-review `feat/s6-single-pages` (the code); core `docs/review-s6` (this plan, the design's table and its *Status*) |

**Goal.** Any other hand-written Markdown file of the checkout the studio runs in (`NOTES.md`,
a guide page, a plan, an ADR the menu does not list), outside hidden folders, opens as a page
without a menu entry, with the same reading, commenting and editing by the person as a page of
the site. A checkout without `mkdocs.yml`, an org library's worktree, still gets its single
pages. Generated pages (the API and CLI reference, the ADR index, a library's docs from
`haywire docs`) are read-only with comments allowed, and a generated page not built in the
checkout says how to build it. Agents stay at 9.3 a unless the owner decides otherwise
(decision 6). *Send to agent* stays S7; the menu drop between tabs
([Issue-8 (docs-review)](https://github.com/going-haywire/haybale-docs-review/issues/8)) is not
S6's.

**Decided before this plan** (the design, every round; S0–S5): the studio reviews the docs of
the checkout it runs in, the site of its `mkdocs.yml` and any other Markdown file of it as a
single page without a menu (2 b). A page renders with Python-Markdown and the site's extension
list (3 a). Generated pages are read-only, comments allowed; a comment names the page and the
agent changes the source; a generated page not built in the checkout says how to build it
(5 a). Edits land on disk in the checkout; the studio runs no git command that writes (13 a).
One tab per page, the page's path in the checkout its binding id (17.1 a). `DocsMenuEditor` in
ACTION is the page picker (17.2 a). `DocsSiteState` makes every write (18.1 a). A shown tab
compares stamps once a second and on focus (20 a). `edit_page` touches only existing
hand-written pages under the site's `docs_dir`; single pages stay with the person and open
agents, and in a checkout with no site a sandboxed agent edits nothing (9.3 a). No new
dependency: S6 uses what S5 has.

## What S1–S5 built already

S6 builds only the rest. Already in the library:

- **A single page opens, reads, takes comments and edits, in a checkout with a site.** The
  binding id is the page's path in the checkout, which also names a page outside `docs_dir`
  (S1). `DocsSiteState.is_page` takes any `.md` file of the checkout, a symlink only when it
  leads to a file inside it (S3, decision 3 a); `page()` renders it with the site's renderer;
  a link from a page to it opens its tab (`resolve_link`); comments anchor to it like to any
  page (S2); the tab edits and saves it (S4), and the watch follows it (S4).
- **The agent's reading tools take single pages.** `read_page` and `reveal_page` take any page
  `is_page` takes (S3, decision 3 a); `list_comments`, `get_comment`, `reply_to_comment` and
  `resolve_comment` take any thread, and place it on its page while the checkout has a site.
- **`edit_page` refuses single pages** (S4): a page outside `docs_dir` or in a hidden folder,
  or a checkout with no `mkdocs.yml`, is refused with `outside_docs`; a generated page with
  `page_generated`. 9.3 a holds as built.
- **Pages git ignores are generated** (S4, decision 3 a): read-only in the tab, the raw mode
  read-only, no block opens, comments allowed; the toolbar says *Generated: read-only*.
- **A page the menu lists but the checkout lacks** (a generated page before a docs build) is
  dimmed in the menu, and does not open (S1).

What is missing: a way for the person to find a single page (only a link or an agent's
`reveal_page` opens one); any page at all in a checkout without `mkdocs.yml` (`page()` returns
nothing, the menu says *This checkout has no mkdocs.yml*, threads are not placed); a library's
docs from `haywire docs` counting as generated (they are committed, so git does not ignore
them); and a generated page not built saying how to build it.

## What S6 builds

### The checkout's other pages: `DocsSiteState`

- **`other_pages()`**: the checkout's Markdown files the site's menu does not list, by
  decision 2: every `.md` file git tracks or would track (`git ls-files --cached --others
  --exclude-standard`, read-only, as S4's git calls run), outside hidden folders, minus the
  pages `nav:` names. Under `docs_dir` that is the site's pages with no menu entry (core's 101
  ADRs); outside it, the single pages. Without git, a walk of the checkout that skips hidden
  folders. In core's checkout today: about 630 files outside `docs/` and hidden folders (443
  under `barn/`, 89 under `workbench/`, 87 under `packages/`), about 530 of them a library's
  generated docs by decision 3 a, plus the 101 ADRs. `git ls-files` takes 90 ms there, so the list is read when the menu asks
  for it, not by the watch.
- **A page without a site.** `page()` renders a page of a checkout with no `mkdocs.yml` with
  the plain renderer of decision 5; the snippet base is the checkout, as mkdocs' default. The
  rendered page keeps `mkdocs.yml`'s stamp as now (none), so a `mkdocs.yml` that appears later
  renders it again with the site's renderer. Pages are cached as with a site; today a checkout
  without `mkdocs.yml` clears the cache on every call.
- **`generated(path)`**, by decisions 3 and 4: whether the page is generated, how it is
  detected, and what the tab says makes it. `is_generated` (S4) stays, as
  `generated(path) is not None`, so `edit_page` and the tab refuse the new kind too. Kept until
  the page or `HEAD` moves, as S4's answer is.

### The menu: `DocsMenuEditor`

By decision 1 a:

- **Other pages.** Below the site's menu, a section *Other pages* with its count, folded at
  first: a filter field (`hui.input_field`, as the Library browser's search) and the other
  pages as a tree of their folders, each folder folded, its count beside it. Typing filters by
  path, case ignored (`notes` finds every `NOTES.md`), and unfolds the folders of what it
  finds. A click on a page opens its tab (`RevealDocsPage`); the page shown is marked, as a
  menu page is. A generated page carries a small *generated* mark. The section's and each
  folder's fold are kept by path across a redraw, as S5 keeps a section's.
- **When it is read.** When the menu draws, when it comes into view (`on_focus`), and from a
  refresh button in the section's header. A page created or deleted elsewhere shows then, not
  within a second: the once-a-second watch (20 a) stays on `mkdocs.yml` and `HEAD`.
- **Without `mkdocs.yml`.** The menu's header is the checkout's folder name, the branch line of
  13 a under it as with a site, and *Other pages* is all the menu shows, unfolded. Nothing
  drags: there is no `nav:`.
- **A page the checkout lacks.** A menu page whose file is missing stays dimmed, and now opens
  its tab, which says so (below).

### The page tab: `DocsPageEditor`

- **A generated page** shows *Generated: read-only* as now; its tooltip and a line under the
  toolbar say what makes it (decision 3's note: for a page git ignores, the comment in
  `.gitignore` above the rule that ignores it, decision 4; for a library's docs, that
  `haywire docs` makes it from the library's code and `NOTES.md`, and the command).
- **A page the checkout lacks** (opened from the menu, a link, or an agent's `reveal_page`):
  the tab's empty state *This page is not in the checkout*, as now, and for a path git
  ignores, *generated, not built in this checkout* with decision 4's note. The reveal claims a
  missing `.md` path inside the checkout for this (today it claims only a page that exists);
  the watch draws the page once the build makes it, as S4's watch already does for a page
  that appears.
- Reading, comments, editing, the raw mode and the watch are S1–S5's, unchanged.

### Agents

By decision 6 a, no change to `edit_page` (9.3 a). The reading and commenting tools take single
pages as they do; S6 makes `list_comments`, `get_comment` and `reply_to_comment` place threads
on pages of a checkout without `mkdocs.yml` too (today they report *the checkout has no
mkdocs.yml* and keep the lines the threads had). A test holds that the library's Farmhand tools
are still S3's and S4's seven, and that `edit_page` refuses a single page, a page in a checkout
without `mkdocs.yml`, and a library's generated page.

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests), in the tiers S1–S5
use: `DocsSiteState` and the git calls on a copy of a fixture checkout, with real git; the menu
and the page tab through NiceGUI's `user` fixture; the tools through `FarmhandContext`, as S3's.
The fixture site gains single pages (a `NOTES.md` at the top, a plan in a folder, a page in a
hidden folder, an untracked page, an ignored page), a library folder with `haybale.toml`,
`OVERVIEW.md`, `QUICKREF.md`, `docs/*.md`, `NOTES.md` and a package root with `README.md`, and
a `.gitignore` whose rule has a comment above it. A second fixture, `tests/fixtures/plain/`, is a
checkout with no `mkdocs.yml`.

- **`other_pages`**: lists tracked and untracked pages, not ignored ones, not those in hidden
  folders, not those `nav:` lists; an ADR-like page under `docs_dir` with no menu entry is
  listed; without git, the walk gives the same list; a symlink leading out of the checkout is
  not listed.
- **Without `mkdocs.yml`**: a page renders with the plain renderer (a table, a task list, a
  highlighted fence, each block's lines as with a site); it is cached until it changes; a
  `mkdocs.yml` that appears renders it again with the site's renderer.
- **Generated**: a page git ignores, with the note from the comment above its rule; a rule with
  no comment gives its file and line only; a library's `OVERVIEW.md`, `QUICKREF.md`, a page of
  its `docs/`, and its package root's `README.md` once `OVERVIEW.md` is there; `NOTES.md` and a
  README with no `OVERVIEW.md` beside it are not generated.
- **The menu**: *Other pages* lists the pages as folders; the filter finds by path and unfolds;
  a click opens the page; the page shown is marked; folds survive a redraw; a refresh shows a
  page created since; without `mkdocs.yml` only *Other pages* shows, with the branch, and
  nothing drags; a missing menu page opens.
- **The page tab**: a single page reads, takes a comment and saves an edit as a site page
  does (one test each, on a page outside `docs_dir`, and one in the plain checkout); a
  library's generated page is read-only with its note and takes a comment; a missing ignored
  page says it is not built, with the note; it draws once the file appears.
- **Agents**: the seven tools; `edit_page` refuses a single page, a page of the plain checkout
  and a library's generated page, writing nothing; `list_comments` places a thread on a page of
  the plain checkout by its quote.

### The live check

Two rounds, each a Questionnaire, by S5's route.

**Round 1, a checkout with a site**: this plan's core worktree with the library's worktree
installed into its environment (`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review`,
and `ruamel.yaml`), `python3 dev/scripts/studio.py start` with `haywire-studio` left off the
`PATH`; the agent connects its Farmhand bridge with `farmhand_studio_connect` and the port
`start` printed. The worktree has no API reference built, so *API* in the menu is a generated
page not built. The person's checks: find this plan through *Other pages*' filter and open it;
comment on a block of it; edit a block and save it; open a library's generated page
(`barn/haybale-studio/haybale_studio/OVERVIEW.md`): read-only, it says what makes it, and it
takes a comment; open the API reference from the menu: it says how to build it. The agent
checks, and records in the pull request, that `edit_page` refuses the plan with `outside_docs`
and places the person's thread on it. The edit is dropped with `git checkout` once the round is
recorded; the core pull request carries none of it.

**Round 2, a checkout without `mkdocs.yml`**: this library's own worktree, an org library's
checkout, its studio started from inside it with
`python3 ../haywire-repo/dev/scripts/studio.py start` and `haywire-studio` left off the `PATH`, so
it runs from the worktree's own environment (core and this library) on a port of its own, and
nothing outside the worktree changes. Before it, `uv run --frozen haywire docs
barn/haybale-docs-review` makes the library's generated docs there; they are dropped with
`git checkout` and `git clean` of those files once the round is recorded. The person's checks:
the menu shows the checkout, its branch and *Other pages* only; open `NOTES.md` or `CLAUDE.md`,
read it, comment on it, edit and save it; open the library's `OVERVIEW.md`: read-only, it says
what makes it. The agent records `edit_page`'s refusal (*the checkout has no mkdocs.yml*) and
the thread placed by `list_comments`.

Before asking the person, the agent checks what it can reach in each round: the menu and a
single page draw (`haybale-studio_verify_component`), and the error ledger stays empty. It stops
each studio once its round is recorded.

## Decisions

1. **How the person finds and opens a single page.** About 630 files in core's checkout, about
   530 of them generated library docs; a handful in an org library's.
   a) A section *Other pages* at the end of the Docs menu: a filter field and the pages as a
   folder tree, folded, generated ones marked; in a checkout without `mkdocs.yml` it is the
   whole menu. No new editor; read on draw, on focus and by a refresh button.
   b) The same as an editor of its own in ACTION, a second icon beside *Docs*: a new
   registration, and two page pickers for one site.
   c) A filter only, in the Docs menu's header: typing lists the matching paths; nothing to
   browse, and an empty menu in a checkout without `mkdocs.yml` until one types.
   d) As now: a link from a page, or an agent's `reveal_page`. Nothing to find a page by, and
   nothing at all in a checkout without `mkdocs.yml`.
   (The Files browser opening a `.md` file in the page tab would change haybale-studio in core,
   outside S6.)
   Recommended: a, one page picker that browses and finds, and it works alike with and
   without a site.
2. **Which files *Other pages* lists.**
   a) What git tracks or would track, outside hidden folders, minus the menu's pages:
   `git ls-files --cached --others --exclude-standard`; without git, a walk that skips hidden
   folders. Ignored files are left out: the generated reference (reached from its index page,
   which the menu lists, and its links), build output, a person's own `CLAUDE.local.md`.
   b) As a, plus the ignored Markdown files: every generated reference page (about 300 in a
   built core checkout) and whatever an ignored folder holds (`site/`, `dist/`).
   c) Only the files outside `docs_dir`: the site's pages with no menu entry (core's ADRs) are
   then reached only through links.
   Recommended: a, the pages a person wrote or would commit, and every page under `docs_dir`
   that has no other way in.
3. **Which files count as generated, and how that is detected.** S4 decided a page git ignores
   (3 a). A library's docs from `haywire docs` are committed, so git does not ignore them; an
   edit to them is lost at the next `haywire docs`, which CI's comparison then catches.
   a) S4's rule, plus the files `haywire docs` writes, by their place: beside a `haybale.toml`,
   `OVERVIEW.md`, `QUICKREF.md` and every `.md` in its `docs/`; and `README.md` at the
   library's package root (the folder above, with its `pyproject.toml`) once `OVERVIEW.md` is
   there, since a library that never ran `haywire docs` has a hand-written README (this one,
   today). `NOTES.md` is hand-written: `haywire docs` reads it. The place rule is the
   library's copy of where `haywire docs` writes
   ([`generate.py`](../../packages/haywire-studio/src/haywire_studio/packaging/docs/generate.py)
   L165–191), named in one module and held by a test.
   b) S4's rule only: a library's docs stay editable, and CI's comparison is the guard.
   c) A marker line that `haywire docs` writes into each file (`<!-- Generated by haywire docs;
   do not edit. -->`), as `generate_reference.py` writes one: a core change, and every
   library's docs change at its next generation.
   Recommended: a, the rule names the files whose edits are lost, with no core change.
4. **How a generated page says what makes it and how to build it.** 5 a: "A generated page not
   built in this checkout says how to build it". No file in a checkout says it for every
   generator; core's `.gitignore` says it above its rule: *The API and CLI references and the ADR
   index, generated by scripts/generate_reference.py before every docs build and bake (ADR
   0098); never committed.*
   a) For a page git ignores, the comment lines directly above the rule that ignores it, with
   the rule's file and line (`git check-ignore -v`, which answers for a missing file too);
   without such a comment, *git ignores it (.gitignore:213): a build makes it*. For a
   library's docs, *`haywire docs` makes it from the library's code and `NOTES.md`: change
   those, then run `uv run haywire docs <package root>`*.
   b) A table in the library of core's generators and their pages: exact for core, silent or
   wrong for any other checkout, and it must follow core's scripts.
   c) A fixed sentence: *generated: a docs build makes it*, with no command.
   Recommended: a, the checkout's own words, and general to any checkout.
5. **The renderer without `mkdocs.yml`.** 3 a names the site's extensions; a checkout without a
   site has none. An org library's hand-written pages are read on GitHub: tables, fences, task
   lists, strikethrough, bare links.
   a) mkdocs' built-ins only (`toc`, `tables`, `fenced_code`), what mkdocs renders with no
   `markdown_extensions`: no code colours, a task list as text.
   b) The built-ins plus what pymdown-extensions gives of GitHub's additions:
   `pymdownx.highlight` and `pymdownx.superfences` (coloured code, in the studio's `codehilite`
   colours), `pymdownx.tasklist`, `pymdownx.tilde` and `pymdownx.magiclink`. No new
   dependency.
   c) Core's `mkdocs.yml` beside the checkout (`../haywire-repo`): the org's own dialect, but
   one checkout's page would then depend on another checkout.
   Recommended: b, the page reads as GitHub shows it, with what the library already depends on.
6. **Agents and single pages** (9.3). The brief keeps 9.3 a unless the owner decides otherwise.
   a) 9.3 a as built: `edit_page` writes only existing hand-written pages under the site's
   `docs_dir`; a single page, and every page of a checkout without `mkdocs.yml`, stays with the
   person and open agents. The reading and commenting tools take single pages (above).
   b) 9.3 b: `edit_page` also writes the single pages *Other pages* lists that are not
   generated, in a checkout with or without a site. Wider than the docs root agents ◆ lead
   asked for (round 1b); the lead consults agents ◆ lead before the owner decides.
   Recommended: a, the sandboxed agent's reach stays what agents ◆ lead agreed to, and it can
   still read, reply and resolve on every page.
7. **New public names.** The design names none for S6.
   a) `DocsSiteState.other_pages()`, a tuple of paths in the checkout, sorted;
   `DocsSiteState.generated(path)`, a `Generated` or `None`, and `Generated` (frozen
   dataclass in `docsite/generated.py`: `kind`, `"ignored"` or `"library"`; `note`, what the
   tab says makes it); `PLAIN_EXTENSIONS` in `docsite/config.py`, decision 5's list;
   `markdown_files(repo)` and `ignore_rule(repo, path)` with `IgnoreRule` (`file`, `line`,
   `pattern`, `comment`) in `docsite/changes.py`, beside S4's git calls. `is_generated` and
   every S1–S5 name stay. No new editor, state, signal or tool: nothing registers anew.
   b) The owner's names.
   Recommended: a, the names follow S4's and S5's (`changes(path)`, `is_generated(path)`).
8. **One pull request.** The estimate is about 1,300 lines with tests, S5's size (about 1,200).
   a) One pull request in going-haywire/haybale-docs-review, a commit per task below, two live
   check rounds.
   b) Two: the plain checkout and generated library docs first, *Other pages* second.
   Recommended: a, the live check needs both halves, and S5's size was reviewed as one.

Recommended: 1 a · 2 a · 3 a · 4 a · 5 b · 6 a · 7 a · 8 a.

Answered by the owner 2027-01-02: **1 a · 2 a · 3 a · 4 a · 5 b · 6 a · 7 a · 8 a**.

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s6`), before any code; the owner's
   word on decisions 1–8.
2. **The checkout's pages**: `markdown_files`, `ignore_rule`, `DocsSiteState.other_pages`; the
   fixture's single pages and `.gitignore`; their tests.
3. **A checkout without `mkdocs.yml`**: the plain renderer, `page()` and its cache there,
   threads placed there; the plain fixture; their tests.
4. **Generated pages**: `docsite/generated.py`, `DocsSiteState.generated`, the tab's note, a
   missing page's tab; the fixture library; their tests.
5. **The menu**: *Other pages*, its filter, folds, refresh and mark; the menu without
   `mkdocs.yml`; a missing page opens; their tests.
6. **Agents**: the tests that the tools are the seven and that `edit_page` refuses single,
   plain and library-generated pages.
7. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
8. **The live check** as above; its rounds in the pull request's *Live check*.
9. **Mark S6** in the design's *Slices* table and bring its *Status* line up to date (S6 landed,
   S7 open), with the pull request, and this plan's *Status*.
