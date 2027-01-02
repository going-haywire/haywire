# Docs review editor, S4: edit

| | |
|---|---|
| Status | planned 2027-01-01; decisions answered (1 a, 2 a, 3 a, 4 a, 5 a, 6 a); landed 2027-01-02 in [PR-6 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/6), merge [22fccde](https://github.com/going-haywire/haybale-docs-review/commit/22fccde9903a8f8bbb6ad7fcf95469dd50368a38), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/53292707195), live check passed in round 1; S4 marked in the design's *Slices* table |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S4 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S4; *The design, as decided*; round 1, 4 a, 5 a, 6 a and 13 a; round 1b, 9 b with 9.1 a, 9.2 a and 9.3 a; round 2, 17.1 a, 18.1 a, 18.2 a and 20 a |
| Branch | going-haywire/haybale-docs-review `feat/s4-edit` (the code); core `docs/review-s4` (this plan and the design's table) |

**Goal.** The person edits a page in its tab: a block's lines in CodeMirror in place of the
rendered block, or the whole file in a raw mode of the same tab, and saves. A page that
changes on disk, by a save in another session, an open agent's own edit or git, redraws in
every tab that shows it, or, over unsaved changes, marks the tab *changed on disk*. Each
block that differs from the last commit is marked, so every edit shows before the task's
agent commits it. A sandboxed agent edits through `edit_page` (9 b). *Send to agent* stays
S7; rearranging the menu stays S5; single pages outside the site stay S6.

**Decided before this plan** (the design, every round; S0–S3): a click on a block edits its
lines in CodeMirror, and a save splices them back, leaving every other byte as it was; a
block holding a `--8<--` snippet is not edited in place (4 a). Generated pages are
read-only, comments allowed (5 a). The raw switch is a mode of the same tab, one buffer per
file, with the Code Editor's dirty mark, close consent and `Save` (6 a). Edits land on disk
in the checkout the studio runs in; the studio runs no git command that writes, and the
editor shows the checkout and its branch and warns on the default branch (13 a).
`DocsPageEditor` is `ON_PAYLOAD`, one tab per page (17.1 a). `DocsSiteState` makes every
write to a page and knows which pages have unsaved changes in any session (18.1 a).
`DocsPageChanged(path)` is cross-session (18.2 a). The watch compares the page's and
`mkdocs.yml`'s stamps once a second while the tab is shown, and on focus (20 a). `edit_page`
takes `page`, `old_text` and `new_text`, `old_text` found exactly once (9.1 a); writes at
once, is refused over unsaved changes, commits nothing (9.2 a); touches only existing
hand-written pages under `docs_dir`, symlinks resolved, never `mkdocs.yml`, `.haywire/`,
`.git`, configuration or a `--8<--` line; tier `edit` (9.3 a). No new dependency.

## What S4 builds

### Writing a page: `DocsSiteState`

Every write to a page goes through `DocsSiteState`, under the lock S3 gave it, so a save and
the edit tool never interleave:

- **`write(path, text, over=…)`** writes the page whole: beside the file, then moved into
  place, as `DocsCommentsState` writes its file; to the file a symlink leads to, the link
  kept; the file's mode kept. `over` is the text the caller read: when the file is no
  longer that text, the write is refused (`PageChangedOnDisk`, a `Refusal`) and nothing is
  written. `over=None` writes anyway (*Save anyway*, below). After each write it publishes
  `DocsPageChanged(path)`.
- **The unsaved pages.** A tab that holds unsaved changes says so with
  `hold(session_id, path)` and stops with `release(session_id, path)`;
  `unsaved(path)` tells whether any session holds one. A tab is one per page and session
  (17.1 a), so the pair names it. A tab releases in `cleanup()`, which the shell runs when
  the tab closes, its class reloads or the browser disconnects, so a session that went away
  holds nothing.
- **`DocsPageChanged(path)`** in `signals.py`, beside `DocsCommentsChanged`, cross-session:
  every session's tab of the page takes the page from disk (*The watch*, below).

### The page tab

- **Opening a block** (decision 2): the block's rendered body gives way to a CodeMirror
  holding its lines (Markdown, the session's theme, as high as its lines). Several blocks
  may be open at once. A block holding a `--8<--` line offers no edit; its snippet link
  opens the embedded file in the Code Editor, as today. Front matter is no block: the raw
  mode edits it. Comment threads stay beside the block while it is open.
- **Saving** (decision 1): one buffer per tab (6 a). In the page view the buffer is the
  page's text with the open blocks' lines in place of theirs; `Save` (Ctrl+S, the
  [`Save`](../../packages/haywire-core/src/haywire/core/signals/vocabulary.py) command,
  which also fires from a focused CodeMirror) and the toolbar's Save icon, shown only while
  there is something to save ([design guide](../../docs/reference/design-guide.md) §8.1a),
  write it in one `write(…, over=<the text the tab read>)`, the blocks spliced from the last
  to the first so their line numbers hold. The page then redraws with the blocks closed. An
  open block's ✕ drops its changes and closes it.
- **The dirty mark and close consent** as the Code Editor's
  ([`code_editor.py`](../../barn/haybale-studio/haybale_studio/editors/code_editor.py)
  L291–295, L398–439): `wrapper.set_dirty` while the buffer differs from the file, and
  *Save & Close*, *Discard*, *Cancel* on closing a dirty tab. Each change of the dirty state
  also holds or releases the page in `DocsSiteState`.
- **The raw mode** (6 a): a toolbar switch shows the whole file in one CodeMirror in the same
  tab, and back. Switching with unsaved changes asks first, as closing does (decision 1).
  Saving in raw mode writes the whole buffer, the same `write`.
- **Generated pages** (5 a, decision 3) show *Generated: read-only* in the toolbar; no block
  opens, the raw mode shows the file without editing it, and comments work as on any page.
- **Changed blocks** (9.2 a): each block with a line that differs from the last commit
  carries a bar in its gutter, with a tooltip; a block whose lines git's diff only removed
  marks the block after the removal. A page git does not track yet has every block marked.
  The marks change in place when they change, so the tab keeps its scroll.
- **The branch** (13 a): the menu's header shows the checkout's folder and branch; on the
  default branch (origin's `HEAD`; without one, `master` or `main`) the menu and each page
  tab's toolbar warn that edits land there. S4 is the first slice that writes a page, so it
  takes this part of 13 a.

### The watch (20 a)

While a page tab is shown (between `on_focus` and `on_blur`, which the slot runs on the first
showing too), a `ui.timer` checks once a second whether the page is still current
(`Page.is_current()`: the page's, `mkdocs.yml`'s and its embedded files' stamps), and
`on_focus` checks at once. `DocsPageChanged` for the page runs the same check. Then:

- **No unsaved changes:** the tab redraws from disk, keeping the reader's place: the block
  first in sight, found again by its text, stays where it was. In raw mode the CodeMirror
  takes the file's text.
- **Unsaved changes, the page's text changed:** the tab shows *changed on disk*, a banner
  as Component Source's
  ([`component_source_editor.py`](../../barn/haybale-studio/haybale_studio/editors/component_source_editor.py)
  L287–303, L355–383): **Reload from disk** drops the tab's changes; **Save anyway** writes
  the buffer with `over=None`, over the other change. Until one is chosen, Save does not
  write. A tab's own save coming back is no change: the file is then the text it wrote.
- **Unsaved changes, only `mkdocs.yml` or an embedded file changed:** the page's text is the
  one the buffer was made from, so a save is safe; the tab redraws once it is saved or its
  changes dropped.
- **The marks** (decision 4) follow a change of the page or a commit in place.

### Reading git

`docsite/changes.py` asks git, read-only: `git --no-optional-locks diff-index -p
--no-ext-diff --no-textconv --no-color -U0 HEAD -- <page>` for the changed lines,
`ls-files` for whether the page is tracked, `check-ignore` for whether it is generated
(decision 3), `rev-parse` for the file that records the moves of `HEAD` (decision 4),
`symbolic-ref` for the branch and origin's `HEAD`. Each with `GIT_OPTIONAL_LOCKS=0` and a
timeout, so no call writes the index. The plumbing `diff-index`, not `git diff HEAD`:
`git diff` rewrites the index to refresh the stat data of a file touched but not changed,
whatever `--no-optional-locks` says (git 2.46); a test in the library keeps that so.
`DocsSiteState` keeps the answers for a page until the page or `HEAD` moves. A checkout git
cannot read (no git, or no repository) has no marks, no branch line and no generated pages.

### The edit tool

`edit_page` in `farmhands/pages.py`, tier `edit`, beside `read_page` and `reveal_page`.
`page`, `old_text`, `new_text`: `old_text` must occur exactly once in the page's text,
overlapping occurrences counted; it is replaced by `new_text` and the page written at once
through `DocsSiteState`, which publishes `DocsPageChanged`, so every open tab of the page
redraws. It runs on the studio's loop, as `reply_to_comment` does. It commits nothing. What
it returns and its error codes: decision 5. It is refused:

- for a path that is no page of the checkout, as `read_page` refuses it;
- for a page outside `docs_dir`, after resolving symlinks and the site's `docs_dir`, or with
  a hidden folder in its path (`.git`, `.haywire`, `.github`), or when the checkout has no
  `mkdocs.yml` or one that cannot be read; `mkdocs.yml` and configuration are no Markdown
  pages, so they never reach it;
- for a generated page (decision 3);
- while any session holds unsaved changes to the page; the error asks the agent to have the
  person save or discard them;
- when `old_text` or the text it would replace touches a line of a `--8<--` directive (the
  block form's list of files included), or `new_text` holds one;
- for an empty `old_text`, one not found, one found more than once, or a `new_text` equal to
  it.

Its `instructions=` say what the design says it is: it changes existing lines of a page,
the person sees each change marked, nothing is committed, and the agent says what it changed
in its reply on the thread (9.2 a).

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests): the library
contract and `DocsSiteState` through plain calls on the fixture checkout; the page tab through
NiceGUI's `user` fixture, as S1–S3's editor tests; the tool input to result with a
`FarmhandContext`, as S3's. Marks, generated pages and the branch run real git on a copy of
the fixture site committed in a temporary repository: git is a program at the edge of the
process, and a fake of it would test nothing. Scrolling (the reader's place kept) is a
browser behaviour the library has no harness for: the live check covers it.

- **`write`**: the file holds the text, a symlink's target is written and the link kept, the
  mode kept; a write over text that changed on disk is refused and writes nothing;
  `over=None` writes; `DocsPageChanged` reaches every session (two peers).
- **The holds**: two sessions hold one page; `unsaved` stays true until both release.
- **Changed blocks**: a committed page has none; a changed line marks its block only; lines
  only removed mark the block after; an untracked page marks every block; a commit clears
  them; a checkout that is no repository has none.
- **Generated pages**: an ignored page is read-only in the tab (no edit button, raw mode
  without editing) and comments still open; an ignored page is refused by `edit_page`.
- **The page tab**: opening a block shows its lines; a change makes the tab dirty and holds
  the page; Save (the command, delivered as the studio delivers it, and the icon) writes
  the file with only those lines changed and releases; two open blocks save in one write;
  ✕ drops a block's change; a snippet block offers no edit; closing a dirty tab asks, and
  *Discard* leaves the file as it was, *Save & Close* writes it.
- **The raw mode**: it shows the whole file, front matter included; a save writes it;
  switching with unsaved changes asks.
- **The watch**: a file changed on disk redraws a clean tab on focus and on the timer, and
  only while the tab is shown; over unsaved changes it shows *changed on disk*, Save then
  writes nothing, *Reload from disk* takes the file, *Save anyway* writes the buffer; a tab's
  own save redraws it without the banner; a change of `mkdocs.yml` alone under unsaved
  changes shows no banner; `DocsPageChanged` from another session redraws a clean tab.
- **The branch**: the menu shows the branch; on the default branch the menu and the page
  tab warn, on another branch they do not.
- **`edit_page`**: registered as `haybale-docs-review_edit_page` at tier `edit`; it writes
  the page and reports the lines (decision 5); every session receives `DocsPageChanged`
  (two peers) and an open clean tab shows the new text; each refusal above by its code, the
  file unchanged: a page outside `docs_dir`, a symlink under `docs_dir` that leads out of
  it, a hidden folder, no site, a generated page, unsaved changes in a tab, `old_text` on a
  `--8<--` line, a `--8<--` line in `new_text`, `old_text` empty, missing or found twice
  (overlapping included), no change.

### The live check

By S3's route: this plan's core worktree with the library's worktree installed into its
environment (`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review`, and
`ruamel.yaml`), the generated pages built there (`uv run python scripts/generate_reference.py`),
`python3 dev/scripts/studio.py start` with `haywire-studio` left off the `PATH`; the agent
connects its Farmhand bridge with `farmhand_studio_connect` and the port `start` printed.
The pages edited are the worktree's own docs; the round's edits are dropped with `git
checkout -- docs/` once it is recorded, and the core pull request carries none of them.

Before asking the person, the agent checks itself what the tools reach: `edit_page` writes a
page and each refusal answers with its code; `read_page` shows the change.

The person's checks, as a Questionnaire, on pages the agent names: open a block, change it
and save with Ctrl+S, and the page redraws with the change, the block marked as changed; edit
in the raw mode and save; with the page's tab shown, the agent changes the page on disk with
its own tools and the tab redraws, in place; with unsaved changes in the tab, the agent
changes the page again and the tab shows *changed on disk*; the agent's `edit_page` is
refused while the tab holds unsaved changes, and once they are saved its edit shows in the
open tab, marked; a generated page (`docs/reference/api/…`) offers no edit; the menu shows
the branch. The agent records its own `edit_page` refusals (outside `docs_dir`, a `--8<--`
line) in the pull request; the person need not watch them. The agent stops the studio once
the rounds are recorded.

## Decisions

1. **How saving works.** The design fixes the raw mode's save (6 a: the Code Editor's
   `Save`, dirty mark and close consent) and that a block's save splices its lines back
   (4 a); it leaves open what saves an open block and what leaving one does.
   a) One buffer per tab: nothing saves by itself; Save (Ctrl+S or the toolbar's icon)
   writes every open block's lines in one write; a block stays open when the person clicks
   elsewhere, and its ✕ drops its changes; closing the tab or switching to or from the raw
   mode with unsaved changes asks *Save*, *Discard* or *Cancel*. The same rule for both
   modes and for the close.
   b) As a, but one block open at a time: opening another block while one has unsaved
   changes asks first. Fewer buffers, one more question per move.
   c) Leaving a block saves it (a click elsewhere, another block), Escape drops its changes;
   Ctrl+S saves too. No Save to remember, but each half-finished edit lands on disk, redraws
   every other tab of the page and counts as an edit the agent sees.
   Recommended: a, one rule for the page view, the raw mode and the close, as 6 a asks.
2. **What opens a block.** The design says "a click on a block". A click on a block already
   follows a link, and ends a text selection for a comment (S2).
   a) A pencil in the block's gutter, shown on hover beside the comment button, and a
   double-click on the block; a single click stays for links and selecting text.
   b) A single click on the block that is on no link and selects no text: fewest steps, but
   a click to dismiss a selection or to focus the tab opens an editor.
   c) The pencil only.
   Recommended: a, reading and commenting keep working as they do, and editing is one
   gesture away.
3. **What makes a page generated** (5 a) in the site. Core's generated pages (the API and CLI
   reference, the ADR index) are ignored by git and rebuilt by every docs build (ADR 0098);
   each also opens with a `<!-- Generated … do not edit. -->` line. Library docs from
   `haywire docs` are committed and lie outside `docs_dir`: S6's.
   a) A page git ignores (`git check-ignore`): the next docs build overwrites an edit, and
   the task's agent cannot commit it, so an edit is lost either way. Without git, no page is
   generated.
   b) A page that opens with the *Generated … do not edit* line: a text convention of core's
   script, which another checkout's generator need not follow.
   c) Either.
   Recommended: a, the rule names the mechanism that loses the edit.
4. **When the marks follow a commit.** 20 a's watch compares the page's and `mkdocs.yml`'s
   stamps; a commit changes neither, so the marks would stay until the page next changes.
   a) The watch also compares the stamp of the worktree's `HEAD` log (`git rev-parse
   --git-path logs/HEAD`, appended on each commit, reset, checkout or merge), found once
   per site read: the marks follow a commit within a second. One more file stat a second.
   b) As 20 a words it: the marks follow a commit once the page changes or the tab is drawn
   again.
   Recommended: a, the marks are there to show what the commit has not taken yet.
5. **What `edit_page` returns.** An agent reads every field, so the names are public.
   a) As below, in S3's shapes (decision 1 there):

   ```json
   {"summary": "docs/collaboration/workflow.md: replaced lines 133–134 (2 lines) with 3 lines.",
    "page": "docs/collaboration/workflow.md", "lines": [133, 135], "total_lines": 612,
    "help": "Run haybale-docs-review_read_page page='docs/collaboration/workflow.md' offset=127 limit=14 to read it back, or haybale-docs-review_reveal_page page='docs/collaboration/workflow.md' line=133 to show the person; say what you changed with haybale-docs-review_reply_to_comment."}
   ```

   `lines`: the first and last line the new text takes in the page now (for an empty
   `new_text`, the line where the old text was, twice). Error codes, each with `page` in
   `ids`: `page_not_found` (S3's), `outside_docs` (outside `docs_dir`, a hidden folder, or no
   site that can be read; the reason in the message), `page_generated`, `unsaved_changes`,
   `snippet_line` (with the `line`), `empty_text` (S3's), `old_text_not_found`,
   `old_text_not_unique` (with the `count`), `no_change`. Nothing is written on any of them.
   b) The owner's names or fields.
   Recommended: a, S3's names wherever a field or code already exists.
6. **One pull request or two.** S4 is the largest slice so far: the estimate is about 2,500
   lines with tests, S1's size (2,536) and above S2's (2,100) and S3's (1,207).
   a) One pull request in going-haywire/haybale-docs-review, a commit per task below, one
   live check: `edit_page` needs the write path and the holds the page tab makes, and its
   live check needs the tab's unsaved changes.
   b) Two: S4a the person's editing (the tab, the raw mode, the watch, the marks), S4b
   `edit_page` once S4a merged. Two smaller reviews; a second live check, for a tool the
   agent checks mostly itself.
   Recommended: a, the split saves little review and costs a live-check round.

Recommended: 1 a · 2 a · 3 a · 4 a · 5 a · 6 a.

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s4`), before any code; the
   owner's word on decisions 1–6.
2. **Writing a page**: `DocsSiteState.write`, the holds, `DocsPageChanged`; `docsite/changes.py`
   and its cache; their tests.
3. **The page tab's editing**: opening blocks, Save, the dirty mark and close consent, the
   holds; snippet blocks and generated pages read-only; their tests.
4. **The raw mode** and its switch; its tests.
5. **The watch**, the reader's place, *changed on disk*; the marks; the branch in the menu
   and the tab; their tests.
6. **`edit_page`** and its tests.
7. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
8. **The live check** as above; its rounds in the pull request's *Live check*.
9. **Mark S4** in the design's *Slices* table, with the pull request, and this plan's
   *Status*.
