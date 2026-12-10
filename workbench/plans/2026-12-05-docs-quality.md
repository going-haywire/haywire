# Documentation quality and structure — findings and plan

| | |
|---|---|
| Status | landed: every work package; decided 2026-12-05: doctrine (1a–8a) and round 3 (1a–10a, below); round 4 decided 2026-12-06 (1b, 2c); P1, P2, P3, P5, P7, P8 and P9 landed; wave 3 landed 2026-12-06: P4 runtime, P4 component canons, P6 and P10's design; wave 2 landed 2026-12-07: P4 libraries, P4 studio, P4 UI and haybale canons and P10 slice 1; P10 slices 2, 3 and 4 landed, P10 done; versioned docs landed 2026-12-08; the refactor-test pass over internal code names in the guides landed 2026-12-07 (*Work packages*); P7's `claude-plugin` part dropped (round 3, 8); the candidate ADRs the P4 rewrites found (#390, #405, #408) decided and landed 2026-12-10 |
| Landed in | P1: [#353](https://github.com/going-haywire/haywire/pull/353) (issue [#352](https://github.com/going-haywire/haywire/issues/352)), ADR 0098, `docs/reference/doc-authoring.md`; P2: [#359](https://github.com/going-haywire/haywire/pull/359), `scripts/generate_reference.py`, the API reference and ADR index; P3: [#374](https://github.com/going-haywire/haywire/pull/374), every embed by tag; P7: [#372](https://github.com/going-haywire/haywire/pull/372), every canon on the agent channel; P8: [#373](https://github.com/going-haywire/haywire/pull/373), the CLI reference and the library-docs gate; P5: [#357](https://github.com/going-haywire/haywire/pull/357), the nav in `mkdocs.yml`, `docs/index.md`; P9: [#358](https://github.com/going-haywire/haywire/pull/358), ADR statuses, `.insights/` pointers, the plan Status convention in `contributing.md`, the glossary; P4 runtime: [#381](https://github.com/going-haywire/haywire/pull/381), `docs/architecture/{overview,graph,execution,session-and-state,errors}` and their docstrings; P4 component canons: [#380](https://github.com/going-haywire/haywire/pull/380), `docs/components/*/*-canon.md`; P6: [#382](https://github.com/going-haywire/haywire/pull/382), `docs/use/`; P10 design: [#383](https://github.com/going-haywire/haywire/pull/383), its design and capture spike in `workbench/plans/`; P4 libraries: [#401](https://github.com/going-haywire/haywire/pull/401), `docs/architecture/{library-system,hot-reload,settings,sharing,volumes}`, `docs/haybale/marketplace/`, the sharing and publishing guides and their docstrings; P4 studio: [#397](https://github.com/going-haywire/haywire/pull/397), `docs/architecture/studio/`, `docs/architecture/design/` and their docstrings; P4 UI and haybale canons: [#402](https://github.com/going-haywire/haywire/pull/402), `docs/components/{editors,panels,states,farmhands,nodes}/*-canon.md`, `docs/haybale/haybale-canon.md`, `docs/haybale/marketplace/marketplace-canon.md` and their docstrings; its stale rules fixed in [#413](https://github.com/going-haywire/haywire/pull/413), `docs/guides/signals.md`; P4 guides: [#422](https://github.com/going-haywire/haywire/pull/422), the refactor-test pass over `docs/guides/` and their docstrings; P10 slice 1: [#398](https://github.com/going-haywire/haywire/pull/398), readiness marks and test ids in `haywire/ui/app/`, the harness in `tests/ui/harness/`; P10 slice 2: [#417](https://github.com/going-haywire/haywire/pull/417), `scripts/generate_scenes.py`, `scripts/scenes.py`, the `docs` job's pictures; P10 slice 3: [#421](https://github.com/going-haywire/haywire/pull/421), the bake links pictures to the site; P10 slice 4: [#453](https://github.com/going-haywire/haywire/pull/453), numbered callouts, the studio tour's picture; versioned docs: [#439](https://github.com/going-haywire/haywire/pull/439), [2026-12-08-versioned-docs.md](2026-12-08-versioned-docs.md), one docs version per release; candidate ADRs: [#465](https://github.com/going-haywire/haywire/pull/465), ADRs 0103–0110 (0105 replaces the deleted edge and port ADRs 0039, 0040, 0042, 0044, 0046 and 0048) and additions to 0064 and 0088 |
| Lead | docs ◆ lead (core main folder) |
| Date | 2026-12-05 |

## Doctrine (decided 2026-12-05: 1a 2a 3a 4a 5a 6a 7a 8a)

The owner asked to settle *for whom, when, what* before fixing details.

**Principle: docs say what the code can't.** Code is the one truth for *what* and *how*.
Docs hold only:

| Kind | Content | Source of truth | Drift guard |
|---|---|---|---|
| Contract | public API: names, signatures, parameters, returns, raises, promises | docstrings in `haywire.api` (188 names) + `haywire.api.workbench` (80) | generated |
| Catalogue | what components, CLI commands, file fields exist | code, decorators, `haywire.toml` | generated |
| Example | one small, complete, tested example per extension point | real files in `barn/` | tag embed, tests |
| Intent | why: decisions, rejected alternatives, invariants | ADRs, concept pages | reviewed, rarely changes |
| Orientation | mental model, vocabulary, map of parts, tutorials, how-tos | prose | names only checked refs |
| Process | workflow, roles, standards | prose | — |
| Traps | non-obvious failure modes | `.insights/` | grep-checked symbols |

**Refactor test.** A sentence that would have to change after a behaviour-preserving
refactor belongs in code (docstring, type, comment), not in prose. Prose may name a
symbol only as a checked reference (autoref into the API reference, or a tag embed).

**Readers.** Use: humans first (short, visual, task-first, with a "let your agent do it"
path). Build and Develop: agents first, humans second. One source, two channels: the
site and Farmhand serve the same pages.

**Architecture pages** become concept pages: purpose, parts and their responsibilities,
invariants, links to ADRs and API reference; no method-level walkthrough; one to two
screens each.

**Farmhand-only agent** (no clone) needs: generated API reference
(`farmhand://api/…`), canon examples with their contract, concept pages, the library
catalogue (`farmhand://library/…`, exists), live introspection from the studio, and
error messages that name the page to read.

## What exists

| Body | Where | Built / served | Audience |
|---|---|---|---|
| Site (99 pages + 92 ADRs) | `docs/`, `mkdocs.yml` | gh-pages on push to master | everyone, by nav tab |
| Canon pages (11 + haybale) | `docs/components/*/*-canon.md` | site + baked into wheel | library authors, agents |
| Generated library docs | `barn/*/…/{OVERVIEW,QUICKREF}.md`, `docs/<key>.md`, `README.md` (418 files, every org repo) | `haywire docs`; share pipeline; Farmhand `farmhand://library/…`; Component Detail | users, agents; **not on the site** |
| Baked docs | `scripts/bake_docs.py` → `_baked_docs/` → wheel `haywire/docs` | `farmhand://docs/…`; snippets expanded, links rewritten | agents in a user project |
| Dev docs | raw `docs/` pages with `serve: developer` | `farmhand://dev/…`, **links not rewritten** | agents in org repos |
| Traps | `.insights/` (63 + INDEX) | CLAUDE.md only | agents |
| Plans | `workbench/plans/` (44) | none | leads, owner |
| ADRs | `docs/adr/` (92) | on site, **not in nav, no index** | contributors |

Entry points: user → `README.md` → agent prompt to `agents/start.md` (written for agents) or `haywire init`; `docs/index.md` is a placeholder. Author → `welcome/*` (empty stubs) → canons. Contributor → `development.md` → `contributing.md`. Agent → `CLAUDE.md` / bridge index (`serve:` pages) / plugin skills.

## Findings (by severity)

**F1 — Code embeds drift silently.** 17 of 52 line-range snippets show wrong code (cut mid-statement or past EOF), e.g. `guides/panels.md:130` claims `LockToolbarPanel`, shows `CollapseToolbarPanel`. `check_paths` checks only the file; the same wrong code is baked for agents. `doc-authoring.md`'s own worked example has drifted.

**F2 — No docs gate on PRs.** `.github/workflows/docs.yml` builds only on master and **without `--strict`**; `ci.yml` never builds docs. Strict passes today, but link problems surface only as INFO: 5 markdown links into `barn/`/`packages/` (dead on the site), 1 bad anchor, 1 bare folder link. Generated library docs have no staleness check (`generate.py:150` promises one).

**F3 — Prose drift from code.** Non-existent symbols/paths in canon and arch pages: `show_of`/`NodeVisibility` (skin-canon), `LibraryComponentEditor`, `delete_node()` (editor/panel canon), `PortInfoPanel` (glossary), `_bind_promoted_ports`, `render_reactive` (settings-arch), `reset_all()` (setting-canon), `edit_state.py` path (studio-arch), `workflows/…` (doc-authoring). Status contradicts body on graph-arch, skin-canon, assembly-arch.

**F4 — Users are under-served.** "Using Haywire" has 4 pages; no human install/run, first-graph tutorial (agent skill only), studio tour, CLI reference, node catalogue, troubleshooting. Welcome pages and `index.md` are placeholders. User/author walkthroughs sit under *Developing Haywire* (`subscribe-and-install`, `create-and-share`, …).

**F5 — Agents get broken or partial routes.** Plugin skills (`claude-plugin` repo) point at `farmhand://docs/canon/*`, which doesn't exist. Six canons (adapter, widget, skin, editor, panel, state) lack `serve: product`; canon scopes don't say *when to read*. `farmhand://dev/*` keeps relative `.md` links agents can't follow.

**F6 — ADRs: unindexed, inconsistent.** No index, three body formats, no dates, 6 `level` values; superseded-in-body but `status: accepted` (0014, 0031, 0036, 0055, 0068); 0026 names no successor; gaps 0020/0021 unexplained; 11 ADRs linked from nowhere.

**F7 — Knowledge stranded or doubled.** ~10 `.insights/` files restate CS rules or ADRs (CS-I3, CS-S4, 0060, 0064, 0095, …). Plans have no status convention (14/44 have one, three formats; landed plans with 0/67 boxes ticked); audio device plans landed with no ADR or docs. Topic duplication: sharing (guide vs haybale-canon vs publish-to-pypi), T3 settings (`t3.md` vs `t3-agent.md`), second machine (3 pages), dev setup (3 pages).

**F8 — Vocabulary.** Glossary: *Marketplace* defined twice, no *Studio*, *Workbench* has 3 meanings, 12 stale "(new)" tags; avoided aliases still common (*plugin* for library: 50 hits).

Minor: README badges for non-existent workflows; 11 READMEs keep an old `share --save` placeholder (marker kept verbatim); `serve: developer` undocumented; status vocabulary drift (draft/current/accepted/stable); `.claude/skills/trim-docs/` empty; MkDocs 2.0 breaks Material — Zensical move (already noted in `mkdocs.yml`) becomes due. **Decided 2026-12-05 (1a):** stay on MkDocs 1.6 + Material (end of life 2027-05-05; Material caps `mkdocs<2`); move to Zensical as its own package once it leaves beta, before that date. Zensical 0.1.5 built this site with `--strict` and failed on a missing tag, a dead link and a bad anchor; it runs no `hooks:` or MkDocs plugins, so generated pages (ADR index, API reference) are files, which also serves Farmhand (#353).

## Structure

Tabs by audience — **Use** (studio users), **Build** (library authors), **Develop**
(contributors), **Reference** (all) — and inside each the Diátaxis kinds: *Tutorials*,
*How-to*, *Concepts* (explanation), *Reference*. Each `doc_template` maps to exactly one
kind; one kind per page.

## Work packages (superseding W1–W8)

| # | Package | Findings | Depends on | State |
|---|---|---|---|---|
| P1 | **Doctrine lands.** ADR "Docs say what the code can't"; `doc-authoring.md` rewritten (kinds, refactor test, template→kind map, tag-only embeds, checked refs, concept-page shape, full front-matter schema incl. `serve: developer`); strict docs build on every PR with links and anchors as warnings; fix today's 7 link problems | F2 | — | landed ([#353](https://github.com/going-haywire/haywire/pull/353)) |
| P2 | **API reference.** Generator over `haywire.api.__all__` (188) and `haywire.api.workbench.__all__` (80): pages for the site, `farmhand://api/…` for agents, stability (stable / provisional) per ADR 0085; checked refs resolve to it; the 4 public names without a docstring get one | gap | P1 | landed ([#359](https://github.com/going-haywire/haywire/pull/359)) |
| P3 | **Examples and refs checked.** All embeds tag-form, 17 drifted fixed; public names in prose become checked refs; names that no longer exist fixed or removed. *The refactor-test pass over internal code names moved to P4, and no checker for backticked code names is built (owner, 2026-12-06).* | F1, F3 | P2 | landed ([#369](https://github.com/going-haywire/haywire/issues/369), [#374](https://github.com/going-haywire/haywire/pull/374)) |
| P4 | **Concept pages.** `architecture/*` (25 pages, 11 placeholders) and the canons cut to concept/contract + example; detail moves into docstrings first where they lack it; one task per area, five areas (rows below). *Also the refactor-test pass over internal code names in the canons and guides, moved from P3 (owner, 2026-12-06): about 2,230 backticked names outside the public API, 85 of them `_`-prefixed; the guides' pass landed ([#420](https://github.com/going-haywire/haywire/issues/420), [#422](https://github.com/going-haywire/haywire/pull/422)).* | F3 | P2, P3 | per area |
| P4 runtime | Overview, graph, execution, session and state, errors | F3 | P3 | landed ([#376](https://github.com/going-haywire/haywire/issues/376), [#381](https://github.com/going-haywire/haywire/pull/381)) |
| P4 libraries | Library system, marketplace, curated marketplace, share pipeline, hot-reload, settings, volumes | F3 | P3 | landed ([#392](https://github.com/going-haywire/haywire/issues/392), [#401](https://github.com/going-haywire/haywire/pull/401)) |
| P4 studio | The studio pages (`architecture/studio/`) and design | F3 | P3 | landed ([#393](https://github.com/going-haywire/haywire/issues/393), [#397](https://github.com/going-haywire/haywire/pull/397)) |
| P4 component canons | Node, datatype, adapter, widget, skin, theme, setting: contract plus one tested example each | F3 | P3 | landed ([#377](https://github.com/going-haywire/haywire/issues/377), [#380](https://github.com/going-haywire/haywire/pull/380)) |
| P4 UI and haybale canons | Editor, panel, state, farmhand; haybale and marketplace | F3 | P3 | landed ([#394](https://github.com/going-haywire/haywire/issues/394), [#402](https://github.com/going-haywire/haywire/pull/402), [#413](https://github.com/going-haywire/haywire/pull/413)) |
| P5 | **Nav and landing.** Use / Build / Develop / Reference with kinds inside; misplaced pages moved; real `index.md`; welcome stubs dropped; duplicates (sharing, T3, second machine, setup) to one home | F4, F7 | P1 | landed ([#357](https://github.com/going-haywire/haywire/pull/357)) |
| P6 | **Use for humans.** Install and run, first-graph tutorial, the two flows, studio tour, "let your agent do it"; no screenshots (round 4, 2c) | F4 | P5 | landed ([#378](https://github.com/going-haywire/haywire/issues/378), [#382](https://github.com/going-haywire/haywire/pull/382)) |
| P7 | **Agent channel.** Every canon `serve: product` with a "read when" scope; dev resources' links rewritten; ~~plugin skill URIs fixed (`claude-plugin` repo)~~ dropped (round 3, 8); errors name their page (later) | F5 | P2 | landed ([#370](https://github.com/going-haywire/haywire/issues/370), [#372](https://github.com/going-haywire/haywire/pull/372)) |
| P8 | **Catalogues generated.** CLI reference; generated-library-docs staleness gate; later: library catalogue on the site (cross-repo) | F2, F4 | P1 | landed ([#371](https://github.com/going-haywire/haywire/issues/371), [#373](https://github.com/going-haywire/haywire/pull/373)) |
| P9 | **Knowledge homes.** ADR index (moved to P2 by round-3 decision 5), ADR status/supersede fixes; `.insights/` that restate published rules → pointers; plan Status convention; glossary cleanup | F6, F7, F8 | P1 | landed ([#358](https://github.com/going-haywire/haywire/pull/358)) |
| P10 | **UI documented by script.** Images of the studio generated by a script that drives it to named states, regenerated after a UI change like the API reference; design first (driver, scenes, determinism, where images live) | F4 | P6 | design landed ([#383](https://github.com/going-haywire/haywire/pull/383)); landed ([#379](https://github.com/going-haywire/haywire/issues/379)): slice 1 [#398](https://github.com/going-haywire/haywire/pull/398), slice 2 [#417](https://github.com/going-haywire/haywire/pull/417), slice 3 [#421](https://github.com/going-haywire/haywire/pull/421), slice 4 [#453](https://github.com/going-haywire/haywire/pull/453) |

Order: P1 → P2 ∥ P5 ∥ P9 → P3, P7, P8 → P4 (per area) ∥ P6 → P10.

## Round 3 (decided 2026-12-05: 1a 2a 3a 4a 5a 6a 7a 8a 9a 10a)

The owner said "go" to every recommendation on 2026-12-05.

1. **The API reference generator** is a script of our own on griffe, with no MkDocs plugins (P2).
2. **Its pages:** an index plus one page per symbol (P2).
3. **Generated pages** go in a gitignored folder; the script runs before each build (P2).
4. **A CI docstring gate** on the public API (P2).
5. **The ADR index** comes from the same script (P2).
6. **Insights become pointers:** an `.insights/` file that restates a published rule links it and keeps only the trap the rule leaves out, or goes once the published page carries the whole trap (P9).
7. **The plan Status convention:** draft / decided / landed / dropped, with *Landed in* links, in `contributing.md` (P9).
8. **The `claude-plugin` skill URIs** are fixed by a task in that repository (P7). *Dropped 2026-12-06: the repository is archived, and the Farmhand bridge replaced its skills (ADRs 0092, 0093).*
9. **The stranded audio plans' knowledge** (device plans landed with no ADR or docs) is handed to agents ◆ lead, not done here.
10. **A generated-library-docs CI gate** (P8), if the check runs in under about two minutes.

## Round 4 (decided 2026-12-06: 1b 2c)

1. **The first wave** after P3, P7 and P8 is three tasks side by side: P6 ([#378](https://github.com/going-haywire/haywire/issues/378)), P4 runtime ([#376](https://github.com/going-haywire/haywire/issues/376)) and P4 component canons ([#377](https://github.com/going-haywire/haywire/issues/377)) (1b). The other three P4 areas follow.
2. **No screenshots** on the Use pages for now (2c): hand-taken images drift with every UI change. Images generated by a script are P10 ([#379](https://github.com/going-haywire/haywire/issues/379)), designed first ([#383](https://github.com/going-haywire/haywire/pull/383)); the images follow P6.

## Acceptance (overall)

- `mkdocs build --strict` runs on every PR and fails on a dead link, bad anchor or missing snippet tag.
- No line-range embeds remain; no page links outside `docs/`.
- Every ADR is in an index; status matches body.
- Every canon is in the bridge index with a "read when" scope. (Plugin skill URIs: dropped with round 3, 8.)
- Plans carry a Status row; landed plans name where their outcome lives.

## Candidate glossary terms / ADRs

- ADR candidate (P1): "Docs say what the code can't" — the doctrine, structure, tag-only embeds and checked refs in one decision.
- Glossary: *Studio*, *Delivery (pooled)*; disambiguate *Workbench*.
