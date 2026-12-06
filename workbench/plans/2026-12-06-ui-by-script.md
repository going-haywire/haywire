# UI documented by script: images generated from a running studio (haywire#379, P10)

Date: 2026-12-06 · Branch: `docs/ui-by-script-design` · Issue: [#379](https://github.com/going-haywire/haywire/issues/379) · Parent: [2026-12-05-docs-quality.md](2026-12-05-docs-quality.md) (P6, P10) · Spike: [workbench/playground/ui-by-script/](../playground/ui-by-script/)

| | |
|---|---|
| Status | draft: seven of eight choices decided 2026-12-06 (1 c · 2 a · 3 a · 5 a · 6 a · 7 a, the session id may show · 8 b); 4 open, asked again (*Decisions*); no pipeline, no image in `docs/`, no CI change |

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
  reference. Recommended for the open decision 4: the docs job on every PR regenerates each
  scene twice and fails when the two differ (outside the session id), a step fails or the
  studio logs an error. The images are uploaded as an artifact for
  review. Only CI's Linux runner makes the images that ship.
- **Pages name a scene by the file it produces** (`![…](../images/scenes/first-graph.png)`):
  plain Markdown, which Zensical builds as MkDocs does, with no plugin or hook. A page that
  names a scene no script makes fails the strict build; a scene no page uses fails the
  generator's `--check`.
- **The studio needs small additions in core** so a scene can be scripted without coordinates:
  readiness stamps like the harness's and `data-testid`s on what scenes click. The session id
  may show in a picture (decided); how the twice-capture check copes with it is decision 4.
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

- **Linux, and CI's time.** The Docker daemon was not running, so no capture was made on
  Linux. Expect bytes to differ between macOS and Linux: font rasterisation differs, and
  `--hw-font-mono` is never defined, so monospace text (the editor's file name) falls back to
  each system's own `monospace` font. Slice 1 measures both on CI.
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

The alternatives: a front-matter list of scenes per page (`scenes: [first-graph]`), which
duplicates the link the page needs anyway; or the steps written into the page in a fenced
block that the generator parses, which puts code in prose, against ADR 0098's *code is the one
truth for what and how*.

## Determinism

What makes two captures identical, each control from the spike:

| Source of difference | Control |
|---|---|
| Shared global state: theme, settings, authentication | a scratch project and a scratch `HOME` per run; the theme pinned in the scratch settings |
| Browser and rendering | Playwright's Chromium, fixed by the locked `playwright` version; headless; viewport 1280×800; device scale (decision 6); `reduced_motion`, locale and timezone fixed |
| Fonts | NiceGUI serves Roboto and the icon fonts locally (no request left the machine). Monospace falls back to the system's font: only one OS makes the images that ship (decision 5) |
| Data | scenes build their own data; no clock on screen. The status bar's session id is new on every page load and may show (decision 7); only whole-window captures include it |
| Timing | wait for marks the studio sets (decision 7), never sleep; `animations="disabled"`, `caret="hide"`; transient overlays switched off by setting (the minimap) |
| Pointer | parked where it hovers nothing before the capture |
| Check | every scene captured twice per run; a difference fails the run (≈ 1 s per scene, measured); how it skips the session id is decision 4 |

## Where images live, and what CI does (decisions 3, 4, 5)

**Generated, gitignored** (`docs/images/scenes/`): the generator runs before every docs build,
exactly where `generate_reference.py` runs today (the `docs` job in `ci.yml`, `docs.yml`
before the deploy, and the publish workflows before the bake). Nothing enters git history, and
a picture is never older than the code.

**Committed** instead: the PR diff shows changed pictures, and a docs build needs no browser.
But only bytes made on CI's OS can be compared, so a contributor on macOS could not regenerate
them locally (finding: monospace and rasterisation differ by OS), and each UI change re-commits
every picture it touches, at 100 to 150 KiB each. A bot that commits them back from CI removes
the local problem but pushes to contributors' branches.

**On a PR** (with images generated): the `docs` job starts a scratch studio, generates every
scene twice, fails on a difference, a failed step or a studio error, then builds the site.
The images go up as a workflow artifact, so a reviewer can look at them without building.
Cost from the spike: about 7 s for the studio, 2 × 1 to 1.5 s per scene (twenty scenes ≈ 1
minute), plus installing Chromium as the `browser` job does; CI's own times come from slice 1.

**Size.** At device scale 2, a full window is 2560×1600 and 101 to 152 KiB as PNG, an 800×600
element 100 KiB. Twenty pictures add about 3 MB to the site. PNG stays: in every run identical
pixels gave identical bytes, so comparing hashes is enough, and a smaller format would need an
encoder whose output is as stable.

**Farmhand.** `bake_docs.py` bakes only `*.md`
([bake_docs.py:139](../../scripts/bake_docs.py#L139)), so agents get no images; it would rewrite
an image link to the published site's URL and keep its alt text, which therefore has to say
what the picture shows.

## Beyond stills (decision 8)

- **Numbered callouts** (for a studio tour: 1 the Haystack, 2 the canvas, 3 Properties) can be
  drawn by the scene itself as an overlay in the page before the capture: still generated,
  still byte-stable, the explanation in the page's text. Worth it for the tour; a later slice.
- **Recordings**: Playwright records WebM, but a video's bytes depend on frame timing, so the
  twice-capture check cannot hold, and a few seconds weigh more than all the stills together.
  Not measured. Worth considering only for a gesture a still cannot show (dragging a wire), and
  only once stills are in place.

## Zensical

Nothing here depends on MkDocs: the generator is a script that writes files into `docs/` before
the build, as `generate_reference.py` does, and pages use plain Markdown image links. A width,
if needed, uses `attr_list`, which the site already enables. The one thing to avoid is
Material's `#only-light` / `#only-dark` image fragments: the scenes use the studio's one dark
theme, which reads well on either site scheme.

## Studio support it needs (decision 7)

In core, each small and each testable in the browser tier:

- **Readiness marks:** the shell stamps `data-hw-synced` last, as harness pages do, and the
  canvas stamps `data-hw-fit-done` once its fit has run, as `_centre_when_ready` does in the
  harness. Tests of the real shell can then wait the same way.
- **Test ids** on what scenes click: the rail icons, haystack entries, editor tabs, panel
  headers.
- **The session id may show** (decided 2026-12-06). It is a new `uuid4` on every page load
  ([app.py:372](../../packages/haywire-studio/src/haywire_studio/app.py#L372),
  [peer.py:35](../../packages/haywire-core/src/haywire/core/signals/peer.py#L35)), so two
  captures from fresh pages always differ in the status bar (run D). If decision 4 compares
  fresh pages, the status bar's session hint carries `data-hw-volatile` and the comparison
  skips that box; the picture keeps the id.

The alternative is to keep every workaround in the scene runner (coordinates, structural
selectors, injected CSS). The spike did that; it breaks on the first layout change, silently
when a coordinate lands on another icon.

## Slices (after the decisions)

1. **Studio support** (decision 7) with browser-tier tests.
2. **The generator and three scenes** for P6's first pages: `scripts/generate_scenes.py`,
   `scripts/scenes.py`, `--check`, the gitignore entry, the docs job (Chromium, scratch studio,
   twice-capture, artifact). Measures Linux determinism and CI time, and records them here.
3. **Deploy and bake:** `docs.yml` and the publish workflows run the generator; the bake
   rewrites image links to the site.
4. **Callouts** (if decision 8 b).

P6's pages link the scenes as slice 2 lands them. The last slice marks P10 done in the parent
plan's *Work packages* table.

## Decisions

Decided by the owner 2026-12-06: **1 c · 2 a · 3 a · 5 a · 6 a · 7 a** ("session id in a
screenshot is ok") **· 8 b**. Decision 4 was asked back ("what is the concern here?") and is
open; its options below are revised for 7 a.

1. **Driver.** a) the browser harness, a route per scene; b) the real studio and Playwright,
   scenes from committed graph files; c) the real studio, Farmhand for the model and Playwright
   for the view and the capture. **Recommend c:** it shows the studio a reader sees, and a
   rename fails the run instead of drawing a wrong picture (*Driver*).
2. **How a page names its scene.** a) scenes are functions in `scripts/scenes.py`, a page links
   the file a scene produces, `--check` catches unused and unknown scenes; b) a page also lists
   its scenes in front matter; c) a page carries the steps in a fenced block the generator
   parses. **Recommend a:** plain Markdown, one place for the steps, and both directions are
   checked (*Scenes and pages*).
3. **Where images live.** a) generated before every build, gitignored, like the API reference;
   b) committed, regenerated by hand, CI compares; c) committed by a CI bot. **Recommend a:**
   never stale, nothing in history, and no contributor has to match CI's OS (*Where images
   live*).
4. **What CI does on a PR** (open). The concern: a capture taken before the page has settled
   (a fade half done, the canvas not yet fitted, a tooltip) is a wrong picture that raises no
   error, and with 3 a no one diffs the images, so it ships unseen. Without the waits, six
   captures of one scene gave four different pictures (B); a cold first render placed the
   graph differently from the next ones (C). Such races show up on a slow runner more than
   locally. With 7 a the session id differs on every page load, so a plain comparison of two
   fresh pages fails every whole-window scene (D); element captures do not include the status
   bar. In every option the job fails on a failed step or a studio error and uploads the
   images as an artifact. a) every scene twice, each from a fresh page; the comparison skips
   the box of the session hint, which core marks `data-hw-volatile`; b) twice in one page,
   with no reload between: same id, no mark, catches a page still changing (B) but not a
   first render that differs from the next (C); c) once, with no identity check; d) PRs build
   without images and only the deploy generates them. **Recommend a:** it keeps the check
   that caught both B and C, at about 1 s per scene, for one attribute in core.
5. **Which machine makes the images that ship.** a) CI's Linux runner only; local runs are
   previews whose bytes may differ; b) a pinned container (Playwright's image) locally and in
   CI, so local bytes match; c) any machine. **Recommend a:** with 3 a nothing compares local
   bytes, so b would add Docker for contributors for no gain.
6. **Pixel density and framing.** a) device scale 2, element captures where a page shows one
   part, the whole window only for the tour; b) device scale 1. **Recommend a:** sharp on the
   high-density screens most readers use, at 100 to 150 KiB a picture.
7. **Studio support.** a) the studio gains readiness marks and test ids on what scenes click;
   the session id may show (decided) (*Studio support*); b) the scene runner works around
   the studio as the spike did. **Recommend a:** the spike's coordinate click breaks on the
   first layout change, and the real shell's tests gain the same waits.
8. **Beyond stills.** a) stills only; b) stills now, numbered callouts drawn by the scene in a
   later slice; c) also short recordings. **Recommend b:** callouts stay generated and
   byte-stable; recordings cannot pass the twice-capture check.

Decided: 1 c · 2 a · 3 a · 5 a · 6 a · 7 a · 8 b. Open: 4, recommended a.
