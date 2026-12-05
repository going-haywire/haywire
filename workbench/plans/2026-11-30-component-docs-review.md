# Component documentation: how the editor shows it and how the scripts make it

| | |
|---|---|
| Status | landed; decided 2026-11-30 (D1–D4, *Owner's answers*) on the review's findings |
| Landed in | [#321](https://github.com/going-haywire/haywire/pull/321), `packages/haywire-studio/src/haywire_studio/packaging/docs/render.py`, `barn/haybale-studio/haybale_studio/editors/component_docs_editor.py`, `hw-doc` in the design guide |
| Branch | `docs/component-docs-review` |
| Issue | none (an issue is the owner's word) |

Paths are repo-relative; line numbers are at `5a1383c79`.

## 1. Rendering in the editor

**Who opens it.** `ComponentDocsEditor`
(`barn/haybale-studio/haybale_studio/editors/component_docs_editor.py`) is a CONTEXT-slot
editor that renders from `SessionContext.active_component` (a registry key). It redraws on
`SessionContext.active_component` and `SelectionMoved` (`:57`). It claims
`RevealComponentDocs` at class level (`:65`), which sets `active_component` before the
reveal. There are two publishers: the graph canvas
(`barn/haybale-graph-editor/haybale_graph_editor/editors/graph_canvas/handlers/visual_layer.py:1246`)
and error navigation (`barn/haybale-studio/haybale_studio/editors/error_navigation.py:66`).

**Per component, in `_rebuild`:**

1. `split_reg_key(registry_key)` gives the library, the kind and the name. The kind picks the
   header icon from `_COMP_ICONS`, which covers all 13 kinds.
2. `library_service.lookup_component_class(registry_key)` (`:119`) gives the live class, or
   the instance for a macro or catalog entry (document components). The header (label,
   description, deprecation banner, tags) and *Identifiers* (key, class, module or file,
   menu) come from the live `class_identity`.
3. *Usage* snippets are hard-coded per kind: an import plus `as_inlet`/`as_outlet`/`as_config`
   for types, `.config(...)` for widgets, an import for nodes. Other kinds get none.
4. Tabs: **View** (widgets only: a live preview built on a mock port) and **Docs**.

**Docs tab.** The text comes from one of three sources, in this order (`:228-241`):

1. **The generated page** `library_service.get_component_doc_path(key)`
   (`packages/haywire-core/src/haywire/core/di/config.py:797-836`), which is
   `<library source>/docs/<key with ':'→'.'>.md`, returned only if the file exists. The
   library source is `LibraryRegistry.get_library_source` (the module folder of the
   `@library` class), the same folder the generator writes to (`identity.folder_path`).
   **The two paths agree.**
   If the file's first line starts with `<!--`, the editor drops the first **two** lines. It
   then renders the page with `ui.markdown`.
2. **Otherwise, the class docstring** `inspect.getdoc(cls)`, classes only.
3. **Otherwise** the label "No documentation available."

There is no link handling. `ui.markdown` renders links as they are written. Generated pages
contain no links (registry keys are code spans), so only links in an author's docstring can
appear, and a relative one leads nowhere in the studio.

**`ComponentSourceEditor`** (same folder) is the docs editor's neighbour. It shows, and for an
editable install edits, the component's source file
(`_component_path`, `component_source_editor.py:55`). Saving triggers a hot reload. It never
touches the generated docs.

**Two more readers of the same pages** (Farmhand):

- `farmhand://library/<id>/{overview,quickref}` resources
  (`packages/haywire-studio/src/haywire_studio/farmhand/host.py:385-415`) read
  `OVERVIEW.md`/`QUICKREF.md` from `identity.folder_path`.
- `haybale-marketplace_get_library_docs` with `component=` reads `<folder>/docs/<key>.md` when
  the library is installed, and otherwise fetches it from the catalog's `docs_url`
  (`barn/haybale-marketplace/haybale_marketplace/farmhands/catalog_tools.py:161-210`).
- `haybale-studio_describe_component` (`barn/haybale-studio/haybale_studio/farmhands/catalog.py:245`)
  returns live identity and ports, with `inspect.getdoc(cls)` as its docstring (`:258`).

## 2. Creation by the scripts

There are two pipelines with similar names but nothing else in common. The release skill
keeps them apart in a table (`.claude/skills/release/SKILL.md:330`).

### `haywire docs`: per-component and per-library pages

- **Entry.** `packages/haywire-studio/src/haywire_studio/cli/docs.py` dispatches to
  `generate_docs(path)` or `generate_all_docs(root)` in
  `packages/haywire-studio/src/haywire_studio/packaging/docs/generate.py:172,192`. Each one
  boots a **second library system** (`create_library_system_service`). With `--all`, it keeps
  only the libraries whose folder lies under the root (`:221`): `barn/*` and builtin.
- **Inputs** (`packaging/docs/extract.py`):
  - The live `class_identity` of every component of the 13 kinds in `kind_registry_map()`
    (`packages/haywire-core/src/haywire/core/library/kinds.py:10`).
  - The class's **own** docstring only, through `_own_docstring` (`extract.py:70`), so no
    docstring is inherited through the MRO.
  - Nodes and macros are built in a throwaway `BaseGraph`, and `NodeInstanceInspector` reads
    their ports and settings (`:128`). A failed build degrades silently to empty lists
    (`:158`).
  - Kind-specific `extra` fields (`:16`).
  - The library description from `haybale.toml` (`:207`).
  - The version from the library's `pyproject.toml`, or the value of `--version`
    (`generate.py:77,140`).
- **Outputs** (`render.py`), written in place:
  - `<module>/OVERVIEW.md`: the human catalog, by label.
  - `<module>/QUICKREF.md`: the agent index, by registry key.
  - `<module>/docs/<key>.md`: one deep page per component. The `docs/` folder is pruned of
    orphans (`generate.py:153`).
  - `<package root>/README.md`: `NOTES.md` plus the catalog, keeping the marketstall marker.
  - A coverage report and a naming report on stdout, or as JSON with `--json`.
- **Deep page layout** (`render_component`, `render.py:90`):
  `# label`, the key and kind, the description, the deprecation note, *Agent Instructions*,
  *Ports* and *Settings* tables (nodes and macros), *Details* (`extra`), and *Notes* (the
  docstring).
- **When it runs.** It is never automatic in core:
  - by hand (`docs/guides/development.md:105`);
  - in the release skill, after the version bump, as part of the release commit;
  - in the share pipeline's docs step as a subprocess, `haywire docs --all --json`
    (`packages/haywire-core/src/haywire/core/publishing/pipeline/steps/docs.py:50`).

  No CI job checks that the pages are current (`docs/guides/sharing-libraries.md:463`).

### `scripts/bake_docs.py`: the docs site for Farmhand

`scripts/bake_docs.py` bakes the hand-written `docs/` site for Farmhand. It expands
`--8<--` snippets, rewrites `.md` links to `farmhand://docs/…` and rewrites source links to
GitHub URLs pinned to the version. The output goes to the gitignored
`packages/haywire-core/src/haywire/_baked_docs/`, which the wheel ships as `haywire/docs`. It
runs only in `publish.yml:120` and `publish-testpypi.yml:78`.

It does not read component code and does not produce component pages. The component canons
(`farmhand://docs/components/*/…-canon.md`) are guides per **kind**, not pages per component.

## 3. Where the two paths meet and where they diverge

- **They meet on one file path.** `doc_filename` (`kinds.py:81`) is the single name rule,
  shared by the generator (`render.py:5`), the editor's lookup (`config.py:817`) and the
  marketplace tool (`catalog_tools.py:163`). The folder is the same on both sides, as shown
  in section 1. There is no duplicated path logic.
- **They diverge on freshness.** The generator writes a snapshot taken at release or share
  time; the editor reads that snapshot **in preference to** the live class. The header above
  the Docs tab is live, while the body below it is the snapshot. The page therefore shows live
  and stale data together whenever the code has moved on: after a hot reload, after an edit
  in `ComponentSourceEditor`, or on any branch between releases.
- **They diverge on the fallback docstring.** The generator uses the class's **own** docstring
  (`extract.py:70`). The editor's fallback (`component_docs_editor.py:235`) and
  `describe_component` (`catalog.py:258`) use `inspect.getdoc`, which **inherits** through the
  MRO. The generator's docstring says why it avoids that: inheriting "would fabricate
  documentation for a subclass that never wrote its own."
- **They duplicate the header.** The editor draws the label, description, deprecation and tags
  itself. The generated page then repeats the `# label`, the key line, the description and the
  deprecation note directly below.
- **Usage snippets** exist only in the editor (hard-coded per kind). Ports and settings tables
  exist only in the generated page.

## 4. Gaps, bugs and silent traps

Checked against `.insights/INDEX.md`. The two related entries are
`project_docs_gen_reentrancy.md` and `project_docs_test_reverts_barn_testing.md`; neither
covers the findings below.

| # | Finding | Evidence | Effect |
|---|---|---|---|
| G1 | **A stale page beats the live docstring.** The editor shows the generated page whenever it exists, with no age check and no reload redraw. | `component_docs_editor.py:228-233`; `@redraw_on` lists only `active_component` and `SelectionMoved` (`:57`) | A docstring fixed in the Source editor does not appear in the Docs tab. Ports and settings tables show the last release's interface. Silent. |
| G2 | **The fallback inherits a base docstring.** A component with no page and no docstring of its own shows its base class's docstring. | `:235` uses `inspect.getdoc`; the generator uses `_own_docstring` (`extract.py:70`) | A new, undocumented node (or any node before the next release) shows `BaseNode`'s "Base class for all Haywire nodes…" (`packages/haywire-core/src/haywire/core/node/base.py:24`) as its own documentation. `describe_component` does the same for agents (`catalog.py:258`). |
| G3 | **Catalog entries are missing from the indexes.** `_KIND_ORDER` has no `"catalog"`, so `QUICKREF.md` and `OVERVIEW.md` leave them out, although deep pages are written for them. | `render.py:15`; for example, `barn/haybale-example/haybale_example/docs/` holds 4 `*.catalog.*.md` pages while `QUICKREF.md` has no `catalog` section | Agents following QUICKREF (its stated "tier-1 steering document") never find catalog entries. The same gap would hide any future kind. |
| G4 | **Dead and risky header strip.** The editor drops two lines when line 1 starts with `<!--`, but the generator never writes such a header (no generated page contains `<!--`). | `component_docs_editor.py:231` | Dead code today. A docstring-only page that starts with an HTML comment would lose its first real line. |
| G5 | **A failed node build is reported only as a coverage line.** `_node_record` swallows every exception and writes an empty ports table. | `extract.py:158` | The deep page shows no ports and the editor renders it without a hint. The coverage report says "instantiation may have failed" but does not give the error. This repeats the reentrancy insight's point and is still open. |
| G6 | **No check that pages are current.** Pages change only at a release or a share. A missed run ships stale pages. | `docs/guides/sharing-libraries.md:463`; release skill `:340` ("no CI job checks them") | On `master`, builtin's pages are older than its code (docs last changed 2026-11-27, code 2026-11-29). G1 makes this visible in the studio. |
| G7 | **The page repeats the header.** The label, description and deprecation appear twice. | Section 3 | Cosmetic. It also hides G1: when the two copies disagree, nothing says which one is current. |
| G8 | **Stale paths and claims in docs.** The reentrancy insight cites `haywire_studio/docs_gen/…`, which is now `packaging/docs/…`, and `extract.py:95`, which is now `:128`. The `get_component_doc_path` docstring says built-in libraries have no source path, but builtin is registered with one and has 83 pages. | `.insights/project_docs_gen_reentrancy.md:7,17`; `config.py:807` | Misleads the next reader. |
| G9 | **Relative links in docstrings break.** `ui.markdown` renders them as written. | `:233,237` | Minor, because generated pages have no links. |

Test coverage: `tests/core/test_di/test_component_doc_path.py` covers the path lookup. No test
covers the editor's precedence (page over docstring), the inherited-docstring fallback or the
catalog index.

## Needs a decision

**D1. What the Docs tab shows (G1, G2, G7).**

- **a.** Render the deep page **live** in the studio. The renderer is pure
  (`render_component(ComponentRecord)`), so the editor builds the record from the live class
  (`_record_from_class`). For nodes, it reads ports and settings from an instance already on
  the canvas, or from the class. Nothing is instantiated in-process (see the reentrancy
  insight). The generated files then serve only offline readers: PyPI, the wheel and remote
  agents. This removes staleness and the inherited docstring, and dedupes the header with a
  render flag. Nothing has to move: `haybale-studio` already depends on `haywire-studio`
  (`barn/haybale-studio/pyproject.toml:10`) and imports from it. The work is a record builder
  that reads the live node's ports, instead of `_node_record`'s throwaway graph.
- **b.** Keep the file, but prefer live data where the two can disagree. Use the page only for
  the ports and settings tables, and always take the prose from `_own_docstring`. Show a
  "generated for vX" hint when the page's version differs from the library's. This is a
  smaller change, but two sources remain.
- **c.** Fix only the inherited-docstring fallback (`inspect.getdoc` → own docstring in the
  editor and `describe_component`), remove the `<!--` strip, and redraw on library reload.
  This is the minimum; G1 stays.

**Recommendation: a.** The editor is the one reader that has the live class. A snapshot there
is the drift the generator's own design ("never fabricate", own docstring only) tries to
prevent. If **a** is too large for now, take **c** as an immediate fix in any case, because
G2 shows wrong prose, not merely old prose.

**D2. Catalog entries in the indexes (G3).**

- **a.** Add `"catalog"` to `_KIND_ORDER`, and add a test that `_KIND_ORDER` covers every
  key of `kind_registry_map()`.
- **b.** Derive the order from `kind_registry_map()`.

**Recommendation: a.** It keeps a readable, chosen order, and the test catches the next kind.

**D3. Keeping the pages current (G6).**

- **a.** A CI job that runs `haywire docs --all` and fails on `git diff --exit-code`. It
  instantiates every node on the runner, so it needs hardware-free builds; G5's swallowed
  errors would then need to surface as failures.
- **b.** Leave the cadence at release and share. With D1a, the studio no longer depends on it.
- **c.** A pre-commit or `/verify` step for changed libraries only.

**Recommendation: b if D1a is taken, otherwise a.** With D1a the files only need to be current
when they ship, and release and share already regenerate them at that point.

**D4. Housekeeping (G5, G8).** Have the coverage line carry the exception text from
`_node_record`, and correct the insight's paths and the `get_component_doc_path` docstring.
These are small and need no design. The question is whether they ride with D1/D2 or go in
their own PR.

## Owner's answers, 2026-11-30

- **D1:** the generated pages stay the source. They exist so that Farmhand can read a
  component's documentation online, before the library is installed. What changes is the
  **page structure**: prose (description, docstring) comes first, the port and settings
  tables are replaced by something that reads well in a narrow slot, and the registry key,
  class name and kind details move to the end. Proposed layout: D5 below.
- **D2:** asked back: what would change. Answer: two new index sections, below.
- **D3:** b. The cadence stays at release and share.
- **D4:** a. Housekeeping goes with the rest.

### D2: what adding `"catalog"` to `_KIND_ORDER` changes

Only haybale-example has catalog entries today (4 deep pages). On the next `haywire docs` run:

- `QUICKREF.md` gains a `## catalog` section with one line per entry:
  ``- `haybale-example:catalog:2x-Compact-Pretrain` — Compact Pretrain — This is a collection…``.
- `OVERVIEW.md`, and with it the catalog in `README.md`, gains a `## Catalogs` section with
  ``- **Compact Pretrain** — …``.
- The deep pages, the editor and the Farmhand tools are unchanged; the entries become
  findable from the indexes. One new test checks that `_KIND_ORDER` covers every key of
  `kind_registry_map()`.

### D5: proposed deep-page layout (node example)

```markdown
# Load Image

Reads an image file from a volume

<docstring, verbatim>

> **Deprecated:** …            (only when set)

## Inlets
- **Path** · `FILE_PATH` — Image file to read

## Outlets
- **Image** · `IMAGE` — The decoded image

## Settings
- **Main** (progress) · default `PROGRESS(active=False, fraction=None, label='')`

## Agent Instructions            (only when set)

## Reference
- Key: `haybale-image:node:LoadImageNode` · kind: node · class: `LoadImageNode`
- Ports: `path` (`haywire-core:type:FILE_PATH`), `image` (`haybale-image:type:IMAGE`)
- <kind details: converts_from, wire_type, default_slot, …>
```
