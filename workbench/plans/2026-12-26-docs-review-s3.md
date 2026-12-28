# Docs review editor, S3: agent

| | |
|---|---|
| Status | planned 2026-12-26; decisions answered (1 a, 2 a, 3 a); landed 2026-12-27 in [PR-5 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/5), merge [143c6ca](https://github.com/going-haywire/haybale-docs-review/commit/143c6ca1786f23860b6bbe01125ae1216eb9e5f4), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/52175081910), live check passed in round 1; S3 marked in the design's *Slices* table |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S3 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S3; *The design, as decided*; round 1, 9 a and 10 a; round 1b, 9 b; round 2, 16 a, 18.2 a and 19 a |
| Branch | going-haywire/haybale-docs-review `feat/s3-agent` (the code); core `docs/review-s3` (this plan and the design's table) |

**Goal.** An agent attached to the studio reads and answers the person's comments through
Farmhand: it lists a page's threads, reads one thread whole, reads the page's lines with the
numbers the threads carry, replies, resolves, and shows the person a page at a line. A reply
or a resolve shows in every open tab of the page at once. The agent learns of new comments
when the person tells it (10 a); *Send to agent* is S7. The edit tool (9 b) is S4.

**Decided before this plan** (the design, every round; S0; S1; S2): six tools, each
`haybale-docs-review_…` (16 a): `list_comments` (tier `view`; page, anchor, quote, status),
`get_comment` (`view`; one thread in full), `read_page` (`view`; numbered lines, windowed like
`read_component_source`), `reveal_page` (`view`; shows a page at a line in the person's
studio), `reply_to_comment` (`edit`) and `resolve_comment` (`edit`) (19 a); a reveal goes
through `RevealDocsPage`, which `DocsPageEditor` claims (18.2 a); a change goes through
`DocsCommentsState`, which publishes the cross-session `DocsCommentsChanged` (S2); an agent's
comment records the side `agent` (S2, *Who wrote it*). No new dependency.

## What S3 builds

### The tools

Two modules in a new `farmhands/` folder, which the library registers with
`FarmhandRegistry` as haybale-studio does (its `__init__.py` L56): `farmhands/comments.py`
(list, get, reply, resolve) and `farmhands/pages.py` (read, reveal). Each tool reaches the
states with `ctx.state(DocsCommentsState)` and `ctx.state(DocsSiteState)`, as
[`farmhands/questionnaire.py`](../../barn/haybale-studio/haybale_studio/farmhands/questionnaire.py)
L61 does. Every expected failure is a `FarmhandError` with a stable code (decision 1).

- **`list_comments`** (`page`, `status`, `detail`, `limit`, `offset`): the threads, every
  page's or one page's, `open` by default (`resolved` or `all` on request), sorted by page
  and line, one page of rows by `limit` and `offset` with `truncation_note()` in the
  summary. A row is short; `detail=true` gives each row the whole thread, as `get_comment`
  does. A thread on a page gone from the checkout is listed too (S2 left that to S3).
- **`get_comment`** (`id`): one thread whole: its anchor, every comment with its side,
  name and time, its status and who resolved it. A quote longer than 40 lines is cut there
  and says how long it is, since `read_page` gives the lines.
- **`read_page`** (`page`, `offset`, `limit`, `full`): the page's source, each line with its
  number, as
  [`read_component_source`](../../barn/haybale-studio/haybale_studio/farmhands/authoring.py)
  L219–269 does: 400 lines by default, `offset` lines skipped, `full=true` for the whole
  file, `total_lines`, and a `help` naming the next window. The numbers count the file's
  lines, front matter included: the numbers a thread's anchor carries. It reads the file, not
  the rendered page.
- **`reveal_page`** (`page`, `line`): publishes `RevealDocsPage(binding_id=page, line=line)`
  with `ctx.broadcast`, as `post_questionnaire` reveals the Questionnaire (L62): Farmhand
  knows no window of its own, so every open studio window shows the page, opening its tab or
  bringing it forward, scrolled to the block that holds the line (`DocsPageEditor`'s
  `@reveal_on` hook, S1). A line outside the page is refused.
- **`reply_to_comment`** (`id`, `text`): a reply with side `agent` and the caller's
  principal as its name (`ctx.principal`, `null` when authentication is off).
- **`resolve_comment`** (`id`): resolves the thread, side `agent`. A thread already resolved
  is left as it is, and the result says who resolved it and when.

A reply and a resolve go through `DocsCommentsState.reply` and `.resolve`, which write the
file and publish `DocsCommentsChanged(path)`; every session's tab of the page then draws its
threads again (S2). They run on the studio's loop, where the host calls `run()`, because the
state publishes into each session's bus at once and the signal dispatcher takes no caller
from another thread.

**Placing.** `list_comments` and `get_comment` report each thread where it is on the page
now, as the tab places it (decision 2): `DocsSiteState.page()`, then
`DocsCommentsState.placements(page)`, which also writes a thread found at other lines back to
the file (S2, decision 4). A page renders block by block (the slowest, the glossary, about
300 ms cold), so the two tools place through `ctx.offload`. `DocsSiteState` then gains a lock
around reading the site and rendering a page: its one `markdown.Markdown` is reset for each
block ([`page.py`](https://github.com/going-haywire/haybale-docs-review/blob/master/barn/haybale-docs-review/haybale_docs_review/docsite/page.py)
L128), so a tool's render and a tab's must not run at once.

**Which pages** `read_page` and `reveal_page` take: decision 3.

### Tests

By [coding standards, V](../../docs/reference/coding-standards.md#v-tests): the Farmhand seam,
input to result (each tool's `run` with a `FarmhandContext`, the library system loaded, the
fixture site as the checkout): error codes, ids, lines and counts, never wording.

- **The tools**: each is named `haybale-docs-review_<id>` and declares its tier (`view` for
  the four readers, `edit` for reply and resolve).
- **`list_comments`**: a page's open threads with their lines; a thread moved by lines added
  above it reports its new lines; one whose quote is gone and one that lost its heading too;
  one on a page gone from the checkout; `status` filters; `limit` and `offset` with the note;
  `detail=true` carries the comments; an unreadable comments file is `comments_unreadable`.
- **`get_comment`**: the thread whole; an unknown id is `comment_not_found`; a quote past 40
  lines is cut and says its length.
- **`read_page`**: the lines numbered from 1, front matter counted, the same lines a thread's
  anchor names; a window by `offset` and `limit`, its note and the next offset; `full=true`;
  a path that is not a page is `page_not_found` (decision 3's cases).
- **`reveal_page`**: every session receives `RevealDocsPage` with the page and the line (two
  peers); a line past the page's end and line 0 are `line_out_of_range`; a path that is not a
  page is `page_not_found`.
- **`reply_to_comment` and `resolve_comment`**: the file records side `agent` and the
  principal; every session receives `DocsCommentsChanged` for the page (two peers); an open
  tab of the page shows the agent's reply, and hides the resolved thread (the `user`
  fixture); a blank reply is `empty_text`; an unknown id is `comment_not_found`; a resolved
  thread stays as it was resolved.

### The live check

By S1's and S2's route: this plan's core worktree with the library's worktree installed into
its environment (`uv pip install --no-deps -e <library worktree>/barn/haybale-docs-review`,
and `ruamel.yaml`), `python3 dev/scripts/studio.py start` with `haywire-studio` left off the
`PATH`. The agent calls the tools against that studio from its own session: the Farmhand
bridge finds only its own folder's studio, so the agent connects it to the worktree's studio
with `farmhand_studio_connect` and the port `studio.py start` printed; the six tools then
appear as `haybale-docs-review_…`.

Before asking the person, the agent checks every tool itself against threads it writes into
the worktree's comments file, in S2's shape.

The person's checks, as a Questionnaire, on a page the agent names: comment on two blocks and
tell the agent; the agent lists them (`list_comments page=…`), reads one (`get_comment`) and
its lines (`read_page`), and records those results in the pull request; with the page's tab
open, the agent replies to one thread and the reply shows in the tab at once; it resolves the
other and the thread leaves the tab at once, found under the resolved toggle; the agent reveals
another page at a line and the page opens there. The agent stops the studio once the rounds
are recorded.

## Decisions

1. **What the tools return.** An agent reads every field, so the names are public.
   a) As below. Rows keep to what lets the agent choose a thread; `detail=true` and
   `get_comment` give the rest.

   `list_comments`, one row:

   ```json
   {"id": "5f3a9c1e", "page": "docs/collaboration/workflow.md", "lines": [133, 133],
    "found": "quote", "status": "open", "last_by": "person",
    "quote": "Ask for one only when you are confident everything works."}
   ```

   `lines` where it is now (decision 2); `found`: `quote`, `heading` (its text changed, it
   sits at its chapter), `outdated` (neither: the lines it had), or `unplaced` (its page is
   gone, or `mkdocs.yml` cannot be read; the lines it had, the summary says why);
   `last_by`: the side of the thread's last comment; `quote`: its first line, at most 100
   characters, `…` when cut. A `summary` ("3 open threads on 2 pages, 1 outdated.") and a
   `help` naming `get_comment` and `read_page` with the first row's id and lines.

   `get_comment`, and each row with `detail=true`:

   ```json
   {"id": "5f3a9c1e", "page": "docs/collaboration/workflow.md", "kind": "selection",
    "lines": [133, 133], "found": "quote",
    "headings": ["Working through branches and pull requests", "Live check"],
    "quote": "Ask for one only when you are confident everything works.",
    "status": "open",
    "comments": [{"by": "person", "name": null, "at": "2026-12-25T14:03:11+00:00", "text": "Too strong?"}],
    "resolved": null}
   ```

   with `quote_lines` when the quote was cut, and for `get_comment` a `summary` and a `help`
   naming `read_page` with a window around the lines, `reply_to_comment` and
   `resolve_comment`.

   `read_page`: `summary`, `page`, `total_lines`, `source` (`"133\tAsk for one only…"`, one
   line each), and `help` when cut. `reveal_page`: `summary`. `reply_to_comment` and
   `resolve_comment`: `summary`, `id`, `page`, `status`, `comments` (how many).

   Error codes: `page_not_found`, `line_out_of_range`, `comment_not_found`, `empty_text`,
   `comments_unreadable` (with the file in `ids`; nothing was written).
   b) The owner's names or fields.
   Recommended: a, the file's names (S2, decision 2) wherever a field is in the file.
   **Decided 2026-12-26: a.**
2. **Which lines the tools report.** The file keeps the lines a thread was last found at
   (S2, decision 4); an open agent's own edit moves the text before the person shows the page
   again.
   a) Placed on the page as it is now, as the tab places it, with `found`; the moved lines go
   back to the file, as the tab writes them. Costs one render of each listed page, cached
   for the tab after.
   b) As the file keeps them: no render, but wrong after any edit above a thread until the
   person opens the page.
   Recommended: a, the agent reads and edits by these numbers.
   **Decided 2026-12-26: a.**
3. **Which pages `read_page` and `reveal_page` take.** `DocsSiteState.is_page` takes any
   `.md` file of the checkout (a relative path, no `..`), the pages the page tab opens today;
   it follows a symlink wherever it leads.
   a) Those pages, with the symlink resolved and kept inside the checkout, a check that
   `is_page` gains, so the page tab follows it too: the agent reads what the person can
   open and comment on.
   b) Only the site's pages, under `docs_dir`, until S6 adds single pages: narrower than
   what the tab opens, so a thread could sit on a page the agent cannot read.
   Recommended: a, reading a page changes nothing, and the tab and the tools then agree.
   **Decided 2026-12-26: a.**

Recommended: 1 a · 2 a · 3 a. Answered by the owner 2026-12-26: **1 a · 2 a · 3 a**.

## Tasks

1. **This plan**, a draft pull request in core (`docs/review-s3`), before any code; the
   owner's word on decisions 1–3.
2. **`farmhands/`** registered; `list_comments` and `get_comment`, placing through
   `ctx.offload`, the lock in `DocsSiteState`, and their tests.
3. **`read_page` and `reveal_page`**, decision 3's check in `is_page`, and their tests.
4. **`reply_to_comment` and `resolve_comment`**, and their tests, the open tab's included.
5. **Checks** as CI runs them (`ruff check`, `ruff format --check`, `pytest`, each with
   `uv run --frozen`); a draft pull request in going-haywire/haybale-docs-review; CI green.
6. **The live check** as above; its rounds in the pull request's *Live check*.
7. **Mark S3** in the design's *Slices* table, with the pull request, and this plan's
   *Status*.
