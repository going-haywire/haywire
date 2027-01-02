# Docs review editor, S5: menu

| | |
|---|---|
| Status | planned 2027-01-02; decisions answered 2027-01-02 (1 b, 2 a, 3 a, 4 b, 5 a, 6 a); landed 2027-01-02 in [PR-7 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/7), merge [f97ed54](https://github.com/going-haywire/haybale-docs-review/commit/f97ed54f7e63cab8771b7705fb125a510bcbec4e), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/53313400862), live check passed in round 1; S5 marked in the design's *Slices* table |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S5 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S5; *The design, as decided*; round 1, 12 a and 13 a; round 1b, 9.3 a; round 2, 17.2 a, 18.1 a, 18.2 a, 20 a and 21 a |
| Branch | going-haywire/haybale-docs-review `feat/s5-menu` (the code); core `docs/review-s5` (this plan, the design's table and its *Status*) |

**Goal.** The person rearranges the site's menu in the Docs menu by dragging: a page, a link
or a whole section to another place in its list, into another section, or to another level.
Each drop writes `mkdocs.yml` at once and changes only the moved lines. Every session's menu
follows, and a change to `mkdocs.yml` on disk (an editor, git, an open agent's own tools)
redraws the menu. Agents never write `mkdocs.yml`: no Farmhand tool for the menu. Creating,
renaming or deleting an entry stays a hand edit of `mkdocs.yml`; single pages stay S6;
*Send to agent* stays S7.

**Decided before this plan** (the design, every round; S0–S4): the menu is a tree of `nav:`
with drag and drop, written through ruamel.yaml in round-trip mode, with a rule that keeps
an entry's own comment lines with it and leaves blank lines and section comments in place
(12 a). `DocsMenuEditor` sits in ACTION, the page picker since S1, drag and drop in S5
(17.2 a). `DocsSiteState` makes every write (18.1 a). `DocsNavChanged` is cross-session
(18.2 a). The watch compares stamps once a second while an editor is shown, and on focus; no
dependency, no core change (20 a). ruamel.yaml reads `mkdocs.yml` (21 a). Agents never
write `mkdocs.yml`; the menu stays a person's drag, or a comment (9.3 a). Edits land on disk
in the checkout; the studio runs no git command that writes; the menu shows the branch and
warns on the default branch (13 a, built in S4). No new dependency: ruamel.yaml came with S1.

## What S5 builds

### The move: `docsite/nav_move.py`

A function from text to text, `move_entry(text, source, target, index)`, with no state and no
file. An entry is addressed by its place in `nav:`, a tuple of indices: `(1, 0, 4)` is the
fifth entry of the first section of the second top-level entry. `target` is the list it goes
to (`()` for the top level, else the address of a section), `index` its place there once
moved, as SortableJS reports a drop. By decision 1 b:

- **Reading.** ruamel.yaml reads the file in round-trip mode, which gives every entry's line
  and column (`lc`).
- **An entry's lines** are its line, the lines of everything in it, the comment lines directly
  under its last line that are indented deeper than it (they sit inside it), and its own
  comment lines: the comment lines directly above it, with no blank line between, indented no
  deeper than it. An end-of-line comment is part of its line. In core's `mkdocs.yml`, the
  comment *Use leads with How-to…* is the *Use* tab's own.
- **The move** cuts the entry's lines and inserts them, re-indented by the difference between
  the two lists' columns, in front of the entry it is dropped before (below whatever stands
  above that entry's own comment lines), or after the last entry of the list it is dropped at
  the end of.
- **Blank lines and other comments** (section comments) stay where they are; blank lines
  follow decision 4.
- **The check.** ruamel.yaml reads the result: its `nav:` must equal the old `nav:` with the
  entry moved, tags included, or nothing is written. Every line outside the moved ones stays
  byte for byte, the `!!python/name:` tag of `markdown_extensions` among them; `\r\n` line
  endings stay.
- **Refused** (`NavMoveRefused`, a `Refusal` whose message says why): a file with no `nav:`;
  an address that names no entry, or a target that is no list; a target inside the entry
  itself; a move that would leave a section empty (decision 3); a list written in flow style
  (`[a.md, b.md]`), as source or target; a result that does not read back as the moved menu
  (an alias moved above its anchor, say).

**The probe behind it**, a script outside the repository, on core's `mkdocs.yml` (239 lines,
a comment and blank lines between the tabs, sections five deep, section index pages): 643
moves drawn at random (pages within a section, into another section, across levels; whole
tabs with their own comment; section index pages), each then moved back. Every result read
back as the moved menu, every diff showed only the moved lines, and every move back restored
the file byte for byte. On a file built to be awkward (a section comment between the tabs, a
comment at a section's end, an end-of-line comment, `nav:` followed by other settings), the
moves back restored 114 of 140. The others share one cause: a section comment never moves, so
an entry dropped into the gap that holds one lands below it, and a move back across such a
comment can leave the entry on its other side. (This plan first named only the case of a
comment left heading a list; building S5 showed the rule is wider. A test in the library
names it.)

### Writing the menu: `DocsSiteState`

- **`Site.text`**: the text of `mkdocs.yml` the site was read from, so the menu knows what it
  drew.
- **`move_nav_entry(source, target, index, *, over)`**, under the state's lock: reads
  `mkdocs.yml`; when it is no longer `over`, the move is refused (`NavChangedOnDisk`, a
  `Refusal`, as `PageChangedOnDisk`) and nothing is written. Otherwise `move_entry`, then
  the file is written as `write` writes a page: beside it, then moved into place, a symlink's
  file written and the link kept, its mode kept. The state reads the site again and publishes
  `DocsNavChanged`. `write` and `move_nav_entry` share the part that replaces a file, taken
  out of `write` with no change to what it does.
- **`DocsNavChanged`** in `signals.py`, beside `DocsPageChanged`, cross-session, no field
  (18.2 a names none): every session's menu redraws from the file.
- **The page tabs.** A move changes `mkdocs.yml`, whose stamp every rendered page carries
  (S4): a shown page tab renders again by its watch and keeps the reader's place; over
  unsaved changes it shows no banner, as S4 does when only `mkdocs.yml` changed. Telling a
  change of `nav:` from a change of the renderer, so the pages need not render again, is not
  in S5.

### The menu

- **The grip.** Each row (a section, a page, a link) has a grip at its left
  (`hui.icon.drag_handle`), shown while the pointer is over the row, and only the grip drags,
  as in the Ports panel and the questionnaire's ranking. A click on the row still opens the
  page or folds the section.
- **The lists.** Each list of `nav:` (the top level, and the entries of each section) is a
  NiceGUI sortable (`make_sortable`, SortableJS), the way core's Ports panel, list widget and
  questionnaire ranking reorder rows. All of them share one group, so a row drops into any open
  list (decision 2). A folded section's list is hidden and takes no drop; the section moves
  with everything in it by its own grip. The drop place shows as the design guide's drag-over
  line (§2.12, `--hw-drag-over`), the dragged row at the ghost's opacity (`--hw-drag-ghost`).
- **A drop** calls `move_nav_entry` with the addresses the menu drew and `over=` the text it
  drew them from. Every session's menu then redraws from the file, keeping its folds and its
  scroll position: a section's fold is keyed by the path of titles that leads to it
  (*Use › How-to*), not by its place, so it survives a move. A refused drop redraws the menu
  as the file is (the row goes back), and a notice says why.
- **Nothing drags** in a menu with no `nav:` (mkdocs then lists every page; writing a
  `nav:` would create entries), or while `mkdocs.yml` cannot be read (the menu shows the
  error, as now). As built, a list written in flow style still shows its grips; a drop into
  it or out of it is refused with a notice. Hiding those grips would need the menu to know
  each list's style, one more public attribute.
- **The watch** (20 a). While the menu is shown (between `on_focus` and `on_blur`) a
  `ui.timer` compares `mkdocs.yml`'s stamp once a second, and `on_focus` compares it at once;
  a change redraws the menu, as above. The same timer takes over S4's look at `HEAD` (every
  2 s, always on now), so one timer a second checks both stamps while the menu is shown.
- **Undo** (decision 5): none in the studio. Git holds every version, and dragging the entry
  back restores the file (decision 4).

### What agents do not get

No Farmhand tool writes `mkdocs.yml` (9.3 a); `edit_page` already refuses it. A test holds
that the library's Farmhand tools are S3's and S4's seven.

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests): `move_entry`
through plain calls on text, each result compared with the exact text expected;
`move_nav_entry` on a copy of a fixture checkout; the menu through NiceGUI's `user` fixture,
a drop delivered as SortableJS reports it (`sortend` with the row, the lists it left and
entered, its old and new index), as core's Ports panel tests deliver it. The drag itself (the
grip under the pointer, the drag-over line, SortableJS across nested lists) is a browser
behaviour the library has no harness for: the live check covers it.

A new fixture, `tests/fixtures/nav/mkdocs.yml`, is shaped like core's: tabs separated by
blank lines, a tab's own comment, a section comment between two tabs, sections three deep, a
section index page, a link, an end-of-line comment, a comment at a section's end, the
`!!python/name:` tag, `nav:` followed by other settings and their comment.

- **`move_entry`**: a page within its section, into another section, up a level and down a
  level, and a whole tab: each result exact, its diff only the moved lines; an entry's own
  comment lines and its end-of-line comment go with it, a section comment and the blank
  lines stay; decision 4's separators at a drop between tabs, at the start and at the end of
  a list; the tag and everything outside `nav:` byte for byte; `\r\n` kept. Every entry of the
  fixture to the start, the middle and the end of its own list and of one other list, then
  back: the file is restored, except in the case above, which the test names. Each refusal by
  its reason, with the text unchanged: no `nav:`, an address of nothing, a target inside the
  entry, a section left empty, a flow-style list, an alias moved above its anchor.
- **`move_nav_entry`**: the file holds the moved menu, a symlink's file is written and the
  link kept, the mode kept; a move over text that changed on disk is refused and writes
  nothing; `DocsNavChanged` reaches every session (two peers, as S4's `DocsPageChanged`
  test).
- **The menu**: every list is a sortable of one group and drags only by the grip (the
  sortable's `handle`); a drop writes `mkdocs.yml`, and two menus on one state both show the
  new order; a folded section stays folded across the redraw; a refused drop (a section left
  empty; the file changed since the menu drew) leaves the file as it was, draws the file's
  order and says why; a menu with no `nav:` has no grip; the watch redraws the menu on a
  change on disk on the timer and on focus, and only while the menu is shown; an unreadable
  `mkdocs.yml` shows the error, and once it is mended the menu comes back.
- **Agents**: the library's Farmhand tools are exactly S3's and S4's seven.

### The live check

By S4's route: this plan's core worktree with the library's worktree installed into its
environment (`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review`, and
`ruamel.yaml`), `python3 dev/scripts/studio.py start` with `haywire-studio` left off the
`PATH`; the agent connects its Farmhand bridge with `farmhand_studio_connect` and the port
`start` printed. The moves are made on the worktree's own `mkdocs.yml`; they are dropped with
`git checkout -- mkdocs.yml` once the round is recorded, and the core pull request carries
none of them.

Before asking the person, the agent checks what it can reach: the menu draws with its grips
(`haybale-studio_verify_component`), and the error ledger stays empty.

The person's checks, as a Questionnaire: move a page within its section; move a page into
another section; move a whole tab; a second browser tab (a second session) shows each move in
its menu; the agent changes `mkdocs.yml` on disk with its own tools and the menu redraws
within a second; dragging the last page out of a section is refused, the page goes back and a
notice says why. After each move the agent records `git diff mkdocs.yml` in the pull request:
only the moved lines. The agent stops the studio once the rounds are recorded.

Round 1 passed. It found one thing left for after S5: a drop aimed at the gap between two
tabs lands in the deepest open list above the gap
([Issue-8 (docs-review)](https://github.com/going-haywire/haybale-docs-review/issues/8)).

## Decisions

1. **How a move is written.** 12 a: "written through ruamel.yaml in round-trip mode, with a
   rule that keeps an entry's own comment lines with it and leaves blank lines and section
   comments in place". The design's spike found that ruamel.yaml keeps a comment or a blank
   line as a token attached to the entry *before* it, the deepest last one when that entry is
   a section, so the blank line that closes a tab travels with the tab's last page.
   a) ruamel.yaml writes. The move is made in ruamel.yaml's tree; every comment token of
   `nav:` is taken off and put back where the rule says; `nav:` is dumped with the
   indentation guessed from the file, and the dumped lines replace the file's `nav:` lines.
   It works through ruamel.yaml's internals (`.ca`, `CommentToken`; there is no interface for
   blank lines), and a file whose `nav:` ruamel.yaml does not dump back unchanged
   (indentation it does not guess, long lines, quoting) is refused before any move.
   b) ruamel.yaml reads, the lines move. ruamel.yaml reads the file in round-trip mode and
   gives every entry's lines; the move cuts those lines and puts them back re-indented, as
   *The move* says; ruamel.yaml reads the result, which must be the old menu with the entry
   moved, or nothing is written. Every other line stays byte for byte by construction, in any
   indentation; only ruamel.yaml's line positions (`lc`) are used. These are 12 b's
   mechanics, with ruamel.yaml as the parser and the check instead of a parser of our own.
   Recommended: b, the live check's "the diff shows only the moved lines" then holds by
   construction, and the probe showed it on core's file (643 of 643 moves and their moves
   back).
2. **Where a drop may go.** The design names drag and drop; it does not say whether an
   entry may change level.
   a) Into any list of `nav:`: a page may leave its section for the level above, or become a
   top-level entry (a tab of its own in core's Material theme); a section may go into another
   section; nothing goes into itself. All lists are one SortableJS group.
   b) Only within its own level: a page three deep into another list three deep, a tab among
   the tabs. One SortableJS group per depth.
   Recommended: a, the tree shows the file as it is, mkdocs reads any nesting, and the diff
   shows each move.
3. **A section left empty.** Dragging the last entry out of a section leaves
   `- Concepts:` with nothing under it, which mkdocs refuses ("Expected nav to be a list, got
   None").
   a) Refused: the entry goes back, and the notice says to move the section itself or edit
   `mkdocs.yml`.
   b) The emptied section is removed with the move, its own comment lines with it.
   c) Written as `- Concepts: []`, which mkdocs builds as an empty section; the menu shows it
   and takes drops into it.
   Recommended: a, a drop only moves; nothing disappears or appears as a side effect.
4. **Blank lines** (12 a: "leaves blank lines … in place"). Core's tabs are separated by blank
   lines; the entries inside a tab are not. Moving the *Build* tab between *Develop* and
   *Reference*:
   a) Strictly in place: no blank line moves or appears. *Build* lands directly above
   *Reference* with no blank line between them, and two blank lines stand where it was.
   b) Blank lines separate siblings. Where an entry leaves, the siblings around it keep one
   separator: two blank lines that meet become one; when the last entry of a list leaves, the
   blank lines above it go too; when the first leaves, no blank line stays under the list's
   opening line. Where it lands, it is separated from its new neighbours as they are from
   each other: between tabs a blank line on each side, inside a section none. Moving *Build*
   back restores the file.
   Recommended: b, the file reads as a person would have written it, and a move and its move
   back restore the file (643 of 643 on core's file).
5. **Undo.**
   a) None in the studio: git holds every version, and dragging the entry back restores the
   file (decision 4 b); the studio does not undo a page's save either (9.2 a).
   b) Undo and Redo in the menu: `Mod+Z` and `Mod+Shift+Z` while the menu is the target of
   the keys (the `Undo` and `Redo` commands, as the graph editor claims them), and *Undo* on
   the notice after a move. An undo writes back the file as it was before the move, only
   while the file is still as the move left it; the history is this session's, and any other
   change of `mkdocs.yml` clears it.
   Recommended: a, each move is one drag to reverse and restores the file, and the menu is
   no place for a second history beside git's.
6. **New public names.** The design names `DocsNavChanged`; the rest is new.
   a) `move_entry(text, source, target, index)` and `NavMoveRefused` (a `Refusal`, the reason
   in its message) in `docsite/nav_move.py`; an address is a `NavAddress`, a tuple of
   indices; `DocsSiteState.move_nav_entry(source, target, index, *, over)` and
   `NavChangedOnDisk` (a `Refusal`, as `PageChangedOnDisk`); `Site.text`, the text of
   `mkdocs.yml` the site was read from. `DocsNavChanged` carries no field.
   b) The owner's names.
   Recommended: a, the names follow S4's (`write(…, over=…)`, `PageChangedOnDisk`).

Recommended: 1 b · 2 a · 3 a · 4 b · 5 a · 6 a.
Answered by the owner 2027-01-02: **1 b · 2 a · 3 a · 4 b · 5 a · 6 a**.

S5 comes as one pull request in going-haywire/haybale-docs-review, a commit per task below:
the estimate is about 1,200 lines with tests, S3's size (1,207).

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s5`), before any code; the
   owner's word on decisions 1–6. The design's *Status* line says S4 landed.
2. **The move**: `docsite/nav_move.py`, the nav fixture, their tests.
3. **Writing the menu**: `Site.text`, `DocsSiteState.move_nav_entry`, the shared file
   replacement, `DocsNavChanged`; their tests.
4. **The menu**: the grips, the sortables, the drop, the redraw that keeps folds and scroll,
   the refusals; the watch; their tests.
5. **Agents**: the test that the library's tools are S3's and S4's seven.
6. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
7. **The live check** as above; its rounds in the pull request's *Live check*.
8. **Mark S5** in the design's *Slices* table and its *Status* line, with the pull request,
   and this plan's *Status*.
