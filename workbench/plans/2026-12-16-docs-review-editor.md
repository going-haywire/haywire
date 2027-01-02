# Docs review editor: design

| | |
|---|---|
| Status | decided 2026-12-24 (round 1, 2026-12-17: 1 c 2 b 3 a 4 a 5 a 6 a 7 a 8 a 10 b 12 a 13 a 14 b; round 1b: 9 b 9.1 a 9.2 a 9.3 a 11 c 15 a; round 2: 16 a 17.1 a 17.2 a 17.3 a 18.1 a 18.2 a 19 a 20 a 21 a 22.1 a 22.2 a); S0 and S1 landed 2026-12-25, S2 landed 2026-12-26, S3 landed 2026-12-27, S4 and S5 landed 2027-01-02, S6–S7 open |
| Issue | [#548](https://github.com/going-haywire/haywire/issues/548), follows the stopped artifact trial [#470](https://github.com/going-haywire/haywire/issues/470) (its log is the first input) |

## Problem

The owner wants to read the docs as rendered pages, comment on chapters, paragraphs and
selected text, edit the text, rearrange the menu, and talk with an agent beside the page.
No existing tool does all of it, and the artifact trial stopped at setup: the artifact tool
must read every file before it publishes, and the built site is about ten million tokens
(#470's log).

Settled before this design (owner, 2026-12-16):

- **1b**: an in-studio docs review editor in its own optional library; rendered page plus
  raw markdown; comments reach an agent over Farmhand.
- **2a** as the first lean for editing: click a block to edit its markdown in place, plus a
  switch to raw markdown for the whole file. Rejected for now: true WYSIWYG (2b), and the
  `mkdocs serve` site with a comment layer on top (2c).

## The design, as decided

- **What it is.** `haybale-docs-review`, a library in an org repository of the same name,
  not in the marketplace; the umbrella's full studio loads it (1 c, 16 a). It depends on
  `haybale-studio`, and on haybale-agents from S7 (22.2 a); nothing depends on it, and a
  test in its repository holds the optionality contract. It reviews the docs of the
  checkout the studio runs in: the site of its `mkdocs.yml`, later its other markdown as
  single pages (2 b, S6). Edits land on disk in that checkout; the task's agent commits
  (13 a).
- **Editors**, at tier `edit`. `DocsMenuEditor` in ACTION: the `nav:` tree as the page
  picker, later drag and drop written through ruamel.yaml (17.2 a, 12 a). `DocsPageEditor`
  in EDIT, one tab per page, the page's path as binding id (17.1 a): the page rendered by
  Python-Markdown with `mkdocs.yml`'s extensions in the studio's theme (3 a), block by
  block, each block with its source lines (4 a); a click on a block edits its lines in
  CodeMirror, and a raw switch shows the whole file in the same tab (6 a); blocks that
  differ from the last commit are marked (9.2 a); comment threads sit beside their blocks,
  outdated ones at the top (17.3 a, 7 a). A snippet block shows its directive with a link to
  its source (4 a). Generated pages are read-only, comments allowed (5 a).
- **States**, app states (18.1 a). `DocsSiteState` reads `mkdocs.yml` with ruamel.yaml
  (21 a), holds the pages, their block maps and stamps, makes every write to a page, and
  knows which pages have unsaved changes in any session. `DocsCommentsState` holds the
  threads, anchored by file, line range, quote and heading path and re-anchored by quote,
  then heading path, in one JSON file in the checkout's `.haywire/` (7 a, 8 a).
- **Signals** (18.2 a): `DocsPageChanged(path)`, `DocsCommentsChanged(path)` and
  `DocsNavChanged`, cross-session; `RevealDocsPage(path, line)`, which `DocsPageEditor`
  claims with `@reveal_on`.
- **Farmhand tools** (19 a): `list_comments`, `get_comment`, `read_page` and `reveal_page`
  at tier `view`; `reply_to_comment`, `resolve_comment` and `edit_page` at tier `edit`.
  `edit_page` takes `page`, `old_text` and `new_text`, `old_text` found exactly once
  (9.1 a); it writes to disk at once, is refused over unsaved changes and commits nothing
  (9.2 a); it touches only existing hand-written pages under `docs_dir`, symlinks resolved,
  never `mkdocs.yml`, `.haywire/`, `.git`, configuration or a `--8<--` line (9.3 a).
- **The file watch** (20 a): a page tab that is shown compares its page's and
  `mkdocs.yml`'s stamps once a second and on focus; a change redraws it, or, over unsaved
  changes, marks the tab *changed on disk*.
- **The agent.** Any agent reads and answers comments through the tools once the person
  says they are in (10 a's polling stays possible). *Send to agent* (S7, 10 b) prompts this
  session's visible, ready chat through a signal haybale-agents declares and claims; the
  library never imports `ChatState` (11 c). A sandboxed agent edits through `edit_page`; an
  open agent may also use its own tools (9 b).
- **What it does not do.** No true WYSIWYG and no `mkdocs serve` site with a comment layer
  (rejected before this design); no git from the studio (13 a); no pages created, deleted
  or renamed by an agent; no tool for one agent to prompt another (15 a).
- **New dependencies of the library:** `markdown`, `pymdown-extensions`, `markdown-it-py`,
  `ruamel.yaml`; haybale-agents from S7.
- **Outside its repository.** Core: no change known. haybale-agents: the prompt signal, its
  claim and tests (S7), and a line in its guide's page 50 once the library ships
  (agents ◆ lead). The umbrella: the new repository's entry (S0). Creating the repository
  in the org is the owner's act or needs the owner's approval.

## What exists

| Part | What it gives | Where |
|---|---|---|
| Code editor | CodeMirror, a Preview tab rendered with NiceGUI's `ui.markdown` (markdown2: no admonitions, no snippets, no source lines), save, the dirty mark and close consent | [`code_editor.py`](../../barn/haybale-studio/haybale_studio/editors/code_editor.py) L221–265, L301–314, L398–439 |
| Component Detail | a generated library page through `ui.markdown`, styled by `hw-doc` | [`component_docs_editor.py`](../../barn/haybale-studio/haybale_studio/editors/component_docs_editor.py) L188–192; CSS in [`shell.py`](../../packages/haywire-core/src/haywire/ui/app/shell.py) L692 |
| Agents guide (haybale-agents) | Markdown pages in an editor: relative links turn the page, `#heading` links scroll | [`guide_editor.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/editors/guide_editor.py) |
| Chat (haybale-agents) | an agent started by the studio over ACP, in the ASIDE slot, one tab per agent; `Chat.send(text)` prompts it | [`chat_editor.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/editors/chat_editor.py) L99–106, [`session.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/chat/session.py) L513–531 |
| Questionnaire | the round trip to copy: the agent posts, the person answers in ASIDE, the agent reads the answers with a Farmhand tool; stored as JSON in `library_storage_dir` | [`questionnaire_state.py`](../../barn/haybale-studio/haybale_studio/states/questionnaire_state.py) L120, [`farmhands/questionnaire.py`](../../barn/haybale-studio/haybale_studio/farmhands/questionnaire.py) |
| Optionality contract | nothing imports the library or depends on it; it depends on `haybale-studio`; a test holds it | [marketplace canon](../../docs/haybale/marketplace/marketplace-canon.md), `tests/marketplace/test_optional_marketplace.py` |
| An unpublished barn library | versioned with the release, published nowhere | `lockstep_unpublished` in [`pyproject.toml`](../../pyproject.toml) L312–316 (haybale-example, haybale-testing) |
| Farmhand push | `tools/list_changed`, `resources/list_changed`, and progress as log messages; nothing that prompts an agent | [`host.py`](../../packages/haywire-studio/src/haywire_studio/farmhand/host.py) L228–234, L300–306 |

What the hand-written pages use (197 pages, 101 of them ADRs; median 70 lines, the longest
1847): tables on 88 pages, `--8<--` snippets on 21, mermaid on 15, admonitions on 5, HTML
comments on 3; no footnotes, reference links, attribute lists, content tabs, task lists or
definition lists. Nothing ties one block of a page to another.

Org libraries have no docs site: their docs are generated by `haywire docs` (README,
OVERVIEW, QUICKREF, `docs/*.md`, which CI regenerates and compares), plus hand-written
`NOTES.md` and, in haybale-agents, a `guide/` folder. Their `developer-docs` points at
core's `docs/`.

Pushing to an agent: Claude Code's *channels* (an MCP server pushes
`notifications/claude/channel`) are a research preview, and Claude Code ignores them when it
runs through the Agent SDK, which is how T3 runs it
([channels reference](https://code.claude.com/docs/en/channels-reference.md#test-during-the-research-preview)).
No documented MCP notification wakes a T3 session. The one path where the studio can prompt
an agent is haybale-agents' Chat, which starts the agent itself.

## Spikes

Both in [`workbench/playground/docs-review/`](../playground/docs-review/), run from the
repository root.

**Block map** ([`block_map_spike.py`](../playground/docs-review/block_map_spike.py)):
markdown-it-py splits a page into top-level blocks, each with its source line range; each
block is rendered alone by Python-Markdown configured from `mkdocs.yml` (the site's own
extension list, read with mkdocs' config loader); the blocks' HTML joined is compared with
the whole page rendered at once. Three merge rules adapt CommonMark's blocks to
Python-Markdown's dialect (an admonition's indented body; a block with no blank line before
it; a quote after a quote). Result: **197 of 197 pages identical**, once page-wide counters
are ignored (code-line anchors and the `_1` on a repeated heading id, which the editor would
number itself). Snippets expand inside their block. Median 10 blocks a page, the most 407
(the design guide); the slowest page, the glossary, takes 304 ms block by block against
236 ms whole.

**Menu round trip** ([`nav_roundtrip_spike.py`](../playground/docs-review/nav_roundtrip_spike.py),
`uv run --with ruamel.yaml`): ruamel.yaml loads and writes `mkdocs.yml` back with **no
difference** (comments and `!!python/name` kept). Moving *Flow meters* to Use › Concepts
works, but the blank line that closes the Use tab travels with the last item before it, so
a move needs a rule for the comments and blank lines around an entry. ruamel.yaml is not a
dependency of the workspace today.

## Decisions

Round 1, asked 2026-12-16. Recommended: 1 a · 2 b · 3 a · 4 a · 5 a · 6 a · 7 a · 8 a · 9 a · 10 a · 11 a · 12 a · 13 a · 14 b.
Answered by the owner 2026-12-17: **1 c · 2 b · 3 a · 4 a · 5 a · 6 a · 7 a · 8 a · 10 b ·
12 a · 13 a · 14 b**; 9 and 11 asked again in round 1b below. Each decision below carries
its answer; the options are kept as asked.

1. **Where the library lives.**
   a) `barn/` in core, in `lockstep_unpublished` beside haybale-testing: next to the docs and
   the `mkdocs.yml` it reads, tested by core's CI, never in a user's marketplace. b) `barn/`,
   published: every user could install a tool that works only in a checkout with a docs
   site. c) An org repository of its own, like haybale-agents: its own releases, but every
   change to the docs pipeline becomes a change across two repositories.
   Optionality, any option: the marketplace's contract (depends on `haybale-studio`, nothing
   imports it or depends on it, no branch for its absence, a test like
   `test_optional_marketplace.py`).
   **Decided 2026-12-17: c**, and not added to the marketplace. The library depends on
   haybale-agents and prompts an agent through its Chat (10 b); the owner notes that this
   needs new features in haybale-agents, and Farmhand tools in both libraries. What follows
   from it: outside the marketplace it reaches a studio through the umbrella's full studio,
   which loads every library of every repository the umbrella holds
   ([workflow](../../docs/collaboration/workflow.md), *Parallel sessions*), so the
   umbrella must include the new repository; it depends on `haybale-studio` and
   haybale-agents, nothing depends on it, and its own repository holds the optionality test;
   a change to core's `mkdocs.yml` (a new extension) can break it from another repository;
   reading `mkdocs.yml` without mkdocs needs a loader that resolves its `!!python/name` tag
   (round 2).
2. **Which docs.**
   a) Core's site only. b) The site of the checkout the studio runs in (`mkdocs.yml` and its
   `docs_dir`), plus any other markdown file of that checkout as a single page without a
   menu (`NOTES.md`, a guide page): an org library gets it by running the studio in its own
   worktree. c) Every org repository's docs from one studio, across checkouts.
   **Decided 2026-12-17: b.**
3. **How the page renders.**
   a) The site's renderer: Python-Markdown with `mkdocs.yml`'s extension list, in the
   studio's theme (`hw-doc`) with styles of its own for admonitions, highlighted code and
   mermaid; Material's CSS and JS are not used. The library depends on `markdown`,
   `pymdown-extensions` and `markdown-it-py` (dev dependencies today, through mkdocs).
   b) NiceGUI's `ui.markdown`, as the Code Editor's preview: no admonitions, snippets shown
   as directives, no source lines. c) The built Material site in a frame: its exact look, no
   way back to source lines (2c).
   **Decided 2026-12-17: a.**
4. **Mapping a rendered block to its lines.**
   a) The spike's method: markdown-it-py blocks with line ranges and the three merge rules,
   each block rendered alone and carrying its range; a click opens CodeMirror on exactly
   those lines, and a save splices them back into the file, leaving every other byte as it
   was. A block holding a `--8<--` snippet is not edited in place (its text lives in
   `barn/`): its lines show the directive, with a link that opens the embedded file at its
   tag. b) A Python-Markdown extension that marks lines in its own tree: no line numbers
   survive its preprocessors. c) Render the page whole and find each element's text in the
   source: ambiguous for repeated text.
   **Decided 2026-12-17: a.**
5. **Generated pages** (API and CLI reference, the ADR index, library docs).
   a) Shown read-only, comments allowed; the comment names the page and the agent changes
   the source (a docstring, a decorator, `haybale.toml`). A generated page not built in this
   checkout says how to build it. b) Left out of the editor. c) Edited in place, mapped back
   to the docstring: a second mapping, through `generate_reference.py` and `haywire docs`.
   **Decided 2026-12-17: a.**
6. **The whole-file raw switch.**
   a) A raw mode inside the same tab (CodeMirror over the whole file), reusing the Code
   Editor's patterns (dirty mark, close consent, `Save`): one tab, one buffer per file.
   b) *Raw* opens the file in the Code Editor through `RevealSource`: no new raw view, but
   two tabs can then hold unsaved changes to one file.
   **Decided 2026-12-17: a.**
7. **Comment anchors.**
   a) Anchored to the source: file, line range, the quoted source text and the heading path
   (*Live check › When*). A chapter is a heading's lines down to the next heading of its
   level or above, a paragraph is a block, a selection is a text range inside a block (found
   in the block's source; markup inside the selection falls back to the whole block). After
   an edit a comment finds its place by its quote, then by its heading path; one that finds
   neither is listed at the top of the page as outdated. b) Anchored to the rendered text
   only (quote with prefix and suffix, as web annotations do): survives edits, but an agent
   gets no line numbers. c) Line numbers only: wrong after the first edit above.
   **Decided 2026-12-17: a.**
8. **Comment storage and lifetime.**
   a) One JSON file in the reviewed checkout's `.haywire/` (gitignored): comments belong to
   that checkout's text and line numbers, live as long as the review's worktree, and any
   agent can read the file without Farmhand. A comment is a thread (the person's comment,
   replies from either side), `open` until someone resolves it; resolved threads stay until
   cleared. b) A committed file (`workbench/reviews/…`): shared across machines, noise in
   every diff. c) `library_storage_dir` (`~/.haywire/db/…`), keyed by checkout: survives the
   worktree, and is shared by every worktree's studio on the machine.
   **Decided 2026-12-17: a.**
9. **The agent's Farmhand tools.**
   a) Read and answer only: list the comments (page, anchor, quote, status; detail on
   request), reply, resolve, and reveal a page at a line in the person's studio. The agent
   edits the files with its own tools; the editor notices a changed file and redraws.
   b) As a, plus an edit tool (replace these lines of this page), so an agent without file
   tools (haybale-agents' *sandboxed* agent) can edit too.
   **Asked again** (owner 2026-12-17: leans to b, "we might want to work with agents that
   are sandboxed"): round 1b below. **Decided 2026-12-24: b**, shaped by 9.1 a, 9.2 a and
   9.3 a (round 1b).
10. **How an agent learns of a new comment.**
    a) It polls: the person tells the agent the comments are in, and it calls the list tool,
    as with a Questionnaire. Works with every agent today. b) Pushed through haybale-agents'
    Chat: *Send to agent* prompts a chat agent with the comments, through a signal the Chat
    claims, so neither library imports the other (shape below). c) A Farmhand tool that waits
    until a comment arrives: holds the agent's turn, and ends at the client's timeout.
    d) Claude Code channels: a research preview, not available under T3.
    Recommended: a now; b as a later slice.
    *agents ◆ lead (2026-12-16), input, not a decision:* agrees with a now and b later, and
    would accept b in this shape. The signal is a shared contract in core
    (`haywire.api.workbench`), for example `PromptAgent(text: str, source: str)`, in neither
    library; adding it is a core change, the owner's word. haybale-agents claims it only for
    this session's visible chat and only while that chat is ready, sending it with
    `Chat.send(text, by=source)` ([`session.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/chat/session.py)
    L513). With no ready chat nothing is sent and the sender is told: it never starts an
    agent, never queues, never picks a hidden chat. The prompt shows in the transcript as a
    user turn marked with its source. Only a person's click (*Send to agent*) sends one. Core
    owns the signal; haybale-agents owns the claim and its tests.
    **Decided 2026-12-17: b**, with the signal declared by haybale-agents rather than core:
    the owner has no objection to the review library depending on haybale-agents (1 c), so
    no core change is needed; otherwise as in agents ◆ lead's shape above. haybale-agents
    already declares session signals that carry a payload, `ShowChat` and `ShowGuide`
    ([`signals.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/chat/signals.py)
    L46–57); the prompt signal would sit beside them. A signal returns nothing to its
    sender, so "the sender is told" means haybale-agents tells the person who clicked;
    the review editor can grey out *Send to agent* only if haybale-agents offers a public
    way to ask whether this session has a ready chat (agents ◆ lead's call, in round 2).
    In the slices it stays where 14 b puts it, last.
11. **The chat beside the page.**
    a) haybale-agents' Chat as it is, in ASIDE beside the review editor, which sits in EDIT:
    no coupling until 10 b. To edit the docs the chat agent is an *open* agent started from
    the review's worktree (or 9 b). b) A chat of the review library's own: a second agent
    client. c) The review library depends on haybale-agents and drives its `ChatState`.
    *agents ◆ lead (2026-12-16), input, not a decision:* a is sound with the Chat as it
    stands. An *open* agent may start in the project volume: run the studio from the review's
    worktree and choose *Starts in: project*. An open agent needs the `admin` principal, and
    its own file tools edit the docs. A *sandboxed* agent can only read and comment through
    Farmhand, unless 9 b adds an edit tool. Against b: it duplicates haybale-agents' ACP
    client (recipes, sandboxing, permissions, sign-in, lifecycle) and would drift from it.
    Against c: a hard dependency on the internal `ChatState`, not a public API; ask for a
    signal, not an import.
    **Asked again** (owner 2026-12-17: leans to c, read as a signal with no tight coupling,
    plus a Farmhand tool that edits files, close to how agents edit files now, unless an
    *open* agent works better): round 1b below. **Decided 2026-12-24: c**, as round 1b
    words it.
12. **Rearranging the menu.**
    a) A tree of `nav:` with drag and drop, written through ruamel.yaml in round-trip mode
    (new dependency), with a rule that keeps an entry's own comment lines with it and leaves
    blank lines and section comments in place. b) Moving the entry's lines as text, with
    re-indentation: no dependency, a YAML parser of our own for one shape. c) No menu editor:
    a comment on the menu asks the agent to move the entry.
    **Decided 2026-12-17: a.**
13. **Where edits land.**
    a) In the checkout the studio runs in, saved to disk only; the agent of that checkout's
    task commits, pushes and opens the pull request, as the workflow says. A review runs in
    a task's worktree (the main folder stays on `master` and holds no task work,
    [workflow](../../docs/collaboration/workflow.md), *Parallel sessions*); the editor shows
    the checkout and its branch, and warns on the default branch. b) A docs checkout named in
    a setting, any folder. c) The editor makes a worktree and a branch of its own for each
    review: git from the studio, a second way to start a task.
    **Decided 2026-12-17: a.**
14. **Order of the slices.**
    a) Read, edit, comment, agent, menu. b) Read, comment, agent, edit, menu: the review loop
    with an agent works before editing does, and comments need only the block map. Either
    way, later: single pages outside the site (2 b), *Send to agent* (10 b).
    **Decided 2026-12-17: b.**

### Round 1b: 9 and 11 again

Asked 2026-12-17, decided 2026-12-24 as recommended. What the closer look found:

- **How agents edit files now.** The Chat offers the agent no file or terminal capability
  ([`session.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/chat/session.py)
  L1–9, L692–694; `_ChatClient` L351–369). An *open* agent edits with its own tools, in its
  own process; its permission requests become cards in the transcript that wait for a
  person (L366, L1099). A *sandboxed* agent's recipe turns its own shell, file and web
  tools off, Claude Code's `Read`, `Write` and `Edit` among them, and it starts in its own
  folder
  ([`recipes.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/chat/recipes.py)
  L1–10, L146–170): it can neither read nor write the checkout. Only Farmhand reaches it.
- **The agent's own Edit through the studio?** ACP lets a client offer
  `fs/read_text_file` and `fs/write_text_file`, so an agent's own file tools could run
  through the studio. The installed Claude Code adapter (claude-agent-acp 0.114) never calls
  them, so for Claude Code this path does not exist; a Farmhand tool is the only way a
  sandboxed agent edits.
- **A precedent in haybale-studio.** Component source already has this pair:
  `read_component_source` (tier `view`, numbered lines, windowed) and
  `write_component_source` (tier `admin`, project-local libraries only, "git is the
  source-level undo")
  ([`authoring.py`](../../barn/haybale-studio/haybale_studio/farmhands/authoring.py)
  L1–10, L225–343). Python source needs `admin` because a hot reload runs it; markdown
  runs nothing. A sandboxed agent with an `admin` principal can already write component
  source this way.
- **A related open issue.** [#306](https://github.com/going-haywire/haywire/issues/306)
  proposes a volumes tool in haybale-studio (list and read at tier `view`, a path inside
  the volume only, symlinks resolved and checked) and leaves writes open: none, `edit`, or
  per volume. The docs edit tool answers that question for one folder. It stays the review
  library's own, since it must know the editor's unsaved buffer, the block map and the
  comments, but its rules (one root, symlinks resolved, tier `edit`) should match what
  #306 decides.
- **Consent differs per program.** Claude Code asks before a Farmhand call (a card) unless
  its settings allow the tool, Codex asks on request, OpenCode's recipe allows every bridge tool without asking
  (`recipes.py` L131–138, L173–178). The review editor is where the person sees an edit
  either way.
- **What an open agent still does better.** Fixes outside the markdown: a generated page's
  source (5 a: a docstring, a decorator, `haybale.toml`), a snippet's source in `barn/`
  (4 a), running `mkdocs build --strict`, committing (13 a). A sandboxed agent's edits are
  committed by the task's agent, as every edit is now.

No strong advice against the owner's reading: a sandboxed agent that reviews and edits text
through Farmhand works, and an open agent keeps working with its own tools (the file watch
redraws the page).

*agents ◆ lead (2026-12-17), input, not a decision:* haybale-agents has no edit tools of
its own: a sandboxed agent's shell, file and web tools are off by recipe and only Farmhand
tools remain, so "close to the agents' own edit tools" can only mean a Farmhand tool of
the review library; haybale-agents adds nothing for 9 b. 9 b changes what *Sandboxed*
means: today a sandboxed agent writes no file
([guide](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/guide/50-where-it-starts.md)
L57–59). That is acceptable only if the tool is narrow: it writes only under the reviewed
checkout's docs root (symlinks resolved; anything outside refused, `.haywire/`, `.git` and
configuration included); it changes lines of an existing page only (no create, delete or
rename unless the owner wants it); it is declared at tier `edit` at least, like other write
tools (the bridge caps tools by principal); every edit is visible in the review editor (a
diff or a changed mark) before a commit; the editor's agent commits nothing. Guide page 50
then gains a line that a library's Farmhand tools may write files, such as the review
editor's edit tool, limited to its docs folder; agents ◆ lead takes that docs PR once the
review library ships. On 10 b: haybale-agents owns the signal class, the claim and their
tests, a small PR when the review library's slice needs it. On 11 c (a signal plus a
Farmhand edit tool, no `ChatState` import): no objection; the review library depends only
on haybale-agents' public signal.

9. **The agent's Farmhand tools: b, in which shape.** Three parts.
   9.1 *The edit's shape.* a) Like the agents' own Edit tool: `page`, `old_text`,
   `new_text`; `old_text` must occur exactly once in the page's source, so a stale read
   fails loudly and a line shift above does no harm. A read tool gives the page's source
   with numbered lines, windowed like `read_component_source`. b) Replace lines `start` to
   `end`: wrong after any edit above it, unless it carries a version check. c) Write the
   whole page, like `write_component_source`: one stale read overwrites the person's edits.
   9.2 *What an edit does.* a) Written to disk at once, like an open agent's edit; the page
   redraws; git is the undo; refused while the page has unsaved changes in the editor (the
   error tells the agent to ask the person to save); the agent's reply on the comment says
   what changed. The editor marks every block that differs from the last commit (git's
   diff of the page), so each edit, the agent's, an open agent's or the person's, shows
   before the commit; the tool commits nothing (agents ◆ lead's conditions). b) A suggestion on the block that the person accepts or rejects, written
   only when accepted: nearest to a review, but a third kind of thing beside comments and
   edits, with its own storage and lifetime.
   9.3 *What it may touch, at which tier.* a) The docs root only, as agents ◆ lead asks:
   existing hand-written pages under the site's `docs_dir` in the reviewed checkout,
   symlinks resolved; no new, deleted or renamed files; never `mkdocs.yml` (the menu stays
   a person's drag, 12 a, or a comment), `.haywire/`, `.git` or configuration; never a
   `--8<--` line (snippet blocks are not edited in place, 4 a); tier `edit`, the default.
   The single pages of 2 b (`NOTES.md`, a guide page) then stay with the person and open
   agents, and in an org library's checkout, which has no site, a sandboxed agent edits
   nothing. b) As a, plus the single pages of 2 b, each an existing `.md` file of the
   checkout that the editor shows, outside hidden folders: wider than agents ◆ lead's docs
   root; could be decided with S6 instead. c) The same at tier `admin`: a sandboxed agent
   would then need the principal an open agent needs, which takes away the point. d) Any
   file of the checkout: a sandboxed agent could then change code, past its recipe.
11. **The chat beside the page: c, as the owner reads it.** a) haybale-agents' Chat with no
    coupling (round 1's a): overtaken by 1 c and 10 b. c) The review library depends on
    haybale-agents, prompts its Chat only through the signal haybale-agents declares (10 b),
    never imports `ChatState`, and the agent edits through 9's tools, so a sandboxed and an
    open agent both work. b) A chat of its own: still a second agent client.
15. **Farmhand tools in haybale-agents.** The owner expects Farmhand tools in both
    libraries. This design found none that haybale-agents needs: every tool the chat agent
    calls (list, reply, resolve, reveal, read, edit) belongs to the review library, and the
    bridge serves it to every agent; agents ◆ lead agrees (above). a) None for now;
    haybale-agents adds the signal and its claim (10 b), and a line in its guide's page 50.
    b) The tool the owner has in mind, to be named.
    *agents ◆ lead (2026-12-17), input, not a decision:* agrees with a. haybale-agents has
    no Farmhand tools today (no `@farmhand` in it), and the loop needs none: the chat agent
    reads and answers through the review library's tools, edits through its 9 b tool, and
    the editor reaches the chat through the signal. Two candidates they would not add for
    #548: a tool to post into a chat (one agent prompting another, outside 10 b's rule that
    only a person's click sends), and a read-only list of chats and their state (harmless,
    but nothing in the loop calls it). A tool the owner has in mind (b) gets its own
    haybale-agents issue and design round, not #548.

Recommended: 9 b with 9.1 a · 9.2 a · 9.3 a · 11 c · 15 a.
Answered by the owner 2026-12-24: **9 b · 9.1 a · 9.2 a · 9.3 a · 11 c · 15 a**.

### Round 2: names, classes, the file watch, slices

Asked and decided 2026-12-24, as recommended. What the code gives:

- **Editors.** Five slots: ACTION (left icon slot, navigation), CONTEXT (right icon slot),
  EDIT (centre tabs), INFO (bottom), ASIDE (beside EDIT, where the Chat sits). Tabs open
  `REQUIRED`, `ON_CONTEXT` (one tab mirroring session context) or `ON_PAYLOAD` (one tab
  per binding id)
  ([`identity.py`](../../packages/haywire-core/src/haywire/ui/editor/identity.py)
  L23–28, L43–56). The Code Editor is `ON_PAYLOAD` in EDIT
  ([`code_editor.py`](../../barn/haybale-studio/haybale_studio/editors/code_editor.py)
  L66–78); Files sits in ACTION
  ([`file_browser.py`](../../barn/haybale-studio/haybale_studio/editors/file_browser.py)
  L40–51). An editor without `requires=` is hidden below `edit`
  ([editor canon](../../docs/components/editors/editor-canon.md), *Rules*).
- **States.** `QuestionnaireState` is an `AppState` that publishes a cross-session
  `QuestionnaireChanged`
  ([`questionnaire_state.py`](../../barn/haybale-studio/haybale_studio/states/questionnaire_state.py)
  L89–93); a Farmhand tool reaches a state with `ctx.state(Cls)`
  ([`farmhands/questionnaire.py`](../../barn/haybale-studio/haybale_studio/farmhands/questionnaire.py)
  L61). haybale-agents finds the checkout with `get_workspace_root()`
  ([`chat_state.py`](https://github.com/going-haywire/haybale-agents/blob/master/barn/haybale-agents/haybale_agents/states/chat_state.py)
  L492–496).
- **Watching files.** No library watches files: core's `FileWatcher` (watchdog) is
  internal and routes library folders to registries
  ([`file_watcher.py`](../../packages/haywire-core/src/haywire/core/library/file_watcher.py)
  L298–330); haybale-audio compares a stamp (mtime, size) when it reads
  ([`devices_state.py`](../../barn/haybale-audio/haybale_audio/states/devices_state.py)
  L192–201). Several editors poll with `ui.timer` (Log, Devices, Haystack).
- **Names.** An MCP tool's name is `{library}_{registry_id}`
  ([`decorator.py`](../../packages/haywire-core/src/haywire/core/farmhand/decorator.py)
  L45). `mkdocs.yml` names the Material theme and the `search` plugin.
- **Slices of an org library.** haybale-agents was designed in core's `workbench/plans/`,
  its Status table tracking slices S0–S8, each landing as a pull request in
  going-haywire/haybale-agents, S0 making the repository
  ([research plan](2026-11-28-haybale-agents-research.md) L5–6).

16. **The library's and repository's name.** Every tool name starts with it.
    a) `haybale-docs-review`: says what it is (`haybale-docs-review_edit_page`).
    b) `haybale-review`: shorter, but "review" already means a pull request's review in the
    workflow. c) `haybale-docs`: shortest, but `haywire docs` already names the generator of
    every library's docs, and every library has a `docs/` folder.
17. **Editors and their slots.** All at tier `edit`, the default: comments and edits write
    files.
    17.1 *The page.* a) `DocsPageEditor` in EDIT, `ON_PAYLOAD`: one tab per page, the
    page's path its binding id, one buffer per tab, like the Code Editor; a reveal opens or
    brings forward the tab at a line, through a `@reveal_on` hook. b) One tab that turns
    pages (`ON_CONTEXT`), like Component Detail and the agents' Guide: one page at a time,
    and turning away from unsaved changes asks first.
    17.2 *The menu.* a) `DocsMenuEditor` in ACTION, where Files sits: the `nav:` tree as
    the page picker (S1), drag and drop later (S5). b) A column inside every page tab: no
    editor of its own, repeated in each tab. c) In CONTEXT, the right icon slot, which holds
    context for the selection.
    17.3 *The comments.* a) Inside the page tab, beside the blocks they anchor to, the
    outdated ones at the top (7 a); no editor of their own. b) A CONTEXT editor listing the
    active page's threads.
18. **States and signals.**
    18.1 a) Two app states. `DocsSiteState`: reads `mkdocs.yml`; holds the pages, their block
    maps and stamps; makes every write to a page, the person's and the edit tool's; knows
    which pages have unsaved changes in any session (9.2 a needs it, and a buffer lives in
    one session's editor). `DocsCommentsState`: threads, anchors, re-anchoring, the JSON file
    in `.haywire/`; it reads pages through `DocsSiteState`. b) One app state for both, as
    `QuestionnaireState` and `ChatState` are one each. Either way `AppState`: one checkout,
    and every session sees the same pages and comments.
    18.2 *Signals*, public names: `DocsPageChanged(path)`, `DocsCommentsChanged(path)` and
    `DocsNavChanged`, cross-session like `QuestionnaireChanged`; `RevealDocsPage(path,
    line)`, a `RevealSignal` the page editor claims. a) These. b) The owner's names.
19. **Farmhand tools**, each `haybale-docs-review_…` under 16 a: `list_comments` (view; page,
    anchor, quote, status), `get_comment` (view; one thread in full), `reply_to_comment`
    (edit), `resolve_comment` (edit), `read_page` (view; numbered lines, windowed like
    `read_component_source`), `edit_page` (edit; 9.1 a), `reveal_page` (view; shows a page at
    a line in the person's studio). a) These. b) The owner's names or tiers.
20. **The file watch** (a page or `mkdocs.yml` changed by an open agent, git or a second
    editor). a) The page editor compares its page's stamp, and `mkdocs.yml`'s, on a
    `ui.timer` once a second while its tab is shown, and on focus; a change redraws the
    page, or, over unsaved changes, marks the tab *changed on disk* and leaves the choice to
    the person. The edit tool's own writes go through `DocsSiteState` and signal at once. No
    dependency, no core change. b) A watchdog observer of the docs root in `DocsSiteState`:
    immediate, but a thread of its own and a dependency only core's internals use. c) A
    public file-watch hook in core: a core change, the owner's word, and nothing else needs
    it today.
21. **Reading `mkdocs.yml`.** a) ruamel.yaml, 12 a's dependency, with a constructor that
    imports what a `!!python/name:` tag names; the library turns the extension list into
    Python-Markdown's names and settings itself (the spike had mkdocs do it). One YAML
    library reads and writes. b) mkdocs' own `load_config`, as the spike did: exact, but
    the library depends on mkdocs, and the theme (Material) and plugins must be installed
    where the studio runs. c) PyYAML with a loader of our own: a second YAML library beside
    12 a's.
22. **Slices and their plans.**
    22.1 a) As haybale-agents: this design stays here and its Status table tracks the
    slices; each slice gets a dated plan in core's `workbench/plans/` and lands as a pull
    request in the new repository. A new slice S0 makes the repository (scaffold, the org's
    CI, the umbrella's entry); creating a repository in the org is the owner's act or needs
    the owner's approval. b) Plans in the new repository: no org repository keeps plans
    today.
    22.2 *When haybale-agents becomes a dependency.* a) With S7, the first slice that
    imports it. b) From S0, as 1 c says, though nothing uses it before S7.

Recommended: 16 a · 17.1 a · 17.2 a · 17.3 a · 18.1 a · 18.2 a · 19 a · 20 a · 21 a · 22.1 a · 22.2 a.
Answered by the owner 2026-12-24: **16 a · 17.1 a · 17.2 a · 17.3 a · 18.1 a · 18.2 a · 19 a · 20 a ·
21 a · 22.1 a · 22.2 a**.

## Slices

In order 14 b, after S0. Each slice gets a dated plan in core's `workbench/plans/` and lands
as a pull request in going-haywire/haybale-docs-review (22.1 a); a slice plan's last task
marks the slice here. S0 waits on the owner creating the repository, or approving that it
be created.

| Slice | What | State |
|---|---|---|
| S0 Repository | the org repository, its scaffold and CI, the umbrella's entry (round 2, 22.1) | landed 2026-12-25 ([plan](2026-12-25-docs-review-s0.md)): first commit [f3f8ded](https://github.com/going-haywire/haybale-docs-review/commit/f3f8dedd709b293d5c98dc806ef8bbdb5abc71f7), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/51759931925); umbrella [#5](https://github.com/going-haywire/umbrella/pull/5); rulesets and the T3 project set up |
| S1 Read | the library and its optionality test; the page view with the site's renderer and the block map; the menu as a page picker | landed 2026-12-25 ([plan](2026-12-25-docs-review-s1.md)): [PR-3 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/3), merge [876a45a](https://github.com/going-haywire/haybale-docs-review/commit/876a45abcbc01a79e78eebbb5384f5217c15db3a), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/51843009371); live check passed in round 3 |
| S2 Comment | anchors, threads, storage, re-anchoring, the outdated list | landed 2026-12-26 ([plan](2026-12-25-docs-review-s2.md)): [PR-4 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/4), merge [23d27df](https://github.com/going-haywire/haybale-docs-review/commit/23d27df979ebde680c8ca6553406155d18dc7c4d), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/51963452188); live check passed in round 2 |
| S3 Agent | Farmhand tools: list, reply, resolve, reveal, read a page (9) | landed 2026-12-27 ([plan](2026-12-26-docs-review-s3.md)): [PR-5 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/5), merge [143c6ca](https://github.com/going-haywire/haybale-docs-review/commit/143c6ca1786f23860b6bbe01125ae1216eb9e5f4), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/52175081910); live check passed in round 1 |
| S4 Edit | click a block to edit it, the whole-file raw mode, saving, a changed file redraws, blocks changed since the last commit marked; the agent's edit tool (9 b) | landed 2027-01-02 ([plan](2027-01-01-docs-review-s4.md)): [PR-6 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/6), merge [22fccde](https://github.com/going-haywire/haybale-docs-review/commit/22fccde9903a8f8bbb6ad7fcf95469dd50368a38), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/53292707195); live check passed in round 1 |
| S5 Menu | rearranging `nav:` | landed 2027-01-02 ([plan](2027-01-02-docs-review-s5.md)): [PR-7 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/7), merge [f97ed54](https://github.com/going-haywire/haybale-docs-review/commit/f97ed54f7e63cab8771b7705fb125a510bcbec4e), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/53313400862); live check passed in round 1 |
| S6 Single pages | other markdown of the checkout; generated pages read-only | open |
| S7 Send to agent | the review library's button and haybale-agents' signal and claim (10 b, agents ◆ lead); haybale-agents becomes a dependency (22.2 a) | open |
