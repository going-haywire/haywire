# Docs review editor, S2: comment

| | |
|---|---|
| Status | planned 2026-12-25; decisions answered (1 a, 2 a, 3 a, 4 a); landed 2026-12-26 in [PR-4 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/4), merge [23d27df](https://github.com/going-haywire/haybale-docs-review/commit/23d27df979ebde680c8ca6553406155d18dc7c4d), live check passed in round 2; S2 marked in the design's *Slices* table |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S2 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S2; *The design, as decided*; round 1, 7 a and 8 a; round 2, 17.3 a, 18.1 a and 18.2 a |
| Branch | going-haywire/haybale-docs-review `feat/s2-comment` (the code); core `docs/review-s2` (this plan and the design's table) |

**Goal.** In a page tab the person comments on a chapter, a block or a selection inside a
block; replies; resolves. The threads sit beside the blocks they anchor to, in the page tab,
and the ones whose place is gone are listed at the top of the page as outdated. The threads
are kept in one JSON file in the checkout's `.haywire/`, so they outlive a restart, and every
session sees the same ones. The agent's tools (S3), editing and the file watch (S4) are later
slices.

**Decided before this plan** (the design, every round; S0; S1): `DocsCommentsState` is an
`AppState` that holds the threads, anchored by file, line range, quote and heading path,
re-anchored by quote, then by heading path, stored in one JSON file in the checkout's
`.haywire/` (7 a, 8 a, 18.1 a); a comment is a thread, the person's comment and replies from
either side, `open` until someone resolves it, and resolved threads stay until cleared (8 a);
the threads sit inside the page tab beside their blocks, outdated ones at the top, with no
editor of their own (17.3 a); `DocsCommentsChanged(path)` is cross-session (18.2 a). No new
dependency.

**Checked for this plan** (2026-12-25, core at 3c3a71712, with S1's block map): over the
**197** hand-written pages, **4,884** blocks; **107** of them (2.2 %) have source that occurs
more than once on their page (a repeated table row, a `---`), so finding a quote needs a rule
for several matches (below). **No** heading path repeats on any page (1,207 headings): a
heading path names one chapter on every page today.

## What S2 builds

### Anchors

A plain module, `docsite/anchors.py`, beside S1's block map: it makes an anchor from what the
person picked and places an anchor on the page as the page is now. It reads the page S1's
`DocsSiteState.page()` returns, which gains the page's text and its outline (each top-level
heading with its line, level and text, from markdown-it-py, which S1 already uses).

An anchor holds the file (the page's path in the checkout, POSIX, S1's binding id), a line
range, a quote and a heading path (7 a):

- **A chapter**: a heading's lines down to the line before the next heading of its level or
  above, or to the end of the page. Its quote is the heading's own line (`## Live check`), so
  editing the chapter's body leaves it in place; its range is worked out again from the
  heading each time it is placed.
- **A block**: one of S1's blocks. Its quote is the block's source.
- **A selection**: text the person selected inside one block, found in the block's source
  (7 a). The rendered text differs from the source where markup sits (`**`, a link), so the
  search treats each run of white space as any run of white space and the rest literally;
  the first match is the quote, and its lines are the lines it spans. A selection that is not
  found (markup inside it), or that crosses blocks, falls back to the whole block, and the
  person sees that before posting.
- **The heading path** is the chain of headings above the anchor's first line, the page's
  `# ` title first (*Working through branches and pull requests › Live check › When*); a
  chapter's path ends with its own heading. Headings are those at the top level of the page,
  where the block map finds its blocks.

**Placing a thread** on the page as it is now (7 a: by quote, then by heading path):

1. **By quote.** Every place the quote occurs in the page's body (front matter left out; for
   a chapter, only where its line is a heading). With several, the one whose heading path is
   the anchor's, nearest the anchor's first line; with none on that path, the nearest. The
   thread sits beside the block that holds the place's first line.
2. **By heading path.** The quote is gone, but a heading has the anchor's heading path: the
   thread sits beside that heading's block, marked as moved there because its text changed,
   with its quote as it was.
3. **Outdated.** Neither: the thread is listed at the top of the page, with its quote and the
   lines it had.

A page that is gone from the checkout shows no tab (S1), so its threads show nowhere in S2;
they stay in the file, and S3's `list_comments` lists them.

### Threads: `DocsCommentsState`

An `AppState` (18.1 a) in `states/docs_comments_state.py`, one for the checkout.

- **The file**: one JSON file in `.haywire/` of the checkout the studio runs in
  (`get_workspace_root()`, as `DocsSiteState`); core ignores `.haywire/` in git. Its place and
  shape: decisions 1 and 2. The state reads it on first use (not in `on_enable`, as S1's state:
  `.insights/project_harness_states_not_enabled.md`) and again whenever its stamp (mtime,
  size) differs from the one it last read or wrote, so a file an agent or a second studio
  changed is read again. A write goes to a temporary file beside it, then replaces it, so a
  crash leaves the old file or the new one, never half of one.
- **An unreadable file** (not JSON, the wrong shape, a `version` newer than the library
  knows) is never overwritten: reading it raises `CommentsUnreadable`, naming the file and
  why, which the page tab shows in place of its threads; the page itself still reads, and no
  comment can be posted until the file is fixed.
- **What it does**: list a page's threads; start a thread (the anchor and the first comment);
  reply; resolve; reopen; clear a page's resolved threads. Each change writes the file and
  publishes `DocsCommentsChanged(path)`.
- **Who wrote it**: each comment records its side, `person` or `agent` (8 a; S2 writes only
  `person`, S3 adds `agent`), and the session's principal when authentication is on.
- **Re-anchoring**: placing a page's threads takes the `Page` that `DocsSiteState.page()`
  gave the caller (decision 3). A thread found by its quote at other lines than it had keeps
  the new lines (decision 4); one placed by its heading path, or outdated, keeps its anchor as
  it was.

### Signal (18.2 a)

**`DocsCommentsChanged`**, in the library's `signals.py` beside `RevealDocsPage`: a `Signal`
with `path: str`, the page whose threads changed, and `cross_session = True`, like
`QuestionnaireChanged`. Every session's open tab of that page draws its threads again.

### The threads in `DocsPageEditor` (17.3 a)

- **Beside each block** a column of its threads, oldest first; the blocks keep S1's look.
  The page's column grows by the threads' width.
- **Outdated** threads come first, above the first block, under a heading with their count;
  each shows its quote and the lines it had.
- **A comment**: hovering a block shows a comment button in its gutter. A click opens a
  composer in the block's column: what it anchors to, as a choice of *Selection* (when text
  inside this block is selected at the click), *Block*, and *Chapter* (the innermost chapter
  the block is in, when it is in one), with *Selection* first when there is one; the quote or
  the lines it anchors to; a text area; *Comment* and *Cancel*.
- **A thread** shows what it anchors to (the chapter's heading, the block's lines, or the
  selection's quote), each comment with its side, name and time, a *Reply* field, and
  *Resolve*. A thread moved by its heading path says so.
- **Resolved** threads are hidden; a toggle in the toolbar, with their count, shows them, each
  with *Reopen*. *Clear resolved* in the toolbar removes the page's resolved threads, after a
  confirmation.
- **Another session's change** (`DocsCommentsChanged` for this page, `@react_on`) draws the
  threads again, not the blocks, so the page keeps its scroll; a comment or reply being
  written in this tab is kept.
- The styles follow S1's: `--hw-*` tokens only, in `page_style.py`; the icons are `AppIcon`'s
  (`message`, `ok`, `undo`, `clear`, `shown`, `hidden`), so core gains none.

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests): plain calls first,
the editor with NiceGUI's `user` fixture, no browser test; expected lines written by hand from
the fixture pages.

- **Anchors**: a chapter runs to the next heading of its level or above, and to the end of the
  page; the heading path, with the page's title first; a block's anchor; a selection found on
  one line and across a wrapped line; a selection across markup falls back to the block.
- **Placing**: a thread stays where it was on an unchanged page; it follows its quote when
  lines are added above it; of two places of its quote it takes the one on its heading path,
  and the nearer one when neither is; a chapter follows its heading when its body changes; a
  thread whose quote is gone sits at its heading, marked; one that loses its heading too is
  outdated; a quote in the front matter is not found.
- **`DocsCommentsState`**: a thread, its reply and its resolution are in the file, and a new
  state (a restart) reads them; the file is in the checkout's `.haywire/`; a frozen copy of a
  version 1 file under `tests/fixtures/` loads (the saved-files seam); a file changed on disk
  is read again; an unreadable file raises `CommentsUnreadable`, refuses a new thread and is
  left as it was; reopening and clearing the resolved threads; a change publishes
  `DocsCommentsChanged` with its page, to another session too (a container-built state and two
  peers); a moved thread keeps its new lines in the file.
- **The editor**: the comment button opens the composer, a block comment then sits beside its
  block; a selection comment shows its quote; a chapter comment sits beside its heading; a
  reply and a resolve; resolved threads hidden, then shown by the toggle; an outdated thread
  listed above the first block; `DocsCommentsChanged` for the page draws the new thread and
  keeps the blocks' elements (the scroll), and one for another page does nothing; an
  unreadable file shows its error and the page.

### The live check

By S1's route: this plan's core worktree with the library's worktree installed into its
environment (`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review`, and
`ruamel.yaml`), `python3 dev/scripts/studio.py start` with `haywire-studio` left off the
`PATH`. The file watch is S4, so after a page changes on disk its tab is closed and opened
again.

The checks, as a Questionnaire, on a page the agent names: comment on a chapter, a block and a
selection, each beside its block; reply to one; resolve one and find it under the toggle. The
agent then restarts the studio and, with the person's word, adds lines above a commented block
and changes another commented block's text and its heading in that page; a second round
checks that the comments are still there, the first one beside its block at the new lines, and
the second one outdated at the top. The agent restores the page with git and stops the studio
once the rounds are recorded.

## Decisions

1. **Where the file is.** Both are one file in `.haywire/`, as 8 a says.
   a) `.haywire/docs-review-comments.json`, beside `settings.json` and `studio.json`: the
   library's name and what it holds, found at a glance by an agent reading it without
   Farmhand. b) `.haywire/docs-review/comments.json`: a folder for the library, as
   `library_storage_dir` keeps one per library; nothing else is planned for it.
   Recommended: a, one file needs no folder.
   **Decided 2026-12-25: a.**
2. **The file's shape and its names.** An agent reads the file without Farmhand (8 a), so its
   names are public; the classes that carry them too (S3's tools return them).
   a) As below: `version` for a later change of shape; `threads`, each with `id` (eight hex
   characters, random, so a cleared thread's id is never given again), `path`, `anchor`
   (`kind`: `chapter`, `block` or `selection`; `start` and `end`, lines in the file, 1-based,
   front matter counted; `quote`; `headings`), `status` (`open` or `resolved`), `comments`
   (each `by`: `person` or `agent`; `name`: the principal or `null`; `at`: ISO 8601, UTC, to the
   second; `text`) and `resolved` (`null`, or `by`, `name`, `at`). In Python: `Thread`,
   `Anchor` and `Comment`, frozen dataclasses, `Placement` (a thread placed on the page: its
   lines now, and whether found by `quote`, by `heading` or outdated), and
   `CommentsUnreadable`. b) The owner's names.

   ```json
   {
     "version": 1,
     "threads": [
       {
         "id": "5f3a9c1e",
         "path": "docs/collaboration/workflow.md",
         "anchor": {
           "kind": "selection",
           "start": 133,
           "end": 133,
           "quote": "Ask for one only when you are confident everything works.",
           "headings": ["Working through branches and pull requests", "Live check"]
         },
         "status": "open",
         "comments": [
           {"by": "person", "name": null, "at": "2026-12-25T14:03:11+00:00", "text": "Too strong?"}
         ],
         "resolved": null
       }
     ]
   }
   ```

   Recommended: a, the design's words (thread, anchor, quote, heading path, open, resolved,
   person, agent) as the names.
   **Decided 2026-12-25: a.**
3. **How `DocsCommentsState` reads pages.** 18.1 a has it read pages through `DocsSiteState`;
   an `AppState` has no way to look up another state today.
   a) The caller passes the `Page` it got from `DocsSiteState.page()`: the page editor and S3's
   tools hold both states (`context.app_data`, `ctx.state`), and neither state holds or looks
   up the other. b) `DocsCommentsState` looks `DocsSiteState` up itself, through core's state
   container (`haywire.core.di.context`), which no barn state does.
   Recommended: a, no new path between states.
   **Decided 2026-12-25: a.**
4. **What a moved thread keeps in the file.**
   a) The lines it was last found at: a thread found by its quote at other lines is written
   back with them, so the next placing starts from there and an agent reading the file sees
   the lines as of the last time the page was shown; the quote and heading path stay, and
   nothing is published (only the place moved). b) The lines it was made at, never changed: a
   read never writes, and every placing starts from the first lines, further off with every
   edit.
   Recommended: a, the file follows the text.
   **Decided 2026-12-25: a.**

Recommended: 1 a · 2 a · 3 a · 4 a. Answered by the owner 2026-12-25: **1 a · 2 a · 3 a · 4 a**.

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s2`), before any code; the
   owner's word on decisions 1–4.
2. **`docsite/anchors.py`**, the page's text and outline in `Page`, and their tests.
3. **`DocsCommentsChanged` and `DocsCommentsState`**, the file, and their tests.
4. **The threads in `DocsPageEditor`**, their styles, and their tests.
5. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
6. **The live check** as above; its rounds in the pull request's *Live check*.
7. **Mark S2** in the design's *Slices* table, with the pull request, and this plan's
   *Status*.
