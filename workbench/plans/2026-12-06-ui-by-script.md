# UI documented by script: images generated from a running studio (haywire#379, P10)

Date: 2026-12-06 · Branch: `docs/ui-by-script-design` · Issue: [#379](https://github.com/going-haywire/haywire/issues/379) · Parent: [2026-12-05-docs-quality.md](2026-12-05-docs-quality.md) (P6, P10) · Spike: [workbench/playground/ui-by-script/](../playground/ui-by-script/)

| | |
|---|---|
| Status | decided 2026-12-06: 1 c · 2 a · 3 a · 4 c · 5 a · 6 a · 7 a (the session id may show) · 8 b · 9 a · 10 a (*Decisions*); slice 1 landed by [#398](https://github.com/going-haywire/haywire/pull/398); slice 2 landed by [#417](https://github.com/going-haywire/haywire/pull/417): the generator, three scenes, the `docs` job (CI's time under *Where images live*) and, decided 2026-12-07 (1a), `docs.yml` running the generator before its strict build; slice 3 landed by [#421](https://github.com/going-haywire/haywire/pull/421): the bake links pictures to the site, and the publish workflows do not run the generator, since the bake needs only the links (decided 2026-12-07, 1a on #421); slice 4 landed by [#453](https://github.com/going-haywire/haywire/pull/453): numbered callouts a scene draws in the page (`Callout` in `scripts/scenes.py`), used by the studio tour; P10 landed |

## Summary

- **Two runs of one scene give the same bytes, on one machine, once three things are
  controlled:** waiting for a settled page, transitions and the pointer, and text that
  differs per session. The spike measured both drivers: 6 of 6 harness captures and 4 of 4
  studio captures came out byte-identical, at 0.5 s (harness) and 0.9 to 1.4 s (studio) per
  capture. Without the waits, six captures of one scene gave four different images.
- **Identical is not the same as presentable.** Harness routes are built for assertions
  (test-probe nodes, overlapping cards, test buttons, a canvas at 0.01×), and the first studio
  scene had the minimap over a node. A scene has to frame its picture, not only make it
  repeatable.
- **Driver (decided): the real studio**, started in a scratch project with a scratch `HOME`,
  with **Farmhand for the model** (build the graph, set values) and **Playwright for the view**
  (open the editor, choose panels, capture). Farmhand cannot do the view: a graph it creates
  opens in no browser session, not even one already open. The harness renders fragments, not
  the studio a reader sees.
- **Images (decided): generated before every build and gitignored**, like the API
  reference. The docs job on every PR takes each picture once and fails when a step fails or
  the studio logs an error; the images go up as an artifact for review. A broken picture is
  found by looking at it, and if that happens often the approach changes then. Only CI's
  Linux runner makes the images that ship.
- **Pages name a scene by the file it produces** (`![…](../images/scenes/first-graph.png)`):
  plain Markdown, which Zensical builds as MkDocs does, with no plugin or hook. A page that
  names a scene no script makes fails the strict build; a scene no page uses fails the
  generator's `--check`.
- **The studio needs small additions in core** so a scene can be scripted without coordinates:
  readiness stamps like the harness's and `data-testid`s on what scenes click. The session id
  may show in a picture.
- **No new dependency.** Playwright is a dev dependency, `mcp` a dependency of
  `haywire-studio`; the docs CI job would install Chromium the way the browser job does.

## Evidence: the spike

Three throwaway scripts, committed because this plan cites them:

- [capture_twice.py](../playground/ui-by-script/capture_twice.py): starts the browser
  harness (`tests/ui/harness/app.py`) on this checkout's last harness port, captures one route
  in fresh Chromium contexts, restarts the harness, captures again, and compares by SHA-256 and,
  when the hashes differ, by pixel.
- [build_scene.py](../playground/ui-by-script/build_scene.py): builds a two-node graph (Begin
  Play Event → Print, arranged, saved) through a running studio's Farmhand MCP endpoint.
- [capture_studio.py](../playground/ui-by-script/capture_studio.py): captures a running
  studio's page several times in fresh contexts, optionally opening a haystack entry first and
  hiding text that starts with a given prefix.

Every capture but B's used the same settings, which are this plan's proposed defaults: viewport
1280×800, device scale 2, `reduced_motion="reduce"`, locale `en-US`, timezone UTC; then a wait
for the page to be ready, for the canvas transform to hold still
([`wait_for_canvas_settled`](../../tests/ui/harness/nav.py#L28)), for `document.fonts.ready`
and two animation frames; then `screenshot(animations="disabled", caret="hide")`. Machine:
Apple M1 Max, macOS (Darwin 27.2), Playwright 1.60, Chromium 148.0.7778.96 (headless shell).

| # | Driver | Scene | Captures | Distinct images | Per capture | PNG size |
|---|---|---|---|---|---|---|
| A | harness | `/graph-edge-appearance`, the 800×600 canvas element | 6, over 2 harness starts | **1** | 0.48–0.70 s | 100 KiB |
| B | harness | as A, without the waits and capture options | 6, over 2 starts | 4 | 0.47–0.63 s | 100 KiB |
| C | harness | `/graph-slot?edges=4`, whole page | 6, over 2 starts | 2 | 0.46–0.64 s | 39 KiB |
| D | studio, scratch `HOME` | empty shell, whole window | 4 | 4 | 0.91–1.34 s | 106 KiB |
| E | studio, scratch `HOME` | as D, the session id hidden | 4 | **1** | 0.90–0.96 s | 101 KiB |
| F | studio + Farmhand | the graph `build_scene.py` built, opened from the Haystack editor, session id hidden | 4 | **1** | 1.24–1.42 s | 152 KiB |

Start-up: the harness answered in 13.4 s the first time (cold) and 4.3 to 5.9 s after that. A
studio in a scratch project (`haywire studio start` from this worktree's environment, core's
libraries only) was up in 6.6 s; `dev/scripts/studio.py start` (the full studio, its
environment synced from the umbrella's lock) took 57.7 s. Chromium launched in 0.1 to 0.3 s.
`build_scene.py`'s six Farmhand calls took 0.11 s together. No capture made a request off the
machine: NiceGUI serves Roboto and the Material icon fonts itself.

What differed, and why:

- **B: a transition caught midway.** Without the waits and `animations="disabled"`, the
  minimap overlay was caught at a different point of its fade each time (9 % of the pixels,
  all inside the minimap's box).
- **C: no "fit done" mark to wait for.** `/graph-slot` mounts its canvas without
  [`_centre_when_ready`](../../tests/ui/harness/routes.py#L687), so `wait_for_canvas_settled`
  had nothing to wait for. Its canvas sits at 0.01×, and the first capture after a cold start
  placed that speck of a graph a sub-pixel differently (56 pixels). The four warm captures were
  identical.
- **D: text that differs per session.** The status bar prints
  `Session: <first 8 characters of the session id>…`
  ([shell.py:1158](../../packages/haywire-core/src/haywire/ui/app/shell.py#L1158)), a new id
  per browser session; it was the only difference (about 1,300 pixels). Hidden (E, F), the
  shell and the graph scene were identical.
- **The pointer.** A capture taken right after clicking the left rail showed the rail's hover
  tooltip; F parks the pointer before capturing.

What the spike showed besides the numbers:

1. **The harness is not the studio.** Its routes render one component on a white page with
   the theme's variables (A: test-probe nodes, overlapping cards; C: a `SLOT-REPAYLOAD` test
   button, the canvas at 0.01×). A reader's picture is the studio: the shell, its slots and
   panels, the dark theme. Using the harness for documentation would mean a route per scene
   that rebuilds the shell's composition.
2. **Farmhand sets the model, not the view.** A graph built through Farmhand was in the
   haystack, but no browser session showed it in an editor, neither one opened afterwards (D)
   nor one already open when the graph was created (a separate probe). Opening it took browser
   steps: the Haystack editor, then the entry. The file tree did not help: a click only selects
   ([file_browser.py:193](../../barn/haybale-studio/haybale_studio/editors/file_browser.py#L193)),
   and its context menu's *Load into Haystack* opened no editor for a graph already in the
   haystack. No Farmhand tool sets a theme, a slot's editor, a panel or a selection, and none
   takes a picture.
3. **The studio has nothing stable to click or wait for.** The left rail's icons carry no
   test id, so the spike clicked the Haystack icon by its coordinates (`(24, 116)`). The
   studio stamps no readiness mark like the harness's `data-hw-synced`
   ([routes.py:64](../../tests/ui/harness/routes.py#L64)) or `data-hw-fit-done`. The spike
   waited for network idle and a stable transform instead, which held here but is the kind of
   wait [tests/README.md](../../tests/README.md#waiting) warns about.
4. **A docs studio needs its own `HOME`.** The worktree's studio sent a fresh browser to
   `/login`: authentication is on in the shared `~/.haywire` security document, and global
   settings (the theme among them) live there too. A scratch `HOME` gave the default: loopback
   only, authentication off ([security.md](../../docs/guides/security.md)).
5. **Identical is not presentable.** F's picture is byte-stable but shows the minimap over the
   Print node and unsaved-change dots. Both are settings or steps the scene owns: the minimap
   has an `enabled` setting
   ([minimap/settings.py:15](../../packages/haywire-core/src/haywire/ui/components/minimap/settings.py#L15)),
   and a scene can save before it captures.

Not measured:

- **Linux, and CI's time** (measured since by slice 2, *Where images live*). The Docker
  daemon was not running, so no capture was made on Linux. Expect pictures to differ between macOS and Linux: font rasterisation differs, and
  `--hw-font-mono` is never defined, so monospace text (the editor's file name) falls back to
  each system's own `monospace` font. Hence only CI makes the images that ship (decision 5).
  Slice 2 measures CI's time.
- **Recordings** (Playwright's WebM video): not tried.

Reproduce (outputs go to a folder of your choice, never into `docs/`):

```sh
uv run python workbench/playground/ui-by-script/capture_twice.py \
    --scene /graph-edge-appearance --element '[data-testid="edge-appearance-zoom"]' --out <dir>
# A studio of its own: a scratch project and HOME, so authentication is off and no global setting applies.
mkdir -p <tmp>/home <tmp>/proj/.haywire && echo '{"network":{"port":{"value":8179}}}' > <tmp>/proj/.haywire/settings.json
(cd <tmp>/proj && HOME=<tmp>/home <worktree>/.venv/bin/haywire studio start)
uv run python workbench/playground/ui-by-script/build_scene.py http://127.0.0.1:8179
uv run python workbench/playground/ui-by-script/capture_studio.py http://127.0.0.1:8179 \
    --out <dir> --hide-text "Session: " --open hello
(cd <tmp>/proj && HOME=<tmp>/home <worktree>/.venv/bin/haywire studio stop)
```

## Driver (decision 1)

| | Harness (`tests/ui/harness/`) | Studio + Playwright, scenes from graph files | Studio + Farmhand + Playwright |
|---|---|---|---|
| What the reader sees | one component on a bare page | the studio | the studio |
| Model steps | Python in a route | a committed `.haywire` file | Farmhand calls (the tools an agent uses) |
| A renamed node or port | the route fails | the run goes on unless the scene checks the error ledger (not tried) | the call fails with a refusal |
| View steps | the route's layout | Playwright | Playwright |
| Start-up, per capture | 4–13 s, 0.5 s | 7 s, 0.9–1.4 s | 7 s, 0.9–1.4 s |
| New code | a route per scene | scene runner | scene runner and an MCP client (the `mcp` package) |

Farmhand alone is not an option: it neither sets the view nor takes a picture (finding 2).

**Decided (1 c): the studio with Farmhand and Playwright.** It shows what the reader sees. Its
model steps are the tools a reader's agent uses, so the "let your agent do it" path and its
pictures come from the same calls, and a rename fails the run instead of drawing a wrong
picture. It can still open a committed graph file (`haybale-haystack_open_graph`) where a large
graph is easier to keep as a file. After its steps each scene reads
`haybale-studio_get_errors` and fails on any error it did not ask for.

## Scenes and pages (decision 2)

A **scene** is a named function: the model steps (Farmhand), the view steps (Playwright, by
`data-testid`), what to capture (the window or an element) and the settings it needs (minimap
off, a theme). Scenes live in one module beside the generator, `scripts/scenes.py`, and the
generator is `scripts/generate_scenes.py`, the way `generate_reference.py` sits beside
the API reference it writes.

A page shows a scene by linking the file it produces:

```markdown
![The first graph: Begin Play Event wired to Print](../images/scenes/first-graph.png)
```

That keeps scene and page in step from both sides:

- A page that links a scene no script makes fails `mkdocs build --strict`: a missing image is a
  dead link, which the docs job already fails on (`validation:` in `mkdocs.yml`).
- `generate_scenes.py --check` fails on a scene no page links, and lists each page that links
  an image under `images/scenes/` that no scene declares.
- Scene steps never select by visible wording (the rule in
  [tests/README.md](../../tests/README.md#text-in-tests)): wording changes must not break a
  picture. Names the scene supplies itself (a graph called `hello`) are fine.

Not chosen: a front-matter list of scenes (duplicates the link) or steps in a fenced block in the page (code in prose, against ADR 0098).

## Determinism

What keeps a picture from being taken mid-change, each control from the spike. Each scene is
captured once (decision 4), so these controls are the whole guard:

| Source of difference | Control |
|---|---|
| Shared global state: theme, settings, authentication | a scratch project and a scratch `HOME` per run; the theme pinned in the scratch settings |
| Browser and rendering | Playwright's Chromium, fixed by the locked `playwright` version; headless; viewport 1280×800; device scale (decision 6); `reduced_motion`, locale and timezone fixed |
| Fonts | NiceGUI serves Roboto and the icon fonts locally (no request left the machine). Monospace falls back to the system's font: only one OS makes the images that ship (decision 5) |
| Data | scenes build their own data; no clock on screen; the status bar's session id may show (decision 7) |
| Timing | wait for marks the studio sets (decision 7), never sleep; `animations="disabled"`, `caret="hide"`; transient overlays switched off by setting (the minimap) |
| Pointer | parked where it hovers nothing before the capture |

## Where images live, and what CI does (decisions 3, 4, 5)

**Generated, gitignored** (`docs/images/scenes/`): the generator runs before every docs build,
where `generate_reference.py` runs before a build of the site (the `docs` job in `ci.yml`
and `docs.yml` before the deploy). The publish workflows do not run it: the bake rewrites a
picture's link to the site without reading the file (slice 3). Nothing enters git history, and
a picture is never older than the code.

Not chosen: committed images (only CI's OS can regenerate them, every UI change re-commits them) or a CI bot that commits them (pushes to contributors' branches).

**On a PR**: the `docs` job starts a scratch studio, takes every scene once, fails on a failed
step or a studio error, then builds the site. The images go up as a workflow artifact, so a
reviewer can look at them without building. There is no identity check (decision 4): a wrong
picture is found by looking at it, and if that happens often the approach is revisited. Cost
from the spike: about 7 s for the studio, 1 to 1.5 s per scene (twenty scenes ≈ 30 s), plus
installing Chromium as the `browser` job does.

**CI's time, measured by slice 2** ([#417](https://github.com/going-haywire/haywire/pull/417), `ubuntu-24.04`, [run 47840646002](https://github.com/going-haywire/haywire/actions/runs/47840646002)):

| Step | Time |
|---|---|
| `generate_scenes.py --check` | 1 s |
| Install Chromium (`playwright install --with-deps chromium`) | 19 s (52 s in a run whose apt cache was cold) |
| Take the pictures: studio up 3.9 s; `first-graph` 2.4 s, `first-graph-run` 1.9 s, `studio-tour` 1.8 s | 14 s |
| Upload the artifact (225 KiB) | 2 s |
| The whole `docs` job, before ([master run 47825107985](https://github.com/going-haywire/haywire/actions/runs/47825107985)) → after | 31 s → 64 s |

The Linux pictures weigh 44, 39 and 157 KiB. Two things slice 2 met on the way:

- **A slot's first tab differs between machines.** The order editors register in decides
  which tab a slot selects first: on macOS the INFO slot opens on Errors, on CI's Linux on
  Log. Clicking the tab that is already selected folds the slot away, so a scene clicks a tab
  only when it is not selected (`select_tab` in `scripts/scenes.py`).
- **A first drawing marks a saved graph unsaved** ([#418](https://github.com/going-haywire/haywire/issues/418)):
  the studio stores each node's measured size. Until that is fixed, a scene shows the graph
  once and saves it again before its picture (`record_node_sizes`).

**Size.** At device scale 2, a full window is 2560×1600 and 101 to 152 KiB as PNG, an 800×600
element 100 KiB. Twenty pictures add about 3 MB to the site. PNG: lossless, so text and lines
stay sharp; a smaller format can come later if size matters.

**Farmhand.** `bake_docs.py` bakes only `*.md`, so agents get no images; it rewrites a link
to a picture under `docs/` to the published site's URL (`site_url` in `mkdocs.yml`) and keeps
its alt text, which therefore has to say what the picture shows. Landed by slice 3
([#421](https://github.com/going-haywire/haywire/pull/421)).

## Beyond stills (decision 8)

- **Numbered callouts** (for a studio tour: 1 the Haystack, 2 the canvas, 3 Properties) can be
  drawn by the scene itself as an overlay in the page before the capture: still generated,
  the explanation in the page's text. Worth it for the tour; a later slice.
- **Recordings**: Playwright records WebM, but a video's frames depend on timing, and a few
  seconds weigh more than all the stills together.
  Not measured. Worth considering only for a gesture a still cannot show (dragging a wire), and
  only once stills are in place.

## Zensical

Nothing here depends on MkDocs: the generator is a script that writes files into `docs/` before
the build, as `generate_reference.py` does, and pages use plain Markdown image links. A width,
if needed, uses `attr_list`, which the site already enables. The one thing to avoid is
Material's `#only-light` / `#only-dark` image fragments: the scenes use the studio's one dark
theme, which reads well on either site scheme.

## Studio support it needs (decision 7)

In core, each small and each testable in the browser tier. Landed by
[#398](https://github.com/going-haywire/haywire/pull/398) (slice 1):

- **Readiness marks:** the shell stamps `data-hw-synced` last, as harness pages do
  (`AppShell._stamp_synced`), and every canvas stamps `data-hw-fit-done` once its fit has run
  (`ZoomPanContainer`, which the harness's canvases share), so `goto_ready` and
  `wait_for_canvas_settled` wait on the real shell as on a harness page. A graph that loads in
  chunks fits once more after its last chunk, after the mark.
- **Test ids** on what scenes click (decision 9): `data-testid="<kind>:<key>"`, the key being
  the id the code already routes by.
  - `slot-tab:<binding id>` on a slot's rail icon or tab, e.g.
    `slot-tab:haybale-haystack:editor:HaystackEditor`, or
    `slot-tab:haybale-graph-editor:editor:GraphEditor::<graph path>` for a graph's tab; rail
    icons and tabs share the kind because one code path draws them, and `[data-hw-slot=…]`
    tells the slots apart.
  - `haystack-entry:<binding id>` on a Haystack row: the graph file's absolute path, or its
    graph id while unsaved.
  - `panel:<panel registry key>` on a Properties panel; its header is the panel's first
    `[aria-expanded]` (decision 10), Quasar's accessibility marker, which also says whether
    the panel is open.
- **The session id stays** in the status bar (decided 2026-12-06). It is a new `uuid4` on
  every page load
  ([app.py:372](../../packages/haywire-studio/src/haywire_studio/app.py#L372),
  [peer.py:35](../../packages/haywire-core/src/haywire/core/signals/peer.py#L35)), so it
  differs from build to build; with one capture per scene (decision 4) nothing compares it.

Not chosen: workarounds in the scene runner (coordinates, structural selectors), as in the spike; they break silently on the first layout change.

## Slices

1. **Studio support** (decisions 7, 9, 10) with browser-tier tests. Landed by
   [#398](https://github.com/going-haywire/haywire/pull/398).
2. **The generator and three scenes** for P6's first pages: `scripts/generate_scenes.py`,
   `scripts/scenes.py`, `--check`, the gitignore entry, the docs job (Chromium, scratch studio,
   one capture per scene, artifact). Measures CI's time and records it here. Landed by
   [#417](https://github.com/going-haywire/haywire/pull/417), with `docs.yml` running the
   generator too (owner, 2026-12-07: 1a), since the pages' links fail the deploy's strict
   build without the pictures.
3. **Deploy and bake:** the bake rewrites image links to the site. Landed by
   [#421](https://github.com/going-haywire/haywire/pull/421). The publish workflows do not
   run the generator (owner, 2026-12-07: 1a), unlike the plan: the bake needs the links, not the files (`docs.yml` runs it
   since slice 2).
4. **Callouts** (decision 8 b). Landed by
   [#453](https://github.com/going-haywire/haywire/pull/453): a shot's `Callout`s, numbered in
   order and drawn just before the capture; the studio tour numbers four slots.

P6's pages link the scenes as slice 2 lands them. The last slice marks P10 done in the parent
plan's *Work packages* table.

## Decisions

Decided by the owner on 2026-12-06. Each entry: the choice, the owner's words where given, and
the options not chosen.

1. **Driver: c.** The real studio, Farmhand for the model, Playwright for the view and the
   capture (*Driver*). Not chosen: a) the browser harness, a route per scene; b) the studio
   and Playwright with scenes from committed graph files only.
2. **How a page names its scene: a.** Scenes are functions in `scripts/scenes.py`; a page links
   the file a scene produces; `--check` catches unused and unknown scenes (*Scenes and pages*).
   Not chosen: b) scenes also listed in front matter; c) steps in a fenced block the generator
   parses.
3. **Where images live: a.** Generated before every build and gitignored, like the API
   reference (*Where images live*). Not chosen: b) committed and regenerated by hand; c)
   committed by a CI bot.
4. **What CI does on a PR: c.** One capture per scene, no identity check; the job fails on a
   failed step or a studio error and uploads the images as an artifact. Owner: "why not just
   take one picture and be done with it? if the screenshots turn out to be broken, we look for
   a different approach." Not chosen: a) two captures from fresh pages, compared outside the
   session id; b) two captures in one page; d) PRs without images, only the deploy makes them.
5. **Which machine makes the images that ship: a.** CI's Linux runner only; local runs are
   previews. Not chosen: b) a pinned container locally and in CI; c) any machine.
6. **Pixel density and framing: a.** Device scale 2; element captures where a page shows one
   part, the whole window only for the tour. Not chosen: b) device scale 1.
7. **Studio support: a.** Readiness marks and test ids on what scenes click (*Studio support*).
   Owner: "session id in a screenshot is ok". Not chosen: b) the scene runner works around the
   studio as the spike did.
8. **Beyond stills: b.** Stills now, numbered callouts drawn by the scene in a later slice
   (*Beyond stills*). Not chosen: a) stills only; c) also short recordings.
9. **Test-id scheme: a.** `data-testid="<kind>:<key>"`, the key being the id the code already
   routes by (*Studio support*): every id unique, no new names, none depends on wording.
   Not chosen: b) haystack entries keyed by their visible name, which two files of one name
   share; c) the kind in `data-testid` and the key in a second attribute, which
   `get_by_test_id` alone cannot pick out; d) short hyphenated names from class names, which
   clash across libraries and need an extra rule for graph tabs.
10. **How a scene clicks a panel header: a.** The panel's first `[aria-expanded]`, no new code
    (*Studio support*). Not chosen: b) an `hw-expansion-header` class through `header-class`;
    c) a click by offset from the panel's top edge.
