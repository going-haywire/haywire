# Library index: nodes, ports and examples from `haywire docs`

| | |
|---|---|
| Status | decided 2026-12-12 (go: 1 a · 2 b · 3 a); S1–S3 implemented on `feat/library-index`; live-checked ([rounds 1 and 2](https://github.com/going-haywire/haywire/pull/508#live-check)) |
| Issue | [#489](https://github.com/going-haywire/haywire/issues/489), branch `feat/library-index` |
| Follow-ups | [#505](https://github.com/going-haywire/haywire/issues/505) download + Save as Example (S4) · [#506](https://github.com/going-haywire/haywire/issues/506) marketplace: libraries not yet installed (S5) · [#507](https://github.com/going-haywire/haywire/issues/507) haystack and file pickers by volume · [#509](https://github.com/going-haywire/haywire/issues/509) search through adapters · [#510](https://github.com/going-haywire/haywire/issues/510) Step Array as `ADD[ARRAY]` |
| Builds on | [#490](https://github.com/going-haywire/haywire/pull/490) node search ([plan](2026-12-11-canvas-node-search.md)) |

## Today

- **Ports exist only on a built node.** `haywire docs` already builds every node and macro in
  a subprocess (`_node_record`,
  [extract.py:110](../../packages/haywire-studio/src/haywire_studio/packaging/docs/extract.py))
  and writes their ports as markdown; the studio cannot build them itself
  (`.insights/project_docs_gen_reentrancy.md`).
- **The data type in the docs is not the one auto-wire compares.** `PortInfo.data_type` reads
  `port.type_cls` ([inspector.py:58](../../packages/haywire-core/src/haywire/core/node/inspector.py));
  `_try_auto_wire`
  ([visual_layer.py:1476](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_canvas/handlers/visual_layer.py))
  compares `port.stored_type`. They differ for `OPTIONAL[INT]` (`type_cls` the wrapper,
  stored type `INT`).
- **The auto-wire rule:** the new node's port has the opposite direction of the dragged pin (a
  dragged swinglet counts as an outlet; a swinglet port is both), the wire keys pass
  `wires_match`, and when the drag carries a data type the stored type's registry key equals
  it. No adapters. Hidden ports are not skipped. The first fitting port in declaration order
  wins; none fitting wires to the ghost pin.
- **Search ranks by text only** (`search_tier`, `NodeFactory.search_nodes`); the pending
  connection lives in the provider's `_OpenMenuContext` and reaches only
  `create_node_at_click`.
- **`examples_path` exists but no library sets it.** Project-relative, checked at preflight,
  copied into the marketstall row unchanged, shown as a link in the Library Overview; not in
  the wheel. A git row resolves it against `origin` at `install_spec`'s tag
  (`resolve_row_path`); a PyPI row (every official library) cannot.
- **Volumes are per machine**, except the built-in project volume (`PROJECT_KEY`,
  [keys.py](../../packages/haywire-core/src/haywire/core/volumes/keys.py)).
- **The studio already reads generator output:** `ComponentDocsEditor` renders the generated
  page of `active_component`.

## Decided

| # | Decision |
|---|---|
| Q1 a | One index per library, `<module>/docs/index.json`, written by `haywire docs` beside the component pages; it ships in the wheel and CI's no-diff docs gate keeps it current. |
| Q2 a | Freshness: the committed index as it is. A library in development regenerates it with `haywire docs`, as it does its docs; a stale index only ranks worse. |
| Q3 a | An example is a `.haywire` graph; no registry (registries are for components). |
| Q4 a | Component Detail lists the examples that use the node; a click opens it in the haystack (downloading it first: #505). |
| Q5 a | One predicate, `port_fits`, used by `_try_auto_wire` on live ports and by search on index ports. |
| Q5.1 | The fit is direction + data type (the data type implies the wire type; `EXEC` is a data type on `ControlWire`). Not the port label. |
| Q5.2 a | `LibraryIndex` reader in `haywire/core/library/`, created by `NodeFactory`, read lazily per library from `LibraryIdentity.folder_path`, dropped on that library's lifecycle event. No DI registration, no singleton. |
| T1 a | Query tokens **filter**, words rank: `in:T`, `out:T`, `type:T` (either direction), `lib:x`. T by registry id, case-insensitive, or full key. During a drag the field opens with `in:T ` (from an outlet) or `out:T ` (from an inlet); Backspace removes it. Unknown type: "no type T". Nodes without an index drop out of a token search. One parser beside `search_tier`. |
| E2 a | A library's examples are the graphs under its own folder `examples/<haybale-name>/` (recursive). Its index records per example every registry key used (any library, subgraphs included) and the ports wired. The studio lists under a node every example from every installed index that uses its key. |
| E4 | An example uses only nodes of its library, its `[project]` dependencies and the builtin library. `haywire docs` reports a violation; share preflight refuses it. |
| V1 a | Built-in **Examples volume** `haywire-core:volume:examples`, always `<project>/examples`, fixed like the project volume (repointing: #507). |
| V2 a | Author layout `examples/<haybale-name>/` with files under `assets/`, referred to as `VolumePath(examples, "<haybale-name>/assets/…")`. `examples_path` = `examples/<haybale-name>/`, written by the existing `set_examples_path` fix at share. An example refers only to its own folder, a library volume or a model catalog entry; the generator reports anything else and preflight refuses it. |
| V3–V5, E6 | Download of the whole folder with its size shown, marker + "Update examples", `.gitignore`, "Save as Example": [#505](https://github.com/going-haywire/haywire/issues/505). |
| E7 a, X2 a | `marketplace_find_nodes`, PyPI rows gain `ref` + `path` when `install_spec` names none: [#506](https://github.com/going-haywire/haywire/issues/506). |
| X1 a | The index says where it was published from: `ref = v{version}` (every publish path tags so), `path` (the package's folder in the repository), `examples`; `origin` comes from `haybale.toml`, so the official libraries declare it (never the git remote, which differs in a fork). |
| X3 a | A user gets the examples of the installed version (an available library: the row's version). |
| P1 a | This PR: S1–S3. S4 → #505, S5 → #506; haystack and pickers → #507. |

## The index

```json
{
  "schema": 1,
  "library": "haybale-image",
  "version": "0.6.11",
  "source": {
    "origin": "https://github.com/going-haywire/haywire",
    "ref": "v0.6.11",
    "path": "barn/haybale-image",
    "examples": "examples/haybale-image/"
  },
  "nodes": {
    "haybale-image:node:Blur": {
      "ports": [
        {"id": "image", "direction": "inlet", "wire": "haywire-core:wire:DataWire",
         "data_type": "haybale-image:type:IMAGE", "hidden": false}
      ],
      "examples": ["blur.haywire"]
    }
  },
  "examples": {
    "blur.haywire": {
      "label": "Blur a clip",
      "description": "…",
      "uses": {"haybale-image:node:Blur": ["image", "out"], "haybale-core:node:Print": ["in"]},
      "libraries": ["haybale-core", "haybale-image"]
    }
  },
  "files": [
    {"path": "blur.haywire", "size": 1834},
    {"path": "assets/clip.mp4", "size": 2097152}
  ]
}
```

- Keys sorted, paths POSIX and relative to `source.examples`; deterministic, so the no-diff gate
  holds. Macros are listed like nodes. A node that failed to build has no `ports` key (not an
  empty list), so search tells "unknown" from "none".
- `data_type` is the **stored** type's key (the auto-wire one); `wire` the port's `wire_key`
  (`*` for a bare `ADD` slot).
- `files` lists every file under the library's example folder, for the downloader (#505).

## Slices

### S1 — the index

- `packaging/docs/`: an `IndexRecord` beside `ComponentRecord`, built from the same build in
  `_node_record` (ports read once; stored type added); `render_index(doc) -> str`;
  `_generate_one` writes `docs/index.json` (the prune globs `*.md` only, so it survives).
- The `source` block: `ref`/`path` from the version `_generate_one` already resolves and the
  package's path from the git root; `origin` from `haybale.toml`. Every barn `haybale.toml`
  gains `origin` (the share wizard writes it for other authors already).
- `haywire/core/library/index.py`: `LibraryIndex` — reads and validates one library's file
  (lenient: missing or unreadable is "no index", logged once), answers `ports(key)` and
  `examples_using(key)` across the installed libraries.
- `NodeFactory` owns one, drops a library's entry on its lifecycle events.

### S2 — search by fit

- `port_fits(pending, direction, wire_key, data_type) -> bool` in core beside `wires_match`;
  `_try_auto_wire` calls it on live ports (behaviour unchanged).
- Query parser beside `search_tier`: tokens and words; `NodeFactory.search_nodes(query)` filters
  by tokens through `LibraryIndex`, ranks the rest by `search_tier` as today.
- `GraphActions.pending_connection()` (the provider's `_OpenMenuContext`); `NodeSearchPanel`
  types the token in when it opens during a drag.

### S3 — examples

- Built-in Examples volume (`EXAMPLES_KEY`) beside `PROJECT_KEY`: same special cases in the
  store and resolution, label "Examples".
- Generator: reads `examples/<haybale-name>/` (from `examples_path`), parses each `.haywire`
  statically (node keys, edge port ids, subgraphs, `meta` label/description, volume paths),
  fills `examples`, `nodes.*.examples` and `files`; coverage lines for E4 and V2 violations.
- Share preflight: the same E4/V2 checks refuse; `examples_path` must be the library's own
  folder (the existing `set_examples_path` fix offers it).
- `ComponentDocsEditor`: an *Examples* panel listing the examples that use the component (from
  every installed index). An example on disk (the developer's project, or one already
  downloaded) opens in the haystack; any other links to the repository at the index's ref
  until #505 adds the download.
- haybale-example: one example with an asset under `examples/haybale-example/`, its
  `examples_path`, its index.

## Tests (coding standards §V)

- Index: a node's ports with stored type (an `OPTIONAL[INT]` port records `INT`), a failed
  build has no `ports`, deterministic output, `source` from `haybale.toml`; examples parsed
  from a fixture graph (keys, wired ports, subgraph, files with sizes); E4 and V2 violations
  reported.
- `LibraryIndex`: reads, survives a missing or broken file, drops on a lifecycle event.
- `port_fits`: direction (swinglet both ways, config never), wire keys incl. `*`, data type;
  `_try_auto_wire` picks the same port as before (existing tests stay green).
- Query: tokens filter, words rank, word order, unknown type, full key, `lib:`, no index.
- Search panel: during a drag the field opens with `in:T `; Backspace drops the filter.
- Examples volume resolves to `<project>/examples` and cannot be edited.
- Preflight refuses an example that uses an undeclared library or a project-volume path.
- Component Detail lists a node's examples; a local one opens in the haystack.
- Browser: Shift+A during a drag from an IMAGE outlet lists only nodes with an IMAGE inlet;
  Enter wires the first.

## Docs (doc-authoring.md)

- `docs/reference/docs-pipeline.md`: the index among the library docs.
- `docs/reference/files/haybale-toml.md`: `examples_path` is the library's own folder; `origin`
  declared.
- New reference page for `index.json` (`docs/reference/files/library-index.md`).
- `docs/architecture/volumes/volumes-arch.md`: the Examples volume.
- `docs/haybale/haybale-canon.md`: how a library ships examples.
- Graph editor docs: the query tokens.
- Glossary: **Library index**, **Example**, **Examples volume**.

## Live check

In the worktree's studio (`python3 dev/scripts/studio.py start`): drag an IMAGE outlet,
Shift+A → `in:IMAGE ` typed in, only fitting nodes, Enter wires; Backspace → plain search; a
control drag (`in:EXEC`); `type:` and `lib:` without a drag; Component Detail of a
haybale-example node lists its example, which opens with its asset resolving. Table in the PR
body.

## Decided at the plan's review

1 a: the index fields as drafted. 2 b: `port_fits` skips hidden ports, for auto-wire and
search alike. 3 a: the Examples volume is `haywire-core:volume:examples`, label "Examples".

## Decided after live check round 1

The round passed. The owner then asked for `in:POOLED`, `in:ARRAY[STRING]`, and a type to be
found inside wrappers, from the inside out. Two things limited it: the index stored one key per
port, the stored type, which drops the wrapper; and every `ARRAY[*]` shares the key `ARRAY`. The
second also made auto-wire take `ARRAY[FILE_PATH]` for `ARRAY[TEST_STRING]` (the round's ledger
entry 5).

| # | Decision |
|---|---|
| D1 a | Each index port records `type`, its declared type as a list of registry keys, outermost first, and `data_type`, what travels on the edge, in the same form (a tail of `type`). Schema stays 1 (unreleased). |
| D2 a | `port_fits` grades: **exact** when the drag's chain meets `data_type` link by link (a chain that stops early takes any further links); **loose** when it meets `type` from any link on. Search lists exact first, then loose; auto-wire takes exact only. Tokens take brackets (`in:ARRAY[STRING]`); the drag token writes the dragged pin's whole type. |
| D3 a | Step Array's slot as `ADD[ARRAY]`: [#510](https://github.com/going-haywire/haywire/issues/510). |
| D4 a | Adapters in search, a third grade between exact and loose: [#509](https://github.com/going-haywire/haywire/issues/509). |

## As built

- `drag_token` lives in the graph editor's search panel, not in core: a library may import
  no new internal name (ADR 0084, `tests/api/allowlist.py`). The graph editor's allowlist
  swaps `wires_match` for `port_fits`.
- An example on this machine opens the file menu (*Load into Haystack*, …) from Component
  Detail: haybale-studio cannot reach the haystack, and the file menu is its existing way
  there. Opening it straight into a graph tab needs a new name (a signal or a surface):
  left for #505 or #507.
- Share preflight offers `use_library_examples_folder` (sets `examples_path` to the
  library's own folder); the wizard passes it the library.
- The type chains are read through `NodeInstanceInspector` (`PortInfo.type_chain`,
  `stored_chain`), which the graph editor already imports: auto-wire and the pending
  connection read the live ports through it, so the editor imports no new internal name.
- A typed token names no wire (`dragged_wire=None` takes any), so `in:ADD` finds a bare `ADD`
  slot, whose wire key is `*`.
